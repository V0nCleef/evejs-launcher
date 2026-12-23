"""Build a changed-helper transition using the original builder's tree algorithm.

Use only when the old and new host code have each been reviewed. The helper
entry and runtime files are automatic. List any extra host inputs, including
configuration or scripts in a docs or tests directory, for the relevant ZIP.
"""
import argparse
import json
from pathlib import Path
import zipfile

from build_managed_update import inspect_release, same_lifecycle


def inspect(path, extra):
    with zipfile.ZipFile(path) as archive:
        manifests = [k for k in archive.namelist() if k.split('/')[-1] == 'evejs-launcher.mod.json']
        if len(manifests) != 1:
            raise ValueError('Expected one descriptor.')
        prefix = manifests[0].removesuffix('evejs-launcher.mod.json')
        names = {k.removeprefix(prefix) for k in archive.namelist() if not k.endswith('/')}
    loaders = {'loader.js', 'loader.js.disabled', 'loader.js.off', 'loader.js.bak'}
    selected = {k for k in names if k not in loaders and k != 'evejs-launcher.mod.json'
                and not k.startswith(('tests/', 'docs/', 'screenshots/')) and not k.lower().endswith('.md')}
    return inspect_release(path, selected | set(extra))


def build(old_zip, new_zip, old_extra=(), new_extra=()):
    old, source, _, original = inspect(old_zip, old_extra)
    new, target, digest, candidate = inspect(new_zip, new_extra)
    before, after = old.pop('version'), new.pop('version')
    api = new.get('launcherApi') or {}
    required = {'install', 'verify', 'prepare_disable', 'prepare_remove', 'recover'}
    if (not same_lifecycle(old, new) or before == after or new['kind'] != 'loader'
            or new['activation']['strategy'] != 'loader_rename' or new['restart'] != 'game_server'
            or 'docker' not in new['supportedBackends'] or 'docker' in new or api.get('version') != 1
            or 'enabledUpdate' in api or api['helper']['runtime'] != 'node'
            or not required <= set(api['capabilities']) <= required | {'prepare_profile'}):
        raise ValueError('Use the same eligible Node helper declaration and distinct versions.')
    if source == target:
        raise ValueError('Use build_managed_update.py for an unchanged host helper.')
    contract = dict(protocol='evejs-managed-host-update-v2', id=new['id'], fromVersion=before,
                    version=after, fromPackageFingerprint=original, toPackageFingerprint=candidate,
                    zipSHA256=digest, helperEntry=api['helper']['path'], fromHelperFiles=source, helperFiles=target)
    data = json.dumps(contract, sort_keys=True, separators=(',', ':')).encode('utf-8')
    if max(len(source), len(target)) > 256 or len(data) > 65536:
        raise ValueError('Host input limits exceeded.')
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old_zip', type=Path)
    parser.add_argument('new_zip', type=Path)
    parser.add_argument('--old-input', action='append', default=[])
    parser.add_argument('--new-input', action='append', default=[])
    args = parser.parse_args()
    payload = build(args.old_zip, args.new_zip, args.old_input, args.new_input)
    output = args.new_zip.with_suffix('.managed-update.json')
    with output.open('xb') as f:
        f.write(payload)
    print(output)
