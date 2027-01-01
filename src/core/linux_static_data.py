"""Build the Linux world with the server's own data format and the user's EVE files.

The installer, validation and process control live here. The Windows-only
record reader runs under the selected Proton using the Python runtime shipped
in our Linux archive. Only CCP game data can be downloaded by this module.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
import re
import shutil
import ssl
import stat
import sys
import tempfile
from urllib.error import URLError
from urllib.request import urlopen
import zipfile

from ..updater.tls import update_ssl_context
from .linux_installation import LinuxSetupError, file_sha256, read_json
from .linux_process import run_bounded
from .living_universe import inspect_path
from .lu_installation import _check_plain, setup_environment
from .lu_setup_pair import BUILD

PYTHON_ARCHIVE = "python-3.10.11-embed-amd64.zip"
PYTHON_DIGEST = "608619f8619075629c9c69f361352a0da6ed7e62f83a0e19c63e0ea32eb7629d"
SDE_ARCHIVE = "3720952"
SDE_NAME = f"eve-online-static-data-{SDE_ARCHIVE}-jsonl.zip"
SDE_URL = f"https://developers.eveonline.com/static-data/tranquility/{SDE_NAME}"
SDE_DIGEST = "67c37d1149df4bb4187edf07dc99ead3623d6daa76338afa346c8f424b892b73"


def _require(ok, problem):
    if not ok:
        raise LinuxSetupError(problem)


def runtime_archive():
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "runtime" / PYTHON_ARCHIVE
    return Path(__file__).resolve().parents[2] / ".qa" / "runtime" / PYTHON_ARCHIVE


def install_node_dependencies(installation, environment):
    """Prefer the selected Node distribution's matching headers on offline setups."""
    server = installation.root / "server"
    env = dict(environment)
    home = installation.node.parent.parent
    header = home / "include/node/node_version.h"
    if header.is_file() and (home/"include/node/common.gypi").is_file():
        version = run_bounded([str(installation.node), "--version"], env=env, cwd=server, timeout=15).strip()
        text = header.read_text(encoding="utf-8")
        digits = [re.search(r"(?m)^#define NODE_" + name + r"_VERSION\s+(\d+)", text)
                  for name in ("MAJOR", "MINOR", "PATCH")]
        if all(digits) and version == "v" + ".".join(d[1] for d in digits):
            env.update(npm_config_nodedir=str(home), npm_package_config_node_gyp_nodedir=str(home))
    run_bounded(["npm", "ci", "--omit=dev", "--no-audit", "--no-fund"], cwd=server, env=env,
                timeout=1800, limit=4*1024**2)
    # Compiling successfully for a different Node ABI cannot make a server ready.
    run_bounded([str(installation.node), "-e",
                 "const DB=require('better-sqlite3');const db=new DB(':memory:');"
                 "db.prepare('SELECT 1').get();db.close()"], cwd=server, env=env, timeout=30)


def _unpack(archive, digest, destination, maximum):
    """Both approved archives contain only top-level files."""
    _require(archive.is_file() and not archive.is_symlink() and archive.stat().st_size <= maximum
             and file_sha256(archive) == digest,
             f"Missing or invalid {archive.name}. Restore the verified archive and retry.")
    destination.mkdir(mode=0o700)
    try:
        with zipfile.ZipFile(archive) as z:
            entries = z.infolist()
            _require(0 < len(entries) <= 1024 and sum(i.file_size for i in entries) <= maximum,
                     "Unexpected size for the setup data.")
            for entry in entries:
                name = entry.filename
                _require(name not in ("", ".", "..") and not any(c in name for c in "/\\:")
                         and not stat.S_ISLNK(entry.external_attr >> 16),
                         "Unexpected file in the setup data.")
                with z.open(entry) as source, (destination / name).open("xb") as out:
                    shutil.copyfileobj(source, out, length=1024**2)
    except zipfile.BadZipFile as exc:
        raise LinuxSetupError(f"Damaged archive {archive.name}.") from exc


# pythonw does not attach a terminal in Wine. Use a private, per-run completion
# record to distinguish a successful extraction from Proton exiting early.
_EXTRACT = """import contextlib, pathlib, runpy, sys, traceback
log, status, script = map(pathlib.Path, sys.argv[1:4])
sys.argv = sys.argv[3:]
sys.path.insert(0, str(script.parent))
with log.open('x', encoding='utf-8') as stream, contextlib.redirect_stderr(stream), contextlib.redirect_stdout(stream):
    try:
        runpy.run_path(str(script), run_name='__main__')
    except BaseException:
        traceback.print_exc()
        raise SystemExit(1)
status.write_bytes(b'complete')
"""


def export_records(root, installation, output, scratch):
    """Extract on a cold machine. Never run or source a previous setup program."""
    from .linux_client import wine_path
    from .lu_docker_records import validate_records
    script = inspect_path(root, "tools/DatabaseCreator/extract-setup-datasets.py")
    _require(str(installation.build) == BUILD and not os.path.lexists(output),
             "Use an empty export folder and the matching EVE client.")
    _require((installation.cache / "tq").resolve(strict=True) == installation.client,
             "The selected cache must contain the same tq folder as the client.")
    runtime = scratch / "runtime"
    _unpack(runtime_archive(), PYTHON_DIGEST, runtime, 32 * 1024**2)
    runner = runtime / "export.py"
    runner.write_text(_EXTRACT, encoding="utf-8")
    log = scratch / "extract.log"
    marker = scratch / "extract.done"
    # Isolate this short-lived reader from any played Proton prefix.
    prefix = scratch / "reader-prefix"
    prefix.mkdir(mode=0o700)
    env = setup_environment(root, installation.server_environment())
    for name in ("WINEPREFIX", "DISPLAY", "WAYLAND_DISPLAY", "PYTHONSTARTUP", "WINEDLLOVERRIDES"):
        env.pop(name, None)
    env.update(STEAM_COMPAT_DATA_PATH=str(prefix),
               STEAM_COMPAT_CLIENT_INSTALL_PATH=str(installation.steam),
               STEAM_COMPAT_APP_ID="0", SteamAppId="0", SteamGameId="0", WINEDEBUG="-all",
               PROTON_USE_WOW64="1")
    # Proton's normal game path starts steam.exe. It can remain alive
    # indefinitely after a headless export. Initialize the private prefix,
    # then run the reader directly without the game-session wrapper.
    args = [str(installation.proton), "runinprefix", str(runtime / "pythonw.exe"), wine_path(runner),
            wine_path(log), wine_path(marker), wine_path(script), "--client-root",
            wine_path(installation.cache), "--build", BUILD, "--output", wine_path(output)]
    try:
        run_bounded([str(installation.proton), "getcompatpath", str(runtime)],
                    cwd=runtime, env=env, timeout=120, limit=2*1024**2)
        mapping = prefix / "pfx/dosdevices/z:"
        _require(mapping.is_symlink() and mapping.resolve(strict=True) == Path("/"),
                 "The Proton reader could not map the local game files.")
        run_bounded(args, cwd=runtime, env=env, timeout=3000, limit=2*1024**2)
        _require(marker.is_file() and not marker.is_symlink() and marker.stat().st_size == 8
                 and marker.read_bytes() == b"complete", "The EVE data reader did not complete.")
        validate_records(root, output, installation.client)
    except (OSError, RuntimeError, ValueError) as exc:
        detail = str(exc)[-300:]
        if log.is_file() and not log.is_symlink():
            with log.open("rb") as stream:
                stream.seek(max(0, log.stat().st_size - 1536))
                lines = stream.read(1536).decode("utf-8", "replace").strip().splitlines()
            if lines:
                detail = lines[-1][-300:]
        raise LinuxSetupError("Proton could not read the EVE records. Check Proton and the full ResFiles cache. "
                              + detail) from exc


def _download_sde(archive):
    try:
        context = update_ssl_context()
    except OSError as exc:
        raise LinuxSetupError("Could not load trusted certificates for CCP game data. "
                              "Check the system CA bundle and SSL_CERT_FILE / SSL_CERT_DIR, then retry.") from exc
    try:
        with urlopen(SDE_URL, timeout=90, context=context) as response, archive.open("xb") as out:
            total = 0
            while chunk := response.read(1024**2):
                total += len(chunk)
                _require(total <= 160 * 1024**2, "Unexpected CCP archive size.")
                out.write(chunk)
    except (URLError, ssl.SSLError) as exc:
        reason = exc.reason if isinstance(exc, URLError) else exc
        if not (isinstance(reason, ssl.SSLCertVerificationError)
                or getattr(reason, "reason", None) == "CERTIFICATE_VERIFY_FAILED"):
            raise
        overrides = [key for key in ("SSL_CERT_FILE", "SSL_CERT_DIR") if key in os.environ]
        logging.getLogger(__name__).warning(
            "CCP game data certificate rejected for developers.eveonline.com (verify_code=%s, CA overrides=%s)",
            getattr(reason, "verify_code", "unknown"), ",".join(overrides) or "none")
        hint = " Check " + " and ".join(overrides) + "." if overrides else ""
        raise LinuxSetupError("Could not verify the HTTPS certificate while downloading CCP game data "
                              "from developers.eveonline.com. Check your clock, system CA certificates "
                              "and any HTTPS proxy." + hint + " Then retry setup.") from exc


def _sde(installation, scratch):
    root = installation.root
    recipe = inspect_path(root, "tools/DatabaseCreator/CreateDatabase.bat")
    _require(recipe.stat().st_size < 512 * 1024, "Invalid EveJS data settings.")
    settings = recipe.read_text(encoding="utf-8-sig")
    for key, value in (("SDE_BUILD", BUILD), ("SDE_ARCHIVE_BUILD", SDE_ARCHIVE), ("CLIENT_BUILD", BUILD)):
        _require(re.findall(r'(?im)^\s*set\s+"?' + key + r'=(\d+)"?\s*$', settings) == [value],
                 "This EveJS release needs a different EVE data build.")
    archive = root / "_local/downloads/sde" / SDE_NAME
    for folder in (archive.parent.parent, archive.parent):
        _check_plain(folder)
    if not os.path.lexists(archive):
        archive = scratch / SDE_NAME
        _download_sde(archive)
    destination = scratch / "sde"
    _unpack(archive, SDE_DIGEST, destination, 1024**3)
    return destination


def _validate_sde(installation, destination, env):
    root = installation.root
    validator = inspect_path(root, "tools/DatabaseCreator/validate-sde-directory.js")
    run_bounded([str(installation.node), str(validator), "--stamp", str(destination), SDE_ARCHIVE, BUILD],
                cwd=root, env=env, timeout=120)


def refresh_classic_data(installation, env):
    """Run on the uncommitted Classic copy only, before the Linux folder exchange."""
    from .lu_docker_records import RECORDS, validate_records
    root = installation.root
    local = inspect_path(root, "_local", directory=True)
    store = inspect_path(root, "_local/gameStore", directory=True)
    script = inspect_path(root, "tools/Maintenance/refresh-static-data.js")
    records = root / RECORDS / BUILD
    with tempfile.TemporaryDirectory(dir=local, prefix=".refresh-classic-") as name:
        work = Path(name)
        sde = _sde(installation, work)
        _validate_sde(installation, sde, env)
        _check_plain(records.parent)
        if not os.path.lexists(records):
            records.parent.mkdir(mode=0o700, exist_ok=True)
            export_records(root, installation, records, work)
        validate_records(root, records, installation.client)
        child = dict(env, EVEJS_CLIENT_RECORDS_ROOT=str(records.parent))
        child.pop("EVEJS_DATABASE_CLIENT_ROOT", None)
        args = [str(installation.node), "--max-old-space-size=8192", str(script),
                "--store-root", str(store), "--sde-dir", str(sde)]
        run_bounded([*args, "--force"], cwd=root, env=child, timeout=3600, limit=4*1024**2)
        run_bounded([*args, "--check"], cwd=root, env=child, timeout=120)


def prepare_world_data(installation, donor, env, progress, *, prepare_server):
    from .lu_docker_records import _linux_export, validate_records, RECORDS
    from .lu_docker import DockerClient
    root = installation.root
    local = inspect_path(root, "_local", directory=True)
    records = root / RECORDS / BUILD
    store = local / "gameStore"
    _require(str(installation.build) == BUILD and not os.path.lexists(store),
             "Select a fresh world and its matching EVE client.")
    progress("Getting and verifying CCP game data for EVE build " + BUILD + "…")
    with tempfile.TemporaryDirectory(dir=local, prefix=".prepare-") as name:
        work = Path(name)
        # A failed download must leave no npm or Market build outputs blocking a retry.
        sde = _sde(installation, work)
        prepare_server()
        _require(not os.path.lexists(store), "Expected a fresh world. Existing game data was left untouched.")
        _validate_sde(installation, sde, env)
        if not os.path.lexists(records.parent):
            records.parent.mkdir(mode=0o700)
            progress("Reading EVE client records. A first export through Proton may take a few minutes…")
            _linux_export(root, DockerClient(donor.client, donor.root, donor.cdn_port), records, work)
        _check_plain(records.parent)
        validate_records(root, records, donor.client)
        progress("Building the game database from the verified records…")
        creator = inspect_path(root, "tools/DatabaseCreator/database-creator.js")
        args = [str(installation.node), "--max-old-space-size=8192", str(creator),
                "--sde-dir", str(sde), "--out", str(store/"data"), "--build", BUILD,
                "--sde-url", SDE_URL, "--client-build", BUILD, "--client-records", str(records)]
        run_bounded(args, cwd=root, env=env, timeout=2400, limit=4*1024**2)
    _require(read_json(store/"manifest.json", limit=8*1024**2).get("clientBuild") == int(BUILD),
             "Static data did not match the selected client.")
