"""Enroll a copied or shared Windows LU client without rerunning client patches."""
import os
from pathlib import Path
import stat
import uuid

from .client_copy import CA_BUNDLES, CopySource, create_client_copy
from .lu_installation import _check_plain, same_directory
from .lu_setup_pair import BUILD
from .edition_clients import validate_reuse


def _read(path):
    for p in (path, *path.parents):
        _check_plain(p)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= 2 * 1024**2:
        raise ValueError("Unexpected client certificate file. No shared client update is possible.")
    with path.open('rb') as stream:
        data = stream.read(info.st_size + 1)
    if len(data) != info.st_size:
        raise ValueError("The client certificate file changed during verification.")
    return data


def _swap(path, original, updated):
    temp = path.with_name('.lu-trust-' + uuid.uuid4().hex)
    with temp.open('xb') as f:
        try:
            f.write(updated)
            f.flush()
            if os.name == 'posix':
                os.fchmod(f.fileno(), path.stat().st_mode & 0o777)
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if _read(path) != original:
            raise ValueError("The client changed while setup was running. Close EVE and retry.")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def extend_bundles(client, pem, verify):
    """Add exactly one already validated local public certificate. Keep all existing trust."""
    originals = {client/name: _read(client/name) for name in CA_BUNDLES}
    changed = {}
    try:
        for path, data in originals.items():
            if pem.replace(b'\r\n',b'\n') in data.replace(b'\r\n',b'\n'):
                continue
            updated = data + b'\n' + pem + b'\n'
            _swap(path, data, updated)
            changed[path] = updated
        verify()
    except Exception:
        for path, updated in changed.items():
            _swap(path, updated, originals[path])
        raise


def enroll(root, inputs, progress, *, new_client=None):
    from .mod_lifecycle_lock import acquire_mod_lifecycle_lock
    from .platform_win import serialize_evejs_client_trust_and_spawn
    from .overview_patch import is_eve_client_running
    from .stock_client_3724492 import (check_stock_certificate, validate_stock_client_files,
                                     _run_stock_check)
    from .lu_inputs import require_separate_client
    from .lu_numbered_receipt import verify_managed
    from .discovery import resolve_client_tq_path
    from .public_install import require
    from .lu_setup_pair import require_pair

    client = resolve_client_tq_path(inputs.client_path)
    choice = inputs.reuse
    if new_client is not None:
        from .edition_clients import SuppliedLUClient
        require(choice is None and client and same_directory(client, new_client),
                "The selected Windows client changed before certificate setup.")
        # Keep inputs.reuse unset so require_separate_client still rejects
        # every existing world. Never infer a previous server from this TQ.
        choice = SuppliedLUClient(str(new_client))
    require(choice and client)
    verify_managed(root, for_setup=True)
    require(require_pair(root, client))
    with serialize_evejs_client_trust_and_spawn(), acquire_mod_lifecycle_lock(client):
        require(not is_eve_client_running(), "Close all EVE clients before sharing this LU client.")
        require_separate_client(client, inputs)
        validate_reuse(choice, client, BUILD)
        validate_stock_client_files(client)
        # A supplied TQ has no registered old server. Never run a script from
        # an inferred dev checkout. Preserve every pre-existing bundle byte.
        old = Path(choice.root) if choice.root else None
        if old is not None:
            check_stock_certificate(old, client)
        progress("Verifying local certificates on an isolated client copy…")
        # The official tool can strip earlier worlds' certificates. It only
        # receives a disposable clean copy. Never copy a server private key.
        cert = root/'_local/certs/xmpp-ca-cert.pem'
        pem = _read(cert).strip()
        require(pem.startswith(b'-----BEGIN CERTIFICATE-----') and pem.endswith(b'-----END CERTIFICATE-----')
                and pem.count(b'-----BEGIN') == 1 and pem.count(b'-----END') == 1)
        artifacts = []
        scratch = root/'_local'/('client-check-'+uuid.uuid4().hex)
        try:
            probe = create_client_copy(CopySource(choice.name, client), scratch, for_lu=True,
                                       progress=progress, on_created=artifacts.append)
            progress("Check the Windows certificate prompt for this Living Universe installation.")
            result = _run_stock_check(root, 'Install-EvEJSCerts.ps1', '-ClientPath', str(probe))
            require(result.returncode == 0, "Windows did not finish certificate setup. "
                    "Retry from your signed-in desktop and review the certificate prompt. "
                    "The selected TQ was left alone.")
            check_stock_certificate(root, probe)
            require(_read(cert).strip() == pem and not is_eve_client_running())
            def verify():
                check_stock_certificate(root, client)
                if old is not None:
                    check_stock_certificate(old, client)
            extend_bundles(client, pem, verify)
        finally:
            for artifact in artifacts:
                artifact.with_prepared_files(['tq/'+name for name in CA_BUNDLES]).remove()
