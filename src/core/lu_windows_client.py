"""Prepare an extracted Windows EVE client for a new managed LU Docker world."""
from dataclasses import dataclass, replace
from pathlib import Path
import shutil
import sys

from . import client_copy
from .discovery import resolve_client_tq_path
from .lu_destination import empty_folder
from .lu_inputs import check_install_inputs
from .lu_installation import _cancelled
from .lu_setup_pair import BUILD, generated_inputs, require_pair
from .public_context import check_destination, check_location


@dataclass(frozen=True)
class ExtractedClient:
    destination: str


def plan(inputs, backend, server):
    """Check only. Repeat on the worker with the verified release before copying."""
    raw = inputs.extracted
    if (sys.platform != "win32" or backend != "docker" or inputs.reuse is not None
            or not isinstance(raw, ExtractedClient) or not raw.destination.strip()):
        raise ValueError("Choose a new LU client folder for Windows Docker.")
    result = check_install_inputs(inputs, require_node=False)
    if not result.ok:
        raise ValueError(result.message)
    client = resolve_client_tq_path(inputs.client_path)
    cache = client.parent
    for path, digest in ((client / "manifest.dat", client_copy.MANIFEST_3724492),
                         (cache / "index_tranquility.txt", client_copy.INDEX_3724492)):
        if not client_copy._plain_file(path, cache) or client_copy._digest(path) != digest:
            raise ValueError(f"Use the original {path.name} from EVE build {BUILD}.")
    # Catch accidental selection of a prepared or modified installation before
    # downloading the server. Copying later rechecks the full manifest.
    from .stock_client_3724492 import _PREPARED_FILES
    required = {"bin64/" + name for name in _PREPARED_FILES} | {"code.ccp"}
    for name, digest in client_copy._manifest_files((client / "manifest.dat").read_bytes()):
        if name in required:
            path = client / name
            if not client_copy._plain_file(path, client) or client_copy._digest(path) != digest:
                raise ValueError(f"{name} differs from a fresh EVE {BUILD} client. "
                                 "Select unmodified files or leave New LU client folder blank for a prepared TQ.")
            required.remove(name)
    if required:
        raise ValueError("The EVE manifest is incomplete.")
    destination = Path(raw.destination).expanduser()
    if (destination.drive.startswith("\\\\") or not destination.parent.is_dir()
            or any(c in str(destination) for c in '\r\n"<>|&^%!')):
        raise ValueError("Choose a new local client folder inside an existing directory.")
    empty_folder(destination)
    check_location(destination)
    check_destination(destination, inputs)
    server = server.resolve()
    assets = (cache / "ResFiles").resolve(strict=True)
    for folder in (cache, assets, server):
        if destination.is_relative_to(folder) or folder.is_relative_to(destination):
            raise ValueError("Keep the new client outside the server, source client and shared ResFiles.")
    if any(server.is_relative_to(p) or p.is_relative_to(server) for p in (cache, assets)):
        raise ValueError("Keep the server outside the source client and ResFiles.")
    if shutil.disk_usage(destination.parent).free < 450 * 1024**2:
        raise ValueError("Allow at least 450 MiB for the separate LU client.")
    return client, destination


def prepare(inputs, backend, server, release, progress, cancel, publish):
    from .lu_docker import docker_client
    _cancelled(cancel)
    client, destination = plan(inputs, backend, server)
    require_pair(release, client)
    generated_inputs(release)
    _cancelled(cancel)
    tq = client_copy.create_client_copy(
        client_copy.CopySource("Extracted EVE", client), destination,
        for_lu=True, windows_release=release, progress=progress, cancel=cancel, on_created=publish)
    current = replace(inputs, client_path=str(tq), extracted=None)
    _cancelled(cancel)
    docker_client(current)
    return current
