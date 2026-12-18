"""Configuration persistence for EveJS Launcher."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import tempfile

from .i18n import normalize_language
from .core.host import IS_LINUX, config_directory
from .core.client_renderer import CLIENT_RENDERER_PREFERENCES
from .core.installation_profiles import ensure_profiles, sync_active_profile, InstallationProfileError

log = logging.getLogger(__name__)

APP_NAME = "EveJS-Launcher"
CONFIG_DIR = config_directory()
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_CONFIG = {
    "evejs_root": "",
    "client_path": "",
    "client_settings_mode": "separate",
    "client_renderer": "auto",
    "shared_settings_folder": "",  # Blank uses the launcher-managed SharedSettings folder.
    "shared_settings_source": {},  # Explicit character/account settings template.
    "proxy_url": "http://127.0.0.1:26002",
    "game_port": 26000,
    "auto_start_server": False,
    "auto_start_market": False,
    "runtime_backend": "native",
    "docker_compose_file": "",
    "docker_control_policy": "connect_only",
    "docker_project_name": "",
    "docker_keep_running_on_exit": True,
    "docker_readiness_timeout_sec": 180,
    "server_mode": "modded",  # legacy fallback when no StartServer*.bat exists
    "server_start_preference": "ask",  # "ask" or a filename relative to the EveJS root
    "stagger_delay_sec": 3,
    "auto_login_enabled": True,
    "theme": "dark",
    "close_behavior": "ask",  # First X chooses exit or tray; launcher-wide.
    "language": "en",
    "hidden_characters": [],  # list of character names hidden from UI
    "hide_test_characters": True,  # auto-hide characters belonging to test/GM accounts
    "never_hide_characters": [],  # characters the user explicitly un-hid — auto-hide skips these
    "hidden_character_ids": [],
    "never_hide_character_ids": [],
    "character_visibility_initialized": False,
    "animations_enabled": True,  # cross-fade banner, page transitions, card effects
    "hero_rotation_interval_sec": 6,  # legacy preference; retained for config round-trips
    "deep_signal_enabled": True,  # legacy preference; shell is always enabled
    # ── Audio & LYRA ───────────────────────────────────────────────────────
    "audio_master_muted": False,
    # Music-only mute used by the persistent title-bar control.  Master mute
    # remains a separate Settings/runtime safety switch for music and LYRA.
    "audio_music_muted": False,
    "audio_music_enabled": True,
    "audio_sound_effects_enabled": True,
    "audio_sound_effects_volume": 65,
    "audio_music_volume": 50,         # percent, 0-100
    # Retained only to read older configs; custom music is no longer exposed.
    "audio_music_library": [],
    "audio_voice_enabled": True,
    "audio_voice_volume": 100,        # percent, 0-100
    "audio_voice_engine": "",         # blank selects the platform default
    "audio_voice_locale": "",         # blank follows the system locale
    "audio_voice_name": "",           # blank selects the engine default
    "audio_voice_rate": 0.0,           # QTextToSpeech range, -1.0 to 1.0
    "audio_voice_pitch": 0.0,          # QTextToSpeech range, -1.0 to 1.0
    "audio_announce_character_names": True,
    "audio_announce_results": True,
    "audio_ducking_enabled": True,
    "audio_ducking_level": 100,        # music percent while LYRA speaks
    # ── Auto-update ──────────────────────────────────────────────────────
    "update_auto_check": True,           # auto-check for updates on startup
    "update_check_interval_hours": 6,    # hours between background checks
    "update_skip_version": "",           # version string to skip (DEPRECATED - kept for migration)
    "update_skip_versions": [],          # list of version strings the user has skipped
    "update_last_checked": "",           # ISO timestamp of last successful check
}


if IS_LINUX:
    DEFAULT_CONFIG.update(auto_login_enabled=False, update_auto_check=False, update_check_interval_hours=0)


def _default_config() -> dict:
    """Return a fully independent copy of all default values."""
    return deepcopy(DEFAULT_CONFIG)


def _is_valid_server_start_preference(value: object) -> bool:
    """Return whether *value* is ``ask`` or a root-relative filename."""
    if not isinstance(value, str) or not value.strip():
        return False
    value = value.strip()
    return value.casefold() == "ask" or ("/" not in value and "\\" not in value)


def _legacy_script_filename(value: object) -> str:
    """Extract a filename from an old absolute or relative script value."""
    if not isinstance(value, str) or not value.strip():
        return ""
    return value.strip().replace("\\", "/").rsplit("/", 1)[-1]


def normalize_shared_settings_source(value: object) -> dict:
    """Keep only a complete, bounded identity for the chosen settings profile."""
    if not isinstance(value, dict):
        return {}
    username = value.get("username")
    root = value.get("evejs_root")
    account_id, character_id = value.get("account_id"), value.get("character_id")
    if (not isinstance(username, str) or not username or len(username) > 128
            or username in {".", ".."} or any(c in username for c in '\\/:\r\n\x00"')
            or not isinstance(root, str) or not root or len(root) > 4096
            or any(c in root for c in '\r\n\x00"') or not Path(root).is_absolute()
            or any(type(identifier) is not int or not 0 < identifier < 2**63
                   for identifier in (account_id, character_id))):
        return {}
    return {"username": username, "account_id": account_id,
            "character_id": character_id, "evejs_root": root}


def _migrate(stored: dict) -> dict:
    """Migrate known settings while retaining unrelated persisted preferences."""
    migrated = dict(stored)
    migrated["close_behavior"] = (
        migrated.get("close_behavior") if migrated.get("close_behavior") in ("ask", "exit", "tray") else "ask"
    )
    migrated["client_settings_mode"] = (
        "shared" if migrated.get("client_settings_mode") == "shared" else "separate"
    )
    if migrated.get("client_renderer") not in CLIENT_RENDERER_PREFERENCES:
        migrated["client_renderer"] = DEFAULT_CONFIG["client_renderer"]
    migrated["shared_settings_folder"] = _string_setting(migrated.get("shared_settings_folder"))
    migrated["shared_settings_source"] = normalize_shared_settings_source(migrated.get("shared_settings_source"))
    preference = migrated.get("server_start_preference")
    if _is_valid_server_start_preference(preference):
        normalized = str(preference).strip()
        preference = "ask" if normalized.casefold() == "ask" else normalized
    else:
        preference = _legacy_script_filename(migrated.get("server_start_script")) or "ask"

    migrated["server_start_preference"] = preference
    migrated["runtime_backend"] = _runtime_backend(migrated.get("runtime_backend"))
    migrated["docker_compose_file"] = _string_setting(migrated.get("docker_compose_file"))
    migrated["docker_control_policy"] = _control_policy(migrated.get("docker_control_policy"))
    migrated["docker_project_name"] = _string_setting(migrated.get("docker_project_name"))
    migrated["docker_keep_running_on_exit"] = _bool_setting(
        migrated.get("docker_keep_running_on_exit"), default=True
    )
    # New configs enable automatic login; malformed persisted values fail
    # closed, while a real saved False remains an explicit opt-out.
    migrated["auto_login_enabled"] = _bool_setting(
        migrated.get("auto_login_enabled"),
        default=(
            DEFAULT_CONFIG["auto_login_enabled"]
            if "auto_login_enabled" not in migrated
            else False
        ),
    )
    migrated["deep_signal_enabled"] = _bool_setting(
        migrated.get("deep_signal_enabled"), default=True
    )
    migrated["language"] = normalize_language(migrated.get("language"))
    _migrate_audio_settings(migrated)
    for legacy_key in (
        "server_start_script",
        "server_start_scripts",
        "server_script_prompted",
    ):
        migrated.pop(legacy_key, None)
    _normalize_settings(migrated)
    return migrated


def _runtime_backend(value: object) -> str:
    return value if isinstance(value, str) and value in {"native", "docker_compose"} else "native"


def _control_policy(value: object) -> str:
    return value if isinstance(value, str) and value in {"connect_only", "managed"} else "connect_only"


_INTEGER_SETTING_RANGES = {
    "game_port": (1, 65535),
    "docker_readiness_timeout_sec": (30, 900),
    "stagger_delay_sec": (0, 30),
    # Zero predates the Settings control and disables the repeating timer.
    "update_check_interval_hours": (0, 72),
    "hero_rotation_interval_sec": (0, 2_147_483),
}


def _integer_setting(value: object, *, default: int, minimum: int, maximum: int) -> int:
    """Normalize integer preferences without truncating fractions or Booleans."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    if isinstance(value, float) and (not math.isfinite(value) or not value.is_integer()):
        return default
    try:
        numeric = int(value)
    except (ValueError, OverflowError):
        return default
    return numeric if minimum <= numeric <= maximum else default


def _normalize_settings(migrated: dict) -> None:
    """Make supported field types safe for consumers without discarding a profile.

    Unknown keys remain untouched. Lists in the current schema contain names,
    versions or paths; keep valid entries rather than losing an entire list to
    one malformed member. Audio's more specific normalization runs first.
    """
    for key, default in DEFAULT_CONFIG.items():
        value = migrated.get(key, default)
        if isinstance(default, bool):
            migrated[key] = _bool_setting(value, default=default)
        elif isinstance(default, str):
            migrated[key] = value if isinstance(value, str) else default
        elif isinstance(default, list):
            migrated[key] = (
                [item for item in value if isinstance(item, str)]
                if isinstance(value, list)
                else []
            )

    for key, (minimum, maximum) in _INTEGER_SETTING_RANGES.items():
        migrated[key] = _integer_setting(
            migrated.get(key), default=DEFAULT_CONFIG[key],
            minimum=minimum, maximum=maximum,
        )
    if migrated["server_mode"] not in {"vanilla", "modded"}:
        migrated["server_mode"] = DEFAULT_CONFIG["server_mode"]


def _string_setting(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _path_list_setting(value: object) -> list[str]:
    """Normalize the retired personal-library field for silent compatibility.

    A single string is accepted for compatibility with the earliest local
    playlist prototype. Existence is deliberately not part of migration so an
    older configuration can round-trip without losing data, even though the
    launcher no longer exposes custom-music controls.
    """
    candidates = [value] if isinstance(value, str) else value
    if not isinstance(candidates, (list, tuple)):
        return []

    paths: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        if not isinstance(candidate, str):
            continue
        path = candidate.strip()
        identity = path.casefold()
        if not path or identity in seen:
            continue
        seen.add(identity)
        paths.append(path)
    return paths


def _bool_setting(value: object, *, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _percent_setting(value: object, *, default: int) -> int:
    """Return a finite integer percentage clamped to 0-100."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    return int(round(max(0, min(100, value))))


def _speech_axis_setting(value: object, *, default: float = 0.0) -> float:
    """Return a finite QTextToSpeech rate/pitch value clamped to -1..1."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    return float(max(-1.0, min(1.0, value)))


_AUDIO_SETTING_ALIASES = {
    "master_muted": "audio_master_muted",
    "music_muted": "audio_music_muted",
    "music_enabled": "audio_music_enabled",
    "music_volume": "audio_music_volume",
    "music_library": "audio_music_library",
    "voice_enabled": "audio_voice_enabled",
    "voice_volume": "audio_voice_volume",
    "tts_engine": "audio_voice_engine",
    "tts_locale": "audio_voice_locale",
    "tts_voice": "audio_voice_name",
    "tts_rate": "audio_voice_rate",
    "tts_pitch": "audio_voice_pitch",
    "voice_announce_names": "audio_announce_character_names",
    "voice_announce_results": "audio_announce_results",
    "voice_duck_music": "audio_ducking_enabled",
    "voice_ducking_percent": "audio_ducking_level",
}


def _migrate_audio_settings(migrated: dict) -> None:
    """Migrate early prototype names and normalize every audio setting in-place."""
    has_explicit_music_mute = (
        "audio_music_muted" in migrated or "music_muted" in migrated
    )
    for legacy_key, current_key in _AUDIO_SETTING_ALIASES.items():
        if current_key not in migrated and legacy_key in migrated:
            migrated[current_key] = migrated[legacy_key]
        migrated.pop(legacy_key, None)

    # Interface cues were retired as a product feature.  Drop both the
    # prototype names and their later persisted names instead of carrying
    # invisible, inactive settings forward indefinitely.
    for retired_key in (
        "ui_sounds_enabled",
        "ui_sounds_volume",
        "audio_ui_sounds_enabled",
        "audio_ui_sounds_volume",
    ):
        migrated.pop(retired_key, None)

    legacy_master_muted = _bool_setting(
        migrated.get("audio_master_muted"), default=False
    )
    # The former title-bar control persisted a master mute even though users
    # understood it as the soundtrack button. Transfer that state once when
    # no dedicated music choice exists, then retire the persisted master mute
    # so it cannot silently suppress LYRA after this upgrade.
    if not has_explicit_music_mute:
        migrated["audio_music_muted"] = legacy_master_muted
    migrated["audio_master_muted"] = False
    migrated["audio_music_muted"] = _bool_setting(
        migrated.get("audio_music_muted"), default=False
    )
    migrated["audio_sound_effects_enabled"] = _bool_setting(
        migrated.get("audio_sound_effects_enabled"), default=True
    )
    migrated["audio_sound_effects_volume"] = _percent_setting(
        migrated.get("audio_sound_effects_volume"), default=65
    )
    migrated["audio_music_enabled"] = _bool_setting(
        migrated.get("audio_music_enabled"), default=True
    )
    migrated["audio_music_volume"] = _percent_setting(
        migrated.get("audio_music_volume"), default=50
    )
    migrated["audio_music_library"] = _path_list_setting(
        migrated.get("audio_music_library")
    )
    migrated["audio_voice_enabled"] = _bool_setting(
        migrated.get("audio_voice_enabled"), default=True
    )
    migrated["audio_voice_volume"] = _percent_setting(
        migrated.get("audio_voice_volume"), default=100
    )
    for key in ("audio_voice_engine", "audio_voice_locale", "audio_voice_name"):
        migrated[key] = _string_setting(migrated.get(key))
    migrated["audio_voice_rate"] = _speech_axis_setting(
        migrated.get("audio_voice_rate")
    )
    migrated["audio_voice_pitch"] = _speech_axis_setting(
        migrated.get("audio_voice_pitch")
    )
    migrated["audio_announce_character_names"] = _bool_setting(
        migrated.get("audio_announce_character_names"), default=True
    )
    migrated["audio_announce_results"] = _bool_setting(
        migrated.get("audio_announce_results"), default=True
    )
    migrated["audio_ducking_enabled"] = _bool_setting(
        migrated.get("audio_ducking_enabled"), default=True
    )
    migrated["audio_ducking_level"] = _percent_setting(
        migrated.get("audio_ducking_level"), default=100
    )


def _compatible_profiles(raw):
    """Treat explicit foreign installation records as unavailable in this launcher.

    An old preference by itself is not evidence that registered stock worlds
    are incompatible. Never consult unsupported folders during normalization.
    """
    def supported(settings):
        return isinstance(settings, dict) and settings.get("installation_kind", "evejs") == "evejs"

    entries = raw.get("installation_profiles")
    if entries is None and supported(raw):
        return raw, False
    if isinstance(entries, list) and not any(
        isinstance(row, dict) and isinstance(row.get("settings"), dict)
        and not supported(row["settings"]) for row in entries
    ) and (entries or supported(raw)):
        return raw, False
    if not isinstance(entries, list) and supported(raw):
        return raw, False

    safe = _default_config()
    safe.update(auto_login_enabled=False, auto_start_server=False, auto_start_market=False)
    if not isinstance(entries, list) or not 1 <= len(entries) <= 64:
        return safe, True
    keep = [row for row in entries if isinstance(row, dict) and supported(row.get("settings"))]
    if not keep:
        return safe, True
    active = raw.get("active_installation_profile", "default")
    try:
        fallback = not any(row["id"] == active for row in keep)
        view = dict(raw, installation_profiles=keep,
                    active_installation_profile=keep[0]["id"] if fallback else active)
        view.pop("installation_kind", None)
        if not any(row["id"] == view.get("startup_installation_profile") for row in keep):
            view.pop("startup_installation_profile", None)
        view = ensure_profiles(view)
    except (InstallationProfileError, KeyError):
        return safe, True
    if fallback:
        # Never launch a replacement world merely because a different world
        # had been selected by a configuration copied from elsewhere.
        view.update(auto_login_enabled=False, auto_start_server=False, auto_start_market=False)
        view = sync_active_profile(view)
    return view, True


def _preserve_before_filtering():
    """Never replace a mixed registry without a byte-exact adjacent recovery copy."""
    if not CONFIG_FILE.is_file():
        return
    original = CONFIG_FILE.read_bytes()
    try:
        old = json.loads(original.decode("utf-8-sig"))
    except (UnicodeError, ValueError):
        return
    if not isinstance(old, dict) or not _compatible_profiles(old)[1]:
        return
    backup = CONFIG_FILE.with_name(CONFIG_FILE.name + ".before-unsupported-profiles")
    try:
        with backup.open("xb") as stream:
            stream.write(original)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        pass
    import stat
    info = backup.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400
            or backup.resolve(strict=True) != backup or backup.read_bytes() != original
            or CONFIG_FILE.read_bytes() != original):
        raise InstallationProfileError("The original installation registry could not be preserved.")


def load() -> dict:
    """Load config, merging with defaults."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if CONFIG_FILE.exists():
        try:
            # ``utf-8-sig`` accepts ordinary UTF-8 and the BOM emitted by
            # Windows PowerShell's JSON tooling. A valid launcher config must
            # not be quarantined merely because it carries that marker.
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict):
                raise ValueError("configuration root must be a JSON object")
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = CONFIG_FILE.with_name(f"{CONFIG_FILE.name}.{stamp}.broken")
            try:
                os.replace(CONFIG_FILE, backup)
                log.warning("Invalid configuration moved to %s: %s", backup, exc)
            except OSError:
                log.exception("Invalid configuration could not be backed up: %s", CONFIG_FILE)
            return _default_config()

        raw, protected = _compatible_profiles(raw)
        if protected:
            log.warning("Skipped incompatible installations. The original registry is preserved.")
        stored = _migrate(raw)
        repaired = [
            key for key in DEFAULT_CONFIG
            if key in raw and (
                type(raw[key]) is not type(stored[key]) or raw[key] != stored[key]
            )
        ]
        if repaired:
            # Field names are useful diagnostics; paths, accounts and values
            # are private. Leave the original file intact until an explicit save.
            log.warning("Normalized persisted configuration fields: %s", ", ".join(repaired))
        cfg = _default_config()
        cfg.update(stored)
        try:
            cfg = ensure_profiles(cfg)
            _normalize_settings(cfg)
        except InstallationProfileError:
            # Preserve the original registry for recovery, and refuse to hide
            # its error by silently replacing the file with a fresh registry.
            log.exception("Installation profile registry is invalid; original config preserved")
            cfg["installation_profile_error"] = "The installation registry is invalid. Restore the configuration backup before changing profiles."
        return cfg
    from .core.installation_profiles import fresh_launch_settings
    return ensure_profiles({**_default_config(), **fresh_launch_settings()})


def save(cfg: dict) -> None:
    """Atomically save config using a temporary file beside the destination."""
    caller_cfg = cfg
    cfg, _ = _compatible_profiles(cfg)
    cfg = sync_active_profile(cfg)
    _preserve_before_filtering()
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if CONFIG_FILE.is_file():
        try:
            previous = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
            if isinstance(previous, dict) and "installation_profiles" not in previous:
                backup = CONFIG_FILE.with_name(CONFIG_FILE.name + ".before-installation-profiles")
                if not backup.exists():
                    with backup.open("xb") as stream:
                        stream.write(CONFIG_FILE.read_bytes())
                        stream.flush()
                        os.fsync(stream.fileno())
        except (ValueError, UnicodeError):
            pass
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=CONFIG_DIR,
            prefix=f".{CONFIG_FILE.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(cfg, temporary, indent=2)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_path, CONFIG_FILE)
        caller_cfg.clear()
        caller_cfg.update(cfg)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def get_setting(key: str):
    """Get a single setting value."""
    return load().get(key)


def set_setting(key: str, value) -> None:
    """Update a single setting."""
    cfg = load()
    cfg[key] = value
    save(cfg)
