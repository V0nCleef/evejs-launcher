"""Prepare a dedicated Linux client from extracted EVE files, without a Classic server."""
from dataclasses import dataclass, replace
import os
from pathlib import Path
import shutil
import sys

from .discovery import resolve_client_tq_path
from .linux_installation import LinuxInstallation, LinuxSetupError
from .lu_destination import empty_folder
from .lu_installation import resolve_linux_parent
from .lu_setup_pair import BUILD, VERSION


@dataclass(frozen=True)
class ExtractedClient:
    destination: str
    steam: str
    proton: str


def steam_paths():
    """Suggest conventional Steam installations. Always let the user override them."""
    home = Path.home()
    for path in (home/".local/share/Steam", home/".steam/root", home/".steam/steam",
                 home/".var/app/com.valvesoftware.Steam/data/Steam", home/"snap/steam/common/.local/share/Steam"):
        if path.is_dir():
            return str(path.resolve()), find_proton(path)
    return "", ""


def find_proton(steam):
    if not steam or not Path(steam).is_absolute():
        return ""
    steam = Path(steam)
    for folder, pattern in ((steam/"steamapps/common", "Proton*/proton"),
                            (steam/"compatibilitytools.d", "*/proton")):
        try:
            candidates = [p for p in folder.glob(pattern) if p.is_file() and os.access(p, os.X_OK)]
            if candidates:
                return str(max(candidates, key=lambda p: p.stat().st_mtime_ns))
        except OSError:
            continue
    return ""


def prepared_folder(value):
    """Recognize prepared Linux locations and conventional sibling layouts."""
    if not value:
        return ""
    try:
        path = Path(value).expanduser()
        return _prepared_folder(path)
    except (OSError, RuntimeError, ValueError):
        # This is also used while the player is still typing a path.
        return ""


def _prepared_folder(path):
    if not path.is_absolute():
        return ""
    marker = ".evejs-linux.conf"
    if os.path.lexists(path / marker):
        return str(path)
    if os.path.lexists(path/"server"/marker):
        return str(path/"server")
    tq = resolve_client_tq_path(path)
    if tq is None:
        return ""
    from .linux_installation import read_setup_config
    for folder in (tq.parent, tq.parent.parent/"server"):
        config = folder / marker
        if config.is_file() and not config.is_symlink():
            try:
                recorded = Path(read_setup_config(config).get("TQ_PATH", ""))
                if recorded.is_absolute() and recorded.samefile(tq):
                    return str(folder)
            except (OSError, ValueError):
                continue
    return ""


def _check(condition, detail):
    if not condition:
        raise LinuxSetupError(detail)


def plan(inputs, backend, server):
    """Read-only. Repeated on the worker before any new client is published."""
    from .client_copy import MANIFEST_3724492, INDEX_3724492, _digest, _plain_file
    from .lu_client_guard import check_client
    from .lu_linux_native import _node
    from .public_context import check_destination, check_location
    from .host import external_process_environment
    raw = inputs.extracted
    _check(sys.platform == "linux" and backend in ("linux_native", "docker")
           and isinstance(raw, ExtractedClient) and not inputs.reuse, "Select a new Linux client.")
    source = Path(inputs.client_path).expanduser()
    tq = resolve_client_tq_path(source) or resolve_client_tq_path(source / "client")
    _check(source.is_absolute() and tq and not tq.is_symlink(),
           "Choose the extracted EVE folder containing tq, ResFiles and index_tranquility.txt, or its tq folder.")
    tq = tq.resolve(strict=True)
    check_location(tq)
    cache = tq.parent
    check_client(tq, BUILD, cache)
    for path, digest in ((tq/"manifest.dat", MANIFEST_3724492), (cache/"index_tranquility.txt", INDEX_3724492)):
        _check(_plain_file(path, cache) and _digest(path) == digest,
               f"Use the original {path.name} from EVE build {BUILD}.")
    from .linux_client import settings_directory_name
    destination = resolve_linux_parent(Path(raw.destination).expanduser())
    settings_directory_name(destination / "tq")
    _check(destination.parent.is_dir(), "Choose a new or empty client folder inside an existing directory.")
    empty_folder(destination)
    check_location(destination)
    check_destination(destination, inputs)
    server = server.resolve()
    for directory in (cache, (cache/"ResFiles").resolve(strict=True), server):
        _check(not destination.is_relative_to(directory) and not directory.is_relative_to(destination),
               "Keep the new client outside the server, source client and shared ResFiles.")
    _check(not server.is_relative_to(cache) and not server.is_relative_to((cache/"ResFiles").resolve()),
           "Choose a new server folder outside the source client and ResFiles.")
    _check(shutil.disk_usage(destination.parent).free >= 450*1024**2,
           "Allow at least 450 MiB for the new client and additional space for Proton.")
    steam = Path(raw.steam).expanduser()
    proton = Path(raw.proton).expanduser()
    _check(steam.is_absolute() and steam.is_dir(), "Choose your Steam folder, the one containing steamapps.")
    if proton.is_dir():
        proton = proton / "proton"
    _check(proton.is_absolute() and proton.name == "proton" and proton.is_file() and os.access(proton, os.X_OK),
           "Select the proton executable inside an installed Steam Proton or GE-Proton folder.")
    _check(not any(c in str(part) for part in (destination, steam, proton, tq) for c in '\n\r\x00"'),
           "Choose folders without quotes or line breaks.")
    env = external_process_environment()
    programs = ["node", "openssl"]
    if backend == "linux_native":
        programs.extend(["npm", "cargo", "cc", "python3", "make"])
    missing = [prog for prog in programs if not shutil.which(prog, path=env.get("PATH"))]
    _check(not missing, "Install the following tools and reopen the launcher. " + ", ".join(missing))
    node = Path(shutil.which("node", path=env["PATH"])).resolve()
    # The unprivileged 8443 profile works without altering host permissions.
    setup = LinuxInstallation(cache, tq, cache, proton.resolve(), destination/"proton-prefix",
                              steam.resolve(), node, VERSION, int(BUILD), 8443, "standard-linux")
    _node(setup, setup.server_environment())
    return setup, destination


def prepare(inputs, backend, server, release, progress, cancel, publish):
    """Use the verified LU release for client setup data."""
    from .client_copy import CopySource, create_client_copy
    from .lu_setup_pair import generated_inputs, require_pair
    from .lu_linux_native import _donor
    from .lu_docker import docker_client
    from .lu_installation import _cancelled
    from .lu_compatibility import EVEJS_VERSIONS
    from .mod_evejs_compatibility import installed_evejs_version

    setup, destination = plan(inputs, backend, server)
    _cancelled(cancel)
    require_pair(release, setup.client)
    generated_inputs(release)
    # Preflight runs before the chosen archive is available. The new client's
    # config/version.json and .evejs-linux.conf must describe the same release.
    version = installed_evejs_version(release)
    _check(version in EVEJS_VERSIONS, "The LU release metadata is inconsistent.")
    progress("Preparing the separate EVE client in the launcher…")
    folder = create_client_copy(CopySource("Extracted EVE", setup.client), destination,
                                for_lu=True, raw_setup=replace(setup, root=release, version=version),
                                cancel=cancel, progress=progress, on_created=publish)
    current = replace(inputs, client_path=str(folder), extracted=None)
    _cancelled(cancel)
    if backend == "linux_native":
        _donor(current)
    else:
        docker_client(current)
    return current
