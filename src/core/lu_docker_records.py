"""Build-specific, world-local inputs for LU's Docker database creator."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

from .host import IS_LINUX, external_process_environment
from .living_universe import inspect_path
from .lu_archive_review import _object
from .lu_installation import _check_plain, _publish_new, _stage_identity, setup_environment
from .lu_setup_pair import BUILD

RECORDS = "_local/client-records"
CONTAINER_RECORDS = "/opt/evejs-client-records"
ENV_KEY = "EVEJS_CLIENT_RECORDS_ROOT"
_INVALID = "The exported EVE client records are incomplete or do not match build " + BUILD + "."
_LIMIT = 2 * 1024**3


def _need(condition):
    if not condition:
        raise ValueError(_INVALID)


def _file(path, limit):
    st = path.lstat()
    _need(stat.S_ISREG(st.st_mode) and not getattr(st, "st_file_attributes", 0) & 1024
          and st.st_nlink == 1 and 0 < st.st_size <= limit)
    return st.st_size


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_records(root, folder, client=None):
    """Match the release dataset list, every file's size/hash and the selected client."""
    _check_plain(folder)
    _need(folder.is_dir())
    datasets = inspect_path(root, "tools/DatabaseCreator/client-record-datasets.json")
    _file(datasets, 65536)
    keys = json.loads(datasets.read_bytes())
    _need(isinstance(keys, list) and keys and all(isinstance(k, str) and
          re.fullmatch(r"[a-zA-Z0-9_-]+", k) for k in keys))
    expected = {name + ".jsonl" for name in keys}
    expected.update(("_sde.jsonl", "code.sha256", "fighter-bindings.json", "probe-contracts.json",
                     "skinr-contracts.json", "resources.json"))
    manifest = folder / "records.json"
    _file(manifest, 1024**2)
    raw = manifest.read_bytes()
    info = _object(raw)
    _need(info.get("version") == 1 and info.get("build") == int(BUILD))
    files = info.get("files")
    _need(isinstance(files, dict) and set(files) == expected
          and {p.name for p in folder.iterdir()} == expected | {"records.json"})
    remaining = _LIMIT
    for name in sorted(expected):
        path = folder / name
        size = _file(path, remaining)
        remaining -= size
        row = files[name]
        _need(isinstance(row, dict) and row.get("size") == size and row.get("sha256") == _digest(path))
    _file(folder / "_sde.jsonl", 4096)
    _need(_object((folder / "_sde.jsonl").read_bytes()).get("clientBuild") == int(BUILD))
    _file(folder / "code.sha256", 128)
    code = (folder / "code.sha256").read_text("ascii").strip()
    _need(re.fullmatch("[a-f0-9]{64}", code))
    if client is not None:
        _need(code == _digest(client / "code.ccp"))
    return hashlib.sha256(raw).hexdigest()


def records_dir(root):
    parent = root / RECORDS
    _check_plain(parent.parent)
    _check_plain(parent)
    _need(parent.is_dir() and {p.name for p in parent.iterdir()} == {BUILD})
    folder = parent / BUILD
    _check_plain(folder)
    _need(folder.is_dir())
    return folder


def _copy_records(root, source, destination, client=None):
    fingerprint = validate_records(root, source, client)
    destination.mkdir()
    for path in source.iterdir():
        _file(path, _LIMIT)
        with path.open("rb") as reader, (destination / path.name).open("xb") as writer:
            shutil.copyfileobj(reader, writer, 1024 * 1024)
    _need(validate_records(root, destination, client) == fingerprint)


def inherit_records(source, candidate):
    old = records_dir(source)
    (candidate / RECORDS).mkdir()
    _copy_records(candidate, old, candidate / RECORDS / BUILD)
    _allow_container_read(candidate / RECORDS)


def _allow_container_read(data):
    if IS_LINUX:
        # The unprivileged container user must be able to read a copied export
        # even when the host uses umask 077. No changes to the original cache.
        data.chmod(0o755)
        (data / BUILD).chmod(0o755)
        for path in (data / BUILD).iterdir():
            path.chmod(0o644)


def windows_python():
    """Find a working interpreter before starting a potentially long image build."""
    for executable, flags in (("py.exe", ["-3"]), ("python.exe", [])):
        python = shutil.which(executable)
        if not python or (Path(python).parent.name.lower() == "windowsapps" and not Path(python).stat().st_size):
            continue
        command = [python, *flags, "-E", "-s", "-B"]
        try:
            result = subprocess.run(
                [*command, "-c", "import sys; sys.exit(0 if sys.version_info >= (3,10) and sys.maxsize > 2**32 else 1)"],
                cwd=Path.home(), env=external_process_environment(), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return command
    raise ValueError("Install 64-bit Python 3.10 or later for the EVE client export, then check files again.")


def _windows_export(root, client, output):
    # Same extractor as CreateDatabase.bat --export-client-records. No shell, SDE or server.
    script = inspect_path(root, "tools/DatabaseCreator/extract-setup-datasets.py")
    env = setup_environment(root, external_process_environment())
    args = [*windows_python(), str(script), "--client-root", str(client.path.parent),
            "--build", BUILD, "--output", str(output)]
    try:
        result = subprocess.run(args, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=1800,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("The EVE client record export timed out. Check the client cache and retry.") from exc
    if result.returncode:
        reason = result.stderr.decode("utf8", "replace").strip().splitlines()
        raise ValueError("Client record export failed. Check 64-bit Python 3.10+ and the copied EVE cache. "
                         + (reason[-1][:240] if reason else f"Extractor exit {result.returncode}."))


def _linux_export(root, client, output, scratch):
    from .linux_installation import LinuxInstallation
    from .linux_maintenance import download_setup_bundle
    from .lu_linux_native import _run, STATIC

    donor = LinuxInstallation.load(client.setup_root)
    _need(donor.client == client.path and str(donor.build) == BUILD)
    # Copy only the matching export. A Docker relabel must never touch a shared cache.
    for parent in (donor.root / RECORDS, Path.home() / ".local/share/evejs-linux/client-records"):
        cached = parent / BUILD
        if not cached.is_dir():
            continue
        try:
            _check_plain(parent)
            validate_records(root, cached, client.path)
        except (ValueError, OSError):
            continue
        _copy_records(root, cached, output, client.path)
        return
    tools = donor.root / ".evejs-linux-tools"
    if not (tools / STATIC).is_file() or not (tools / "tools/winpy-runner.py").is_file():
        tools = download_setup_bundle()
    # Use only the pinned Linux Setup export function. Its full prepare command also
    # downloads the SDE, which the official Docker init already handles.
    from .linux_maintenance import SETUP_TOOL_HASHES
    isolated = scratch / "tools"
    (isolated / "tools").mkdir(parents=True)
    for name in (STATIC, "tools/winpy-runner.py"):
        original = inspect_path(tools, name)
        dest = isolated / name
        shutil.copyfile(original, dest)
        _need(_digest(dest) == SETUP_TOOL_HASHES[name])
    share = scratch / "export"
    env = setup_environment(root, donor.server_environment())
    env["EVEJS_LINUX_SHARE"] = str(share)
    extract = ("import runpy,sys; from pathlib import Path; "
               "tool,root,build,proton,prefix,steam,cache=sys.argv[1:]; "
               "runpy.run_path(tool)['extract_with_proton'](Path(root),int(build),proton,Path(prefix),steam,Path(cache))")
    _run(["python3", "-I", "-B", "-c", extract, isolated / STATIC, root, BUILD, donor.proton,
          donor.prefix, donor.steam, donor.cache], root, env, timeout=3300)
    (share / "client-records" / BUILD).rename(output)


def prepare_records(root, client, progress):
    parent = root / RECORDS
    _check_plain(parent.parent)
    parent.parent.mkdir(exist_ok=True)
    _check_plain(parent)
    if os.path.lexists(parent):
        progress("Verifying this world's EVE client records…")
        validate_records(root, records_dir(root), client.path)
        return
    progress("Exporting matching EVE client records for Docker. This may take a few minutes…")
    with tempfile.TemporaryDirectory(prefix=".client-export-", dir=parent.parent) as temp:
        scratch = Path(temp)
        identity = _stage_identity(scratch)
        data = scratch / "records"
        data.mkdir()
        output = data / BUILD
        if IS_LINUX:
            _linux_export(root, client, output, scratch)
        else:
            _windows_export(root, client, output)
        validate_records(root, output, client.path)
        _allow_container_read(data)
        _publish_new(data, parent, identity)
