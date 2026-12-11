"""Verified download HTTPS using the host certificate trust."""
from __future__ import annotations

import os
from pathlib import Path
import ssl
import sys


_LINUX_CA_BUNDLES = (
    Path("/etc/ssl/certs/ca-certificates.crt"),
    Path("/etc/pki/tls/certs/ca-bundle.crt"),
    Path("/etc/ssl/cert.pem"),
)


def update_ssl_context():
    """Return a fresh context; no global patching or verification fallback."""
    if sys.platform == "win32":
        try:
            import truststore
        except ImportError as exc:
            raise ssl.SSLError("Windows update HTTPS requires truststore 0.10.5.") from exc
        # The pinned release fixes concurrent-handshake verification races in
        # older versions. Do not silently use a different vendored copy.
        if truststore.__version__ != "0.10.5":
            raise ssl.SSLError("Windows update HTTPS requires truststore 0.10.5.")
        context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    else:
        context = ssl.create_default_context()
        # A frozen OpenSSL may look for its compiled-in paths on a different
        # distro. Load the host bundle explicitly while honoring user CA overrides.
        if sys.platform.startswith("linux") and not ({"SSL_CERT_FILE", "SSL_CERT_DIR"} & os.environ.keys()):
            bundle = next((path for path in _LINUX_CA_BUNDLES if path.is_file()), None)
            if bundle is not None:
                context.load_verify_locations(cafile=str(bundle))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context
