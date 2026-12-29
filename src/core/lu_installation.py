"""Fresh-folder LU development download and explicit Native author-setup handoff."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import urllib.error
import zipfile
from urllib.parse import urlsplit

from src.updater.tls import update_ssl_context

LU_REPOSITORY = 'Daghie/living-universe'
LU_DEVELOPMENT_BRANCH = 'main'
RECEIPT_FILE = '.evejs-lu-prototype-install.json'
SETUP_SCRIPT = 'tools/Setup/Setup-EvEJS.ps1'
PACKAGE_SUFFIXES = ('.tar.zst',)
PACKAGE_SOURCE = 'package'
GITHUB_SOURCE = 'github'
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_EXPANDED_BYTES = 2 * 1024 * 1024 * 1024
SETUP_PORTS = (443, 5222, 26000, 26001, 26002, 26003, 26400, 40110, 40111)


class InstallCancelled(RuntimeError):
    pass


@dataclass(frozen=True)
class DevelopmentDownload:
    target: str
    commit: str
    archive_sha256: str
    setup_sha256: str
    repository: str = LU_REPOSITORY
    branch: str = LU_DEVELOPMENT_BRANCH
    schema: str = 'evejs-lu-prototype-install.v1'
    source: str = GITHUB_SOURCE
    package_name: str = ''
    package_sha256_verified: bool = False


def _check_plain(path: Path):
    if path.exists() or path.is_symlink():
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('Choose a folder without symbolic links or junctions.')


def resolve_linux_parent(path: Path) -> Path:
    # Keep the leaf for link checks, while allowing OS-managed parents such as /home.
    if sys.platform.startswith('linux') and path.is_absolute() and '..' not in path.parts and path.name:
        return path.parent.resolve() / path.name
    return path


def validate_destination(target: Path, *, empty=None):
    if (not target.is_absolute() or target.drive.startswith('\\\\') or '..' in target.parts
            or any(c in str(target) for c in '\r\n\x00"')):
        raise ValueError('Choose an absolute new installation folder.')
    for path in (target, *target.parents):
        _check_plain(path)
    from .lu_destination import check_folder
    check_folder(target, empty)
    if not target.parent.is_dir():
        raise ValueError('Choose a new folder inside an existing parent directory.')
    if shutil.disk_usage(target.parent).free < MAX_EXPANDED_BYTES * 2:
        raise ValueError('At least 4 GiB of free space is required for the source download. Setup needs additional space.')


def _cancelled(cancel):
    if cancel.is_set():
        raise InstallCancelled('Download cancelled. No setup was run.')


def _open_url(*args):
    raise ValueError("Only verified public Living Universe releases are supported.")


def resolve_development_commit(**kwargs):
    from .public_lu_release import latest
    return latest().commit


def _expected_roots(commit):
    owner, name = LU_REPOSITORY.split('/')
    return {name + '-' + commit, owner + '-' + name + '-' + commit[:7], owner + '-' + name + '-' + commit}


def _member_relative(member_name, expected, count):
    """Shared path checks for tar and zip members; returns the parts below the top folder."""
    parts = PurePosixPath(member_name).parts
    if '//' in member_name.rstrip('/') or '.' in member_name.rstrip('/').split('/'):
        raise ValueError('Ambiguous path in development archive.')
    if count > 20_000 or not parts or parts[0] not in expected or PurePosixPath(member_name).is_absolute():
        raise ValueError('Unexpected development archive layout.')
    relative = parts[1:]
    if any(part in {'.', '..'} or part.endswith((' ', '.')) or any(c in part for c in '\\<>:"|?*\x00')
           or part.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
           for part in relative):
        raise ValueError('Unsafe path in development archive.')
    return relative


WINDOWS_MAX_PATH = 259


def _windows_long_paths_enabled():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\FileSystem') as key:
            return winreg.QueryValueEx(key, 'LongPathsEnabled')[0] == 1
    except (ImportError, OSError):
        return False


def _check_path_length(path: Path, *, windows=None, long_paths=None):
    windows = os.name == 'nt' if windows is None else windows
    if windows and len(str(path)) > WINDOWS_MAX_PATH:
        if not (_windows_long_paths_enabled() if long_paths is None else long_paths):
            raise ValueError('A file path would be longer than Windows allows (260 characters). '
                             'Choose a shorter installation folder, for example C:\\LU\\LU-Dev. Nothing was installed.')


def extract_development_archive(archive: Path, output: Path, commit: str, cancel: threading.Event):
    expected = _expected_roots(commit)
    count = total = 0
    seen = set()
    with tarfile.open(archive, mode='r|gz') as source:
        extract_tree(source, output, expected, cancel)


def extract_tree(source, output, expected, cancel, record=None):
        # record: optional dict {relative posix path: None}. Each listed file is
        # hashed from the verified archive stream (LF-normalised sha256) and the
        # value is filled in. Used for sandbox input hashes (public_install.extract).
        count = total = 0
        seen = set()
        for member in source:
            _cancelled(cancel)
            count += 1
            relative = _member_relative(member.name, expected, count)
            if not (member.isdir() or member.isfile()) or member.issym() or member.islnk():
                raise ValueError('Links and special files are not accepted in development archives.')
            if not relative:
                if not member.isdir():
                    raise ValueError('Unexpected archive root.')
                continue
            key = '/'.join(relative).casefold()
            if key in seen:
                raise ValueError('Duplicate paths in development archive.')
            seen.add(key)
            path = output.joinpath(*relative)
            _check_path_length(path)
            if member.isdir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            total += member.size
            if member.size < 0 or total > MAX_EXPANDED_BYTES:
                raise ValueError('Development archive exceeds its extraction size limit.')
            path.parent.mkdir(parents=True, exist_ok=True)
            wanted = record is not None and '/'.join(relative) in record
            if wanted and member.size > 1024 * 1024:
                raise ValueError("A Sandbox input exceeds the supported size.")
            kept = bytearray()
            with source.extractfile(member) as data, path.open('xb') as destination:
                remaining = member.size
                while remaining:
                    _cancelled(cancel)
                    chunk = data.read(min(256 * 1024, remaining))
                    if not chunk:
                        raise ValueError('Truncated development archive.')
                    destination.write(chunk)
                    if wanted:
                        kept += chunk
                    remaining -= len(chunk)
            if wanted:
                record['/'.join(relative)] = hashlib.sha256(bytes(kept).replace(b"\r\n", b"\n")).hexdigest()
            if os.name == 'posix' and member.mode & 0o111:
                path.chmod(0o755)


def extract_development_zip(archive: Path, output: Path, commit: str, cancel: threading.Event):
    """Zip twin of extract_development_archive with the same layout, path and size rules."""
    expected = _expected_roots(commit)
    count = total = 0
    seen = set()
    try:
        with zipfile.ZipFile(archive) as source:
            members = source.infolist()
            if len(members) > 20_000:
                raise ValueError('Unexpected development archive layout.')
            for member in members:
                _cancelled(cancel)
                count += 1
                name = member.orig_filename  # raw name: zipfile rewrites backslashes on Windows only
                if '\\' in name:
                    raise ValueError('Unsafe path in development archive.')
                relative = _member_relative(name, expected, count)
                mode = member.external_attr >> 16
                is_dir = name.endswith('/')
                if member.flag_bits & 0x1:
                    raise ValueError('Encrypted files are not accepted in LU packages.')
                if mode and (stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) if is_dir else stat.S_ISREG(mode))):
                    raise ValueError('Links and special files are not accepted in development archives.')
                if not relative:
                    if not is_dir:
                        raise ValueError('Unexpected archive root.')
                    continue
                key = '/'.join(relative).casefold()
                if key in seen:
                    raise ValueError('Duplicate paths in development archive.')
                seen.add(key)
                path = output.joinpath(*relative)
                _check_path_length(path)
                if is_dir:
                    path.mkdir(parents=True, exist_ok=True)
                    continue
                total += member.file_size
                if member.file_size < 0 or total > MAX_EXPANDED_BYTES:
                    raise ValueError('Development archive exceeds its extraction size limit.')
                path.parent.mkdir(parents=True, exist_ok=True)
                with source.open(member) as data, path.open('xb') as destination:
                    written = 0
                    while True:
                        _cancelled(cancel)
                        chunk = data.read(256 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > member.file_size:
                            raise ValueError('Development archive exceeds its extraction size limit.')
                        destination.write(chunk)
                    if written != member.file_size:
                        raise ValueError('Truncated development archive.')
    except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, EOFError) as error:
        raise ValueError('The package is not a valid zip file: ' + str(error)[:200]) from None


_UNSUPPORTED_PUBLICATION = (
    "This folder cannot safely publish a new LU installation without replacing an existing folder. "
    "Choose a writable folder on a native Linux filesystem and try again."
)
_TAKEN = "The target folder appeared during download. Nothing was overwritten."


def _stage_identity(stage):
    if sys.platform.startswith("linux"):
        from .lu_import_stage import _parents
        return _parents(stage)
    return None


def _check_publication(stage, identity):
    # A collision alone is not proof of support. Some Linux mounts return
    # EEXIST on a collision but EINVAL for a valid no-replace rename.
    if identity is None:
        return
    from .lu_import_stage import _move_new, _parents
    try:
        folder = stage / "rename-check"
        folder.mkdir()
        source = folder / "source"
        source.mkdir()
        occupied = stage / "occupied"
        occupied.mkdir()
        chain = _parents(folder)
        if chain[:-1] != identity:
            raise ValueError(_UNSUPPORTED_PUBLICATION)
        try:
            _move_new(source, occupied, chain)
        except FileExistsError:
            pass
        else:
            raise ValueError(_UNSUPPORTED_PUBLICATION)
        _move_new(source, stage / "new", chain)
    except OSError as error:
        raise ValueError(_UNSUPPORTED_PUBLICATION) from error


class _StagingChanged(ValueError):
    """Leave a replaced staging directory alone, including during cleanup."""


def _directory_info(path, *, follow_links=False):
    """Get a consistent Windows file ID even when path stat lacks one."""
    if os.name != 'nt':
        return path.stat() if follow_links else path.lstat()
    import ctypes
    from ctypes import wintypes
    import msvcrt

    # Metadata only, share read/write/delete. Staging must inspect the link
    # itself. Comparisons of already selected folders need its target instead.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file = kernel.CreateFileW
    open_file.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                          ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    open_file.restype = wintypes.HANDLE
    # OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT
    flags = 0x02000000 if follow_links else 0x02200000
    handle = open_file(str(path), 0, 7, None, 3, flags, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_NOINHERIT)
    except BaseException:
        kernel.CloseHandle(wintypes.HANDLE(handle))
        raise
    try:
        return os.fstat(fd)
    finally:
        os.close(fd)


def same_directory(first, second):
    """Compare the actual folders, including aliases. Two missing IDs never prove a match."""
    def identity(path):
        info = _directory_info(Path(path), follow_links=True)
        if not stat.S_ISDIR(info.st_mode) or not info.st_ino:
            raise ValueError("Cannot verify the selected folder. Check drive access and try again.")
        return info.st_dev, info.st_ino

    return identity(first) == identity(second)


def _publication_identity(source, target):
    """Do not retry a busy Windows rename on a replacement folder."""
    stamps = []
    for role, path in (("staged folder", source), ("temporary parent", source.parent),
                       ("destination parent", target.parent)):
        info = _directory_info(path)
        if (not stat.S_ISDIR(info.st_mode)
                or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise _StagingChanged(f"The {role} is no longer a plain directory. Check the paths and try again.")
        if not info.st_ino:
            raise _StagingChanged(f"Windows could not identify the {role}. Choose a local NTFS folder and retry.")
        stamps.append((info.st_dev, info.st_ino, getattr(info, 'st_birthtime_ns', None)))
    return tuple(stamps)


def _windows_stamp(source, target, cancel):
    for delay in (.05, .1, .2, .4, None):
        if cancel is not None:
            _cancelled(cancel)
        try:
            return _publication_identity(source, target)
        except OSError as error:
            code = getattr(error, "winerror", None)
            if delay is None or code not in {5, 32, 33}:
                logging.getLogger(__name__).warning("Cannot verify installation folders before rename (Windows error %s)", code)
                raise _StagingChanged(
                    f"Cannot verify the install folders ({error.strerror or type(error).__name__}). "
                    "Check folder access and retry."
                ) from error
            time.sleep(delay)


def _check_windows_stamp(source, target, before, cancel=None):
    current = _windows_stamp(source, target, cancel)
    if before != current:
        roles = ("staged folder", "temporary parent", "destination parent")
        changed = next(role for role, a, b in zip(roles, before, current) if a != b)
        raise _StagingChanged(f"The {changed} changed during setup. Nothing was overwritten.")


def _windows_publish(source, target, cancel, *, before=None):
    # Releasing an empty destination or scanning a new client can leave a
    # brief sharing violation. Path.rename on Windows never replaces a target.
    if before is None:
        before = _windows_stamp(source, target, cancel)
    for delay in (.05, .1, .2, .4, None):
        if cancel is not None:
            _cancelled(cancel)
        if os.path.lexists(target):
            raise ValueError(_TAKEN)
        _check_windows_stamp(source, target, before, cancel)
        try:
            source.rename(target)
            return
        except FileExistsError as error:
            raise ValueError(_TAKEN) from error
        except OSError as error:
            if delay is None or getattr(error, "winerror", None) not in {5, 32, 33}:
                raise
            time.sleep(delay)


def _publish_new(source, target, identity, *, cancel=None, windows_stamp=None):
    if cancel is not None:
        _cancelled(cancel)
    if os.path.lexists(target):
        raise ValueError(_TAKEN)
    if identity is None:
        if sys.platform.startswith("linux"):
            raise ValueError(_UNSUPPORTED_PUBLICATION)
        if os.name == 'nt':
            return _windows_publish(source, target, cancel, before=windows_stamp)
        source.rename(target)
        return
    from .lu_import_stage import _move_new
    try:
        _move_new(source, target, identity)
    except FileExistsError as error:
        raise ValueError(_TAKEN) from error
    except OSError as error:
        raise ValueError(_UNSUPPORTED_PUBLICATION) from error


def _remove_stage(stage, parent, identity):
    if _stage_identity(stage) != identity:
        raise ValueError("The temporary LU folder changed. It was kept.")
    # Only this call's new temporary tree is disposable. Never delete target.
    if stage.parent != parent or not stage.name.startswith('.evejs-lu-download-'):
        raise ValueError('Unexpected download staging folder.')
    _check_plain(stage)
    for folder, directories, files in os.walk(stage, followlinks=False):
        for name in (*directories, *files):
            _check_plain(Path(folder) / name)
    shutil.rmtree(stage)


def _publish_archive(stage, archive, commit, archive_sha256, target, cancel, progress, on_created, *,
                     identity, extra=None, sandbox=None, public_release=None, prepare_client=None):
    """Extract a verified source archive in stage, write the receipt and rename it to target."""
    source = stage / 'source'
    source.mkdir()
    progress('Validating and extracting the source archive...')
    if public_release:
        from .public_install import extract
        commit = extract(archive, source, public_release, cancel)
    else:
        (extract_development_zip if archive.name.lower().endswith('.zip') else extract_development_archive)(archive, source, commit, cancel)
    for relative in (SETUP_SCRIPT, 'SetupEveJS.bat', 'server/package.json', 'package.json', 'config/xeve.json'):
        path = source / relative
        if not path.is_file():
            raise ValueError('The public release is missing a required setup file: ' + relative)
    if sandbox is not None:
        _cancelled(cancel)
        if _stage_identity(stage) != identity:
            raise ValueError(_UNSUPPORTED_PUBLICATION)
        sandbox.apply(source, target, commit)
        _cancelled(cancel)
    if public_release and sandbox and sandbox.backend != 'docker':
        from .public_install import seed_native
        seed_native(source)
    if prepare_client is not None:
        _cancelled(cancel)
        if not public_release or _stage_identity(stage) != identity:
            raise ValueError("Check the verified Living Universe release before preparing the client.")
        prepare_client(source)
        _cancelled(cancel)
    receipt = DevelopmentDownload(str(target), commit, archive_sha256,
                                  hashlib.sha256((source / SETUP_SCRIPT).read_bytes()).hexdigest(),
                                  **(extra or {}))
    (source / RECEIPT_FILE).write_text(json.dumps(asdict(receipt), indent=2) + '\n', encoding='utf-8')
    from .lu_destination import publish_name
    empty = getattr(sandbox, "empty", None)
    if on_created is not None:
        from .lu_install_artifact import InstallArtifact
        artifact = InstallArtifact.capture(source, target, restore_empty=empty is not None)
    _cancelled(cancel)
    with publish_name(target, empty):
        _publish_new(source, target, identity, cancel=cancel)
    if on_created is not None:
        on_created(artifact)
    return receipt


def download_development(target, *, cancel=None, progress=lambda message: None, on_created=None, sandbox=None,
                         prepare_client=None):
    from .public_install import install
    return install(target, cancel=cancel, progress=progress, on_created=on_created, sandbox=sandbox,
                   prepare_client=prepare_client)


def package_sha256_path(archive: Path):
    """Return the conventional <package>.sha256 next to the package, or None."""
    candidate = archive.with_name(archive.name + '.sha256')
    return candidate if candidate.is_file() else None


def read_package_sha256(sha_file: Path):
    _check_plain(sha_file)
    if not sha_file.is_file():
        raise ValueError('Choose a regular .sha256 file.')
    with sha_file.open('rb') as stream:
        raw = stream.read(4097)
    if len(raw) > 4096:
        raise ValueError('The .sha256 file is too large.')
    words = raw.decode('utf-8-sig', errors='replace').split()
    value = words[0].lower() if words else ''
    if not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('The .sha256 file does not contain a SHA-256 checksum.')
    return value


def package_commit(archive: Path):
    """Read the commit from the archive top folder (living-universe-<40 hex>)."""
    owner, name = LU_REPOSITORY.split('/')
    first = ''
    try:
        if archive.name.lower().endswith('.zip'):
            with zipfile.ZipFile(archive) as source:
                names = source.namelist()
                first = names[0] if names else ''
        else:
            with tarfile.open(archive, mode='r|gz') as source:
                for member in source:
                    first = member.name
                    break
    except (zipfile.BadZipFile, tarfile.TarError, EOFError, OSError) as error:
        raise ValueError('The package file cannot be read: ' + str(error)[:200]) from None
    top = PurePosixPath(first).parts[0] if first else ''
    match = re.fullmatch('(?:' + re.escape(owner) + '-)?' + re.escape(name) + '-([0-9a-f]{40})', top)
    if match:
        return match.group(1)
    raise ValueError('This is not an LU package: its top folder must be ' + name + '-<full commit id>. Build it with tools/make_lu_package.py.')


def install_from_package(target, archive, *, sha256_file=None, cancel=None,
                         progress=lambda message:None, on_created=None, sandbox=None, trusted_digest=None, offer=None,
                         prepare_client=None):
    from .public_install import install
    return install(target, archive=archive, sha256_file=sha256_file, cancel=cancel, progress=progress,
                   on_created=on_created, sandbox=sandbox, trusted_digest=trusted_digest, offer=offer,
                   prepare_client=prepare_client)


def resume_package(target: Path):
    from .lu_setup_hold import refuse_setup
    refuse_setup()


def read_download_receipt(target: Path):
    target = resolve_linux_parent(target)
    if not target.is_absolute():
        raise ValueError('Installation folder must be absolute.')
    for path in (target, *target.parents):
        _check_plain(path)
    from src.core.living_universe import inspect_path
    receipt_path = inspect_path(target, RECEIPT_FILE)
    if receipt_path.stat().st_size > 65536:
        raise ValueError('Invalid development receipt.')
    data = json.loads(receipt_path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not {'schema', 'repository', 'branch'}.issubset(data):
        raise ValueError('Invalid development receipt.')
    receipt = DevelopmentDownload(**{key: data[key] for key in DevelopmentDownload.__dataclass_fields__ if key in data})
    if (receipt.schema != 'evejs-lu-prototype-install.v1' or receipt.repository != LU_REPOSITORY
            or receipt.branch != LU_DEVELOPMENT_BRANCH or resolve_linux_parent(Path(receipt.target)) != target
            or receipt.source not in (GITHUB_SOURCE, PACKAGE_SOURCE)
            or not isinstance(receipt.package_name, str) or not isinstance(receipt.package_sha256_verified, bool)
            or not re.fullmatch('[0-9a-f]{40}', receipt.commit)):
        raise ValueError('This receipt is not for the official Daghie/living-universe public release. Choose a new folder for official LU; existing files and worlds are kept.')
    return receipt


def load_download(target: Path):
    from .living_universe import inspect_path

    target = resolve_linux_parent(target)
    receipt = read_download_receipt(target)
    script = inspect_path(target, SETUP_SCRIPT)
    if hashlib.sha256(script.read_bytes()).hexdigest() != receipt.setup_sha256:
        raise ValueError('The downloaded author setup script has changed. Review it before running setup.')
    return receipt


def resume_development(target: Path, *, cancel=None, progress=lambda _message: None, open_url=_open_url):
    from .lu_setup_hold import refuse_setup
    refuse_setup()


def setup_environment(target: Path, inherited=None):
    from .host import external_process_environment
    environment = external_process_environment(inherited)
    for key in tuple(environment):
        upper = key.upper()
        if upper.startswith(('EVEJS_', '_PYI_', '_MEI')) or upper in {'NODE_OPTIONS', 'NODE_PATH', 'PYTHONPATH', 'PYTHONHOME'}:
            environment.pop(key, None)
    environment['EVEJS_DATA_ROOT'] = str(target / '_local')
    environment['EVEJS_REPO_ROOT'] = str(target)
    return environment


def setup_busy_ports():
    busy = []
    for port in SETUP_PORTS:
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=.15):
                busy.append(port)
        except OSError:
            pass
    return tuple(busy)


def launch_author_setup(target: Path, *, client, reuse=False, skip_firewall=True, popen=subprocess.Popen, port_check=setup_busy_ports):
    load_download(target)
    if port_check():
        raise ValueError('Local EveJS service ports are in use. Stop that stack from its owner before running setup. No processes were stopped.')
    powershell = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    if not powershell.is_file():
        raise ValueError('Windows PowerShell 5.1 was not found.')
    wrapper = Path(__file__).parent / 'helpers/lu-author-setup.ps1'
    if not wrapper.is_file():
        raise ValueError('The launcher setup logging helper is missing.')
    log_dir = target / '_local/lu-launcher-setup'
    for path in (log_dir, *log_dir.parents):
        _check_plain(path)
    log_dir.mkdir(parents=True, exist_ok=True)
    latest, previous = log_dir / 'latest.log', log_dir / 'previous.log'
    for path in (latest, previous):
        _check_plain(path)
    if latest.is_file():
        shutil.copyfile(latest, previous)
    arguments = [str(powershell), '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(wrapper),
                 '-AuthorSetup', str(target / SETUP_SCRIPT), '-LogPath', str(latest)]
    from .public_install import check_market, digest, BOOK, require
    require(digest(target / BOOK) == check_market(target), "The prepared Standard Market changed.")
    arguments.extend(['-ClientPath', str(client), '-SkipMarket'])
    if reuse:
        arguments.append('-ExistingClient')
    if skip_firewall or reuse:
        arguments.append('-SkipFirewall')
    return popen(arguments,
                 cwd=str(target), env=setup_environment(target),
                 creationflags=subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP)


def record_setup_exit(target: Path, code: int):
    load_download(target)
    path = target / RECEIPT_FILE
    data = json.loads(path.read_text(encoding='utf-8'))
    data['author_setup_exit_code'] = code
    temporary = target / (RECEIPT_FILE + '.tmp')
    with temporary.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def prepare_market(target: Path):
    """Worker-only author bootstrap; never adopts an existing process or starts a terminal tab."""
    from .lu_numbered_receipt import verify_managed
    verify_managed(target)
    from .lu_setup_hold import require_managed_pair
    require_managed_pair(target)
    from .lu_playthrough_gate import managed_sync_input, managed_sync_complete
    managed_sync_input(target)
    if any(port in setup_busy_ports() for port in (40110,40111)):
        raise ValueError('Market ports are already in use. Stop that market from its owner before starting this LU installation.')
    from src.core.server_launcher import ensure_native_game_dependencies, get_market_console_log
    ensure_native_game_dependencies(target/'server')
    wrapper=Path(__file__).parent/'helpers/lu-market-prepare.ps1'
    powershell=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    environment=setup_environment(target)
    environment.pop('PSModulePath',None)
    console = get_market_console_log(target)
    console.parent.mkdir(parents=True, exist_ok=True)
    # Wait inside the lifecycle worker. Closing the launcher waits for its worker;
    # no timeout kills only a wrapper while leaving a Rust build behind.
    expected_config = managed_sync_input(target)
    with console.open('ab',buffering=0) as output:
        result=subprocess.run([str(powershell),'-NoLogo','-NoProfile','-ExecutionPolicy','Bypass','-File',str(wrapper),'-RepoRoot',str(target),
                               '-ExpectedMarketConfig',expected_config],
            cwd=str(target),env=environment,stdout=output,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise ValueError('LU market preparation failed. Open the Market console for the seed/build error; no game server was started.')
    managed_sync_complete(target)
