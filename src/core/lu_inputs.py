"""File prerequisites for first-time LU setup; an installed EveJS server is not required."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import uuid

SUPPORTED_BASE = '261115.2'
CLIENT_BUILD = '3396210'
REQUIRED_STATIC = ('agentAuthority', 'dungeonAuthority', 'missionAuthority')
STATIC_RECEIPT = '.evejs-lu-prototype-assets.json'
NATIVE_CLIENT_CONFIG = 'tools/ClientSETUP/scripts/EvEJSConfig.bat'
MAX_STATIC_BYTES = 512 * 1024 * 1024
MAX_PACK_BYTES = 128 * 1024 * 1024
MAX_PACK_TOTAL_BYTES = 1024 * 1024 * 1024


@dataclass(frozen=True)
class InstallationInputs:
    base_root: str = ''
    client_path: str = ''
    regular_evejs_clients: tuple[tuple[str, str], ...] = ()
    living_universe_clients: tuple[tuple[str, str, str], ...] = ()
    reuse: object = None
    extracted: object = None


@dataclass(frozen=True)
class SetupCheck:
    ok: bool
    message: str


def _plain(path):
    from src.core.lu_installation import _check_plain
    for item in (path, *path.parents):
        _check_plain(item)


def _version(root):
    path=root/'config/version.json'
    _plain(path)
    if path.stat().st_size > 65536:
        raise ValueError('Release version metadata is too large.')
    value=json.loads(path.read_text(encoding='utf-8-sig'))
    version=value.get('evejsVersion')
    if not isinstance(version,str) or not re.fullmatch(r'[0-9.]+',version):
        raise ValueError('Release version metadata is invalid.')
    return version


def static_files(root):
    folder=root/'tools/DatabaseCreator/staticTables'
    _plain(folder)
    paths=sorted(folder.glob('*/data.json'))
    if not paths or len(paths)>4096:
        raise ValueError('The EveJS release is missing its staticTables files.')
    total=0
    for path in paths:
        _plain(path)
        size=path.stat().st_size
        if not path.is_file() or not 0<size<=128*1024*1024:
            raise ValueError('Invalid static table: '+path.parent.name)
        total+=size
    if total>MAX_STATIC_BYTES:
        raise ValueError('The static tables exceed the supported size limit.')
    present={path.parent.name for path in paths}
    if not set(REQUIRED_STATIC)<=present:
        raise ValueError('Choose the complete matching EveJS release, including agentAuthority, dungeonAuthority and missionAuthority static tables.')
    return paths


def content_pack_files(root):
    folder=root/'content-packs'
    _plain(folder)
    paths=sorted(folder.glob('*.json'))
    if not paths or len(paths)>128:
        raise ValueError('Choose the complete matching release, including its incursion content pack in content-packs.')
    total=0
    incursion_ready=False
    for path in paths:
        _plain(path)
        size=path.stat().st_size
        if not path.is_file() or not 0<size<=MAX_PACK_BYTES:
            raise ValueError('Invalid or oversized release content pack: '+path.name)
        total+=size
        if path.name.startswith('evejs-incursions-'):
            if size>16*1024*1024:
                raise ValueError('The incursion content pack exceeds its supported metadata size.')
            value=json.loads(path.read_text(encoding='utf-8-sig'))
            manifest=value.get('manifest',{})
            if (value.get('schema')=='evejs.content-pack.v1' and manifest.get('id')=='evejs.incursions'
                    and {'incursion-sites-v2','incursion-vanguard-v1'}<=set(manifest.get('capabilities',[]))
                    and manifest.get('builtAgainst',{}).get('serverSdeBuild')==int(CLIENT_BUILD)):
                incursion_ready=True
    if total>MAX_PACK_TOTAL_BYTES:
        raise ValueError('The release content packs exceed the supported total size.')
    if not incursion_ready:
        raise ValueError('The matching release needs its complete build '+CLIENT_BUILD+' incursion content pack (incursion-sites-v2 and incursion-vanguard-v1).')
    return paths


def _supply_missing(source,destination):
    _plain(destination)
    destination.parent.mkdir(parents=True,exist_ok=True)
    copied=False
    if not destination.exists():
        temporary=destination.with_name(destination.name+'.lu-tmp-'+uuid.uuid4().hex)
        try:
            with source.open('rb') as incoming,temporary.open('xb') as outgoing:
                shutil.copyfileobj(incoming,outgoing,1024*1024)
            temporary.rename(destination)
        finally:
            if temporary.exists():
                temporary.unlink()
        copied=True
    return copied


def regular_evejs_clients(settings: dict) -> tuple[tuple[str, str], ...]:
    from .installation_profiles import ensure_profiles

    profiles = ensure_profiles(settings)['installation_profiles']
    values = (profile['settings'] for profile in profiles)
    return tuple(dict.fromkeys(
        (item['client_path'], item.get('linux_setup_root') or item['evejs_root'])
        for item in values if item['installation_kind'] == 'evejs'
        and (item['client_path'] or item['evejs_root'] or item.get('linux_setup_root'))
    ))


def living_universe_clients(settings: dict) -> tuple[tuple[str, str, str], ...]:
    """List registered LU worlds whose writable clients must not be patched again."""
    from .installation_profiles import ensure_profiles

    return tuple(
        (entry['name'], item['client_path'], item.get('linux_setup_root') or item['evejs_root'])
        for entry in ensure_profiles(settings)['installation_profiles']
        for item in (entry['settings'],)
        if item['installation_kind'] == 'living_universe'
        and (item['client_path'] or item['evejs_root'] or item.get('linux_setup_root'))
    )


def require_separate_client(client: Path, inputs: InstallationInputs) -> None:
    from .discovery import find_client_path, resolve_client_tq_path
    from .lu_installation import same_directory
    from .lu_settings_import import normal_config_directory, read_normal_config

    from .public_context import check_location
    check_location(client)
    regular_clients = inputs.regular_evejs_clients
    saved = read_normal_config(normal_config_directory())
    if saved is not None:
        regular_clients += regular_evejs_clients(saved[0])
    def uses_client(selection: str, root: str) -> bool:
        selected_path = selection or (find_client_path(root) if root else None)
        existing = resolve_client_tq_path(selected_path, root) if selected_path else None
        return existing is not None and same_directory(client, existing)

    for selection, root in dict.fromkeys(regular_clients):
        if uses_client(selection, root):
            raise ValueError(
                'This EVE folder is already used by a regular EveJS installation. '
                'Use Create LU client from Classic to share ResFiles, or choose a separate tq folder.'
            )
    if inputs.reuse is not None:
        from .edition_clients import SuppliedLUClient, validate_reuse
        from .lu_setup_pair import BUILD
        from .host import IS_LINUX
        choice = inputs.reuse
        if type(choice) is SuppliedLUClient:
            if choice.selection != inputs.client_path:
                raise ValueError("Select the existing LU client again.")
        elif not any((choice.name, choice.tq, choice.setup) == (name, selection, root)
                   or (name == choice.name and root == choice.setup and uses_client(selection, root))
                   for name, selection, root in inputs.living_universe_clients):
            raise ValueError("Select a registered Living Universe playthrough.")
        cache = None
        if IS_LINUX:
            from .linux_installation import LinuxInstallation
            cache = LinuxInstallation.load(choice.selection).cache
        validate_reuse(choice, client, BUILD, cache=cache)
        if not IS_LINUX:
            from .lu_setup_pair import check_windows_docker
            check_windows_docker(client)
        return
    for name, selection, root in inputs.living_universe_clients:
        if uses_client(selection, root):
            raise ValueError(
                f'This EVE folder is already used by the Living Universe profile “{name}”. '
                'Select that playthrough under Reuse LU client, or choose another folder.'
            )


def check_install_inputs(inputs, *, require_node=True):
    if not isinstance(inputs,InstallationInputs) or not inputs.client_path:
        return SetupCheck(False,'Choose a separate EVE client copy, then check files. Living Universe includes its matching EveJS server; no existing EveJS installation is needed.')
    try:
        from src.core.discovery import resolve_client_tq_path
        client=resolve_client_tq_path(inputs.client_path)
        if client is None:
            raise ValueError('Choose the copied client tq folder containing start.ini and bin64/exefile.exe.')
        if not client.is_absolute():
            raise ValueError('Choose an absolute copied-client folder.')
        require_separate_client(client, inputs)
        _plain(client)
        for relative in ('start.ini','code.ccp','bin64/exefile.exe','resfileindex.txt','resfileindex_Windows.txt'):
            path=client/relative
            _plain(path)
            if not path.is_file() or not path.stat().st_size:
                raise ValueError('The copied client is missing '+relative)
        from .lu_setup_pair import BUILD
        from .lu_client_guard import check_client
        build = check_client(client, BUILD)
        # ResFiles may intentionally be a read-only shared cache/junction. It is never written here.
        index=client.parent/'index_tranquility.txt'
        _plain(index)
        if not index.is_file():
            raise ValueError('The copied shared-cache root needs index_tranquility.txt beside ResFiles and tq.')
        if not (client.parent/'ResFiles').is_dir():
            raise ValueError('The copied client needs its sibling ResFiles cache folder (a read-only shared cache is supported).')
        if any(c in str(client) for c in '\r\n"%!'):
            raise ValueError('Choose a client path without quotes, percent signs, exclamation marks or line breaks.')
        if not require_node:
            return SetupCheck(True, 'Copied EVE client build ' + build + ' verified.')
        node=shutil.which('node')
        if not node:
            raise ValueError('Install Node.js 24 or newer before LU setup.')
        # A GUI launcher can be left with a stale console input handle after
        # PowerShell exits. This probe is never interactive, even on a retry.
        result = subprocess.run([node, '--version'], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=5,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        match=re.match(r'v(\d+)\.',result.stdout.strip())
        if build == BUILD:
            modern = re.fullmatch(r"v26\.(\d+)\.(\d+)",result.stdout.strip())
            if result.returncode or not modern or tuple(map(int,modern.groups())) < (13,1):
                raise ValueError("Living Universe needs Node.js 26.13.1 or later in the 26.x series.")
        if result.returncode or match is None or int(match.group(1))<24:
            raise ValueError('Node.js 24 or newer is required by this LU release.')
        return SetupCheck(True,'Copied EVE client build '+build+' and Node verified. LU will perform first-time setup in its own folder.')
    except (OSError,ValueError,TypeError,subprocess.SubprocessError) as error:
        return SetupCheck(False,str(error)[:500])


def require_install_inputs(inputs):
    result=check_install_inputs(inputs)
    if not result.ok:
        raise ValueError(result.message)
    return result


def _sha(path):
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):
            digest.update(block)
    return digest.hexdigest()


def prepare_development(target, inputs, *, progress=lambda message:None, cancel=None):
    from .lu_setup_pair import generated_inputs, require_pair
    from .discovery import resolve_client_tq_path
    from .lu_installation import load_download
    from .public_install import check_market, BOOK, digest, require
    require_install_inputs(inputs)
    load_download(target)
    require(require_pair(target, resolve_client_tq_path(inputs.client_path)))
    generated_inputs(target)
    require(digest(target / BOOK) == check_market(target), 'The installed Standard Market did not match the release.')
    progress("Verified the game client, release and Standard Market.")


def verify_prepared_install(target, inputs):
    from .public_install import require
    prepare_development(target, inputs)
    require((target / "server/node_modules").is_dir(), "Server dependencies are missing. Check the setup log.")
    return "Public setup completed. Choose Finish to add this playthrough."
