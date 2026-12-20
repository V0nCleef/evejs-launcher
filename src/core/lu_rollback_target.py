"""Read the candidate for a single LU rollback. Never open or change either save."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4

from .living_universe import inspect_path
from .lu_archive_review import _identity, _object, _read
from .lu_numbered_receipt import snapshot

CHANGED = "The rollback target changed or could not be verified. Refresh the selection and review it again."
MISSING = "No completed update is available to roll back."
RESULT = "The restored version could not be verified. Keep the installation and its backups. Check the update log."
_BASE = "_backup/lu-data"
_NAME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}-pre-update(?:-[0-9]+)?")


@dataclass(frozen=True)
class Target:
    name: str
    identity: tuple
    restore: tuple = ()
    setup_digest: str | None = None


def _require(ok):
    if not ok:
        raise ValueError(CHANGED)


def _document(root, rel):
    raw, file_id = _read(inspect_path(root, rel), 64 * 1024 * 1024)
    data = _object(raw)
    _require(type(data.get("format")) is int and data["format"] == 1)
    return data, (file_id, hashlib.sha256(raw).digest())


def _stamp(data):
    from .lu_world_update import VERSION
    bundle, level = data["bundle"], data["worldDataLevel"]
    lu, commit, version = data["luRelease"], data.get("commit"), data["evejsVersion"]
    _require(type(bundle) is int and bundle >= 0 and type(level) is int and level >= 0)
    _require(isinstance(version, str) and version and version.isprintable())
    _require(lu is None and not bundle or VERSION.fullmatch(lu))
    _require(commit is None or re.fullmatch("[0-9a-f]{40}", commit))
    return version, lu, bundle, level, commit


def _installed(root):
    from .lu_world_update import read_world_version
    version = read_world_version(root)
    # A launcher download can carry a source commit even when the vendor
    # considers it an unstamped bundle 0. Check the setup receipt separately.
    return (version.evejs, version.lu, version.bundle, version.world_data_level,
            version.commit if version.bundle else None)


def _latest(root):
    # Match the vendor's primary, complete, committed and still-effective
    # pre-update points. Named undo enforces newest again under its run lock.
    parent = inspect_path(root, _BASE, directory=True)
    points = []
    for path in parent.iterdir():
        name = path.name
        if not _NAME.fullmatch(name):
            continue
        folder = _identity(path)
        key = _BASE + "/" + name
        try:
            manifest, manifest_id = _document(root, key + "/manifest.json")
            program, program_id = _document(root, key + "/program.json")
        except FileNotFoundError:
            # Do not silently select an older backup after a partial removal.
            raise ValueError(CHANGED) from None
        _require(manifest["kind"] == "pre-update" and manifest["name"] == name)
        _require(isinstance(manifest["entries"], list) and manifest["entries"])
        for flag in ("committed", "rolledBack", "undone"):
            _require(type(program.get(flag, False)) is bool)
        if not program.get("committed") or program.get("rolledBack") or program.get("undone"):
            continue
        when = datetime.strptime(manifest["createdAt"], "%Y-%m-%dT%H:%M:%S.%fZ")
        _require(_identity(path) == folder)
        points.append((when, name, (folder, manifest_id, program_id),
                       _stamp(program["to"]), _stamp(program["from"]), program))
    return max(points, default=None)


def native(root):
    from .lu_world_update import recovery_pending
    try:
        folder = _identity(root)
        _require(not recovery_pending(root))
        try:
            inspect_path(root, _BASE, directory=True)
        except FileNotFoundError:
            raise ValueError(MISSING) from None
        point = _latest(root)
        if point is None:
            raise ValueError(MISSING)
        _, name, files, current, previous, program = point
        receipt = snapshot(root)
        expected = None
        if receipt is not None:
            from .lu_installation import RECEIPT_FILE
            if program.get("dataMigration") is True:
                _require(current == previous and program["files"] == [])
                expected = hashlib.sha256(receipt.raw).hexdigest()
            else:
                row, = [item for item in program["files"] if item["path"] == RECEIPT_FILE]
                saved, _ = _read(inspect_path(root, f"{_BASE}/{name}/program/{RECEIPT_FILE}"), 65536)
                expected = hashlib.sha256(saved).hexdigest()
                _require(len(saved) == row["size"] and expected == row["sha256"])
        _require(_installed(root) == current and _identity(root) == folder)
        return Target(name, (folder, files, current, receipt), previous, expected)
    except (OSError, KeyError, TypeError, RecursionError, ValueError) as error:
        if str(error) == MISSING:
            raise
        raise ValueError(CHANGED) from error


def restored(root, target):
    try:
        _require(_identity(root) == target.identity[0] and _installed(root) == target.restore)
        if target.setup_digest is not None:
            receipt = snapshot(root)
            _require(receipt is not None and hashlib.sha256(receipt.raw).hexdigest() == target.setup_digest)
    except (OSError, TypeError, ValueError, RecursionError) as error:
        raise ValueError(RESULT) from error


_PAIR = r"""
const fs = require('node:fs');
const hash = require('node:crypto').createHash('sha256');
function stamp(name, directory, optional) {
    let s;
    try { s = fs.lstatSync(name, {bigint: true}); }
    catch (e) {
        if (!optional || e.code !== 'ENOENT') throw e;
        hash.update(name + '=none\n');
        return;
    }
    if (!s.ino || (directory ? !s.isDirectory() : !s.isFile() || s.nlink !== 1n || (!optional && !s.size)))
        throw Error('Missing or redirected storage');
    hash.update(name + '=' + [s.dev, s.ino, s.ctimeNs, s.mtimeNs, s.size].join(',') + '\n');
}
for (const root of ['/current', '/previous']) {
    stamp(root, true, false);
    for (const [dir,file] of [['gameStore','gamestore'], ['market','market']]) {
        stamp(root+'/'+dir, true, false);
        const base=root+'/'+dir+'/'+file+'.sqlite';
        for (const ext of ['', '-wal', '-shm', '-journal']) stamp(base+ext,false,!!ext);
    }
}
console.log(hash.digest('hex'));
"""


def _generation(runner, source, destination, expected_image):
    """Bind the host to two stopped, local volume generations, including sidecars."""
    from .lu_docker import DATA_ROOT
    from .lu_docker_update import _ISOLATED_JOB, _image_id
    def descriptor(world):
        def parse(raw):
            desc = _object(raw)
            labels = desc["Labels"]
            _require(desc["Name"] == world.volume and desc["Driver"] == desc["Scope"] == "local"
                     and desc.get("Options") in ({}, None) and desc["CreatedAt"] and desc["Mountpoint"]
                     and labels["com.docker.compose.project"] == world.project
                     and labels["com.docker.compose.volume"] == "world")
            return hashlib.sha256(json.dumps(desc, sort_keys=True).encode()).digest()
        return runner.run_parsed(("volume", "inspect", "--format", "{{json .}}", world.volume),
                                 cwd=source.root, parser=parse)
    def engine():
        value = runner.run(("info", "--format", "{{.OSType}}|{{.ID}}"), cwd=source.root).stdout.strip()
        _require(re.fullmatch(r"linux\|[A-Za-z0-9:-]{12,128}", value))
        return value
    _require(source.volume != destination.volume)
    host = engine()
    _require(_image_id(runner, destination) == expected_image)
    before = descriptor(source), descriptor(destination)
    for world in (source, destination):
        world.require_offline(runner)
    # One short, isolated stat pass. No database open, image pull, network,
    # anonymous data volume or write access to either playthrough.
    args = (*_ISOLATED_JOB, "--user", "0:0", "--cap-add", "DAC_OVERRIDE", "--memory", "256m",
            "--label", "evejs.lu.rollback.review=" + uuid4().hex,
            "--tmpfs", DATA_ROOT + ":rw,noexec,nosuid,nodev,size=1m",
            "--mount", f"type=volume,source={source.volume},target=/current,readonly,volume-nocopy",
            "--mount", f"type=volume,source={destination.volume},target=/previous,readonly,volume-nocopy",
            "--entrypoint", "node", expected_image, "-e", _PAIR)
    proof = runner.run_parsed(args, cwd=source.root, parser=str.strip, timeout=30)
    _require(re.fullmatch("[0-9a-f]{64}", proof) and engine() == host
             and before == (descriptor(source), descriptor(destination)))
    return host, before, proof


def docker(updater, runner=None):
    from .lu_installation import resolve_linux_parent, load_download
    from .lu_docker_inputs import mounted_identity
    from .lu_docker_update import _existing_world, _IMAGE_ID, _require_local, DockerCommandRunner
    from .lu_world_update import read_world_version
    try:
        root = updater.root
        settings = updater.settings
        previous = resolve_linux_parent(Path(settings["lu_docker_previous_root"]))
        image = settings["lu_docker_previous_image"]
        _require(previous.is_absolute() and ".." not in previous.parts and previous.parent == root.parent
                 and previous != root and _IMAGE_ID.fullmatch(image) and not updater.interrupted)
        def identity(world):
            path = world.root
            return (path, world.project, world.volume, mounted_identity(path), load_download(path).commit,
                    read_world_version(path))
        source, destination = _existing_world(root), _existing_world(previous)
        pair = identity(source), identity(destination)
        runner = runner or _require_local(DockerCommandRunner(), root)
        proof = _generation(runner, source, destination, image)
        _require(pair == (identity(source), identity(destination)))
        return Target(str(previous), (updater.profile_id, image, pair, proof))
    except (OSError, KeyError, TypeError, RuntimeError, ValueError) as error:
        raise ValueError(CHANGED) from error

