"""One local, pre-setup Living Universe download per regular launcher profile."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import tempfile
import uuid

from src import config
from .edition_clients import SuppliedLUClient
from .lu_install_artifact import InstallArtifact
from .lu_installation import load_download, _check_plain
from .public_context import check_destination, check_location


def file():
    return config.CONFIG_DIR / 'public-lu-pending-v1.json'


def pending():
    return os.path.lexists(file())


def require(test):
    if not test:
        raise ValueError('The saved setup or its folders have changed.')


def fingerprint(artifact):
    entries = sorted((str(path), info) for path, info in artifact.entries.items())
    if artifact.restore_empty:
        entries.append(("restore-empty", True))
    return hashlib.sha256(json.dumps(entries, ensure_ascii=True).encode()).hexdigest()


def marker(root, key):
    require(uuid.UUID(hex=key).hex == key)
    return root / ('.evejs-pending-' + key)


def save(w):
    old = getattr(w, 'pending_bytes', None)
    path = file()
    path.parent.mkdir(parents=True, exist_ok=True)
    require(path.read_bytes() == old if pending() else old is None)
    require(w.target in w._created_artifacts and not w._setup_started)
    reuse = w.inputs.reuse
    record = dict(server=str(w.target), client=w.inputs.client_path, backend=w.backend,
                  reuse='manual' if isinstance(reuse, SuppliedLUClient) else 'registered' if reuse else 'new',
                  origin=reuse.root if reuse else '', commit=w.download.commit,
                  archive=w.download.archive_sha256, skip=w.setup_page.skip_firewall.isChecked(),
                  trading=w.setup_page.trading.isChecked(), owned=[], empty=[])
    for root, item in list(w._created_artifacts.items()):
        key = getattr(w, 'pause_keys', {}).get(root)
        if key is None:
            key = uuid.uuid4().hex
            stamp = marker(root, key)
            for parent in (root, *root.parents):
                _check_plain(parent)
            from .lu_install_artifact import _fingerprint
            require(_fingerprint(root.lstat()) == item.entries[Path('.')])
            with stamp.open('xb') as f:
                f.write(key.encode())
            item = item.with_prepared_files([stamp.name])
            w._created_artifacts[root] = item
            w.pause_keys = getattr(w, 'pause_keys', {})
            w.pause_keys[root] = key
        record['owned'].append([str(root), key, fingerprint(item)])
        if item.restore_empty:
            record['empty'].append(str(root))
    raw = json.dumps(record).encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink()
            raise
    try:
        os.replace(tmp, path)
        w.pending_bytes = raw
    finally:
        tmp.unlink(missing_ok=True)


def restore(w):
    path = file()
    _check_plain(path)
    require(path.is_file() and path.stat().st_size <= 256 * 1024)
    raw = path.read_bytes()
    data = json.loads(raw)
    root, client = Path(data['server']), Path(data['client'])
    backend = data['backend']
    require(root.is_absolute() and client.is_absolute() and client.is_dir())
    require(backend in ('native','linux_native','docker') and w.destination_page.backend_combo.findData(backend) >= 0)
    require(type(data['skip']) is bool and type(data['trading']) is bool)
    check_location(root)
    check_location(client)
    check_destination(root, w.inputs)
    require(not client.resolve().is_relative_to(root.resolve()) and not root.resolve().is_relative_to(client.resolve()))
    reuse = None
    if data['reuse'] == 'manual':
        reuse = SuppliedLUClient(str(client))
    elif data['reuse'] == 'registered':
        reuse = next((c for c in w.clients if c.root == data['origin'] and c.selection == str(client)), None)
        require(reuse is not None)
    else:
        require(data['reuse'] == 'new')
    items, keys = {}, {}
    for folder, key, digest in data['owned']:
        target = Path(folder)
        require(target.is_absolute() and target not in items)
        check_location(target)
        check_destination(target, w.inputs)
        stamp = marker(target, key)
        for parent in (stamp, *stamp.parents):
            _check_plain(parent)
        require(stamp.is_file() and stamp.stat().st_size == 32 and stamp.read_bytes() == key.encode())
        if target != root:
            require((target / 'tq').is_dir())
            for row in (*w.inputs.regular_evejs_clients, *w.inputs.living_universe_clients):
                require(not any(p and Path(p).resolve().is_relative_to(target.resolve()) for p in row[-2:]))
        item = InstallArtifact.capture(target, target, shared_assets=target != root,
                                       restore_empty=str(target) in data.get("empty", []))
        require(fingerprint(item) == digest)
        items[target], keys[target] = item, key
    require(root in items)
    receipt = load_download(root)
    require(receipt.commit == data['commit'] and receipt.archive_sha256 == data['archive'])
    w.target, w.download, w.backend = root, receipt, backend
    w.inputs = replace(w.inputs, client_path=str(client), reuse=reuse)
    w._created_artifacts, w.pause_keys, w.pending_bytes = items, keys, raw
    w.setup_page.skip_firewall.setChecked(data['skip'])
    w.setup_page.trading.setChecked(data['trading'])


def consume(w, *, discard=False):
    raw = getattr(w, 'pending_bytes', None)
    if raw is not None:
        require(file().read_bytes() == raw)
    if not discard:
        for root, key in list(getattr(w, 'pause_keys', {}).items()):
            stamp = marker(root, key)
            for parent in (stamp, *stamp.parents):
                _check_plain(parent)
            require(stamp.is_file() and stamp.stat().st_size == 32 and stamp.read_bytes() == key.encode())
            stamp.unlink()
            del w.pause_keys[root]
            w._created_artifacts[root].entries.pop(Path(stamp.name), None)
    if raw is not None:
        file().unlink()
        w.pending_bytes = None
