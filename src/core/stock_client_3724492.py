"""Identity and mandatory Windows launch gates for the reviewed stock client."""

from contextlib import contextmanager
import hashlib
import logging
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
from urllib.parse import urlsplit

from .evejs_compatibility import SHARED_STORE_EVEJS_VERSIONS
from .mod_evejs_compatibility import installed_evejs_version
from .platform import get_hidden_process_flags


log = logging.getLogger(__name__)
STOCK_CLIENT_BUILD = "3724492"
_LU_OFFLINE_CHECK_SHA256 = "a0f5fc8c834bedb18ce0c4670d684a150e957be9ab8384aff3f84ce66e27ac15"
# Known prepared variants from this release's three client patch recipes.
_PREPARED_FILES = {
    "blue.dll": (12068352, "fd73c0ebd68dcd8fd30471e85cdc984ad92c5653a7f03903ae99db14ee33e545"),
    "launchdarkly_stackless_client_sdk.pyd": (
        11079680, "6dd06556e3a5e5776f3f37dafefea421e21cc81ca9c831353b104a13ad02e9ff",
    ),
    "exefile.exe": (992768, "5a26f6b9838963d6b687d433f4b11cb28bd1cf3a1670ad691d2df394c88cd575"),
}
_SETUP_MESSAGE = "Use EveJS Setup to prepare a separate copy of EVE client build 3724492."


def verify_stock_client_pair(root: str | Path, client: Path) -> bool:
    """Check launch identity before touching a profile or its client files."""
    try:
        modern = installed_evejs_version(root) in SHARED_STORE_EVEJS_VERSIONS
    except OSError:
        modern = False
    ini = client / "start.ini"
    try:
        if not ini.is_file() or ini.stat().st_size > 64 * 1024:
            raise OSError("Cannot read start.ini")
        text = ini.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        if modern:
            raise RuntimeError(_SETUP_MESSAGE) from exc
        return False
    fields = {key: [] for key in ("build", "server", "cryptopack")}
    for key, value in re.findall(r"(?im)^\s*(build|server|cryptoPack)[ \t]*=([^\r\n]*)", text):
        fields[key.casefold()].append(value.strip())
    if not modern:
        if STOCK_CLIENT_BUILD in fields["build"]:
            raise RuntimeError("Client 3724492 requires a supported EveJS release. Select the client prepared for this installation.")
        return False
    if fields != {"build": [STOCK_CLIENT_BUILD], "server": ["127.0.0.1"], "cryptopack": ["Placebo"]}:
        raise RuntimeError(_SETUP_MESSAGE)
    return True


def validate_stock_client_files(client: Path) -> None:
    """Reject links and unprepared binaries before a launcher spawn."""
    for path in (client, *client.parents, client / "start.ini", client / "bin64"):
        _ordinary_path(path)
    for name, (size, digest) in _PREPARED_FILES.items():
        path = client / "bin64" / name
        try:
            _ordinary_path(path)
            with path.open("rb") as stream:
                valid = (
                    os.fstat(stream.fileno()).st_size == size
                    and hashlib.file_digest(stream, "sha256").hexdigest() == digest
                )
        except OSError as exc:
            raise RuntimeError(f"Could not verify the prepared {name}. {_SETUP_MESSAGE}") from exc
        if not valid:
            raise RuntimeError(f"{name} differs from the prepared EveJS 3724492 client. {_SETUP_MESSAGE}")


def _ordinary_path(path: Path, *, missing_ok: bool = False) -> None:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        if missing_ok:
            return
        raise
    if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise RuntimeError(f"EveJS build 3724492 requires an ordinary local path. Found a link at {path}.")


def stock_client_proxy_port(url: str, game_host: str) -> int:
    parsed = urlsplit(url)
    if (game_host != "127.0.0.1" or parsed.scheme != "http" or parsed.hostname != "127.0.0.1"
            or parsed.username is not None or parsed.password is not None or parsed.path not in {"", "/"}
            or parsed.query or parsed.fragment or not parsed.port):
        raise RuntimeError("EveJS build 3724492 requires the Game and proxy endpoints on 127.0.0.1.")
    return parsed.port


@contextmanager
def _offline_probe_script(root: Path, script: Path):
    """Keep the installed checker intact. LU freight planning can block both listeners for >7s."""
    if script.name == "Test-EvEJSOfflineServer.ps1" and (root / "config/lu-version.json").is_file():
        with script.open("rb") as stream:
            data = stream.read(65536)
        # These exact scripts receive an explicit RepoRoot. Only extend their two
        # request timeouts. Future scripts and all certificate checks run as shipped.
        if hashlib.sha256(data).hexdigest() == _LU_OFFLINE_CHECK_SHA256:
            with tempfile.TemporaryDirectory(prefix="evejs-lu-health-") as folder:
                probe = Path(folder) / script.name
                probe.write_bytes(data.replace(b"Timeout = 4000", b"Timeout = 12000"))
                yield probe, 35
                return
    yield script, 20


def _run_stock_check(root: Path, name: str, *arguments: str) -> subprocess.CompletedProcess:
    script = root / "tools/ClientSETUP/scripts" / name
    if not script.is_file() or not script.resolve().is_relative_to(root.resolve()):
        raise RuntimeError(f"The EveJS build 3724492 launch check '{name}' is missing or outside its installation.")
    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    executable = system_root / "System32/WindowsPowerShell/v1.0/powershell.exe"
    # Windows may need the user's consent for CurrentUser root enrollment.
    # Checks during Play must never prompt or change the Windows store.
    enroll = name == "Install-EvEJSCerts.ps1" and len(arguments) == 2 and arguments[0] == "-ClientPath"
    command = [str(executable), "-NoProfile", *([] if enroll else ["-NonInteractive"]), "-ExecutionPolicy", "Bypass",
               "-File", str(script), *arguments]
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in {"EVEJS_DATA_ROOT", "PSMODULEPATH"}}
    env["PSModulePath"] = str(executable.parent / "Modules")
    try:
        with _offline_probe_script(root, script) as (probe, timeout):
            command[command.index("-File") + 1] = str(probe)
            return subprocess.run(command, cwd=root, capture_output=True, text=True, errors="replace",
                                  stdin=subprocess.DEVNULL, timeout=180 if enroll else timeout,
                                  env=env, **({"creationflags": subprocess.CREATE_NEW_CONSOLE} if enroll
                                              else get_hidden_process_flags()))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Could not run the EveJS build 3724492 launch check '{name}': {exc}") from exc


def _check_output(result: subprocess.CompletedProcess) -> str:
    return "\n".join(part.strip() for part in (result.stdout, result.stderr) if part and part.strip())[-2000:]


def check_stock_firewall(root: Path, client: Path) -> None:
    config = root / "tools/ClientSETUP/scripts/EvEJSConfig.bat"
    config_text = ""
    if config.is_file():
        # Values are ASCII, but Windows may encode paths using the active codepage.
        config_text = config.read_text(encoding="utf-8-sig", errors="replace")
    gates = re.findall(r'(?im)^[ \t]*(?:@?set)[ \t]+"?EVEJS_FIREWALL_GATE=([^"\r\n]*)"?[ \t]*$', config_text)
    gate = gates[-1].strip().casefold() if gates else "warn"
    if gate not in {"warn", "enforce"}:
        raise RuntimeError("EVEJS_FIREWALL_GATE in EvEJSConfig.bat must be warn or enforce.")
    result = _run_stock_check(root, "Set-EvEJSFirewall.ps1", "-Mode", "Check", "-ClientPath", str(client),
                              "-ClientExe", str(client / "bin64/exefile.exe"), "-FirewallGate", gate)
    if result.returncode == 2 and gate == "warn":
        log.warning("EveJS firewall recommendation: %s", _check_output(result))
    elif result.returncode != 0:
        raise RuntimeError(f"EveJS build 3724492 firewall check failed. {_check_output(result)}")


def check_stock_certificate(root: Path, client: Path) -> None:
    from .evejs_compatibility import inspect_evejs_runtime

    if not inspect_evejs_runtime(root).certificate_check_only_supported:
        raise RuntimeError("The EveJS build 3724492 certificate check is missing. Verify this installation with EveJS Setup.")
    result = _run_stock_check(root, "Install-EvEJSCerts.ps1", "-CheckOnly", "-ClientPath", str(client))
    if result.returncode:
        if "CA trust gate:" in _check_output(result):
            raise RuntimeError(
                "Windows does not trust this world's local certificate. Close EVE and run "
                "StartClientSetup from this installation. Select the same TQ folder as the launcher "
                f"instead of accepting the default path. Selected TQ: {client}"
            )
        raise RuntimeError(
            "EveJS build 3724492 certificate check failed. Use EveJS Setup to repair certificate trust. "
            + _check_output(result)
        )


def check_stock_offline_backend(root: Path, proxy_port: int) -> None:
    result = _run_stock_check(root, "Test-EvEJSOfflineServer.ps1",
                              "-ProxyUrl", f"http://127.0.0.1:{proxy_port}/", "-RepoRoot", str(root))
    if result.returncode:
        raise RuntimeError(f"EveJS build 3724492 offline connection check failed. {_check_output(result)}")


def prepare_stock_profile_preferences(settings: Path, sentry_dsn: str) -> None:
    """Apply the vendor's two offline prefs to the selected launcher profile."""
    from .shared_settings_profile import _atomic_bytes

    prefs = settings / "prefs.ini"
    backup = settings / "prefs.ini.evejs-offline-backup"
    for path in (prefs, backup, *settings.parents, settings):
        _ordinary_path(path, missing_ok=True)
    exists = prefs.is_file()
    current = prefs.read_bytes() if exists else b""
    lines = current.splitlines(keepends=True)
    kept = b"".join(line for line in lines if not re.match(br"(?i)^[ \t]*(sentry_io_dsn|breakpadUpload)[ \t]*=", line))
    newline = b"\r\n" if not current or b"\r\n" in current else b"\n"
    if kept and not kept.endswith(b"\n"):
        kept += newline
    desired = kept + b"sentry_io_dsn=" + sentry_dsn.encode("ascii") + newline + b"breakpadUpload=0" + newline
    if current != desired:
        settings.mkdir(parents=True, exist_ok=True)
        if exists and not backup.exists():
            # Both writes are atomic while the caller holds the client spawn lock.
            _atomic_bytes(backup, current)
        _atomic_bytes(prefs, desired)
