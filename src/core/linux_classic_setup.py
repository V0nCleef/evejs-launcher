"""Build a standalone Classic installation from reviewed EveJS files in the launcher."""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

from . import new_playthrough as stock
from .linux_installation import LinuxInstallation, LinuxSetupError
from .lu_destination import empty_folder, publish_name
from .lu_installation import _publish_new, _stage_identity, setup_environment
from .lu_setup_pair import BUILD


def _check(test, message):
    if not test:
        raise LinuxSetupError(message)


def _place_release(source, target, project, version):
    """Populate only catalogued files. A separate updater or arbitrary scripts never run."""
    catalog = stock.RELEASES[version][0]
    archive = None if source.is_dir() else stock._archive(source, version)
    try:
        for key in catalog:
            data = archive.read(key) if archive else stock._stock(source, key, version)
            _check(stock._matches(data, key, catalog), "The selected Classic release has changed.")
            if project and key == "compose.yaml":
                data = stock._compose(data, project, cdn_port=8443)
            if project and key == "Dockerfile":
                _check(data.count(stock._MKDIR) == 1, "The Classic image layout has changed.")
                data = data.replace(stock._MKDIR, stock._FRESH)
            path = target / key
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
            if key.endswith(".sh"):
                path.chmod(0o755)
    finally:
        if archive:
            archive.close()
    stock._verify(target, project, version)


def _create(request, root, progress):
    source = request.release
    _check(source and source.is_absolute() and source.resolve() == source,
           "Select the original Classic ZIP or a clean extracted server folder.")
    _check(not root.is_relative_to(source) and not source.is_relative_to(root),
           "Keep the new server and its release in separate folders.")
    expected = empty_folder(root)
    _check(root.parent.is_dir(), "Choose a server folder inside an existing directory.")
    _check(shutil.disk_usage(root.parent).free >= 7 * 1024**3, "Allow 7 GiB for Classic setup and its build files.")
    progress("Checking the original Classic server files…")
    with tempfile.TemporaryDirectory(prefix=".classic-", dir=root.parent) as tmp:
        stage = Path(tmp)
        identity = _stage_identity(stage)
        server = stage / "server"
        server.mkdir()
        _place_release(source, server, request.project, request.version)
        with publish_name(root, expected):
            _publish_new(server, root, identity)


def _client(request, root, progress):
    from .client_copy import create_client_copy, CopySource
    from .linux_client import require_client_trust, require_client_patches
    from .lu_linux_client import plan
    from .lu_inputs import InstallationInputs
    if request.extracted is not None:
        inputs = InstallationInputs(client_path=str(request.source_client), extracted=request.extracted)
        setup, folder = plan(inputs, "docker" if request.project else "linux_native", root)
        create_client_copy(CopySource("EVE", setup.client), folder, for_lu=False,
                           raw_setup=replace(setup, root=root, version=request.version), progress=progress)
    else:
        folder = request.client_root
        _check(folder and folder.is_absolute(), "Select the prepared Classic client folder.")
    donor = LinuxInstallation.load(folder)
    from .edition_saves import require_stock
    from .lu_authors import is_lu_installation
    require_stock(dict(evejs_root=str(donor.root)))
    _check(not is_lu_installation({}, donor.root) and str(donor.build) == BUILD,
           "Choose a Classic client of the correct build. You can make a new copy from Living Universe.")
    for path in (donor.root, donor.client, donor.cache, donor.prefix):
        _check(not path.is_relative_to(root) and not root.is_relative_to(path),
               "Keep the new server separate from the source client and playthrough.")
    require_client_patches(donor)
    require_client_trust(donor)
    return donor


def _node(installation, env):
    from .lu_linux_native import _node as check_node
    result = check_node(installation, env)
    for name in ("npm", "python3", "cargo", "cc", "make"):
        _check(shutil.which(name, path=env["PATH"]), f"Install {name} and run setup again.")
    return result


def _build_market(installation, env, progress):
    from .linux_market import build_market
    # PREPARE also runs on existing installations. Only run npm against
    # program inputs from the selected, supported release.
    _check(installation.version in stock.RELEASES, "Choose a supported Classic release.")
    for key in ("server/package.json", "server/package-lock.json"):
        stock._stock(installation.root, key, installation.version)
    progress("Preparing the Classic server dependencies…")
    from .linux_static_data import install_node_dependencies
    install_node_dependencies(installation, env)
    progress("Building and verifying the Classic Market…")
    build_market(installation)
    installation.verified_market_binary()


def _prepare_native(installation, donor, skip_market, progress):
    from .lu_linux_native import _check_ca, _run
    from .linux_static_data import prepare_world_data
    root = installation.root
    env = setup_environment(root, installation.server_environment())
    for name in ("RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER", "CARGO_TARGET_DIR"):
        env.pop(name, None)
    node = _node(installation, env)

    def prepare_server():
        _build_market(installation, env, progress)
        _check_ca(installation, donor, env)

    prepare_world_data(installation, donor, env, progress, prepare_server=prepare_server)
    store = root / "_local/gameStore"
    _run([node, "server/src/gameStore/startupSharedStore.js", store/"gamestore.sqlite"], root, env)
    _run([node, "tools/moon-data/generate-moon-composition-pack.js", "--if-missing",
          "--out", store/"moon-compositions.json"], root, dict(env, EVEJS_GAMESTORE_DATA_DIR=str(store/"data")))
    if skip_market:
        return
    progress("Creating the new Classic Market for Jita and New Caldari…")
    from .market_rebuild import _verify
    from .market_fork import _definitions
    book = root / "externalservices/market-server/data/generated/market.sqlite"
    _check(not any(os.path.lexists(str(book)+suffix) for suffix in ("", "-wal", "-shm", "-journal")),
           "This world already contains Market data. Nothing was replaced.")
    command = ["cargo", "run", "--release", "--locked", "--jobs", "2", "--manifest-path",
               "Cargo.toml", "--", "--config", "config/market-seed.local.toml",
               "build", "--preset", "jita_new_caldari"]
    # Cargo hard-links its binaries inside target/. Keep that disposable
    # tree out of the installation and its paired data backups.
    with tempfile.TemporaryDirectory(prefix=".seed-", dir=root.parent) as output:
        _run(command, root/"tools/market-seed", dict(env, CARGO_TARGET_DIR=output), 3600)
    _verify(book, _definitions({"root": str(root), "version": installation.version}), "jita_new_caldari")


def _prepare_docker(installation, donor, project, skip_market, progress):
    from .runtime.docker_cli import DockerCommandRunner
    from .runtime.docker_compose import ComposeTarget, ComposeInspector
    from .lu_docker import DockerClient, _require_local_docker
    from .lu_docker_records import prepare_records
    from .lu_stopped_volume import pinned
    root = installation.root
    _check(stock.PROJECT.fullmatch(project) and ":" not in str(root), "Choose a new local Classic Docker project.")
    compose = root / "compose.yaml"
    original = stock._stock(root, "compose.yaml", installation.version, project)
    prepared = stock._compose(original, project, cdn_port=donor.cdn_port)
    # This is still the freshly verified project. Bind a previously prepared
    # Classic client to its original CDN profile before creating any resources.
    if compose.read_bytes() != prepared:
        from .lu_installation import _check_plain
        _check_plain(compose)
        _check(compose.stat().st_nlink == 1, "The Classic Compose file is shared.")
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as staged:
            staged.write(prepared)
        try:
            _check(stock._stock(root, "compose.yaml", installation.version, project) == original,
                   "The Classic Compose file changed.")
            os.replace(staged.name, compose)
        finally:
            Path(staged.name).unlink(missing_ok=True)
    target = ComposeTarget(compose, root, project)
    runner = pinned(DockerCommandRunner(), target)
    _require_local_docker(runner, root)
    prefix = ("compose", "--project-directory", str(root), "-p", project, "-f", str(compose))
    _check(not runner.run(("ps", "-aq", "--filter", "label=com.docker.compose.project="+project), cwd=root).stdout.strip(),
           "This Docker project already exists. Keep its volumes and use a new playthrough.")
    for suffix in ("data", "logs"):
        _check(not runner.run(("volume", "ls", "-q", "--filter", f"name=^{project}-{suffix}$"), cwd=root).stdout.strip(),
               "A Classic data volume already exists. Nothing was replaced.")
    _check(not runner.run(("image", "ls", "-q", "--filter", "reference="+project+"-local"), cwd=root).stdout.strip(),
           "The new Docker image name is already in use.")
    _check(not runner.run(("network", "ls", "-q", "--filter", f"name=^{project}-net$"), cwd=root).stdout.strip(),
           "The new Docker network name is already in use.")
    prepare_records(root, DockerClient(donor.client, donor.root, donor.cdn_port), progress)
    from .classic_docker_update import prepare_docker_defaults
    prepare_docker_defaults(root, installation.version)
    _check(ComposeInspector(runner).preflight(target).ok, "Check the selected local Docker project and Compose.")
    progress("Building the Classic Docker image…")
    runner.run((*prefix, "build", "init"), cwd=root, timeout=3600)
    progress("Preparing the Classic game database…")
    runner.run((*prefix, "run", "--rm", "--no-deps", "-T", "init"), cwd=root, timeout=2100)
    if not skip_market:
        progress("Creating the new Classic Market…")
        runner.run((*prefix, "run", "--rm", "--no-deps", "-T", "market-tools",
                    "rebuild", "v1", "--preset", "jita_new_caldari"), cwd=root, timeout=1800)


def install(request, progress):
    """An existing played world is never treated as an empty setup target."""
    from .linux_maintenance import LinuxSetupMode, assert_maintenance_stopped, LinuxMaintenanceRequest, LinuxMaintenanceAction
    from .linux_client import client_launch_lock, require_client_trust, require_client_patches, require_prefix
    from .mod_lifecycle_lock import acquire_mod_lifecycle_lease
    from .lu_linux_native import _client_config, _write
    from .lu_docker import _prepare_proton_ca, DockerClient
    from .edition_saves import require_stock
    from .lu_linux_client import plan
    from .lu_inputs import InstallationInputs
    root = request.root
    _check(isinstance(root, Path) and root.is_absolute() and root.resolve() == root and root.name,
           "Choose the Classic server folder.")
    _check(request.version in stock.RELEASES, "Choose a supported Classic release.")
    if request.mode == LinuxSetupMode.INSTALL and request.docker and not request.project:
        request = replace(request, project="evejs-"+uuid4().hex)
    _check(bool(request.project) == request.docker, "Check the selected Classic backend.")
    with client_launch_lock(timeout_seconds=1):
        stop = LinuxMaintenanceRequest(LinuxMaintenanceAction.UPDATE, root)
        assert_maintenance_stopped(stop)
        if request.mode == LinuxSetupMode.INSTALL:
            if request.extracted is not None:
                plan(InstallationInputs(client_path=str(request.source_client), extracted=request.extracted),
                     "docker" if request.docker else "linux_native", root)
            _create(request, root, progress)
        elif os.path.lexists(root / ".evejs-linux.conf"):
            require_stock(dict(evejs_root=str(root)))
            with acquire_mod_lifecycle_lease(root):
                current = LinuxInstallation.load(root)
                assert_maintenance_stopped(stop)
                require_client_patches(current)
                require_client_trust(current)
                if request.mode == LinuxSetupMode.PREFIX:
                    require_prefix(current)
                else:
                    _build_market(current, setup_environment(root, current.server_environment()), progress)
                return "Verified the selected Classic installation and its client."
        _check(request.mode in (LinuxSetupMode.INSTALL, LinuxSetupMode.PREPARE), "Choose a prepared Classic installation.")
        stock._verify(root, request.project, request.version)
        with acquire_mod_lifecycle_lease(root):
            assert_maintenance_stopped(stop)
            donor = _client(request, root, progress)
            installed = replace(donor, root=root, version=request.version)
            with acquire_mod_lifecycle_lease(donor.root):
                require_client_patches(installed)
                assert_maintenance_stopped(stop)
                if request.project:
                    _prepare_proton_ca(root, DockerClient(donor.client, donor.root, donor.cdn_port))
                    _prepare_docker(installed, donor, request.project, request.skip_market, progress)
                else:
                    _prepare_native(installed, donor, request.skip_market, progress)
                    _prepare_proton_ca(root, DockerClient(donor.client, donor.root, donor.cdn_port))
                require_client_trust(installed)
                _write(root / ".evejs-linux.conf", _client_config(installed))
                _check(LinuxInstallation.load(root) == installed, "The saved Classic installation paths changed.")
    return f"Classic setup complete. Select {root} to use the new playthrough."
