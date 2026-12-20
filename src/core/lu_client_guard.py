"""Read-only LU client selection checks. Never prepare or relink an existing client."""
import hashlib
import json
from pathlib import Path
import re

from .lu_setup_pair import BUILD, client_build
from .lu_setup_hold import LinkLine

LEGACY = '3396210'


def world_build(root):
    """Use the world's own patch recipe, including older prepared installations."""
    from .living_universe import inspect_path
    from .mod_evejs_compatibility import installed_evejs_version
    from .evejs_compatibility import SHARED_STORE_EVEJS_VERSIONS
    version = installed_evejs_version(root)
    expected = BUILD if version in SHARED_STORE_EVEJS_VERSIONS else (
        LEGACY if version == '261115.2' else None)
    recipe = 'tools/ClientSETUP/blue_patch_recipe.json'
    if (root / recipe).exists() or (root / recipe).is_symlink():
        path = inspect_path(root, recipe)
        with path.open('rb') as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError(LinkLine('luBuildUnknown'))
        recipe_data = json.loads(raw.decode('utf-8-sig'))
        declared = recipe_data.get('supportedBuild') if isinstance(recipe_data, dict) else None
        if str(declared) not in (LEGACY, BUILD) or (expected and str(declared) != expected):
            raise ValueError(LinkLine('luBuildUnknown'))
        return str(declared)
    if expected is None:
        raise ValueError(LinkLine('luBuildUnknown'))
    return expected


def check_client(client, expected, cache=None):
    """Sample three indexed resources to detect wrong-build links, without scanning 50 GB."""
    client = Path(client)
    try:
        actual = client_build(client)
    except (ValueError, OSError) as exc:
        raise ValueError(LinkLine('luClientUnreadable', expected=expected)) from exc
    if actual != expected:
        raise ValueError(LinkLine('luClientMismatch', actual=actual, expected=expected))
    try:
        index = client / 'resfileindex_Windows.txt'
        assets = (Path(cache) if cache else client.parent) / 'ResFiles'
        if index.is_symlink() or not index.is_file() or not assets.is_dir():
            raise ValueError()
        # A newer cache may retain a few old resources. Compare its donor's
        # build, when available, before testing individual resource files.
        donor = assets.resolve(strict=True).parent / 'tq'
        if (donor / 'start.ini').is_file() and client_build(donor) != actual:
            raise ValueError()
        # The index stores MD5 as a file identifier. This is a compatibility
        # probe, not release authentication or a full cache integrity check.
        with index.open('rb') as stream:
            for _ in range(3):
                row = stream.readline(4097)
                if len(row) > 4096:
                    raise ValueError()
                parts = row.decode('utf-8-sig').strip().split(',')
                if len(parts) < 4 or not re.fullmatch(r'[0-9a-f]{2}/[0-9a-f]{16}_[0-9a-f]{32}', parts[1]):
                    raise ValueError()
                path = assets / parts[1]
                if (path.is_symlink() or not path.is_file() or not parts[1].endswith('_' + parts[2])
                        or path.stat().st_size != int(parts[3]) or not 0 < int(parts[3]) <= 1024 * 1024):
                    raise ValueError()
                with path.open('rb') as data:
                    raw = data.read(int(parts[3]) + 1)
                if hashlib.md5(raw, usedforsecurity=False).hexdigest() != parts[2]:
                    raise ValueError()
        return actual
    except (OSError, ValueError) as exc:
        raise ValueError(LinkLine('luCacheMismatch', expected=actual)) from exc


def check_world(root, selected, *, cache=None):
    from .discovery import resolve_client_tq_path
    client = resolve_client_tq_path(str(selected)) if selected else None
    if not client:
        raise ValueError(LinkLine('clientNeeded'))
    return check_client(client, world_build(Path(root)), cache)


def check_start(settings):
    from .host import IS_LINUX
    cache = None
    root = settings['evejs_root']
    if IS_LINUX:
        from .linux_installation import LinuxInstallation
        donor = settings.get('linux_setup_root') if settings.get('runtime_backend') == 'docker_compose' else root
        if donor:
            cache = LinuxInstallation.load(donor).cache
    check_world(root, settings.get('client_path'), cache=cache)
