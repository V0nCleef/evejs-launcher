"""EveJS path discovery and validation."""
import codecs
import locale
import os
import re
from pathlib import Path
from .host import IS_LINUX

from .evejs_compatibility import SHARED_STORE_EVEJS_VERSIONS, inspect_evejs_runtime
from .server_selection import discover_server_scripts


MISSING_INSTALLATION = "Configured EveJS root was not found"


def installation_folder_present(root: str) -> bool:
    """A missing selection cannot serve a refresh. This is not a validity check."""
    try:
        path = Path(root)
        return path.is_absolute() and path.is_dir()
    except (OSError, ValueError, TypeError):
        return False


def validate_evejs_root(path: str) -> tuple[bool, str]:
    """Validate that a path looks like an EveJS installation root.

    Returns (is_valid, error_message).
    """
    if IS_LINUX:
        from .linux_installation import LinuxInstallation
        try:
            LinuxInstallation.load(path)
        except (OSError, ValueError, RuntimeError) as exc:
            return False, str(exc)
        return True, ""
    p = Path(path)
    if not p.exists():
        return False, f"Path does not exist: {path}"

    if not p.is_dir():
        return False, f"Path is not a directory: {path}"

    resolved_root = p.resolve()
    ca_path = get_ca_cert_path(str(resolved_root))
    required = [
        (ca_path.relative_to(resolved_root).as_posix(), "SSL cert (server may not be configured)"),
        ("tools/ClientSETUP/scripts/EvEJSConfig.bat", "Client config script"),
    ]

    for rel_path, desc in required:
        if not (p / rel_path).exists():
            return False, f"Missing {desc}: {rel_path}{_native_setup_hint(p)}"

    # ── Server start script: accept any StartServer*.bat ─────────────────
    server_bats = discover_server_scripts(p)
    if not server_bats and not (p / "server" / "index.js").exists():
        return False, "Missing server start script (StartServer*.bat) or server/index.js"

    # Accept either an established runtime database or completed static setup.
    game_store = p / "_local" / "gameStore"
    database = game_store / "gamestore.sqlite"
    manifest = game_store / "manifest.json"
    data_dir = game_store / "data"
    static_data_ready = False
    if manifest.is_file() and data_dir.is_dir():
        try:
            static_data_ready = any(entry.is_file() for entry in data_dir.rglob("*"))
        except OSError:
            static_data_ready = False

    # v0.12.6 creates gamestore.sqlite when the Node server first starts. A
    # freshly completed Native setup is valid before that first runtime start
    # when its generated static-data manifest and files are already present.
    if not database.exists() and not static_data_ready:
        return False, (
            "Missing game store: expected _local/gameStore/gamestore.sqlite "
            "or _local/gameStore/manifest.json with populated "
            f"_local/gameStore/data{_native_setup_hint(p)}"
        )

    return True, ""


def _native_setup_hint(root: Path) -> str:
    """Direct the user to the selected release's supported setup entry point."""
    try:
        layout = inspect_evejs_runtime(root)
        supported = layout.config_preflight_supported
        if supported and layout.evejs_version in SHARED_STORE_EVEJS_VERSIONS:
            wizard = root / "SetupEveJSGui.bat"
            if wizard.is_file():
                return f' Run "{wizard}" to finish setup, then select this root again.'
    except (OSError, RuntimeError, TypeError, ValueError):
        supported = False
    setup_script = root / "SetupEveJS.bat"
    if not supported or not setup_script.is_file():
        return ""
    return (
        " Native setup for this selected EveJS root is incomplete. Run "
        f'"{setup_script}" -Mode native, then select this root again.'
    )


def validate_docker_evejs_root(
    path: str,
    compose_file: str = "",
) -> tuple[bool, str]:
    """Validate only the local files required before Docker preflight.

    A pristine Compose project intentionally has no generated certificates or
    databases yet. Runtime, service, endpoint, and initialization checks belong
    to the read-only Docker preflight worker.
    """
    root = Path(path)
    if not root.is_absolute():
        return False, "Docker project root must be an absolute path."
    if not root.exists():
        return False, f"Docker project root does not exist: {path}"
    if not root.is_dir():
        return False, f"Docker project root is not a directory: {path}"

    compose = Path(compose_file) if compose_file else root / "compose.yaml"
    if not compose.is_absolute():
        return False, "Docker Compose file must be an absolute path."
    if not compose.exists():
        return False, f"Docker Compose file does not exist: {compose}"
    if not compose.is_file():
        return False, f"Docker Compose path is not a file: {compose}"
    return True, ""


def resolve_client_tq_path(
    selection: str | Path,
    evejs_root: str | Path = "",
) -> Path | None:
    """Resolve a copied-client selection to its canonical ``tq`` folder.

    Older launcher UI copy asked for ``exefile.exe`` even though profiles,
    overview support, and resource-cache lookup all consume the directory that
    contains ``start.ini`` and ``bin64/exefile.exe``. Accept the common places
    a user may select, but return only that directory contract.
    """
    raw = str(selection).strip().strip('"').strip("'")
    if not raw:
        return None

    root = str(evejs_root).strip()
    if root:
        raw = re.sub(
            r"%EVEJS_REPO_ROOT%",
            lambda _match: root,
            raw,
            flags=re.IGNORECASE,
        )
        if os.sep == "/":
            raw = raw.replace("\\", "/")

    selected = Path(raw).expanduser()
    if selected.is_file():
        if selected.name.casefold() != "exefile.exe":
            return None
        selected = selected.parent

    candidates: list[Path] = []

    def add(candidate: Path) -> None:
        if candidate not in candidates:
            candidates.append(candidate)

    if selected.name.casefold() in {"bin", "bin64"}:
        add(selected.parent)
    add(selected)
    add(selected / "tq")
    add(selected / "EVE" / "tq")
    add(selected / "SharedCache" / "tq")

    for candidate in candidates:
        if (
            candidate.is_dir()
            and (candidate / "start.ini").is_file()
            and (candidate / "bin64" / "exefile.exe").is_file()
        ):
            return candidate
    return None


def find_client_path(evejs_root: str) -> str | None:
    """Extract and canonicalize the copied EVE client path from its batch config."""
    if IS_LINUX:
        from .linux_installation import LinuxInstallation
        try:
            return str(LinuxInstallation.load(evejs_root).client)
        except (OSError, ValueError, RuntimeError):
            return None
    cfg = _client_config_path(evejs_root)
    if not cfg.exists():
        return None

    contents = _read_batch_text(cfg)
    if contents is None:
        return None

    for line in contents.splitlines():
        match = re.match(
            r'^\s*set\s+"?EVEJS_CLIENT_PATH\s*=\s*(.*?)"?\s*$',
            line,
            flags=re.IGNORECASE,
        )
        if match:
            resolved = resolve_client_tq_path(match.group(1), evejs_root)
            return str(resolved) if resolved is not None else None
    return None


def find_dlss5_launch_environment(
    evejs_root: str,
    client_path: str | Path,
) -> dict[str, str]:
    """Return the verified DLSS5 renderer environment for one copied client.

    The DLSS5 integration manager records its intent in ``EvEJSConfig.bat``.
    Launcher users do not execute ``Play.bat``, so honor only the two exact
    managed assignments and only when that config targets the selected client.
    An installation without the DLSS5 marker keeps the launcher's historical
    environment unchanged.
    """
    cfg = _client_config_path(evejs_root)
    contents = _read_batch_text(cfg)
    if contents is None:
        return {}

    marker = _find_batch_assignment(contents, "EVEJS_DLSS5")
    if marker is None or marker.casefold() != "on":
        return {}

    platform = _find_batch_assignment(contents, "TRINITYPLATFORM")
    if platform is None or platform.casefold() != "dx12":
        raise RuntimeError(
            "The selected EveJS root has the DLSS5 marker, but its "
            "TRINITYPLATFORM setting is not dx12. Repair or restore the "
            "DLSS5 integration before launching a client."
        )

    configured_raw = _find_batch_assignment(contents, "EVEJS_CLIENT_PATH")
    configured_client = (
        resolve_client_tq_path(configured_raw, evejs_root)
        if configured_raw is not None
        else None
    )
    selected_client = resolve_client_tq_path(client_path, evejs_root)
    if configured_client is None or selected_client is None:
        raise RuntimeError(
            "The selected EveJS root has the DLSS5 marker, but its copied "
            "client path cannot be verified. Repair the DLSS5 integration "
            "before launching a client."
        )

    try:
        same_client = os.path.samefile(configured_client, selected_client)
    except OSError:
        same_client = False
    if not same_client:
        raise RuntimeError(
            "The selected EveJS root has the DLSS5 marker for a different "
            "copied EVE client. Select the matching client path or repair the "
            "DLSS5 integration before launching."
        )

    return {
        "TRINITYPLATFORM": "dx12",
        "EVEJS_DLSS5": "on",
    }


def _client_config_path(evejs_root: str | Path) -> Path:
    return (
        Path(evejs_root)
        / "tools"
        / "ClientSETUP"
        / "scripts"
        / "EvEJSConfig.bat"
    )


def _find_batch_assignment(contents: str, variable: str) -> str | None:
    """Read one literal ``set`` assignment without executing batch code."""
    escaped = re.escape(variable)
    quoted = re.compile(
        rf'^\s*set\s+"{escaped}\s*=\s*([^\"]*)"\s*$',
        flags=re.IGNORECASE,
    )
    plain = re.compile(
        rf"^\s*set\s+{escaped}\s*=\s*(.*?)\s*$",
        flags=re.IGNORECASE,
    )
    for line in contents.splitlines():
        match = quoted.match(line) or plain.match(line)
        if match:
            return match.group(1).strip()
    return None


def _legacy_batch_encoding() -> str:
    """Return the active Windows ANSI code page for legacy batch files."""
    if os.name == "nt":
        return "mbcs"
    getencoding = getattr(locale, "getencoding", None)
    if callable(getencoding):
        return getencoding()
    return locale.getpreferredencoding(False)


def _read_batch_text(path: Path) -> str | None:
    """Decode modern and Windows-authored batch files without dropping bytes."""
    try:
        raw = path.read_bytes()
    except OSError:
        return None

    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if raw.startswith(codecs.BOM_UTF8):
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return None

    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return raw.decode(_legacy_batch_encoding())
        except (LookupError, UnicodeDecodeError):
            return None


def get_play_bat_path(evejs_root: str) -> Path:
    """Get path to Play.bat."""
    return Path(evejs_root) / "tools" / "ClientSETUP" / "scripts" / "Play.bat"


def get_ca_cert_path(evejs_root: str) -> Path:
    """Use the selected runtime's current CA, even if a stale legacy copy exists."""
    root = Path(evejs_root)
    try:
        directory = inspect_evejs_runtime(root).certificate_directory
    except (OSError, RuntimeError, TypeError, ValueError):
        directory = root / "server" / "certs"
    return directory / "xmpp-ca-cert.pem"
