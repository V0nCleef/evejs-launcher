"""Create a separate local EVE client using an existing installation's assets."""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
import hashlib
import logging
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import ssl
from struct import unpack_from
import subprocess
import tempfile
import threading

from .discovery import find_client_path, resolve_client_tq_path
from .host import IS_LINUX
from .launcher import _validate_client_resource_cache_contents
from .lu_installation import _check_plain
from .platform import create_directory_link, remove_directory_link

# This manifest identifies the supported EVE distribution. Its entries let us
# keep stock files and recover exact originals from supported setup backups.
MANIFEST_SHA256 = '3f9604b35d401db6e2113182e39e6af9c08ffa6cc3291d2ab9ba68a323e4e333'
SUPPORT_FILES = {
    'carbon.json': 'f780981fb2b419afef5c727f5c8336f34c8dfa2b571d832050b0da688586d93c',
    'resfileindex_prefetch.txt': '4e87114c6350778f22c59fee5f510189194512fcfb3889a2eb9885eeaa2c9eaf',
    'resfileindex_Windows.txt': '36fe56db2f93ac1c598ad1cf6a74ae7179d914b5597dd41e6ca093ddcf86a3e5',
    'res/planetResources.pickle': 'b8826871df0c8fac0c561a1279466bb818b57c46bc709edd9b97cd034eea4000',
    'bin64/msvcp140.dll': 'b99eb28a471311113f5c4109cb3c463f39cfd9bdb3b07f706204dedb4516a1',
    'bin64/msvcp140_1.dll': '576d2ab235e32acc129eda78a3b9a3d3e78b0c97a01940d962cb8502acd030d1',
    'bin64/msvcp140_2.dll': '9c9e06d56add83e08f0c530de6f0a82c5bfbee2b6ffa8b71e7b0446ec08e8970',
    'bin64/msvcp140_atomic_wait.dll': '5ec85a18501af700e3ee748daed242b8e33040f090371a2759217cb71ff26469',
    'bin64/msvcp140_codecvt_ids.dll': 'a12581d37f291121346e8ba2fdfec64a3d72c07aec6350ea0cd2f7aac2f750a4',
    'bin64/nvngx_dlssnr.dll': 'e16bcf15e16e13f527491cdf7845b2fe6521a738d8f7c9c721866a8496e1fc8e',
    'bin64/sl.dlss_nr.dll': '9f6672e5e0170dc118a3188d21bda187e1fc1aa3502895b21ab846d23165c11d',
}
MANIFEST_3724492 = '8943caa0b315b301d441e1930daa95e2e9b171e50e95ab18cfe87b9fe889843b'
INDEX_3724492 = '3247616cacf806331002c65932b61792ce13d25f807e26987b44227813b1d19b'
SUPPORT_3724492 = {
    **{k:v for k,v in SUPPORT_FILES.items() if k.startswith(('bin64/msvcp', 'res/'))},
    'bin64/msvcp140.dll': 'b99eb28a471311113f5c4109cb3c463f39cfd9bdb3b07f706204dedddb4516a1',
    'carbon.json': '24359cbbef1bfa6a98b4e68885728e2c3b3550888528a8ac056f06fee6872948',
    'resfileindex_prefetch.txt': '304cf6e727b612223526947fa002122bc911b165c2f51ab3340d0f82c40c5ca9',
    'resfileindex_Windows.txt': '9b59e9203229e4dd16834848641197a005b0543a9a8641b3c8e64a2533119156',
}
# Common EveJS offline patches. These exact bytes can be kept in either edition.
LOCAL_PATCHES = {
    'bin64/blue.dll': {
        'c65db3f72a0fc77f978c0e077500f0fbccb63609959b1c73e63d13617b24cf33',
        '4fc73eac6b5884a0a3d759afd04b14626ef3bb90dde8dc73703f958b611473f8',
    },
    'bin64/exefile.exe': {'5a26f6b9838963d6b687d433f4b11cb28bd1cf3a1670ad691d2df394c88cd575'},
    'bin64/launchdarkly_stackless_client_sdk.pyd': {
        '6dd06556e3a5e5776f3f37dafefea421e21cc81ca9c831353b104a13ad02e9ff',
    },
}
COPY_MARKER = '.lu-public-client-copy'
START_INI = """[main]
version = 24.01
build = 3396210
codename = V24.01
region = ccp
cryptoPack = Placebo
sync = 3396210
branch = //eve/branches/release/V24.01
appname = EVE
useScriptIndexFiles = 1
socketIO = iocp
server = 127.0.0.1
edition = premium
role = client
aid = 0
resFromStuffOnly = 0
port = 26000
"""
CA_BUNDLES = ('bin64/cacert.pem', 'bin64/packages/certifi/cacert.pem')


class ClientCopyStage(IntEnum):
    SOURCE = 0
    FILES = 1
    ASSETS = 2
    VERIFY = 3
    READY = 4


@dataclass(frozen=True)
class CopySource:
    label: str
    tq: Path
    setup_root: str = ''


def client_copy_sources(settings, kind):
    from .installation_profiles import ensure_profiles
    from .lu_settings_import import normal_config_directory, read_normal_config

    registries = [ensure_profiles(settings)]
    if kind == 'evejs' and (saved := read_normal_config(normal_config_directory())) is not None:
        registries.append(ensure_profiles(saved[0]))
    found = {}
    for registry in registries:
        for profile in registry['installation_profiles']:
            values = profile['settings']
            if values['installation_kind'] != kind:
                continue
            root = values['evejs_root']
            selected = values['client_path'] or (find_client_path(root) if root else '')
            tq = resolve_client_tq_path(selected, root) if selected else None
            if tq is not None:
                real = tq.resolve()
                found.setdefault(real, CopySource(profile['name'], real,
                                 values.get('linux_setup_root') or root))
    return tuple(found.values())


def matching_classic_sources(sources):
    """Only show verified Classic clients matching the supported public LU build."""
    from .lu_setup_pair import BUILD, client_build
    for source in sources:
        try:
            if client_build(source.tq) == BUILD:
                yield source
        except (OSError, ValueError):
            continue


def _digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _plain_file(path, root):
    for item in (path, *path.parents):
        if not item.is_relative_to(root):
            break
        _check_plain(item)
    return path.is_file()


def _manifest_files(data):
    if hashlib.sha256(data).hexdigest() not in (MANIFEST_SHA256, MANIFEST_3724492):
        raise ValueError('Choose an EVE client with the original build 3396210 or 3724492 file list.')
    version, count = unpack_from('<II', data)
    assert version == 4
    offset = 8
    for _ in range(count):
        kind, size = unpack_from('<II', data, offset)
        offset += 8
        name = data[offset:offset + size].decode('ascii').replace('\\', '/')
        offset += size
        if kind == 1:
            continue
        digest_size, = unpack_from('<I', data, offset)
        offset += 4
        prefix, relative = name.split(':/', 1)
        path = PurePosixPath(relative)
        if (kind or prefix not in ('root', 'app') or digest_size != 32
                or path.is_absolute() or '..' in path.parts or ':' in relative):
            raise ValueError('The supported EVE file list contains an invalid entry.')
        yield relative, data[offset:offset + digest_size].hex()
        offset += digest_size


def _original_ca_bundle(path, digest):
    if path.stat().st_size > 2 * 1024 * 1024:
        return None
    data = path.read_bytes()
    for match in reversed(list(re.finditer(br'(?m)^-----BEGIN CERTIFICATE-----', data))):
        prefix = data[:match.start()]
        stripped = prefix.rstrip()
        for candidate in (prefix, stripped, stripped + b'\n', stripped + b'\r\n', stripped + b'\n\n'):
            if hashlib.sha256(candidate).hexdigest() == digest:
                return candidate
    return None


def _file_choices(client, relative, original, *, keep_local_patches):
    path = client / relative
    local = LOCAL_PATCHES.get(relative, ()) if keep_local_patches else ()
    if _plain_file(path, client):
        actual = _digest(path)
        if actual == original or actual in local:
            yield relative, path, actual
            if actual == original:
                return
            # Retain a proved original for the destination's own maintenance.
            relative += '.original'
    for suffix in ('.original', '.evejs-original', '.evejs-launcher-original',
                   '.pre-evejs-linux-network'):
        backup = path.with_name(path.name + suffix)
        if _plain_file(backup, client) and _digest(backup) == original:
            yield relative, backup, original
            return
    if path.name == 'cacert.pem' and _plain_file(path, client):
        if clean := _original_ca_bundle(path, original):
            yield relative, clean, original
            return
    raise ValueError(f'A verified original for {path.name} is missing. Choose a clean EVE client of the matching build.')


def _modern_files(client, relative, original):
    """Only verified client files. Never copy a modded code.ccp, local trust or configuration."""
    from .stock_client_3724492 import _PREPARED_FILES
    from .linux_client_files import SDK, PORTABLE
    path = client / relative
    if IS_LINUX and relative == 'bin64/' + SDK and _plain_file(path, client) and _digest(path) == PORTABLE:
        yield relative, path, PORTABLE
        return
    if relative == 'code.ccp' and (not _plain_file(path, client) or _digest(path) != original):
        backup_root = client.parent / '_evejs/dlss5/install/backups'
        for part in (backup_root, *backup_root.parents):
            _check_plain(part)
        if backup_root.is_dir():
            for record in backup_root.iterdir():
                _check_plain(record)
                backup = record / 'client/code.ccp'
                if _plain_file(backup, record) and _digest(backup) == original:
                    yield relative, backup, original
                    return
    if path.parent == client / 'bin64' and path.name in _PREPARED_FILES:
        size, digest = _PREPARED_FILES[path.name]
        if _plain_file(path,client) and path.stat().st_size == size and _digest(path) == digest:
            yield relative, path, digest
            return
    yield from _file_choices(client, relative, original, keep_local_patches=False)


def require_windows_docker_copy(client):
    for name in ('bin64/exefile.exe', 'bin64/launchdarkly_stackless_client_sdk.pyd'):
        path = client / name
        if not _plain_file(path, client) or _digest(path) not in LOCAL_PATCHES[name]:
            raise ValueError(
                'This copy needs the local EveJS network patches. '
                'Use Native setup first or copy a client already prepared for Docker.'
            )


def trust_copied_client(client, certificate):
    # Only caller-owned copies are passed here. The CA is validated before
    # writing any bundle, and retries preserve the same single certificate.
    _check_plain(certificate)
    data = certificate.read_bytes().strip()
    ssl.create_default_context(cafile=str(certificate))
    for name in CA_BUNDLES:
        path = client / name
        if _plain_file(path, client):
            original = path.read_bytes()
            if data not in original:
                path.write_bytes(original.rstrip() + b'\n' + data + b'\n')


def _local_name_constraints():
    """Exact critical X.509 NameConstraints expected by EveJS 261130.2.

    A dedicated client folder may have no Node dependencies.
    Restrict leaves to the local game endpoints. Deny DNS descendants and all
    nonempty directory names, as required by localTlsCertificate.js.
    """
    names = (b"app.launchdarkly.com", b"clientstream.launchdarkly.com", b"clientsdk.launchdarkly.com",
             b"dev-public-gateway.evetech.net", b"events.launchdarkly.com", b"mobile.launchdarkly.com",
             b"public-gateway.evetech.net", b"sdk.launchdarkly.com", b"sentry.io",
             b"stream.launchdarkly.com", b"localhost")

    def tlv(tag, data):
        size = len(data)
        length = size.to_bytes(max(1, (size.bit_length() + 7) // 8), "big")
        return bytes([tag]) + (bytes([128 + len(length)]) if size >= 128 else b"") + length + data

    def dns(name):
        return tlv(0x30, tlv(0x82, name))

    permitted = b"".join(dns(name) for name in names)
    permitted += tlv(0x30, tlv(0x87, bytes((127, 0, 0, 1, 255, 255, 255, 255))))
    excluded = b"".join(dns(b"." + name) for name in names)
    excluded += tlv(0x30, tlv(0xA4, tlv(0x30, b"")))
    return tlv(0x30, tlv(0xA0, permitted) + tlv(0xA1, excluded))


def _client_tool(tool, args, folder, timeout):
    """Run system tools outside the packaged launcher's library environment."""
    from .host import external_process_environment
    env = external_process_environment()
    for key in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP"):
        env.pop(key, None)
    binary = shutil.which(args[0], path=env.get("PATH"))
    if not binary:
        raise ValueError(f"{tool} requires {args[0]} on your PATH.")
    try:
        subprocess.run([binary, *args[1:]], cwd=folder, env=env, check=True, timeout=timeout,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{tool} timed out after {timeout} seconds. Check the client folder and retry.") from exc
    except subprocess.CalledProcessError as exc:
        text = (exc.stderr or exc.stdout or b'').decode("utf-8", "replace")
        tail = next((line.strip() for line in reversed(text.splitlines()) if line.strip()), "")
        detail = tail.replace(str(folder), "the new client folder")[-320:]
        raise ValueError(f"{tool} failed (exit {exc.returncode}). {detail}") from exc


def _linux_setup_copy(stage, target, installation, *, for_lu):
    from .linux_client_files import BLUE_RECIPE, RECIPES, prepare

    source = installation.root
    recipes = RECIPES
    if installation.build == 3724492 and os.path.lexists(source / 'tools/ClientSETUP' / BLUE_RECIPE):
        # Both editions use the same release-provided 3724492 client setup.
        recipes += (BLUE_RECIPE,)
    for name, origin in {
        'config/version.json': source / 'config/version.json',
        'server/index.js': source / 'server/index.js',
        **{f'tools/ClientSETUP/{name}': source / 'tools/ClientSETUP' / name for name in recipes},
    }.items():
        if not _plain_file(origin, source) or (origin.name == BLUE_RECIPE and origin.stat().st_size > 65536):
            raise ValueError('The chosen EveJS installation is missing its client setup data.')
        output = stage / name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, output)

    certs = stage / '_local/certs'
    certs.mkdir(parents=True, mode=0o700)
    (stage / 'proton-prefix').mkdir()
    _client_tool("OpenSSL certificate creation", ['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '3650',
                    '-subj', '/CN=EveJS Local CA', '-addext', 'basicConstraints=critical,CA:TRUE,pathlen:0',
                    '-addext', 'nameConstraints=critical,DER:' + _local_name_constraints().hex(),
                    '-addext', 'keyUsage=critical,digitalSignature,keyCertSign,cRLSign',
                    '-keyout', str(certs / 'xmpp-ca-key.pem'), '-out', str(certs / 'xmpp-ca-cert.pem')],
                 stage, 25)
    trust_copied_client(stage / 'tq', certs / 'xmpp-ca-cert.pem')
    values = {
        'EVEJS_REPO': target, 'EVEJS_VERSION': installation.version,
        'TQ_PATH': target / 'tq', 'CACHE_ROOT': target,
        'PROTON_BIN': installation.proton, 'PROTON_PREFIX': target / 'proton-prefix',
        'STEAM_ROOT': installation.steam, 'NODE_BIN': installation.node,
        'SUPPORTED_BUILD': installation.build, 'EVEJS_CDN_PORT': installation.cdn_port,
        'EVEJS_PLATFORM_MODE': installation.platform_mode,
    }
    (stage / '.evejs-linux.conf').write_text(''.join(f'{k}={shlex.quote(str(v))}\n' for k,v in values.items()), encoding='utf-8')
    # A fresh Classic client also needs the complete 3724492 profile or Proton
    # reports a missing manifest even when the file is intact. Only prepare the
    # unpublished copy. Older builds retain their original setup.
    prepare(stage, stage / 'tq', installation.build, installation.cdn_port,
            lu_copy=for_lu or installation.build == 3724492)


def create_client_copy(source, target, *, for_lu, certificate=None, progress=lambda _message: None,
                       cancel=None, on_created=None, scan_progress=lambda *_args: None,
                       raw_setup=None, windows_release=None):
    cancel = cancel or threading.Event()
    target = Path(target)
    client = source.tq.resolve(strict=True)
    if (not target.is_absolute() or '..' in target.parts or any(c in str(target) for c in '\r\n\x00"')
            or target.resolve().is_relative_to(client.parent) or not target.parent.is_dir()):
        raise ValueError('Choose a new client folder outside the source client and its game cache.')
    for item in (target, *target.parents):
        _check_plain(item)
    from .lu_destination import empty_folder, publish_name
    from .lu_installation import (
        _publish_new, _stage_identity, _StagingChanged, _windows_stamp, _check_windows_stamp,
    )
    empty = empty_folder(target)

    if IS_LINUX:
        from .linux_client import settings_directory_name
        settings_directory_name(target / "tq")
    if windows_release is not None and (IS_LINUX or not for_lu or source.setup_root or raw_setup or certificate):
        raise ValueError("Choose extracted EVE files for the new Windows LU client.")
    linux_setup = raw_setup
    cache_root = client.parent
    if raw_setup is not None and (not IS_LINUX or source.setup_root
                                  or raw_setup.client != client):
        raise ValueError("The source client changed. Select the extracted EVE folder again.")
    if IS_LINUX and source.setup_root:
        from .linux_installation import LinuxInstallation

        linux_setup = LinuxInstallation.load(source.setup_root)
        if linux_setup.client != client:
            raise ValueError('The saved Linux paths refer to a different EVE client.')
        cache_root = linux_setup.cache
    if IS_LINUX and for_lu and linux_setup is None:
        raise ValueError('Select a prepared client folder or choose to make a separate copy.')
    resfiles = (cache_root / 'ResFiles').resolve(strict=True)
    if target.resolve().is_relative_to(resfiles):
        raise ValueError('Choose a new client folder outside the shared game assets.')
    if not IS_LINUX and any(c in str(path) for path in (target, resfiles) for c in '&|<>^%!'):
        raise ValueError('Choose a copy and cache path without shell characters such as & or %.')
    if not resfiles.is_dir() or not (cache_root / 'index_tranquility.txt').is_file():
        raise ValueError('The selected installation must have a complete EVE game asset cache.')
    _validate_client_resource_cache_contents(resfiles)

    progress('Checking the source client and calculating how much to copy…')
    manifest = client / 'manifest.dat'
    if not _plain_file(manifest, client) or manifest.stat().st_size > 256 * 1024:
        raise ValueError('The selected EVE client file list is missing or invalid.')
    manifest_bytes = manifest.read_bytes()
    identity = hashlib.sha256(manifest_bytes).hexdigest()
    modern = identity == MANIFEST_3724492
    if for_lu and not modern:
        raise ValueError("This public LU release requires EVE build 3724492. No files were copied.")
    if modern:
        from .lu_client_guard import check_client
        from .lu_setup_pair import BUILD
        check_client(client, BUILD, cache_root)
        if _digest(cache_root / 'index_tranquility.txt') != INDEX_3724492:
            raise ValueError("The EVE index does not match client build 3724492.")
    plan = [('manifest.dat', manifest_bytes, identity)]
    for name, digest in _manifest_files(manifest_bytes):
        if cancel.is_set():
            raise ValueError('Client copy cancelled.')
        if name == 'start.ini':
            continue
        if modern:
            if windows_release is not None:
                # A fresh Windows source must match the verified manifest itself.
                # Never recover a conflicting file from a donor backup in this mode.
                path = client / name
                if not _plain_file(path, client) or _digest(path) != digest:
                    raise ValueError(f"Use clean EVE 3724492 files. The original {name} is missing or changed.")
                plan.append((name, path, digest))
                continue
            if IS_LINUX and for_lu and name == 'bin64/blue.dll':
                # Never hide a changed binary behind a donor's .original backup.
                from .stock_client_3724492 import _PREPARED_FILES
                path = client / name
                if not _plain_file(path, client) or _digest(path) not in (digest, _PREPARED_FILES[path.name][1]):
                    raise ValueError('Unknown blue.dll. Choose the original matching EVE client.')
            plan.extend(_modern_files(client, name, digest))
        else:
            plan.extend(_file_choices(client, name, digest, keep_local_patches=not IS_LINUX or name == 'bin64/blue.dll'))
    for name, digest in (SUPPORT_3724492 if modern else SUPPORT_FILES).items():
        path = client / name
        if _plain_file(path, client) and _digest(path) == digest:
            plan.append((name, path, digest))
        elif modern or name in ('carbon.json', 'resfileindex_Windows.txt'):
            raise ValueError(f'The supported EVE client file {name} is missing or modified.')

    space = sum(item.stat().st_size if isinstance(item, Path) else len(item) for _, item, _ in plan)
    space += (cache_root / 'index_tranquility.txt').stat().st_size
    if shutil.disk_usage(target.parent).free < space + 16 * 1024 * 1024:
        raise ValueError(f'The copy needs about {space / (1024 * 1024):.0f} MiB of free space.')
    progress(f'Copying about {space / (1024 * 1024):.0f} MiB of client files. Reusing the existing game assets…')

    total = len(plan)
    scan_progress(ClientCopyStage.FILES, 0, total)
    work = Path(tempfile.mkdtemp(prefix='.lu-client-', dir=target.parent))
    stage = None
    original = None
    linked = False
    try:
        identity = _stage_identity(work)
        stage = work / 'client'
        stage.mkdir(mode=0o700)
        # Remember the original directories before copying, not just when
        # retrying a rename. A replacement must never become our baseline.
        original = _windows_stamp(stage, target, cancel) if os.name == 'nt' else None
        tq = stage / 'tq'
        tq.mkdir()
        for copied, (name, item, digest) in enumerate(plan, 1):
            if cancel.is_set():
                raise ValueError('Client copy cancelled.')
            output = tq / name
            output.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(item, Path):
                shutil.copyfile(item, output)
            else:
                output.write_bytes(item)
            if _digest(output) != digest:
                raise ValueError('A source file changed while copying. Close EVE and try again.')
            if copied == total or copied % max(1, total // 100) == 0:
                scan_progress(ClientCopyStage.FILES, copied, total)
        scan_progress(ClientCopyStage.ASSETS, total, total)
        ini = START_INI.replace('3396210', '3724492').replace('24.01', '24.02') if modern else START_INI
        (tq / 'start.ini').write_text(ini, encoding='utf-8')
        shutil.copyfile(cache_root / 'index_tranquility.txt', stage / 'index_tranquility.txt')
        if modern and _digest(stage / 'index_tranquility.txt') != INDEX_3724492:
            raise ValueError("The EVE index changed during copying.")
        create_directory_link(resfiles, stage / 'ResFiles')
        linked = True
        if (stage / 'ResFiles').resolve(strict=True) != resfiles:
            raise ValueError('Could not verify the shared game asset link.')
        scan_progress(ClientCopyStage.VERIFY, total, total)
        if original is not None:
            _check_windows_stamp(stage, target, original, cancel)
        if windows_release is not None:
            from .linux_client_files import prepare_windows_copy
            progress("Preparing and verifying the new Living Universe client…")
            prepare_windows_copy(windows_release, tq)
        elif IS_LINUX and linux_setup is not None:
            progress('Preparing a separate Proton profile and a local CA…')
            _linux_setup_copy(stage, target, linux_setup, for_lu=for_lu)
        elif certificate:
            trust_copied_client(tq, Path(certificate))
        if cancel.is_set():
            raise ValueError('Client copy cancelled.')
        (stage / COPY_MARKER).touch()
        if on_created is not None:
            from .lu_install_artifact import InstallArtifact
            artifact = InstallArtifact.capture(stage, target, shared_assets=True, restore_empty=empty is not None)
        if _stage_identity(work) != identity:
            raise _StagingChanged("The temporary folder changed during copying. Nothing was overwritten.")
        if cancel.is_set():
            raise ValueError("Client copy cancelled.")
        if original is not None:
            _check_windows_stamp(stage, target, original, cancel)
        with publish_name(target, empty):
            _publish_new(stage, target, identity, cancel=cancel, windows_stamp=original)
        stage = None
        if on_created is not None:
            on_created(artifact)
    except _StagingChanged as error:
        logging.getLogger(__name__).warning("Client copy stopped before final rename. %s", error)
        work = stage = None  # The old paths are no longer ours to clean up.
        raise
    finally:
        if stage is not None and stage.exists():
            # A cancellation must not remove a replacement at this path.
            if original is not None:
                _check_windows_stamp(stage, target, original)
            if linked:
                remove_directory_link(stage / 'ResFiles')
            shutil.rmtree(stage)
        if work is not None:
            work.rmdir()
    return target if IS_LINUX and for_lu else target / 'tq'
