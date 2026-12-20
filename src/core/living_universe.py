"""Bounded, read-only discovery of LU source/configuration. Never executes LU."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import stat

DOCS_URL = 'https://github.com/Daghie/living-universe'
MAX_CONFIG_BYTES = 256 * 1024
CURRENT_MARKERS = (
    'server/src/config/schema/xeve.js',
    'server/src/space/npc/ambientTraffic/livingUniverseState.js',
)


@dataclass(frozen=True)
class ConfigDocument:
    relative_path: str
    text: str


@dataclass(frozen=True)
class LUInspection:
    root: str
    kind: str
    evejs_version: str = 'Unknown'
    lu_version: str = 'Not detected'
    population: int | None = None
    features: tuple[tuple[str, bool | None], ...] = ()
    documents: tuple[ConfigDocument, ...] = ()
    log_folders: tuple[str, ...] = ()
    message: str = ''
    recovery_pending: bool = False
    population_source: str = 'unknown'
    feature_sources: tuple[str, ...] = ()


def _ordinary(path: Path, *, directory: bool = False) -> bool:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('Redirected files or folders are not inspected.')
    if directory:
        return stat.S_ISDIR(metadata.st_mode)
    return stat.S_ISREG(metadata.st_mode)


def inspect_path(root: Path, relative_path: str, *, directory: bool = False) -> Path:
    """Resolve only a reviewed relative path without following reparse points."""
    relative = Path(relative_path)
    if not root.is_absolute() or relative.is_absolute() or '..' in relative.parts or not relative.parts:
        raise ValueError('Expected an absolute root and an internal relative path.')
    if not _ordinary(root, directory=True):
        raise ValueError('Installation folder is unavailable.')
    current = root
    for component in relative.parts[:-1]:
        current = current / component
        if not _ordinary(current, directory=True):
            raise FileNotFoundError('Installation component is unavailable.')
    current = current / relative.parts[-1]
    if not _ordinary(current, directory=directory):
        raise FileNotFoundError('Installation file or folder is unavailable.')
    return current


def _has(root: Path, relative: str, *, directory: bool = False) -> bool:
    try:
        inspect_path(root, relative, directory=directory)
        return True
    except FileNotFoundError:
        return False


def _read_config(root: Path, relative: str) -> tuple[dict, ConfigDocument]:
    path = inspect_path(root, relative)
    if path.stat().st_size > MAX_CONFIG_BYTES:
        raise ValueError('A configuration file exceeds the preview size limit.')
    with path.open('rb') as stream:
        raw = stream.read(MAX_CONFIG_BYTES + 1)
    if len(raw) > MAX_CONFIG_BYTES:
        raise ValueError('A configuration file exceeds the preview size limit.')
    value = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError('Expected a JSON configuration object.')
    return value, ConfigDocument(relative, json.dumps(value, indent=2, ensure_ascii=False))


def _feature(values: dict, section: str, name: str) -> bool | None:
    block = values.get(section)
    value = block.get(name) if isinstance(block, dict) else None
    return value if type(value) is bool else None


def _inspect_layout(root_value: str) -> LUInspection:
    """Inspect declared source/configuration; detection is not compatibility approval."""
    if not root_value:
        return LUInspection('', 'unselected', message='Choose an existing installation in Settings or run setup.')
    root = Path(root_value)
    if not root.is_absolute():
        return LUInspection(str(root), 'unavailable', message='The installation path must be absolute.')
    try:
        if not _ordinary(root, directory=True):
            return LUInspection(str(root), 'unavailable', message='The installation folder is unavailable.')
        from .lu_world_update import recovery_pending

        if recovery_pending(root):
            return LUInspection(str(root), 'review', message='Recover the interrupted LU operation before starting this world.',
                                recovery_pending=True)
        current = all(_has(root, marker) for marker in CURRENT_MARKERS)
        legacy = _has(root, 'evejs.config.x-eve.json')
        if not current and not legacy:
            kind = 'stock' if _has(root, 'server/index.js') else 'unknown'
            return LUInspection(str(root), kind, message='No supported LU source layout was detected. No files were changed.')
        config_name = 'config/xeve.json' if current else 'evejs.config.x-eve.json'
        values, document = _read_config(root, config_name)
        documents = [document]
        if current and _has(root, 'config/llm.json'):
            _, llm_document = _read_config(root, 'config/llm.json')
            documents.append(llm_document)
        version = 'Unknown'
        if _has(root, 'config/version.json'):
            version_config, _ = _read_config(root, 'config/version.json')
            candidate = version_config.get('evejsVersion')
            if isinstance(candidate, str) and 0 < len(candidate) <= 80 and all(ord(c) >= 32 for c in candidate):
                version = candidate
        block = values.get('livingUniverse', values if legacy else {})
        population = block.get('livingUniversePopulationSize') if isinstance(block, dict) else None
        if type(population) is not int or not 0 <= population <= 10_000_000:
            population = None
        features = tuple((label, _feature(values, section, key)) for label, section, key in (
            ('NPC pilots', 'livingUniverse', 'livingUniverseEnabled'),
            ('Living Economy', 'livingEconomy', 'livingEconomyEnabled'),
            ('Living Conflict', 'livingConflict', 'livingConflictEnabled'),
            ('Industrial hirelings', 'industrialHirelings', 'industrialHirelingsEnabled'),
        )) if current else ()
        logs = tuple(relative for relative in ('_local/logs', 'server/logs', 'logs')
                     if _has(root, relative, directory=True))
        lu_version = 'Development fork (version not declared)' if current else 'Historical patch configuration'
        if current and (_has(root, 'config/lu-version.json') or version != 'Unknown'):
            from .lu_world_update import read_world_version
            details = read_world_version(root)
            if details.lu or details.commit:
                lu_version = details.lu_label
        return LUInspection(str(root), 'current' if current else 'legacy', version, lu_version,
                            population, features, tuple(documents), logs,
                            'Configuration inspected. Runtime functionality and release compatibility are not certified.')
    except (OSError, ValueError, UnicodeError, json.JSONDecodeError, RecursionError):
        return LUInspection(str(root), 'review', message='The LU files could not be safely inspected. Check the folder, JSON configuration and file permissions.')


def sample_inspection() -> LUInspection:
    """Fictional, clearly labelled preview; never refers to an installed world."""
    data = {'livingUniverse': {'livingUniverseEnabled': True, 'livingUniversePopulationSize': 5000},
            'livingEconomy': {'livingEconomyEnabled': False}, 'livingConflict': {'livingConflictEnabled': False}}
    return LUInspection('Sample data - no installation selected', 'sample', '261108.1',
                        'Development fork (sample)', 5000,
                        (('NPC pilots', True), ('Living Economy', False), ('Living Conflict', False)),
                        (ConfigDocument('config/xeve.json', json.dumps(data, indent=2)),), (),
                        'SAMPLE DATA. No installation is read or controlled by this preview.')


# Configured values for display only. Do not feed these into lifecycle checks.
_DISPLAY_KEYS = (
    ('', 'livingUniverse', 'livingUniversePopulationSize', 'EVEJS_LIVING_UNIVERSE_POPULATION_SIZE'),
    ('NPC pilots', 'livingUniverse', 'livingUniverseEnabled', 'EVEJS_LIVING_UNIVERSE_ENABLED'),
    ('Living Economy', 'livingEconomy', 'livingEconomyEnabled', 'EVEJS_LIVING_ECONOMY_ENABLED'),
    ('Living Conflict', 'livingConflict', 'livingConflictEnabled', 'EVEJS_LIVING_CONFLICT_ENABLED'),
    ('Industrial hirelings', 'industrialHirelings', 'industrialHirelingsEnabled', 'EVEJS_INDUSTRIAL_HIRELINGS_ENABLED'),
)
_DISPLAY_FILES = ('config/xeve.json', 'evejs.config.x-eve.json', 'evejs.config.x-eve.local.json')
_LIMITS = (1000, 2000, 3000, 4000, 5000, 10000, 15000, 20000)


def _unique_pairs(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError('Ambiguous configuration.')
        values[key] = value
    return values


def _invalid_constant(_):
    raise ValueError('Invalid JSON number.')


def _display_file(root, relative):
    """Bounded, plain JSON only. Never return profile contents to the UI."""
    import os
    path = root / relative
    try:
        info = path.lstat()
    except FileNotFoundError:
        if relative == _DISPLAY_FILES[0]:
            raise
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or info.st_size > MAX_CONFIG_BYTES or inspect_path(root, relative) != path):
        raise ValueError('Cannot verify setting source.')
    def identity(meta):
        # Windows path and handle metadata can give ctime different semantics.
        return meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_nlink
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        if identity(info) != identity(os.fstat(stream.fileno())):
            raise ValueError('Setting source changed.')
        data = stream.read(MAX_CONFIG_BYTES + 1)
        after = path.lstat()
        if (len(data) != info.st_size or identity(info) != identity(after)
                or info.st_ctime_ns != after.st_ctime_ns):
            raise ValueError('Setting source changed.')
    return data


def _declared_value(raw, population):
    if population:
        if isinstance(raw, str):
            text = raw.strip()
            if text.isascii() and text.isdecimal() and len(text) <= 10:
                raw = int(text)
        if type(raw) in (int, float) and raw in _LIMITS:
            return int(raw)
    elif type(raw) in (int, float, bool) and raw in (0, 1):
        return bool(raw)
    elif isinstance(raw, str):
        text = raw.strip().lower()
        if text in ('true', '1', 'yes', 'on'):
            return True
        if text in ('false', '0', 'no', 'off'):
            return False
    raise ValueError('Unsupported setting value.')


def _display_summary(root, base_text):
    """Report declarations for this launch environment, not running actors."""
    import os
    if '..' in root.parts or not all(_ordinary(p, directory=True) for p in (root, *root.parents)):
        raise ValueError('Unsupported path.')
    data = [_display_file(root, name) for name in _DISPLAY_FILES]
    config, shared, local = [
        json.loads((raw or b'').decode('utf-8-sig').strip() or '{}',
                   object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant)
        for raw in data
    ]
    if not all(isinstance(layer, dict) for layer in (config, shared, local)):
        raise ValueError('Expected JSON objects.')
    if json.dumps(config, indent=2, ensure_ascii=False) != base_text:
        raise ValueError('Base settings changed.')
    if any(k in config for _, _, k, _ in _DISPLAY_KEYS) or any(
            section in layer for layer in (shared, local) for _, section, _, _ in _DISPLAY_KEYS):
        raise ValueError('Ambiguous setting layout.')
    env = {name: os.environ[name] for _, _, _, name in _DISPLAY_KEYS if name in os.environ}
    fields = []
    for label, section, key, variable in _DISPLAY_KEYS:
        section_values = config.get(section, {})
        value, source = None, 'missing'
        try:
            if not isinstance(section_values, dict):
                raise ValueError('Invalid section.')
            for source_name, layer, field in zip((*_DISPLAY_FILES, variable),
                                                  (section_values, shared, local, env),
                                                  (key, key, key, variable)):
                if field in layer:
                    value = _declared_value(layer[field], not label)
                    source = source_name
        except ValueError:
            value, source = None, 'unknown'
        fields.append((value, source))
    if data != [_display_file(root, name) for name in _DISPLAY_FILES] or env != {
            name: os.environ.get(name) for _, _, _, name in _DISPLAY_KEYS if name in os.environ}:
        raise ValueError('Settings changed during inspection.')
    return fields


def inspect_installation(root_value: str, *, backend='native') -> LUInspection:
    """Keep provenance, detection and recovery separate from the display summary."""
    from dataclasses import replace
    result = _inspect_layout(root_value)
    if result.kind not in ('current', 'legacy'):
        return result
    backend = getattr(backend, 'value', backend)
    if backend != 'native':
        reason = 'container' if backend in ('docker', 'docker_compose') else 'unknown'
        fields = [(None, reason)] * len(_DISPLAY_KEYS)
    elif result.kind == 'legacy':
        return replace(result, population_source=_DISPLAY_FILES[1] if result.population is not None else 'missing')
    else:
        try:
            fields = _display_summary(Path(root_value), result.documents[0].text)
        except (OSError, ValueError, RecursionError, OverflowError, KeyError):
            fields = [(None, 'unknown')] * len(_DISPLAY_KEYS)
    return replace(result, population=fields[0][0], population_source=fields[0][1],
                   features=tuple((label, value) for (label, *_), (value, _) in zip(_DISPLAY_KEYS[1:], fields[1:])),
                   feature_sources=tuple(source for _, source in fields[1:]))
