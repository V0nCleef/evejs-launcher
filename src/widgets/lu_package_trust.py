"""Confirm a separate trust source before handing local LU code to a worker."""
from src.core.public_install import KNOWN_ARCHIVES, read_checksum_file
from src.core.lu_installation import package_sha256_path
from .localized_dialogs import LocalizedInputDialog


def confirm_package(parent, archive, sidecar=None):
    sidecar = sidecar or package_sha256_path(archive)
    if sidecar is None:
        raise ValueError("Put the matching .sha256 file beside the LU archive or choose it manually.")
    expected = read_checksum_file(sidecar, archive.name)
    trusted = KNOWN_ARCHIVES.get(archive.name)
    if trusted is None:
        value, accepted = LocalizedInputDialog.getText(
            parent, "Verify Living Universe",
            "This release is new to this launcher. Paste the 64-character SHA-256 from the official "
            "Daghie/living-universe GitHub release.\nUse a value obtained separately from the downloaded files.")
        if not accepted:
            return None
        trusted = value.strip().lower()
    if trusted != expected:
        raise ValueError("The checksum file differs from the official release checksum. Check both files.")
    return trusted
