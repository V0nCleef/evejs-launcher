"""Opt-in changed-helper metadata, separate from the identical-input v1 contract."""
from .local_mod_packages import PackageLimits, _folder_entries
from .mod_loader_state import LOADER_FILENAMES

PROTOCOL_V2 = 'evejs-managed-host-update-v2'


def read_change(obj, release, installed, read_v1, valid_hash):
    from dataclasses import replace
    fields = {'fromHelperFiles', 'toPackageFingerprint'}
    if not fields <= obj.keys() or not valid_hash(obj['toPackageFingerprint']):
        raise ValueError('Missing managed update source or destination evidence.')
    # Reuse v1's exact-key, bounded input map, path and asset digest checks for both ends.
    from .managed_mod_update import PROTOCOL
    common = {k: v for k, v in obj.items() if k not in fields}
    common['protocol'] = PROTOCOL
    target = read_v1(common, release, installed)
    source = read_v1(dict(common, helperFiles=obj['fromHelperFiles']), release, installed)
    if (source.from_version == target.version or source.original == obj['toPackageFingerprint']
            or source.helper_files == target.helper_files):
        raise ValueError('Use the original managed protocol for an unchanged host helper.')
    return replace(target, protocol=PROTOCOL_V2, previous_files=source.helper_files,
                   destination=obj['toPackageFingerprint'])


def required_input(name):
    # All runtime files are mandatory. Authors must also include any host input
    # kept in documentation or tests. The full tree pins every file separately.
    return (name not in LOADER_FILENAMES and name != 'evejs-launcher.mod.json'
            and not name.startswith(('tests/', 'docs/', 'screenshots/'))
            and not name.lower().endswith('.md'))


def inputs_for(descriptor, contract):
    if descriptor.version == contract.from_version:
        inputs = contract.previous_files
    elif descriptor.version == contract.version:
        inputs = contract.helper_files
    else:
        raise ValueError('Unexpected host helper version.')
    required = {name for name, _, directory in _folder_entries(descriptor.folder, PackageLimits())
                if not directory and required_input(name)}
    if not required.issubset(dict(inputs)):
        raise ValueError('The changed host update omits packaged runtime files.')
    return inputs
