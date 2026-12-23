"""Report intentional stock Market termination separately from an ordinary exit."""
import hashlib
import logging
from pathlib import Path, PurePosixPath
import re
import signal
import subprocess

WINDOWS_HASH = "0f6e70ea63d33711c8f5b4f238be778e96402c782dcd1709ef15c2c2d0e83ed2"
WINDOWS_STOP = 0x45564D
WINDOWS_IMAGE = "externalservices/market-server/target/release/market-server.exe"
VERSION = "261130.2"


def windows_image(root):
    """Only opt in the reviewed stock image. Never broaden LU or Cargo handling."""
    from .lu_authors import lu_source_registration
    from .mod_api_manifest import _safe_path
    from .mod_evejs_compatibility import installed_evejs_version
    root = Path(root).absolute()
    try:
        if lu_source_registration(str(root)) is not None or installed_evejs_version(root) not in (VERSION, "261223.2"):
            return None
        image = _safe_path(root, PurePosixPath(WINDOWS_IMAGE), "Market executable", file=True)
        with image.open('rb') as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() == WINDOWS_HASH:
                return image.resolve(strict=True)
    except (OSError, ValueError):
        return None
    return None


def setup_stock_path(root, image):
    """Only after verified_market_binary or an authenticated handoff from that path."""
    identity = hashlib.sha256(str(root).encode()).hexdigest()[:16]
    directory = root.parent / ".evejs-linux-runtime" / identity / "market-builds"
    return (root.is_absolute() and image.parent.parent == directory
            and re.fullmatch("[0-9a-f]{64}", image.parent.name) is not None
            and image.name == "market-server")


def windows_stop(proc):
    """Apply the existing Windows terminate operation to the verified held handle."""
    import ctypes
    from .process_identity_win import capture_process_identity, _kernel
    identity = capture_process_identity(proc)
    if (getattr(proc, "market_cargo_wrapper", False) or identity.pid != proc.pid
            or Path(identity.image) != proc.stock_market_image
            or windows_image(proc.stock_market_image.parents[4]) != proc.stock_market_image
            or proc.poll() is not None):
        raise ValueError("Market ownership or image changed.")
    if not _kernel.TerminateProcess(int(proc._handle), WINDOWS_STOP):
        raise ctypes.WinError(ctypes.get_last_error())
    return True


def linux_stop(proc):
    # A supervisor can return a successful RPC for an already exited child.
    # Only a positive delivery reply can account for a subsequent SIGINT exit.
    from .linux_supervisor import SupervisedServiceProcess
    if (not isinstance(proc, SupervisedServiceProcess)
            or proc.termination_signal != signal.SIGINT
            or Path(proc.descriptor["image"]) != proc.stock_market_image):
        raise ValueError("Market supervisor or image changed.")
    reply = proc._query("signal", signal=int(signal.SIGINT))
    return reply.get("signalSent") is True and reply.get("code") is None


def stop_stock(proc, game_stopped, timeout):
    """Return stopped, error, actual wait code and evidence of a requested termination."""
    from .host import IS_WINDOWS
    expected = WINDOWS_STOP if IS_WINDOWS else -int(signal.SIGINT)
    issued = False
    try:
        code = proc.poll()
        if code is None:
            if not game_stopped:
                return False, "Market is still running because Game did not stop.", None, False
            issued = windows_stop(proc) if IS_WINDOWS else linux_stop(proc)
            try:
                code = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                code = proc.poll()
    except Exception as exc:
        try:
            code = proc.poll()
        except Exception:
            code = None
        if type(code) is int:
            return True, f"Market exited with code {code} during an unverified stop.", code, False
        return False, f"Could not verify Market shutdown: {exc}", None, False
    if type(code) is not int:
        return False, "Market has not confirmed shutdown. Check Market Console before restarting.", None, False
    if code == 0:
        return True, None, code, False
    if issued and code == expected:
        logging.getLogger(__name__).info(
            "Stock Market terminated by launcher request (code %d). Graceful cleanup unverified.", code)
        return True, None, code, True
    return True, f"Market exited unexpectedly with code {code}. Check Market Console before restarting.", code, False
