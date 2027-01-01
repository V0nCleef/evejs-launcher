"""Select the active LU issuer in an already trusted, shared EVE client.

Build 3724492's TLS library uses the first matching issuer for the local
chat and gateway certificates. Different LU worlds can have identically
named CAs with different keys. OS trust and the list of CAs must not change.
"""
from __future__ import annotations

import logging
from pathlib import Path
import re
import ssl

from .client_copy import CA_BUNDLES
from .lu_authors import lu_source_registration
from .lu_reuse import _read, _swap
from .overview_patch import is_eve_client_running

log = logging.getLogger(__name__)

_CA = "_local/certs/xmpp-ca-cert.pem"
_PEM = re.compile(rb"-----BEGIN CERTIFICATE-----[^-]+-----END CERTIFICATE-----")
_INVALID = ("Could not verify this world's chat certificate in the selected TQ. "
            "Close EVE and check the client prepared for this Living Universe installation.")
_BUSY = "Close all EVE clients once to switch this TQ's chat certificate, then launch again."
_MISMATCH = "The Docker world and Proton setup use different client certificates."
_SWITCH_FAILED = ("Could not switch the chat certificate. Close EVE and check that the "
                  "selected TQ is writable, then launch again.")


def _ca_subject(der: bytes):
    # Inspect one public certificate at a time. Never use the host TLS library's
    # ordering of a multi-certificate store to predict the game's choice.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=der)
    roots = context.get_ca_certs()
    return roots[0]["subject"] if len(roots) == 1 else None


def _prefer(bundle: bytes, selected: bytes, subject: tuple) -> bytes:
    blocks = list(_PEM.finditer(bundle))
    if (len(blocks) > 1024 or len(blocks) != bundle.count(b"-----BEGIN CERTIFICATE-----")
            or len(blocks) != bundle.count(b"-----END CERTIFICATE-----")):
        raise ValueError(_INVALID)
    certificates = [ssl.PEM_cert_to_DER_cert(m.group().decode("ascii")) for m in blocks]
    if certificates.count(selected) != 1:
        raise ValueError(_INVALID)
    index = certificates.index(selected)
    for position in range(index):
        if _ca_subject(certificates[position]) == subject:
            # Swap just the two PEM spans. Preserve comments, CRLFs, unrelated
            # roots and any further rollback worlds byte for byte.
            old, active = blocks[position], blocks[index]
            return (bundle[:old.start()] + active.group() + bundle[old.end():active.start()]
                    + old.group() + bundle[active.end():])
    return bundle


def prefer_lu_client_ca(root: Path, client: Path, *, donor: Path | None = None, proton=False) -> None:
    """Call only after the backend and client checks, under both launch locks."""
    if lu_source_registration(str(root)) is None:
        return
    if proton:
        from .linux_client import client_trust_bundles
        paths = client_trust_bundles(client)
    else:
        paths = tuple(client / name for name in CA_BUNDLES)
    try:
        pem = _read(root / _CA)
        reference = _read(donor / _CA) if donor is not None and donor != root else pem
    except (OSError, ValueError) as exc:
        raise ValueError(_INVALID) from exc
    if reference != pem:
        raise ValueError(_MISMATCH)
    try:
        if not _PEM.fullmatch(pem.strip()):
            raise ValueError(_INVALID)
        selected = ssl.PEM_cert_to_DER_cert(pem.strip().decode("ascii"))
        subject = _ca_subject(selected)
        if not subject or not paths:
            raise ValueError(_INVALID)
        originals = {path: _read(path) for path in paths}
        # Most clients have two identical files. Check each distinct input once.
        prepared = {data: _prefer(data, selected, subject) for data in set(originals.values())}
    except (OSError, ValueError) as exc:
        raise ValueError(_INVALID) from exc
    changes = [(path, data) for path, data in originals.items() if prepared[data] != data]
    if changes and is_eve_client_running():
        raise ValueError(_BUSY)

    written = []
    try:
        for path, data in changes:
            _swap(path, data, prepared[data])
            written.append(path)
        if (_read(root / _CA) != pem or (donor is not None and donor != root and _read(donor / _CA) != pem)
                or (proton and client_trust_bundles(client) != paths)
                or any(_read(path) != prepared[data] for path, data in originals.items())):
            raise ValueError(_INVALID)
    except Exception as error:
        # Never overwrite an external edit to either bundle during recovery.
        for path in reversed(written):
            data = originals[path]
            try:
                _swap(path, prepared[data], data)
            except (OSError, ValueError) as rollback:
                log.error("Could not restore a changed LU client certificate bundle: %s", rollback)
        raise ValueError(_SWITCH_FAILED) from error
    if written:
        log.info("Selected this LU world's chat and gateway certificate in %d EVE bundle(s).", len(written))
