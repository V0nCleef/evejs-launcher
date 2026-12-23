"""Upgrade a stopped, launcher-generated Classic project without adopting stock volume names."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import shutil
import tempfile
from uuid import uuid4

from . import new_playthrough as stock
from . import evejs_update_handoff as hand
from .linux_classic_setup import _place_release
from .linux_classic_update import _inventory, _LOCAL_FILES, _exchange
from .lu_docker_records import records_dir, validate_records
from .mod_lifecycle_lock import acquire_mod_lifecycle_lease

log = logging.getLogger(__name__)


def _check(ok, message):
    if not ok:
        raise hand.UpdateHandoffError(message)


def generated(target):
    return bool(target.docker and stock.PROJECT.fullmatch(target.docker.project_name))


def _layout(root, project, version):
    original = stock._stock(root, "compose.yaml", version, project)
    body = (root / "compose.yaml").read_bytes()
    for port in (None, 8443, 443):
        if body == stock._compose(original, project, cdn_port=port):
            return port
    raise hand.UpdateHandoffError("This project does not use the launcher's original Classic Docker layout.")


def _require_idle(runner, target, project):
    root = target.root
    selected = hand.build_compose_target(target.docker)
    _check(selected.project_directory == root and selected.compose_file == hand._plain(root, "compose.yaml")
           and selected.project_name == project, "Select this project's managed compose.yaml.")
    _check(not any(os.path.lexists(root / name) for name in
                   ("compose.override.yaml", "compose.override.yml", ".env")),
           "Review the custom Compose override or .env file before updating this project.")
    scope = runner.run_parsed(selected.compose_args(runner.executable, "config", "--format", "json"),
                              cwd=root, parser=lambda raw: hand._docker_scope(raw, root), timeout=45)
    _check(scope == hand._DockerScope(project, project+"-data", project+"-logs", (project+"-net",)),
           "Docker storage or network does not match the selected playthrough.")
    hand._require_stopped_project(runner, root, scope)


def _settings(root, stage, inventory):
    """Include the selected world's JSON settings when building its image."""
    for key, (_, item) in inventory.items():
        if key in _LOCAL_FILES or re.fullmatch(r"config/[\w.-]+\.local\.json", key):
            _check(item[0] == "file", "Classic settings must be regular files.")
            raw = hand._read_local(hand._plain(root, key))
            _check(isinstance(json.loads(raw), dict), f"Check the settings in {key}.")
            (stage / key).write_bytes(raw)


def _carry_over(root, stage, inventory, project, version, next_version):
    """Preserve settings and local files. Never include these in a Docker build context."""
    old, new = stock.RELEASES[version][0], stock.RELEASES[next_version][0]
    for key in old.keys() - _LOCAL_FILES:
        stock._stock(root, key, version, project)
    for key, (_, item) in inventory.items():
        if key in old and key not in _LOCAL_FILES:
            continue
        dest = stage / key
        if item[0] == "directory":
            dest.mkdir(exist_ok=True, parents=True)
            continue
        _check(item[0] == "file" and (key not in new or key in _LOCAL_FILES),
               "A linked file or a new program path conflicts with local files.")
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(root / key, dest)
    if os.name != "nt":
        # Docker writes generation locks beside the certificates. A fresh mkdir
        # under the launcher's umask can silently deny the container that access.
        for key in reversed(inventory):
            if key == "_local/certs" or key.startswith("_local/certs/"):
                source, dest = root / key, stage / key
                before, after = source.stat(), dest.stat()
                if (before.st_uid, before.st_gid) != (after.st_uid, after.st_gid):
                    try:
                        os.chown(dest, before.st_uid, before.st_gid)
                    except PermissionError as exc:
                        raise hand.UpdateHandoffError(
                            "Cannot preserve Docker certificate ownership. Check _local/certs before updating."
                        ) from exc
                shutil.copystat(source, dest)
    config = stage / ".evejs-linux.conf"
    if config.exists():
        lines = config.read_text(encoding="utf-8").splitlines()
        keep = [line for line in lines if not re.match(r"^\s*(?:export\s+)?EVEJS_VERSION=", line)]
        config.write_text("\n".join([*keep, "EVEJS_VERSION="+next_version])+"\n", encoding="utf-8")


def _backup(run, image, volume, folder):
    """Use only the newly built, reviewed image. Check both stores and compare the entire archive."""
    # Keep writable mounts away from the staged program, its settings and keys.
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        mount = scratch + ":/backup" + ("" if os.name == "nt" else ":Z")
        args = ("run", "--rm", "--network", "none", "--user", "0", "--entrypoint", "sh",
                "-v", volume+":/var/lib/evejs:ro", "-v", mount, image, "-ec")
        run(*args, "cd /var/lib/evejs && test -s gameStore/gamestore.sqlite && test -s market/market.sqlite "
            "&& umask 077 && tar -cf /backup/data.tar . && tar -df /backup/data.tar"
            + ("" if os.name == "nt" else " && chown --reference=/backup /backup/data.tar"), timeout=3600)
        (Path(scratch)/"data.tar").rename(folder/"data.tar")
    _check((folder / "data.tar").stat().st_size > 0, "Docker could not verify the backup.")


def _write_state(path, state):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(json.dumps(state, ensure_ascii=False).encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def prepare_docker_defaults(root, version):
    """Bootstrap hydrates these fields on first start. The container need not own the bind."""
    if version != stock.DECEMBER_RELEASE:
        return
    for name, section, defaults in (
        ("server.json", "network", {"dailyGoalMonthlyItemRewards": {}}),
        ("npc.json", "beltRats", {"asteroidBeltNpcRatEliteRatio": 0.01,
                                 "asteroidBeltNpcRatEliteBountyFactor": 4}),
    ):
        path = hand._plain(root, "config/"+name)
        stock._plain(path)
        data = json.loads(hand._read_local(path))
        _check(isinstance(data, dict), f"Check the settings in {name}.")
        settings = data.setdefault(section, {})
        _check(isinstance(settings, dict), f"Check {section} in {name}.")
        missing = defaults.keys() - settings.keys()
        if missing:
            for key in sorted(missing):
                settings[key] = defaults[key]
            # Keep the original file mode. NamedTemporaryFile defaults to 0600,
            # which would prevent the unprivileged Game container reading it.
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                f.write((json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode())
                f.flush()
                os.fsync(f.fileno())
            try:
                shutil.copymode(path, f.name)
                os.replace(f.name, path)
            finally:
                Path(f.name).unlink(missing_ok=True)


def _switch(root, stage):
    original = stage.parent / "previous"
    if os.name != "nt":
        _exchange(root, stage)
        return stage
    root.rename(original)
    try:
        stage.rename(root)
    except BaseException:
        original.rename(root)
        raise
    return original


def apply(target, release):
    root = stock._directory(target.root)
    _check(generated(target) and target.backend == "docker_compose"
           and target.docker.control_policy == "managed"
           and target.current_version == stock.VERSION and release.version == stock.DECEMBER_RELEASE,
           "Choose a launcher-created Classic 261130.2 Docker project and the original 261223.2 ZIP.")
    project = target.docker.project_name
    _check(hand.snapshot_target(dict(evejs_root=str(root), runtime_backend=target.backend,
                                     game_port=target.game_port), target.docker) == target,
           "The selected Classic installation changed. Select the ZIP again.")
    hand.require_completed_evejs_setup(root)
    runner = hand.DockerCommandRunner()
    endpoint = hand.local_docker_endpoint(runner, root)
    _check(endpoint and endpoint.startswith("npipe://" if os.name == "nt" else "unix://"),
           "Select the local Docker engine first.")
    runner = hand.pin_docker_runner(runner, endpoint)

    def run(*args, timeout=30):
        return runner.run(args, cwd=root, timeout=timeout).stdout.strip()

    def identity(name):
        digest = run("image", "inspect", name, "--format", "{{.Id}}")
        _check(re.fullmatch("sha256:[0-9a-f]{64}", digest), "Could not verify the Classic image.")
        return digest

    port = _layout(root, project, target.current_version)
    _require_idle(runner, target, project)
    state_path = hand._plain(root, "_local/setup-state.json")
    state = json.loads(hand._read_local(state_path)) if state_path.exists() else {"schema": 1, "mode": "docker"}
    _check(state.get("mode") == "docker", "EveJS Setup recorded a different backend.")
    from .mod_preload_review import preload_update_warning
    mods = hand.load_mod_inventory(str(root))
    _check(not (mods.registry_error or mods.relocation_preview is not None or mods.recovery_pending
                or mods.update_recovery_pending or any(not m.valid for m in mods.mods)),
           "Resolve the mod inventory or recovery warnings first.")
    warning = preload_update_warning(mods.mods, release.version)
    _check(not warning, warning)
    before = _inventory(root)
    _check(shutil.disk_usage(root.parent).free > sum(v[1] for _, v in before.values()
           if v[0] == "file") + 2*1024**3, "Free space for a full backup before updating.")
    tag = project+"-local"
    previous = identity(tag)
    token = uuid4().hex
    folder = root.parent / (".evejs-docker-backup-"+token)
    folder.mkdir(mode=0o700)
    stage = folder / "program"
    stage.mkdir()
    phase = "preparing the reviewed Classic release"
    temp_tag = tag+":update-"+token
    built = False
    switched = False
    try:
        _place_release(release.server_zip, stage, project, release.version)
        template = stock._stock(stage, "compose.yaml", release.version, project)
        (stage/"compose.yaml").write_bytes(stock._compose(template, project, cdn_port=port))
        stock._verify(stage, project, release.version)
        validate_records(stage, records_dir(root))
        _settings(root, stage, before)
        phase = "building the new Docker image"
        log.info("Classic update: %s", phase)
        run("build", "-t", temp_tag, str(stage), timeout=3600)
        built = True
        image = identity(temp_tag)
        phase = "preserving the installation and checking the stopped project"
        _carry_over(root, stage, before, project, target.current_version, release.version)
        prepare_docker_defaults(stage, release.version)
        _write_state(stage/"_local/setup-state.json", dict(state, pendingVersion=release.version))
        with acquire_mod_lifecycle_lease(root):
            _check(before == _inventory(root) and identity(tag) == previous,
                   "The Classic installation changed while preparing the update.")
            _require_idle(runner, target, project)
            phase = "backing up the stopped Game and Market volume"
            log.info("Classic update: %s", phase)
            _backup(run, image, project+"-data", folder)
            run("tag", previous, tag+":backup-"+token)
            _write_state(folder/"backup.json", dict(project=project, oldImage=previous, newImage=image,
                         original=target.current_version, target=release.version))
            _check(before == _inventory(root), "The Classic installation changed during backup.")
            _require_idle(runner, target, project)
            _check(previous == identity(tag), "The selected image changed. Keep the backup.")
        phase = "activating the new program"
        original = _switch(root, stage)
        switched = True
        log.info("Classic Docker backup verified. Prior program and data.tar in %s", folder)
        with acquire_mod_lifecycle_lease(root):
            _require_idle(runner, target, project)
            phase = "rebuilding the game data"
            log.info("Classic update: %s", phase)
            args = ("run", "--rm", "--network", "none",
                    "-v", project+"-data:/var/lib/evejs",
                    "-v", str(root/"_local/client-records")+":/opt/evejs-client-records:ro"+(",z" if port else ""),
                    "-e", "EVEJS_CLIENT_RECORDS_ROOT=/opt/evejs-client-records", image,
                    "maintenance", "refresh-static-data")
            run(*args, "--force", timeout=3600)
            phase = "checking the rebuilt game data"
            run(*args, "--check", timeout=300)
            _require_idle(runner, target, project)
            _check(previous == identity(tag) and original.is_dir(), "The previous project changed during update.")
            run("tag", image, tag)
            _check(identity(tag) == image, "Docker did not select the new image.")
            _write_state(state_path, dict(state, pendingVersion="", version=release.version))
        return 0
    except Exception as exc:
        log.warning("Classic Docker update stopped while %s (%s)", phase, type(exc).__name__)
        if switched:
            raise hand.UpdateHandoffError(f"Update stopped while {phase}. Keep services stopped. "
                                          f"Keep the previous program and data.tar in {folder}.") from exc
        if isinstance(exc, (ValueError, hand.UpdateHandoffError)):
            raise
        raise hand.UpdateHandoffError(f"Update stopped while {phase}. Check the local Docker engine and disk space.") from exc
    finally:
        if built:
            try:
                run("image", "rm", temp_tag)
            except Exception:
                log.warning("Docker retained temporary image tag %s", temp_tag)
        if not switched and root.is_dir() and not (folder/"previous").exists():
            shutil.rmtree(folder, ignore_errors=True)
