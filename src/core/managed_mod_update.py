"""Author-reviewed, release-scoped contract for managed Docker host helpers."""
from dataclasses import dataclass
import hashlib
import os
import json
import re
from pathlib import PurePosixPath
import zipfile

from .local_mod_packages import _folder_entries, _ordinary, _zip_entries
from .mod_loader_state import LOADER_FILENAMES
from .managed_host_change import PROTOCOL_V2, inputs_for, read_change

from .mod_api_manifest import _relative_path, _safe_path, _object

PROTOCOL = 'evejs-managed-host-update-v1'
REQUIRED = frozenset({'install', 'verify', 'prepare_disable', 'prepare_remove', 'recover'})


def sha256_hex(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


@dataclass(frozen=True)
class ManagedHostUpdate:
    protocol: str
    mod_id: str
    from_version: str
    version: str
    original: str
    archive: str
    entry: str
    helper_files: tuple[tuple[str, str], ...]
    previous_files: tuple[tuple[str, str], ...] = ()
    destination: str = ''


def read_contract(raw, release, installed):
    if len(raw) > 65536:
        raise ValueError('Managed update manifest is too large.')
    obj = json.loads(raw, object_pairs_hook=_object)
    if isinstance(obj, dict) and obj.get('protocol') == PROTOCOL_V2:
        return read_change(obj, release, installed, _read_v1, sha256_hex)
    return _read_v1(obj, release, installed)


def _read_v1(obj, release, installed):
    fields = {'protocol', 'id', 'fromVersion', 'version', 'fromPackageFingerprint',
              'zipSHA256', 'helperEntry', 'helperFiles'}
    if (not isinstance(obj, dict) or set(obj) != fields or obj['protocol'] != PROTOCOL
            or obj['id'] != release.mod_id or obj['fromVersion'] != installed
            or obj['version'] != release.version or not sha256_hex(obj['fromPackageFingerprint'])
            or not sha256_hex(obj['zipSHA256']) or release.digest != 'sha256:' + obj['zipSHA256']):
        raise ValueError('The managed Docker update manifest does not match this transition.')
    files = obj['helperFiles']
    if not isinstance(files, dict) or not 1 <= len(files) <= 256 or not isinstance(obj['helperEntry'], str) or obj['helperEntry'] not in files:
        raise ValueError('Declare the helper entry and all its host inputs.')
    for name, digest in files.items():
        _relative_path(name, 'Helper input')
        if not sha256_hex(digest):
            raise ValueError('Invalid helper input digest.')
    if len({p.casefold() for p in files}) != len(files):
        raise ValueError('Duplicate helper input paths.')
    return ManagedHostUpdate(PROTOCOL, release.mod_id, installed, release.version, obj['fromPackageFingerprint'],
                             obj['zipSHA256'], obj['helperEntry'], tuple(sorted(files.items())))


def host_helper(descriptor):
    if descriptor is None:
        return False
    api = descriptor.launcher_api
    return (descriptor.kind == 'loader' and descriptor.activation_strategy == 'loader_rename'
            and descriptor.restart_scope == 'game_server' and 'docker' in descriptor.supported_backends
            and descriptor.docker is None and descriptor.updates is not None
            and api is not None and api.version == 1 and api.enabled_update is None
            and REQUIRED <= set(api.capabilities) <= REQUIRED | {'prepare_profile'}
            and api.helper is not None and api.helper.runtime == 'node')


def matches_entry(descriptor, contract):
    return (host_helper(descriptor) and contract is not None and contract.mod_id == descriptor.id
            and descriptor.launcher_api.helper.path == descriptor.folder / contract.entry)


def verify_helper_inputs(descriptor, contract):
    if not matches_entry(descriptor, contract):
        raise ValueError('The host helper declaration changed.')
    reviewed = inputs_for(descriptor, contract) if contract.protocol == PROTOCOL_V2 else contract.helper_files
    for name, expected in reviewed:
        path = _safe_path(descriptor.folder, _relative_path(name, 'Helper input'), 'Helper input', file=True)
        with path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
                raise ValueError(f'The reviewed host helper input changed: {name}')



def _tree_digest(entries):
    """Fingerprint typed paths and fixed-size content digests, including empty directories."""
    loaders = [name for name in LOADER_FILENAMES if name in entries]
    if len(loaders) != 1 or entries[loaders[0]] is None:
        raise ValueError('The reviewed host package needs exactly one loader.')
    entries['loader.js'] = entries.pop(loaders[0])
    tree = hashlib.sha256()
    for path, digest in sorted(entries.items()):
        tree.update(b'D' if digest is None else b'F')
        tree.update(path.encode('utf-8') + b'\\0')
        if digest is not None:
            tree.update(digest)
    return tree.hexdigest()


def package_fingerprint(folder, packages):
    entries = {}
    for name, _, directory in _folder_entries(folder, packages.limits):
        if directory:
            entries[name] = None
            continue
        path = folder / name
        before = _ordinary(path, directory=False)
        with path.open('rb') as stream:
            if not os.path.samestat(before, os.fstat(stream.fileno())):
                raise ValueError('A reviewed host package file changed during inspection.')
            entries[name] = hashlib.file_digest(stream, 'sha256').digest()
        after = _ordinary(path, directory=False)
        if not os.path.samestat(before, after) or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError('A reviewed host package file changed during inspection.')
    return _tree_digest(entries)


def approved_tree_fingerprint(archive_path, preview, limits, approved_sha256):
    """Derive the installation fingerprint from the exact approved archive."""
    prefix = preview.package_prefix + '/' if preview.package_prefix else ''
    with archive_path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != approved_sha256:
            raise ValueError('The host package differs from the approved download.')
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            members = {}
            for name, _, directory in _zip_entries(archive, limits):
                if not name.startswith(prefix):
                    continue
                relative = name[len(prefix):].rstrip('/')
                if not relative:
                    continue
                if directory:
                    members[relative] = None
                else:
                    with archive.open(name) as content:
                        members[relative] = hashlib.file_digest(content, 'sha256').digest()
                for parent in PurePosixPath(relative).parents:
                    if parent.parts:
                        members[parent.as_posix()] = None
            expected = _tree_digest(members)
        stream.seek(0)
        if hashlib.file_digest(stream, 'sha256').hexdigest() != approved_sha256:
            raise ValueError('The approved download changed during verification.')
    return expected
