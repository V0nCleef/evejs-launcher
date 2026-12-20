"""EveJS offline endpoint profiles for dedicated Windows and Proton copies.

The server supplies data, never a preflight program. Both inputs and results
are pinned independently here. No shell, host port, or system trust changes.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat

from .linux_installation import LinuxSetupError, file_sha256
from .stock_client_3724492 import _PREPARED_FILES

SDK = "launchdarkly_stackless_client_sdk.pyd"
EXE = "exefile.exe"
BLUE = "blue.dll"
BLUE_RECIPE = "blue_patch_recipe.json"
_BLUE_3724492 = "6416fbc510ce626cfcbc07154f3dc3a336830fbf5b170dd6257a741f35f3c3ce"
PORTABLE = "0e8e0cabb8dddf3e1cc0ce517f1732cfdd05dce63a40401b0413649de694cbb3"
RECIPES = ("launchdarkly_patch_recipe.json", "launchdarkly_localhost_upgrade_recipe.json",
           "crash_upload_patch_recipe.json")
# The two stock versions have separate original inputs but the same verified
# local endpoint files. Line endings vary between Windows and Linux checkouts.
_APPROVED = {
    3724492: ("c27a9089dc372b5430bdc1177a62b6b7806bde856bddb6ea3919e5ae53707ccd",
              "84cc01b6e324db30340c9a0e997298dd10ee7921f3303f118989c9b268033ac1",
              "d058be4e85ee6e226e4ec20daab1e4d253d8de745695a8962f522508c7858ff3"),
    3396210: ("e71c9ad5683d9832396f3761726384a1565ad39156552d447745940ae0bd1553",
              "9dd9d07a8ac560ff2afe2ec5f8ad3b9b8ceb925b0e20f8dba2518428968953e5",
              "bc958783bf8b1b48d707e1edb1256adaf9fc8993dee6d1c11310c6cf4fc71436"),
}


def _check(ok, message):
    if not ok:
        raise LinuxSetupError(message)


def _recipe(root, build, name, digest):
    path = root / "tools/ClientSETUP" / name
    _check(path.resolve() == path and path.is_file() and path.stat().st_size <= 65536,
           "The EveJS client setup data is missing or redirected.")
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    _check(hashlib.sha256(raw).hexdigest() == digest,
           f"The {name} data does not match EVE build {build}. Restore the matching server files.")
    return json.loads(raw)


def _recipes(root, build):
    _check(build in _APPROVED, "Choose an EVE build supported by the selected release.")
    return [_recipe(root, build, name, digest) for name, digest in zip(RECIPES, _APPROVED[build])]


def _stopped(tq):
    # A client started through Proton may use either a Unix path or Z:\...
    needles = [str(tq / "bin64/exefile.exe").lower().encode()]
    needles.append(b"z:" + needles[0].replace(b"/", b"\\"))
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal() or int(proc.name) == os.getpid():
            continue
        try:
            args = (proc / "cmdline").read_bytes().lower()
        except (PermissionError, FileNotFoundError, ProcessLookupError):
            continue
        _check(not any(value in args for value in needles),
               "Close the copied EVE client before preparing or rechecking its files.")


def _expected(name, port):
    _check(port in (443, 8443), "Choose a supported local CDN port.")
    return PORTABLE if name == SDK and port == 8443 else _PREPARED_FILES[name][1]


def verify(root, tq, build, port):
    _recipes(root, build)
    _stopped(tq)
    for name in (EXE, SDK):
        path = tq / "bin64" / name
        _check(path.resolve() == path and path.is_file()
               and path.stat().st_size == _PREPARED_FILES[name][0]
               and file_sha256(path) == _expected(name, port),
               f"The copied {name} does not match the EveJS localhost profile. Prepare a new TQ copy.")


def _profile(path, primary, upgrade, port):
    """Produce only an exact known EveJS local file, or fail before writing."""
    name = path.name
    size, standard = _PREPARED_FILES[name]
    target = _expected(name, port)
    _check(path.resolve() == path and path.is_file() and path.stat().st_nlink == 1
           and path.stat().st_size in (size, primary["source"]["size"]),
           f"Use an ordinary, separate copy of {name}.")
    data = path.read_bytes()
    current = hashlib.sha256(data).hexdigest()
    if current == target:
        return None
    recipe = primary
    if upgrade and current == upgrade["source"]["sha256"]:
        recipe = upgrade
    elif current != primary["source"]["sha256"]:
        _check(name == SDK and current in (standard, PORTABLE),
               f"Unknown {name}. Choose the original matching EVE client.")
    output = bytearray(data[:size])
    for change in recipe["patches"]:
        start = change["offset"]
        value = bytes.fromhex(change["afterHex"])
        if name == SDK and port == 8443:
            value = b"https://localhost:8443".ljust(len(value), b"/")
        output[start:start+len(value)] = value
    # Fixed PE metadata for the exact accepted local file identities only.
    position, checksum = {
        SDK: (328, 0xA919D5 if port == 8443 else 0xA9A180),
        EXE: (304, 0xFFE63),
        BLUE: (360, 0xB8DC37),
    }[name]
    output[position+144:position+152] = bytes(8)
    output[position+64:position+68] = checksum.to_bytes(4, "little")
    _check(hashlib.sha256(output).hexdigest() == target,
           f"Could not verify the local {name} profile. The original client is unchanged.")
    return output, current


def require_lu_blue(tq):
    """Read-only identity check, including copies already prepared by Classic."""
    path = tq / "bin64" / BLUE
    size, digest = _PREPARED_FILES[BLUE]
    _check(path.resolve() == path and path.is_file() and path.stat().st_nlink == 1
           and path.stat().st_size == size and file_sha256(path) == digest,
           "The LU client needs the prepared blue.dll for EVE 3724492. "
           "Create a new copy from extracted EVE files in the launcher.")


def prepare(root, tq, build, port, *, lu_copy=False):
    """Only for an unpublished copy or the journalled CDN conversion."""
    _stopped(tq)
    _apply_files(root, tq, build, port, lu_copy=lu_copy, recipes=root)
    verify(root, tq, build, port)
    if lu_copy:
        require_lu_blue(tq)
    return "Verified the copied EVE files for localhost HTTPS."


def prepare_windows_copy(release, tq):
    """Apply the same verified local profile to an unpublished Docker client only."""
    from .stock_client_3724492 import validate_stock_client_files
    _check(os.name == "nt", "Windows client preparation requires Windows.")
    _apply_files(tq.parent, tq, 3724492, 443, lu_copy=True, recipes=release)
    validate_stock_client_files(tq)


def _apply_files(root, tq, build, port, *, lu_copy, recipes):
    from .linux_cdn import _atomic
    sdk, upgrade, crash = _recipes(recipes, build)
    profiles = [(SDK, sdk, upgrade), (EXE, crash, None)]
    if lu_copy:
        # Never change an installed client or add a fourth file to CDN recovery.
        _check(build == 3724492 and root.name == "client" and root.parent.name.startswith(".lu-client-")
               and tq == root / "tq" and root.resolve() == root,
               "Prepare a dedicated LU copy of EVE 3724492 in a new folder.")
        if recipes != root or os.path.lexists(recipes / "tools/ClientSETUP" / BLUE_RECIPE):
            profiles.append((BLUE, _recipe(recipes, build, BLUE_RECIPE, _BLUE_3724492), None))
        else:
            # Older Classic copies may retain only the verified result.
            require_lu_blue(tq)
    jobs = []
    for name, primary, legacy in profiles:
        path = tq / "bin64" / name
        result = _profile(path, primary, legacy, port)
        if result is not None:
            jobs.append((path, *result))
    for path, data, original in jobs:
        _check(path.resolve() == path and file_sha256(path) == original,
               "The EVE client changed during preparation. Close EVE and retry.")
        _atomic(path, data, stat.S_IMODE(path.stat().st_mode) & 0o777)
