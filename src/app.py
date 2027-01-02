"""Main application window for EveJS Launcher V2.

Composes the frameless top-level window:
    TitleBar (top)
    NavPanel | QStackedWidget (5 pages; CharactersPage owns its DetailPanel)
    StatusBar (bottom)
    ConsolePanel (overlay child of central widget)

Wires together nav, server, character launching, and process tracking.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from PyQt6.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QSize,
    QThread,
    Qt,
    QTimer,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QCursor, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QMainWindow,
    QProgressDialog,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .widgets.localized_dialogs import (
    LocalizedFileDialog as QFileDialog,
    LocalizedInputDialog as QInputDialog,
    LocalizedMessageBox as QMessageBox,
)

from . import config
from .core.installation_profiles import client_profiles_root
from .i18n import (
    current_language,
    format_character_deletion_confirmation,
    format_ui_phrase,
    set_language,
    translate,
    translate_ui_phrase,
    translate_service_tooltip,
)
from .audio.controller import AudioController
from .audio.events import (
    VoiceEvent,
    service_start_result_event,
    service_stop_result_event,
)
from .constants import APP_TITLE, Page, Ports
from .core.client_launch_queue import (
    AsyncClientLaunchQueue,
    ClientWindowReadinessGate,
)
from .core.dashboard import visible_account_count, visible_character_rows
from .core.character_visibility import (
    VisibilityRef,
    change_visibility,
    migrate_legacy_visibility,
    store_visibility_ids,
    visibility_ids,
)
from .core.discovery import MISSING_INSTALLATION, installation_folder_present, resolve_client_tq_path
from .core.dlss5_uninstall import DLSS5UninstallRequest, DLSS5UninstallResult
from .core.db import (
    Account,
    Character,
    clear_solar_system_name_cache,
    get_character_detail,
    load_accounts,
)
from .core.client_autologin import (
    AutoLoginLaunch,
    inspect_auto_login_capability,
    inspect_client_auto_login_capability,
)
from .core.groups import (
    CharacterGroup,
    GroupValidationError,
    TargetGroupState,
    find_relink_candidates,
    load_target_groups,
    installation_group_identity,
    load_installation_groups,
    prune_deleted_characters,
    resolve_group,
    save_target_groups,
    select_group,
)
from .core.character_order import (
    CharacterOrderError, load_character_order, save_character_order, validate_order,
)
from .core.character_creation import (
    normalize_account_name,
    CharacterCreationRequest,
    CharacterCreationResult,
    normalize_character_name,
)
from .core.character_deletion import (
    CharacterDeletionRequest,
    CharacterDeletionResult,
    CharacterDeletionScope,
)
from .core.launcher import (
    ClientLaunchContext,
    launch_client,
    require_client_endpoints_ready,
    validate_proxy_origin,
    wait_for_client_endpoints,
)
from .core.platform import has_visible_window_for_pid
from .core.mod_lifecycle_lock import (
    ModLifecycleBusyError,
    ModLifecycleLease,
    acquire_mod_lifecycle_lease,
)
from .core.mod_manager import ActivationKind, Mod, active_loader_names, scan_mods
from .core.native_mod_preparation import capture_native_mod_preparation
from .core.mod_management import (
    ManagedModRegistration,
    ManagedModRemovalRequest,
    ManagedModRemovalResult,
    ModDataPolicy,
    ModManagementError,
    read_managed_mod_registration,
)
from .core.mod_activation_state import (
    ActivationPhase,
    ModActivationStateError,
    clear_confirmed_mod_activations,
    fail_mod_activation,
    read_mod_activation_state,
)
from .core.mod_runtime_state import (
    DOCKER_BACKEND,
    NATIVE_BACKEND,
    ModRuntimePlan,
    ModRuntimeSnapshot,
    ModRuntimeStateError,
    ModStatusProtocolError,
    build_docker_mod_runtime_snapshot,
    build_mod_runtime_plan,
    build_native_mod_runtime_snapshot,
    mod_state_key,
    read_server_console_bytes,
    validate_mod_runtime_plan,
    write_mod_runtime_snapshot,
)
from .core.overview_patch import (
    OverviewPatchState,
    inspect_overview_patch,
    is_eve_client_running,
)
from .core.overview_state import (
    OverviewSeparateSettingsRequired,
    OverviewSnapshotRequired,
    add_pending_overview_import,
    load_overview_state,
    pending_overview_source,
    prepare_overview_launch,
    process_overview_ack_files,
    remove_characters_from_overview_state,
)
from .core.platform import (
    center_tool_window_for_process_tree,
    hard_exit,
    launch_tool_wrapper,
)
from .core.process_tracker import ProcessTracker
from .core.profiles import (
    PROFILES_ROOT,
    configure_profile_game_endpoint,
    create_profile,
    get_eve_settings_path,
    prefill_username,
)
from .core.server_launcher import (
    get_native_mod_status_log,
    get_server_console_log,
    get_market_console_log,
    is_server_running,
    inspect_native_market_database,
    start_game_server,
    start_market_server,
)
from .core.server_selection import native_server_mode
from .core.mod_manifest import ModManagerError
from .core.service_status import (
    DockerControlPolicy,
    RuntimeBackend,
    RuntimeSnapshot,
    ServiceState,
    derive_service_state,
)
from .core.runtime.docker_cli import DockerCommandRunner
from .core.runtime.docker_character_creation import (
    DockerCharacterCreationRequest,
    DockerCharacterCreationResult,
    ManagedDockerCharacterCreationController,
)
from .core.runtime.docker_compose import ComposeInspector, ComposeTarget
from .core.runtime.docker_autologin import (
    DockerAutoLoginContextError,
    DockerAutoLoginProbe,
    assert_docker_auto_login_context_current,
    inspect_docker_auto_login_capability,
)
from .core.runtime.docker_controller import DockerLifecycleAction, ManagedComposeController
from .core.runtime.docker_setup import (
    DockerPreflightRequest,
    DockerSetupDraft,
    build_compose_target,
)
from .core.runtime.docker_tools import (
    DockerToolAction,
    DockerToolResult,
    ManagedDockerToolController,
)
from .core.runtime.endpoints import validate_port
from .core.runtime.docker_mods import (
    DockerModApplyResult,
    DockerModBridgeError,
    apply_docker_mod_override,
    attach_docker_mod_override,
    build_docker_mod_override,
    finalize_docker_mod_override,
    has_pending_docker_mod_transaction,
    rollback_docker_mod_override,
)
from .core.runtime.data import (
    RuntimeDataSelection,
    docker_settings_identity,
    inspect_docker_data_source,
    resolve_docker_data_target,
    native_data_selection,
)
from .core import reset_preview
from .core.runtime.portraits import PortraitTarget
from .core.runtime.data_diagnostics import DOCKER_MODS_UNAVAILABLE_MESSAGE
from .core import lu_seed_tools as seed_tools
from .core.tool_catalog import (
    ResolvedTool,
    ResolvedToolAction,
    ToolAction,
    ToolDispatchKind,
    resolve_tools,
)

from .pages.characters_page import CharactersPage
from .pages.home_page import HomePage
from .pages.mods_page import ModsPage
from .pages.settings_page import SettingsPage
from .pages.tools_page import ToolsPage
from .utils.cache import PortraitCache
from .utils.logger import setup_logger
from .widgets.console_panel import ConsolePanel
from .widgets.shipboard_caption import ShipboardCaption
from .widgets.character_groups_dialog import CharacterGroupsDialog
from .widgets.nav_panel import NavPanel
from .widgets.ui_translation import retranslate_widget_tree
from .widgets.new_character_dialog import NewCharacterDialog, NewCharacterDraft
from .widgets.status_bar import StatusBar
from .widgets.title_bar import TitleBar
from .widgets.window_behavior import launcher_startup_geometry, launcher_window_flags
from .core.shared_client_settings import require_shared_settings_support
from .core.shared_settings_profile import (
    SharedSettingsSource, prepare_shared_profile_launch,
)
from .workers.docker_lifecycle_worker import DockerLifecycleWorker
from .workers.docker_character_creation_worker import (
    DockerCharacterCreationWorker,
)
from .workers.docker_log_worker import DockerLogWorker
from .workers.docker_monitor import DockerMonitor, DockerObservation
from .workers.docker_preflight_worker import DockerPreflightWorker
from .workers.docker_tool_worker import DockerToolWorker
from .workers.mod_management_worker import ManagedModRemovalWorker
from .workers.lifecycle import move_worker_to_thread
from .workers.dlss5_uninstall_worker import DLSS5UninstallWorker
from .workers.db_worker import (
    AccountLoadResult,
    AccountLoader,
    CharacterDetailLoader,
    CharacterDetailResult,
    DataLoadFailure,
)
from .workers.client_launch_worker import (
    ClientLaunchFailure,
    ClientLaunchRequest,
    ClientLaunchResult,
    ClientLaunchWorker,
    LaunchedProcess,
)
from .workers.character_creation_worker import (
    CharacterCreationFailure,
    CharacterCreationWorker,
)
from .workers.character_deletion_worker import (
    CharacterDeletionFailure,
    CharacterDeletionWorker,
)
from .workers.overview_patch_worker import (
    OverviewPatchAction,
    OverviewPatchFailure,
    OverviewPatchResult,
    OverviewPatchWorker,
)
from .workers.server_worker import (
    MARKET_READINESS_TIMEOUT_SEC,
    ServiceMonitor,
    ServiceProbe,
    ServiceStartResult,
    ServiceStartWorker,
    ServiceStopResult,
    ServiceStopWorker,
)
from .ui import update_coordinator as update_coordination
from .ui.mod_start_compatibility import (
    ModCompatibilityConsent,
    ModStartCompatibilityChoice,
    ModStartCompatibilityDecision,
    ModStartCompatibilityDialog,
    affected_mods as compatibility_affected_mods,
)
from .updater.checker import UpdateChecker
from .updater.dialog import UpdateDialog
from .updater.installer import UpdateInstallWorker
from .updater.progress_dialog import UpdateProgressDialog

log = setup_logger(__name__)

_NATIVE_MOD_ATTESTATION_TIMEOUT_SEC = 3.0
_NATIVE_MOD_ATTESTATION_POLL_SEC = 0.05
_DOCKER_MOD_POST_RESULT_OBSERVATION_TIMEOUT_MS = 20_000
_CLIENT_WINDOW_READY_TIMEOUT_MS = 60_000
_CLIENT_WINDOW_READY_POLL_MS = 250


@dataclass(frozen=True)
class _DataRequestToken:
    """Private in-process attribution for one asynchronous data request."""

    sequence: int
    settings_generation: int
    settings_identity: tuple[object, ...]
    target_identity: str | None = None
    username: str | None = None
    character_id: int | None = None


@dataclass(frozen=True)
class _ModDisableBatchResult:
    """Exact outcome of one requested compatibility cleanup batch."""

    disabled: tuple[str, ...]
    failures: tuple[tuple[str, str], ...]


def _restore_eve_window(process: LaunchedProcess, timeout: int = 60, client=None, report=None) -> None:
    """Wait for one EVE process window to appear, then restore and focus it.

    Runs in a daemon thread.  The EVE client takes 10-15 seconds to
    materialise its DirectX window on first launch; without this the
    window may appear minimised or behind the launcher.
    """
    from .core.platform import find_and_focus_eve_window_for_pid

    pid = process.pid
    deadline = time.monotonic() + timeout
    while process.poll() is None:
        if time.monotonic() < deadline:
            if not find_and_focus_eve_window_for_pid(pid) and not has_visible_window_for_pid(pid):
                time.sleep(2)
                continue
        elif client is None:
            return
        elif not has_visible_window_for_pid(pid):
            time.sleep(4)
            continue
        if client is not None:
            client.has_seen_window = True
            try:
                report.emit()
            except RuntimeError:
                pass  # The launcher closed before the client's first window.
        log.info("EVE window detected pid=%s", pid)
        return
    log.debug("Stopped EVE window restore after pid=%s exited", pid)


def _perform_client_launch(request: ClientLaunchRequest) -> LaunchedProcess:
    """Prepare one profile and create its EVE process outside the GUI thread."""
    from .core.host import IS_LINUX
    if IS_LINUX:
        from .core.linux_client import perform_linux_client_launch
        return perform_linux_client_launch(request)
    log.debug("Client launch stage=endpoints_waiting")
    wait_for_client_endpoints(request.launch_context)
    log.debug("Client launch stage=endpoints_ready")

    if request.client_settings_mode == "shared" or request.previous_profiles_root is not None:
        from .core.platform import serialize_evejs_client_trust_and_spawn
        # Keep shared text initialization and endpoint preparation serialized
        # through spawn across launcher instances. The Windows mutex is reentrant.
        with serialize_evejs_client_trust_and_spawn():
            return _prepare_and_spawn_client(request)
    if request.client_settings_mode != "separate":
        raise ValueError("Invalid client settings mode.")
    return _prepare_and_spawn_client(request)


def _prepare_and_spawn_client(request: ClientLaunchRequest) -> LaunchedProcess:
    from .core.stock_client_3724492 import (
        stock_client_proxy_port,
        validate_stock_client_files,
        verify_stock_client_pair,
    )

    physical_client = Path(request.client_path)
    stock_client = verify_stock_client_pair(request.evejs_root, physical_client)
    if stock_client:
        stock_client_proxy_port(request.launch_context.proxy_url, request.launch_context.game_host)
        validate_stock_client_files(physical_client)
    docker_auto_login_probe = None
    if request.overview_bridge is not None and request.launch_context.target_identity is not None:
        docker_auto_login_probe = request.docker_auto_login_probe
        if docker_auto_login_probe is None:
            raise DockerAutoLoginContextError("The selected Docker launch target could not be verified.")
    if request.require_account_creation:
        from .core.runtime.docker_autologin import require_docker_account_creation
        if request.docker_auto_login_probe is None:
            raise DockerAutoLoginContextError("The selected online account-creation target could not be verified.")
        require_docker_account_creation(request.docker_auto_login_probe,request.launch_context)
    shared = request.client_settings_mode == "shared"
    if shared:
        require_shared_settings_support(request.client_path)

    profile_dir = create_profile(
        request.username,
        request.client_path,
        request.profiles_root,
        **({"bootstrap_settings": False} if shared else {}),
    )
    profile_path = profile_dir / "tq"
    if not profile_path.exists():
        raise FileNotFoundError("Profile junction not found.")
    log.debug("Client launch stage=profile_ready")

    # Refresh the account and endpoint settings immediately before every spawn.
    shared_settings = None
    settings_options = {}
    if shared:
        storage_options = ({"storage_identity": request.shared_settings_storage_identity,
                            "storage_root": request.shared_settings_storage_root}
                           if request.shared_settings_storage_identity is not None else {})
        if request.previous_lu_profile is not None and request.previous_lu_profile.storage_identity:
            storage_options["previous"] = request.previous_lu_profile
        shared_settings = prepare_shared_profile_launch(profile_path, request.shared_settings_source,
            account_id=request.account_id, character_id=request.character_id, evejs_root=request.evejs_root,
            host=request.launch_context.game_host, target_identity=request.launch_context.target_identity,
            legacy_folder=request.shared_settings_folder, **storage_options)
        settings_options = {"settings_dir": shared_settings.folder}
        prefill_username(request.username, **settings_options, update_username=True)
    else:
        if request.profiles_root != Path(PROFILES_ROOT):
            settings_options = {"settings_dir": get_eve_settings_path(str(profile_path))}
        if request.previous_profiles_root is not None:
            from .core.shared_settings_profile import copy_missing_numbered_settings
            previous = request.previous_profiles_root / request.username / "tq"
            try:
                copy_missing_numbered_settings(get_eve_settings_path(str(previous)),
                    settings_options["settings_dir"], request.account_id, request.character_id)
            except (OSError, ValueError, RuntimeError):
                log.warning("Could not carry the previous client UI settings into the shorter profile",
                            exc_info=True)
        prefill_username(request.username, **settings_options)
    if not stock_client:
        configure_profile_game_endpoint(
            request.username,
            profile_path,
            host=request.launch_context.game_host,
            port=request.launch_context.game_port,
            **settings_options,
            **({"write_preferences": False} if shared else {}),
        )
    log.debug("Client launch stage=settings_ready")
    auto_login = None
    server_password_bypass_verified = False
    # A blank character name is the explicit account-only creation route.
    # Preserve manual fallback for named roster launches whose ID is missing.
    if request.auto_login_enabled and (
        request.character_id is not None or not request.character_name
    ):
        if request.launch_context.target_identity is not None:
            docker_auto_login_probe = request.docker_auto_login_probe
            if docker_auto_login_probe is None:
                raise DockerAutoLoginContextError(
                    "The selected Docker launch target could not be verified."
                )
        client_capability = inspect_client_auto_login_capability(
            request.client_path
        )
        if not client_capability.supported:
            log.info(
                "Client auto-login requested but the copied client is "
                "unsupported; starting in manual login mode (%s).",
                client_capability.reason,
            )
        elif request.launch_context.target_identity is not None:
            probe = request.docker_auto_login_probe
            assert probe is not None
            check = inspect_docker_auto_login_capability(
                probe,
                request.launch_context,
            )
            if check.enabled:
                server_password_bypass_verified = True
                auto_login = AutoLoginLaunch(
                    username=request.username,
                    character_id=request.character_id,
                )
            else:
                log.info(
                    "Client auto-login requested but the Docker server "
                    "setting is unavailable; starting in manual login mode "
                    "(%s).",
                    check.reason,
                )
        else:
            capability = inspect_auto_login_capability(
                request.evejs_root,
                request.client_path,
            )
            if capability.supported:
                auto_login = AutoLoginLaunch(
                    username=request.username,
                    character_id=request.character_id,
                )
            else:
                log.info(
                    "Client auto-login requested but the Native setup is "
                    "unsupported; starting in manual login mode (%s).",
                    capability.reason,
                )
    log.info(
        "Client ready for certificate check. auto_login_requested=%s auto_login_available=%s",
        request.auto_login_enabled,
        auto_login is not None,
    )

    def pre_spawn_check() -> None:
        require_client_endpoints_ready(request.launch_context)
        if request.require_account_creation:
            require_docker_account_creation(request.docker_auto_login_probe,request.launch_context)
        if docker_auto_login_probe is not None:
            assert_docker_auto_login_context_current(
                docker_auto_login_probe,
                request.launch_context,
            )

    log.debug("Client launch stage=certificate_and_spawn")
    return launch_client(
        evejs_root=request.evejs_root,
        profile_tq_path=profile_path,
        proxy_url=request.launch_context.proxy_url,
        client_path=request.client_path,
        launch_context=request.launch_context,
        auto_login=auto_login,
        hide_console=request.hide_console,
        renderer_preference=request.client_renderer,
        **({"docker_mod_operation": request.docker_mod_operation} if request.docker_mod_operation is not None else {}),
        auto_login_server_password_bypass_verified=(
            server_password_bypass_verified
        ),
        overview_bridge=request.overview_bridge,
        pre_spawn_check=pre_spawn_check,
        **({"shared_settings": shared_settings} if shared_settings is not None else {}),
    )


# ═════════════════════════════════════════════════════════════════════════════
# MainWindow
# ═════════════════════════════════════════════════════════════════════════════


from .core import character_intent as pilot_context


class MainWindow(QMainWindow):
    """Top-level frameless window hosting the entire launcher UI."""

    _service_probe_requested = pyqtSignal()
    _client_window_detected = pyqtSignal()
    _docker_observe_requested = pyqtSignal()
    _service_monitor_stop_requested = pyqtSignal()
    shipboard_caption_requested = pyqtSignal(str)
    _startup_scripts_requested = pyqtSignal(str, object)

    _MARGIN = 8  # px resize-hit border around the frame
    _VOICE_PREPARE_MAX_ATTEMPTS = 3
    _VOICE_PREPARE_RETRY_DELAY_MS = 250
    _TOOL_WINDOW_POLL_INTERVAL_MS = 500
    _TOOL_WINDOW_POLL_TIMEOUT_SECONDS = 180.0
    _CLIENT_CODE_GRABBER_WINDOW_TITLE = "EVE Client Code Grabber"
    _CLIENT_CODE_GRABBER_WINDOW_CLASS = "TkTopLevel"

    def __init__(self, *, defer_runtime_startup: bool = False) -> None:
        super().__init__()
        self._runtime_startup_deferred = defer_runtime_startup
        self.setWindowTitle(APP_TITLE)

        # Frameless window with custom title bar
        self.setWindowFlags(launcher_window_flags())
        screen = QApplication.screenAt(QCursor.pos()) or self.screen()
        geometry = launcher_startup_geometry(screen.availableGeometry())
        self.setMinimumSize(QSize(1000, 640).boundedTo(geometry.size()))
        self.setGeometry(geometry)

        # Window icon
        icon_path = Path(__file__).resolve().parent.parent / "assets" / "logo.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        # ── State ──────────────────────────────────────────────────────
        self._cfg = config.load()
        self.setProperty("animationsEnabled", bool(self._cfg.get("animations_enabled", True)))
        set_language(self._cfg.get("language", "en"))
        # Backends remain lazy until music or an announcement is requested.
        self._audio_controller = AudioController(self._cfg, self)
        self._voice_prepare_attempts = 0
        self._audio_controller.caption_requested.connect(
            self.shipboard_caption_requested.emit
        )
        resolved_client_path = resolve_client_tq_path(
            str(self._cfg.get("client_path", "")),
            str(self._cfg.get("evejs_root", "")),
        )
        if resolved_client_path is not None:
            self._cfg["client_path"] = str(resolved_client_path)
        from .core.client_sessions import ClientSessions
        self._tracker = ProcessTracker()
        self._client_sessions = ClientSessions()
        self._tool_window_timers: set[QTimer] = set()
        self._server_proc: subprocess.Popen | None = None
        self._market_proc: subprocess.Popen | None = None
        self._server_intent: ServiceState | None = None
        self._market_intent: ServiceState | None = None
        self._server_error: str | None = None
        self._market_error: str | None = None
        self._runtime_snapshot = RuntimeSnapshot(
            game=ServiceState.OFFLINE,
            market=ServiceState.OFFLINE,
            running_clients=0,
        )
        self._service_reachability = (False, False)
        self._service_thread: QThread | None = None
        self._service_monitor: ServiceMonitor | DockerMonitor | None = None
        self._service_monitor_start_pending = False
        self._service_monitor_restart_pending = False
        self._docker_preflight_thread: QThread | None = None
        self._docker_preflight_worker: DockerPreflightWorker | None = None
        self._docker_preflight_result_received = False
        self._docker_preflight_thread_finished = False
        self._monitor_generation = 0
        self._log_generation = 0
        self._docker_log_thread: QThread | None = None
        self._docker_log_worker: DockerLogWorker | None = None
        self._docker_log_service: str | None = None
        self._docker_log_token: object | None = None
        self._pending_docker_log_service: str | None = None
        self._lifecycle_thread: QThread | None = None
        self._lifecycle_worker: QObject | None = None
        self._lifecycle_start_scope = (False, False)
        self._lifecycle_start_token: object | None = None
        self._lifecycle_start_voice_event: VoiceEvent | None = None
        self._lifecycle_stop_scope = (False, False)
        self._lifecycle_stop_voice_event: VoiceEvent | None = None
        self._lifecycle_ready_callback: Callable[[], None] | None = None
        self._lifecycle_stop_callback: Callable[[], None] | None = None
        self._lifecycle_after_thread_callback: Callable[[], None] | None = None
        self._lifecycle_result_received = False
        self._lifecycle_thread_finished = False
        self._mod_lifecycle_lease: ModLifecycleLease | None = None
        self._mod_lifecycle_lease_token: object | None = None
        self._mod_lifecycle_handoff: str | None = None
        self._release_mod_lease_after_lifecycle = False
        self._native_mod_runtime_plan: ModRuntimePlan | None = None
        self._pending_docker_mod_plan: ModRuntimePlan | None = None
        self._pending_docker_mod_apply_result: DockerModApplyResult | None = None
        self._pending_docker_mods: tuple[object, ...] = ()
        self._pending_docker_mod_lifecycle_result: object | None = None
        self._pending_docker_mod_observation_token: object | None = None
        self._pending_docker_mod_observation_floor_ns: int | None = None
        self._pending_docker_mod_observation_completion: (
            Callable[[bool], None] | None
        ) = None
        self._docker_mod_quarantined_targets: dict[str, int] = {}
        self._current_mod_runtime_snapshot: ModRuntimeSnapshot | None = None
        self._attested_docker_target_identity: str | None = None
        self._attested_docker_container_id: str | None = None
        self._close_after_lifecycle = False
        # Docker close coordination is separate from the proven Native flow.
        self._docker_close_pending = False
        self._docker_close_stop_started = False
        self._docker_close_stop_succeeded = False
        self._docker_lifecycle_snapshot: RuntimeSnapshot | None = None
        self._docker_lifecycle_generation: int | None = None
        self._docker_lifecycle_target: tuple[object, ...] | None = None
        self._docker_lifecycle_action: DockerLifecycleAction | None = None
        self._docker_lifecycle_observed_target: str | None = None
        self._docker_lifecycle_completion: Callable[[bool], None] | None = None
        self._docker_lifecycle_suppress_failure_dialog = False
        self._docker_tool_token: object | None = None
        self._docker_tool_generation: int | None = None
        self._docker_tool_target: tuple[object, ...] | None = None
        self._docker_tool_observed_target: str | None = None
        self._docker_tool_action: DockerToolAction | None = None
        self._docker_tool_request: tuple[str, str] | None = None
        self._docker_character_token: object | None = None
        self._docker_character_generation: int | None = None
        self._docker_character_target: tuple[object, ...] | None = None
        self._docker_character_observed_target: str | None = None
        self._docker_character_request: DockerCharacterCreationRequest | None = None
        self._docker_character_overview_source_id: int | None = None
        self._docker_character_overview_scope: dict | None = None
        self._docker_character_result: DockerCharacterCreationResult | None = None
        self._docker_character_restore_game = False
        self._docker_character_restore_market = False
        self._close_in_progress = False
        self._launch_queue: AsyncClientLaunchQueue | None = None
        self._client_launch_thread: QThread | None = None
        self._client_launch_worker: ClientLaunchWorker | None = None
        self._client_launch_request: ClientLaunchRequest | None = None
        self._client_launch_show_errors = False
        self._client_launch_from_queue = False
        self._client_launch_result_received = False
        self._client_launch_thread_finished = False
        self._client_launch_succeeded = False
        self._client_launch_result: ClientLaunchResult | None = None
        self._client_window_readiness_gate: ClientWindowReadinessGate | None = None
        self._client_window_readiness_queue: AsyncClientLaunchQueue | None = None
        self._pending_client_launches: set[str] = set()
        self._new_character_dialog: NewCharacterDialog | None = None
        self._character_creation_thread: QThread | None = None
        self._character_creation_worker: CharacterCreationWorker | None = None
        self._character_creation_request: CharacterCreationRequest | None = None
        self._character_creation_outcome: (
            CharacterCreationResult | CharacterCreationFailure | None
        ) = None
        self._character_creation_thread_finished = False
        self._character_creation_restart_game = False
        self._character_creation_restart_market = False
        self._character_creation_restart_mode: str | None = None
        self._character_deletion_thread: QThread | None = None
        self._character_deletion_worker: CharacterDeletionWorker | None = None
        self._character_deletion_request: CharacterDeletionRequest | None = None
        self._character_deletion_outcome: (
            CharacterDeletionResult | CharacterDeletionFailure | None
        ) = None
        self._character_deletion_thread_finished = False
        self._character_deletion_restart_game = False
        self._character_deletion_restart_market = False
        self._character_deletion_restart_mode: str | None = None
        self._character_deletion_progress: QProgressDialog | None = None
        self._overview_patch_thread: QThread | None = None
        self._overview_patch_worker: OverviewPatchWorker | None = None
        self._overview_patch_outcome: (
            OverviewPatchResult | OverviewPatchFailure | None
        ) = None
        self._overview_patch_thread_finished = False
        self._resizing = False
        self._cursor_override_active = False
        self._accounts: list[Account] = []
        self._data_selection: RuntimeDataSelection | None = None
        self._data_load_error: str = ""
        self._group_target_identity: str | None = None
        self._group_storage_identity: str | None = None
        self._group_state = TargetGroupState()
        self._launch_queue_group_name: str | None = None
        self._launch_queue_skipped_running = 0
        self._launch_queue_skipped_unavailable = 0
        self._launch_queue_failure_messages: list[str] = []
        self._settings_generation = 0
        self._pending_settings_intent: tuple[str, int | None] | None = None
        self._data_request_sequence = 0
        self._account_thread: QThread | None = None
        self._account_worker: AccountLoader | None = None
        self._account_request_token: _DataRequestToken | None = None
        self._last_roster_token: _DataRequestToken | None = None
        self._pending_account_request: tuple[
            _DataRequestToken,
            Callable[[], RuntimeDataSelection],
        ] | None = None
        self._account_start_scheduled = False
        self._detail_thread: QThread | None = None
        self._detail_worker: CharacterDetailLoader | None = None
        self._detail_request_token: _DataRequestToken | None = None
        self._pending_detail_request: tuple[
            _DataRequestToken,
            Callable[[], RuntimeDataSelection],
        ] | None = None
        self._detail_start_scheduled = False

        # ── Update state ───────────────────────────────────────────────
        self._latest_version: str = ""
        self._latest_changelog: str = ""
        self._latest_download_url: str = ""
        self._latest_published: str = ""
        self._update_install_worker: UpdateInstallWorker | None = None
        self._update_progress_dialog: UpdateProgressDialog | None = None
        self._update_install_result: tuple[bool, str] | None = None
        self._update_install_thread_finished = False

        # ── Build UI ───────────────────────────────────────────────────
        self._build_ui()
        self._title_bar.set_music_muted(self._audio_controller.music_muted)
        self._apply_runtime_settings()
        self._home_page.set_server_mode(self._effective_server_mode_label())

        # ── Wire signals ───────────────────────────────────────────────
        self._nav.page_changed.connect(self._switch_page)
        self._nav.server_toggled.connect(self._on_server_toggle)
        self._nav.market_toggled.connect(self._on_market_toggle)
        self._nav.kill_all_clicked.connect(self._kill_all_clients)
        self._status_bar.language_changed.connect(self._on_language_changed)

        self._home_page.launch_all_clicked.connect(self._launch_all)
        self._home_page.cancel_launches_clicked.connect(self._cancel_launch_queue)
        self._home_page.group_selection_changed.connect(
            self._on_group_selection_changed
        )
        self._home_page.manage_groups_requested.connect(self._show_group_manager)
        self._home_page.start_servers_clicked.connect(self._start_all_servers)
        self._home_page.stop_servers_clicked.connect(self._stop_all_servers)
        self._home_page.cancel_startup_clicked.connect(self._cancel_service_startup)
        self._home_page.kill_all_clicked.connect(self._kill_all_clients)

        self._characters_page.refresh_requested.connect(self._refresh_characters)
        self._characters_page.launch_character.connect(self._on_character_launch)
        self._characters_page.close_client_requested.connect(self._close_character_client)
        self._characters_page.character_order_changed.connect(self._on_character_order_changed)
        self._characters_page.group_selection_changed.connect(
            self._on_group_selection_changed
        )
        self._characters_page.launch_group_requested.connect(self._launch_all)
        self._characters_page.cancel_group_launches_requested.connect(
            self._cancel_launch_queue
        )
        self._characters_page.manage_groups_requested.connect(
            self._show_group_manager
        )
        self._characters_page.new_character_requested.connect(
            self._show_new_character_dialog
        )
        self._characters_page.delete_character_requested.connect(
            self._on_delete_character_requested
        )
        self._characters_page.delete_account_requested.connect(
            self._on_delete_account_requested
        )
        self._characters_page.character_selected.connect(self._on_character_selected)
        self._characters_page.hide_character.connect(self._on_hide_character)
        self._characters_page.rename_character_requested.connect(self._on_rename_character_requested)
        self._characters_page.portrait_loads_idle.connect(self._resume_close_after_data)
        self._mods_page.apply_restart_clicked.connect(self._on_mods_apply_restart)
        from .ui.mod_coordinator import ModCoordinator
        self._mod_coordinator = ModCoordinator(self)
        self._mod_coordinator.attach(self._mods_page)
        self._tools_page.open_settings_requested.connect(self._open_settings_page)
        self._tools_page.launch_requested.connect(self._on_tool_launch_requested)
        self._tools_page.evejs_update_requested.connect(self._on_evejs_update_requested)
        self._settings_page.linux_maintenance_requested.connect(self._open_linux_maintenance)

        self._status_bar.console_toggled.connect(self._on_console_toggled)
        self._home_page.console_requested.connect(self._on_console_toggled)

        # ── Update system ──────────────────────────────────────────────
        self._title_bar.update_clicked.connect(self._on_update_clicked)
        self._title_bar.music_mute_changed.connect(
            self._audio_controller.set_music_muted
        )
        self._audio_controller.music_muted_changed.connect(
            self._title_bar.set_music_muted
        )
        self._audio_controller.music_muted_changed.connect(
            self._on_music_mute_changed
        )
        self._audio_controller.music_playback_changed.connect(
            self._title_bar.set_audio_status
        )
        self._wire_title_bar_music_controls()

        self._active_update_checkers: list[UpdateChecker] = []
        self._update_checker = self._create_update_checker()

        self._settings_page.settings_update_check.connect(self._on_manual_update_check)
        self._settings_page.settings_saved.connect(self._on_settings_saved)
        self._settings_page.show_characters_requested.connect(self._on_show_characters_requested)
        from .ui.drone_recovery import open_recovery
        self._settings_page.drone_recovery_requested.connect(lambda: open_recovery(self, Path(PROFILES_ROOT)))
        from .ui.overview_copy import open_overview_copy
        self._settings_page.overview_copy_requested.connect(lambda: open_overview_copy(self))
        self._settings_page.voice_preview_requested.connect(
            self._preview_shipboard_voice
        )
        self._settings_page.set_voice_preview_available(
            False,
            "Preparing bundled LYRA voice catalog…",
        )
        # Native QSoundEffect can report unavailable when constructed before
        # Qt enters its event loop. Probe once the window is event-loop ready,
        # just like the optional launcher ambience below.
        if not self._runtime_startup_deferred:
            QTimer.singleShot(0, self._prepare_shipboard_voice)
        self._settings_page.save_finished.connect(
            self._on_settings_save_finished
        )
        self._settings_page.docker_preflight_requested.connect(
            self._begin_docker_preflight
        )

        if self._cfg.get("update_auto_check", True) and not self._runtime_startup_deferred:
            QTimer.singleShot(2000, self._start_automatic_update_check)

        # Initialize local ambience only after the window has entered Qt's
        # event loop.  Playback is optional and never gates launcher startup.
        if not self._runtime_startup_deferred:
            QTimer.singleShot(0, self._start_launcher_ambience)

        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(self._start_automatic_update_check)
        self._apply_update_settings()

        # ── Periodic timers ────────────────────────────────────────────
        self._character_activity_key = None
        self._character_activity_timer = QTimer(self)
        self._character_activity_timer.setSingleShot(True)
        self._character_activity_timer.setInterval(750)
        self._character_activity_timer.timeout.connect(self._refresh_characters)

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._update_status_bar)
        self._status_timer.start(5000)

        self._prune_timer = QTimer(self)
        self._prune_timer.timeout.connect(self._prune_and_update)
        self._prune_timer.start(3000)

        self._overview_ack_timer = QTimer(self)
        self._overview_ack_timer.timeout.connect(self._poll_overview_acks)
        self._overview_ack_timer.start(1500)

        # Initial paint
        self._update_status_bar()
        self._refresh_characters()
        self._retranslate_application_ui()

        from .ui.tray_controller import LauncherTray
        self._tray_controller = LauncherTray(self)

    # ── UI Construction ────────────────────────────────────────────────

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        # Outside-console dismissal must observe clicks on every control in
        # this window, not just bare central-widget background clicks.
        self._ui_filters = {}
        QApplication.instance().installEventFilter(self)
        central.setMouseTracking(True)
        self.setMouseTracking(True)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Title bar
        self._title_bar = TitleBar(self)
        root.addWidget(self._title_bar)

        # Content row: nav (left) | stacked pages (center)
        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)

        self._nav = NavPanel(self)
        content.addWidget(self._nav)

        self._stack = QStackedWidget()
        from src.ui.page_reveal import PageReveal
        self._page_reveal = PageReveal(self)
        self._home_page = HomePage()
        self._characters_page = CharactersPage()
        self._mods_page = ModsPage(defer_inventory=True)
        self._startup_scripts_requested.connect(
            self._mods_page.startup_scripts.start_for_server
        )
        self._tools_page = ToolsPage(str(self._cfg.get("evejs_root", "")), settings=lambda: self._cfg)
        self._settings_page = SettingsPage()
        from .core.host import IS_LINUX, LINUX_PREVIEW_NOTICE
        if IS_LINUX:
            self._mods_page.setToolTip(LINUX_PREVIEW_NOTICE)
            self._tools_page.setToolTip(LINUX_PREVIEW_NOTICE)
        self._settings_page.set_save_validator(self._settings_save_rejection)
        self._stack.addWidget(self._home_page)        # Page.HOME = 0
        self._stack.addWidget(self._characters_page)  # Page.CHARACTERS = 1
        self._stack.addWidget(self._mods_page)        # Page.MODS = 2
        self._stack.addWidget(self._tools_page)       # Page.TOOLS = 3
        self._stack.addWidget(self._settings_page)    # Page.SETTINGS = 4
        content.addWidget(self._stack, 1)

        root.addLayout(content, 1)

        # Console overlay (child of central widget — floats above content)
        self._console_service: str | None = None
        self._console_panel = ConsolePanel(central)
        self._console_panel.closed.connect(self._on_console_panel_closed)
        self._console_panel.hide()

        # Accessible text mirror for optional LYRA speech. It is deliberately
        # static while visible and never intercepts launcher input.
        self._shipboard_caption = ShipboardCaption(central)
        self.shipboard_caption_requested.connect(
            self._shipboard_caption.show_caption
        )

        # Status bar (bottom)
        self._status_bar = StatusBar(self)
        from .ui.installation_coordinator import InstallationBar
        self._installation_bar = self._create_installation_bar()
        self._mods_page._feedback.cue_requested.connect(self._audio_controller.play_mod_cue)
        self._status_bar.set_installation_controls(self._installation_bar)
        root.addWidget(self._status_bar)
        self._console_panel.set_footer(self._status_bar)

    # ── Page switching with cross-fade ─────────────────────────────────

    def _on_language_changed(self, code: str) -> None:
        """Persist a language change and refresh reviewed UI phrases."""
        normalized = set_language(code)
        self._cfg["language"] = normalized
        try:
            config.save(self._cfg)
        except OSError as exc:
            log.warning("Could not persist launcher language: %s", exc)
        self._apply_runtime_snapshot(self._runtime_snapshot)
        self._retranslate_application_ui()

    def _retranslate_application_ui(self) -> None:
        """Refresh navigation plus reviewed phrases in the current widget tree."""
        self._nav.retranslate_ui()
        self._status_bar.retranslate_ui()
        for page in (
            getattr(self, "_title_bar", None),
            getattr(self, "_home_page", None),
            getattr(self, "_characters_page", None),
            getattr(self, "_mods_page", None),
            getattr(self, "_shipboard_caption", None),
        ):
            refresh = getattr(page, "retranslate_ui", None)
            if callable(refresh):
                refresh()
        language = current_language()
        for root in (
            getattr(self, "_title_bar", None),
            getattr(self, "_stack", None),
            getattr(self, "_status_bar", None),
            getattr(self, "_console_panel", None),
            getattr(self, "_shipboard_caption", None),
        ):
            if isinstance(root, QObject):
                retranslate_widget_tree(root, language)
        from .widgets.status_ring import StatusRing

        for ring in self.findChildren(StatusRing):
            ring.retranslate_ui()


    def _switch_page(self, index: int) -> None:
        """Switch the center stack to a different page."""
        if self._stack.currentIndex() == index:
            return

        if getattr(self, "_pending_settings_intent", None) is not None:
            self._nav.set_active_page(self._stack.currentIndex())
            return
        if (
            self._stack.currentIndex() == int(Page.SETTINGS)
            and getattr(self, "_settings_page", None) is not None
            and self._settings_page.is_dirty()
        ):
            # QButtonGroup checks the clicked destination before emitting.
            # Restore Settings while the draft decision is unresolved.
            self._nav.set_active_page(int(Page.SETTINGS))
            answer = self._ask_unsaved_settings()
            if answer == QMessageBox.StandardButton.Cancel:
                return
            if answer == QMessageBox.StandardButton.Discard:
                self._settings_page.discard_changes()
            elif answer == QMessageBox.StandardButton.Save:
                self._pending_settings_intent = ("page", index)
                self._settings_page.save_settings()
                return
            else:
                return

        self._switch_page_now(index)

    def _switch_page_now(self, index: int) -> None:
        """Perform one page switch after any Settings draft is resolved."""
        if self._stack.currentIndex() == index:
            self._nav.set_active_page(index)
            return

        self._page_reveal.finish()
        self._stack.setCurrentIndex(index)
        self._on_page_changed(index)
        self._page_reveal.start(self._stack.currentWidget())

    def _ask_unsaved_settings(self) -> QMessageBox.StandardButton:
        """Ask how to resolve the visible Settings draft."""
        return QMessageBox.question(
            self,
            "Unsaved Settings",
            "You have unsaved Settings changes. Save them before leaving?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )

    @pyqtSlot(bool)
    def _on_settings_save_finished(self, success: bool) -> None:
        """Complete a deferred page change or close only after a real save."""
        intent = getattr(self, "_pending_settings_intent", None)
        if intent is None:
            return
        self._pending_settings_intent = None
        if not success:
            if hasattr(self, "_stack"):
                self._nav.set_active_page(self._stack.currentIndex())
            return
        kind, target = intent
        if kind == "page" and target is not None:
            self._switch_page_now(target)
        elif kind == "close":
            tray = self.__dict__.get("_tray_controller")
            QTimer.singleShot(0, tray.request_quit if tray is not None else self.close)

    def _on_page_changed(self, index: int) -> None:
        """Side effects when the active page changes."""
        # Sync the nav button checked state
        btn = self._nav.nav_group.button(index)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)

        # Refresh settings from config when the user visits the Settings tab,
        # so auto-hidden accounts (persisted by _refresh_characters after
        # startup) show up in the Hidden Accounts list.
        if index == int(Page.SETTINGS):
            self._settings_page.refresh_if_clean()
        elif index == int(Page.TOOLS):
            self._tools_page.refresh_tools(str(self._cfg.get("evejs_root", "")))

    def _check_playthrough_recovery(self):
        from .core.pilot_transaction import recovery_required
        try:
            if not recovery_required():
                return True
        except (ValueError,RuntimeError,OSError):
            pass
        QMessageBox.warning(self, "Recovery required", "Keep services stopped. Restart EveJS Launcher to verify the interrupted move or Market rebuild before continuing.")
        return False

    def _can_start_save_migration(self):
        return self._check_playthrough_recovery() and self._can_migrate_save()

    def _apply_runtime_settings(self) -> None:
        """Apply persisted Home animation preferences without restarting the app."""
        animations_enabled = bool(self._cfg.get("animations_enabled", True))
        self.setProperty("animationsEnabled", animations_enabled)
        if not animations_enabled and hasattr(self, "_page_reveal"):
            self._page_reveal.finish()
        self._home_page.set_animations_enabled(animations_enabled)

        # Keep the preference application tolerant of lightweight controller
        # fixtures while making the production setting truly launcher-wide.
        for surface in (
            getattr(self, "_characters_page", None),
            getattr(self, "_status_bar", None),
        ):
            apply_surface_motion = getattr(
                surface,
                "set_animations_enabled",
                None,
            )
            if callable(apply_surface_motion):
                apply_surface_motion(animations_enabled)

    def _open_settings_page(self) -> None:
        """Route page-owned setup actions through the central navigation state."""
        self._switch_page(int(Page.SETTINGS))

    def _open_linux_maintenance(self) -> None:
        from .core.host import IS_LINUX
        if not IS_LINUX:
            return
        if self._cfg.get("runtime_backend", "native") != "native":
            QMessageBox.information(self, 'Native maintenance unavailable',
                'Select and save a Native installation before using Linux maintenance. '
                'Use the Docker tools for the selected Compose project.')
            return
        from .core.application_operations import active_mutations, running_runtime_components
        if active_mutations(self) or getattr(self, '_close_in_progress', False):
            QMessageBox.information(self, 'Operation in progress', 'Wait for the current operation to finish before opening maintenance.')
            return
        running = running_runtime_components(self)
        if running:
            QMessageBox.information(self, 'Stop EveJS first', 'Stop ' + ', '.join(running) + ' before opening Linux maintenance.')
            return
        from .widgets.linux_maintenance_dialog import LinuxMaintenanceDialog
        dialog = LinuxMaintenanceDialog(str(self._cfg.get('evejs_root', '')), self)
        self._linux_maintenance_dialog = dialog
        self._set_operation_controls_busy(True)
        try:
            dialog.exec()
        finally:
            self._linux_maintenance_dialog = None
            self._set_operation_controls_busy(False)
            dialog.deleteLater()
            self._refresh_characters()

    def _on_evejs_update_requested(self) -> None:
        from .core.application_operations import running_runtime_components, update_blocked
        from .core.evejs_update_handoff import snapshot_target
        from .widgets.evejs_update_dialog import EveJSUpdateDialog

        title = "Update EveJS from ZIP"
        if update_blocked(self):
            QMessageBox.information(self, title, "Wait for the current launcher operation to finish.")
            return
        running = running_runtime_components(self)
        if running:
            QMessageBox.information(self, title, "Close EVE clients and stop Game and Market first.")
            return
        try:
            target = snapshot_target(self._cfg, self._docker_setup_draft() if self._docker_mode() else None)
            if target.docker:
                from .core.classic_docker_update import generated
                from .core.host import IS_LINUX
                if IS_LINUX and not generated(target):
                    raise ValueError("This Linux Docker project uses a custom layout. Follow EveJS’s Docker update guide.")
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, title, str(exc))
            return
        archive, _ = QFileDialog.getOpenFileName(self, "Select the EveJS release ZIP", "", "ZIP archives (*.zip)")
        if not archive:
            return
        if update_blocked(self) or running_runtime_components(self):
            QMessageBox.information(self, title, "Wait for launcher operations to finish and stop Game, Market and EVE clients.")
            return
        # A modal picker can yield to queued settings or profile changes.
        try:
            if target != snapshot_target(self._cfg, self._docker_setup_draft() if self._docker_mode() else None):
                raise ValueError("The selected installation changed. Choose the release ZIP again.")
            dialog = EveJSUpdateDialog(target, Path(archive).resolve(strict=True), self)
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, title, str(exc))
            return
        self._evejs_update_dialog = dialog
        self._cancel_data_loads()
        self._characters_page.cancel_portrait_loads(invalidate=True)
        self._set_operation_controls_busy(True)
        try:
            dialog.exec()
        finally:
            self._evejs_update_dialog = None
            self._set_operation_controls_busy(False)
            dialog.deleteLater()
            self._tools_page.refresh_tools()
            self._refresh_characters()

    def _on_tool_launch_requested(
        self,
        tool: ResolvedTool,
        action: ResolvedToolAction | ToolAction,
    ) -> None:
        """Re-resolve one reviewed action, then dispatch its semantic backend."""
        if not isinstance(tool, ResolvedTool) or not isinstance(
            action,
            (ResolvedToolAction, ToolAction),
        ):
            log.warning("Rejected malformed tool launch request")
            return
        tool_id = tool.definition.id
        action_id = action.id
        try:
            backend = RuntimeBackend(
                str(self._cfg.get("runtime_backend", RuntimeBackend.NATIVE.value))
            )
        except ValueError:
            message = "Tool Deck runtime configuration is invalid"
            log.warning("Rejected tool launch with invalid runtime backend")
            self._tools_page.set_launch_result(
                tool_id,
                action_id,
                success=False,
                message=message,
            )
            QMessageBox.warning(self, "Tool Unavailable", message)
            return
        policy = DockerControlPolicy.CONNECT_ONLY
        if backend is RuntimeBackend.DOCKER_COMPOSE:
            try:
                policy = DockerControlPolicy(
                    str(
                        self._cfg.get(
                            "docker_control_policy",
                            DockerControlPolicy.CONNECT_ONLY.value,
                        )
                    )
                )
            except ValueError:
                message = "Docker Tool Deck runtime configuration is invalid"
                log.warning("Rejected Docker tool launch with invalid control policy")
                self._tools_page.set_launch_result(
                    tool_id,
                    action_id,
                    success=False,
                    message=message,
                )
                QMessageBox.warning(self, "Tool Unavailable", message)
                return
        current_tools = resolve_tools(
            str(self._cfg.get("evejs_root", "")),
            backend=backend,
            docker_policy=policy,
            compose_file=self._cfg.get("docker_compose_file") or None,
        )
        current_tools = seed_tools.cards(current_tools, self._cfg, self._cfg.get("evejs_root"))
        canonical_tool = next(
            (
                resolved
                for resolved in current_tools
                if resolved.definition.id == tool_id
            ),
            None,
        )
        canonical_action = (
            next(
                (
                    candidate for candidate in canonical_tool.actions
                    if candidate.id == action_id
                ),
                None,
            )
            if canonical_tool is not None
            else None
        )
        if canonical_tool is None or canonical_action is None:
            message = "This tool action is not in the reviewed launcher catalog"
            log.warning("Unsupported tool launch request: %s/%s", tool_id, action_id)
            self._tools_page.set_launch_result(
                tool_id,
                action_id,
                success=False,
                message=message,
            )
            QMessageBox.warning(self, "Unsupported Tool Action", message)
            return

        if tool_id == reset_preview.TOOL:
            if action_id != "preview":
                QMessageBox.warning(self, "Tool Unavailable", translate_ui_phrase(reset_preview.RISK))
                return
            if tool != canonical_tool or action != canonical_action:
                QMessageBox.warning(self, "Tool Unavailable", translate_ui_phrase(reset_preview.STALE))
                return

        if backend is RuntimeBackend.DOCKER_COMPOSE and (
            not isinstance(action, ResolvedToolAction)
            or action != canonical_action
            or tool != canonical_tool
        ):
            message = "This Docker tool request is stale or not reviewed"
            log.warning("Rejected stale Docker tool request: %s/%s", tool_id, action_id)
            self._tools_page.set_launch_result(
                tool_id,
                action_id,
                success=False,
                message=message,
            )
            QMessageBox.warning(self, "Unsupported Tool Action", message)
            return

        if (
            not canonical_tool.available
            or not canonical_action.available
            or canonical_action.dispatch_kind is ToolDispatchKind.UNAVAILABLE
        ):
            message = (
                canonical_action.unavailable_reason
                or canonical_tool.unavailable_reason
                or "Tool action is unavailable"
            )
            log.warning("Tool launch rejected for %s: %s", tool_id, message)
            self._tools_page.set_launch_result(
                tool_id,
                action_id,
                success=False,
                message=message,
            )
            QMessageBox.warning(self, "Tool Unavailable", message)
            return

        if (
            canonical_action.dispatch_kind is ToolDispatchKind.DOCKER_COMPOSE
            and self._lifecycle_active()
        ):
            self._docker_unavailable(
                "Another service or Docker tool operation is already running."
            )
            return

        if seed_tools.seeds(canonical_tool, canonical_action) and tool != canonical_tool:
            QMessageBox.warning(self, "Tool Unavailable", seed_tools.message(changed=True))
            return
        review_market = (canonical_action.dispatch_kind is ToolDispatchKind.DOCKER_COMPOSE
                         and canonical_tool.definition.category == "Market"
                         and canonical_action.risk_level == "destructive")
        if review_market:
            market = seed_tools.selection(self, self._cfg.get("evejs_root"))
            if market is None:
                QMessageBox.warning(self, "Tool Unavailable", seed_tools.message(changed=True))
                return

        reviewed_action = canonical_action.action
        if reviewed_action.confirmation_title:
            result = QMessageBox.warning(
                self,
                reviewed_action.confirmation_title,
                reviewed_action.confirmation_body,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if result != QMessageBox.StandardButton.Yes:
                log.info(
                    "Tool launch cancelled for %s action %s",
                    canonical_tool.definition.id,
                    reviewed_action.id,
                )
                return

        if canonical_action.dispatch_kind is ToolDispatchKind.DOCKER_COMPOSE:
            if review_market and market != seed_tools.selection(self, self._cfg.get("evejs_root")):
                QMessageBox.warning(self, "Tool Unavailable", seed_tools.message(changed=True))
                return
            self._begin_docker_tool(canonical_tool, canonical_action)
            return
        if canonical_action.dispatch_kind is ToolDispatchKind.LINUX_MAINTENANCE:
            self._open_linux_maintenance()
            return
        self._launch_native_tool(canonical_tool, reviewed_action)

    def _launch_native_tool(
        self,
        tool: ResolvedTool,
        action: ToolAction,
    ) -> None:
        """Preserve the reviewed Native wrapper launch boundary unchanged."""
        if not self._update_allows_mutation():
            return
        if seed_tools.seeds(tool, action) and seed_tools.held(self._cfg, self._cfg.get("evejs_root")):
            QMessageBox.warning(self, "Tool Unavailable", seed_tools.message())
            return
        entrypoint = tool.absolute_entrypoint
        if entrypoint is None:
            message = tool.unavailable_reason or "Tool wrapper is unavailable"
            self._tools_page.set_launch_result(
                tool.definition.id,
                action.id,
                success=False,
                message=message,
            )
            QMessageBox.warning(self, "Tool Unavailable", message)
            return

        if (tool.definition.id == reset_preview.TOOL
                or entrypoint.name.casefold() == reset_preview.BAT.casefold()):
            if (self._docker_mode() or tool.definition.id != reset_preview.TOOL
                    or action.id != "preview" or action.arguments != ("/whatif",)
                    or not tool.available):
                QMessageBox.warning(self, "Tool Unavailable", translate_ui_phrase(reset_preview.RISK))
                return
            from .core.host import IS_LINUX
            if IS_LINUX or not reset_preview.verified(self._cfg.get("evejs_root"), entrypoint):
                QMessageBox.warning(self, "Reset Local Databases",
                    translate_ui_phrase(reset_preview.UNKNOWN) + "\n\n" + translate_ui_phrase(reset_preview.RISK))
                return

        try:
            process = launch_tool_wrapper(entrypoint, action.arguments)
        except (OSError, RuntimeError, ValueError) as exc:
            message = str(exc)
            log.error("Tool launch failed for %s: %s", tool.definition.id, message)
            self._tools_page.set_launch_result(
                tool.definition.id,
                action.id,
                success=False,
                message=message,
            )
            launch_failure = (
                f"{tool.definition.name} could not be launched."
                if current_language() == "en"
                else f"{tool.definition.name}: "
                f"{translate_ui_phrase('Tool wrapper could not be launched')}"
            )
            QMessageBox.critical(
                self,
                "Tool Launch Failed",
                f"{launch_failure}\n\n{message}",
            )
            return

        if tool.definition.id == "client-code-grabber":
            self._schedule_tool_window_centering(
                process,
                self._CLIENT_CODE_GRABBER_WINDOW_TITLE,
                self._CLIENT_CODE_GRABBER_WINDOW_CLASS,
            )

        log.info(
            "Launched tool %s via %s",
            tool.definition.id,
            tool.definition.relative_entrypoint,
        )
        self._tools_page.set_launch_result(
            tool.definition.id,
            action.id,
            success=True,
            message="Tool wrapper launched",
        )

    def _schedule_tool_window_centering(
        self,
        process: subprocess.Popen,
        expected_title: str,
        expected_class_name: str,
    ) -> None:
        """Poll briefly for one reviewed tool GUI, then center it safely."""
        root_pid = getattr(process, "pid", None)
        if (
            not isinstance(root_pid, int)
            or isinstance(root_pid, bool)
            or root_pid <= 0
        ):
            log.warning("Could not center tool window: wrapper PID is unavailable")
            return

        timer = QTimer(self)
        timer.setInterval(self._TOOL_WINDOW_POLL_INTERVAL_MS)
        deadline = time.monotonic() + self._TOOL_WINDOW_POLL_TIMEOUT_SECONDS
        anchor_hwnd = int(self.winId())
        successful_passes = 0

        def finish() -> None:
            timer.stop()
            self._tool_window_timers.discard(timer)
            timer.deleteLater()

        def poll() -> None:
            nonlocal successful_passes
            if process.poll() is not None:
                finish()
                return
            if time.monotonic() >= deadline:
                log.debug(
                    "Tool window did not appear before centering timeout pid=%s",
                    root_pid,
                )
                finish()
                return
            try:
                centered = center_tool_window_for_process_tree(
                    root_pid,
                    expected_title,
                    expected_class_name,
                    anchor_hwnd=anchor_hwnd,
                )
            except (OSError, ValueError) as exc:
                log.warning("Could not center tool window pid=%s: %s", root_pid, exc)
                finish()
                return

            # A second pass prevents the child GUI's own late geometry call
            # from undoing the first correction during startup.
            successful_passes = successful_passes + 1 if centered else 0
            if successful_passes >= 2:
                finish()

        timer.timeout.connect(poll)
        self._tool_window_timers.add(timer)
        timer.start()

    def _begin_docker_tool(
        self,
        tool: ResolvedTool,
        action: ResolvedToolAction,
    ) -> bool:
        """Own one managed semantic Tool Deck operation in the lifecycle slot."""
        if seed_tools.seeds(tool, action) and seed_tools.held(self._cfg, self._cfg.get("evejs_root")):
            self._docker_unavailable(seed_tools.message())
            return False
        docker_action = action.docker_action
        if not self._docker_managed() or docker_action is None:
            self._docker_unavailable(self._docker_control_reason())
            return False
        if self._lifecycle_active():
            self._docker_unavailable(
                "Another service or Docker tool operation is already running."
            )
            return False
        observed_target = self._current_observed_docker_target_identity()
        if observed_target is None:
            self._docker_unavailable(
                "Docker target context is not current. Wait for Docker status to "
                "refresh, then try again."
            )
            return False

        def controller_factory(target: ComposeTarget) -> ManagedDockerToolController:
            # Factory execution occurs only after the worker owns its QThread.
            runner = DockerCommandRunner()
            return ManagedDockerToolController(
                target,
                ComposeInspector(runner),
                runner,
                policy=DockerControlPolicy.MANAGED,
                expected_target_identity=observed_target,
            )

        token = object()
        worker = DockerToolWorker(
            self._docker_lifecycle_target_factory(),
            controller_factory,
            docker_action,
            policy=DockerControlPolicy.MANAGED,
            request_token=token,
        )
        self._docker_tool_token = token
        self._docker_tool_generation = getattr(self, "_monitor_generation", 0)
        self._docker_tool_target = self._docker_target_identity()
        self._docker_tool_observed_target = observed_target
        self._docker_tool_action = docker_action
        self._docker_tool_request = (tool.definition.id, action.id)
        self._begin_lifecycle_worker(worker, self._on_docker_tool_completed)
        return True

    @pyqtSlot(object)
    def _on_docker_tool_completed(self, result: object) -> None:
        """Apply only the exact current operation's private-safe semantic result."""
        current = (
            isinstance(result, DockerToolResult)
            and result.request_token is getattr(self, "_docker_tool_token", None)
            and result.action is getattr(self, "_docker_tool_action", None)
            and self._docker_tool_generation == getattr(self, "_monitor_generation", 0)
            and self._docker_tool_target == self._docker_target_identity()
            and self._docker_tool_observed_target is not None
            and self._docker_tool_observed_target
            == self._current_observed_docker_target_identity()
            and result.target_identity == self._docker_tool_observed_target
            and self._docker_managed()
            and not getattr(self, "_close_in_progress", False)
        )
        request = getattr(self, "_docker_tool_request", None)
        if current and request is not None:
            tool_id, action_id = request
            self._tools_page.set_launch_result(
                tool_id,
                action_id,
                success=result.succeeded,
                message=result.message if result.succeeded else result.error,
                completed=True,
            )
            if not result.succeeded:
                QMessageBox.critical(
                    self,
                    "Docker Tool Operation Failed",
                    result.error or "Docker tool operation failed.",
                )
            self._docker_observe_requested.emit()

        self._docker_tool_token = None
        self._docker_tool_generation = None
        self._docker_tool_target = None
        self._docker_tool_observed_target = None
        self._docker_tool_action = None
        self._docker_tool_request = None
        self._lifecycle_result_received = True
        self._finish_lifecycle_if_complete()

    # ── Server control ─────────────────────────────────────────────────

    def _docker_mode(self) -> bool:
        return self._cfg.get("runtime_backend") == "docker_compose"

    def _native_game_port(self, *, strict: bool = False) -> int:
        """Return the configured Native port, optionally rejecting bad config."""
        configured = self._cfg.get("game_port", int(Ports.GAME_TCP))
        try:
            return validate_port(configured, label="EveJS game")
        except ValueError:
            if strict:
                raise
            log.warning(
                "Invalid configured game port %r; using %s",
                configured,
                int(Ports.GAME_TCP),
            )
            return int(Ports.GAME_TCP)

    def _native_game_running(self, *, fail_closed: bool = False) -> bool:
        """Probe the selected Native endpoint, failing closed for data guards."""
        try:
            effective_port = self._native_game_port(strict=fail_closed)
        except ValueError:
            # A database mutation is not safe when we cannot prove which Game
            # endpoint owns the selected Native data. Fail closed.
            log.error("Native game endpoint is invalid; treating data guard as busy")
            return True
        return is_server_running(port=effective_port)

    def _docker_monitor_settings_identity(self) -> str:
        """Hash selected Docker target settings without exposing private paths."""
        return docker_settings_identity(
            str(self._cfg.get("evejs_root", "")),
            str(self._cfg.get("docker_compose_file", "")),
            str(self._cfg.get("docker_project_name", "")),
        )

    def _docker_control_reason(self) -> str:
        if self._cfg.get("docker_control_policy") == "connect_only":
            return "Connect-only Docker mode cannot change containers."
        return "Docker controls require Managed Docker mode."

    def _docker_managed(self) -> bool:
        return self._docker_mode() and self._cfg.get("docker_control_policy") == "managed"

    def _docker_unavailable(self, message: str) -> None:
        QMessageBox.information(self, "Docker Compose", message)

    def _docker_lifecycle_target_factory(
        self,
        *,
        docker_mod_apply_result: DockerModApplyResult | None = None,
    ) -> Callable[[], ComposeTarget]:
        if docker_mod_apply_result is None:
            return self._docker_log_target_factory()
        draft = self._docker_setup_draft()

        def target_factory() -> ComposeTarget:
            target = attach_docker_mod_override(
                build_compose_target(draft),
                transaction_token=docker_mod_apply_result.transaction_token,
            )
            # This runs in the lifecycle worker after exact marker/override
            # validation and before controller construction or any Docker CLI.
            finalize_docker_mod_override(
                docker_mod_apply_result,
                policy=DockerControlPolicy.MANAGED,
            )
            return target

        return target_factory

    def _docker_project_target_factory(self) -> Callable[[], ComposeTarget]:
        """Capture the selected project without validating its next-start mods.

        Explicit Stop and log viewing must remain available when a generated
        preload or image contribution has drifted. The controller still proves
        the selected Compose project and service identities before stopping it.
        """
        draft = self._docker_setup_draft()
        return lambda: build_compose_target(draft)

    def _docker_console_target_factory(self) -> Callable[[], ComposeTarget]:
        """Recover only a missing implicit LU log target. Never alter the control target."""
        if (self._cfg.get("installation_kind") != "living_universe"
                or str(self._cfg.get("docker_compose_file", "")).strip()):
            return self._docker_project_target_factory()
        import copy
        draft = self._docker_setup_draft()
        captured = copy.deepcopy(self._cfg)

        def resolve() -> ComposeTarget:
            from .core.runtime.installation_collisions import original_lu_target
            root = Path(draft.evejs_root)
            if not root.is_absolute():
                return build_compose_target(draft)
            # A working implicit compose.yaml must take the same route as Stop.
            # Only actual absence permits recovery, never a broken link or denied access.
            try:
                (root / "compose.yaml").lstat()
            except FileNotFoundError:
                target = original_lu_target(captured, draft.evejs_root)
                if draft.project_name and draft.project_name != target.project_name:
                    raise ValueError("Selected project differs from the original LU project.")
                return target
            return build_compose_target(draft)

        return resolve

    def _docker_setup_draft(self) -> DockerSetupDraft:
        """Capture the selected target once before worker-thread validation."""
        return DockerSetupDraft(
            evejs_root=str(self._cfg.get("evejs_root", "")),
            compose_file=str(self._cfg.get("docker_compose_file", "")),
            project_name=str(self._cfg.get("docker_project_name", "")),
            control_policy=str(
                self._cfg.get("docker_control_policy", "connect_only")
            ),
            keep_running_on_exit=bool(
                self._cfg.get("docker_keep_running_on_exit", True)
            ),
            client_path=str(self._cfg.get("client_path", "")),
            lu_link=self._cfg.get("lu_docker_link", ""),
        )

    def _docker_target_identity(self) -> tuple[object, ...]:
        """Return the exact settings identity that produced a lifecycle worker."""
        return (
            self._cfg.get("runtime_backend"),
            self._cfg.get("docker_control_policy"),
            self._cfg.get("evejs_root"),
            self._cfg.get("docker_compose_file"),
            self._cfg.get("docker_project_name"),
        )

    def _begin_docker_lifecycle(
        self,
        action: DockerLifecycleAction,
        *,
        expected_target_identity: str | None = None,
        on_complete: Callable[[bool], None] | None = None,
        suppress_failure_dialog: bool = False,
        docker_mod_apply_result: DockerModApplyResult | None = None,
        mod_compatibility_consent: ModCompatibilityConsent | None = None,
        verification_only: bool = False,
        expected_stop_runtimes: tuple[tuple[str, str], ...] = (),
    ) -> bool:
        if action not in (DockerLifecycleAction.STOP_GAME,DockerLifecycleAction.STOP_MARKET,DockerLifecycleAction.STOP_ALL) and not self._check_playthrough_recovery():
            return False
        if not self._docker_managed():
            self._docker_unavailable(self._docker_control_reason())
            return False
        if self._lifecycle_active():
            return False
        if action not in (DockerLifecycleAction.STOP_GAME, DockerLifecycleAction.STOP_MARKET, DockerLifecycleAction.STOP_ALL):
            if message := MainWindow._save_recovery_warning(self):
                if not suppress_failure_dialog:
                    QMessageBox.warning(self, "Saves", message)
                return False
        quarantined_targets = getattr(
            self,
            "_docker_mod_quarantined_targets",
            {},
        )
        observed_target = self._current_observed_docker_target_identity()
        quarantined_recovery = bool(
            action in {
                DockerLifecycleAction.STOP_GAME,
                DockerLifecycleAction.STOP_ALL,
            }
            or (
                action in {DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK}
                and getattr(self, "_pending_docker_mod_plan", None) is not None
            )
        )
        if (
            quarantined_targets
            and (
                observed_target is None
                or observed_target in quarantined_targets
            )
            and not quarantined_recovery
        ):
            self._docker_unavailable(
                "This Docker target has an unverified Game runtime. Stop Game "
                "or reapply Mods before starting another lifecycle action."
            )
            return False
        compatibility_consent = mod_compatibility_consent
        compatibility_root: str | None = None
        if action in {
            DockerLifecycleAction.START_GAME,
            DockerLifecycleAction.START_STACK,
            DockerLifecycleAction.RESTART_GAME,
        }:
            evejs_root = str(self._cfg.get("evejs_root", ""))
            compatibility_root = evejs_root
            if not evejs_root:
                self._docker_unavailable("Set up an EveJS root before starting Game.")
                return False
            try:
                start_mods = self._applicable_runtime_mods(
                    evejs_root,
                    backend=DOCKER_BACKEND,
                )
                def continue_after_disable() -> object:
                    completion_sent = False

                    def complete_once(succeeded: bool) -> None:
                        nonlocal completion_sent
                        if completion_sent:
                            return
                        completion_sent = True
                        if on_complete is not None:
                            on_complete(succeeded)

                    def after_recreate(succeeded: bool) -> None:
                        if not succeeded:
                            complete_once(False)
                            return
                        if action is not DockerLifecycleAction.START_STACK:
                            complete_once(True)
                            return
                        observed = self._docker_cached_snapshot()
                        if observed.market is ServiceState.ONLINE:
                            complete_once(True)
                            return
                        started = self._begin_docker_lifecycle(
                            DockerLifecycleAction.START_MARKET,
                            expected_target_identity=expected_target_identity,
                            on_complete=complete_once,
                            suppress_failure_dialog=suppress_failure_dialog,
                        )
                        if not started:
                            complete_once(False)

                    started = self._on_mods_apply_restart(
                        _confirmed=True,
                        _on_complete=after_recreate,
                        _expected_target_identity=expected_target_identity,
                        _suppress_failure_dialog=suppress_failure_dialog,
                    )
                    if not started:
                        complete_once(False)
                    return started

                if compatibility_consent is None:
                    outcome, compatibility_consent = self._prepare_mod_start_compatibility(
                        evejs_root,
                        DOCKER_BACKEND,
                        start_mods,
                        continuation=continue_after_disable,
                        error_title="Docker Game Start",
                        verification_only=verification_only,
                        docker_target_identity=self._docker_target_identity(),
                        expected_observed_target=expected_target_identity,
                    )
                    if outcome == "queued":
                        return True
                    if outcome != "ready":
                        return False
                elif compatibility_consent is not None:
                    from .core.mod_evejs_compatibility import installed_evejs_version

                    if not compatibility_consent.matches(
                        evejs_root,
                        DOCKER_BACKEND,
                        installed_evejs_version(evejs_root),
                        start_mods,
                    ):
                        self._show_mod_compatibility_message(
                            "Docker Game Start",
                            "The mod set or EveJS version changed after the "
                            "one-start compatibility choice. Retry the start "
                            "to review the current mods.",
                        )
                        return False
            except (ModManagerError, ModRuntimeStateError, OSError, TypeError, ValueError) as exc:
                self._show_mod_compatibility_message(
                    "Docker Game Start",
                    "The installed mod state could not be checked before Game "
                    "startup. No Docker lifecycle worker was started.\n\n"
                    + str(exc),
                )
                return False
        if action not in {
            DockerLifecycleAction.START_GAME,
            DockerLifecycleAction.START_STACK,
            DockerLifecycleAction.RESTART_GAME,
        } and compatibility_consent is not None:
            compatibility_root = str(self._cfg.get("evejs_root", ""))
            try:
                current_mods = self._applicable_runtime_mods(
                    compatibility_root,
                    backend=DOCKER_BACKEND,
                )
                from .core.mod_evejs_compatibility import installed_evejs_version

                if not compatibility_consent.matches(
                    compatibility_root,
                    DOCKER_BACKEND,
                    installed_evejs_version(compatibility_root),
                    current_mods,
                ):
                    raise ModRuntimeStateError(
                        "The mod set or EveJS version changed after the "
                        "one-start compatibility choice."
                    )
            except (ModManagerError, ModRuntimeStateError, OSError, TypeError, ValueError) as exc:
                self._show_mod_compatibility_message(
                    "Docker Game Start",
                    "The installed mod state could not be checked before Game "
                    "startup. No Docker lifecycle worker was started.\n\n"
                    + str(exc),
                )
                return False
        previous_mod_runtime = self.__dict__.get("_current_mod_runtime_snapshot")
        previous_attested_target = self.__dict__.get(
            "_attested_docker_target_identity"
        )
        previous_attested_container = self.__dict__.get(
            "_attested_docker_container_id"
        )
        if action in {
            DockerLifecycleAction.START_GAME,
            DockerLifecycleAction.START_STACK,
            DockerLifecycleAction.STOP_GAME,
            DockerLifecycleAction.STOP_ALL,
            DockerLifecycleAction.RESTART_GAME,
            DockerLifecycleAction.RECREATE_GAME,
            DockerLifecycleAction.RECREATE_STACK,
        }:
            self._publish_mod_runtime_snapshot(None)

        captured_client_root = self._cfg.get("client_path", "")
        captured_mod_lease = getattr(self, "_mod_lifecycle_lease", None)
        import copy
        captured_installations = copy.deepcopy(self._cfg)
        readiness_budget = max(30, min(900, int(self._cfg.get("docker_readiness_timeout_sec", 180))))

        def controller_factory(target: ComposeTarget) -> ManagedComposeController:
            # This factory runs only after DockerLifecycleWorker has moved to
            # its worker thread. Inspector and controller intentionally share
            # one runner, keeping discovery and CLI use off the GUI thread.
            runner = DockerCommandRunner()
            if not verification_only and action in {DockerLifecycleAction.START_GAME, DockerLifecycleAction.START_STACK,
                    DockerLifecycleAction.START_MARKET, DockerLifecycleAction.RESTART_GAME,
                    DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK}:
                from .core.runtime.installation_collisions import require_distinct_installation_resources
                require_distinct_installation_resources(captured_installations, target, ComposeInspector(runner))
            from .core.runtime.docker_mod_preparation import capture_docker_mod_preparation
            preparation = (
                capture_docker_mod_preparation(target, captured_client_root)
                if not verification_only and action in {
                    DockerLifecycleAction.START_GAME, DockerLifecycleAction.START_STACK,
                    DockerLifecycleAction.RESTART_GAME, DockerLifecycleAction.RECREATE_GAME,
                    DockerLifecycleAction.RECREATE_STACK,
                }
                else None
            )
            from .core.mod_preload_review import capture_docker_check
            review = (capture_docker_check(
                target, market_only=action == DockerLifecycleAction.START_MARKET,
                selected_lu=captured_installations.get("installation_kind") == "living_universe",
            ) if not verification_only and action in {
                DockerLifecycleAction.START_MARKET,
                DockerLifecycleAction.START_GAME, DockerLifecycleAction.START_STACK,
                DockerLifecycleAction.RESTART_GAME, DockerLifecycleAction.RECREATE_GAME,
                DockerLifecycleAction.RECREATE_STACK,
            } else None)
            return ManagedComposeController(
                target, ComposeInspector(runner), runner,
                policy=DockerControlPolicy.MANAGED,
                expected_target_identity=expected_target_identity,
                readiness_timeout_sec=readiness_budget,
                verification_only=verification_only,
                installation_profile_id=captured_installations.get("active_installation_profile"),
                lu_selected=captured_installations.get("installation_kind")=="living_universe",
                **({"expected_stop_runtimes": dict(expected_stop_runtimes)}
                   if expected_stop_runtimes else {}),
                **({"before_game_start": preparation, "lifecycle_lease": captured_mod_lease,
                    "preload_review": review} if preparation is not None or review is not None else {}),
            )

        if (expected_target_identity is None and docker_mod_apply_result is None
                and action in {DockerLifecycleAction.STOP_GAME,
                               DockerLifecycleAction.STOP_MARKET,
                               DockerLifecycleAction.STOP_ALL}):
            target_factory = self._docker_project_target_factory()
        elif docker_mod_apply_result is None:
            target_factory = self._docker_lifecycle_target_factory()
        else:
            target_factory = self._docker_lifecycle_target_factory(
                docker_mod_apply_result=docker_mod_apply_result,
            )
        if compatibility_consent is not None:
            captured_target_factory = target_factory
            captured_root = compatibility_root

            def target_factory() -> ComposeTarget:
                from .core.mod_evejs_compatibility import installed_evejs_version

                if not captured_root:
                    raise ModRuntimeStateError(
                        "The EveJS root was lost after the compatibility choice."
                    )
                current_mods = self._applicable_runtime_mods(
                    captured_root,
                    backend=DOCKER_BACKEND,
                )
                if not compatibility_consent.matches(
                    captured_root,
                    DOCKER_BACKEND,
                    installed_evejs_version(captured_root),
                    current_mods,
                ):
                    raise ModRuntimeStateError(
                        "The mod set or EveJS version changed after the "
                        "one-start compatibility choice. Docker was not started."
                    )
                return captured_target_factory()
        worker = DockerLifecycleWorker(
            target_factory,
            controller_factory,
            action,
            policy=DockerControlPolicy.MANAGED,
        )
        # A Docker lifecycle snapshot must never retain Native process
        # identity, including the rollback copy used for no-record failures.
        snapshot = replace(
            self._docker_cached_snapshot(),
            game_pid=None,
            market_pid=None,
            game_owned=False,
            market_owned=False,
        )
        self._docker_lifecycle_snapshot = snapshot
        self._docker_lifecycle_generation = getattr(self, "_monitor_generation", 0)
        self._docker_lifecycle_target = self._docker_target_identity()
        self._docker_lifecycle_action = action
        self._docker_lifecycle_observed_target = expected_target_identity
        self._docker_lifecycle_completion = on_complete
        self._docker_lifecycle_suppress_failure_dialog = bool(
            suppress_failure_dialog
        )
        startup_wait = not verification_only and action in {
            DockerLifecycleAction.START_GAME, DockerLifecycleAction.START_STACK,
            DockerLifecycleAction.START_MARKET, DockerLifecycleAction.RESTART_GAME,
            DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK,
        }
        if startup_wait and captured_installations.get("installation_kind") == "living_universe":
            # Never launch a new Compose roster export during a world check.
            # The worker waits for any export that is already in flight.
            self._lu_docker_roster_held = True
            self._cancel_data_loads()
        if startup_wait:
            self._startup_started_ns = time.monotonic_ns()
            self._startup_delayed = False
            self._startup_cancelling = False
            self._docker_startup_observation = None
            progress = getattr(worker, "starting", None)
            if progress is not None:
                progress.connect(
                    lambda result, current_worker=worker: self._on_docker_startup_progress(current_worker, result)
                )
        game = ServiceState.STARTING if action in {
            DockerLifecycleAction.START_GAME,
            DockerLifecycleAction.START_STACK,
            DockerLifecycleAction.RESTART_GAME,
            DockerLifecycleAction.RECREATE_GAME,
            DockerLifecycleAction.RECREATE_STACK,
        } else snapshot.game
        starts_market = action in {
            DockerLifecycleAction.START_MARKET, DockerLifecycleAction.START_GAME,
            DockerLifecycleAction.START_STACK, DockerLifecycleAction.RECREATE_STACK,
        } or (action is DockerLifecycleAction.RECREATE_GAME and not verification_only)
        market = ServiceState.STARTING if starts_market and snapshot.market is not ServiceState.ONLINE else snapshot.market
        game = ServiceState.STOPPING if action in {DockerLifecycleAction.STOP_GAME, DockerLifecycleAction.STOP_ALL} else game
        market = ServiceState.STOPPING if action in {DockerLifecycleAction.STOP_MARKET, DockerLifecycleAction.STOP_ALL} else market
        self._runtime_snapshot = replace(
            snapshot, game=game, market=market,
            startup_started_ns=getattr(self, "_startup_started_ns", None) if startup_wait else None,
            startup_delayed=False,
            startup_can_cancel=startup_wait,
        )
        self._apply_runtime_snapshot(self._runtime_snapshot)
        launching_event = self._docker_start_voice_event(action)
        try:
            self._begin_lifecycle_worker(worker, self._on_docker_lifecycle_completed)
        except Exception:
            self._startup_started_ns = None
            self._docker_lifecycle_snapshot = None
            self._docker_lifecycle_generation = None
            self._docker_lifecycle_target = None
            self._docker_lifecycle_action = None
            self._docker_lifecycle_observed_target = None
            self._docker_lifecycle_completion = None
            self._docker_lifecycle_suppress_failure_dialog = False
            self._runtime_snapshot = snapshot
            self._publish_mod_runtime_snapshot(previous_mod_runtime)
            self._attested_docker_target_identity = previous_attested_target
            self._attested_docker_container_id = previous_attested_container
            self._apply_runtime_snapshot(snapshot)
            MainWindow._resume_lu_docker_roster(self)
            raise
        if launching_event is not None:
            self._announce_shipboard(launching_event)
        stopping_event = self._docker_stop_voice_event(action)
        if stopping_event is not None:
            self._announce_shipboard(stopping_event)
        return True

    @staticmethod
    def _cancel_stop_action(epochs):
        return {
            frozenset({"server"}): DockerLifecycleAction.STOP_GAME,
            frozenset({"market"}): DockerLifecycleAction.STOP_MARKET,
            frozenset({"server", "market"}): DockerLifecycleAction.STOP_ALL,
        }.get(frozenset(role for role, _ in epochs))

    def _on_docker_startup_progress(self, worker: object, result: object) -> None:
        waiting = getattr(result, "diagnostic_code", None) == "cancel_waiting_for_game"
        if (
            worker is not getattr(self, "_lifecycle_worker", None)
            or getattr(self, "_startup_started_ns", None) is None
            or (getattr(self, "_startup_cancelling", False) and not waiting)
            or not getattr(result, "pending", False)
            or getattr(result, "action", None) is not self._docker_lifecycle_action
            or self._docker_lifecycle_generation != getattr(self, "_monitor_generation", 0)
            or self._docker_lifecycle_target != self._docker_target_identity()
        ):
            return
        if waiting:
            self._waiting_for_lu_boot = True
            return
        self._startup_delayed |= getattr(result, "diagnostic_code", None) == "still_starting"
        snapshot = self._docker_cached_snapshot()
        game_diagnostic = result.error if snapshot.game is ServiceState.STARTING else snapshot.game_error
        market_diagnostic = result.error if snapshot.market is ServiceState.STARTING else snapshot.market_error
        self._runtime_snapshot = replace(
            snapshot, startup_delayed=self._startup_delayed,
            game_error=game_diagnostic, market_error=market_diagnostic,
        )
        self._apply_runtime_snapshot(self._runtime_snapshot)

    @pyqtSlot(object)
    def _on_docker_lifecycle_completed(self, result: object) -> None:
        from .core.runtime.docker_controller import DockerLifecycleResult
        expected_action = getattr(self, "_docker_lifecycle_action", None)
        startup_tracked = getattr(self, "_startup_started_ns", None) is not None
        startup_cancelled = bool(getattr(result, "cancelled", False))
        close_cancel = (startup_tracked and getattr(self, "_startup_cancelling", False)
                        and self._docker_close_pending and self._close_in_progress)
        startup_observation = getattr(self, "_docker_startup_observation", None)
        self._docker_startup_observation = None
        if startup_tracked:
            self._waiting_for_lu_boot = False
            self._startup_started_ns = None
            self._startup_delayed = False
            self._startup_cancelling = False
            self._docker_start_sample_floor_ns = time.monotonic_ns()
        expected_observed_target = getattr(
            self,
            "_docker_lifecycle_observed_target",
            None,
        )
        current = (
            isinstance(result, DockerLifecycleResult)
            and result.action is expected_action
            and self._docker_lifecycle_generation == getattr(self, "_monitor_generation", 0)
            and self._docker_lifecycle_target == self._docker_target_identity()
            and (
                expected_observed_target is None
                or (
                    result.target_identity == expected_observed_target
                    and self._current_observed_docker_target_identity()
                    == expected_observed_target
                )
            )
        )
        close_stop_result = (
            self._docker_close_pending and self._docker_close_stop_started
        )
        if close_cancel:
            # Never let a queued window close convert cancellation into an
            # unqualified Stop All. Carry only the verified startup epochs.
            if current and startup_cancelled and result.target_identity and result.startup_runtimes:
                self._docker_cancel_close_binding = (result.target_identity, result.startup_runtimes)
            else:
                self._docker_cancel_close_binding = None
                self._close_in_progress = self._docker_close_pending = False
                self._docker_close_stop_started = self._docker_close_stop_succeeded = False
                if current and startup_cancelled:
                    QMessageBox.information(
                        self, "Docker startup cancelled",
                        "No new services were confirmed. Check the stack before closing the launcher.",
                    )
        pending_mod_recreate = bool(
            expected_action in {DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK}
            and getattr(self, "_pending_docker_mod_plan", None) is not None
        )
        game_runtime_observation_conflict = False
        if isinstance(result, DockerLifecycleResult) and self._docker_managed() and current:
            launching_event = self._docker_start_voice_event(expected_action)
            if launching_event is not None and not startup_cancelled:
                self._announce_shipboard(
                    service_start_result_event(
                        launching_event,
                        succeeded=result.succeeded,
                    )
                )
            stopping_event = self._docker_stop_voice_event(expected_action)
            if stopping_event is not None:
                self._announce_shipboard(
                    service_stop_result_event(
                        stopping_event,
                        succeeded=result.succeeded,
                    )
                )
            snapshot = replace(
                self._docker_cached_snapshot(),
                startup_started_ns=None, startup_delayed=False, startup_can_cancel=False,
            )
            records = result.records or {}
            game_record, market_record = records.get("server"), records.get("market")
            affected_game, affected_market = self._docker_lifecycle_scope(result.action)
            lifecycle_snapshot = getattr(self, "_docker_lifecycle_snapshot", None)
            prior_game_runtime_binding = (
                getattr(lifecycle_snapshot, "target_identity", None),
                getattr(lifecycle_snapshot, "game_container", None),
                getattr(lifecycle_snapshot, "game_runtime_identity", None),
            )
            observed_game_runtime_binding = (
                snapshot.target_identity,
                snapshot.game_container,
                snapshot.game_runtime_identity,
            )
            result_game_runtime_binding = (
                result.target_identity,
                getattr(game_record, "short_id", None),
                result.game_runtime_identity,
            )
            newer_startup_conflict = bool(
                startup_tracked and result.succeeded
                and isinstance(startup_observation, DockerObservation)
                and type(startup_observation.sample_started_monotonic_ns) is int
                and type(result.sample_started_monotonic_ns) is int
                and startup_observation.sample_started_monotonic_ns > result.sample_started_monotonic_ns
                and (
                    startup_observation.target_identity != result.target_identity
                    or (affected_game and (
                        startup_observation.game is not ServiceState.ONLINE
                        or startup_observation.game_runtime_identity != result.game_runtime_identity
                    ))
                    or (affected_market and (
                        startup_observation.market is not ServiceState.ONLINE
                        or startup_observation.market_identity != getattr(market_record, "short_id", None)
                    ))
                )
            )
            game_runtime_observation_conflict = bool(
                result.succeeded
                and result.action in {DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK}
                and result.game_runtime_identity is not None
                and not pending_mod_recreate
                and observed_game_runtime_binding
                not in {
                    prior_game_runtime_binding,
                    result_game_runtime_binding,
                }
            )
            if game_runtime_observation_conflict:
                log.warning(
                    "Docker Game runtime changed while a recreate result was "
                    "crossing the GUI boundary; preserving newer observation"
                )
            if game_record is not None and not game_runtime_observation_conflict:
                game_state = self._docker_lifecycle_record_state(game_record)
                if startup_tracked and result.succeeded and result.sample_started_monotonic_ns is not None:
                    game_state = game_record.state
                if (
                    result.succeeded
                    and result.action in {DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK}
                ):
                    # ManagedComposeController has already proven semantic
                    # readiness for no-healthcheck targets at this boundary. A
                    # mod recreation remains STARTING until one fresh monitor
                    # sample independently confirms the exact runtime binding.
                    game_state = (
                        ServiceState.STARTING
                        if pending_mod_recreate
                        else ServiceState.ONLINE
                    )
                snapshot = replace(
                    snapshot, game=game_state,
                    game_container=game_record.short_id, game_health=game_record.health,
                    target_identity=(
                        result.target_identity or snapshot.target_identity
                    ),
                    game_runtime_identity=(
                        result.game_runtime_identity
                        if affected_game and result.succeeded
                        else (
                            snapshot.game_runtime_identity
                            if not affected_game
                            else None
                        )
                    ),
                    game_error=None if result.succeeded else (
                        result.error if affected_game else snapshot.game_error
                    ), game_pid=None, game_owned=False,
                )
            if market_record is not None:
                market_state = self._docker_lifecycle_record_state(market_record)
                if startup_tracked and result.succeeded and result.sample_started_monotonic_ns is not None:
                    market_state = market_record.state
                snapshot = replace(
                    snapshot, market=market_state,
                    market_container=market_record.short_id, market_health=market_record.health,
                    market_error=None if result.succeeded else (
                        result.error if affected_market else snapshot.market_error
                    ), market_pid=None, market_owned=False,
                )
            if newer_startup_conflict:
                game_runtime_observation_conflict = True
                self._docker_recheck_after_startup_conflict = True
                snapshot = replace(
                    snapshot,
                    game=ServiceState.STARTING if affected_game else snapshot.game,
                    market=ServiceState.STARTING if affected_market else snapshot.market,
                    game_runtime_identity=None if affected_game else snapshot.game_runtime_identity,
                )
            if not records and not result.succeeded and self._docker_lifecycle_snapshot is not None:
                prior = self._docker_lifecycle_snapshot
                game_error = result.error if affected_game else prior.game_error
                market_error = result.error if affected_market else prior.market_error
                snapshot = replace(prior, game_error=game_error, market_error=market_error)
            if startup_cancelled and lifecycle_snapshot is not None:
                pinned = dict(result.startup_runtimes)
                snapshot = replace(
                    snapshot,
                    game=ServiceState.STOPPING if "server" in pinned else snapshot.game,
                    market=ServiceState.STOPPING if "market" in pinned else snapshot.market,
                    game_error=None, market_error=None,
                )
            elif startup_tracked and not result.succeeded:
                snapshot = replace(
                    snapshot,
                    game=ServiceState.FAILED if affected_game else snapshot.game,
                    market=ServiceState.FAILED
                    if affected_market and snapshot.market is not ServiceState.ONLINE else snapshot.market,
                )
            if (not result.succeeded and affected_game and not pending_mod_recreate
                    and result.diagnostic_code in {"readiness_timeout", "inspection_unavailable", "image_unverified", "runtime_changed"}
                    and result.target_identity):
                target = result.target_identity
                self.__dict__.setdefault("_deferred_docker_mod_verification", {})[target] = {
                    "ordinary":True,"plan":None,"mods":(),"result":replace(result,action=DockerLifecycleAction.RECREATE_STACK),
                    "consent":None,"apply_result":None,"generation":getattr(self,"_monitor_generation",0),
                    "settings":self._docker_monitor_settings_identity(),"floor":time.monotonic_ns(),"auto_retry":True}
                self.__dict__.setdefault("_docker_mod_quarantined_targets", {})[target] = time.monotonic_ns()
                snapshot = replace(snapshot,game=ServiceState.UNKNOWN,target_identity=target,
                    game_error="Docker runtime verification is pending. Retry verification or explicitly stop Server.")
            self._runtime_snapshot = snapshot
            self._apply_runtime_snapshot(snapshot)
            if (
                not result.succeeded
                and not startup_cancelled
                and not close_stop_result
                and not getattr(
                    self,
                    "_docker_lifecycle_suppress_failure_dialog",
                    False,
                )
            ):
                QMessageBox.critical(self, "Docker Lifecycle Failed", result.error or "Docker lifecycle operation failed.")
            self._docker_observe_requested.emit()
        if close_stop_result:
            self._docker_close_stop_succeeded = bool(
                isinstance(result, DockerLifecycleResult) and current and result.succeeded
            )
            if not self._docker_close_stop_succeeded:
                self._docker_close_pending = False
                self._docker_close_stop_started = False
                self._close_in_progress = False
                QMessageBox.critical(
                    self,
                    "Docker Shutdown Failed",
                    "Docker shutdown could not be confirmed. The launcher remains open; check Docker status and retry.",
                )
        completion = getattr(self, "_docker_lifecycle_completion", None)
        completion_succeeded = bool(
            isinstance(result, DockerLifecycleResult)
            and current
            and result.succeeded
            and not game_runtime_observation_conflict
        )
        if (
            completion_succeeded
            and not pending_mod_recreate
            and getattr((result.records or {}).get("server"), "state", None) is ServiceState.ONLINE
            and expected_action in {
                DockerLifecycleAction.START_GAME, DockerLifecycleAction.START_STACK,
                DockerLifecycleAction.RESTART_GAME, DockerLifecycleAction.RECREATE_GAME,
            DockerLifecycleAction.RECREATE_STACK,
            }
        ):
            self._start_companion_scripts_for_game()
        if (
            expected_action in {DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK}
            and getattr(self, "_pending_docker_mod_plan", None) is not None
        ):
            self._pending_docker_mod_lifecycle_result = (
                result
                if current and not game_runtime_observation_conflict
                else None
            )
        post_result_mod_observation = bool(
            pending_mod_recreate
            and completion_succeeded
            and callable(completion)
            and isinstance(result, DockerLifecycleResult)
            and result.target_identity
            and result.game_runtime_identity
            and result.server_node_options_sha256
            and getattr(
                (result.records or {}).get("server"),
                "short_id",
                None,
            )
        )
        if callable(completion):
            if post_result_mod_observation:
                self._pending_docker_mod_observation_completion = completion
            else:
                self._lifecycle_after_thread_callback = (
                    lambda callback=completion, succeeded=completion_succeeded: callback(
                        succeeded
                    )
                )
        if startup_cancelled and current and result.target_identity and result.startup_runtimes:
            if not getattr(self, "_close_in_progress", False):
                stop_action = self._cancel_stop_action(result.startup_runtimes)
                if stop_action is not None:
                    prior_callback = getattr(self, "_lifecycle_after_thread_callback", None)

                    def finish_cancelled_start() -> None:
                        if prior_callback is not None:
                            prior_callback()
                        if (
                            self._docker_managed()
                            and self._current_observed_docker_target_identity() == result.target_identity
                        ):
                            self._begin_docker_lifecycle(
                                stop_action, expected_target_identity=result.target_identity,
                                expected_stop_runtimes=result.startup_runtimes,
                            )

                    self._lifecycle_after_thread_callback = finish_cancelled_start
        self._docker_lifecycle_snapshot = None
        self._docker_lifecycle_generation = None
        self._docker_lifecycle_target = None
        self._docker_lifecycle_action = None
        self._docker_lifecycle_observed_target = None
        self._docker_lifecycle_completion = None
        self._docker_lifecycle_suppress_failure_dialog = False
        if post_result_mod_observation:
            self._begin_docker_mod_post_result_observation()
            return
        self._lifecycle_result_received = True
        self._finish_lifecycle_if_complete()

    def _begin_docker_mod_post_result_observation(self) -> None:
        """Hold the lifecycle slot until one fresh monitor sample rebinds runtime."""

        token = object()
        self._pending_docker_mod_observation_token = token
        self._pending_docker_mod_observation_floor_ns = time.monotonic_ns()
        QTimer.singleShot(
            _DOCKER_MOD_POST_RESULT_OBSERVATION_TIMEOUT_MS,
            lambda current_token=token: self._on_docker_mod_observation_timeout(
                current_token
            ),
        )
        self._docker_observe_requested.emit()

    def _on_docker_mod_runtime_observation_sample(
        self,
        observation: DockerObservation,
        generation: int | None = None,
    ) -> None:
        """Consume only a monitor poll that began after the recreate result."""

        if (
            getattr(self, "_docker_recheck_after_startup_conflict", False)
            and generation == getattr(self, "_monitor_generation", 0)
            and type(observation.sample_started_monotonic_ns) is int
            and observation.sample_started_monotonic_ns > getattr(self, "_docker_start_sample_floor_ns", -1)
        ):
            self._docker_recheck_after_startup_conflict = False
            self._on_docker_observation(observation, generation)
        if getattr(observation, "mod_error", None):
            return

        token = getattr(self, "_pending_docker_mod_observation_token", None)
        quarantined_targets = getattr(
            self,
            "_docker_mod_quarantined_targets",
            {},
        )
        if token is None:
            if self._retry_deferred_docker_verification(observation, generation):
                return
            if observation.target_identity in quarantined_targets:
                # ``observation_changed`` is deduplicated; sampled must also be
                # able to recognize a late, authoritative stopped state.
                self._on_docker_observation(observation, generation)
            return
        floor_ns = getattr(
            self,
            "_pending_docker_mod_observation_floor_ns",
            None,
        )
        sample_started_ns = getattr(
            observation,
            "sample_started_monotonic_ns",
            None,
        )
        current_generation = getattr(self, "_monitor_generation", 0)
        if (
            type(floor_ns) is not int
            or type(sample_started_ns) is not int
            or sample_started_ns <= floor_ns
            or self._close_in_progress
            or not self._docker_mode()
            or (generation is not None and generation != current_generation)
            or observation.monitor_generation != current_generation
            or observation.settings_identity
            != self._docker_monitor_settings_identity()
        ):
            return

        result = getattr(self, "_pending_docker_mod_lifecycle_result", None)
        records = getattr(result, "records", None) or {}
        expected_container_id = getattr(records.get("server"), "short_id", None)
        exact_runtime = bool(
            observation.game is ServiceState.ONLINE
            and observation.target_identity == getattr(result, "target_identity", None)
            and observation.game_identity == expected_container_id
            and observation.game_runtime_identity
            == getattr(result, "game_runtime_identity", None)
        )
        if exact_runtime and "market" in dict(getattr(result,"immutable_images",())):
            exact_runtime = bool(observation.market is ServiceState.ONLINE
                and observation.market_identity == getattr(records.get("market"),"short_id",None))
        if exact_runtime:
            quarantined_targets.pop(observation.target_identity, None)
        # A warming service or a transient monitor failure is not evidence
        # that the successful recreate started the wrong mod environment.
        if not exact_runtime:
            log.info("Docker post-recreate observation remains inconclusive target=%s state=%s",
                     getattr(result, "target_identity", None), observation.game)
            return
        self._on_docker_observation(observation, generation)
        self._complete_docker_mod_post_result_observation(token, True)

    def _on_docker_mod_observation_timeout(self, token: object) -> None:
        """Fail closed when no post-result monitor sample arrives in time."""

        self._complete_docker_mod_post_result_observation(token, False)

    def _complete_docker_mod_post_result_observation(
        self,
        token: object,
        succeeded: bool,
    ) -> None:
        """Release the retained lifecycle result only once for one wait token."""

        if token is not getattr(
            self,
            "_pending_docker_mod_observation_token",
            None,
        ):
            return
        completion = getattr(
            self,
            "_pending_docker_mod_observation_completion",
            None,
        )
        self._pending_docker_mod_observation_token = None
        self._pending_docker_mod_observation_floor_ns = None
        self._pending_docker_mod_observation_completion = None
        result = getattr(self, "_pending_docker_mod_lifecycle_result", None)
        result_target = getattr(result, "target_identity", None)
        quarantined_targets = getattr(
            self,
            "_docker_mod_quarantined_targets",
            {},
        )
        if isinstance(result_target, str) and result_target:
            if succeeded:
                quarantined_targets.pop(result_target, None)
            else:
                quarantined_targets[result_target] = time.monotonic_ns()
        if callable(completion):
            self._lifecycle_after_thread_callback = (
                lambda callback=completion, outcome=bool(succeeded): callback(outcome)
            )
        self._lifecycle_result_received = True
        self._finish_lifecycle_if_complete()

    @staticmethod
    def _docker_lifecycle_record_state(record: object) -> ServiceState:
        """Never render a running container Online without health evidence."""
        if (
            getattr(record, "raw_state", None) == "running"
            and getattr(record, "health", None) is None
        ):
            return ServiceState.STARTING
        return getattr(record, "state", ServiceState.UNKNOWN)

    @staticmethod
    def _docker_lifecycle_scope(action: DockerLifecycleAction) -> tuple[bool, bool]:
        """Return the services an action may change or report as failed."""
        return {
            DockerLifecycleAction.START_MARKET: (False, True),
            DockerLifecycleAction.START_GAME: (True, True),
            DockerLifecycleAction.START_STACK: (True, True),
            DockerLifecycleAction.STOP_GAME: (True, False),
            DockerLifecycleAction.STOP_MARKET: (False, True),
            DockerLifecycleAction.STOP_ALL: (True, True),
            DockerLifecycleAction.RESTART_GAME: (True, False),
            DockerLifecycleAction.RECREATE_GAME: (True, False),
            DockerLifecycleAction.RECREATE_STACK: (True, True),
        }[action]

    @staticmethod
    def _docker_stop_voice_event(
        action: DockerLifecycleAction | None,
    ) -> VoiceEvent | None:
        """Map only explicit Docker stop actions to bounded LYRA events."""
        return {
            DockerLifecycleAction.STOP_GAME: VoiceEvent.GAME_SERVER_STOPPING,
            DockerLifecycleAction.STOP_MARKET: VoiceEvent.MARKET_SERVER_STOPPING,
            DockerLifecycleAction.STOP_ALL: VoiceEvent.SERVER_STACK_STOPPING,
        }.get(action)

    @staticmethod
    def _docker_start_voice_event(
        action: DockerLifecycleAction | None,
    ) -> VoiceEvent | None:
        """Map only explicit Docker start actions to bounded LYRA events."""
        return {
            DockerLifecycleAction.START_GAME: VoiceEvent.GAME_SERVER_LAUNCHING,
            DockerLifecycleAction.START_MARKET: VoiceEvent.MARKET_SERVER_LAUNCHING,
            DockerLifecycleAction.START_STACK: VoiceEvent.SERVER_STACK_LAUNCHING,
        }.get(action)

    # ── Server control ─────────────────────────────────────────────────

    @staticmethod
    def _server_mode_label(mode: str) -> str:
        """Return a private-safe presentation label for an explicit mode."""
        labels = {"vanilla": "Vanilla", "modded": "Modded"}
        return labels.get(mode.casefold(), "Unsupported")

    def _effective_server_mode_label(self) -> str:
        """Show attested running state, otherwise the automatic next-start mode."""
        if self._docker_mode():
            policy = str(self._cfg.get("docker_control_policy", "connect_only"))
            return f"DOCKER • {policy.replace('_', ' ').upper()}"
        root = str(self._cfg.get("evejs_root", ""))
        snapshot = self.__dict__.get("_current_mod_runtime_snapshot")
        process = self.__dict__.get("_server_proc")
        if (snapshot is not None and snapshot.backend == NATIVE_BACKEND
                and process is not None and process.poll() is None
                and snapshot.pid == process.pid
                and snapshot.root == Path(root).resolve()):
            count = len(snapshot.selected_loader_ids)
            return f"Running: {self._server_mode_label(snapshot.mode)} · {count} loader mod(s)"
        try:
            mode = native_server_mode(root)
        except ModManagerError:
            return "Invalid mod configuration"
        return f"Next start: {self._server_mode_label(mode)}"

    def _resolve_server_start(self) -> tuple[str, Path | None] | None:
        """Choose preloads from enabled mods, independently of batch files."""
        root = str(self._cfg.get("evejs_root", ""))
        if not root or not (Path(root) / "server" / "index.js").is_file():
            QMessageBox.critical(self, "Invalid EveJS Installation",
                                 "The server/index.js entry point is missing.")
            return None
        try:
            mode = native_server_mode(root)
        except ModManagerError as exc:
            QMessageBox.critical(self, "Invalid Mod Configuration", str(exc))
            return None
        log.info("Resolved server start: enabled loader mods -> %s", mode)
        return mode, None

    def _on_server_toggle(self) -> None:
        if self._docker_mode():
            if not self._docker_managed():
                self._docker_unavailable(self._docker_control_reason())
            elif self._docker_cached_snapshot().game is ServiceState.ONLINE:
                self._stop_server()
            else:
                self._start_server()
            return
        if self._native_game_running():
            self._stop_server()
        else:
            self._start_server()

    def _on_market_toggle(self) -> None:
        if self._docker_mode():
            if not self._docker_managed():
                self._docker_unavailable(self._docker_control_reason())
            elif self._docker_cached_snapshot().market is ServiceState.ONLINE:
                self._stop_market()
            else:
                self._start_market()
            return
        if self._is_market_running():
            self._stop_market()
        else:
            self._start_market()

    def _server_process_alive(self) -> bool:
        """Return whether this launcher owns a live game-server process."""
        return self._server_proc is not None and self._server_proc.poll() is None

    def _lifecycle_active(self) -> bool:
        """Return whether a lifecycle operation still owns the continuation slot."""
        from .core.application_operations import update_active
        return (
            getattr(self, "_lifecycle_thread", None) is not None
            or getattr(self, "_save_migration_worker", None) is not None
            or getattr(self, "_linux_maintenance_dialog", None) is not None
            or getattr(self, "_evejs_update_dialog", None) is not None
            or update_active(self)
            or getattr(self, "_mod_operation_request", None) is not None
            or getattr(self, "_drone_recovery_request", None) is not None
            or getattr(self, "_character_rename_thread", None) is not None
        )

    def _update_allows_mutation(self) -> bool:
        """Recheck after modal confirmations before reserving a mutation."""
        from .core.application_operations import update_active
        if getattr(self, "_evejs_update_dialog", None) is not None:
            QMessageBox.information(self, "Operation In Progress", "Close the EveJS updater before changing the runtime.")
            return False
        if not update_active(self):
            return True
        QMessageBox.information(
            self, "Operation In Progress",
            "Wait for the launcher update to finish before changing the runtime.",
        )
        return False

    def _set_operation_controls_busy(self, busy: bool) -> None:
        for name in ("_mods_page", "_settings_page"):
            setter = getattr(getattr(self, name, None), "set_lifecycle_busy", None)
            if callable(setter):
                setter(busy)

    def _acquire_game_mod_lifecycle_lease(
        self,
        evejs_root: str,
        *,
        error_title: str,
    ) -> bool:
        """Own the installer-compatible lock before a Native service/mod transaction."""

        existing = getattr(self, "_mod_lifecycle_lease", None)
        if existing is not None and not getattr(existing, "released", False):
            try:
                requested_root = Path(evejs_root).resolve(strict=True)
            except OSError:
                requested_root = Path(evejs_root)
            if (
                getattr(self, "_mod_lifecycle_lease_token", None) is None
                and existing.root == requested_root
            ):
                # A mod restart deliberately carries this lease across the
                # completed stop worker into the new start worker.
                return True
            message = (
                "Another Game or mod lifecycle already owns the mod lock. "
                "Wait for it to finish and retry."
            )
        else:
            if existing is not None:
                self._release_mod_lifecycle_lease()
            try:
                self._mod_lifecycle_lease = acquire_mod_lifecycle_lease(
                    evejs_root
                )
                self._mod_lifecycle_lease_token = None
                self._mod_lifecycle_handoff = None
                self._release_mod_lease_after_lifecycle = False
                return True
            except ModLifecycleBusyError as exc:
                message = str(exc)

        self._server_error = message
        log.warning("Game/mod operation blocked by mod lifecycle lock: %s", message)
        QMessageBox.warning(
            self,
            error_title,
            message + "\n\nWait for the mod operation to finish, then retry.",
        )
        return False

    def _release_mod_lifecycle_lease(self) -> None:
        """Release any retained lease without letting cleanup mask the result."""

        lease = getattr(self, "_mod_lifecycle_lease", None)
        self._mod_lifecycle_lease = None
        self._mod_lifecycle_lease_token = None
        self._mod_lifecycle_handoff = None
        self._release_mod_lease_after_lifecycle = False
        if lease is None:
            return
        try:
            lease.release()
        except Exception:
            # Closing the underlying handle still releases the Windows lock;
            # keep shutdown/result handling alive if the explicit unlock call
            # itself reported an OS error.
            log.exception("Failed to cleanly release the mod lifecycle lease")

    def _release_unbound_mod_lifecycle_lease(self) -> None:
        """Release only a between-workers handoff, never an active start's."""

        if getattr(self, "_mod_lifecycle_lease_token", None) is None:
            self._release_mod_lifecycle_lease()

    def _retain_mod_lifecycle_lease_for_continuation(self) -> bool:
        """Carry a Game-start lease into one immediate lifecycle continuation.

        Runtime attestation can discover a bad mod state only after Game has
        reached its endpoint.  In that case the start result handler must keep
        this same lease and hand it directly to a graceful corrective stop.
        The stop result path releases an unbound lease at its own final QThread
        boundary, whether that stop succeeds or fails.
        """

        lease = getattr(self, "_mod_lifecycle_lease", None)
        if lease is None or getattr(lease, "released", False):
            return False
        self._mod_lifecycle_lease_token = None
        self._mod_lifecycle_handoff = "start_to_stop"
        self._release_mod_lease_after_lifecycle = False
        return True

    def _show_mod_compatibility_message(
        self,
        title: str,
        message: str,
    ) -> None:
        """Show package-derived text as plain text, never as rich markup."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(message)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()

    def _choose_mod_start_compatibility(
        self,
        compatibility: tuple[object, ...],
        installed_version: str,
        *,
        docker_mode: bool = False,
        mod_keys: tuple[str, ...] | None = None,
    ) -> ModStartCompatibilityDecision:
        """Dialog seam kept small so start-flow decisions remain testable."""
        dialog = ModStartCompatibilityDialog(
            compatibility,
            installed_version,
            self,
            docker_mode=docker_mode,
            mod_keys=mod_keys,
        )
        try:
            dialog.exec()
            return ModStartCompatibilityDecision(dialog.choice, dialog.selected_mod_keys)
        finally:
            dialog.deleteLater()

    def _mod_start_selection_matches(
        self,
        evejs_root: str,
        backend: str,
        docker_target_identity: tuple[object, ...] | None = None,
    ) -> bool:
        try:
            selected_root = str(
                Path(str(self._cfg.get("evejs_root", ""))).resolve(strict=True)
            )
            expected_root = str(Path(evejs_root).resolve(strict=True))
        except (OSError, TypeError, ValueError):
            return False
        expected_backend = (
            "docker" if backend in {"docker", DOCKER_BACKEND} else "native"
        )
        selected_backend = "docker" if self._docker_mode() else "native"
        return (
            os.path.normcase(selected_root) == os.path.normcase(expected_root)
            and selected_backend == expected_backend
            and (
                docker_target_identity is None
                or docker_target_identity == self._docker_target_identity()
            )
        )

    def _queue_compatibility_mod_disable(
        self,
        evejs_root: str,
        backend: str,
        mods: tuple[Mod, ...],
        *,
        continuation: Callable[[], object],
        error_title: str,
        docker_target_identity: tuple[object, ...] | None = None,
        expected_observed_target: str | None = None,
    ) -> bool:
        """Disable only the captured packages, then resume after thread teardown."""
        coordinator = getattr(self, "_mod_coordinator", None)
        if coordinator is None:
            self._show_mod_compatibility_message(
                error_title,
                "The mod operation coordinator is unavailable. No mods or "
                "services were changed.",
            )
            return False

        try:
            captured_root = str(Path(evejs_root).resolve(strict=True))
            captured_backend = "docker" if backend in {"docker", DOCKER_BACKEND} else "native"
            operations = tuple(
                (mod, coordinator._context(mod))
                for mod in reversed(mods)
            )
            if not operations:
                raise RuntimeError("The affected mod list is empty.")
        except Exception as exc:
            self._show_mod_compatibility_message(
                error_title,
                "The affected mods could not be prepared for safe disable. "
                "No mods or services were changed.\n\n"
                + (str(exc) or type(exc).__name__),
            )
            return False

        self._release_unbound_mod_lifecycle_lease()

        def disable_captured_mods() -> _ModDisableBatchResult:
            from .core.mod_operations import change_mod_state

            disabled: list[str] = []
            failures: list[tuple[str, str]] = []
            for mod, context in operations:
                try:
                    changed = change_mod_state(mod, False, context)
                    if changed is False:
                        disabled.append(mod.name)
                    else:
                        failures.append((mod.name, "The mod did not confirm its disabled state."))
                except Exception as exc:
                    failures.append((mod.name, str(exc) or type(exc).__name__))
            return _ModDisableBatchResult(tuple(disabled), tuple(failures))

        def operation_finished(result: object) -> None:
            coordinator._refresh_pending = True

            def resume_after_teardown() -> None:
                if getattr(self, "_close_in_progress", False):
                    return
                current_root = str(self._cfg.get("evejs_root", ""))
                try:
                    current_root = str(Path(current_root).resolve(strict=True))
                except OSError:
                    current_root = ""
                current_backend = "docker" if self._docker_mode() else "native"
                target_changed = (
                    captured_backend != current_backend
                    or os.path.normcase(captured_root)
                    != os.path.normcase(current_root)
                    or (
                        docker_target_identity is not None
                        and docker_target_identity != self._docker_target_identity()
                    )
                    or (
                        expected_observed_target is not None
                        and expected_observed_target
                        != self._current_observed_docker_target_identity()
                    )
                )
                value = getattr(result, "value", None)
                disabled = value.disabled if isinstance(value, _ModDisableBatchResult) else ()
                failures = list(value.failures) if isinstance(value, _ModDisableBatchResult) else []
                if not getattr(result, "success", False):
                    failures.append(("Mod operation", getattr(result, "error", "The worker failed.")))
                if target_changed:
                    details = []
                    if disabled:
                        details.append("Disabled: " + ", ".join(disabled))
                    details.append(
                        "The selected EveJS root or backend changed while the mod "
                        "operation was running. Startup was aborted."
                    )
                    if failures:
                        details.extend(f"{name}: {reason}" for name, reason in failures)
                    self._show_mod_compatibility_message(error_title, "\n".join(details))
                    return
                if failures:
                    details = []
                    if disabled:
                        details.append("Disabled: " + ", ".join(disabled))
                    details.extend(f"Could not disable {name}: {reason}" for name, reason in failures)
                    details.append("Startup was aborted. Review the mod state before retrying.")
                    self._show_mod_compatibility_message(error_title, "\n".join(details))
                    return
                continuation()

            # ModCoordinator invokes the result callback before clearing its
            # reservation. A queued turn runs only after that teardown finishes.
            QTimer.singleShot(0, resume_after_teardown)

        if not coordinator.run(disable_captured_mods, operation_finished):
            self._show_mod_compatibility_message(
                error_title,
                "Another mod, client launch, or service operation is active. "
                "The affected mods were not disabled and startup was not started.",
            )
            return False
        return True

    def _prepare_mod_start_compatibility(
        self,
        evejs_root: str,
        backend: str,
        mods: tuple[Mod, ...],
        *,
        continuation: Callable[[], object],
        error_title: str,
        docker_target_identity: tuple[object, ...] | None = None,
        expected_observed_target: str | None = None,
        verification_only: bool = False,
    ) -> tuple[str, ModCompatibilityConsent | None]:
        """Resolve the actual-start choice for the exact current runtime modset."""
        from .core.mod_evejs_compatibility import (
            EvejsModCompatibilityStatus,
            assess_active_runtime_mods,
            installed_evejs_version,
        )
        from .ui.mod_start_compatibility import ModCompatibilityConsent

        def selection_matches() -> bool:
            return self._mod_start_selection_matches(
                evejs_root, backend, docker_target_identity,
            ) and (
                expected_observed_target is None
                or expected_observed_target == self._current_observed_docker_target_identity()
            )

        if not selection_matches():
            self._show_mod_compatibility_message(
                error_title,
                "The selected EveJS root or backend changed before the "
                "compatibility choice. Startup was cancelled.",
            )
            return "cancelled", None

        installed_version = installed_evejs_version(evejs_root)
        from .core.mod_preload_review import active_reviews
        reviews = list(active_reviews(mods, backend,
            selected_lu=self._cfg.get("installation_kind") == "living_universe"))
        restrictions = [r.describe(backend == DOCKER_BACKEND) for r in reviews if r.restriction]
        if restrictions and not verification_only:
            self._show_mod_compatibility_message(error_title, "\n".join(restrictions))
            return "cancelled", None
        conflicts = [r for r in reviews if r.conflicts]
        if conflicts and backend == NATIVE_BACKEND:
            self._show_mod_compatibility_message(error_title, "\n".join(r.describe() for r in conflicts))
            return "cancelled", None
        if conflicts and backend == DOCKER_BACKEND and not verification_only:
            # An OK-only warning goes to Lyra and returns immediately. Local
            # version approvals cannot acknowledge a new project conflict.
            from .i18n import translate_ui_phrase as translate_review
            from .ui.mod_start_compatibility import modset_fingerprint
            reviewed = modset_fingerprint(mods)
            detail = "\n".join(r.describe(True) for r in conflicts)
            answer = QMessageBox.warning(
                self, translate_review("Docker preload check"),
                detail + "\n\n" + translate_review('Continue with startup checks this time? This choice does not confirm that the mods work.'),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes or not selection_matches():
                return "cancelled", None
            current = MainWindow._applicable_runtime_mods(evejs_root, backend=backend)
            if (installed_evejs_version(evejs_root) != installed_version or
                    modset_fingerprint(current) != reviewed or
                    [r for r in active_reviews(current, backend) if r.conflicts] != conflicts):
                self._show_mod_compatibility_message(
                    error_title, translate_review("Mod selection changed before Docker startup. Refresh Mods."))
                return "cancelled", None
        compatibility = assess_active_runtime_mods(mods, installed_version)
        unknown = tuple(
            item for item in compatibility
            if item.status is EvejsModCompatibilityStatus.UNKNOWN_INSTALLED_VERSION
        )
        unsupported = tuple(
            item for item in compatibility
            if item.status is EvejsModCompatibilityStatus.UNSUPPORTED
        )
        if not unsupported and not unknown:
            return "ready", None

        from .core.mod_compatibility_approvals import LocalCompatibilityApprovals, payload_fingerprint
        from .core.mod_runtime_state import mod_state_key
        approval_store = LocalCompatibilityApprovals(evejs_root)
        affected = compatibility_affected_mods(mods, compatibility)
        approved_payloads = {mod_state_key(mod): approval_store.matching_fingerprint(mod, backend, installed_version) for mod in affected}
        approved_payloads = {key: value for key, value in approved_payloads.items() if value is not None}
        unresolved = tuple(mod for mod in affected if mod_state_key(mod) not in approved_payloads)
        if not unresolved:
            return "ready", ModCompatibilityConsent.capture(
                evejs_root, backend, installed_version, mods, compatibility, local_payloads=approved_payloads.items(),
            )
        approval_payloads = {}
        for mod in unresolved:
            try:
                approval_payloads[mod_state_key(mod)] = payload_fingerprint(mod)
            except (OSError, ValueError, RuntimeError):
                pass  # Run once stays available; this package cannot be remembered.

        consent = ModCompatibilityConsent.capture(
            evejs_root,
            backend,
            installed_version,
            mods,
            compatibility,
            local_payloads={**approved_payloads, **approval_payloads}.items(),
        )
        while unresolved:
            # Keep every checkbox bound to its captured physical package, not
            # an ID/version signature that another package could also declare.
            review_keys = tuple(mod_state_key(mod) for mod in unresolved)
            if len(set(review_keys)) != len(review_keys):
                self._show_mod_compatibility_message(error_title, "The reviewed mod identities are ambiguous. Retry startup.")
                return "cancelled", None
            decision = self._choose_mod_start_compatibility(
                assess_active_runtime_mods(unresolved, installed_version),
                installed_version,
                docker_mode=(backend in {"docker", DOCKER_BACKEND}),
                mod_keys=review_keys,
            )
            # Old one-start enum choices remain usable; a bare REMEMBER carries
            # no explicit selection and must never grant blanket approval.
            choice = decision.choice if isinstance(decision, ModStartCompatibilityDecision) else decision
            if not selection_matches():
                self._show_mod_compatibility_message(
                    error_title,
                    "The selected EveJS root or backend changed while the "
                    "compatibility choice was open. No mod files or processes were changed.",
                )
                return "cancelled", None
            try:
                current_mods = self._applicable_runtime_mods(evejs_root, backend=backend)
                current_version = installed_evejs_version(evejs_root)
            except (ModManagerError, ModRuntimeStateError, OSError, TypeError, ValueError) as exc:
                self._show_mod_compatibility_message(
                    error_title,
                    "The mod set changed while the compatibility choice was open. "
                    "No mod files or processes were changed.\n\n" + str(exc),
                )
                return "cancelled", None
            if not consent.matches(evejs_root, backend, current_version, current_mods):
                self._show_mod_compatibility_message(
                    error_title,
                    "The mod set or EveJS version changed while the compatibility "
                    "choice was open. Retry startup to review the current state.",
                )
                return "cancelled", None
            if choice is ModStartCompatibilityChoice.CANCEL:
                return "cancelled", None
            if choice is ModStartCompatibilityChoice.RUN_ANYWAY:
                return "ready", consent
            if choice is ModStartCompatibilityChoice.REMEMBER:
                selected = decision.selected_mod_keys if isinstance(decision, ModStartCompatibilityDecision) else ()
                if (type(selected) is not tuple or not selected
                        or any(type(key) is not str for key in selected)
                        or len(set(selected)) != len(selected)
                        or not set(selected) <= set(review_keys)):
                    self._show_mod_compatibility_message(error_title, "Choose at least one reviewed mod to remember. Startup was cancelled.")
                    return "cancelled", None
                selected_keys = set(selected)
                if not selected_keys <= approval_payloads.keys():
                    self._show_mod_compatibility_message(error_title, "The selected mod files could not be verified for local approval.")
                    return "cancelled", None
                selected_mods = tuple(mod for mod in current_mods if mod_state_key(mod) in selected_keys)
                try:
                    approval_store.remember(
                        selected_mods, backend, installed_version,
                        {key: approval_payloads[key] for key in selected},
                        lease=getattr(self, "_mod_lifecycle_lease", None),
                    )
                except (OSError, ValueError, RuntimeError) as exc:
                    self._show_mod_compatibility_message(error_title, str(exc))
                    return "cancelled", None
                unresolved = tuple(mod for mod in unresolved if mod_state_key(mod) not in selected_keys)
                if not unresolved:
                    return "ready", consent
                continue
            if choice is ModStartCompatibilityChoice.DISABLE_AFFECTED:
                remaining = set(review_keys)
                affected = tuple(mod for mod in current_mods if mod_state_key(mod) in remaining)
                queued = self._queue_compatibility_mod_disable(
                    evejs_root, backend, affected,
                    continuation=continuation, error_title=error_title,
                    docker_target_identity=docker_target_identity,
                    expected_observed_target=expected_observed_target,
                )
                return ("queued" if queued else "cancelled"), None
            return "cancelled", None
        return "cancelled", None

    @staticmethod
    def _applicable_runtime_mods(
        evejs_root: str,
        *,
        backend: str,
    ) -> tuple[Mod, ...]:
        """Freeze applicable server mods without blocking on unrelated packages."""

        from .core.local_mod_packages import LocalModPackages
        discovered = tuple(LocalModPackages(evejs_root).sort_mods_for_runtime(scan_mods(evejs_root)))
        support_name = "docker" if backend == DOCKER_BACKEND else "native"
        from .core.mod_relationships import plan_mod_order
        order_plan = plan_mod_order(discovered, backend=support_name)
        discovered = order_plan.mods
        server_kinds = {ActivationKind.LOADER_RENAME, ActivationKind.JSON_BOOLEAN}
        if backend == DOCKER_BACKEND:
            server_kinds.add(ActivationKind.PACKAGE)
        invalid = tuple(mod for mod in discovered if not mod.valid and mod.active
                        and mod.activation_kind in server_kinds and support_name in mod.supported_backends)
        if invalid:
            names = ", ".join(sorted({mod.name for mod in invalid}))
            raise ModRuntimeStateError(
                "Installed mod metadata is invalid"
                + (f": {names}." if names else ".")
            )
        applicable = tuple(
            mod for mod in discovered if mod.supports_backend(support_name)
            and mod.activation_kind in server_kinds
        )
        if backend == DOCKER_BACKEND:
            applicable = tuple(
                mod
                for mod in applicable
                if mod.activation_kind is ActivationKind.LOADER_RENAME or (
                    mod.api_descriptor is not None and mod.api_descriptor.docker is not None
                    and mod.api_descriptor.docker.image is not None)
            )
        try:
            order_plan.require_valid(applicable)
        except ValueError as exc:
            raise ModRuntimeStateError(str(exc)) from exc
        return applicable

    def _publish_mod_runtime_snapshot(
        self,
        snapshot: ModRuntimeSnapshot | None,
    ) -> None:
        """Publish current evidence without letting an optional page leak a lease."""

        self._current_mod_runtime_snapshot = snapshot
        home = self.__dict__.get("_home_page")
        if home is not None:
            home.set_server_mode(self._effective_server_mode_label())
        if snapshot is None:
            self._attested_docker_target_identity = None
            self._attested_docker_container_id = None
        setter = getattr(
            self.__dict__.get("_mods_page"),
            "set_mod_runtime_snapshot",
            None,
        )
        if not callable(setter):
            return
        try:
            setter(snapshot)
        except Exception:
            log.exception("Could not publish the current mod runtime snapshot")

    @staticmethod
    def _mark_matching_mod_activations_failed(
        evejs_root: str,
        mods: tuple[Mod, ...],
        error_code: str,
    ) -> None:
        """Fail only current prepared/pending operations without masking cause."""

        try:
            state = read_mod_activation_state(evejs_root)
        except ModActivationStateError:
            log.exception("Could not read the mod activation journal after failure")
            return
        for mod in mods:
            intent = state.for_mod(mod_state_key(mod))
            if (
                intent is None
                or intent.phase
                not in {ActivationPhase.PREPARED, ActivationPhase.PENDING_RESTART}
                or intent.desired is not mod.active
            ):
                continue
            try:
                fail_mod_activation(mod, intent.desired, error_code)
            except ModActivationStateError:
                log.exception(
                    "Could not mark activation failure for mod %s",
                    mod.id,
                )

    def _build_native_mod_runtime_plan(
        self,
        evejs_root: str,
        mode: str,
    ) -> tuple[ModRuntimePlan, tuple[Mod, ...]]:
        """Freeze the exact Native mod contracts consumed by one Game start."""

        mods = self._applicable_runtime_mods(
            evejs_root,
            backend=NATIVE_BACKEND,
        )
        from .core.mod_preload_review import require_native
        require_native(mods)
        selected = active_loader_names(mods)
        mode = "modded" if selected else "vanilla"
        plan = build_mod_runtime_plan(
            evejs_root,
            mods,
            backend=NATIVE_BACKEND,
            mode=mode,
            runtime_identity=f"native:{secrets.token_hex(32)}",
            selected_loader_ids=selected,
        )
        validate_mod_runtime_plan(plan, backend=NATIVE_BACKEND)
        return plan, mods

    def _verify_native_mod_runtime(
        self,
        plan: ModRuntimePlan,
        process: object,
        compatibility_consent: ModCompatibilityConsent | None = None,
    ) -> ModRuntimeSnapshot:
        """Attest one ready Native process and commit evidence under its lease."""

        pid = getattr(process, "pid", None)
        if type(pid) is not int or pid < 1:
            raise ModRuntimeStateError(
                "The launched Game process has no valid runtime identity."
            )
        receipt = getattr(process, "mod_runtime_receipt", None)
        if (
            receipt is None
            or getattr(receipt, "plan_sha256", None) != plan.plan_sha256
            or getattr(receipt, "runtime_identity", None) != plan.runtime_identity
        ):
            raise ModRuntimeStateError(
                "The launched Game command is not bound to its mod runtime plan."
            )

        integrated = any(
            entry.activation_kind is ActivationKind.JSON_BOOLEAN
            for entry in plan.mods
        )
        deadline = time.monotonic() + _NATIVE_MOD_ATTESTATION_TIMEOUT_SEC
        last_protocol_error: ModStatusProtocolError | None = None
        current_mods: tuple[Mod, ...] = ()
        try:
            while True:
                if getattr(process, "poll")() is not None:
                    raise ModRuntimeStateError(
                        "Game exited before mod runtime verification completed."
                    )
                current_mods = self._applicable_runtime_mods(
                    str(plan.root),
                    backend=NATIVE_BACKEND,
                )
                if compatibility_consent is not None:
                    from .core.mod_evejs_compatibility import installed_evejs_version

                    if not compatibility_consent.matches(
                        plan.root,
                        NATIVE_BACKEND,
                        installed_evejs_version(plan.root),
                        current_mods,
                    ):
                        raise ModRuntimeStateError(
                            "The mod set or EveJS version changed after the "
                            "one-start compatibility choice."
                        )
                try:
                    stdout = (
                        read_server_console_bytes(
                            get_native_mod_status_log(plan.root)
                        )
                        if integrated
                        else b""
                    )
                except ModStatusProtocolError as exc:
                    # An unreadable optional status log is missing evidence,
                    # not a reason to stop an otherwise healthy Game process.
                    last_protocol_error = exc
                    stdout = b""
                snapshot = build_native_mod_runtime_snapshot(
                    plan, current_mods, stdout, pid=pid, strict_status=False,
                )
                if any(entry.diagnostic == "status-marker-missing" for entry in snapshot.mods) and time.monotonic() < deadline:
                    time.sleep(_NATIVE_MOD_ATTESTATION_POLL_SEC)
                    continue
                if getattr(process, "poll")() is not None:
                    raise ModRuntimeStateError(
                        "Game exited while mod runtime evidence was being committed."
                    )
                write_mod_runtime_snapshot(snapshot)
                clear_confirmed_mod_activations(
                    plan.root,
                    snapshot,
                    current_mods,
                )
                return snapshot
        except Exception:
            if not current_mods:
                try:
                    current_mods = self._applicable_runtime_mods(
                        str(plan.root),
                        backend=NATIVE_BACKEND,
                    )
                except ModRuntimeStateError:
                    current_mods = ()
            self._mark_matching_mod_activations_failed(
                str(plan.root),
                current_mods,
                "runtime-verification-failed",
            )
            if last_protocol_error is not None:
                log.warning(
                    "Native mod status protocol did not verify PID %s: %s",
                    pid,
                    last_protocol_error,
                )
            raise

    @staticmethod
    def _snapshot_matches_native_plan(
        snapshot: object,
        plan: ModRuntimePlan,
        process: object | None,
    ) -> bool:
        """Validate the worker result again at the GUI ownership boundary."""

        if not isinstance(snapshot, ModRuntimeSnapshot) or process is None:
            return False
        try:
            validate_mod_runtime_plan(plan, backend=NATIVE_BACKEND)
            return (
                getattr(process, "poll")() is None
                and snapshot.root.resolve(strict=True) == plan.root
                and snapshot.backend == NATIVE_BACKEND
                and snapshot.mode == plan.mode
                and snapshot.runtime_identity == plan.runtime_identity
                and snapshot.plan_sha256 == plan.plan_sha256
                and snapshot.pid == getattr(process, "pid", None)
                and snapshot.selected_loader_ids == plan.selected_loader_ids
            )
        except (OSError, ModRuntimeStateError, TypeError, ValueError):
            return False

    def _publish_cached_runtime(self) -> None:
        """Render already-known service state without doing GUI-thread socket I/O."""
        if self._docker_mode():
            snapshot = self._docker_cached_snapshot()
            self._runtime_snapshot = snapshot
            self._apply_runtime_snapshot(snapshot)
            return
        snapshot = self._build_runtime_snapshot()
        self._runtime_snapshot = snapshot
        self._apply_runtime_snapshot(snapshot)
        monitor = getattr(self, "_service_monitor", None)
        if isinstance(monitor, ServiceMonitor):
            monitor.set_owned_processes(
                getattr(self._server_proc, "pid", None),
                getattr(self._market_proc, "pid", None),
            )
        if monitor is not None:
            self._service_probe_requested.emit()

    def _docker_unknown_snapshot(self) -> RuntimeSnapshot:
        """Return a clean Docker bootstrap without prior target identity."""
        return RuntimeSnapshot(
            ServiceState.UNKNOWN,
            ServiceState.UNKNOWN,
            self._tracker.running_count,
            backend=RuntimeBackend.DOCKER_COMPOSE,
            docker_control_policy=DockerControlPolicy(
                self._cfg.get("docker_control_policy", "connect_only")
            ),
            settings_identity=self._docker_monitor_settings_identity(),
            monitor_generation=getattr(self, "_monitor_generation", 0),
        )

    def _docker_cached_snapshot(self) -> RuntimeSnapshot:
        """Return Docker state cached for the current observer target."""
        snapshot = self._runtime_snapshot
        if snapshot.backend is not RuntimeBackend.DOCKER_COMPOSE:
            return self._docker_unknown_snapshot()
        return replace(
            snapshot,
            running_clients=self._tracker.running_count,
            docker_control_policy=DockerControlPolicy(
                self._cfg.get("docker_control_policy", "connect_only")
            ),
        )

    @pyqtSlot(object)
    def _begin_docker_preflight(self, request: object) -> None:
        """Own one read-only setup worker until result delivery and teardown."""
        if not isinstance(request, DockerPreflightRequest):
            return
        if not self._update_allows_mutation():
            self._settings_page.reject_docker_preflight_request(
                request, "Wait for the launcher update to finish before changing the runtime.",
            )
            return
        if self._docker_preflight_thread is not None:
            self._settings_page.reject_docker_preflight_request(
                request,
                "Another Docker setup check is still finishing. Try again in a moment.",
            )
            return

        factory = getattr(self, "_docker_preflight_worker_factory", None)
        worker = (
            factory(request)
            if callable(factory)
            else DockerPreflightWorker(request)
        )
        thread = QThread(self)
        move_worker_to_thread(worker, thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._on_docker_preflight_completed)
        thread.finished.connect(
            self._on_docker_preflight_thread_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        self._docker_preflight_thread = thread
        self._docker_preflight_worker = worker
        self._docker_preflight_result_received = False
        self._docker_preflight_thread_finished = False
        try:
            thread.start()
        except Exception:
            if self._docker_preflight_thread is thread:
                self._docker_preflight_thread = None
                self._docker_preflight_worker = None
                self._docker_preflight_result_received = False
                self._docker_preflight_thread_finished = False
            thread.deleteLater()
            raise

    @pyqtSlot(object)
    def _on_docker_preflight_completed(self, result: object) -> None:
        self._settings_page.apply_docker_preflight_result(result)
        self._docker_preflight_result_received = True
        self._finish_docker_preflight_if_complete()

    @pyqtSlot()
    def _on_docker_preflight_thread_finished(self) -> None:
        self._docker_preflight_thread_finished = True
        self._finish_docker_preflight_if_complete()

    def _finish_docker_preflight_if_complete(self) -> None:
        if not (
            self._docker_preflight_result_received
            and self._docker_preflight_thread_finished
        ):
            return
        thread = self._docker_preflight_thread
        self._docker_preflight_thread = None
        self._docker_preflight_worker = None
        self._docker_preflight_result_received = False
        self._docker_preflight_thread_finished = False
        if thread is not None:
            thread.deleteLater()
        if self._close_in_progress:
            QTimer.singleShot(0, self._resume_requested_close)

    def _begin_lifecycle_worker(
        self,
        worker: QObject,
        completed_handler: Callable[[object], None],
    ) -> None:
        """Move a fresh one-shot worker to its own thread and retain it safely."""
        from .core.application_operations import update_active
        if update_active(self):
            raise RuntimeError("Wait for the launcher update to finish before changing the runtime.")
        thread = QThread(self)
        move_worker_to_thread(worker, thread)
        thread.started.connect(worker.run)  # type: ignore[attr-defined]
        worker.completed.connect(completed_handler)  # type: ignore[attr-defined]
        if not hasattr(worker, "cleanup"):
            worker.completed.connect(thread.quit)  # type: ignore[attr-defined]
            thread.finished.connect(worker.deleteLater)
        thread.finished.connect(
            self._on_lifecycle_thread_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        self._lifecycle_thread = thread
        self._lifecycle_worker = worker
        self._lifecycle_result_received = False
        self._lifecycle_thread_finished = False
        for page_name in ("_mods_page", "_settings_page"):
            set_lifecycle_busy = getattr(
                getattr(self, page_name, None),
                "set_lifecycle_busy",
                None,
            )
            if callable(set_lifecycle_busy):
                set_lifecycle_busy(True)
        try:
            thread.start()
        except Exception:
            if self._lifecycle_thread is thread:
                self._lifecycle_thread = None
                self._lifecycle_worker = None
                self._lifecycle_result_received = False
                self._lifecycle_thread_finished = False
                for page_name in ("_mods_page", "_settings_page"):
                    set_lifecycle_busy = getattr(
                        getattr(self, page_name, None),
                        "set_lifecycle_busy",
                        None,
                    )
                    if callable(set_lifecycle_busy):
                        set_lifecycle_busy(False)
            thread.deleteLater()
            raise

    @pyqtSlot()
    def _on_lifecycle_thread_finished(self) -> None:
        """Record worker shutdown in the GUI thread before running continuations."""
        if getattr(self, "_lifecycle_thread", None) is None:
            return
        self._lifecycle_thread_finished = True
        self._finish_lifecycle_if_complete()
        worker = getattr(self, "_lifecycle_worker", None)
        if (
            isinstance(worker, (ManagedModRemovalWorker, DLSS5UninstallWorker))
            and not getattr(self, "_lifecycle_result_received", False)
        ):
            # Let an already-queued completed signal win first. If the worker
            # died without it, synthesize one terminal failure next event turn
            # so the shared lifecycle slot and UI cannot remain wedged forever.
            QTimer.singleShot(
                0,
                lambda expected_worker=worker: self._recover_missing_mod_removal_result(
                    expected_worker
                ),
            )

    def _recover_missing_mod_removal_result(
        self,
        expected_worker: ManagedModRemovalWorker | DLSS5UninstallWorker,
    ) -> None:
        if (
            getattr(self, "_lifecycle_worker", None) is not expected_worker
            or not getattr(self, "_lifecycle_thread_finished", False)
            or getattr(self, "_lifecycle_result_received", False)
        ):
            return
        if isinstance(expected_worker, DLSS5UninstallWorker):
            self._on_dlss5_uninstall_completed(DLSS5UninstallResult(
                request=expected_worker.request, success=False,
                message="The DLSS5 worker exited without a terminal result. "
                        "Uninstall state is unverified; inspect retained rollback state before retrying.",
            ))
            return
        self._on_managed_mod_removal_completed(
            ManagedModRemovalResult(
                request=expected_worker.request,
                success=False,
                message=(
                    "The background removal worker exited without a terminal "
                    "result. Removal state is unverified; refresh Mods and "
                    "inspect the uninstall log before retrying."
                ),
            )
        )

    def _finish_lifecycle_if_complete(self) -> None:
        """Run the continuation only after result handling and thread teardown."""
        if getattr(self, "_mod_result_presenting", False):
            return
        if not getattr(self, "_lifecycle_result_received", False):
            return
        if not getattr(self, "_lifecycle_thread_finished", False):
            return
        thread = self._lifecycle_thread
        self._lifecycle_thread = None
        self._lifecycle_worker = None
        self._lifecycle_result_received = False
        self._lifecycle_thread_finished = False
        callback = getattr(self, "_lifecycle_after_thread_callback", None)
        self._lifecycle_after_thread_callback = None
        if thread is not None:
            thread.deleteLater()
        if getattr(self, "_release_mod_lease_after_lifecycle", False):
            # ServiceStartWorker has reported readiness/failure and its QThread
            # is now gone.  Runtime mod verification in the result handler has
            # therefore completed while this lease was still held.
            self._release_mod_lifecycle_lease()
        if callback is not None:
            try:
                callback()
            except Exception:
                # Mod restart and attestation correction both leave an
                # unbound lease between workers.  Do not strand it if the
                # continuation fails before the next lifecycle can own it.
                self._release_unbound_mod_lifecycle_lease()
                raise
        if not self._lifecycle_active():
            MainWindow._resume_lu_docker_roster(self)
            for page_name in ("_mods_page", "_settings_page"):
                set_lifecycle_busy = getattr(
                    getattr(self, page_name, None),
                    "set_lifecycle_busy",
                    None,
                )
                if callable(set_lifecycle_busy):
                    set_lifecycle_busy(False)
            current_runtime = getattr(self, "_runtime_snapshot", None)
            if self._docker_mode() and isinstance(current_runtime, RuntimeSnapshot):
                # Fan-out while the slot was owned deliberately kept client
                # launch disabled. Refresh once the final lifecycle actually
                # releases; identical later monitor polls may be deduplicated.
                apply_runtime_snapshot = self.__dict__.get(
                    "_apply_runtime_snapshot"
                )
                if (
                    not callable(apply_runtime_snapshot)
                    and getattr(self, "_status_bar", None) is not None
                ):
                    apply_runtime_snapshot = self._apply_runtime_snapshot
                if callable(apply_runtime_snapshot):
                    apply_runtime_snapshot(current_runtime)
        if (
            getattr(self, "_docker_close_pending", False)
            and getattr(self, "_docker_close_stop_started", False)
        ):
            if getattr(self, "_docker_close_stop_succeeded", False):
                QTimer.singleShot(0, self._resume_requested_close)
        elif getattr(self, "_close_in_progress", False) and self._docker_mode():
            QTimer.singleShot(0, self._resume_requested_close)

    def _create_installation_bar(self):
        from .ui.installation_coordinator import InstallationBar
        return InstallationBar(self)

    def _native_start_message(self, error):
        return "The service startup worker could not be started."

    def _native_service_start_options(self):
        return {}

    def _native_market_preflight(self, root):
        return inspect_native_market_database(root)

    def _stack_requires_market(self):
        return False

    def _start_service_sequence(
        self,
        *,
        start_market: bool,
        start_game: bool,
        mode: str | None,
        on_ready: Callable[[], None] | None,
        error_title: str,
        voice_event: VoiceEvent | None = None,
        mod_compatibility_consent: ModCompatibilityConsent | None = None,
    ) -> bool:
        """Start requested services in a worker, waiting Market → Game readiness."""
        if message := MainWindow._save_recovery_warning(self):
            self._release_unbound_mod_lifecycle_lease()
            QMessageBox.warning(self, "Saves", message)
            return False
        if not self._check_playthrough_recovery():
            self._release_unbound_mod_lifecycle_lease()
            return False
        if self._docker_mode():
            self._release_unbound_mod_lifecycle_lease()
            self._docker_unavailable(self._docker_control_reason())
            return False
        if self._lifecycle_active():
            log.info("Ignored service start while another lifecycle operation is active")
            return False
        if not start_market and not start_game:
            self._release_unbound_mod_lifecycle_lease()
            log.info("Ignored empty service-start request")
            return False
        evejs_root = str(self._cfg.get("evejs_root", ""))
        if not evejs_root:
            self._release_unbound_mod_lifecycle_lease()
            return False

        preparation = None
        if start_game:
            if not self._acquire_game_mod_lifecycle_lease(
                evejs_root,
                error_title=error_title,
            ):
                self._release_unbound_mod_lifecycle_lease()
                return False
            try:
                if mode not in {"vanilla", "modded"}:
                    raise ModRuntimeStateError(
                        "Game start requires an exact vanilla or modded mode."
                    )
                mod_plan, planned_mods = self._build_native_mod_runtime_plan(
                    evejs_root,
                    mode,
                )
                preparation = capture_native_mod_preparation(evejs_root, mods=planned_mods)
                mode = mod_plan.mode
                if mod_compatibility_consent is not None:
                    from .core.mod_evejs_compatibility import installed_evejs_version

                    if not mod_compatibility_consent.matches(
                        evejs_root,
                        NATIVE_BACKEND,
                        installed_evejs_version(evejs_root),
                        planned_mods,
                    ):
                        raise ModRuntimeStateError(
                            "The mod set or EveJS version changed after the "
                            "one-start compatibility choice. Retry Game startup "
                            "to review the current mods."
                        )
                else:
                    outcome, mod_compatibility_consent = (
                        self._prepare_mod_start_compatibility(
                            evejs_root,
                            NATIVE_BACKEND,
                            planned_mods,
                            continuation=lambda: self._start_service_sequence(
                                start_market=start_market,
                                start_game=start_game,
                                mode=mode,
                                on_ready=on_ready,
                                error_title=error_title,
                                voice_event=voice_event,
                            ),
                            error_title=error_title,
                        )
                    )
                    if outcome == "queued":
                        return True
                    if outcome != "ready":
                        self._release_mod_lifecycle_lease()
                        return False
            except (ModManagerError, ModRuntimeStateError, OSError, TypeError, ValueError) as exc:
                self._native_mod_runtime_plan = None
                self._release_mod_lifecycle_lease()
                self._server_error = str(exc)
                log.exception("Native Game mod plan could not be frozen")
                QMessageBox.critical(
                    self,
                    error_title,
                    "The installed mod state could not be validated before Game "
                    "startup. No Game process was started.\n\n"
                    + str(exc),
                )
                return False
            self._native_mod_runtime_plan = mod_plan
            self._publish_mod_runtime_snapshot(None)
        else:
            # Market also needs preparation before it maps native mod files.
            # Roots without an opted-in mod keep their existing Market path.
            self._release_unbound_mod_lifecycle_lease()
            try:
                preparation = capture_native_mod_preparation(evejs_root)
                if preparation is not None:
                    if not self._acquire_game_mod_lifecycle_lease(evejs_root, error_title=error_title):
                        return False
                    captured = capture_native_mod_preparation(evejs_root)
                    if captured is None or captured.signature != preparation.signature:
                        raise RuntimeError("Server mod preparation changed before startup. Retry.")
                    preparation = captured
            except (OSError, TypeError, ValueError, RuntimeError) as exc:
                self._release_unbound_mod_lifecycle_lease()
                self._market_error = str(exc)
                QMessageBox.critical(self, error_title, str(exc))
                return False

        # A process retained for the last failure is not part of this attempt.
        if start_market:
            if self._market_proc is not None and self._market_proc.poll() is not None:
                self._market_proc = None
            self._market_intent = ServiceState.STARTING
            self._market_error = None
        if start_game:
            if self._server_proc is not None and self._server_proc.poll() is not None:
                self._server_proc = None
            self._server_intent = ServiceState.STARTING
            self._server_error = None
        game_reachable, market_reachable = getattr(self, "_service_reachability", (False, False))
        self._service_reachability = (
            game_reachable and not start_game,
            market_reachable and not start_market,
        )
        self._lifecycle_start_scope = (start_market, start_game)
        start_token = object()
        self._lifecycle_start_token = start_token
        self._startup_started_ns = time.monotonic_ns()
        self._startup_delayed = False
        self._startup_cancelling = False
        if start_game or preparation is not None:
            self._mod_lifecycle_lease_token = start_token
            self._mod_lifecycle_handoff = None
            self._release_mod_lease_after_lifecycle = True
        self._lifecycle_start_voice_event = voice_event
        self._lifecycle_ready_callback = on_ready
        self._lifecycle_error_title = error_title
        try:
            if start_game:
                plan = self._native_mod_runtime_plan
                assert plan is not None

                def start_planned_game(
                    root: str,
                    *,
                    mode: str,
                    frozen_plan: ModRuntimePlan = plan,
                    consent: ModCompatibilityConsent | None = mod_compatibility_consent,
                ) -> object:
                    if consent is not None:
                        from .core.mod_evejs_compatibility import installed_evejs_version

                        current_mods = self._applicable_runtime_mods(
                            root,
                            backend=NATIVE_BACKEND,
                        )
                        if not consent.matches(
                            root,
                            NATIVE_BACKEND,
                            installed_evejs_version(root),
                            current_mods,
                        ):
                            raise ModRuntimeStateError(
                                "The mod set or EveJS version changed after the "
                                "one-start compatibility choice. Game was not started."
                            )
                    from .core.mod_preload_review import require_native
                    require_native(self._applicable_runtime_mods(root, backend=NATIVE_BACKEND))
                    return start_game_server(
                        root,
                        mode,
                        mod_runtime_plan=frozen_plan,
                    )

                def validate_planned_game(
                    process: object,
                    frozen_plan: ModRuntimePlan = plan,
                    consent: ModCompatibilityConsent | None = mod_compatibility_consent,
                ) -> ModRuntimeSnapshot:
                    if consent is None:
                        return self._verify_native_mod_runtime(
                            frozen_plan,
                            process,
                        )
                    return self._verify_native_mod_runtime(
                        frozen_plan,
                        process,
                        consent,
                    )
            else:
                start_planned_game = start_game_server
                validate_planned_game = None
            worker = ServiceStartWorker(
                evejs_root,
                mode=mode,
                start_market=start_market,
                start_game=start_game,
                game_port=self._native_game_port(),
                continue_game_after_market_failure=start_market and start_game and not self._stack_requires_market(),
                start_market_fn=start_market_server,
                market_preflight_fn=self._native_market_preflight,
                start_game_fn=start_planned_game,
                game_runtime_validator=validate_planned_game,
                prepare_server_fn=(lambda _root, prepared=preparation: prepared.run_locked()) if preparation is not None else None,
                **{
                    "market_readiness_timeout_sec": MARKET_READINESS_TIMEOUT_SEC,
                    **self._native_service_start_options(),
                },
            )
            worker.phase_changed.connect(
                lambda _role, phase, token=start_token: self._on_native_startup_phase(token, phase)
            )
            log.info(
                "Starting Native services: market=%s game=%s mode=%s",
                start_market,
                start_game,
                mode or "none",
            )
            self._begin_lifecycle_worker(
                worker,
                lambda result, token=start_token: self._on_service_start_completed_for_token(
                    result,
                    token,
                ),
            )
        except Exception as error:
            self._lifecycle_start_scope = (False, False)
            self._lifecycle_start_token = None
            self._startup_started_ns = None
            self._lifecycle_ready_callback = None
            if start_game:
                self._server_intent = None
                self._native_mod_runtime_plan = None
            if start_game or preparation is not None:
                self._release_mod_lifecycle_lease()
            if start_market:
                self._market_intent = None
            message = self._native_start_message(error)
            log.error("Native startup failed: %s", message)
            QMessageBox.critical(self, error_title, message)
            return False
        if (start_game or preparation is not None) and not self._lifecycle_active():
            # Defensive cleanup for a worker launcher that failed to retain its
            # QThread.  Production _begin_lifecycle_worker always retains it;
            # this also keeps injected test adapters from leaking OS handles.
            self._release_mod_lifecycle_lease()
            self._native_mod_runtime_plan = None
        self._publish_cached_runtime()
        if voice_event is not None:
            self._announce_shipboard(voice_event)
        return True

    def _on_native_startup_phase(self, token: object, phase: str) -> None:
        if (phase == "cancel_waiting_for_game" and token is getattr(self, "_lifecycle_start_token", None)
                and getattr(self, "_startup_cancelling", False)):
            self._waiting_for_lu_boot = True
            return
        if (
            token is getattr(self, "_lifecycle_start_token", None)
            and phase == "still_starting"
            and not getattr(self, "_startup_cancelling", False)
        ):
            self._startup_delayed = True
            self._publish_cached_runtime()

    def _cancel_service_startup(self, role: str | None = None) -> bool:
        """Interrupt waiting while the current worker retains process ownership."""
        worker = self.__dict__.get("_lifecycle_worker")
        if (
            self.__dict__.get("_startup_started_ns") is None
            or not callable(getattr(worker, "request_start_cancellation", None))
        ):
            return False
        if role is not None and getattr(self._runtime_snapshot, role) is not ServiceState.STARTING:
            return False
        self._startup_cancelling = True
        self._waiting_for_lu_boot = False
        worker.request_start_cancellation()
        if self._docker_mode():
            snapshot = self._docker_cached_snapshot()
            self._runtime_snapshot = replace(
                snapshot,
                game=ServiceState.STOPPING if snapshot.game is ServiceState.STARTING else snapshot.game,
                market=ServiceState.STOPPING if snapshot.market is ServiceState.STARTING else snapshot.market,
                startup_can_cancel=False,
            )
            self._apply_runtime_snapshot(self._runtime_snapshot)
        else:
            start_market, start_game = self._lifecycle_start_scope
            if start_game:
                self._server_intent = ServiceState.STOPPING
            if start_market:
                self._market_intent = ServiceState.STOPPING
            self._publish_cached_runtime()
        return True

    def _start_companion_scripts_for_game(self) -> None:
        """Notify local script entries only after a verified managed Game start."""
        root = str(self._cfg.get("evejs_root", ""))
        if root and not getattr(self, "_close_in_progress", False):
            self._startup_scripts_requested.emit(root, secrets.token_hex(16))

    def _on_service_start_completed_for_token(
        self,
        result: ServiceStartResult,
        token: object,
    ) -> None:
        """Accept a Native start result only from its retained worker binding."""
        if token is not getattr(self, "_lifecycle_start_token", None):
            log.info("Ignored stale or duplicate service-start completion")
            return
        self._on_service_start_completed(result)

    @pyqtSlot(object)
    def _on_service_start_completed(self, result: ServiceStartResult) -> None:
        """Apply a worker result and continue only after all requested readiness checks."""
        start_market, start_game = getattr(
            self,
            "_lifecycle_start_scope",
            (False, False),
        )
        game_reachable, market_reachable = getattr(
            self,
            "_service_reachability",
            (False, False),
        )
        cancelled = result.cancelled or getattr(self, "_startup_cancelling", False)
        self._waiting_for_lu_boot = False
        if getattr(result, "stop_unverified", False) is True:
            # Keep the normal error path and both owned handles for a later stop.
            cancelled = False
            self._close_after_lifecycle = self._close_in_progress = False
        self._startup_started_ns = None
        self._startup_delayed = False
        self._startup_cancelling = False
        self._native_start_sample_floor_ns = time.monotonic_ns()
        if cancelled:
            stop_game = start_game and result.game_process is not None
            stop_market = start_market and result.market_process is not None
            if start_game:
                self._server_proc = result.game_process
                self._server_error = None
                self._server_intent = ServiceState.STOPPING if stop_game else None
            if start_market:
                self._market_proc = result.market_process
                self._market_error = None
                self._market_intent = ServiceState.STOPPING if stop_market else None
            self._service_reachability = (
                game_reachable and not start_game,
                market_reachable and not start_market,
            )
            self._lifecycle_start_scope = (False, False)
            self._lifecycle_start_token = None
            self._lifecycle_start_voice_event = None
            self._lifecycle_ready_callback = None
            self._native_mod_runtime_plan = None
            self._lifecycle_after_thread_callback = None
            if stop_game or stop_market:
                if stop_game or getattr(self, "_mod_lifecycle_lease", None) is not None:
                    self._retain_mod_lifecycle_lease_for_continuation()
                self._lifecycle_after_thread_callback = lambda: self._run_stop_sequence(
                    stop_game=stop_game, stop_market=stop_market,
                    on_complete=self._complete_deferred_close
                    if getattr(self, "_close_after_lifecycle", False) else None,
                )
            elif getattr(self, "_close_after_lifecycle", False):
                self._lifecycle_after_thread_callback = self._complete_deferred_close
            self._publish_cached_runtime()
            self._lifecycle_result_received = True
            self._finish_lifecycle_if_complete()
            return
        if result.game_ready and result.game_process is not None:
            code = result.game_process.poll()
            if code is not None:
                result = replace(
                    result, game_ready=False, mod_runtime_snapshot=None, mod_runtime_error=None,
                    game_error=f"Game service exited during startup (code {code}).",
                )
        if result.market_ready and result.market_process is not None:
            code = result.market_process.poll()
            if code is not None:
                result = replace(
                    result, market_ready=False, market_error=f"Market service exited during startup (code {code}).",
                )
        mod_plan = getattr(self, "_native_mod_runtime_plan", None)
        if (
            start_game
            and result.game_ready
            and result.mod_runtime_error is None
            and mod_plan is not None
            and not self._snapshot_matches_native_plan(
                result.mod_runtime_snapshot,
                mod_plan,
                result.game_process,
            )
        ):
            result = replace(
                result,
                mod_runtime_snapshot=None,
                mod_runtime_error=(
                    "Mod runtime verification failed: the worker returned "
                    "evidence for a different launch plan."
                ),
            )
        mod_attestation_failed = bool(
            start_game and result.game_ready and result.mod_runtime_error
        )

        if start_market:
            if result.market_process is not None:
                self._market_proc = result.market_process
            if result.market_preflight is not None and not result.market_preflight.available:
                market_reachable = False
                self._market_intent = None
                self._market_error = None
                log.warning("Optional Market was not started: %s", result.market_preflight.reason)
            elif result.market_ready:
                market_reachable = True
                self._market_intent = None
                self._market_error = None
            elif result.market_error:
                market_reachable = False
                self._market_intent = None
                self._market_error = result.market_error

        if start_game:
            if result.game_process is not None:
                self._server_proc = result.game_process
            if result.game_ready and not mod_attestation_failed:
                game_reachable = True
                self._server_intent = None
                self._server_error = None
            elif mod_attestation_failed:
                game_reachable = True
                self._server_intent = ServiceState.STOPPING
                self._server_error = result.mod_runtime_error
            elif result.game_error:
                game_reachable = False
                self._server_intent = None
                self._server_error = result.game_error

        self._service_reachability = (game_reachable, market_reachable)
        self._lifecycle_start_scope = (False, False)
        self._lifecycle_start_token = None
        self._native_mod_runtime_plan = None
        callback = getattr(self, "_lifecycle_ready_callback", None)
        self._lifecycle_ready_callback = None
        launching_event = getattr(self, "_lifecycle_start_voice_event", None)
        self._lifecycle_start_voice_event = None
        partial_game_ready = bool(
            start_market
            and start_game
            and result.market_error
            and result.game_ready
            and not result.game_error
            and not result.mod_runtime_error
        )
        continuation_ready = result.succeeded or partial_game_ready
        if launching_event is not None:
            self._announce_shipboard(
                service_start_result_event(
                    launching_event,
                    succeeded=result.succeeded,
                )
            )
        # A failed pair check is attached to each requested service. Report
        # that shared cause once and preserve any independent failures.
        diagnostics = list(dict.fromkeys(
            message
            for message in (
                result.market_error,
                result.game_error,
                result.mod_runtime_error,
            )
            if message
        ))
        if mod_attestation_failed:
            self._publish_mod_runtime_snapshot(None)
            self._lifecycle_after_thread_callback = None
            if self._retain_mod_lifecycle_lease_for_continuation():
                self._lifecycle_after_thread_callback = lambda: self._run_stop_sequence(
                    stop_game=True,
                    stop_market=False,
                    on_complete=None,
                    allow_force_game_kill=False,
                )
        elif continuation_ready:
            self._lifecycle_after_thread_callback = callback
        else:
            self._lifecycle_after_thread_callback = None
        if start_game and continuation_ready and result.game_ready and not mod_attestation_failed:
            self._start_companion_scripts_for_game()
        if result.succeeded:
            if isinstance(result.mod_runtime_snapshot, ModRuntimeSnapshot):
                self._publish_mod_runtime_snapshot(result.mod_runtime_snapshot)
            log.info(
                "Native service startup completed: market_ready=%s game_ready=%s",
                result.market_ready,
                result.game_ready,
            )
        elif partial_game_ready:
            if isinstance(result.mod_runtime_snapshot, ModRuntimeSnapshot):
                self._publish_mod_runtime_snapshot(result.mod_runtime_snapshot)
            log.warning(
                "Native Game started without optional Market: %s",
                " | ".join(diagnostics),
            )
            QMessageBox.warning(
                self,
                getattr(self, "_lifecycle_error_title", "Service Startup Warning"),
                "\n\n".join(diagnostics)
                + "\n\nGame is online and remains usable without the optional "
                "Market service. Use the Market Console button on Home for details.",
            )
        elif mod_attestation_failed:
            log.error(
                "Native Game mod attestation failed; corrective stop queued: %s",
                " | ".join(diagnostics),
            )
            QMessageBox.critical(
                self,
                getattr(self, "_lifecycle_error_title", "Mod Verification Failed"),
                "Game reached its endpoint, but the launcher could not prove "
                "the requested mod state. The Game server is being stopped "
                "gracefully and will not be left running in an unknown state.\n\n"
                + "\n\n".join(diagnostics),
            )
        else:
            if start_game:
                self._publish_mod_runtime_snapshot(None)
            log.error("Native service startup failed: %s", " | ".join(diagnostics),
                      extra={"launcher_dialog_shown": True})
            QMessageBox.critical(
                self,
                getattr(self, "_lifecycle_error_title", "Service Startup Failed"),
                "\n\n".join(diagnostics)
                + "\n\nUse the Game Console or Market Console button on Home for details.",
            )
        self._publish_cached_runtime()
        self._lifecycle_result_received = True
        if (
            result.market_preflight is not None
            and not result.market_preflight.available
            and launching_event is not None
        ):
            QMessageBox.information(
                self, "Optional Market Not Ready", result.market_preflight.reason,
            )
        self._finish_lifecycle_if_complete()

    def _run_stop_sequence(
        self,
        *,
        stop_game: bool,
        stop_market: bool,
        on_complete: Callable[[], None] | None,
        voice_event: VoiceEvent | None = None,
        allow_force_game_kill: bool = True,
        restart_process: object | None = None,
    ) -> bool:
        """Stop launcher-owned Game then Market processes in a worker."""
        corrective_mod_stop = (
            getattr(self, "_mod_lifecycle_handoff", None) == "start_to_stop"
        )
        if self._docker_mode():
            if corrective_mod_stop:
                self._release_unbound_mod_lifecycle_lease()
            self._docker_unavailable(self._docker_control_reason())
            return False
        if self._lifecycle_active():
            if corrective_mod_stop:
                self._release_unbound_mod_lifecycle_lease()
            log.info("Ignored service stop while another lifecycle operation is active")
            return False
        # Do not silently skip a Game exit during mod validation. Only
        # the worker can classify the captured process's final status.
        if restart_process is not None:
            if not stop_game or self._server_proc is not restart_process:
                QMessageBox.critical(
                    self,
                    "Restart Server Error",
                    "The Game process changed during restart checks. Review Home and retry.",
                )
                return False
            game_process = restart_process
        else:
            game_process = self._server_proc if stop_game and self._server_process_alive() else None
        market_process = (
            self._market_proc
            if stop_market
            and self._market_proc is not None
            and ((getattr(self._market_proc, "linux_lu_market", False) is True or isinstance(getattr(self._market_proc, "stock_market_image", None), Path))
                 or self._market_proc.poll() is None)
            else None
        )
        if game_process is None and market_process is None:
            if corrective_mod_stop:
                self._release_unbound_mod_lifecycle_lease()
            if on_complete is not None:
                on_complete()
            return True

        if corrective_mod_stop:
            self._mod_lifecycle_handoff = None
            self._release_mod_lease_after_lifecycle = True

        if game_process is not None:
            self._server_intent = ServiceState.STOPPING
            self._server_error = None
        if market_process is not None:
            self._market_intent = ServiceState.STOPPING
            self._market_error = None
        self._lifecycle_stop_scope = (
            game_process is not None,
            market_process is not None,
        )
        self._lifecycle_stop_callback = on_complete
        if voice_event is VoiceEvent.SERVER_STACK_STOPPING:
            voice_event = {
                (True, True): VoiceEvent.SERVER_STACK_STOPPING,
                (True, False): VoiceEvent.GAME_SERVER_STOPPING,
                (False, True): VoiceEvent.MARKET_SERVER_STOPPING,
            }[self._lifecycle_stop_scope]
        self._lifecycle_stop_voice_event = voice_event
        try:
            worker = ServiceStopWorker(
                game_process,
                market_process,
                allow_force_game_kill=allow_force_game_kill,
            )
            self._begin_lifecycle_worker(worker, self._on_service_stop_completed)
        except Exception:
            if corrective_mod_stop:
                self._release_unbound_mod_lifecycle_lease()
            raise
        self._publish_cached_runtime()
        if voice_event is not None:
            self._announce_shipboard(voice_event)
        return True

    @pyqtSlot(object)
    def _on_service_stop_completed(self, result: ServiceStopResult) -> None:
        """Apply background shutdown results without touching external services."""
        from .translations_installations import market_stop_detail
        market_detail = market_stop_detail(result.market_error)
        stop_game, stop_market = getattr(
            self,
            "_lifecycle_stop_scope",
            (False, False),
        )
        game_reachable, market_reachable = getattr(
            self,
            "_service_reachability",
            (False, False),
        )

        if stop_game:
            if result.game_stopped:
                self._server_proc = None
                self._server_intent = None
                self._server_error = None
                game_reachable = False
                self._publish_mod_runtime_snapshot(None)
            else:
                self._server_intent = None
                self._server_error = result.game_error
        if stop_market:
            if result.market_stopped:
                self._market_proc = None
                self._market_intent = None
                self._market_error = None
                market_reachable = False
            else:
                self._market_intent = None
                self._market_error = market_detail

        self._service_reachability = (game_reachable, market_reachable)
        self._lifecycle_stop_scope = (False, False)
        stopping_event = getattr(self, "_lifecycle_stop_voice_event", None)
        self._lifecycle_stop_voice_event = None
        callback = getattr(self, "_lifecycle_stop_callback", None)
        self._lifecycle_stop_callback = None
        if (
            getattr(self, "_mod_lifecycle_lease", None) is not None
            and getattr(self, "_mod_lifecycle_lease_token", None) is None
            and (not result.succeeded or callback is None)
        ):
            # A continuous mod restart owns an unbound lease during its stop
            # phase.  Only a successful start continuation may retain it.
            self._release_mod_lease_after_lifecycle = True
        if stopping_event is not None:
            self._announce_shipboard(
                service_stop_result_event(
                    stopping_event,
                    succeeded=result.succeeded,
                )
            )
        if result.succeeded:
            self._lifecycle_after_thread_callback = callback
        else:
            self._lifecycle_after_thread_callback = None
            self._close_after_lifecycle = False
            self._close_in_progress = False
            diagnostics = [
                message
                for message in (result.game_error, market_detail)
                if message
            ]
            QMessageBox.critical(
                self,
                "Service Shutdown Failed",
                "\n\n".join(diagnostics)
                + "\n\n" + translate_ui_phrase("Use the Game Console or Market Console button on Home for details."),
            )
            if getattr(self, "_character_creation_request", None) is not None:
                self._character_creation_request = None
                self._character_creation_restart_game = False
                self._character_creation_restart_market = False
                self._character_creation_restart_mode = None
                dialog = self._new_character_dialog
                if dialog is not None:
                    dialog.set_busy(False)
                    dialog.show_error(
                        "Character creation was cancelled because an EveJS service "
                        "could not be stopped safely. No database changes were made."
                    )
            if getattr(self, "_character_deletion_request", None) is not None:
                self._character_deletion_request = None
                self._character_deletion_restart_game = False
                self._character_deletion_restart_market = False
                self._character_deletion_restart_mode = None
                progress = self._character_deletion_progress
                self._character_deletion_progress = None
                if progress is not None:
                    progress.close()
                    progress.deleteLater()
        self._publish_cached_runtime()
        self._lifecycle_result_received = True
        self._finish_lifecycle_if_complete()

    def _save_recovery_warning(self) -> str:
        root = getattr(self, "_cfg", {}).get("evejs_root")
        if root:
            from .core.evejs_compatibility import restore_pending
            if restore_pending(Path(root)):
                return translate_ui_phrase('A save restore was interrupted. Keep Game and Market stopped. Open Saves and select Restore from File to recover the previous save.')
        return ""

    def _start_server(self) -> None:
        if message := MainWindow._save_recovery_warning(self):
            QMessageBox.warning(self, "Saves", message)
            return
        if self._docker_mode():
            if self._docker_managed():
                self._begin_docker_lifecycle(DockerLifecycleAction.START_GAME)
            else:
                self._docker_unavailable(self._docker_control_reason())
            return
        evejs_root = self._cfg.get("evejs_root", "")
        if not evejs_root:
            QMessageBox.warning(self, "Not Configured", "Set up EveJS root in Settings first.")
            return
        if self._server_process_alive() or self._native_game_running():
            log.info("Ignored duplicate game-server start while already active")
            self._update_status_bar()
            return
        resolved = self._resolve_server_start()
        if resolved is None:
            return
        mode, indicator_script = resolved
        indicator = indicator_script.name if indicator_script else "legacy fallback"
        log.info("Queueing game-server start (mode=%s, indicator=%s)", mode, indicator)
        self._start_service_sequence(
            start_market=False,
            start_game=True,
            mode=mode,
            on_ready=None,
            error_title="Game Server Error",
            voice_event=VoiceEvent.GAME_SERVER_LAUNCHING,
        )

    def _stop_server(self) -> None:
        if self._cancel_service_startup("game"):
            return
        if self._docker_mode():
            if self._docker_managed():
                self._begin_docker_lifecycle(DockerLifecycleAction.STOP_GAME)
            else:
                self._docker_unavailable(self._docker_control_reason())
            return
        proc = self._server_proc
        if proc is None or proc.poll() is not None:
            if self._native_game_running():
                QMessageBox.information(
                    self,
                    "Game Server",
                    "The game server was started outside this launcher.\n\n"
                    "Stop it from its original console, then restart it through "
                    "this launcher if you want the launcher to manage it.",
                )
                return
            self._server_intent = None
            self._service_reachability = (False, self._service_reachability[1])
            self._update_status_bar()
            return

        self._run_stop_sequence(
            stop_game=True,
            stop_market=False,
            on_complete=None,
            voice_event=VoiceEvent.GAME_SERVER_STOPPING,
        )

    @pyqtSlot(object)
    def _on_mod_remove_requested(self, candidate: object) -> None:
        """Confirm and serialize launcher-native removal for one installed mod."""

        if not isinstance(candidate, Mod):
            log.error("Ignored invalid mod removal request: %r", candidate)
            return
        if candidate.activation_kind is ActivationKind.CLIENT_PACKAGE:
            self._on_dlss5_uninstall_requested(candidate)
            return
        if self._docker_mode():
            QMessageBox.information(
                self,
                "Mod Removal Unavailable",
                "Switch to the Native backend before removing an installed mod.",
            )
            return
        if self._lifecycle_active() or self._mod_removal_conflict_active():
            QMessageBox.information(
                self,
                "Mod Removal Busy",
                "Another server, maintenance, client-launch, or update operation is "
                "still running. Try again when it finishes.",
            )
            return

        try:
            registration = read_managed_mod_registration(candidate)
        except ModManagementError as exc:
            QMessageBox.critical(
                self,
                "Mod Removal Needs Repair",
                "The launcher could not verify this mod's removal kit. Nothing was removed.\n\n"
                + (str(exc) or "Unknown launcher registration error."),
            )
            self._mods_page.refresh_mods()
            return

        owns_game = self._server_process_alive()
        owns_market = (
            self._market_proc is not None and self._market_proc.poll() is None
        )
        external_game = not owns_game and self._native_game_running(
            fail_closed=True
        )
        external_market = not owns_market and is_server_running(
            port=int(Ports.MARKET_RPC)
        )
        if external_game or external_market:
            services = []
            if external_game:
                services.append("Game")
            if external_market:
                services.append("Market")
            service_label = " and ".join(services)
            service_noun = "servers were" if len(services) > 1 else "server was"
            service_pronoun = "them" if len(services) > 1 else "it"
            QMessageBox.warning(
                self,
                "Stop External EveJS Services",
                f"The {service_label} {service_noun} started outside this launcher.\n\n"
                f"Stop {service_pronoun} from the original console, then remove the mod from the Mods page. "
                "The launcher will not alter live files underneath a server it does not own.",
            )
            return

        from .core.mod_review_target import Review
        review = Review.capture(self, self._mods_page, registration.evejs_root)

        def unchanged(*, after_stop=False):
            if (review is None or (review.live_game, review.live_market) != (owns_game, owns_market)
                    or not review.current(self, self._mods_page, after_stop=after_stop)):
                return False
            try:
                return read_managed_mod_registration(candidate) == registration
            except (OSError, ValueError, ModManagementError):
                return False

        def changed():
            QMessageBox.warning(self, "Mod Operation", "The selected installation, service or mod changed. Refresh Mods and try again.")

        if not review or not review.current(self, self._mods_page):
            return changed()
        policy = self._ask_mod_removal_policy(registration)
        if policy is None:
            return
        if (not unchanged() or (not owns_game and self._native_game_running(fail_closed=True))
                or (not owns_market and is_server_running(port=int(Ports.MARKET_RPC)))):
            return changed()
        request = ManagedModRemovalRequest(
            registration=registration,
            policy=policy,
        )

        def remove_after_stop() -> None:
            if not unchanged(after_stop=True):
                return changed()
            self._begin_managed_mod_removal(request)

        try:
            began = self._run_stop_sequence(
                stop_game=owns_game,
                stop_market=owns_market,
                on_complete=remove_after_stop,
                allow_force_game_kill=False,
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Mod Removal Failed",
                "The server shutdown sequence could not be started. Nothing was removed.\n\n"
                + (str(exc) or "Unknown shutdown error."),
            )
            return
        if not began:
            QMessageBox.warning(
                self,
                "Mod Removal Not Started",
                "The launcher could not reserve the server lifecycle. Nothing was removed.",
            )

    def _on_dlss5_uninstall_requested(self, candidate: Mod) -> None:
        """Confirm a client-only rollback; Game and Market are not stopped."""
        if self._docker_mode():
            QMessageBox.information(self, "DLSS5 Uninstall Unavailable",
                                    "Switch to the Native backend before uninstalling DLSS5.")
            return
        if self._lifecycle_active() or self._mod_removal_conflict_active():
            QMessageBox.information(self, "DLSS5 Uninstall Busy",
                                    "Another launch, maintenance, or update operation is running.")
            return
        try:
            root = Path(str(self._cfg.get("evejs_root", "")))
            client = Path(str(self._cfg.get("client_path", "")))
            if (not root.is_absolute() or not client.is_absolute()
                    or candidate.evejs_root is None
                    or root.resolve(strict=True) != candidate.evejs_root.resolve(strict=True)
                    or not candidate.valid or candidate.id != "evejs-dlss5"
                    or candidate.manager_path is None or not candidate.manager_sha256):
                raise ValueError("The selected root or DLSS5 package changed. Refresh Mods first.")
            request = DLSS5UninstallRequest(
                evejs_root=root, client_root=client,
                package_path=candidate.path, manager_sha256=candidate.manager_sha256,
            )
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "DLSS5 Uninstall Unavailable", str(exc))
            return
        choice = QMessageBox.question(
            self, "Uninstall EveJS DLSS5?",
            "Close every client using this installation before continuing.\n\n"
            f"EveJS: {root}\nClient: {client}\n\n"
            "This restores the original client files and archives the mod folder outside "
            "automatic detection. Backups, characters, profiles, and server data are kept.\n\n"
            "Other EveJS folders sharing this client are affected too. Game and Market "
            "servers will not be stopped.\n\nUninstall now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if choice != QMessageBox.StandardButton.Yes:
            return
        # The modal dialog pumps events: recheck reservations after confirmation.
        if (Path(str(self._cfg.get("evejs_root", ""))) != root
                or Path(str(self._cfg.get("client_path", ""))) != client):
            QMessageBox.warning(self, "DLSS5 Uninstall Unavailable",
                                "The selected EveJS root or client changed. Refresh Mods and try again.")
            return
        if self._lifecycle_active() or self._mod_removal_conflict_active():
            QMessageBox.warning(self, "DLSS5 Uninstall Busy",
                                "Another operation started before uninstall could begin. Nothing was changed.")
            return
        try:
            factory = getattr(self, "_dlss5_uninstall_worker_factory", None)
            worker = factory(request) if callable(factory) else DLSS5UninstallWorker(request)
            self._begin_lifecycle_worker(worker, self._on_dlss5_uninstall_completed)
        except Exception as exc:
            QMessageBox.critical(self, "DLSS5 Uninstall Failed",
                                 "The background uninstaller could not start.\n\n" + str(exc))

    @pyqtSlot(object)
    def _on_dlss5_uninstall_completed(self, result: object) -> None:
        """Release the lifecycle only after a terminal rollback result and thread exit."""
        # QMessageBox runs a nested event loop: QThread.finished and an already
        # queued missing-result fallback can run before the dialog is dismissed.
        # Acknowledge delivery first, but keep the reservation while presenting.
        if getattr(self, "_lifecycle_result_received", False):
            return
        self._lifecycle_result_received = True
        self._mod_result_presenting = True
        try:
            self._mods_page.refresh_mods()
            if not isinstance(result, DLSS5UninstallResult):
                QMessageBox.critical(self, "DLSS5 Uninstall Failed",
                                     "The uninstaller returned an invalid result. State is unverified.")
            else:
                details = result.message
                if result.archive_path is not None:
                    details += f"\n\nRetained package: {result.archive_path}"
                if result.success:
                    QMessageBox.information(self, "DLSS5 Uninstalled", details)
                else:
                    QMessageBox.critical(self, "DLSS5 Uninstall Failed", details)
        finally:
            self._mod_result_presenting = False
            self._finish_lifecycle_if_complete()

    def _mod_removal_conflict_active(self) -> bool:
        """Return whether another operation could race removal or restore services."""
        from .core.application_operations import active_mutations
        return bool(active_mutations(self, exclude=("services",)))

    def _ask_mod_removal_policy(
        self,
        registration: ManagedModRegistration,
    ) -> ModDataPolicy | None:
        """Ask one explicit data-policy question with the safe choice selected."""

        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setWindowTitle(f"Remove {registration.display_name}")
        dialog.setText(
            f"Remove {registration.display_name} {registration.package_version} "
            "from this EveJS server?"
        )
        dialog.setInformativeText(
            "Any Game and Market servers started by this launcher will be stopped "
            "first and will stay stopped after removal.\n\n"
            "Choose what happens to this mod's local saved data. Shared EveJS or "
            "GameStore database records are not deleted."
        )
        keep_button = dialog.addButton(
            "Remove && Keep Data",
            QMessageBox.ButtonRole.AcceptRole,
        )
        quarantine_button = None
        if registration.supports_purge_state:
            quarantine_button = dialog.addButton(
                "Remove && Quarantine Local Data",
                QMessageBox.ButtonRole.DestructiveRole,
            )
        cancel_button = dialog.addButton(QMessageBox.StandardButton.Cancel)
        dialog.setDefaultButton(keep_button)
        dialog.setEscapeButton(cancel_button)
        dialog.exec()
        clicked = dialog.clickedButton()
        if clicked is keep_button:
            return ModDataPolicy.KEEP
        if quarantine_button is not None and clicked is quarantine_button:
            return ModDataPolicy.QUARANTINE
        return None

    def _begin_managed_mod_removal(
        self,
        request: ManagedModRemovalRequest,
    ) -> None:
        """Start the verified mod uninstaller without blocking the Qt event loop."""

        if self._lifecycle_active() or self._mod_removal_conflict_active():
            QMessageBox.warning(
                self,
                "Mod Removal Busy",
                "Another lifecycle, client-launch, maintenance, or update operation "
                "took ownership before removal could start. Nothing was removed.",
            )
            return
        reachable_services = []
        if self._native_game_running(fail_closed=True):
            reachable_services.append("Game")
        if is_server_running(port=int(Ports.MARKET_RPC)):
            reachable_services.append("Market")
        if reachable_services:
            service_label = " and ".join(reachable_services)
            service_noun = "servers are" if len(reachable_services) > 1 else "server is"
            QMessageBox.warning(
                self,
                "Stop External EveJS Services",
                f"The {service_label} {service_noun} reachable again. Nothing was removed.\n\n"
                "Stop the live service from its original console, then retry Remove. "
                "The launcher will not alter files underneath a running server.",
            )
            return
        factory = getattr(self, "_managed_mod_removal_worker_factory", None)
        worker = (
            factory(request)
            if callable(factory)
            else ManagedModRemovalWorker(request)
        )
        try:
            self._begin_lifecycle_worker(worker, self._on_managed_mod_removal_completed)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Mod Removal Failed",
                "The background removal worker could not start. Nothing was removed.\n\n"
                + (str(exc) or "Unknown worker error."),
            )

    @pyqtSlot(object)
    def _on_managed_mod_removal_completed(self, result: object) -> None:
        """Publish only the verified terminal result from the removal worker."""
        if getattr(self, "_lifecycle_result_received", False):
            return
        self._lifecycle_result_received = True
        self._mod_result_presenting = True
        try:
            if not isinstance(result, ManagedModRemovalResult):
                log.error("Mod removal worker returned an invalid result: %r", result)
                QMessageBox.critical(
                    self,
                    "Mod Removal Failed",
                    "The removal worker returned an invalid result. Refresh Mods before retrying.",
                )
            elif result.success:
                self._publish_mod_runtime_snapshot(None)
                self._mods_page.refresh_mods()
                details = result.message
                if result.warning:
                    details += "\n\n" + result.warning
                if result.log_path is not None:
                    details += f"\n\nLog: {result.log_path}"
                if result.warning:
                    QMessageBox.warning(self, "Mod Removed with Warning", details)
                else:
                    QMessageBox.information(self, "Mod Removed", details)
            else:
                self._mods_page.refresh_mods()
                if result.review:
                    from .widgets.legacy_mod_removal_dialog import LegacyModRemovalDialog
                    dialog = LegacyModRemovalDialog(result.review, self)
                    try:
                        dialog.exec()
                    finally:
                        dialog.deleteLater()
                    return
                details = result.message or "The registered mod uninstaller failed."
                if result.log_path is not None:
                    details += f"\n\nLog: {result.log_path}"
                QMessageBox.critical(self, "Mod Removal Failed", details)
        finally:
            self._mod_result_presenting = False
            self._finish_lifecycle_if_complete()

    def _on_mods_apply_restart(
        self,
        *,
        _confirmed: bool = False,
        _on_complete: Callable[[bool], None] | None = None,
        _expected_target_identity: str | None = None,
        _suppress_failure_dialog: bool = True,
    ) -> bool:
        """Apply the selected backend's truthful mod activation contract."""
        if not self._docker_mode():
            if self._lifecycle_active():
                QMessageBox.information(
                    self,
                    "Mod Restart Busy",
                    "Another service operation is still running. Try again when it finishes.",
                )
                return False
            self._restart_server(
                allow_force_game_kill=False,
                on_ready=None,
                continuous_mod_lifecycle=True,
                # Mode is derived again from the frozen active loader set.
            )
            return True
        if not self._docker_managed():
            self._docker_unavailable(
                "Connect-only Docker mode cannot change mod or Compose state."
            )
            return False
        if self._lifecycle_active():
            self._docker_unavailable(
                "Another service or Docker tool operation is already running."
            )
            return False

        if _expected_target_identity is not None and (
            _expected_target_identity
            != self._current_observed_docker_target_identity()
        ):
            self._show_mod_compatibility_message(
                "Docker Mods Failed",
                "The selected Docker target changed before the mod restart. "
                "No override was changed.",
            )
            return False

        if not _confirmed:
            reply = QMessageBox.question(
                self,
                "Apply Docker Mods",
                "Apply the selected mod preload chain and recreate the server "
                "container?\n\nConnected clients will be disconnected.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return False

        evejs_root = str(self._cfg.get("evejs_root", ""))
        if not evejs_root or not self._acquire_game_mod_lifecycle_lease(
            evejs_root,
            error_title="Docker Mods Failed",
        ):
            return False
        mods: tuple[Mod, ...] = ()
        compatibility_consent: ModCompatibilityConsent | None = None
        result = None
        rollback_failure = ""
        try:
            mods = self._applicable_runtime_mods(
                evejs_root,
                backend=DOCKER_BACKEND,
            )
            selected = active_loader_names(mods)
            # Reject a missing/invalid base Compose target before publishing a
            # transaction marker or changing the launcher-owned override.
            build_compose_target(self._docker_setup_draft())
            runtime_identity = f"docker:{secrets.token_hex(32)}"
            from .core.shared_mod_menu import capture_shared_menu

            menu_material = capture_shared_menu(evejs_root, selected)
            desired_override = build_docker_mod_override(evejs_root, selected,
                shared_menu_digest=None if menu_material is None else menu_material.digest)
            candidate_plan = build_mod_runtime_plan(
                evejs_root,
                mods,
                backend=DOCKER_BACKEND,
                mode="modded" if selected else "vanilla",
                runtime_identity=runtime_identity,
                selected_loader_ids=selected,
                docker_override_material=desired_override,
            )
            validate_mod_runtime_plan(candidate_plan, backend=DOCKER_BACKEND)
            outcome, compatibility_consent = self._prepare_mod_start_compatibility(
                evejs_root,
                DOCKER_BACKEND,
                mods,
                continuation=lambda: self._on_mods_apply_restart(
                    _confirmed=True,
                    _on_complete=_on_complete,
                    _expected_target_identity=_expected_target_identity,
                    _suppress_failure_dialog=_suppress_failure_dialog,
                ),
                error_title="Docker Mods Failed",
                docker_target_identity=self._docker_target_identity(),
                expected_observed_target=_expected_target_identity,
            )
            if outcome == "queued":
                return True
            if outcome != "ready":
                self._release_mod_lifecycle_lease()
                return False
            if compatibility_consent is not None:
                from .core.mod_evejs_compatibility import installed_evejs_version

                if not compatibility_consent.matches(
                    evejs_root,
                    DOCKER_BACKEND,
                    installed_evejs_version(evejs_root),
                    mods,
                ):
                    raise ModRuntimeStateError(
                        "The mod set or EveJS version changed after the "
                        "one-start compatibility choice. Retry Docker mod "
                        "application to review the current state."
                    )
            result = apply_docker_mod_override(
                evejs_root,
                selected,
                policy=DockerControlPolicy.MANAGED,
                shared_menu_material=candidate_plan.shared_menu,
            )
            from .core.runtime.docker_mod_images import prepare_image_override
            prepare_image_override(Path(evejs_root), policy=DockerControlPolicy.MANAGED)
            plan = build_mod_runtime_plan(
                evejs_root,
                mods,
                backend=DOCKER_BACKEND,
                mode="modded" if selected else "vanilla",
                runtime_identity=runtime_identity,
                selected_loader_ids=result.selected_mods,
            )
            validate_mod_runtime_plan(plan, backend=DOCKER_BACKEND)
            if plan != candidate_plan:
                raise ModRuntimeStateError(
                    "Docker mod contracts changed while the override was committed."
                )
        except (
            DockerModBridgeError,
            ModManagerError,
            ModRuntimeStateError,
            OSError,
            TypeError,
            ValueError,
        ) as exc:
            if result is not None and result.changed:
                try:
                    rollback_docker_mod_override(
                        result,
                        policy=DockerControlPolicy.MANAGED,
                    )
                except Exception as rollback_exc:
                    log.exception("Docker mod override rollback failed")
                    rollback_failure = (
                        "\n\nThe just-written override could not be rolled back "
                        "safely. Docker lifecycle operations are blocked until "
                        "the override is repaired.\n\n"
                        + (str(rollback_exc) or "Unknown rollback error.")
                    )
            self._mark_matching_mod_activations_failed(
                evejs_root,
                mods,
                "docker-override-failed",
            )
            self._release_mod_lifecycle_lease()
            QMessageBox.critical(
                self,
                "Docker Mods Failed",
                "The Docker mod preload configuration could not be frozen and "
                "updated safely. The server container was not recreated.\n\n"
                + str(exc)
                + rollback_failure,
            )
            if _on_complete is not None:
                _on_complete(False)
            return False

        self._pending_docker_mod_plan = plan
        self._pending_docker_mod_apply_result = result
        self._pending_docker_mods = mods
        self._pending_docker_mod_lifecycle_result = None
        if result.requires_recreation:
            self._restart_docker_monitor_for_compose_change()
        else:
            # The override can already contain the desired state because a
            # previous container recreation failed.  File equality is not
            # evidence that the running container consumed that override.
            log.info(
                "Docker mod override is unchanged; recreating Game to commit runtime state"
            )
        lifecycle_error = ""
        try:
            image_state = Path(evejs_root) / ".evejs-launcher" / "docker-images.json"
            recreate_action = (DockerLifecycleAction.RECREATE_STACK if image_state.exists()
                               else DockerLifecycleAction.RECREATE_GAME)
            lifecycle_started = self._begin_docker_lifecycle(
                recreate_action,
                expected_target_identity=_expected_target_identity,
                on_complete=lambda succeeded, consent=compatibility_consent, callback=_on_complete: self._on_docker_mod_recreate_completed(
                    succeeded,
                    consent,
                    callback,
                ),
                suppress_failure_dialog=_suppress_failure_dialog,
                mod_compatibility_consent=compatibility_consent,
                docker_mod_apply_result=result,
            )
        except Exception as exc:
            log.exception("Docker mod recreation worker could not be started")
            lifecycle_started = False
            lifecycle_error = str(exc) or "Unknown lifecycle startup error."
        if lifecycle_started:
            return True
        rollback_succeeded = True
        if result.changed:
            try:
                rollback_docker_mod_override(
                    result,
                    policy=DockerControlPolicy.MANAGED,
                )
            except Exception as exc:
                rollback_succeeded = False
                log.exception("Docker mod override rollback after start failure failed")
                rollback_failure = (
                    "\n\nThe just-written override could not be rolled back "
                    "safely. Docker lifecycle operations are blocked until "
                    "the override is repaired.\n\n"
                    + (str(exc) or "Unknown rollback error.")
                )
        self._mark_matching_mod_activations_failed(
            evejs_root,
            mods,
            "docker-recreation-not-started",
        )
        self._clear_pending_docker_mod_operation()
        self._release_mod_lifecycle_lease()
        QMessageBox.critical(
            self,
            "Docker Mods Failed",
            (
                "Server recreation could not be started. The exact prior "
                "override was restored."
                if rollback_succeeded
                else "Server recreation could not be started, and the new "
                "override could not be withdrawn safely."
            )
            + ("\n\n" + lifecycle_error if lifecycle_error else "")
            + rollback_failure,
        )
        if _on_complete is not None:
            _on_complete(False)
        return False

    def _on_docker_mod_recreate_completed(
        self,
        succeeded: bool,
        compatibility_consent: ModCompatibilityConsent | None = None,
        continuation: Callable[[bool], None] | None = None,
    ) -> None:
        """Commit displayed mod state only after verified container recreation."""
        from .core.runtime.docker_cli import redact_docker_diagnostic
        from .core.runtime.docker_controller import DockerLifecycleResult

        plan = getattr(self, "_pending_docker_mod_plan", None)
        apply_result = getattr(self, "_pending_docker_mod_apply_result", None)
        planned_mods = tuple(getattr(self, "_pending_docker_mods", ()))
        result = getattr(self, "_pending_docker_mod_lifecycle_result", None)
        failure = ""

        def finish_continuation(succeeded_result: bool) -> None:
            if continuation is not None:
                QTimer.singleShot(
                    0,
                    lambda callback=continuation, value=succeeded_result: callback(value),
                )

        if not succeeded:
            failure = "Docker did not recreate the Game server successfully."
        elif not isinstance(plan, ModRuntimePlan):
            failure = "The Docker mod runtime plan was lost before verification."
        elif (
            result is None
            or not getattr(result, "server_node_options_sha256", None)
            or not getattr(result, "game_runtime_identity", None)
            or not getattr(result, "target_identity", None)
            or getattr(result, "records", None) is None
            or getattr(result.records.get("server"), "short_id", None) is None
        ):
            failure = (
                "The recreated container did not return exact runtime mod evidence."
            )
        if not failure:
            current_runtime = getattr(self, "_runtime_snapshot", None)
            server_record = result.records.get("server")
            if (
                not isinstance(current_runtime, RuntimeSnapshot)
                or current_runtime.backend is not RuntimeBackend.DOCKER_COMPOSE
                or current_runtime.game is not ServiceState.ONLINE
                or current_runtime.target_identity != result.target_identity
                or current_runtime.game_container != server_record.short_id
                or current_runtime.game_runtime_identity
                != result.game_runtime_identity
            ):
                failure = (
                    "The recreated Game container changed before mod runtime "
                    "verification could be committed."
                )
        if not failure:
            try:
                current_mods = self._applicable_runtime_mods(
                    str(plan.root),
                    backend=DOCKER_BACKEND,
                )
                if compatibility_consent is not None:
                    from .core.mod_evejs_compatibility import installed_evejs_version

                    if not compatibility_consent.matches(
                        plan.root,
                        DOCKER_BACKEND,
                        installed_evejs_version(plan.root),
                        current_mods,
                    ):
                        raise ModRuntimeStateError(
                            "The mod set or EveJS version changed after the "
                            "one-start compatibility choice."
                        )
                snapshot = build_docker_mod_runtime_snapshot(
                    plan,
                    current_mods,
                    effective_node_options_sha256=(
                        result.server_node_options_sha256
                    ),
                    runtime_identity=result.game_runtime_identity,
                    **({"attested_images": result.immutable_images} if getattr(result, "immutable_images", ()) else {}),
                )
                write_mod_runtime_snapshot(snapshot)
                clear_confirmed_mod_activations(
                    plan.root,
                    snapshot,
                    current_mods,
                )
            except Exception as exc:
                log.exception("Docker mod runtime verification failed")
                failure = str(exc) or "Docker mod runtime verification failed."
            else:
                self._attested_docker_target_identity = result.target_identity
                self._attested_docker_container_id = result.records["server"].short_id
                self._publish_mod_runtime_snapshot(snapshot)
                self._clear_pending_docker_mod_operation()
                self._release_mod_lifecycle_lease()
                self._start_companion_scripts_for_game()
                finish_continuation(True)
                return

        if (
            not succeeded
            and isinstance(apply_result, DockerModApplyResult)
            and apply_result.changed
        ):
            try:
                transaction_pending = has_pending_docker_mod_transaction(apply_result)
            except Exception as exc:
                log.exception("Docker mod transaction ownership check failed")
                failure += (
                    "\n\nThe durable override transaction could not be "
                    "validated: "
                    + (str(exc) or "Unknown transaction error.")
                )
                transaction_pending = False
            if transaction_pending:
                try:
                    rollback_docker_mod_override(
                        apply_result,
                        policy=DockerControlPolicy.MANAGED,
                    )
                except Exception as exc:
                    log.exception("Failed Docker target construction rollback failed")
                    failure += (
                        "\n\nThe unconsumed override could not be rolled back "
                        "safely: "
                        + (str(exc) or "Unknown rollback error.")
                    )
                else:
                    root = str(plan.root) if isinstance(plan, ModRuntimePlan) else str(
                        self._cfg.get("evejs_root", "")
                    )
                    self._mark_matching_mod_activations_failed(
                        root,
                        tuple(mod for mod in planned_mods if isinstance(mod, Mod)),
                        "docker-recreation-target-failed",
                    )
                    self._publish_mod_runtime_snapshot(None)
                    self._restart_docker_monitor_for_compose_change()
                    self._clear_pending_docker_mod_operation()
                    self._release_mod_lifecycle_lease()
                    QMessageBox.critical(
                        self,
                        "Docker Mods Failed",
                        failure
                        + "\n\nNo authorized Docker command consumed the new "
                        "override. Its exact prior state was restored.",
                    )
                    finish_continuation(False)
                    return

        target = getattr(result, "target_identity", None)
        if isinstance(target, str):
            deferred = self.__dict__.setdefault("_deferred_docker_mod_verification", {})
            deferred[target] = {
                "plan": plan, "mods": planned_mods, "result": result,
                "consent": compatibility_consent, "apply_result": apply_result,
                "generation": getattr(self, "_monitor_generation", 0),
                "settings": self._docker_monitor_settings_identity(),
                "floor": time.monotonic_ns(), "auto_retry": True,
            }
            self.__dict__.setdefault("_docker_mod_quarantined_targets", {})[target] = time.monotonic_ns()
        log.warning("Docker mod runtime unverified target=%s; reason=%s", target, failure)
        status = "The Game server was left running. "
        if (not succeeded and isinstance(result, DockerLifecycleResult) and not result.succeeded
                and result.action in (DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK)):
            if result.error:
                # Keep the bounded worker diagnostic out of the log and Qt rich text.
                detail = " ".join(redact_docker_diagnostic(result.error).split())
                if detail:
                    failure += "\n\n" + detail.replace("<", "‹").replace(">", "›")
            if result.diagnostic_code == "container_exited":
                status = ""
        self._publish_mod_runtime_snapshot(None)
        self._clear_pending_docker_mod_operation()
        self._release_mod_lifecycle_lease()
        QMessageBox.critical(
            self, "Docker Mod Verification Pending",
            failure + "\n\n" + status + "Client launches requiring this mod state remain blocked. Retry verification, reapply Mods, or stop Game explicitly.",
        )
        finish_continuation(False)

    def _retry_deferred_docker_verification(self, observation, generation=None) -> bool:
        """Reconcile a late exact sample without another recreate or any stop."""
        if getattr(observation, "mod_error", None):
            return False
        deferred = getattr(self, "_deferred_docker_mod_verification", {})
        entry = deferred.get(observation.target_identity)
        if not entry or not entry.get("auto_retry") or self._close_in_progress or not self._docker_mode():
            return False
        if (self._lifecycle_active() or getattr(self, "_mod_operation_request", None) is not None
                or entry["settings"] != self._docker_monitor_settings_identity()
                or observation.settings_identity != entry["settings"]
                or observation.monitor_generation != entry["generation"]
                or getattr(self, "_monitor_generation", 0) != entry["generation"]
                or generation is not None and generation != entry["generation"]
                or observation.sample_started_monotonic_ns <= entry["floor"]):
            return False
        result = entry["result"]
        if observation.game is not ServiceState.ONLINE or not observation.game_identity:
            return False
        plan = entry["plan"]
        if not isinstance(plan, ModRuntimePlan) and not entry.get("ordinary"):
            return False
        try:
            self._mod_lifecycle_lease = acquire_mod_lifecycle_lease(str(plan.root if plan is not None else self._cfg["evejs_root"]))
        except ModLifecycleBusyError:
            return False
        entry["auto_retry"] = False
        deferred.pop(observation.target_identity, None)
        self._docker_mod_quarantined_targets.pop(observation.target_identity, None)
        self._pending_docker_mod_plan = plan
        self._pending_docker_mods = entry["mods"]
        self._pending_docker_mod_lifecycle_result = None
        self._pending_docker_mod_apply_result = entry["apply_result"]

        def verified(succeeded):
            if entry.get("ordinary"):
                self._clear_pending_docker_mod_operation()
                self._release_mod_lifecycle_lease()
                if not succeeded:
                    deferred[observation.target_identity] = entry
                    self._docker_mod_quarantined_targets[observation.target_identity] = time.monotonic_ns()
                else:
                    deferred.pop(observation.target_identity,None)
                    self._docker_mod_quarantined_targets.pop(observation.target_identity,None)
                self._docker_observe_requested.emit()
            else:
                self._on_docker_mod_recreate_completed(succeeded, entry["consent"])
            again = deferred.get(observation.target_identity)
            if again is not None:
                again["auto_retry"] = False

        try:
            began = self._begin_docker_lifecycle(result.action,
                expected_target_identity=observation.target_identity, verification_only=True,
                on_complete=verified, suppress_failure_dialog=True)
        except Exception:
            self._clear_pending_docker_mod_operation()
            self._release_mod_lifecycle_lease()
            deferred[observation.target_identity] = entry
            self._docker_mod_quarantined_targets[observation.target_identity] = time.monotonic_ns()
            raise
        if not began:
            self._clear_pending_docker_mod_operation()
            self._release_mod_lifecycle_lease()
            deferred[observation.target_identity] = entry
            self._docker_mod_quarantined_targets[observation.target_identity] = time.monotonic_ns()
        return bool(began)

    def _on_docker_mod_corrective_stop_completed(self, succeeded: bool) -> None:
        """Release the mod transaction only after the corrective stop settles."""

        if succeeded:
            result = getattr(self, "_pending_docker_mod_lifecycle_result", None)
            result_target = getattr(result, "target_identity", None)
            quarantined_targets = getattr(
                self,
                "_docker_mod_quarantined_targets",
                {},
            )
            if isinstance(result_target, str) and result_target in quarantined_targets:
                # Advance beyond any observation that began before the stop
                # result. A requested post-stop sample must prove OFFLINE/FAILED.
                quarantined_targets[result_target] = time.monotonic_ns()
                self._docker_observe_requested.emit()
        self._clear_pending_docker_mod_operation()
        self._release_mod_lifecycle_lease()
        if not succeeded:
            QMessageBox.critical(
                self,
                "Docker Corrective Stop Failed",
                "The Game server's mod state is unverified and Docker did not "
                "confirm that the container stopped. Check Docker immediately.",
            )

    def _clear_pending_docker_mod_operation(self) -> None:
        self._pending_docker_mod_plan = None
        self._pending_docker_mod_apply_result = None
        self._pending_docker_mods = ()
        self._pending_docker_mod_lifecycle_result = None
        self._pending_docker_mod_observation_token = None
        self._pending_docker_mod_observation_floor_ns = None
        self._pending_docker_mod_observation_completion = None

    def _restart_server(
        self,
        *,
        allow_force_game_kill: bool = True,
        on_ready: Callable[[], None] | None = None,
        continuous_mod_lifecycle: bool = False,
        mode_override: str | None = None,
        mod_compatibility_consent: ModCompatibilityConsent | None = None,
    ) -> None:
        """Resolve the launch mode before stopping, then restart the server."""
        if self._docker_mode():
            if self._docker_managed():
                self._begin_docker_lifecycle(DockerLifecycleAction.RESTART_GAME)
            else:
                self._docker_unavailable(self._docker_control_reason())
            return
        evejs_root = self._cfg.get("evejs_root", "")
        if not evejs_root:
            QMessageBox.warning(self, "Not Configured", "Set up EveJS root in Settings first.")
            return

        resolved = self._resolve_server_start()
        if resolved is None:
            return
        resolved_mode, _indicator_script = resolved
        mode = mode_override or resolved_mode

        owns_server = self._server_process_alive()
        restart_process = self._server_proc if owns_server else None
        if not owns_server and self._native_game_running():
            QMessageBox.information(
                self,
                "Game Server",
                "The game server was started outside this launcher.\n\n"
                "Stop it from its original console before starting a replacement "+
                "through this launcher.",
            )
            return

        if not self._acquire_game_mod_lifecycle_lease(
            str(evejs_root),
            error_title="Restart Server Error",
        ):
            return
        try:
            restart_mods = self._applicable_runtime_mods(
                str(evejs_root),
                backend=NATIVE_BACKEND,
            )
            from .core.mod_preload_review import require_native
            require_native(restart_mods)
            if mod_compatibility_consent is None:
                outcome, mod_compatibility_consent = (
                    self._prepare_mod_start_compatibility(
                        str(evejs_root),
                        NATIVE_BACKEND,
                        restart_mods,
                        continuation=lambda: self._restart_server(
                            allow_force_game_kill=allow_force_game_kill,
                            on_ready=on_ready,
                            continuous_mod_lifecycle=continuous_mod_lifecycle,
                            mode_override=mode_override,
                        ),
                        error_title="Restart Server Error",
                    )
                )
                if outcome == "queued":
                    return
                if outcome != "ready":
                    self._release_mod_lifecycle_lease()
                    return
            else:
                from .core.mod_evejs_compatibility import installed_evejs_version

                if not mod_compatibility_consent.matches(
                    str(evejs_root),
                    NATIVE_BACKEND,
                    installed_evejs_version(str(evejs_root)),
                    restart_mods,
                ):
                    raise ModRuntimeStateError(
                        "The mod set or EveJS version changed after the one-start "
                        "compatibility choice. Retry the restart to review it."
                    )
        except (ModManagerError, ModRuntimeStateError, OSError, TypeError, ValueError) as exc:
            self._release_mod_lifecycle_lease()
            QMessageBox.critical(
                self,
                "Restart Server Error",
                "The installed mod state could not be validated before the "
                "restart. The running Game process was left alone.\n\n"
                + str(exc),
            )
            return
        if continuous_mod_lifecycle:
            self._mod_lifecycle_handoff = "stop_to_start"

        def start_after_stop() -> None:
            try:
                started = self._start_service_sequence(
                    start_market=False,
                    start_game=True,
                    mode=mode,
                    on_ready=on_ready,
                    error_title="Restart Server Error",
                    mod_compatibility_consent=mod_compatibility_consent,
                )
            except Exception:
                self._release_unbound_mod_lifecycle_lease()
                raise
            if not started:
                self._release_unbound_mod_lifecycle_lease()

        if owns_server:
            try:
                began = self._run_stop_sequence(
                    stop_game=True,
                    stop_market=False,
                    on_complete=start_after_stop,
                    restart_process=restart_process,
                    allow_force_game_kill=allow_force_game_kill,
                )
            except Exception:
                self._release_unbound_mod_lifecycle_lease()
                raise
            if not began:
                self._release_unbound_mod_lifecycle_lease()
            return
        start_after_stop()

    def _start_market(self) -> None:
        if message := MainWindow._save_recovery_warning(self):
            QMessageBox.warning(self, "Saves", message)
            return
        if self._docker_mode():
            if self._docker_managed():
                self._begin_docker_lifecycle(DockerLifecycleAction.START_MARKET)
            else:
                self._docker_unavailable(self._docker_control_reason())
            return
        evejs_root = self._cfg.get("evejs_root", "")
        if not evejs_root:
            QMessageBox.warning(self, "Not Configured", "Set up EveJS root in Settings first.")
            return
        if self._is_market_running():
            log.info("Ignored duplicate Market start while already active")
            self._update_status_bar()
            return
        self._start_service_sequence(
            start_market=True,
            start_game=False,
            mode=None,
            on_ready=None,
            error_title="Market Server Error",
            voice_event=VoiceEvent.MARKET_SERVER_LAUNCHING,
        )

    def _stop_market(self) -> None:
        if self._cancel_service_startup("market"):
            return
        if self._docker_mode():
            if self._docker_managed():
                self._begin_docker_lifecycle(DockerLifecycleAction.STOP_MARKET)
            else:
                self._docker_unavailable(self._docker_control_reason())
            return
        if self._market_proc is not None and (
            (getattr(self._market_proc, "linux_lu_market", False) is True or isinstance(getattr(self._market_proc, "stock_market_image", None), Path))
            or self._market_proc.poll() is None
        ):
            self._run_stop_sequence(
                stop_game=False,
                stop_market=True,
                on_complete=None,
                voice_event=VoiceEvent.MARKET_SERVER_STOPPING,
            )
            return
        if is_server_running(port=int(Ports.MARKET_RPC)):
            # Market was started outside this launcher — can't kill safely
            QMessageBox.information(
                self, "Market Server",
                "The market server was started outside this launcher.\n\n"
                "Close it manually via Task Manager, or stop the game server\n"
                "and restart both through the launcher."
            )
            return
        self._market_intent = None
        self._service_reachability = (self._service_reachability[0], False)
        self._update_status_bar()

    def _is_market_running(self) -> bool:
        # The actual market server listens on 40110/40111, NOT 26001.
        # Port 26001 is the game server's own market proxy endpoint.
        if self._market_proc is not None and self._market_proc.poll() is None:
            return True
        # Fallback: check the real market RPC port in case market was
        # started outside the launcher.
        return is_server_running(port=int(Ports.MARKET_RPC))

    def _start_all_servers(self) -> None:
        """Start Market then Game server (both auto-discover each other)."""
        if message := MainWindow._save_recovery_warning(self):
            QMessageBox.warning(self, "Saves", message)
            return
        if self._docker_mode():
            if self._docker_managed():
                self._begin_docker_lifecycle(DockerLifecycleAction.START_STACK)
            else:
                self._docker_unavailable(self._docker_control_reason())
            return
        evejs_root = self._cfg.get("evejs_root", "")
        if not evejs_root:
            QMessageBox.warning(self, "Not Configured", "Set up EveJS first.")
            return

        game_active = self._server_process_alive() or self._native_game_running()
        resolved: tuple[str, Path | None] | None = None
        if not game_active:
            # Resolve before Market so cancelling cannot leave a partial stack.
            resolved = self._resolve_server_start()
            if resolved is None:
                return

        start_market = not self._is_market_running()
        start_game = not game_active
        if not start_market and not start_game:
            QMessageBox.information(self, "Already Running", "Both servers are already online.")
            return

        if self._start_service_sequence(
            start_market=start_market,
            start_game=start_game,
            mode=resolved[0] if resolved is not None else None,
            on_ready=None,
            error_title="Service Startup Failed",
            voice_event=VoiceEvent.SERVER_STACK_LAUNCHING,
        ):
            return

    def _stop_all_servers(self) -> None:
        """Stop launcher-owned Game then Market in one ordered worker sequence."""
        if self._cancel_service_startup():
            return
        if self._docker_mode():
            if self._docker_managed():
                self._begin_docker_lifecycle(DockerLifecycleAction.STOP_ALL)
            else:
                self._docker_unavailable(self._docker_control_reason())
            return
        self._run_stop_sequence(
            stop_game=True,
            stop_market=True,
            on_complete=None,
            voice_event=VoiceEvent.SERVER_STACK_STOPPING,
        )

    # ── Auto-start hook used before client launches ───────────────────

    def _resolve_client_launch_context(
        self,
        snapshot: RuntimeSnapshot | None = None,
    ) -> tuple[ClientLaunchContext | None, str]:
        """Resolve one authoritative client context without mutating profiles."""
        if message := MainWindow._save_recovery_warning(self):
            return None, message
        if not self._docker_mode():
            try:
                return (
                    ClientLaunchContext.native(
                        game_port=self._native_game_port(strict=True),
                        proxy_url=str(
                            self._cfg.get(
                                "proxy_url",
                                "http://127.0.0.1:26002",
                            )
                        ),
                    ),
                    "",
                )
            except (TypeError, ValueError):
                return None, "The configured Native client endpoints are invalid."

        if (
            self._lifecycle_active()
            or getattr(self, "_pending_docker_mod_observation_token", None)
            is not None
        ):
            return (
                None,
                "The Docker runtime is changing or being verified. Wait for the "
                "current lifecycle operation to finish, then try again.",
            )

        observed = snapshot or getattr(self, "_runtime_snapshot", None)
        if (
            observed is None
            or observed.backend is not RuntimeBackend.DOCKER_COMPOSE
        ):
            return None, "Docker client endpoints have not been observed yet."
        if getattr(observed, "docker_mod_error", None):
            return None, DOCKER_MODS_UNAVAILABLE_MESSAGE
        if observed.target_identity in getattr(
            self,
            "_docker_mod_quarantined_targets",
            {},
        ):
            return (
                None,
                "The selected Docker runtime is unverified. Retry verification "
                "before launching a client; Server can be stopped explicitly.",
            )
        if (
            observed.target_identity is None
            or observed.settings_identity != self._docker_monitor_settings_identity()
            or observed.monitor_generation
            != getattr(self, "_monitor_generation", 0)
        ):
            return (
                None,
                "Docker endpoint context is not current for the selected target. "
                "Wait for Docker status to refresh, then try again.",
            )
        if observed.game is not ServiceState.ONLINE:
            if self._docker_managed():
                return (
                    None,
                    "The Docker server is not ready. Start Server, wait for it to be "
                    "online, then try again.",
                )
            return (
                None,
                "The Docker server is not ready. Start it externally, wait for it "
                "to be online, then try again.",
            )
        try:
            return (
                ClientLaunchContext.from_docker(
                    observed.endpoints,
                    target_identity=observed.target_identity,
                    settings_identity=observed.settings_identity,
                    monitor_generation=observed.monitor_generation,
                ),
                "",
            )
        except (AttributeError, TypeError, ValueError):
            return (
                None,
                "Docker client endpoints are incomplete or unavailable. Wait for "
                "Docker status to refresh, then try again.",
            )

    def _docker_launch_capability(
        self,
        snapshot: RuntimeSnapshot | None = None,
    ) -> tuple[bool, str]:
        """Return whether the selected Docker target can launch host clients now."""
        context, reason = self._resolve_client_launch_context(snapshot)
        if context is None:
            return False, reason
        if not str(self._cfg.get("evejs_root", "")) or not str(
            self._cfg.get("client_path", "")
        ):
            return False, "Configure the Docker project root and EVE client path first."
        return True, ""

    def _ensure_server_if_needed(self, on_ready: Callable[[], None]) -> bool:
        """Invoke ``on_ready`` only after configured service auto-starts are ready."""
        from .core import client_gate
        if getattr(self,"_client_gate",None) is not None or not self._cfg.get("evejs_root"):
            return False
        # While an image change is being verified there is no stable client
        # context yet. Give the same reason as the Docker launch controls.
        if self._docker_mode() and (self._lifecycle_active()
                or getattr(self, "_pending_docker_mod_observation_token", None) is not None):
            _, reason = self._resolve_client_launch_context()
            self._docker_unavailable(reason)
            return False
        expected=client_gate.scope(self)
        def after_services():
            return client_gate.begin(self,expected,on_ready)
        if self._docker_mode():
            return after_services()
        auto_start_server = bool(self._cfg.get("auto_start_server", False))
        game_active = self._server_process_alive() or self._native_game_running()
        resolved: tuple[str, Path | None] | None = None
        start_game = auto_start_server and not game_active
        if start_game:
            # Resolve before Market so cancelling also aborts the client action.
            resolved = self._resolve_server_start()
            if resolved is None:
                return False

        start_market = bool(self._cfg.get("auto_start_market", False)) and not (
            self._is_market_running()
        )
        if not start_market and not start_game:
            return after_services()

        return self._start_service_sequence(
            start_market=start_market,
            start_game=start_game,
            mode=resolved[0] if resolved is not None else None,
            on_ready=after_services,
            error_title="Auto-start Services Failed",
        )

    # ── Character launching ───────────────────────────────────────────

    def _snapshot_ready_ids(self) -> set[int]:
        scope = self._overview_kwargs()
        if scope is None:
            return set()
        snapshots = load_overview_state(**scope).get("snapshots", {})
        result: set[int] = set()
        for key, value in snapshots.items():
            try:
                character_id = int(key)
            except (TypeError, ValueError):
                continue
            if character_id > 0 and isinstance(value, dict):
                result.add(character_id)
        return result

    def _overview_kwargs(self, *, launch=False):
        from .core.installation_profiles import client_profiles_root

        identity = self._cfg.get("active_installation_profile", "default")
        docker = self._docker_mode()
        if not docker and identity == "default":
            return {}
        base = client_profiles_root(self._cfg, Path(PROFILES_ROOT)).parent
        if docker:
            selection = getattr(self, "_data_selection", None)
            if selection is None or not self._docker_data_selection_is_current(selection):
                return None
            storage = selection.group_identity
            if not isinstance(storage, str) or not re.fullmatch(r"docker-game-store:[0-9a-f]{64}", storage):
                return None
            base = base / "overview_bridge" / "docker" / storage.removeprefix("docker-game-store:")
        return ({"state_path": base / "overview_bridge.json", "ack_dir": base / "overview_bridge" / "acks"}
                if launch else {"path": base / "overview_bridge.json"})

    def _poll_overview_acks(self) -> None:
        try:
            scope = self._overview_kwargs(launch=True)
            if scope is None:
                return
            events = process_overview_ack_files(**scope)
        except Exception:
            log.exception("Unable to process overview bridge acknowledgements")
            return
        if not events:
            return
        dialog = self._new_character_dialog
        if dialog is not None:
            dialog.set_snapshot_ready_ids(self._snapshot_ready_ids())
        for event in events:
            if event.kind == "capture":
                log.info("Captured overview snapshot for character ID %s", event.character_id)
            elif event.kind == "apply":
                log.info("Applied pending overview for character ID %s", event.character_id)
            elif event.kind == "error":
                log.warning(
                    "Overview bridge failed for character ID %s: %s",
                    event.character_id,
                    event.message,
                )
            elif event.kind == "invalid":
                log.warning("Discarded invalid overview acknowledgement %s", event.message)

    def _picker_accounts(self):
        """Use visible pilots for actions. Keep full identities for storage and confirmation."""
        if self._data_load_error or self._data_selection is None:
            return []
        from dataclasses import replace
        visible = {}
        for account, character in visible_character_rows(self._accounts, self._effective_hidden_characters()):
            visible.setdefault(id(account), []).append(character)
        return [replace(a, characters=visible[id(a)]) for a in self._accounts if id(a) in visible]

    def _show_new_character_dialog(self) -> None:
        if self._docker_mode():
            if not self._docker_managed():
                QMessageBox.information(
                    self,
                    "New Character",
                    "Launcher-managed Docker character creation requires Managed "
                    "Docker mode. Connect-only mode remains read-only.",
                )
                return
            if self._current_observed_docker_target_identity() is None:
                QMessageBox.information(
                    self,
                    "New Character",
                    "Wait for the launcher to verify the selected Docker Compose "
                    "project, then try again.",
                )
                return
        root = str(self._cfg.get("evejs_root", ""))
        client_path = str(self._cfg.get("client_path", ""))
        if not root or not client_path:
            QMessageBox.warning(
                self,
                "Not Configured",
                "Configure the EveJS root and copied EVE client path first.",
            )
            return
        if self._new_character_dialog is not None:
            self._new_character_dialog.raise_()
            self._new_character_dialog.activateWindow()
            return
        dialog = NewCharacterDialog(
            self._picker_accounts(),
            inspect_overview_patch(client_path),
            self._snapshot_ready_ids(),
            parent=self,
            runtime_label=(
                "MANAGED DOCKER COMPOSE" if self._docker_mode() else "NATIVE RUNTIME"
            ),
        )
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dialog.create_requested.connect(self._on_new_character_create)
        dialog.account_login_requested.connect(self._on_new_account_login)
        dialog.patch_requested.connect(
            lambda: self._begin_overview_patch(OverviewPatchAction.PATCH)
        )
        dialog.restore_requested.connect(
            lambda: self._begin_overview_patch(OverviewPatchAction.RESTORE)
        )
        dialog.finished.connect(self._on_new_character_dialog_finished)
        pilot_context.bind(self, dialog)
        dialog._roster_scope = (self._data_settings_identity(), self._cfg.get("client_path"),
                                self._current_observed_docker_target_identity())
        self._new_character_dialog = dialog
        dialog.show()

    @pyqtSlot(int)
    def _on_new_character_dialog_finished(self, _result: int) -> None:
        if self.sender() is self._new_character_dialog:
            self._new_character_dialog = None

    def _begin_overview_patch(self, action: OverviewPatchAction, *, from_settings: bool = False) -> None:
        from .core.application_operations import active_mutations

        dialog = self._new_character_dialog
        if (dialog is None and not from_settings) or self._overview_patch_thread is not None:
            return
        if dialog is not None and not pilot_context.matches_dialog(self, dialog):
            dialog.show_error(pilot_context.CHANGED)
            return

        def report_error(message):
            if from_settings:
                QMessageBox.warning(self, "EVE Client Overview Patch", message)
            else:
                dialog.show_error(message)

        if active_mutations(self) or self._close_in_progress or self._lifecycle_active():
            report_error("Wait for the current launcher operation to finish.")
            return
        if self._tracker.running_count or is_eve_client_running():
            report_error("Close every EVE client before changing code.ccp.")
            return
        client_path = str(self._cfg.get("client_path", ""))
        status = inspect_overview_patch(client_path)
        if not (status.can_patch if action is OverviewPatchAction.PATCH else status.can_restore):
            if dialog is not None:
                dialog.set_patch_status(status)
            return
        question_source = (
            "Install the optional overview bridge?\n\n"
            "The launcher verifies the client build, keeps the original beside "
            "code.ccp, stages the replacement, and validates the completed archive."
            if action is OverviewPatchAction.PATCH
            else
            "Restore the original client archive?\n\n"
            "The launcher verifies the client build, keeps the original beside "
            "code.ccp, stages the replacement, and validates the completed archive."
        )
        reply = QMessageBox.question(
            self,
            "EVE Client Overview Patch",
            translate_ui_phrase(question_source),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        if not self._update_allows_mutation():
            return
        if dialog is not None and not pilot_context.matches_dialog(self, dialog):
            dialog.show_error(pilot_context.CHANGED)
            return
        if (str(self._cfg.get("client_path", "")) != client_path
                or active_mutations(self) or self._close_in_progress or self._lifecycle_active()):
            report_error("Wait for the current launcher operation to finish.")
            return
        if self._tracker.running_count or is_eve_client_running():
            report_error("Close every EVE client before changing code.ccp.")
            return
        worker_factory = getattr(self, "_overview_patch_worker_factory", None)
        worker = (
            worker_factory(action, client_path)
            if callable(worker_factory)
            else OverviewPatchWorker(action, client_path)
        )
        thread = QThread(self)
        move_worker_to_thread(worker, thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._on_overview_patch_completed)
        worker.failed.connect(self._on_overview_patch_failed)
        thread.finished.connect(
            self._on_overview_patch_thread_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        self._overview_patch_thread = thread
        self._overview_patch_worker = worker
        self._overview_patch_outcome = None
        self._overview_patch_thread_finished = False
        if dialog is not None:
            dialog.show_error("")
            dialog.set_busy(
                True,
                "PATCHING CLIENT…"
                if action is OverviewPatchAction.PATCH
                else "RESTORING CLIENT…",
            )
        thread.start()

    @pyqtSlot(object)
    def _on_overview_patch_completed(self, result: OverviewPatchResult) -> None:
        self._overview_patch_outcome = result
        self._finish_overview_patch_if_complete()

    @pyqtSlot(object)
    def _on_overview_patch_failed(self, failure: OverviewPatchFailure) -> None:
        self._overview_patch_outcome = failure
        self._finish_overview_patch_if_complete()

    @pyqtSlot()
    def _on_overview_patch_thread_finished(self) -> None:
        if self.sender() is not self._overview_patch_thread:
            return
        self._overview_patch_thread_finished = True
        self._finish_overview_patch_if_complete()

    def _finish_overview_patch_if_complete(self) -> None:
        if self._overview_patch_outcome is None or not self._overview_patch_thread_finished:
            return
        outcome = self._overview_patch_outcome
        thread = self._overview_patch_thread
        self._overview_patch_thread = None
        self._overview_patch_worker = None
        self._overview_patch_outcome = None
        self._overview_patch_thread_finished = False
        if thread is not None:
            thread.deleteLater()
        dialog = self._new_character_dialog
        if dialog is not None:
            dialog.set_busy(False)
            if isinstance(outcome, OverviewPatchResult):
                dialog.set_patch_status(outcome.status)
                dialog.set_snapshot_ready_ids(self._snapshot_ready_ids())
                dialog.show_error("")
            else:
                dialog.set_patch_status(
                    inspect_overview_patch(str(self._cfg.get("client_path", "")))
                )
                dialog.show_error(outcome.message)
        if isinstance(outcome, OverviewPatchResult) and not self._close_in_progress:
            if outcome.action is OverviewPatchAction.RESTORE:
                message = "The original EVE client archive has been restored."
            elif dialog is None:
                message = (
                    "The overview bridge is installed. Launch the source character "
                    "once to capture its overview."
                )
            else:
                message = (
                    "The overview bridge is installed.\n\nYou can create the character "
                    "now. If its source overview has not been captured yet, launch the "
                    "source character once afterwards, then launch the new character to "
                    "apply the queued copy."
                )
            QMessageBox.information(self, "EVE Client", message)
        elif dialog is None and not self._close_in_progress:
            QMessageBox.warning(self, "EVE Client Overview Patch", outcome.message)
        if self._close_in_progress:
            QTimer.singleShot(0, self._resume_requested_close)

    @pyqtSlot(str)
    def _on_new_account_login(self, username: str) -> None:
        """Use normal client registration without acquiring maintenance ownership."""
        dialog = self._new_character_dialog
        if dialog is None or self._close_in_progress:
            return
        if self.sender() not in (None, dialog):
            return
        if not pilot_context.matches_dialog(self, dialog):
            dialog.show_error(pilot_context.CHANGED)
            return
        if self._lifecycle_active() or self._mod_removal_conflict_active():
            dialog.show_error("Wait for the current launcher operation to finish.")
            return
        username = normalize_account_name(username)
        if username is None:
            dialog.show_error(
                "Account names must be 3-32 characters and use only letters, "
                "numbers, dots, dashes, or underscores."
            )
            return
        target = dialog._character_target
        dialog.accept()
        if target.current(self):
            self._on_character_launch(username, "")
        else:
            QMessageBox.warning(self, "New Character", pilot_context.CHANGED)

    def _on_new_character_create(self, draft: NewCharacterDraft) -> None:
        dialog = self._new_character_dialog
        if (dialog is None or not isinstance(draft, NewCharacterDraft)
                or self.sender() not in (None, dialog)):
            return
        if any(
            (
                self._character_creation_thread is not None,
                self._character_deletion_thread is not None,
                self._overview_patch_thread is not None,
                self._client_launch_thread is not None,
                self._launch_queue is not None,
                self._lifecycle_active(),
            )
        ):
            dialog.show_error("Wait for the current launcher operation to finish.")
            return
        if self._tracker.running_count or is_eve_client_running():
            dialog.show_error("Close every EVE client before creating a character.")
            return

        if pilot_context.offline_blocked(self):
            dialog.show_error(pilot_context.UNSUPPORTED)
            return
        bound = pilot_context.Intent.capture(self, draft)
        if bound is None or not bound.current(self):
            dialog.show_error(pilot_context.CHANGED)
            return
        client_path = str(self._cfg.get("client_path", ""))
        if draft.overview_source_character_id is not None:
            patch_status = inspect_overview_patch(client_path)
            if patch_status.state is not OverviewPatchState.PATCHED:
                dialog.set_patch_status(patch_status)
                dialog.show_error("Install the overview bridge before copying an overview.")
                return

        if self._docker_mode():
            self._begin_docker_character_creation(draft, bound)
            return

        game_active = self._native_game_running(fail_closed=True)
        market_active = self._is_market_running()
        game_owned = self._server_process_alive()
        market_owned = (
            self._market_proc is not None and self._market_proc.poll() is None
        )
        if game_active and not game_owned:
            dialog.show_error(
                "The game server was started outside this launcher. Stop it from "
                "its original console before creating a character."
            )
            return
        if market_active and not market_owned:
            dialog.show_error(
                "The market server was started outside this launcher. Stop it "
                "before creating a character."
            )
            return

        restart_mode: str | None = None
        if game_owned:
            resolved = self._resolve_server_start()
            if resolved is None:
                return
            restart_mode = resolved[0]
        if game_owned or market_owned:
            reply = QMessageBox.question(
                self,
                "Create Character Safely",
                "The launcher will temporarily stop its EveJS services, back up "
                "the affected game-store tables, create and verify the character, "
                "then restore the previous service state. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        if not self._update_allows_mutation():
            return
        if not bound.current(self) or is_eve_client_running():
            dialog.show_error(pilot_context.CHANGED)
            return
        request = CharacterCreationRequest(
            evejs_root=str(self._cfg.get("evejs_root", "")),
            username=draft.username,
            character_name=draft.character_name,
            is_gm=draft.is_gm,
            overview_source_character_id=draft.overview_source_character_id,
        )
        self._character_creation_intent = bound
        self._character_creation_request = request
        self._character_creation_restart_game = game_owned
        self._character_creation_restart_market = market_owned
        self._character_creation_restart_mode = restart_mode
        dialog.show_error("")
        dialog.set_busy(True, "CREATING & VERIFYING…")
        if not bound.current(self, reserved=True):
            return self._cancel_changed_creation(request)
        if not self._run_stop_sequence(
            stop_game=game_owned,
            stop_market=market_owned,
            on_complete=lambda: self._begin_character_creation_worker(request),
        ):
            self._cancel_changed_creation(request)
            dialog.show_error("The EveJS services could not be prepared for creation.")

    def _docker_character_context_is_current(
        self,
        token: object | None = None,
        *,
        allow_closing: bool = False,
    ) -> bool:
        """Recheck every authority component captured for Docker mutation."""
        expected_token = getattr(self, "_docker_character_token", None)
        expected_target = getattr(self, "_docker_character_observed_target", None)
        return (
            expected_token is not None
            and (token is None or token is expected_token)
            and getattr(self, "_docker_character_intent", None) is not None
            and self._docker_character_intent.target.current(self)
            and self._docker_managed()
            and (
                allow_closing
                or not getattr(self, "_close_in_progress", False)
            )
            and getattr(self, "_docker_character_generation", None)
            == getattr(self, "_monitor_generation", 0)
            and getattr(self, "_docker_character_target", None)
            == self._docker_target_identity()
            and expected_target is not None
            and self._current_observed_docker_target_identity() == expected_target
        )

    def _begin_docker_character_creation(self, draft: NewCharacterDraft, bound) -> None:
        """Sequence stop -> one transactional helper -> prior-state restore."""
        dialog = self._new_character_dialog
        if dialog is None:
            return
        character_name = normalize_character_name(draft.character_name)
        if character_name is None:
            dialog.show_error(
                "Character name must be 3-37 characters and cannot contain "
                "control characters."
            )
            return
        if not self._docker_managed():
            dialog.show_error(
                "Docker character creation requires Managed mode; Connect-only "
                "mode remains read-only."
            )
            return
        observed_target = self._current_observed_docker_target_identity()
        if observed_target is None:
            dialog.show_error(
                "Docker target context is not current. Wait for Docker status to "
                "refresh, then try again."
            )
            return
        overview_scope = None
        if draft.overview_source_character_id is not None:
            overview_scope = self._overview_kwargs()
            if overview_scope is None:
                dialog.show_error("Wait for the launcher to load characters for the selected Docker project.")
                return
        snapshot = self._docker_cached_snapshot()
        transitional = {
            ServiceState.STARTING,
            ServiceState.STOPPING,
            ServiceState.UNKNOWN,
        }
        if snapshot.game in transitional or snapshot.market in transitional:
            dialog.show_error(
                "Wait for Docker Game and Market status to become stable first."
            )
            return
        if (
            snapshot.game is ServiceState.ONLINE
            and snapshot.market is ServiceState.OFFLINE
        ):
            dialog.show_error(
                "Docker Game is online while Market is offline. Start Market or "
                "stop Game, wait for status to settle, then try again."
            )
            return

        restore_game = snapshot.game is ServiceState.ONLINE
        restore_market = snapshot.market is ServiceState.ONLINE
        needs_stop = snapshot.game is not ServiceState.OFFLINE or (
            snapshot.market is not ServiceState.OFFLINE
        )
        if needs_stop:
            reply = QMessageBox.question(
                self,
                "Create Character Safely",
                "The launcher will temporarily stop the selected Compose services, "
                "create a scoped game-store backup, create and verify the character, "
                "then restore only the services that were online. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        if (not bound.current(self) or is_eve_client_running()
                or self._current_observed_docker_target_identity() != observed_target
                or (snapshot.game, snapshot.market) !=
                   (self._docker_cached_snapshot().game, self._docker_cached_snapshot().market)):
            dialog.show_error(pilot_context.CHANGED)
            return
        token = object()
        self._docker_character_intent = bound
        self._docker_character_token = token
        self._docker_character_generation = getattr(self, "_monitor_generation", 0)
        self._docker_character_target = self._docker_target_identity()
        self._docker_character_observed_target = observed_target
        self._docker_character_request = DockerCharacterCreationRequest(
            draft.username,
            character_name,
            draft.is_gm,
        )
        self._docker_character_overview_source_id = draft.overview_source_character_id
        self._docker_character_overview_scope = overview_scope
        self._docker_character_result = None
        self._docker_character_restore_game = restore_game
        self._docker_character_restore_market = restore_market
        dialog.show_error("")
        dialog.set_busy(True, "PREPARING DOCKER DATA…" if needs_stop else "CREATING & VERIFYING…")

        if needs_stop:
            began = self._begin_docker_lifecycle(
                DockerLifecycleAction.STOP_ALL,
                expected_target_identity=observed_target,
                on_complete=lambda succeeded, operation_token=token: (
                    self._after_docker_character_stop(operation_token, succeeded)
                ),
                suppress_failure_dialog=True,
            )
            if not began:
                self._abort_docker_character_creation(
                    "The selected Compose services could not be prepared safely."
                )
            return
        self._begin_docker_character_creation_worker(token)

    def _after_docker_character_stop(
        self,
        token: object,
        succeeded: bool,
    ) -> None:
        """Continue only after the retained lifecycle worker has been released."""
        if token is not getattr(self, "_docker_character_token", None):
            return
        if not self._docker_character_context_is_current(
            token,
            allow_closing=True,
        ):
            self._abort_docker_character_creation(pilot_context.CHANGED)
            return
        if not succeeded:
            self._finish_docker_character_without_mutation(
                token,
                "The selected Compose services could not be stopped; no character "
                "data was changed.",
            )
            return
        if getattr(self, "_close_in_progress", False):
            self._finish_docker_character_without_mutation(
                token,
                "Character creation was cancelled while the launcher was closing; "
                "no character data was changed.",
            )
            return
        if self._tracker.running_count or is_eve_client_running():
            result = DockerCharacterCreationResult(
                False,
                rollback_confirmed=True,
                restart_safe=True,
                error=(
                    "An EVE client started while services were stopping; no "
                    "character data was changed."
                ),
                request_token=token,
                target_identity=getattr(
                    self,
                    "_docker_character_observed_target",
                    None,
                ),
            )
            self._docker_character_result = result
            self._after_docker_character_creation_worker()
            return
        self._begin_docker_character_creation_worker(token)

    def _finish_docker_character_without_mutation(
        self,
        token: object,
        error: str,
    ) -> None:
        """Restore prior service state after a confirmed no-mutation outcome."""
        result = DockerCharacterCreationResult(
            False,
            backup_created=False,
            rollback_confirmed=True,
            restart_safe=True,
            error=error,
            request_token=token,
            target_identity=getattr(
                self,
                "_docker_character_observed_target",
                None,
            ),
        )
        self._docker_character_result = result
        self._after_docker_character_creation_worker()

    def _begin_docker_character_creation_worker(self, token: object) -> None:
        """Create the Docker controller only after entering its worker thread."""
        request = getattr(self, "_docker_character_request", None)
        observed_target = getattr(self, "_docker_character_observed_target", None)
        if (
            request is None
            or observed_target is None
            or not self._docker_character_context_is_current(token)
            or self._lifecycle_active()
        ):
            self._abort_docker_character_creation(
                "Docker target context changed before character creation could run."
            )
            return

        if not self._docker_character_intent.current(self, reserved=True, stopped=True) or is_eve_client_running():
            self._abort_docker_character_creation(pilot_context.CHANGED)
            return
        helper_directory = Path(__file__).resolve().parent / "core" / "helpers"
        backup_directory = (
            config.CONFIG_DIR / "backups" / "docker_character_creation"
        )

        def controller_factory(
            target: ComposeTarget,
        ) -> ManagedDockerCharacterCreationController:
            runner = DockerCommandRunner()
            return ManagedDockerCharacterCreationController(
                target,
                ComposeInspector(runner),
                runner,
                policy=DockerControlPolicy.MANAGED,
                expected_target_identity=observed_target,
                helper_directory=helper_directory,
                backup_directory=backup_directory,
            )

        worker_factory = getattr(
            self,
            "_docker_character_creation_worker_factory",
            None,
        )
        worker = (
            worker_factory(request, observed_target, token)
            if callable(worker_factory)
            else DockerCharacterCreationWorker(
                self._docker_lifecycle_target_factory(),
                controller_factory,
                request,
                policy=DockerControlPolicy.MANAGED,
                expected_target_identity=observed_target,
                request_token=token,
            )
        )
        dialog = self._new_character_dialog
        if dialog is not None:
            dialog.set_busy(True, "CREATING & VERIFYING…")
        def deliver(result):
            if (token is getattr(self, "_docker_character_token", None)
                    and self._docker_character_result is None):
                self._on_docker_character_creation_completed(result)

        self._begin_lifecycle_worker(worker, deliver)

    @pyqtSlot(object)
    def _on_docker_character_creation_completed(self, result: object) -> None:
        """Accept only a result attributed to the still-current target context."""
        current = (
            isinstance(result, DockerCharacterCreationResult)
            and result.request_token is getattr(self, "_docker_character_token", None)
            and self._docker_character_context_is_current(
                result.request_token,
                allow_closing=True,
            )
            and result.target_identity
            == getattr(self, "_docker_character_observed_target", None)
        )
        if current:
            self._docker_character_result = result
            self._lifecycle_after_thread_callback = (
                lambda: self._after_docker_character_creation_worker()
                if self._docker_character_result is result else None
            )
        else:
            dialog = getattr(self, "_new_character_dialog", None)
            closing = bool(getattr(self, "_close_in_progress", False))
            self._clear_docker_character_creation()
            if dialog is not None and not closing:
                dialog.set_busy(False)
                dialog.show_error(
                    "Docker target context changed while character creation was "
                    "finishing. Refresh Docker status before trying again."
                )
        self._lifecycle_result_received = True
        self._finish_lifecycle_if_complete()

    def _after_docker_character_creation_worker(self) -> None:
        """Restore prior services only after a verified success or rollback."""
        result = getattr(self, "_docker_character_result", None)
        token = getattr(self, "_docker_character_token", None)
        if (
            not isinstance(result, DockerCharacterCreationResult)
            or not self._docker_character_context_is_current(
                token,
                allow_closing=True,
            )
        ):
            self._abort_docker_character_creation(pilot_context.CHECK)
            return

        restart_safe = (
            result.restart_safe is True
            and (
                result.cleanup_confirmed is True
                if result.succeeded
                else result.rollback_confirmed is True
            )
        )
        restore_game = bool(self._docker_character_restore_game)
        restore_market = bool(self._docker_character_restore_market)
        closing = bool(getattr(self, "_close_in_progress", False))
        keep_running = bool(
            self._cfg.get("docker_keep_running_on_exit", True)
        )
        should_restore = not closing or keep_running
        if restart_safe and should_restore and (restore_game or restore_market):
            action = (
                DockerLifecycleAction.START_STACK
                if restore_game
                else DockerLifecycleAction.START_MARKET
            )
            began = self._begin_docker_lifecycle(
                action,
                expected_target_identity=result.target_identity,
                on_complete=lambda succeeded, outcome=result: (
                    self._finalize_docker_character_creation(
                        outcome,
                        restore_succeeded=succeeded,
                    )
                ),
                suppress_failure_dialog=True,
            )
            if began:
                return
            self._finalize_docker_character_creation(
                result,
                restore_succeeded=False,
            )
            return
        self._finalize_docker_character_creation(
            result,
            restore_succeeded=None,
        )

    def _finalize_docker_character_creation(
        self,
        result: DockerCharacterCreationResult,
        *,
        restore_succeeded: bool | None,
    ) -> None:
        """Publish one current result after all authorized restoration is done."""
        if result is not getattr(self, "_docker_character_result", None):
            return
        token = getattr(self, "_docker_character_token", None)
        current = (
            self._docker_character_context_is_current(
                token,
                allow_closing=True,
            )
            and result is getattr(self, "_docker_character_result", None)
        )
        request = getattr(self, "_docker_character_request", None)
        source_id = getattr(self, "_docker_character_overview_source_id", None)
        overview_scope = getattr(self, "_docker_character_overview_scope", None)
        closing = bool(getattr(self, "_close_in_progress", False))
        if not current and not closing:
            self._abort_docker_character_creation(pilot_context.CHECK)
            return
        self._clear_docker_character_creation()
        if not current or request is None or closing:
            if closing:
                QTimer.singleShot(0, self._resume_requested_close)
            return

        dialog = self._new_character_dialog
        if result.succeeded:
            overview_error = ""
            if source_id is not None and result.character_id is not None and overview_scope is not None:
                try:
                    add_pending_overview_import(result.character_id, source_id, **overview_scope)
                except Exception as exc:
                    log.exception("Unable to persist pending overview import")
                    overview_error = str(exc) or type(exc).__name__
            self._keep_created_character_visible(request.character_name, result.account_id, result.character_id)
            self._refresh_characters()
            if dialog is not None:
                dialog.set_busy(False)
                dialog.accept()
            created = translate_ui_phrase(
                "The Docker account and character were created and verified."
            )
            if result.cleanup_confirmed is False:
                QMessageBox.warning(
                    self,
                    "Character Created — Cleanup Unconfirmed",
                    f"{created}\n\n"
                    + translate_ui_phrase(
                        "Do not retry creation. EveJS did not confirm final maintenance "
                        "cleanup, so the Compose services were kept stopped. Retain the "
                        "scoped backup and verify the game store before starting services."
                    ),
                )
            elif restore_succeeded is False:
                QMessageBox.warning(
                    self,
                    "Character Created — Services Not Restored",
                    f"{created}\n\n"
                    + translate_ui_phrase(
                        "The prior Compose service state could not be restored automatically."
                    ),
                )
            elif overview_error:
                QMessageBox.warning(
                    self,
                    "Character Created — Overview Not Queued",
                    f"{created}\n\n"
                    + format_ui_phrase(
                        "The pending overview import could not be saved: {error}",
                        error=overview_error,
                    ),
                )
            else:
                QMessageBox.information(self, "Character Created", created)
        else:
            if dialog is not None:
                dialog.set_busy(False)
                message = result.error or "Docker character creation failed."
                if restore_succeeded is False:
                    message += " The prior Compose service state was not restored."
                dialog.show_error(message)
            self._docker_observe_requested.emit()

    def _abort_docker_character_creation(self, message: str) -> None:
        """Release a not-yet-mutating request and keep the dialog actionable."""
        dialog = self._new_character_dialog
        intent = getattr(self, "_docker_character_intent", None)
        self._clear_docker_character_creation()
        if (dialog is not None and (intent is None or intent.dialog is dialog)
                and not getattr(self, "_close_in_progress", False)):
            dialog.set_busy(False)
            dialog.show_error(message)

    def _clear_docker_character_creation(self) -> None:
        self._docker_character_intent = None
        self._docker_character_token = None
        self._docker_character_generation = None
        self._docker_character_target = None
        self._docker_character_observed_target = None
        self._docker_character_request = None
        self._docker_character_overview_source_id = None
        self._docker_character_overview_scope = None
        self._docker_character_result = None
        self._docker_character_restore_game = False
        self._docker_character_restore_market = False

    def _cancel_changed_creation(self, request):
        if request is not self._character_creation_request:
            return
        self._character_creation_request = None
        self._character_creation_intent = None
        self._character_creation_restart_game = False
        self._character_creation_restart_market = False
        self._character_creation_restart_mode = None
        dialog = self._new_character_dialog
        if dialog is not None:
            dialog.set_busy(False)
            dialog.show_error(pilot_context.CHANGED)

    def _begin_character_creation_worker(self, request=None) -> None:
        if request is None or self._character_creation_request is not request:
            return
        dialog = self._new_character_dialog
        bound = getattr(self, "_character_creation_intent", None)
        if bound is None or not bound.current(self, reserved=True, stopped=True) or is_eve_client_running():
            return self._cancel_changed_creation(request)
        if self._native_game_running(fail_closed=True) or is_server_running(
            port=int(Ports.MARKET_RPC)
        ):
            if dialog is not None:
                dialog.set_busy(False)
                dialog.show_error(
                    "An EveJS service is still running; no database changes were made."
                )
            self._character_creation_request = None
            self._character_creation_restart_game = False
            self._character_creation_restart_market = False
            self._character_creation_restart_mode = None
            return

        if not bound.current(self, reserved=True, stopped=True):
            return self._cancel_changed_creation(request)
        self._character_creation_target = bound.target
        self._character_creation_intent = None
        worker_factory = getattr(self, "_character_creation_worker_factory", None)
        worker = (
            worker_factory(request)
            if callable(worker_factory)
            else CharacterCreationWorker(request)
        )
        thread = QThread(self)
        move_worker_to_thread(worker, thread)
        thread.started.connect(worker.run)
        def deliver(value, callback):
            if (self._character_creation_request is request
                    and self._character_creation_outcome is None):
                callback(value)

        worker.completed.connect(lambda value: deliver(value, self._on_character_creation_completed))
        worker.failed.connect(lambda value: deliver(value, self._on_character_creation_failed))
        thread.finished.connect(
            self._on_character_creation_thread_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        self._character_creation_thread = thread
        self._character_creation_worker = worker
        self._character_creation_outcome = None
        self._character_creation_thread_finished = False
        thread.start()

    @pyqtSlot(object)
    def _on_character_creation_completed(self, result: CharacterCreationResult) -> None:
        self._character_creation_outcome = result
        self._finish_character_creation_if_complete()

    @pyqtSlot(object)
    def _on_character_creation_failed(self, failure: CharacterCreationFailure) -> None:
        self._character_creation_outcome = failure
        self._finish_character_creation_if_complete()

    @pyqtSlot()
    def _on_character_creation_thread_finished(self) -> None:
        if self.sender() is not self._character_creation_thread:
            return
        self._character_creation_thread_finished = True
        self._finish_character_creation_if_complete()

    def _finish_character_creation_if_complete(self) -> None:
        if (
            self._character_creation_outcome is None
            or not self._character_creation_thread_finished
        ):
            return
        outcome = self._character_creation_outcome
        thread = self._character_creation_thread
        self._character_creation_thread = None
        self._character_creation_worker = None
        self._character_creation_request = None
        self._character_creation_outcome = None
        self._character_creation_thread_finished = False
        if thread is not None:
            thread.deleteLater()

        target = getattr(self, "_character_creation_target", None)
        self._character_creation_target = None
        if target is not None and not target.current(self):
            self._character_creation_restart_game = False
            self._character_creation_restart_market = False
            self._character_creation_restart_mode = None
            if self._close_in_progress:
                QTimer.singleShot(0, self._resume_requested_close)
                return
            message = translate_ui_phrase(pilot_context.CHECK)
            if getattr(outcome, "message", ""):
                message += "\n\n" + outcome.message
            dialog = getattr(self, "_new_character_dialog", None)
            if dialog is not None and getattr(dialog, "_character_target", None) == target:
                dialog.set_busy(False)
                dialog.show_error(message)
            else:
                QMessageBox.warning(self, "Selection Changed", message)
            return
        restart_safe = (isinstance(outcome, CharacterCreationResult) or
                        (isinstance(outcome, CharacterCreationFailure) and outcome.restart_safe is True))
        if self._close_in_progress or not restart_safe:
            self._character_creation_restart_game = False
            self._character_creation_restart_market = False
            self._character_creation_restart_mode = None
        else:
            # Begin restoring the previous runtime state before showing a modal
            # result dialog. QMessageBox runs a nested event loop, so readiness
            # signals can continue to arrive while the user reads the result.
            self._restart_services_after_character_creation()

        dialog = self._new_character_dialog
        if isinstance(outcome, CharacterCreationResult):
            source_id = outcome.request.overview_source_character_id
            overview_state_error = ""
            if source_id is not None:
                try:
                    add_pending_overview_import(outcome.character_id, source_id, **self._overview_kwargs())
                except Exception as exc:
                    log.exception("Unable to persist pending overview import")
                    overview_state_error = str(exc) or type(exc).__name__
            self._keep_created_character_visible(outcome.request.character_name, outcome.account_id, outcome.character_id)
            self._refresh_characters()
            if dialog is not None:
                dialog.set_busy(False)
                dialog.accept()
            if not self._close_in_progress:
                overview_note = ""
                if source_id is not None:
                    if source_id in self._snapshot_ready_ids():
                        overview_note = " " + translate_ui_phrase(
                            "The captured source overview will be imported on the new "
                            "character's first launcher login."
                        )
                    else:
                        source_name = next(
                            (
                                character.name
                                for account in self._accounts
                                for character in account.characters
                                if character.char_id == source_id
                            ),
                            "the selected source character",
                        )
                        overview_note = " " + format_ui_phrase(
                            "Next, launch '{source_name}' once through the launcher to "
                            "capture its overview. Then launch the new character to apply "
                            "the queued copy.",
                            source_name=source_name,
                        )
                created_message = (
                    format_ui_phrase(
                        "Created account '{username}' and character '{character_name}'.",
                        username=outcome.request.username,
                        character_name=outcome.request.character_name,
                    )
                    + overview_note
                )
                if overview_state_error:
                    QMessageBox.warning(
                        self,
                        "Character Created — Overview Not Queued",
                        f"{created_message}\n\n"
                        + format_ui_phrase(
                            "The pending overview import could not be saved: {error}",
                            error=overview_state_error,
                        ),
                    )
                else:
                    QMessageBox.information(
                        self,
                        "Character Created",
                        created_message,
                    )
        else:
            message = outcome.message
            if not restart_safe:
                message = translate_ui_phrase('The launcher could not verify the save. Keep Game and Market stopped and review the backup before restarting.') + "\n\n" + message
            if dialog is not None:
                dialog.set_busy(False)
                dialog.show_error(message)
            elif not self._close_in_progress:
                QMessageBox.critical(self, "New Character", message)

        if self._close_in_progress:
            QTimer.singleShot(0, self._resume_requested_close)

    def _restart_services_after_character_creation(self) -> None:
        restart_game = self._character_creation_restart_game
        restart_market = self._character_creation_restart_market
        restart_mode = self._character_creation_restart_mode
        self._character_creation_restart_game = False
        self._character_creation_restart_market = False
        self._character_creation_restart_mode = None
        if not restart_game and not restart_market:
            return
        if not self._start_service_sequence(
            start_market=restart_market,
            start_game=restart_game,
            mode=restart_mode,
            on_ready=None,
            error_title="Service Restore Failed",
        ):
            QMessageBox.warning(
                self,
                "Service Restore",
                "Character creation finished, but the prior EveJS services could "
                "not be restarted automatically.",
            )

    def _on_delete_character_requested(
        self,
        username: str,
        character_name: str,
        character_id: int,
    ) -> None:
        self._request_character_deletion(
            username,
            character_name,
            character_id,
            CharacterDeletionScope.CHARACTER,
        )

    def _character_action_identity(
        self, username: str, character_name: str, character_id: int,
    ) -> tuple[int, int] | None:
        matches = [
            (account.account_id, character.char_id)
            for account in self._accounts if account.username == username and account.account_id > 0
            for character in account.characters
            if character.char_id == character_id and character_id > 0 and character.name == character_name
        ]
        return matches[0] if len(matches) == 1 else None

    def _character_rename_target(self) -> tuple[str, str, str] | None:
        selection = getattr(self, "_data_selection", None)
        root = self._cfg.get("evejs_root", "")
        if not Path(root).is_absolute() or selection is None or self._data_load_error or getattr(self, "_data_load_warning", ""):
            return None
        if self._docker_mode() and (
            not self._docker_managed() or selection.target_identity != self._current_observed_docker_target_identity()
        ):
            return None
        return (
            self._cfg.get("active_installation_profile", ""),
            root,
            selection.target_identity,
        )

    def _on_rename_character_requested(self, username: str, character_name: str, character_id: int) -> None:
        from .core.application_operations import active_mutations, running_runtime_components
        from .core.character_rename import CharacterRenameError, CharacterRenameRequest, rename_character
        from .workers.character_rename_worker import CharacterRenameWorker

        title = "Rename Character…"
        if self._docker_mode() and not self._docker_managed():
            QMessageBox.information(self, title, "Managed Docker mode is required; Connect-only mode is read-only.")
            return
        if pilot_context.offline_blocked(self):
            QMessageBox.warning(self, title, pilot_context.UNSUPPORTED)
            return
        bound = pilot_context.Target.capture(self)
        target = self._character_rename_target()
        identity = self._character_action_identity(username, character_name, character_id)
        if target is None or identity is None:
            QMessageBox.warning(self, title, "Wait for the current EveJS character data to finish loading.")
            return
        if active_mutations(self) or self._close_in_progress:
            QMessageBox.information(self, title, "Wait for the current launcher operation to finish.")
            return
        if running_runtime_components(self):
            QMessageBox.information(self, title, "Stop Game and Market and close all EVE clients before renaming.")
            return

        new_name, accepted = QInputDialog.getText(
            self, title,
            format_ui_phrase("New name for {character} on account {account}", character=character_name, account=username),
            text=character_name,
        )
        if not accepted or new_name == character_name:
            return
        if (
            bound is None or not bound.current(self) or pilot_context.offline_blocked(self)
            or self._character_rename_target() != target
            or self._character_action_identity(username, character_name, character_id) != identity
        ):
            QMessageBox.warning(self, title, "The selected account or character changed. Refresh and try again.")
            return
        if active_mutations(self) or self._close_in_progress or running_runtime_components(self):
            QMessageBox.warning(self, title, "Stop Game and Market and close all EVE clients before renaming.")
            return

        updated = dict(self._cfg)
        if migrate_legacy_visibility(updated, self._accounts) and not self._persist_character_visibility(updated):
            QMessageBox.warning(self, title, "Could not save character visibility rules.")
            return

        request = CharacterRenameRequest(Path(target[1]), dict(self._cfg), username, *identity, character_name, new_name)
        compose_factory = self._docker_lifecycle_target_factory() if self._docker_mode() else None

        def operation():
            if is_eve_client_running():
                raise CharacterRenameError("Stop Game and Market and close all EVE clients before renaming.")
            current = request
            if compose_factory is not None:
                current = replace(request, compose_target=compose_factory(), target_identity=target[2])
            return rename_character(current)

        thread = QThread(self)
        worker = CharacterRenameWorker(operation)
        thread.finished.connect(self._on_character_rename_finished, Qt.ConnectionType.QueuedConnection)
        move_worker_to_thread(worker, thread)
        thread.started.connect(worker.run)
        progress = QProgressDialog(self)
        progress.setWindowTitle(translate_ui_phrase(title))
        progress.setLabelText(translate_ui_phrase("Preparing a recoverable backup..."))
        progress.setRange(0, 0)
        progress.setCancelButton(None)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._character_rename_thread = thread
        self._character_rename_target_bound = bound
        self._character_rename_worker = worker
        self._character_rename_progress = progress
        self._set_operation_controls_busy(True)
        progress.show()
        try:
            thread.start()
        except RuntimeError:
            log.exception("Unable to start the character rename worker")
            if not thread.isRunning():
                from PyQt6 import sip
                sip.delete(worker)
                self._finish_character_rename(thread, None)

    @pyqtSlot()
    def _on_character_rename_finished(self) -> None:
        thread = self.sender()
        if thread is None or thread is not getattr(self, "_character_rename_thread", None):
            return
        self._finish_character_rename(thread, self._character_rename_worker.outcome)

    def _finish_character_rename(self, thread: QThread, outcome: object) -> None:
        from .core.character_rename import CharacterRenameError, CharacterRenameResult

        self._character_rename_thread = None
        self._character_rename_worker = None
        self._character_rename_progress.close()
        self._character_rename_progress.deleteLater()
        self._character_rename_progress = None
        thread.deleteLater()
        self._set_operation_controls_busy(False)
        bound = getattr(self, "_character_rename_target_bound", None)
        self._character_rename_target_bound = None
        if bound is not None and not bound.current(self):
            message = translate_ui_phrase(pilot_context.CHECK)
            if isinstance(outcome, CharacterRenameError):
                message += "\n\n" + translate_ui_phrase(str(outcome))
                if outcome.backup_path:
                    message += "\n\n" + format_ui_phrase("Backup: {path}", path=str(outcome.backup_path))
            QMessageBox.warning(self, "Selection Changed", message)
            return
        self._refresh_characters()
        title = "Rename Character…"
        if isinstance(outcome, CharacterRenameResult):
            if outcome.changed:
                QMessageBox.information(self, title, format_ui_phrase("Character renamed to {name}.", name=outcome.name))
        elif isinstance(outcome, CharacterRenameError):
            message = translate_ui_phrase(str(outcome))
            if getattr(outcome, "needs_review", False) and getattr(outcome, "backup_path", None):
                message += "\n\n" + format_ui_phrase("Backup: {path}", path=str(outcome.backup_path))
            QMessageBox.warning(self, title, message)
        else:
            QMessageBox.warning(self, title, "Unable to verify the character rename. See launcher logs.")

    def _on_delete_account_requested(
        self,
        username: str,
        character_name: str,
        character_id: int,
    ) -> None:
        self._request_character_deletion(
            username,
            character_name,
            character_id,
            CharacterDeletionScope.ACCOUNT,
        )

    def _request_character_deletion(
        self,
        username: str,
        character_name: str,
        character_id: int,
        scope: CharacterDeletionScope,
    ) -> None:
        """Confirm and coordinate one exact offline Native deletion."""
        if self._docker_mode():
            QMessageBox.information(
                self,
                "Delete Character or Account",
                "Launcher-managed deletion is currently available for Native "
                "EveJS installations only.",
            )
            return
        if any(
            (
                self._character_creation_thread is not None,
                self._character_deletion_thread is not None,
                self._overview_patch_thread is not None,
                self._client_launch_thread is not None,
                self._launch_queue is not None,
                self._lifecycle_active(),
            )
        ):
            QMessageBox.information(
                self,
                "Launcher Busy",
                "Wait for the current launcher operation to finish.",
            )
            return
        if self._tracker.running_count or is_eve_client_running():
            QMessageBox.warning(
                self,
                "EVE Clients Running",
                "Close every EVE client before deleting a character or account.",
            )
            return

        account = next(
            (candidate for candidate in self._accounts if candidate.username == username),
            None,
        )
        character = next(
            (
                candidate
                for candidate in (account.characters if account is not None else [])
                if candidate.char_id == character_id
                and candidate.name == character_name
            ),
            None,
        )
        if account is None or character is None or account.account_id <= 0:
            QMessageBox.warning(
                self,
                "Selection Changed",
                "The selected account or character changed. Refresh and try again.",
            )
            self._refresh_characters()
            return
        if (
            scope is CharacterDeletionScope.CHARACTER
            and len(account.characters) <= 1
        ):
            QMessageBox.information(
                self,
                "Delete Account Instead",
                f"'{character_name}' is the only character on '{username}'.\n\n"
                "Use Delete Account so the empty account does not become inaccessible.",
            )
            return

        if pilot_context.offline_blocked(self):
            QMessageBox.warning(self, "Delete Character or Account", pilot_context.UNSUPPORTED)
            return
        from .core.character_confirmation import Confirmation
        bound = Confirmation.capture(self, username, character_id, character_name)

        def unchanged():
            return (bound is not None and bound.current(self)
                    and not pilot_context.offline_blocked(self) and not is_eve_client_running())

        if not unchanged():
            return self._cancel_changed_deletion()
        game_active = self._native_game_running(fail_closed=True)
        market_active = self._is_market_running()
        game_owned = self._server_process_alive()
        market_owned = (
            self._market_proc is not None and self._market_proc.poll() is None
        )
        if game_active and not game_owned:
            QMessageBox.warning(
                self,
                "External Game Server",
                "The game server was started outside this launcher. Stop it from "
                "its original console before deleting data.",
            )
            return
        if market_active and not market_owned:
            QMessageBox.warning(
                self,
                "External Market Server",
                "The market server was started outside this launcher. Stop it "
                "before deleting data.",
            )
            return

        restart_mode: str | None = None
        if game_owned:
            resolved = self._resolve_server_start()
            if resolved is None:
                return
            restart_mode = resolved[0]

        names = ", ".join(candidate.name for candidate in account.characters)
        confirmation_target = (
            username
            if scope is CharacterDeletionScope.ACCOUNT
            else character_name
        )
        confirmation_text = format_character_deletion_confirmation(
            scope.value,
            username=username,
            character_name=character_name,
            character_names=names,
            character_count=len(account.characters),
            services_owned=game_owned or market_owned,
        )
        if not unchanged():
            return self._cancel_changed_deletion()
        reply = QMessageBox.question(
            self,
            "Confirm EveJS Deletion",
            confirmation_text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if not unchanged():
            return self._cancel_changed_deletion()
        expected = f"DELETE {confirmation_target}"
        typed, accepted = QInputDialog.getText(
            self,
            "Type to Confirm",
            f"Type exactly:\n{expected}",
        )
        if not accepted:
            return
        if typed != expected:
            QMessageBox.warning(
                self,
                "Deletion Cancelled",
                "The confirmation text did not match. No data was changed.",
            )
            return

        if not self._update_allows_mutation():
            return
        if not unchanged():
            return self._cancel_changed_deletion()
        directory = bound.review.selection[0]
        request = CharacterDeletionRequest(
            evejs_root=str(directory[0]),
            reviewed_directory=directory,
            reviewed_roster=bound.identity[2],
            username=username,
            account_id=account.account_id,
            character_id=character_id,
            character_name=character_name,
            scope=scope,
        )
        self._character_deletion_request = request
        self._character_deletion_confirmation = bound
        self._character_deletion_restart_game = game_owned
        self._character_deletion_restart_market = market_owned
        self._character_deletion_restart_mode = restart_mode
        progress = QProgressDialog(self)
        progress.setWindowTitle(translate_ui_phrase("EveJS Deletion"))
        progress.setLabelText(
            translate_ui_phrase("Preparing a recoverable backup...")
        )
        progress.setRange(0, 0)
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setAutoClose(False)
        progress.show()
        self._character_deletion_progress = progress
        if (self._character_deletion_request is not request or not bound.current(self, reserved=True)
                or is_eve_client_running()):
            return self._cancel_changed_deletion(request)
        if not self._run_stop_sequence(
            stop_game=game_owned,
            stop_market=market_owned,
            on_complete=lambda: self._begin_character_deletion_worker(request),
        ):
            self._character_deletion_request = None
            self._character_deletion_confirmation = None
            self._character_deletion_restart_game = False
            self._character_deletion_restart_market = False
            self._character_deletion_restart_mode = None
            self._character_deletion_progress = None
            progress.close()
            progress.deleteLater()
            QMessageBox.warning(
                self,
                "Deletion Cancelled",
                "The EveJS services could not be prepared safely. No database "
                "changes were made.",
            )

    def _cancel_changed_deletion(self, request=None):
        if request is not None:
            if self._character_deletion_request is not request:
                return
            progress = self._character_deletion_progress
            self._character_deletion_progress = None
            self._character_deletion_request = None
            self._character_deletion_confirmation = None
            self._character_deletion_restart_game = False
            self._character_deletion_restart_market = False
            self._character_deletion_restart_mode = None
            if progress is not None:
                progress.close()
                progress.deleteLater()
        QMessageBox.warning(
            self, "Selection Changed",
            "The selected account or character changed. Refresh and try again.",
        )

    def _begin_character_deletion_worker(self, request=None) -> None:
        if request is None or self._character_deletion_request is not request:
            return
        bound = getattr(self, "_character_deletion_confirmation", None)
        if bound is None or not bound.current(self, reserved=True, stopped=True) or is_eve_client_running():
            return self._cancel_changed_deletion(request)
        if self._native_game_running(fail_closed=True) or is_server_running(
            port=int(Ports.MARKET_RPC)
        ):
            progress = self._character_deletion_progress
            self._character_deletion_progress = None
            if progress is not None:
                progress.close()
                progress.deleteLater()
            self._character_deletion_request = None
            self._character_deletion_confirmation = None
            self._character_deletion_restart_game = False
            self._character_deletion_restart_market = False
            self._character_deletion_restart_mode = None
            QMessageBox.warning(
                self,
                "Deletion Cancelled",
                "An EveJS service is still running; no database changes were made.",
            )
            return
        progress = self._character_deletion_progress
        if progress is not None:
            progress.setLabelText(
                translate_ui_phrase("Backing up, deleting, and verifying...")
            )

        # Modal progress updates can process input events.
        if (self._character_deletion_request is not request
                or not bound.current(self, reserved=True, stopped=True) or is_eve_client_running()):
            return self._cancel_changed_deletion(request)
        target = pilot_context.Target.capture(self)
        if target is None or target.selection != bound.review.selection or pilot_context.offline_blocked(self):
            return self._cancel_changed_deletion(request)
        self._character_deletion_target = target
        self._character_deletion_confirmation = None
        worker_factory = getattr(self, "_character_deletion_worker_factory", None)
        worker = (
            worker_factory(request)
            if callable(worker_factory)
            else CharacterDeletionWorker(request)
        )
        thread = QThread(self)
        move_worker_to_thread(worker, thread)
        thread.started.connect(worker.run)
        def deliver(value, callback):
            if (self._character_deletion_request is request
                    and self._character_deletion_outcome is None):
                callback(value)

        worker.completed.connect(lambda value: deliver(value, self._on_character_deletion_completed))
        worker.failed.connect(lambda value: deliver(value, self._on_character_deletion_failed))
        thread.finished.connect(
            self._on_character_deletion_thread_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        self._character_deletion_thread = thread
        self._character_deletion_worker = worker
        self._character_deletion_outcome = None
        self._character_deletion_thread_finished = False
        thread.start()

    @pyqtSlot(object)
    def _on_character_deletion_completed(self, result: CharacterDeletionResult) -> None:
        self._character_deletion_outcome = result
        self._finish_character_deletion_if_complete()

    @pyqtSlot(object)
    def _on_character_deletion_failed(self, failure: CharacterDeletionFailure) -> None:
        self._character_deletion_outcome = failure
        self._finish_character_deletion_if_complete()

    @pyqtSlot()
    def _on_character_deletion_thread_finished(self) -> None:
        if self.sender() is not self._character_deletion_thread:
            return
        self._character_deletion_thread_finished = True
        self._finish_character_deletion_if_complete()

    def _finish_character_deletion_if_complete(self) -> None:
        if (
            self._character_deletion_outcome is None
            or not self._character_deletion_thread_finished
        ):
            return
        outcome = self._character_deletion_outcome
        thread = self._character_deletion_thread
        self._character_deletion_thread = None
        self._character_deletion_worker = None
        self._character_deletion_request = None
        self._character_deletion_outcome = None
        self._character_deletion_thread_finished = False
        if thread is not None:
            thread.deleteLater()
        progress = self._character_deletion_progress
        self._character_deletion_progress = None
        if progress is not None:
            progress.close()
            progress.deleteLater()

        target = getattr(self, "_character_deletion_target", None)
        self._character_deletion_target = None
        if target is not None and not target.current(self):
            self._character_deletion_restart_game = False
            self._character_deletion_restart_market = False
            self._character_deletion_restart_mode = None
            if self._close_in_progress:
                QTimer.singleShot(0, self._resume_requested_close)
                return
            message = translate_ui_phrase(pilot_context.CHECK)
            if getattr(outcome, "message", ""):
                message += "\n\n" + outcome.message
            QMessageBox.warning(self, "Selection Changed", message)
            return
        restart_safe = (isinstance(outcome, CharacterDeletionResult) or
                        (isinstance(outcome, CharacterDeletionFailure) and outcome.restart_safe is True))
        if self._close_in_progress or not restart_safe:
            self._character_deletion_restart_game = False
            self._character_deletion_restart_market = False
            self._character_deletion_restart_mode = None
        else:
            self._restart_services_after_character_deletion()

        if isinstance(outcome, CharacterDeletionResult):
            try:
                remove_characters_from_overview_state(
                    list(outcome.deleted_character_ids), **self._overview_kwargs()
                )
            except Exception:
                log.exception("Unable to prune overview state after deletion")
            group_cleanup_error = False
            target_identity = getattr(self, "_group_target_identity", None)
            if target_identity:
                current_groups = getattr(self, "_group_state", TargetGroupState())
                updated_groups = prune_deleted_characters(
                    current_groups,
                    outcome.deleted_character_ids,
                )
                if updated_groups != current_groups:
                    try:
                        save_target_groups(self.__dict__.get("_group_storage_identity") or target_identity, updated_groups)
                        self._group_state = updated_groups
                    except (OSError, GroupValidationError):
                        group_cleanup_error = True
                        log.exception(
                            "Unable to prune character groups after deletion"
                        )
            deleted_names = set(outcome.deleted_character_names)
            hidden = [
                name
                for name in self._cfg.get("hidden_characters", [])
                if name not in deleted_names
            ]
            never = [
                name
                for name in self._cfg.get("never_hide_characters", [])
                if name not in deleted_names
            ]
            if (
                hidden != self._cfg.get("hidden_characters", [])
                or never != self._cfg.get("never_hide_characters", [])
            ):
                self._cfg["hidden_characters"] = hidden
                self._cfg["never_hide_characters"] = never
                config.save(self._cfg)
            updated = dict(self._cfg)
            deleted_ids = set(outcome.deleted_character_ids)
            for field in ("hidden_character_ids", "never_hide_character_ids"):
                original = visibility_ids(self._cfg.get(field, []))
                retained = {identity for identity in original if identity[1] not in deleted_ids}
                if retained != original:
                    store_visibility_ids(updated, field, retained)
            self._persist_character_visibility(updated)
            PortraitCache.clear()
            self._refresh_characters()
            if not self._close_in_progress:
                if outcome.account_deleted:
                    summary = format_ui_phrase(
                        "Deleted account '{username}' and {count} character(s).",
                        username=outcome.request.username,
                        count=len(outcome.deleted_character_ids),
                    )
                else:
                    summary = format_ui_phrase(
                        "Deleted character '{character_name}'. Account '{username}' "
                        "was retained.",
                        character_name=outcome.request.character_name,
                        username=outcome.request.username,
                    )
                recovery = format_ui_phrase(
                    "Account profile/settings folders were preserved. A recovery "
                    "backup is retained at:\n{backup_path}",
                    backup_path=outcome.backup_path,
                )
                group_note = (
                    "\n\n"
                    + translate_ui_phrase(
                        "One or more group memberships could not be saved; open Manage "
                        "Groups to remove missing entries."
                    )
                    if group_cleanup_error
                    else ""
                )
                QMessageBox.information(
                    self,
                    "Deletion Complete",
                    f"{summary}\n\n{recovery}{group_note}",
                )
        elif not self._close_in_progress:
            QMessageBox.critical(
                self,
                "Deletion Failed",
                translate_ui_phrase('The original save was preserved.' if restart_safe else 'The launcher could not verify the save. Keep Game and Market stopped and review the backup before restarting.')
                + "\n\n" + outcome.message,
            )

        if self._close_in_progress:
            QTimer.singleShot(0, self._resume_requested_close)

    def _restart_services_after_character_deletion(self) -> None:
        restart_game = self._character_deletion_restart_game
        restart_market = self._character_deletion_restart_market
        restart_mode = self._character_deletion_restart_mode
        self._character_deletion_restart_game = False
        self._character_deletion_restart_market = False
        self._character_deletion_restart_mode = None
        if not restart_game and not restart_market:
            return
        if not self._start_service_sequence(
            start_market=restart_market,
            start_game=restart_game,
            mode=restart_mode,
            on_ready=None,
            error_title="Service Restore Failed",
        ):
            QMessageBox.warning(
                self,
                "Service Restore",
                "Deletion finished, but the prior EveJS services could not be "
                "restarted automatically.",
            )

    def _make_client_launch_request(
        self,
        username: str,
        character_name: str,
        character_id: int | None = None,
        *,
        show_errors: bool = False,
        launch_context: ClientLaunchContext | None = None,
    ) -> ClientLaunchRequest | None:
        """Validate current GUI state and capture immutable launch inputs."""
        current_context, context_error = self._resolve_client_launch_context()
        if current_context is None or (
            launch_context is not None and launch_context != current_context
        ):
            if current_context is not None:
                context_error = (
                    "Docker endpoint context is not current for the selected target. "
                    "Wait for Docker status to refresh, then try again."
                )
            if show_errors:
                if self._docker_mode():
                    self._docker_unavailable(context_error)
                else:
                    QMessageBox.warning(self, "Invalid Configuration", context_error)
            return None
        launch_context = current_context
        evejs_root = str(self._cfg.get("evejs_root", ""))
        client_path = str(self._cfg.get("client_path", ""))
        if not evejs_root or not client_path:
            if show_errors:
                QMessageBox.warning(
                    self,
                    "Not Configured",
                    "EveJS root or client path not set.",
                )
            return None
        resolved_client_path = self._resolve_configured_client_path(
            client_path,
            evejs_root,
        )
        if resolved_client_path is None:
            if show_errors:
                QMessageBox.warning(
                    self,
                    "Invalid EVE Client Path",
                    "Select the copied EVE client tq folder in Settings. It must "
                    "contain start.ini and bin64\\exefile.exe.",
                )
            return None
        client_path = str(resolved_client_path)
        if self._tracker.is_account_running(username):
            return None
        if username in getattr(self, "_pending_client_launches", set()):
            return None

        auto_login_enabled = bool(
            self._cfg.get("auto_login_enabled", True)
        )
        docker = self._docker_mode()
        overview_bridge = None
        overview_scope = self._overview_kwargs() if character_id is not None and (
            not docker or any(
                account.username == username and not account.banned
                and any(character.char_id == character_id for character in account.characters)
                for account in getattr(self, "_accounts", ())
            )
        ) else None
        if overview_scope is not None:
            source_id = pending_overview_source(character_id, **overview_scope)
            patch_status = inspect_overview_patch(client_path)
            if patch_status.state is OverviewPatchState.PATCHED:
                try:
                    overview_bridge = prepare_overview_launch(
                        character_id,
                        separate_settings=self._cfg.get("client_settings_mode", "separate") == "separate",
                        **self._overview_kwargs(launch=True),
                    )
                except OverviewSeparateSettingsRequired:
                    if show_errors:
                        QMessageBox.information(
                            self, "Copy overview once",
                            "Save the Separate settings option first so the recipients can keep their own changes.",
                        )
                    return None
                except OverviewSnapshotRequired as exc:
                    source_id = exc.source_character_id or source_id
                    source_name = next(
                        (
                            character.name
                            for account in self._accounts
                            for character in account.characters
                            if character.char_id == source_id
                        ),
                        "the selected source character",
                    )
                    message = (
                        f"Launch {source_name} once through the launcher first. "
                        "Its overview snapshot has not been captured yet."
                    )
                    log.warning("Blocked pending overview import: %s", message)
                    if show_errors:
                        QMessageBox.information(self, "Overview Copy", message)
                    return None
            elif source_id is not None:
                message = (
                    "This character has a pending overview import. Install the "
                    "overview client patch before its first login."
                )
                if show_errors:
                    QMessageBox.information(self, "Overview Copy", message)
                return None

        docker_auto_login_probe = None
        new_account_requested = docker and not character_name and not any(
            account.username == username for account in getattr(self, "_accounts", ())
        )
        from .core.host import IS_LINUX
        if docker and (auto_login_enabled or new_account_requested or IS_LINUX or overview_bridge is not None):
            try:
                docker_auto_login_probe = DockerAutoLoginProbe(
                    target=self._docker_log_target_factory()(),
                    expected_game_runtime_identity=getattr(
                        getattr(self, "_runtime_snapshot", None), "game_runtime_identity", "",
                    ),
                )
            except Exception:
                # The worker reports a sanitized diagnostic if authority is unavailable.
                docker_auto_login_probe = None

        # Account-only login has no authenticated character IDs yet. Use its
        # independent login profile until normal character launches can apply
        # the configured shared character settings.
        settings_mode = (
            "separate" if character_id is None
            else str(self._cfg.get("client_settings_mode", "separate"))
        )
        from .core.profiles import account_profiles_root
        profile_root = account_profiles_root(
            client_profiles_root(self._cfg, Path(PROFILES_ROOT)), username,
            (account.username for account in getattr(self, "_accounts", ())),
        )
        settings_storage_identity = None
        selection = getattr(self, "_data_selection", None)
        if settings_mode == "shared" and selection is not None:
            identity = installation_group_identity(self._cfg, selection)
            if identity.startswith("installation-groups:"):
                settings_storage_identity = identity
        previous_lu_profile = None
        if (self._cfg.get("installation_kind") == "living_universe"
                and (IS_LINUX or (docker and settings_storage_identity))
                and (not docker or getattr(selection, "target_identity", None) == launch_context.target_identity)):
            from .core.lu_shared_settings import previous_profile_for_launch
            previous_lu_profile = previous_profile_for_launch(self._cfg, selection)
        return ClientLaunchRequest(
            username=username,
            character_name=character_name,
            evejs_root=evejs_root,
            client_path=client_path,
            profiles_root=profile_root,
            launch_context=launch_context,
            previous_lu_profile=previous_lu_profile,
            character_id=character_id,
            auto_login_enabled=auto_login_enabled,
            hide_console=auto_login_enabled or character_id is None,
            docker_auto_login_probe=docker_auto_login_probe,
            require_account_creation=new_account_requested,
            linux_setup_root=str(self._cfg.get("linux_setup_root", "")),
            client_renderer=self._cfg.get("client_renderer", "auto"),
            docker_mod_operation=(self._mod_coordinator._context() if getattr(self, "_mod_coordinator", None) is not None
                                  and self._docker_managed() else None),
            overview_bridge=overview_bridge,
            client_settings_mode=settings_mode,
            shared_settings_folder=(
                str(self._cfg.get("shared_settings_folder", ""))
                if settings_mode == "shared" else ""
            ),
            account_id=next((account.account_id for account in getattr(self, "_accounts", ())
                             if account.username == username), None),
            shared_settings_source=(
                SharedSettingsSource.from_config(self._cfg.get("shared_settings_source"))
                if settings_mode == "shared" else None
            ),
            shared_settings_storage_identity=settings_storage_identity,
            shared_settings_storage_root=(
                client_profiles_root(self._cfg, Path(PROFILES_ROOT)).parent / "SharedProfiles"
                if settings_storage_identity is not None else None
            ),
        )

    @staticmethod
    def _resolve_configured_client_path(
        client_path: str,
        evejs_root: str,
    ) -> Path | None:
        """Testable seam for the canonical copied-client path contract."""
        return resolve_client_tq_path(client_path, evejs_root)

    def _finalize_client_launch(
        self,
        result: ClientLaunchResult,
    ) -> None:
        """Track a successfully created process and start its window restorer."""
        request = result.request
        from .core.host import IS_WINDOWS

        client = self._tracker.add(
            request.username,
            request.character_name,
            result.process,
        )
        window_args = (result.process,)
        if IS_WINDOWS:
            client.watch_first_window = True
            if not getattr(self, "_client_window_signal_connected", False):
                self._client_window_detected.connect(self._refresh_character_views, Qt.ConnectionType.QueuedConnection)
                self._client_window_signal_connected = True
            window_args = (result.process, 60, client, self._client_window_detected)
        if client is not None:
            client.character_id = request.character_id
        sessions = getattr(self, "_client_sessions", None)
        if sessions is not None:
            sessions.save(self._tracker, self._cfg)
        log.info(
            "Launched client for %s as %s (pid=%s auto_login_requested=%s character_id=%s)",
            request.username,
            request.character_name,
            result.process.pid,
            request.auto_login_enabled,
            request.character_id,
        )
        threading.Thread(
            target=_restore_eve_window,
            args=window_args,
            daemon=True,
        ).start()


    def _set_client_launch_pending(
        self,
        request: ClientLaunchRequest,
        pending: bool,
    ) -> None:
        pending_accounts = getattr(self, "_pending_client_launches", None)
        if pending_accounts is None:
            pending_accounts = set()
            self._pending_client_launches = pending_accounts
        if pending:
            pending_accounts.add(request.username)
        else:
            pending_accounts.discard(request.username)
        page = getattr(self, "_characters_page", None)
        setter = getattr(page, "set_account_launching", None)
        if callable(setter):
            setter(request.username, request.character_name, pending)

    def _start_client_launch(
        self,
        username: str,
        character_name: str,
        character_id: int | None = None,
        *,
        show_errors: bool = False,
        launch_context: ClientLaunchContext | None = None,
        from_queue: bool = False,
    ) -> bool:
        """Start one non-blocking profile preparation and client spawn."""
        if self.__dict__.get("_data_load_error") and self.__dict__.get("_accounts"):
            return False
        if self._lifecycle_active():
            log.info(
                "Ignored client launch while a server/mod lifecycle is active (%s)",
                username,
            )
            if show_errors and not self._close_in_progress:
                QMessageBox.information(
                    self,
                    "Runtime Change In Progress",
                    "Wait for the active server or mod operation to finish before "
                    "launching an EVE client.",
                )
            return False
        if getattr(self, "_client_launch_thread", None) is not None:
            log.info(
                "Ignored duplicate client launch while another launch is active (%s)",
                username,
            )
            return False
        request = self._make_client_launch_request(
            username,
            character_name,
            character_id,
            show_errors=show_errors,
            launch_context=launch_context,
        )
        if request is None:
            return False

        worker_factory = getattr(self, "_client_launch_worker_factory", None)
        worker = (
            worker_factory(request)
            if callable(worker_factory)
            else ClientLaunchWorker(request, _perform_client_launch)
        )
        thread = QThread(self)
        move_worker_to_thread(worker, thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._on_client_launch_completed)
        worker.failed.connect(self._on_client_launch_failed)
        thread.finished.connect(
            self._on_client_launch_thread_finished,
            Qt.ConnectionType.QueuedConnection,
        )

        self._client_launch_thread = thread
        self._client_launch_worker = worker
        self._client_launch_request = request
        self._client_launch_show_errors = show_errors
        self._client_launch_from_queue = from_queue
        self._client_launch_result_received = False
        self._client_launch_thread_finished = False
        self._client_launch_succeeded = False
        self._client_launch_result = None
        try:
            thread.start()
        except Exception as exc:
            log.exception("Unable to start client launch thread for %s", username)
            self._client_launch_thread = None
            self._client_launch_worker = None
            self._client_launch_request = None
            self._client_launch_show_errors = False
            self._client_launch_from_queue = False
            self._client_launch_result_received = False
            self._client_launch_thread_finished = False
            self._client_launch_succeeded = False
            self._client_launch_result = None
            thread.deleteLater()
            if show_errors and not self._close_in_progress:
                QMessageBox.critical(
                    self,
                    "Launch Error",
                    str(exc).strip() or "The client launch worker could not start.",
                )
            return False
        self._set_client_launch_pending(request, True)
        log.info(
            "Queued client launch for %s as %s",
            request.username,
            request.character_name,
        )
        if not from_queue and request.character_name:
            self._announce_shipboard(
                VoiceEvent.CHARACTER_LAUNCHING,
                character_name=request.character_name,
            )
        return True

    @pyqtSlot(object)
    def _on_client_launch_completed(self, result: ClientLaunchResult) -> None:
        request = self._client_launch_request
        if (
            request is None
            or result.request != request
            or self._client_launch_result_received
        ):
            return
        self._client_launch_result_received = True
        self._client_launch_succeeded = True
        self._client_launch_result = result
        self._set_client_launch_pending(request, False)
        self._finalize_client_launch(result)
        self._refresh_character_views()
        self._update_status_bar()
        self._finish_client_launch_if_complete()

    @pyqtSlot(object)
    def _on_client_launch_failed(self, failure: ClientLaunchFailure) -> None:
        request = self._client_launch_request
        if (
            request is None
            or failure.request != request
            or self._client_launch_result_received
        ):
            return
        self._client_launch_result_received = True
        self._client_launch_succeeded = False
        self._client_launch_result = None
        self._set_client_launch_pending(request, False)
        log.error(
            "Client launch failed for %s (%s): %s",
            request.username,
            failure.error_type,
            failure.message,
        )
        if not self._client_launch_from_queue:
            self._announce_shipboard(
                VoiceEvent.CHARACTER_LAUNCH_FAILED,
                character_name=request.character_name,
            )
        else:
            queue_failures = getattr(self, "_launch_queue_failure_messages", None)
            if queue_failures is None:
                queue_failures = []
                self._launch_queue_failure_messages = queue_failures
            if failure.message not in queue_failures:
                queue_failures.append(failure.message)
            if failure.error_type == "ClientEndpointsUnavailable" and self._launch_queue is not None:
                self._launch_queue.cancel()
        if self._client_launch_show_errors and not self._close_in_progress:
            QMessageBox.critical(self, "Launch Error", failure.message)
        self._refresh_character_views()
        self._update_status_bar()
        self._finish_client_launch_if_complete()

    @pyqtSlot()
    def _on_client_launch_thread_finished(self) -> None:
        thread = self.sender()
        if thread is not self._client_launch_thread:
            return
        self._client_launch_thread_finished = True
        if not self._client_launch_result_received:
            request = self._client_launch_request
            if request is not None:
                # A terminal result emitted immediately before thread shutdown
                # may still be queued. Audit on the next GUI turn so normal
                # success/failure delivery wins without stranding true orphans.
                QTimer.singleShot(
                    0,
                    lambda expected_thread=thread, expected_request=request: (
                        self._recover_orphaned_client_launch(
                            expected_thread,
                            expected_request,
                        )
                    ),
                )
            return
        self._finish_client_launch_if_complete()

    def _recover_orphaned_client_launch(
        self,
        expected_thread: QThread,
        expected_request: ClientLaunchRequest,
    ) -> None:
        """Fail one exact request whose worker stopped without a terminal result."""
        if (
            self._client_launch_thread is not expected_thread
            or self._client_launch_request is not expected_request
            or self._client_launch_result_received
            or not self._client_launch_thread_finished
        ):
            return
        self._on_client_launch_failed(
            ClientLaunchFailure(
                request=expected_request,
                error_type="WorkerTerminated",
                message=(
                    "The client launch worker stopped before reporting whether "
                    "EVE started. Check for an open client before retrying."
                ),
            )
        )

    def _finish_client_launch_if_complete(self) -> None:
        """Release worker ownership after both result delivery and teardown."""
        if not (
            self._client_launch_result_received
            and self._client_launch_thread_finished
        ):
            return
        thread = self._client_launch_thread
        from_queue = self._client_launch_from_queue
        succeeded = self._client_launch_succeeded
        result = self._client_launch_result

        self._client_launch_thread = None
        self._client_launch_worker = None
        self._client_launch_request = None
        self._client_launch_show_errors = False
        self._client_launch_from_queue = False
        self._client_launch_result_received = False
        self._client_launch_thread_finished = False
        self._client_launch_succeeded = False
        self._client_launch_result = None
        if isinstance(thread, QThread):
            thread.deleteLater()

        queue = getattr(self, "_launch_queue", None)
        if from_queue and queue is not None:
            if succeeded and result is not None:
                self._begin_client_window_readiness(queue, result.process)
            else:
                queue.item_finished(False)
        if self._close_in_progress:
            QTimer.singleShot(0, self._resume_requested_close)

    def _begin_client_window_readiness(
        self,
        queue: AsyncClientLaunchQueue,
        process: LaunchedProcess,
    ) -> None:
        """Hold Launch All until the exact process owns a usable game window."""
        if getattr(queue, "cancel_requested", False):
            queue.item_finished(True)
            return
        existing = getattr(self, "_client_window_readiness_gate", None)
        if existing is not None:
            log.error(
                "Client window readiness invariant failed existing_pid=%s new_pid=%s",
                existing.pid,
                process.pid,
            )
            existing_queue = getattr(self, "_client_window_readiness_queue", None)
            self._client_window_readiness_gate = None
            self._client_window_readiness_queue = None
            existing.stop()
            existing.deleteLater()
            if existing_queue is not None:
                existing_queue.cancel()
                existing_queue.item_finished(True)
            if queue is not existing_queue:
                queue.cancel()
                queue.item_finished(True)
            return

        from .core.host import IS_LINUX
        probe = process.launch_ready if IS_LINUX else has_visible_window_for_pid
        readiness = {"ready_reason": "client-process-settled"} if IS_LINUX else {}
        gate = ClientWindowReadinessGate(
            process.pid,
            process.poll,
            probe,
            **readiness,
            timeout_ms=_CLIENT_WINDOW_READY_TIMEOUT_MS,
            poll_interval_ms=_CLIENT_WINDOW_READY_POLL_MS,
            parent=self,
        )
        self._client_window_readiness_gate = gate
        self._client_window_readiness_queue = queue
        gate.finished.connect(
            lambda ready, reason, expected_gate=gate, expected_queue=queue: (
                self._on_client_window_readiness_finished(
                    expected_gate,
                    expected_queue,
                    ready,
                    reason,
                )
            )
        )
        log.info(
            "Launch All waiting for client window pid=%s timeout_ms=%s",
            process.pid,
            _CLIENT_WINDOW_READY_TIMEOUT_MS,
        )
        gate.start()

    def _on_client_window_readiness_finished(
        self,
        gate: ClientWindowReadinessGate,
        queue: AsyncClientLaunchQueue,
        ready: bool,
        reason: str,
    ) -> None:
        """Release only the queue/gate pair that produced this callback."""
        if (
            gate is not getattr(self, "_client_window_readiness_gate", None)
            or queue is not getattr(self, "_client_window_readiness_queue", None)
        ):
            return
        self._client_window_readiness_gate = None
        self._client_window_readiness_queue = None
        gate.stop()
        gate.deleteLater()

        if ready:
            log.info("Launch All client ready pid=%s reason=%s", gate.pid, reason)
        else:
            process_exited = reason.startswith("process-exited:")
            if process_exited:
                return_code = reason.partition(":")[2]
                message = (
                    f"EVE client process {gate.pid} exited with code {return_code} "
                    "before opening a usable window."
                )
            else:
                timeout_seconds = max(
                    1,
                    (_CLIENT_WINDOW_READY_TIMEOUT_MS + 999) // 1_000,
                )
                message = (
                    f"EVE client process {gate.pid} did not open a usable window "
                    f"within {timeout_seconds} seconds."
                )
            log.error("Launch All readiness failed pid=%s reason=%s", gate.pid, reason)
            queue_failures = getattr(self, "_launch_queue_failure_messages", None)
            if queue_failures is None:
                queue_failures = []
                self._launch_queue_failure_messages = queue_failures
            if message not in queue_failures:
                queue_failures.append(message)

        if queue is getattr(self, "_launch_queue", None):
            if not ready:
                # If one client cannot establish a usable window, adding more
                # simultaneous startup load is the least useful thing we can do.
                queue.cancel()
                queue.item_finished(not process_exited)
            else:
                queue.item_finished(True)

    def _release_client_window_readiness_for_cancel(
        self,
        queue: AsyncClientLaunchQueue,
    ) -> None:
        """A spawned process counts as launched when its remaining queue is cancelled."""
        gate = getattr(self, "_client_window_readiness_gate", None)
        if (
            gate is None
            or queue is not getattr(self, "_client_window_readiness_queue", None)
        ):
            return
        self._client_window_readiness_gate = None
        self._client_window_readiness_queue = None
        gate.stop()
        gate.deleteLater()
        queue.item_finished(True)

    def _can_launch_row(self, username, character_name, character_id, *, account_id=None):
        if character_id is None:
            return account_id is None  # Explicit account login has no selected pilot.
        return any(
            a.username == username and (account_id is None or a.account_id == account_id)
            and c.name == character_name and c.char_id == character_id
            for a in self._picker_accounts() for c in a.characters
        )

    def _on_character_launch(
        self,
        username: str,
        character_name: str,
        character_id: int | None = None,
    ) -> None:
        if self.__dict__.get("_data_load_error") and self.__dict__.get("_accounts"):
            return
        if not self._can_launch_row(username, character_name, character_id):
            return
        if self._lifecycle_active():
            QMessageBox.information(
                self,
                "Runtime Change In Progress",
                "Wait for the active server or mod operation to finish before "
                "launching an EVE client.",
            )
            return
        if username in getattr(self, "_pending_client_launches", set()):
            log.info("Ignored duplicate client launch click for %s", username)
            return
        if (
            getattr(self, "_launch_queue", None) is not None
            or getattr(self, "_client_launch_thread", None) is not None
        ):
            QMessageBox.information(
                self,
                "Launch In Progress",
                "Another client is currently being prepared. Please wait.",
            )
            return
        if self._tracker.is_account_running(username):
            running_character = self._tracker.get_running_character(username)
            QMessageBox.warning(
                self,
                "Account Already Running",
                f"Account '{username}' is already running character '{running_character}'.",
            )
            return
        selection = self._data_settings_identity()
        generation = self._settings_generation

        def ready():
            if generation == self._settings_generation and selection == self._data_settings_identity():
                self._launch_character_after_services(username, character_name, character_id)

        self._ensure_server_if_needed(ready)

    def _launch_character_after_services(
        self,
        username: str,
        character_name: str,
        character_id: int | None = None,
    ) -> None:
        """Launch one client only after its configured service gate is ready."""
        if not self._can_launch_row(username, character_name, character_id):
            return
        if character_id is None:
            self._start_client_launch(username, character_name, show_errors=True)
            return
        self._start_client_launch(
            username,
            character_name,
            character_id,
            show_errors=True,
        )

    def _sync_character_groups(self, target_identity: str) -> None:
        """Load groups once when the authoritative runtime target changes."""
        # Some attribution tests intentionally construct an uninitialized Qt
        # wrapper; consult the instance dictionary so SIP does not route a
        # missing attribute through QObject's uninitialized fallback.
        selection = self.__dict__.get("_data_selection")
        storage_identity = installation_group_identity(self.__dict__.get("_cfg", {}), selection) if selection is not None else target_identity
        if (target_identity == self.__dict__.get("_group_target_identity")
                and storage_identity == self.__dict__.get("_group_storage_identity")
                and '_character_order' in self.__dict__):
            return
        try:
            state = (load_target_groups(target_identity) if storage_identity == target_identity
                     else load_installation_groups(storage_identity, target_identity))
        except (OSError, GroupValidationError):
            log.exception("Unable to load character groups")
            state = TargetGroupState()
        self._group_target_identity = target_identity
        self._group_storage_identity = storage_identity
        self._group_state = state

        try:
            self._character_order = load_character_order(storage_identity)
            self._character_order_writable = True
        except (OSError, CharacterOrderError) as error:
            log.warning('Saved character order unavailable (%s)', type(error).__name__)
            self._character_order = ()
            self._character_order_writable = False

    def _on_character_order_changed(self, order: object) -> None:
        """Commit only the currently attributed installation's visual order."""
        selection = self.__dict__.get('_data_selection')
        scope = self.__dict__.get('_group_storage_identity')
        previous = self.__dict__.get('_character_order', ())
        page = self._characters_page
        if (selection is None or not scope or page._order_scope != scope
                or not self.__dict__.get('_character_order_writable', False)
                or self.__dict__.get('_data_load_error')
                or installation_group_identity(self._cfg, selection) != scope):
            page.set_character_order(previous, '', enabled=False)
            return
        try:
            updated = validate_order(order)
            save_character_order(scope, updated)
        except (OSError, CharacterOrderError) as error:
            log.warning('Character order save failed (%s)', type(error).__name__)
            page.set_character_order(previous, scope)
            QMessageBox.warning(
                self, 'Character order not saved',
                'Could not save the character order. Your previous order was kept. Check the launcher logs and try again.',
            )
            return
        self._character_order = updated

    def _on_group_selection_changed(self, group_id: object = None) -> None:
        """Persist one shared Home/Characters launch-target selection."""
        target_identity = getattr(self, "_group_target_identity", None)
        if not target_identity:
            return
        normalized_id = group_id if isinstance(group_id, str) else None
        current = getattr(self, "_group_state", TargetGroupState())
        updated = select_group(current, normalized_id)
        if updated == current:
            return
        try:
            save_target_groups(self.__dict__.get("_group_storage_identity") or target_identity, updated)
        except (OSError, GroupValidationError) as exc:
            log.exception("Unable to save selected character group")
            QMessageBox.warning(
                self,
                "Groups Not Saved",
                f"The selected group could not be saved: {exc}",
            )
            self._refresh_character_views()
            return
        self._group_state = updated
        self._refresh_character_views()

    def _show_group_manager(self, focus_character_id: object = None) -> None:
        """Open one atomic editor for the current runtime target's groups."""
        target_identity = getattr(self, "_group_target_identity", None)
        if not target_identity or getattr(self, "_data_selection", None) is None:
            QMessageBox.information(
                self,
                "Character Groups",
                "Wait for the current EveJS character data to finish loading.",
            )
            return
        if (
            getattr(self, "_launch_queue", None) is not None
            or getattr(self, "_client_launch_thread", None) is not None
        ):
            QMessageBox.information(
                self,
                "Launch In Progress",
                "Wait for the current character launch queue to finish before "
                "editing groups.",
            )
            return
        character_id = (
            focus_character_id
            if isinstance(focus_character_id, int)
            and not isinstance(focus_character_id, bool)
            and focus_character_id > 0
            else None
        )
        try:
            relink_candidates = find_relink_candidates(
                self.__dict__.get("_group_storage_identity") or target_identity,
                self._picker_accounts(),
            )
        except (OSError, GroupValidationError):
            log.exception("Unable to inspect previous character groups")
            relink_candidates = ()
        dialog = CharacterGroupsDialog(
            self._accounts,
            self._effective_hidden_characters(),
            getattr(self, "_group_state", TargetGroupState()),
            focus_character_id=character_id,
            relink_candidates=relink_candidates,
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        current_selection = getattr(self, "_data_selection", None)
        if (
            current_selection is None
            or current_selection.target_identity != target_identity
        ):
            QMessageBox.warning(
                self,
                "Data Source Changed",
                "The active EveJS data source changed while groups were open. "
                "Reopen Manage Groups and try again.",
            )
            return
        updated = dialog.group_state
        try:
            save_target_groups(self.__dict__.get("_group_storage_identity") or target_identity, updated)
        except (OSError, GroupValidationError) as exc:
            log.exception("Unable to save character groups")
            QMessageBox.critical(
                self,
                "Groups Not Saved",
                f"Character groups could not be saved: {exc}",
            )
            return
        self._group_state = updated
        self._refresh_character_views()

    def _batch_launch_rows(
        self,
        hidden: set[VisibilityRef] | None = None,
    ) -> tuple[list[tuple[Account, Character]], str | None]:
        """Resolve All Visible or one exact group through shared visibility."""
        if hidden is None:
            hidden = self._effective_hidden_characters()
        visible_rows = visible_character_rows(self._accounts, hidden)
        group = getattr(self, "_group_state", TargetGroupState()).selected_group
        if group is None:
            rows: list[tuple[Account, Character]] = []
            seen_accounts: set[str] = set()
            for account, character in visible_rows:
                if account.username not in seen_accounts:
                    rows.append((account, character))
                    seen_accounts.add(account.username)
            return rows, None

        resolution = resolve_group(group, self._accounts)
        if resolution.conflicting_account_ids:
            return [], (
                f"'{group.name}' contains more than one character from the "
                "same account. Open Manage Groups and keep one per account."
            )
        visible_keys = {
            (account.account_id, character.char_id)
            for account, character in visible_rows
        }
        return (
            [
                (account, character)
                for account, character in resolution.rows
                if (account.account_id, character.char_id) in visible_keys
            ],
            None,
        )

    def _empty_batch_launch_reason(self, group: CharacterGroup | None) -> str:
        if group is not None:
            return (
                "This group has no visible, non-banned characters."
                if group.members else "This group is empty."
            )
        if any(account.characters for account in self._accounts if not account.banned):
            return "No visible characters. Check hidden characters on the Characters page."
        if not any(account.characters for account in self._accounts):
            return "No characters are loaded. Open the Characters page."
        return "No visible accounts available"

    def _launch_all(self) -> None:
        if message := MainWindow._save_recovery_warning(self):
            QMessageBox.warning(self, "Saves", message)
            return
        """Queue the selected group (or All Visible) serially."""
        if self.__dict__.get("_data_load_error") and self.__dict__.get("_accounts"):
            return
        if self._lifecycle_active():
            QMessageBox.information(
                self,
                "Runtime Change In Progress",
                "Wait for the active server or mod operation to finish before "
                "launching EVE clients.",
            )
            return
        if (
            getattr(self, "_launch_queue", None) is not None
            or getattr(self, "_client_launch_thread", None) is not None
        ):
            return
        evejs_root = self._cfg.get("evejs_root", "")
        client_path = self._cfg.get("client_path", "")
        if not evejs_root or not client_path:
            QMessageBox.warning(self, "Not Configured", "Set up EveJS first.")
            return

        hidden = self._effective_hidden_characters()
        launch_rows, group_error = self._batch_launch_rows(hidden)
        if group_error:
            QMessageBox.warning(self, "Group Needs Attention", group_error)
            self._refresh_character_views()
            return
        selected_group = getattr(self, "_group_state", TargetGroupState()).selected_group
        candidates: list[tuple[Account, Character]] = []
        for account, character in launch_rows:
            if (
                not self._tracker.is_account_running(account.username)
                and account.username
                not in getattr(self, "_pending_client_launches", set())
            ):
                # Roster refreshes can mutate these rows while services start or
                # the queue waits for the preceding client's window.
                candidates.append((replace(account, characters=[]), replace(character)))
        if not candidates:
            if not launch_rows:
                QMessageBox.information(self, "Launch All", self._empty_batch_launch_reason(selected_group))
            self._refresh_character_views()
            return

        group_name = selected_group.name if selected_group is not None else None
        skipped_running = max(0, len(launch_rows) - len(candidates))
        skipped_unavailable = (
            max(0, len(selected_group.members) - len(launch_rows))
            if selected_group is not None
            else 0
        )
        self._ensure_server_if_needed(
            lambda: self._begin_client_launch_queue(
                candidates,
                group_name=group_name,
                skipped_running=skipped_running,
                skipped_unavailable=skipped_unavailable,
            )
        )

    def _begin_client_launch_queue(
        self,
        candidates: list[tuple[Account, Character]],
        *,
        group_name: str | None = None,
        skipped_running: int = 0,
        skipped_unavailable: int = 0,
    ) -> None:
        """Create the serial Qt launch queue after required services are ready."""
        if self._launch_queue is not None:
            return
        launch_context, context_error = self._resolve_client_launch_context()
        if launch_context is None:
            if self._docker_mode():
                self._docker_unavailable(context_error)
            else:
                QMessageBox.warning(self, "Invalid Configuration", context_error)
            return
        stagger_seconds = max(0, int(self._cfg.get("stagger_delay_sec", 3)))
        def launch_current(candidate):
            account, pilot = candidate
            if not self._can_launch_row(account.username, pilot.name, pilot.char_id,
                                        account_id=account.account_id):
                log.info("Skipped queued pilot after roster or visibility changed")
                return False
            return self._start_client_launch(
                account.username,
                pilot.name,
                character_id=pilot.char_id,
                launch_context=launch_context,
                from_queue=True,
            )

        queue = AsyncClientLaunchQueue(
            candidates,
            launch_current,
            stagger_ms=stagger_seconds * 1_000,
            parent=self,
        )
        self._launch_queue = queue
        self._launch_queue_group_name = group_name
        self._launch_queue_skipped_running = max(0, int(skipped_running))
        self._launch_queue_skipped_unavailable = max(
            0,
            int(skipped_unavailable),
        )
        self._launch_queue_failure_messages = []
        queue.progress.connect(self._on_launch_queue_progress)
        queue.finished.connect(
            lambda attempted, succeeded, cancelled, expected_queue=queue: (
                self._on_launch_queue_finished(
                    attempted,
                    succeeded,
                    cancelled,
                    expected_queue=expected_queue,
                )
            )
        )
        self._home_page.set_launch_progress(
            0,
            len(candidates),
            0,
            group_name,
        )
        self._characters_page.set_group_launch_progress(
            0,
            len(candidates),
            0,
            group_name,
        )
        self._announce_shipboard(
            VoiceEvent.GROUP_LAUNCHING,
            group_name=group_name or "",
        )
        queue.start()

    def _cancel_launch_queue(self) -> None:
        """Cancel future queued launches without terminating started clients."""
        queue = getattr(self, "_launch_queue", None)
        if queue is not None:
            queue.cancel()
            self._release_client_window_readiness_for_cancel(queue)

    def _on_launch_queue_progress(
        self,
        attempted: int,
        total: int,
        succeeded: int,
    ) -> None:
        group_name = getattr(self, "_launch_queue_group_name", None)
        self._home_page.set_launch_progress(
            attempted,
            total,
            succeeded,
            group_name,
        )
        self._characters_page.set_group_launch_progress(
            attempted,
            total,
            succeeded,
            group_name,
        )
        self._refresh_character_views()
        self._update_status_bar()

    def _on_launch_queue_finished(
        self,
        attempted: int,
        succeeded: int,
        cancelled: bool,
        *,
        expected_queue: AsyncClientLaunchQueue | None = None,
    ) -> None:
        current_queue = getattr(self, "_launch_queue", None)
        if current_queue is None:
            return
        if expected_queue is not None and expected_queue is not current_queue:
            log.debug("Ignored stale client launch queue completion")
            return
        skipped_running = getattr(self, "_launch_queue_skipped_running", 0)
        skipped_unavailable = getattr(
            self,
            "_launch_queue_skipped_unavailable",
            0,
        )
        group_name = getattr(self, "_launch_queue_group_name", None)
        failure_messages = list(
            getattr(self, "_launch_queue_failure_messages", ())
        )
        self._launch_queue = None
        self._home_page.finish_launch_progress(attempted, succeeded, cancelled)
        self._characters_page.finish_group_launch_progress()
        self._launch_queue_group_name = None
        self._launch_queue_skipped_running = 0
        self._launch_queue_skipped_unavailable = 0
        self._launch_queue_failure_messages = []
        self._refresh_character_views()
        self._update_status_bar()
        if self._close_in_progress:
            return
        self._announce_shipboard(
            VoiceEvent.LAUNCH_SEQUENCE_COMPLETE,
            group_name=group_name or "",
            launched_count=succeeded,
            failed_count=max(0, attempted - succeeded),
            cancelled=cancelled,
        )
        if not cancelled and attempted > 0 and attempted == succeeded and not (
            skipped_running or skipped_unavailable or failure_messages
        ):
            self._show_clean_launch_completion(succeeded)
            return
        if cancelled:
            message = format_ui_phrase(
                "Launched {count} client(s); remaining queued launches were cancelled.",
                count=succeeded,
            )
            if skipped_running:
                message += " " + format_ui_phrase(
                    "Skipped {count} already-running account(s).",
                    count=skipped_running,
                )
            if skipped_unavailable:
                message += " " + format_ui_phrase(
                    "Skipped {count} hidden, banned, missing, or otherwise unavailable "
                    "character(s).",
                    count=skipped_unavailable,
                )
            if failure_messages:
                message += "\n\n" + format_ui_phrase(
                    "Launch sequence stopped:\n{message}",
                    message=failure_messages[0],
                )
            QMessageBox.information(self, "Launch Cancelled", message)
        else:
            failures = max(0, attempted - succeeded)
            details: list[str] = []
            if skipped_running:
                details.append(
                    format_ui_phrase(
                        "{count} already running",
                        count=skipped_running,
                    )
                )
            if skipped_unavailable:
                details.append(
                    format_ui_phrase(
                        "{count} hidden, banned, missing, or unavailable",
                        count=skipped_unavailable,
                    )
                )
            if failures:
                details.append(format_ui_phrase("{count} failed", count=failures))
            suffix = (
                " " + format_ui_phrase("Skipped: {details}.", details=", ".join(details))
                if details
                else ""
            )
            failure_detail = ""
            if failures and failure_messages:
                failure_detail = "\n\n" + format_ui_phrase(
                    "First failure:\n{message}",
                    message=failure_messages[0],
                )
            QMessageBox.information(
                self,
                "Launch Complete",
                format_ui_phrase("Launched {count} client(s).", count=succeeded)
                + suffix
                + failure_detail,
            )

    def _show_clean_launch_completion(self, count: int) -> None:
        activity = getattr(self._home_page, "recent_activity", None)
        if activity is not None:
            activity.record_launch_completion(count)
        notice = QMessageBox(self)
        notice.setObjectName("launchCompleteNotice")
        notice.setWindowTitle(translate_ui_phrase("Launch Complete"))
        notice.setText(format_ui_phrase("Launched {count} client(s).", count=count))
        notice.setIcon(QMessageBox.Icon.Information)
        notice.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        notice.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        notice.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus)
        notice.setModal(False)
        timer = QTimer(notice)
        timer.setSingleShot(True)
        timer.timeout.connect(notice.close)
        notice.show()
        timer.start(5_000)

    def _kill_all_clients(self) -> None:
        if self._tracker.running_count > 0:
            self._announce_shipboard(VoiceEvent.CLIENTS_TERMINATING)
        count = self._tracker.kill_all()
        self._refresh_characters()
        self._update_status_bar()
        if count > 0:
            self._announce_shipboard(VoiceEvent.CLIENTS_TERMINATED)
            QMessageBox.information(
                self,
                "Killed",
                format_ui_phrase("Terminated {count} client(s).", count=count),
            )

    def _close_character_client(self, username: str, character_name: str, character_id: int) -> None:
        if not self._update_allows_mutation():
            return
        client = self._tracker.client_for_character(username, character_id, character_name)
        if client is None:
            return
        answer = QMessageBox.question(
            self, "Close EVE client?",
            f"End the EVE client launched for {character_name}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if (answer != QMessageBox.StandardButton.Yes or not self._update_allows_mutation()
                or self._tracker.client_for_character(username, character_id, character_name) is not client):
            return
        if not self._tracker.kill(client.pid):
            QMessageBox.warning(self, "Close EVE client", "The client could not be closed.")
            return
        self._prune_and_update()

    def _on_hide_character(self, username: str, character_name: str, character_id: int) -> None:
        identity = self._character_action_identity(username, character_name, character_id)
        if identity is None:
            return
        updated = dict(self._cfg)
        change_visibility(updated, identity, hidden=True)
        if self._persist_character_visibility(updated):
            self._refresh_character_views()
        else:
            QMessageBox.warning(self, "Hidden Characters", "Could not save character visibility rules.")

    def _on_show_characters_requested(self, refs: list[VisibilityRef]) -> None:
        updated = dict(self._cfg)
        available = visibility_ids(self._cfg.get("hidden_character_ids", [])) | set(
            self._cfg.get("hidden_characters", [])
        )
        for ref in refs:
            if ref in available:
                change_visibility(updated, ref, hidden=False)
        if self._persist_character_visibility(updated):
            self._refresh_character_views()
        else:
            QMessageBox.warning(self, "Hidden Characters", "Could not save character visibility rules.")

    def _persist_character_visibility(self, updated: dict) -> bool:
        if updated == self._cfg:
            return True
        try:
            config.save(updated)
        except (OSError, ValueError):
            log.exception("Could not save character visibility rules")
            return False
        self._cfg.update(updated)
        return True

    # ── Refresh + status ──────────────────────────────────────────────

    def _keep_created_character_visible(
        self, character_name: str, account_id: int | None = None, character_id: int | None = None,
    ) -> None:
        """Exempt a launcher-created character from automatic test/GM hiding."""
        if account_id and character_id:
            updated = dict(self._cfg)
            change_visibility(updated, (account_id, character_id), hidden=False)
            self._persist_character_visibility(updated)
            return
        hidden = list(self._cfg.get("hidden_characters", []))
        never_hide = list(self._cfg.get("never_hide_characters", []))
        updated_hidden = [name for name in hidden if name != character_name]
        changed = updated_hidden != hidden
        if character_name not in never_hide:
            never_hide.append(character_name)
            changed = True
        if not changed:
            return
        self._cfg["hidden_characters"] = updated_hidden
        self._cfg["never_hide_characters"] = never_hide
        config.save(self._cfg)

    def _effective_hidden_characters(self, *, persist: bool = False) -> set[VisibilityRef]:
        """Return the shared explicit + automatic hidden-character set."""
        configured = visibility_ids(self._cfg.get("hidden_character_ids", []))
        hidden_ids = set(configured)
        hidden_names = set()
        never_hide_names = set()
        if not self._cfg.get("character_visibility_initialized", False):
            hidden_names.update(self._cfg.get("hidden_characters", []))
            never_hide_names.update(self._cfg.get("never_hide_characters", []))
        if self._cfg.get("hide_test_characters", True):
            never_hide = visibility_ids(self._cfg.get("never_hide_character_ids", []))
            for account in self._accounts:
                username_lower = account.username.lower()
                if username_lower.startswith("test") or "gm" in username_lower:
                    hidden_ids.update(
                        (account.account_id, character.char_id)
                        for character in account.characters
                        if account.account_id > 0 and character.char_id > 0
                        and character.name not in never_hide_names
                    )
            hidden_ids.difference_update(never_hide - configured)
        if persist and hidden_ids != configured:
            updated = dict(self._cfg)
            store_visibility_ids(updated, "hidden_character_ids", hidden_ids)
            self._persist_character_visibility(updated)
        return hidden_ids | hidden_names

    def _resume_lu_docker_roster(self) -> None:
        if self.__dict__.pop("_lu_docker_roster_held", False) and not self._close_in_progress:
            self._refresh_characters()

    def _refresh_characters(self) -> None:
        """Schedule one serialized account refresh outside the GUI thread."""
        if self.__dict__.get("_lu_docker_roster_held"):
            return
        if (self.__dict__.get("_save_migration_worker") is not None
                or self.__dict__.get("_evejs_update_dialog") is not None):
            return
        if self._close_in_progress or vars(self).get("_runtime_startup_deferred", False):
            return
        activity_timer = self.__dict__.get("_character_activity_timer")
        if activity_timer is not None:
            activity_timer.stop()

        if self._clear_unavailable_roster():
            return

        self._cancel_detail_load()
        token = self._new_data_token(
            target_identity=self._current_observed_docker_target_identity()
        )
        self._account_request_token = token
        self._pending_account_request = (
            token,
            self._make_data_selection_factory(),
        )
        if self._account_worker is not None:
            self._account_worker.request_cancel()
            return
        self._schedule_account_load()

    def _clear_unavailable_roster(self) -> bool:
        root = str(self._cfg.get("evejs_root") or "")
        if installation_folder_present(root):
            return False
        self._cancel_data_loads()
        self._data_selection = None
        self._clear_data_load_error()
        if root.strip():
            self._data_load_error = MISSING_INSTALLATION
        self._accounts = []
        self._group_target_identity = None
        self._group_storage_identity = None
        self._group_state = TargetGroupState()
        self._character_order = ()
        self._character_order_writable = False
        clear = getattr(self.__dict__.get("_settings_page"), "set_shared_profile_accounts", None)
        if callable(clear):
            clear([], "")
        invalidate = getattr(self.__dict__.get("_characters_page"), "invalidate_portrait_target", None)
        if callable(invalidate):
            invalidate()
        self._refresh_character_views()
        return True

    def _data_settings_identity(self) -> tuple[object, ...]:
        """Return the exact settings tuple that authorizes one data result."""
        return (
            self._cfg.get("active_installation_profile", "default"),
            self._cfg.get("runtime_backend"),
            self._cfg.get("evejs_root"),
            self._cfg.get("docker_compose_file"),
            self._cfg.get("docker_project_name"),
            self._cfg.get("docker_control_policy"),
        )

    def _new_data_token(
        self,
        *,
        target_identity: str | None = None,
        username: str | None = None,
        character_id: int | None = None,
    ) -> _DataRequestToken:
        self._data_request_sequence += 1
        return _DataRequestToken(
            self._data_request_sequence,
            self._settings_generation,
            self._data_settings_identity(),
            target_identity,
            username,
            character_id,
        )

    def _make_data_selection_factory(
        self,
    ) -> Callable[[], RuntimeDataSelection]:
        """Capture raw settings while deferring path/CLI work to the worker."""
        root = str(self._cfg.get("evejs_root", ""))
        if not self._docker_mode():
            accounts_loader = load_accounts
            detail_loader = get_character_detail
            return lambda: native_data_selection(
                root,
                accounts_loader=accounts_loader,
                detail_loader=detail_loader,
            )

        target_factory = self._docker_log_target_factory()
        policy = DockerControlPolicy(
            self._cfg.get("docker_control_policy", "connect_only")
        )
        settings_identity = self._docker_monitor_settings_identity()
        monitor_generation = getattr(self, "_monitor_generation", 0)
        return lambda: inspect_docker_data_source(
            resolve_docker_data_target(target_factory),
            control_policy=policy,
            settings_identity=settings_identity,
            monitor_generation=monitor_generation,
        )

    def _docker_data_selection_is_current(
        self,
        selection: RuntimeDataSelection,
    ) -> bool:
        """Reject Docker data attributed to another target selection generation."""
        if not self._docker_mode():
            return True
        observed_target = self._current_observed_docker_target_identity()
        return (
            observed_target is not None
            and selection.target_identity == observed_target
            and selection.settings_identity
            == self._docker_monitor_settings_identity()
            and selection.monitor_generation
            == getattr(self, "_monitor_generation", 0)
        )

    def _current_observed_docker_target_identity(self) -> str | None:
        """Return target authority only from the current attributed observation."""
        if not self._docker_mode():
            return None
        snapshot = getattr(self, "_runtime_snapshot", None)
        if (
            snapshot is None
            or snapshot.backend is not RuntimeBackend.DOCKER_COMPOSE
            or getattr(snapshot, "docker_mod_error", None)
            or snapshot.settings_identity != self._docker_monitor_settings_identity()
            or snapshot.monitor_generation
            != getattr(self, "_monitor_generation", 0)
        ):
            return None
        return snapshot.target_identity

    def _schedule_account_load(self) -> None:
        if (
            self._account_start_scheduled
            or self._account_thread is not None
            or self._pending_account_request is None
            or self._close_in_progress
        ):
            return
        self._account_start_scheduled = True
        QTimer.singleShot(0, self._start_pending_account_load)

    @pyqtSlot()
    def _start_pending_account_load(self) -> None:
        if not self._account_start_scheduled:
            return
        self._account_start_scheduled = False
        if self._close_in_progress or self._account_thread is not None:
            return
        request = self._pending_account_request
        self._pending_account_request = None
        if request is None:
            return
        token, selection_factory = request
        if token is not self._account_request_token or not self._data_token_is_current(token):
            return
        if self._clear_unavailable_roster():
            return
        root = self._cfg.get("evejs_root")

        def selected_source():
            if not installation_folder_present(root):
                from .core.runtime.data import DataSourceError
                raise DataSourceError("missing_installation", MISSING_INSTALLATION)
            return selection_factory()

        thread = QThread(self)
        worker = AccountLoader(selected_source, token=token)
        move_worker_to_thread(worker, thread)
        thread.started.connect(worker.run)
        worker.roster_ready.connect(self._on_account_load_completed)
        worker.completed.connect(self._on_account_load_completed)
        worker.failed.connect(self._on_account_load_failed)
        thread.finished.connect(
            self._on_account_thread_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        self._account_thread = thread
        self._account_worker = worker
        thread.start()

    def _data_token_is_current(self, token: object | None) -> bool:
        return (
            isinstance(token, _DataRequestToken)
            and token.settings_generation == self._settings_generation
            and token.settings_identity == self._data_settings_identity()
        )

    @pyqtSlot(object)
    def _on_account_load_completed(self, result: AccountLoadResult) -> None:
        token = result.token
        if (
            self._close_in_progress
            or token is not self._account_request_token
            or not self._data_token_is_current(token)
            or self._clear_unavailable_roster()
            or not self._docker_data_selection_is_current(result.selection)
        ):
            return
        if self._docker_mode() and (
            token.target_identity is None
            or result.selection.target_identity != token.target_identity
        ):
            return
        self._data_selection = result.selection
        self._last_roster_token = token
        self._clear_data_load_error()
        if result.statistics_pending:
            self._data_load_warning = "Loading character statistics…"
        elif result.warnings:
            self._data_load_warning = "Characters loaded; some display statistics are unavailable. See launcher logs."
        self._accounts = list(result.accounts)
        if (self._cfg.get("installation_kind") == "living_universe" and self._accounts
                and not self.__dict__.get("_lu_preview")
                and self.__dict__.get("_lu_world_update_dialog") is None):
            from .core.lu_shared_settings import recover_shared_source
            repaired = recover_shared_source(self._cfg, self._accounts)
            if repaired is not None:
                previous = self._cfg["shared_settings_source"]
                self._cfg["shared_settings_source"] = repaired["shared_settings_source"]
                self._cfg["installation_profiles"] = repaired["installation_profiles"]
                rebind = getattr(self.__dict__.get("_settings_page"), "rebind_shared_profile", None)
                if callable(rebind):
                    rebind(previous, repaired["shared_settings_source"])
        if not result.statistics_pending and not result.warnings and self._accounts:
            updated = dict(self._cfg)
            if migrate_legacy_visibility(updated, self._accounts):
                self._persist_character_visibility(updated)
        self._sync_character_groups(result.selection.target_identity)
        self._refresh_character_views()

    @pyqtSlot(object)
    def _on_account_load_failed(self, failure: DataLoadFailure) -> None:
        if (
            self._close_in_progress
            or failure.token is not self._account_request_token
            or not self._data_token_is_current(failure.token)
        ):
            return
        if self._clear_unavailable_roster():
            return
        diagnostic = getattr(failure, "diagnostic", None)
        from src.core.runtime.data_diagnostics import DataDiagnostic
        log.warning("Character account load failed (%s) %s", failure.code,
                    diagnostic.summary() if isinstance(diagnostic, DataDiagnostic)
                    else "stage=unknown reason=unknown")
        self._data_selection = None
        # An empty roster caused by a read failure must not look like an empty
        # game store; keep the already-redacted reason for the Characters page.
        self._data_load_warning = ""
        cached = self.__dict__.get("_last_roster_token")
        token = failure.token
        if (failure.code in {"export_timeout", "roster_timeout", "mod_lifecycle_busy"}
                and cached is not None and cached.settings_identity == token.settings_identity
                and self._accounts and cached.target_identity == token.target_identity
                and (not self._docker_mode() or (cached.target_identity is not None
                     and cached.target_identity == self._current_observed_docker_target_identity()))):
            reason = ("Character refresh paused while mod preparation is in progress."
                      if failure.code == "mod_lifecycle_busy" else "Character refresh timed out.")
            self._data_load_error = reason + " Showing the last loaded roster."
        else:
            self._last_roster_token = None
            self._data_load_error = failure.message or "Character data could not be loaded."
            self._accounts = []
        self._refresh_character_views()

    @pyqtSlot()
    def _on_account_thread_finished(self) -> None:
        thread = self.sender()
        if thread is not self._account_thread:
            return
        self._account_worker = None
        self._account_thread = None
        if isinstance(thread, QThread):
            thread.deleteLater()
        if self._close_in_progress:
            self._resume_close_after_data()
        elif self._pending_account_request is not None:
            self._schedule_account_load()

    def _on_character_selected(
        self,
        username: str,
        _character_name: str,
        character_id: int,
    ) -> None:
        """Load selected-character detail through the current runtime source."""
        selection = self._data_selection
        if self._close_in_progress or selection is None or self.__dict__.get("_lu_docker_roster_held"):
            return
        token = self._new_data_token(
            target_identity=selection.target_identity,
            username=username,
            character_id=character_id,
        )
        self._detail_request_token = token
        self._pending_detail_request = (
            token,
            self._make_data_selection_factory(),
        )
        if self._detail_worker is not None:
            self._detail_worker.request_cancel()
            return
        self._schedule_detail_load()

    def _schedule_detail_load(self) -> None:
        if (
            self._detail_start_scheduled
            or self._detail_thread is not None
            or self._pending_detail_request is None
            or self._close_in_progress
        ):
            return
        self._detail_start_scheduled = True
        QTimer.singleShot(0, self._start_pending_detail_load)

    @pyqtSlot()
    def _start_pending_detail_load(self) -> None:
        if not self._detail_start_scheduled:
            return
        self._detail_start_scheduled = False
        if self._close_in_progress or self._detail_thread is not None:
            return
        request = self._pending_detail_request
        self._pending_detail_request = None
        if request is None:
            return
        token, selection_factory = request
        if token is not self._detail_request_token or token.character_id is None:
            return

        thread = QThread(self)
        worker = CharacterDetailLoader(
            selection_factory,
            token.character_id,
            token=token,
        )
        move_worker_to_thread(worker, thread)
        thread.started.connect(worker.run)
        worker.hangar = token is getattr(self, "_hangar_token", None)
        worker.completed.connect(self._on_character_detail_completed)
        worker.failed.connect(self._on_character_detail_failed)
        thread.finished.connect(
            self._on_detail_thread_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        self._detail_thread = thread
        self._detail_worker = worker
        thread.start()

    @pyqtSlot(object)
    def _on_character_detail_completed(
        self,
        result: CharacterDetailResult,
    ) -> None:
        token = result.token
        selection = self._data_selection
        if (
            self._close_in_progress
            or token is not self._detail_request_token
            or not self._data_token_is_current(token)
            or selection is None
            or token.target_identity != selection.target_identity
            or result.selection.target_identity != selection.target_identity
            or not self._docker_data_selection_is_current(selection)
            or not self._docker_data_selection_is_current(result.selection)
            or result.selection.settings_identity != selection.settings_identity
            or result.selection.monitor_generation != selection.monitor_generation
            or token.character_id != result.character_id
            or token.username is None
            or result.detail is None
        ):
            if (not self._close_in_progress and token is not None
                    and getattr(self, "_hangar_token", None) is token):
                self._hangar_token = None
                self._save_migration_page.pilot_hangar.received(token, None, None)
            return
        if getattr(self, "_hangar_token", None) is token and token is not None:
            self._hangar_token = None
            self._save_migration_page.pilot_hangar.received(token, result.detail, result.selection.data_source)
            return
        self._characters_page.apply_character_detail(
            token.username,
            result.character_id,
            result.detail,
        )

    @pyqtSlot(object)
    def _on_character_detail_failed(self, failure: DataLoadFailure) -> None:
        if (
            failure.token is self._detail_request_token
            and self._data_token_is_current(failure.token)
            and not self._close_in_progress
        ):
            if failure.token is not None and getattr(self, "_hangar_token", None) is failure.token:
                self._hangar_token = None
                self._save_migration_page.pilot_hangar.received(failure.token, None, None)
            log.warning("Character detail load failed (%s)", failure.code)

    @pyqtSlot()
    def _on_detail_thread_finished(self) -> None:
        thread = self.sender()
        if thread is not self._detail_thread:
            return
        self._detail_worker = None
        self._detail_thread = None
        if isinstance(thread, QThread):
            thread.deleteLater()
        if self._close_in_progress:
            self._resume_close_after_data()
        elif self._pending_detail_request is not None:
            self._schedule_detail_load()

    def _cancel_detail_load(self) -> None:
        self._detail_request_token = None
        self._pending_detail_request = None
        self._detail_start_scheduled = False
        if self._detail_worker is not None:
            self._detail_worker.request_cancel()

    def _cancel_data_loads(self) -> None:
        """Invalidate queued delivery and request non-blocking worker cancellation."""
        self._account_request_token = None
        self._last_roster_token = None
        self._pending_account_request = None
        self._account_start_scheduled = False
        if self._account_worker is not None:
            self._account_worker.request_cancel()
        self._cancel_detail_load()

    def _data_load_active(self) -> bool:
        return any(
            (
                self._account_thread is not None,
                self._detail_thread is not None,
                self._account_start_scheduled,
                self._detail_start_scheduled,
            )
        )

    def _resume_close_after_data(self) -> None:
        if self._close_in_progress and not self._background_data_active():
            QTimer.singleShot(0, self._resume_requested_close)

    def _refresh_character_creation_availability(
        self,
        snapshot: RuntimeSnapshot | None = None,
    ) -> None:
        """Expose creation only for Native or a current stable Managed target."""
        creation_setter = getattr(
            getattr(self, "_characters_page", None),
            "set_character_creation_available",
            None,
        )
        if not callable(creation_setter):
            return
        if self.__dict__.get("_data_load_error") == MISSING_INSTALLATION:
            creation_setter(False, MISSING_INSTALLATION)
            return
        if not self._cfg.get("evejs_root", "") or not self._cfg.get(
            "client_path",
            "",
        ):
            creation_setter(
                False,
                "Configure the EveJS root and copied EVE client path first.",
            )
            return
        if not self._docker_mode():
            creation_setter(True)
            return
        if not self._docker_managed():
            creation_setter(
                False,
                "Managed Docker mode is required; Connect-only mode is read-only.",
            )
            return
        current = snapshot or getattr(self, "_runtime_snapshot", None)
        if (
            not isinstance(current, RuntimeSnapshot)
            or self._current_observed_docker_target_identity() is None
        ):
            creation_setter(
                False,
                "Wait for the selected Docker Compose target to be verified.",
            )
            return
        transitional = {
            ServiceState.STARTING,
            ServiceState.STOPPING,
            ServiceState.UNKNOWN,
        }
        if current.game in transitional or current.market in transitional:
            creation_setter(
                False,
                "Wait for Docker Game and Market status to become stable.",
            )
            return
        creation_setter(True)

    def _refresh_character_views(self) -> None:
        """Refresh cards and dashboard metrics without another database read."""
        hangar = getattr(getattr(self, "_save_migration_page", None), "pilot_hangar", None)
        if hangar is not None and hangar.isVisible():
            hangar.sync()
        evejs_root = self._cfg.get("evejs_root", "")

        hidden = self._effective_hidden_characters(persist=not self._data_load_error)
        rows = visible_character_rows(self._accounts, hidden)
        settings_page = getattr(self, "_settings_page", None)
        set_profiles = getattr(settings_page, "set_shared_profile_accounts", None)
        if callable(set_profiles):
            set_profiles(self._picker_accounts(), str(evejs_root))
        dialog = self.__dict__.get("_new_character_dialog")
        if dialog is not None and not dialog._busy:
            # Drop obsolete choices without silently substituting another source.
            keep = {(a.account_id, a.username, c.char_id, c.name)
                    for a in self._picker_accounts() for c in a.characters}
            scope = (self._data_settings_identity(), self._cfg.get("client_path"),
                     self._current_observed_docker_target_identity())
            if (dialog._roster_scope != scope
                    or any((a.account_id, a.username, c.char_id, c.name) not in keep
                           for a in dialog._accounts for c in a.characters)):
                dialog.close()
        group_state = getattr(self, "_group_state", TargetGroupState())
        order_setter = getattr(self._characters_page, 'set_character_order', None)
        if callable(order_setter):
            order_setter(
                self.__dict__.get('_character_order', ()),
                self.__dict__.get('_group_storage_identity') or '',
                enabled=self.__dict__.get('_character_order_writable', False)
                and not self._data_load_error and self._data_selection is not None,
            )

        for page in (
            getattr(self, "_home_page", None),
            getattr(self, "_characters_page", None),
        ):
            setter = getattr(page, "set_group_state", None)
            if callable(setter):
                setter(group_state)

        error_setter = getattr(self._characters_page, "set_data_error", None)
        if callable(error_setter):
            error_setter(self._data_load_error)
        warning_setter = getattr(self._characters_page, "set_data_warning", None)
        if callable(warning_setter):
            warning_setter(getattr(self, "_data_load_warning", ""))
        card_launch_setter = getattr(self._characters_page, "set_launch_available", None)
        if callable(card_launch_setter):
            if self._data_load_error:
                card_launch_setter(False, self._data_load_error)
            elif self._docker_mode():
                card_launch_setter(*self._docker_launch_capability())
            else:
                card_launch_setter(True)

        try:
            self._characters_page.refresh(
                self._accounts,
                list(hidden),
                self._tracker,
                "" if self._docker_mode() or self._data_load_error == MISSING_INSTALLATION else evejs_root,
                portrait_target=self._current_portrait_target(),
            )
        except Exception:
            log.exception("Characters page refresh failed")

        self._refresh_character_creation_availability()

        set_hidden = getattr(getattr(self, "_settings_page", None), "set_hidden_character_items", None)
        if callable(set_hidden):
            labels = {
                (account.account_id, character.char_id): f"{character.name} ({account.username})"
                for account in self._accounts for character in account.characters
            }
            entries = [
                (identity, labels.get(identity) or format_ui_phrase("Character ID {id}", id=identity[1]))
                for identity in visibility_ids(self._cfg.get("hidden_character_ids", []))
            ]
            initialized = self._cfg.get("character_visibility_initialized", False)
            entries.extend(
                (name, format_ui_phrase("{name} (previous name)", name=name) if initialized else name)
                for name in self._cfg.get("hidden_characters", [])
            )
            set_hidden(sorted(entries, key=lambda entry: (entry[1].casefold(), str(entry[0]))))

        management_setter = getattr(
            self._characters_page,
            "set_group_management_available",
            None,
        )
        if callable(management_setter):
            group_data_ready = (
                self._data_selection is not None
                and self._group_target_identity
                == self._data_selection.target_identity
            )
            management_setter(
                group_data_ready,
                "Wait for current EveJS character data to finish loading.",
            )

        self._home_page.set_character_stats(
            visible_account_count(rows),
            len(rows),
        )
        launch_rows, group_error = self._batch_launch_rows(hidden)
        launch_usernames = {account.username for account, _character in launch_rows}
        eligible_usernames = {
            username
            for username in launch_usernames
            if (
                not self._tracker.is_account_running(username)
                and username
                not in getattr(self, "_pending_client_launches", set())
            )
        }
        selected_group = group_state.selected_group
        selected_name = selected_group.name if selected_group is not None else ""

        def apply_launch_availability(available: bool, reason: str = "") -> None:
            self._home_page.set_launch_available(
                available,
                reason,
                len(eligible_usernames),
            )
            group_setter = getattr(
                self._characters_page,
                "set_group_launch_available",
                None,
            )
            if callable(group_setter):
                group_setter(
                    available,
                    len(eligible_usernames),
                    reason,
                )

        if self._data_load_error:
            apply_launch_availability(False, self._data_load_error)
            return
        if group_error:
            apply_launch_availability(False, group_error)
            return
        if self._docker_mode():
            launch_available, launch_reason = self._docker_launch_capability()
            if not launch_available:
                apply_launch_availability(False, launch_reason)
            elif not launch_usernames:
                apply_launch_availability(False, self._empty_batch_launch_reason(selected_group))
            elif not eligible_usernames:
                apply_launch_availability(
                    False,
                    (
                        f"All ready characters in {selected_name} are already running"
                        if selected_group is not None
                        else "All visible accounts are already running"
                    ),
                )
            else:
                apply_launch_availability(True)
        elif not evejs_root or not self._cfg.get("client_path", ""):
            apply_launch_availability(
                False,
                "Configure the EveJS root and EVE client path first",
            )
        elif not launch_usernames:
            apply_launch_availability(False, self._empty_batch_launch_reason(selected_group))
        elif not eligible_usernames:
            apply_launch_availability(
                False,
                (
                    f"All ready characters in {selected_name} are already running"
                    if selected_group is not None
                    else "All visible accounts are already running"
                ),
            )
        else:
            apply_launch_availability(True)

    def _clear_data_load_error(self) -> None:
        """Retire a roster failure when its data authority is no longer current."""
        self._data_load_error = ""
        self._data_load_warning = ""
        warning_setter = getattr(self.__dict__.get("_characters_page"), "set_data_warning", None)
        if callable(warning_setter):
            warning_setter("")
        setter = getattr(
            self.__dict__.get("_characters_page"),
            "set_data_error",
            None,
        )
        if callable(setter):
            setter("")

    def _current_portrait_target(self) -> PortraitTarget | None:
        selection = self._data_selection
        if selection is None:
            return None
        if self._docker_mode():
            snapshot = getattr(self, "_runtime_snapshot", None)
            if (
                not self._docker_data_selection_is_current(selection)
                or snapshot is None
                or snapshot.backend is not RuntimeBackend.DOCKER_COMPOSE
                or snapshot.target_identity != selection.target_identity
                or snapshot.settings_identity != selection.settings_identity
                or snapshot.monitor_generation != selection.monitor_generation
                or snapshot.endpoints is None
                or snapshot.endpoints.image is None
            ):
                return None
            return PortraitTarget(
                target_identity=selection.target_identity,
                image_endpoint=snapshot.endpoints.image,
                settings_identity=selection.settings_identity,
                monitor_generation=selection.monitor_generation,
            )
        root = str(self._cfg.get("evejs_root", ""))
        if not root:
            return None
        return PortraitTarget(
            target_identity=selection.target_identity,
            native_root=Path(root),
        )

    def _background_data_active(self) -> bool:
        portrait_checker = getattr(
            getattr(self, "_characters_page", None),
            "portrait_loads_active",
            None,
        )
        portrait_active = bool(
            callable(portrait_checker) and portrait_checker()
        )
        return self._data_load_active() or portrait_active

    def _prune_and_update(self) -> None:
        removed = self._tracker.prune_dead()
        sessions = getattr(self, "_client_sessions", None)
        if sessions is not None and (removed or sessions.pending):
            sessions.save(self._tracker, self._cfg)
        if removed > 0:
            # Cards and group eligibility use cached account data, so repair
            # their process state synchronously before the slower data reload.
            self._refresh_character_views()
            self._update_status_bar()
            self._queue_character_activity_refresh()

    def _queue_character_activity_refresh(self) -> None:
        """Coalesce nearby lifecycle changes into one background data reload."""
        timer = self.__dict__.get("_character_activity_timer")
        if timer is not None and not self._close_in_progress and not timer.isActive():
            timer.start()

    def _observe_character_activity(self, snapshot: RuntimeSnapshot) -> None:
        # Ignore observation timestamps and repeated health polls. Process
        # identities also catch service restarts that remain ONLINE between polls.
        key = (
            snapshot.backend, snapshot.target_identity,
            snapshot.game, snapshot.market, snapshot.running_clients,
            snapshot.game_pid, snapshot.market_pid,
            snapshot.game_container, snapshot.market_container,
            snapshot.game_runtime_identity,
        )
        previous = self.__dict__.get("_character_activity_key")
        self._character_activity_key = key
        if previous is not None and previous != key:
            self._queue_character_activity_refresh()

    def _build_runtime_snapshot(
        self,
        game_reachable: bool | None = None,
        market_reachable: bool | None = None,
    ) -> RuntimeSnapshot:
        """Derive one authoritative snapshot from one reachability observation."""
        cached_game, cached_market = getattr(
            self,
            "_service_reachability",
            (False, False),
        )
        if game_reachable is None:
            game_reachable = cached_game
        if market_reachable is None:
            market_reachable = cached_market
        running_clients = self._tracker.running_count

        game_state, game_pid, game_error = derive_service_state(
            reachable=game_reachable,
            process=self._server_proc,
            intent=getattr(self, "_server_intent", None),
            last_error=getattr(self, "_server_error", None),
        )
        market_state, market_pid, market_error = derive_service_state(
            reachable=market_reachable,
            process=self._market_proc,
            intent=getattr(self, "_market_intent", None),
            last_error=getattr(self, "_market_error", None),
        )
        return RuntimeSnapshot(
            game=game_state,
            market=market_state,
            running_clients=running_clients,
            game_pid=game_pid,
            market_pid=market_pid,
            game_owned=game_pid is not None,
            market_owned=market_pid is not None,
            game_error=game_error,
            market_error=market_error,
            startup_started_ns=getattr(self, "_startup_started_ns", None),
            startup_delayed=getattr(self, "_startup_delayed", False),
            startup_can_cancel=(
                getattr(self, "_startup_started_ns", None) is not None
                and not getattr(self, "_startup_cancelling", False)
            ),
        )

    @pyqtSlot(object)
    def _on_docker_observation(
        self, observation: DockerObservation, generation: int | None = None
    ) -> None:
        """Adapt read-only container state into the existing snapshot fan-out."""
        mod_error = (
            DOCKER_MODS_UNAVAILABLE_MESSAGE
            if getattr(observation, "mod_error", None) else None
        )
        pending_observation_token = getattr(
            self,
            "_pending_docker_mod_observation_token",
            None,
        )
        pending_observation_floor_ns = getattr(
            self,
            "_pending_docker_mod_observation_floor_ns",
            None,
        )
        observation_sample_started_ns = getattr(
            observation,
            "sample_started_monotonic_ns",
            None,
        )
        if (
            type(observation_sample_started_ns) is int
            and observation_sample_started_ns <= getattr(self, "_docker_start_sample_floor_ns", -1)
        ):
            return
        if pending_observation_token is not None and (
            type(pending_observation_floor_ns) is not int
            or type(observation_sample_started_ns) is not int
            or observation_sample_started_ns <= pending_observation_floor_ns
        ):
            # ``observation_sampled`` and ``observation_changed`` are separate
            # queued signals. Drop the latter too when its poll began before
            # the recreate result was accepted, otherwise stale presentation
            # state can cross the same GUI boundary we just rejected.
            return
        current_generation = getattr(self, "_monitor_generation", 0)
        if (
            self._close_in_progress
            or not self._docker_mode()
            or (generation is not None and generation != current_generation)
            or observation.monitor_generation != current_generation
            or observation.settings_identity
            != self._docker_monitor_settings_identity()
        ):
            return
        quarantined_targets = getattr(
            self,
            "_docker_mod_quarantined_targets",
            {},
        )
        quarantine_floor_ns = quarantined_targets.get(observation.target_identity)
        if quarantine_floor_ns is not None:
            sample_started_ns = getattr(
                observation,
                "sample_started_monotonic_ns",
                None,
            )
            safely_stopped = bool(
                observation.game in {ServiceState.OFFLINE, ServiceState.FAILED}
                and observation.game_runtime_identity is None
            )
            if (
                type(sample_started_ns) is not int
                or sample_started_ns <= quarantine_floor_ns
                or not safely_stopped
            ):
                return
            quarantined_targets.pop(observation.target_identity, None)
        previous_snapshot = getattr(self, "_runtime_snapshot", None)
        target_changed = (
            previous_snapshot is not None
            and previous_snapshot.backend is RuntimeBackend.DOCKER_COMPOSE
            and (
                previous_snapshot.target_identity != observation.target_identity
                or bool(getattr(previous_snapshot, "docker_mod_error", None)) != bool(mod_error)
            )
        )
        previous_image = (
            previous_snapshot.endpoints.image
            if previous_snapshot is not None
            and previous_snapshot.endpoints is not None
            else None
        )
        current_image = (
            observation.endpoints.image
            if observation.endpoints is not None
            else None
        )
        portrait_context_changed = (
            previous_snapshot is not None
            and previous_snapshot.backend is RuntimeBackend.DOCKER_COMPOSE
            and (
                previous_snapshot.target_identity,
                previous_snapshot.settings_identity,
                previous_snapshot.monitor_generation,
                previous_image,
            )
            != (
                observation.target_identity,
                observation.settings_identity,
                observation.monitor_generation,
                current_image,
            )
        )
        game_runtime_lost = (
            previous_snapshot is not None
            and previous_snapshot.backend is RuntimeBackend.DOCKER_COMPOSE
            and previous_snapshot.game is ServiceState.ONLINE
            and observation.game is not ServiceState.ONLINE
        )
        current_mod_snapshot = getattr(
            self,
            "_current_mod_runtime_snapshot",
            None,
        )
        docker_identity_lost = bool(
            isinstance(current_mod_snapshot, ModRuntimeSnapshot)
            and current_mod_snapshot.backend == DOCKER_BACKEND
            and (
                mod_error is not None
                or observation.target_identity
                != getattr(self, "_attested_docker_target_identity", None)
                or observation.game_identity
                != getattr(self, "_attested_docker_container_id", None)
                or observation.game_runtime_identity
                != current_mod_snapshot.runtime_identity
            )
        )
        if target_changed or game_runtime_lost or docker_identity_lost:
            self._publish_mod_runtime_snapshot(None)
        if target_changed:
            self._docker_tool_token = None
            if getattr(self, "_docker_character_token", None) is not None:
                self._abort_docker_character_creation(
                    "The observed Docker Compose target changed while character "
                    "creation was finishing. Verify the selected target before "
                    "trying again."
                )
            self._cancel_launch_queue()
            if hasattr(self, "_account_thread"):
                self._cancel_data_loads()
            self._data_selection = None
            self._clear_data_load_error()
            self._accounts = []
            portrait_invalidate = getattr(
                getattr(self, "_characters_page", None),
                "invalidate_portrait_target",
                None,
            )
            if callable(portrait_invalidate):
                portrait_invalidate()
            self._close_console_for_target_change()
        if mod_error != getattr(self, "_docker_monitor_mod_error", None):
            self._docker_monitor_mod_error = mod_error
            if mod_error:
                log.warning(
                    "Docker status fallback (stage=mods reason=mods_unavailable)"
                )
            else:
                log.info("Docker status is using the launcher mod override again")
        policy = DockerControlPolicy(self._cfg.get("docker_control_policy", "connect_only"))
        snapshot = RuntimeSnapshot(
            game=observation.game, market=observation.market,
            running_clients=self._tracker.running_count,
            game_error=observation.game_error or mod_error, market_error=observation.market_error,
            backend=RuntimeBackend.DOCKER_COMPOSE, docker_control_policy=policy,
            game_container=observation.game_identity, market_container=observation.market_identity,
            game_health=observation.game_health, market_health=observation.market_health,
            endpoints=observation.endpoints,
            target_identity=observation.target_identity,
            settings_identity=observation.settings_identity,
            monitor_generation=observation.monitor_generation,
            game_runtime_identity=observation.game_runtime_identity,
            docker_mod_error=mod_error,
        )
        startup_started = getattr(self, "_startup_started_ns", None)
        startup_action = getattr(self, "_docker_lifecycle_action", None)
        if startup_started is not None and startup_action is not None:
            self._docker_startup_observation = observation
            game_affected, market_affected = self._docker_lifecycle_scope(startup_action)
            starting_snapshot = self._docker_cached_snapshot()
            cancelling = getattr(self, "_startup_cancelling", False)
            waiting = ServiceState.STOPPING if cancelling else ServiceState.STARTING
            prior = getattr(self, "_docker_lifecycle_snapshot", None)
            track_market = market_affected and getattr(prior, "market", None) is not ServiceState.ONLINE
            snapshot = replace(
                snapshot,
                game=waiting if game_affected else snapshot.game,
                market=waiting if track_market else snapshot.market,
                game_error=starting_snapshot.game_error if game_affected else snapshot.game_error,
                market_error=starting_snapshot.market_error if track_market else snapshot.market_error,
                startup_started_ns=startup_started,
                startup_delayed=getattr(self, "_startup_delayed", False),
                startup_can_cancel=not cancelling,
            )
        self._runtime_snapshot = snapshot
        if portrait_context_changed:
            self._refresh_character_views()
        self._apply_runtime_snapshot(snapshot)
        if target_changed:
            self._refresh_characters()

    @staticmethod
    def _service_action_text(
        service: str,
        state: ServiceState,
        owned: bool,
        backend: RuntimeBackend = RuntimeBackend.NATIVE,
        policy: DockerControlPolicy | None = None,
    ) -> str:
        if backend is RuntimeBackend.DOCKER_COMPOSE:
            if policy is DockerControlPolicy.MANAGED:
                return {
                    ServiceState.OFFLINE: f"▶ Start {service}",
                    ServiceState.STARTING: f"⏳ Starting {service}…",
                    ServiceState.ONLINE: f"■ Stop {service}",
                    ServiceState.STOPPING: f"⏳ Stopping {service}…",
                    ServiceState.FAILED: f"↻ Retry {service}",
                    ServiceState.UNKNOWN: f"{service}: Docker unavailable",
                }[state]
            labels = {
                ServiceState.OFFLINE: f"{service}: Offline",
                ServiceState.STARTING: f"{service}: Starting…",
                ServiceState.ONLINE: f"{service}: Online",
                ServiceState.STOPPING: f"{service}: Stopping…",
                ServiceState.FAILED: f"{service}: Failed",
                ServiceState.UNKNOWN: f"{service}: Docker unavailable",
            }
            return labels[state]
        if state is ServiceState.ONLINE and not owned:
            return f"{service}: External"
        labels = {
            ServiceState.OFFLINE: f"▶ Start {service}",
            ServiceState.STARTING: f"⏳ Starting {service}…",
            ServiceState.ONLINE: f"■ Stop {service}",
            ServiceState.STOPPING: f"⏳ Stopping {service}…",
            ServiceState.FAILED: f"↻ Retry {service}",
            ServiceState.UNKNOWN: f"{service}: Docker unavailable",
        }
        return labels[state]

    @staticmethod
    def _service_action_enabled(
        state: ServiceState,
        owned: bool,
        backend: RuntimeBackend = RuntimeBackend.NATIVE,
        policy: DockerControlPolicy | None = None,
    ) -> bool:
        """Keep launcher controls inactive for external or transitional services."""
        if backend is RuntimeBackend.DOCKER_COMPOSE:
            return policy is DockerControlPolicy.MANAGED and state not in {
                ServiceState.STARTING, ServiceState.STOPPING, ServiceState.UNKNOWN,
            }
        if state in {ServiceState.STARTING, ServiceState.STOPPING}:
            return False
        return state is not ServiceState.ONLINE or owned

    @staticmethod
    def _service_action_tooltip(
        service: str,
        state: ServiceState,
        owned: bool,
        backend: RuntimeBackend = RuntimeBackend.NATIVE,
        policy: DockerControlPolicy | None = None,
    ) -> str:
        """Explain why a service action is unavailable without exposing paths."""
        if backend is RuntimeBackend.DOCKER_COMPOSE:
            if policy is DockerControlPolicy.CONNECT_ONLY:
                return "Connect-only Docker mode cannot change containers."
            if state in {ServiceState.STARTING, ServiceState.STOPPING}:
                return f"{service} is changing state"
            if state is ServiceState.UNKNOWN:
                return "Docker state is unavailable"
            return ""
        if state is ServiceState.ONLINE and not owned:
            return (
                f"{service} was started outside this launcher and must be stopped "
                "from its original console"
            )
        if state is ServiceState.STARTING:
            return f"{service} is starting"
        if state is ServiceState.STOPPING:
            return f"{service} is stopping"
        return ""

    def _set_runtime_page_roots(self, root: str) -> None:
        """Update both root-dependent pages, tolerating isolated test doubles."""
        mods_page = getattr(self, "_mods_page", None)
        set_mods_root = getattr(mods_page, "set_evejs_root", None)
        if callable(set_mods_root):
            set_mods_root(root)
        else:
            refresh_mods = getattr(mods_page, "refresh_mods", None)
            if callable(refresh_mods):
                refresh_mods()
        set_tools_root = getattr(
            getattr(self, "_tools_page", None),
            "set_evejs_root",
            None,
        )
        if callable(set_tools_root):
            set_tools_root(root)

    def _sync_runtime_pages(self, snapshot: RuntimeSnapshot) -> None:
        """Push one cached root/backend capability context into Mods and Tools."""
        cfg = getattr(self, "_cfg", None)
        if not isinstance(cfg, dict):
            return
        root = str(cfg.get("evejs_root", ""))
        compose_file = str(cfg.get("docker_compose_file", ""))
        current_context = (
            root,
            snapshot.backend,
            snapshot.docker_control_policy,
            compose_file,
        )
        previous_context = getattr(self, "_runtime_page_context", None)
        if previous_context == current_context:
            return

        root_changed = previous_context is None or previous_context[0] != root
        mods_context_changed = (
            previous_context is None
            or previous_context[1:3] != current_context[1:3]
        )
        tools_context_changed = (
            previous_context is None
            or previous_context[1:4] != current_context[1:4]
        )
        mods_page = getattr(self, "_mods_page", None)
        tools_page = getattr(self, "_tools_page", None)

        if root_changed:
            self._set_runtime_page_roots(root)
        if mods_context_changed:
            set_mods_context = getattr(mods_page, "set_runtime_context", None)
            if callable(set_mods_context):
                set_mods_context(
                    snapshot.backend,
                    snapshot.docker_control_policy,
                )
        if tools_context_changed:
            set_tools_context = getattr(tools_page, "set_runtime_context", None)
            if callable(set_tools_context):
                set_tools_context(
                    snapshot.backend,
                    snapshot.docker_control_policy,
                    compose_file=compose_file,
                )
        self._runtime_page_context = current_context

    def _set_nav_service_action_text(self, service: str, source_text: str) -> None:
        """Use localized navigation when available, retaining test adapters."""
        setter = getattr(self._nav, "set_service_action_text", None)
        if callable(setter):
            setter(service, source_text)
            return
        getattr(self._nav, f"btn_{service}").setText(source_text)

    def _apply_runtime_snapshot(self, snapshot: RuntimeSnapshot) -> None:
        """Fan one snapshot out to footer, navigation, and Home."""
        bar = getattr(self, "_installation_bar", None)
        if bar is not None:
            bar.refresh()
        self._observe_character_activity(snapshot)
        self._sync_runtime_pages(snapshot)
        self._status_bar.set_server_state(
            snapshot.game, pid=snapshot.game_pid, container=snapshot.game_container,
            error=snapshot.game_error, external=snapshot.is_native_external("game"),
        )
        self._status_bar.set_market_state(
            snapshot.market, pid=snapshot.market_pid, container=snapshot.market_container,
            error=snapshot.market_error, external=snapshot.is_native_external("market"),
        )
        self._status_bar.set_client_count(snapshot.running_clients)

        self._set_nav_service_action_text(
            "server",
            self._service_action_text(
                "Server",
                snapshot.game,
                snapshot.game_owned,
                snapshot.backend,
                snapshot.docker_control_policy,
            ),
        )
        self._set_nav_service_action_text(
            "market",
            self._service_action_text(
                "Market",
                snapshot.market,
                snapshot.market_owned,
                snapshot.backend,
                snapshot.docker_control_policy,
            ),
        )
        self._nav.btn_server.setEnabled(
            self._service_action_enabled(
                snapshot.game, snapshot.game_owned, snapshot.backend,
                snapshot.docker_control_policy,
            )
        )
        self._nav.btn_market.setEnabled(
            self._service_action_enabled(
                snapshot.market, snapshot.market_owned, snapshot.backend,
                snapshot.docker_control_policy,
            )
        )
        self._nav.btn_server.setToolTip(
            translate_service_tooltip(
                self._service_action_tooltip(
                    "Server",
                    snapshot.game,
                    snapshot.game_owned,
                    snapshot.backend,
                    snapshot.docker_control_policy,
                )
            )
        )
        self._nav.btn_market.setToolTip(
            translate_service_tooltip(
                self._service_action_tooltip(
                    "Market",
                    snapshot.market,
                    snapshot.market_owned,
                    snapshot.backend,
                    snapshot.docker_control_policy,
                )
            )
        )
        self._nav.set_badge_count(
            int(Page.CHARACTERS),
            snapshot.running_clients,
        )
        self._nav.btn_kill_all.setEnabled(snapshot.running_clients > 0)
        self._nav.btn_kill_all.setToolTip(
            translate("tooltip.kill_all_active")
            if snapshot.running_clients > 0
            else translate("tooltip.kill_all_inactive")
        )
        self._home_page.apply_runtime_snapshot(snapshot)
        self._refresh_character_creation_availability(snapshot)
        docker = snapshot.backend is RuntimeBackend.DOCKER_COMPOSE
        if docker:
            managed = snapshot.docker_control_policy is DockerControlPolicy.MANAGED
            transitional = {ServiceState.STARTING, ServiceState.STOPPING, ServiceState.UNKNOWN}
            game_busy = snapshot.game in transitional
            market_busy = snapshot.market in transitional
            game_enabled = managed and not game_busy
            market_blocked = snapshot.game in {
                ServiceState.ONLINE, ServiceState.STARTING, ServiceState.STOPPING,
                ServiceState.FAILED, ServiceState.UNKNOWN,
            }
            market_enabled = managed and not market_busy and not market_blocked
            mods_unavailable = bool(getattr(snapshot, "docker_mod_error", None))
            if mods_unavailable:
                # Keep explicit Stop available for an observed online service.
                game_enabled = game_enabled and snapshot.game is ServiceState.ONLINE
                market_enabled = market_enabled and snapshot.market is ServiceState.ONLINE
            self._nav.btn_server.setEnabled(game_enabled)
            self._nav.btn_market.setEnabled(market_enabled)
            if not managed:
                reason = translate_service_tooltip(
                    "Connect-only Docker mode cannot change containers."
                )
                self._nav.btn_server.setToolTip(reason)
                self._nav.btn_market.setToolTip(reason)
                self._home_page.btn_start_servers.setEnabled(False)
                self._home_page.btn_start_servers.setToolTip(reason)
            elif market_blocked:
                self._nav.btn_market.setToolTip(
                    translate_service_tooltip("Stop Server first")
                )
            if managed and mods_unavailable:
                if not game_enabled:
                    self._nav.btn_server.setToolTip(DOCKER_MODS_UNAVAILABLE_MESSAGE)
                if not market_enabled and not market_blocked:
                    self._nav.btn_market.setToolTip(DOCKER_MODS_UNAVAILABLE_MESSAGE)
            self._nav.btn_characters.setEnabled(True)
            self._nav.btn_characters.setToolTip("")
            set_character_launch = getattr(
                getattr(self, "_characters_page", None),
                "set_launch_available",
                None,
            )
            if callable(set_character_launch):
                launch_available, launch_reason = self._docker_launch_capability(
                    snapshot
                )
                roster_error = self.__dict__.get("_data_load_error", "")
                set_character_launch(launch_available and not roster_error, roster_error or launch_reason)
            self._nav.btn_mods.setEnabled(True)
            self._nav.btn_mods.setToolTip("")
            self._nav.btn_tools.setEnabled(True)
            self._nav.btn_tools.setToolTip("")
        else:
            self._nav.btn_characters.setEnabled(True)
            self._nav.btn_characters.setToolTip("")
            set_character_launch = getattr(
                getattr(self, "_characters_page", None),
                "set_launch_available",
                None,
            )
            if callable(set_character_launch):
                roster_error = self.__dict__.get("_data_load_error", "")
                set_character_launch(not roster_error, roster_error)
            self._nav.btn_mods.setEnabled(True)
            self._nav.btn_mods.setToolTip("")
            self._nav.btn_tools.setEnabled(True)
            self._nav.btn_tools.setToolTip("")

    def _on_service_probe(
        self, probe: ServiceProbe, generation: int | None = None
    ) -> None:
        """Receive one worker observation and fan it out without re-probing."""
        if (
            self._close_in_progress
            or self._docker_mode()
            or (generation is not None and generation != getattr(self, "_monitor_generation", 0))
            or probe.sample_started_ns <= getattr(self, "_native_start_sample_floor_ns", -1)
        ):
            return
        prior_game_reachable = self._service_reachability[0]
        game_reachable, market_reachable = self._service_reachability
        start_market, start_game = getattr(self, "_lifecycle_start_scope", (False, False))
        if not start_game and getattr(self._server_proc, "pid", None) == probe.game_pid:
            game_reachable = probe.game_reachable
            if self._server_proc is not None and self._server_proc.poll() is not None:
                game_reachable = False
        if not start_market and getattr(self._market_proc, "pid", None) == probe.market_pid:
            market_reachable = probe.market_reachable
            if self._market_proc is not None and self._market_proc.poll() is not None:
                market_reachable = False
        self._service_reachability = (
            game_reachable,
            market_reachable,
        )
        if game_reachable and getattr(self, "_server_intent", None) is not ServiceState.STOPPING:
            self._server_intent = None
            self._server_error = None
        if market_reachable and getattr(self, "_market_intent", None) is not ServiceState.STOPPING:
            self._market_intent = None
            self._market_error = None
        if (
            prior_game_reachable
            and not game_reachable
        ) or self._native_mod_runtime_identity_lost():
            self._publish_mod_runtime_snapshot(None)
        snapshot = self._build_runtime_snapshot(
            game_reachable=game_reachable,
            market_reachable=market_reachable,
        )
        self._runtime_snapshot = snapshot
        self._apply_runtime_snapshot(snapshot)

    def _native_mod_runtime_identity_lost(self) -> bool:
        """Return whether Native evidence no longer names our live process."""

        current_mod_snapshot = getattr(
            self,
            "_current_mod_runtime_snapshot",
            None,
        )
        return bool(
            isinstance(current_mod_snapshot, ModRuntimeSnapshot)
            and current_mod_snapshot.backend == NATIVE_BACKEND
            and (
                not self._server_process_alive()
                or current_mod_snapshot.pid
                != getattr(getattr(self, "_server_proc", None), "pid", None)
            )
        )

    def _schedule_service_monitor_start(self) -> None:
        """Yield one GUI event turn before creating the monitor worker."""
        if (
            self._service_thread is not None
            or self._service_monitor_start_pending
            or vars(self).get("_runtime_startup_deferred", False)
            or self._close_in_progress
        ):
            return
        self._service_monitor_start_pending = True
        QTimer.singleShot(0, self._start_service_monitor_after_show)

    @pyqtSlot()
    def _start_service_monitor_after_show(self) -> None:
        """Create the monitor only when the window remains open after showEvent."""
        if not self._service_monitor_start_pending:
            return
        self._service_monitor_start_pending = False
        if self._close_in_progress:
            return
        self._start_service_monitor()

    def _start_service_monitor(self) -> None:
        """Start the long-lived endpoint monitor after the window is shown."""
        if self._service_thread is not None:
            return
        thread = QThread(self)
        generation = getattr(self, "_monitor_generation", 0)
        if self._docker_mode():
            draft = self._docker_setup_draft()

            def target_factory() -> ComposeTarget:
                # Monitoring, data, lifecycle, and mutation workers must all
                # observe the same ordered launcher-owned override chain.
                return attach_docker_mod_override(build_compose_target(draft))

            monitor = DockerMonitor(
                target_factory,
                inspector_factory=lambda: ComposeInspector(DockerCommandRunner()),
                # A drifted mod override must not hide whether the project is
                # running; status falls back to the plain project, whose
                # mod readiness is unavailable until attachment is repaired.
                fallback_target_factory=lambda: build_compose_target(draft),
                interval_ms=5_000,
                monitor_generation=generation,
                settings_identity=self._docker_monitor_settings_identity(),
                missing_selection=(draft.evejs_root, draft.project_name)
                if getattr(self, "editions", None) is not None else None,
            )
        else:
            from .core.host import IS_LINUX
            monitor = ServiceMonitor(
                interval_ms=5_000,
                game_port=self._native_game_port(),
                **({"linux_root": str(self._cfg.get("evejs_root", ""))} if IS_LINUX else {}),
            )
        monitor.moveToThread(thread)
        thread.started.connect(monitor.start)
        if isinstance(monitor, DockerMonitor):
            monitor.observation_sampled.connect(
                lambda observation, generation=generation: self._on_docker_mod_runtime_observation_sample(
                    observation,
                    generation,
                )
            )
            monitor.observation_changed.connect(
                lambda observation, generation=generation: self._on_docker_observation(
                    observation, generation
                )
            )
            self._docker_observe_requested.connect(monitor.observe_now)
        else:
            monitor.probe_observed.connect(
                lambda probe, generation=generation: self._on_service_probe(probe, generation)
            )
            monitor.set_owned_processes(
                getattr(self._server_proc, "pid", None),
                getattr(self._market_proc, "pid", None),
            )
            self._service_probe_requested.connect(monitor.probe_now)
        self._service_monitor_stop_requested.connect(monitor.stop)
        thread.finished.connect(monitor.deleteLater)
        thread.finished.connect(
            lambda monitored_thread=thread: self._on_service_monitor_thread_finished(monitored_thread),
            Qt.ConnectionType.QueuedConnection,
        )
        self._service_thread = thread
        self._service_monitor = monitor
        if self._docker_mode():
            snapshot = self._docker_unknown_snapshot()
            self._runtime_snapshot = snapshot
            self._apply_runtime_snapshot(snapshot)
        thread.start()

    def _on_service_monitor_thread_finished(self, finished_thread: QThread | None = None) -> None:
        """Retry a deferred window close once the retained worker has stopped."""
        thread = self._service_thread
        if finished_thread is not None and finished_thread is not thread:
            return
        current_monitor_finished = (
            getattr(self, "_service_monitor", None) is not None
        )
        self._service_monitor = None
        self._service_thread = None
        if current_monitor_finished:
            # Without the Native PID or Docker container inspection heartbeat,
            # the last verified runtime is no longer current evidence.
            self._publish_mod_runtime_snapshot(None)
        if thread is not None:
            thread.deleteLater()
        if self._service_monitor_restart_pending:
            self._service_monitor_restart_pending = False
            if not self._close_in_progress:
                self._schedule_service_monitor_start()
        elif self._service_monitor_start_pending and not self._close_in_progress:
            self._schedule_service_monitor_start()
        if self._close_in_progress and self._service_thread is not None:
            QTimer.singleShot(0, self._resume_requested_close)
        elif self._close_in_progress:
            QTimer.singleShot(0, self._resume_requested_close)

    def _stop_service_monitor(self) -> bool:
        """Stop the worker timer and report whether its thread has terminated."""
        self._service_monitor_start_pending = False
        thread = self._service_thread
        if thread is None:
            return True
        monitor = self._service_monitor
        if monitor is not None:
            monitor.request_shutdown()
        thread.requestInterruption()
        self._service_monitor_stop_requested.emit()
        thread.quit()
        if isinstance(monitor, DockerMonitor):
            # Docker CLI may still be returning.  Its shutdown is intentionally
            # asynchronous; finished callback owns reference release/restart.
            return False
        if not thread.wait(2_000):
            log.warning("Service monitor thread did not stop within 2 seconds")
            thread.requestInterruption()
            thread.quit()
            if not thread.wait(1_000):
                log.error("Service monitor thread remained alive after shutdown")
                return False
        self._service_monitor = None
        self._service_thread = None
        return True

    def _update_status_bar(self) -> None:
        # Keep request-level readiness I/O off the GUI thread, including before show().
        if self._docker_mode():
            snapshot = self._docker_cached_snapshot()
            self._runtime_snapshot = snapshot
            self._apply_runtime_snapshot(snapshot)
            return
        snapshot = self._build_runtime_snapshot()
        self._runtime_snapshot = snapshot
        self._apply_runtime_snapshot(snapshot)
        if self._service_monitor is not None:
            self._service_probe_requested.emit()

    # ── Console panel toggle ──────────────────────────────────────────

    def _docker_log_target_factory(self) -> Callable[[], ComposeTarget]:
        """Capture raw settings; worker-thread factory validates and resolves them."""
        draft = self._docker_setup_draft()

        def target_factory() -> ComposeTarget:
            return attach_docker_mod_override(
                build_compose_target(draft)
            )

        return target_factory

    def _restart_docker_monitor_for_compose_change(self) -> None:
        """Replace a monitor whose captured Compose file chain is now stale."""
        self._service_monitor_restart_pending = True
        if self._stop_service_monitor():
            self._service_monitor_restart_pending = False
            if not self._close_in_progress:
                self._schedule_service_monitor_start()

    def _start_docker_log_stream(self, service: str) -> None:
        """Start exactly one read-only local CLI follower for the selected service."""
        self._console_panel.begin_stream(
            f"Docker Compose — {service.title()} logs",
            allow_templates=True,
        )
        if self._docker_log_thread is not None:
            self._pending_docker_log_service = service
            self._stop_docker_log_stream(clear_pending=False)
            return
        self._log_generation += 1
        thread = QThread(self)
        token = object()
        worker = DockerLogWorker(self._docker_console_target_factory(), service=service, token=token)
        move_worker_to_thread(worker, thread, finish_signal="terminal")
        thread.started.connect(worker.run)
        worker.line.connect(self._on_docker_log_line)
        worker.diagnostic.connect(self._on_docker_log_diagnostic)
        thread.finished.connect(self._on_docker_log_thread_finished)
        self._docker_log_thread = thread
        self._docker_log_worker = worker
        self._docker_log_service = service
        self._docker_log_token = token
        thread.start()

    def _stop_docker_log_stream(self, *, clear_pending: bool = True) -> bool:
        """Request follower cancellation without waiting on the GUI thread."""
        self._log_generation = getattr(self, "_log_generation", 0) + 1
        if clear_pending:
            self._pending_docker_log_service = None
        # Queued cross-thread line/diagnostic delivery must be invalid before
        # cancellation returns; worker/thread ownership remains retained until
        # their exact QThread finalizer runs.
        self._docker_log_token = None
        worker = getattr(self, "_docker_log_worker", None)
        thread = getattr(self, "_docker_log_thread", None)
        if worker is None or thread is None:
            return True
        worker.request_cancel()
        return False

    def _set_console_service(self, service: str | None) -> None:
        self._console_service = service
        status_bar = getattr(self, "_status_bar", None)
        if status_bar is not None:
            status_bar.set_open_console(service)

    def _on_console_panel_closed(self) -> None:
        self._set_console_service(None)
        if self._docker_mode() or getattr(self, "_docker_log_thread", None) is not None:
            self._stop_docker_log_stream()

    def _close_console_for_target_change(self) -> None:
        panel = getattr(self, "_console_panel", None)
        # A launcher hidden to the tray still has an open child panel. Stop
        # its file timer as well as a Docker stream before changing worlds.
        if panel is not None and not panel.isHidden():
            panel.stop()
        else:
            self._stop_docker_log_stream()

    @pyqtSlot(object, str)
    def _on_docker_log_line(self, token: object, line: str) -> None:
        if (token is self._docker_log_token and self._docker_log_worker is not None
                and self._docker_mode() and not self._close_in_progress):
            self._console_panel.append_stream_line(line)

    @pyqtSlot(object, str)
    def _on_docker_log_diagnostic(self, token: object, message: str) -> None:
        if (token is self._docker_log_token and self._docker_log_worker is not None
                and self._docker_mode() and not self._close_in_progress):
            self._console_panel.finish_stream(message)

    @pyqtSlot()
    def _on_docker_log_thread_finished(self) -> None:
        """GUI-affine finalizer: release every exact session, then replace once."""
        thread = self.sender()
        if not isinstance(thread, QThread):
            return
        current = thread is self._docker_log_thread
        if current:
            self._docker_log_worker = None
            self._docker_log_thread = None
            self._docker_log_service = None
            self._docker_log_token = None
        # Stale retained threads still receive exact cleanup; never early-return.
        thread.deleteLater()
        if current:
            pending = self._pending_docker_log_service
            self._pending_docker_log_service = None
            if pending and self._docker_mode() and not self._close_in_progress:
                self._pending_docker_log_service = pending
                QTimer.singleShot(0, self._start_pending_docker_log_stream)
        if self._close_in_progress:
            QTimer.singleShot(0, self._resume_requested_close)

    @pyqtSlot()
    def _start_pending_docker_log_stream(self) -> None:
        """Start the one serialized replacement after its exact predecessor ends."""
        pending = self._pending_docker_log_service
        self._pending_docker_log_service = None
        if pending and self._docker_mode() and not self._close_in_progress:
            self._start_docker_log_stream(pending)

    def _on_console_toggled(self, name: str) -> None:
        """Close the selected console, or switch directly to the other service."""
        if name not in {"server", "market"}:
            return
        if name == getattr(self, "_console_service", None) and self._console_panel.isVisible():
            self._console_panel.stop()
            return
        if self._docker_mode():
            if not hasattr(self, "_docker_log_worker"):
                self._docker_unavailable("Docker console logs are not available in this version.")
                return
            self._set_console_service(name)
            self._start_docker_log_stream(name)
            return

        evejs_root = self._cfg.get("evejs_root", "")
        if not evejs_root:
            return
        get_console = get_server_console_log if name == "server" else get_market_console_log
        self._set_console_service(name)
        self._console_panel.tail(get_console(evejs_root), title=f"{name.title()} Console")

    # ── Event filter: resize cursors + click-outside-console ──────────

    # Our permanent window observers share the existing application filter.
    # Qt visits the most recently attached filter first. Temporary modal,
    # picker and tour interceptors still have their own Qt registrations.
    def _watch_ui(self, observer, *events):
        for kind in events:
            self._ui_filters[kind] = (observer, *self._ui_filters.get(kind, ()))

    def _unwatch_ui(self, observer):
        for kind, observers in self._ui_filters.items():
            if observer in observers:
                self._ui_filters[kind] = tuple(x for x in observers if x is not observer)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        kind = event.type()
        observers = getattr(self, "_ui_filters", {}).get(kind, ())
        if observers:
            from PyQt6 import sip
            for observer in observers:
                if not sip.isdeleted(observer) and observer in self._ui_filters[kind]:
                    if observer.eventFilter(obj, event):
                        return True
        # Application filters also see widget construction/destruction events;
        # only query the widget's window for actual mouse input.
        own_widget = (
            kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseMove)
            and isinstance(obj, QWidget) and obj.window() is self
        )
        if own_widget:
            if kind == QEvent.Type.MouseButtonPress:
                # Child widgets (especially the title bar) accept presses before
                # MainWindow.mousePressEvent can see them. Frame resizing owns
                # the border even when a title-bar button sits underneath it.
                if self._start_frame_resize(event):
                    return True
            elif kind == QEvent.Type.MouseButtonRelease:
                if event.button() == Qt.MouseButton.LeftButton:
                    self._resizing = False

        if (
            kind == QEvent.Type.MouseButtonPress
            and self._console_panel.isVisible()
            and own_widget
        ):
            # A header drag owns the interaction until its matching release.
            # Do not let an application-level event routing quirk turn that
            # drag into an outside click and dismiss the panel mid-resize.
            if not self._console_panel._resizing:
                pos = self._console_panel.mapFromGlobal(
                    event.globalPosition().toPoint()
                )
                services = self._home_page.services_card
                console_control = event.button() == Qt.MouseButton.LeftButton and (
                    self._status_bar.is_console_control(obj)
                    or any(obj is row or row.isAncestorOf(obj) for row in (
                        services.game_row, services.market_row,
                    ))
                )
                if not self._console_panel.rect().contains(pos) and not console_control:
                    self._console_panel.stop()

        if own_widget and kind == QEvent.Type.MouseMove:
            pos = self.mapFromGlobal(event.globalPosition().toPoint())
            # Windows can finish its native resize loop without delivering a
            # widget release. The next hover must restore normal cursor updates.
            if not event.buttons() & Qt.MouseButton.LeftButton:
                self._resizing = False
            if not self._resizing:
                self._update_cursor_for_edge(pos)
        elif kind == QEvent.Type.MouseMove and self._cursor_override_active:
            self._update_cursor_for_edge(QPoint(-1, -1))

        return super().eventFilter(obj, event)

    # ── Frameless resize (startSystemResize + edge cursors) ───────────

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._start_frame_resize(event):
            return
        super().mousePressEvent(event)

    def _start_frame_resize(self, event) -> bool:
        """Consume a frame press so failed native resizing cannot turn into moving."""
        if event.button() == Qt.MouseButton.LeftButton:
            edge = self._edge_at(self.mapFromGlobal(event.globalPosition().toPoint()))
            if edge and self.windowHandle():
                self._resizing = bool(self.windowHandle().startSystemResize(edge))
                event.accept()
                return True
        return False

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._resizing = False
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._resizing:
            self._update_cursor_for_edge(event.position().toPoint())

    def _edge_at(self, pos):
        """Return combined Qt.Edge flags if pos is inside the resize margin."""
        if self.isMaximized() or self.isFullScreen() or not self.rect().contains(pos):
            return None
        w, h = self.width(), self.height()
        x, y = pos.x(), pos.y()

        left = x < self._MARGIN
        right = x > w - self._MARGIN
        top = y < self._MARGIN
        bottom = y > h - self._MARGIN

        if left and top:
            return Qt.Edge.LeftEdge | Qt.Edge.TopEdge
        if right and top:
            return Qt.Edge.RightEdge | Qt.Edge.TopEdge
        if left and bottom:
            return Qt.Edge.LeftEdge | Qt.Edge.BottomEdge
        if right and bottom:
            return Qt.Edge.RightEdge | Qt.Edge.BottomEdge
        if left:
            return Qt.Edge.LeftEdge
        if right:
            return Qt.Edge.RightEdge
        if top:
            return Qt.Edge.TopEdge
        if bottom:
            return Qt.Edge.BottomEdge
        return None

    def _update_cursor_for_edge(self, pos) -> None:
        edge = self._edge_at(pos)

        if edge is None:
            if self._cursor_override_active:
                QApplication.restoreOverrideCursor()
                self._cursor_override_active = False
            return

        if edge == (Qt.Edge.LeftEdge | Qt.Edge.TopEdge):
            shape = Qt.CursorShape.SizeFDiagCursor
        elif edge == (Qt.Edge.RightEdge | Qt.Edge.TopEdge):
            shape = Qt.CursorShape.SizeBDiagCursor
        elif edge == (Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
            shape = Qt.CursorShape.SizeBDiagCursor
        elif edge == (Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
            shape = Qt.CursorShape.SizeFDiagCursor
        elif edge in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            shape = Qt.CursorShape.SizeHorCursor
        elif edge in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
            shape = Qt.CursorShape.SizeVerCursor
        else:
            if self._cursor_override_active:
                QApplication.restoreOverrideCursor()
                self._cursor_override_active = False
            return

        if self._cursor_override_active:
            QApplication.changeOverrideCursor(QCursor(shape))
        else:
            QApplication.setOverrideCursor(QCursor(shape))
            self._cursor_override_active = True

    # ── Update handling ──────────────────────────────────────────────

    def _on_update_available(
        self, version: str, changelog: str, download_url: str, published_at: str
    ) -> None:
        return update_coordination._on_update_available(self, version, changelog, download_url, published_at)

    def _on_update_clicked(self) -> None:
        return update_coordination._on_update_clicked(self)

    def _begin_update_install(self) -> None:
        return update_coordination._begin_update_install(self)

    @pyqtSlot(bool, str)
    def _on_update_install_completed(self, success: bool, error: str) -> None:
        return update_coordination._on_update_install_completed(self, success, error)

    @pyqtSlot()
    def _on_update_install_thread_finished(self) -> None:
        return update_coordination._on_update_install_thread_finished(self)

    def _finish_update_install_if_ready(self) -> None:
        return update_coordination._finish_update_install_if_ready(self)

    def _create_update_checker(self) -> UpdateChecker:
        return update_coordination._create_update_checker(self)

    def _start_update_checker(self, checker: UpdateChecker) -> None:
        return update_coordination._start_update_checker(self, checker)

    def _start_automatic_update_check(self) -> None:
        return update_coordination._start_automatic_update_check(self)

    def _apply_update_settings(self) -> None:
        return update_coordination._apply_update_settings(self)

    def _has_running_update_checker(self) -> bool:
        return update_coordination._has_running_update_checker(self)

    @pyqtSlot()
    def _on_update_checker_finished(self) -> None:
        return update_coordination._on_update_checker_finished(self)

    def _on_update_up_to_date(self, version: str = "") -> None:
        return update_coordination._on_update_up_to_date(self, version)

    def _announce_shipboard(self, event: VoiceEvent, **context: object) -> bool:
        """Publish one non-blocking local announcement without gating its action."""
        try:
            if getattr(self, "_close_in_progress", False):
                return False
            controller = getattr(self, "_audio_controller", None)
        except RuntimeError:
            # Partially constructed diagnostic/test wrappers have no Qt base
            # state. Optional audio must remain inert rather than gate the
            # lifecycle action they are exercising.
            return False
        announce = getattr(controller, "announce", None)
        if not callable(announce):
            return False
        try:
            return bool(announce(event, **context))
        except Exception:  # noqa: BLE001 - optional platform speech must be isolated
            log.exception("Shipboard announcement failed for %s", event.value)
            return False

    @pyqtSlot()
    def _prepare_shipboard_voice(self) -> None:
        """Initialize the local LYRA clip backend once Qt is event-loop ready."""
        if getattr(self, "_close_in_progress", False):
            return
        page = getattr(self, "_settings_page", None)
        controller = getattr(self, "_audio_controller", None)
        if page is None or controller is None:
            return
        attempts = int(getattr(self, "_voice_prepare_attempts", 0)) + 1
        self._voice_prepare_attempts = attempts
        voice_preview_available = False
        if bool(getattr(controller, "speech_supported", False)):
            try:
                voice_preview_available = bool(
                    controller.prepare_voice_preview()
                )
            except Exception:  # noqa: BLE001 - optional local clip probing
                log.exception("Bundled LYRA catalog capability probe failed")
        if not voice_preview_available and attempts < int(
            getattr(self, "_VOICE_PREPARE_MAX_ATTEMPTS", 3)
        ):
            QTimer.singleShot(
                int(getattr(self, "_VOICE_PREPARE_RETRY_DELAY_MS", 250)),
                self._prepare_shipboard_voice,
            )
            return
        voice_reason = (
            "Bundled LYRA voice catalog is ready."
            if voice_preview_available
            else "Bundled LYRA voice asset unavailable."
        )
        page.set_voice_preview_available(
            voice_preview_available,
            voice_reason,
        )

    @pyqtSlot()
    def _start_launcher_ambience(self) -> None:
        """Start the bundled original loop and publish its truthful UI state."""
        if getattr(self, "_close_in_progress", False):
            return
        controller = getattr(self, "_audio_controller", None)
        start_music = getattr(controller, "start_music", None)
        if not callable(start_music):
            return
        try:
            # ``start_music`` reports request acceptance. Real playback is
            # asynchronous, so only AudioController.music_playback_changed
            # may promote the title capsule to its active state.
            start_music()
        except Exception:  # noqa: BLE001 - optional platform media is isolated
            log.exception("Launcher ambience could not be started")
        track_name = str(
            getattr(controller, "music_track_name", "STATION SOUNDSCAPE")
        )
        self._title_bar.set_audio_status(
            bool(getattr(controller, "music_active", False)),
            track_name,
        )

    def _wire_title_bar_music_controls(self) -> None:
        """Connect the optional spectrum and track navigation exactly once."""

        if getattr(self, "_title_bar_music_controls_wired", False):
            return
        controller = getattr(self, "_audio_controller", None)
        title_bar = getattr(self, "_title_bar", None)
        if controller is None or title_bar is None:
            return

        spectrum_signal = getattr(controller, "music_spectrum_changed", None)
        spectrum_connect = getattr(spectrum_signal, "connect", None)
        if callable(spectrum_connect):
            spectrum_connect(title_bar.set_music_spectrum)

        previous_music = getattr(controller, "previous_music", None)
        if callable(previous_music):
            title_bar.previous_music_requested.connect(previous_music)

        next_music = getattr(controller, "next_music", None)
        if callable(next_music):
            title_bar.next_music_requested.connect(next_music)

        self._title_bar_music_controls_wired = True

    @pyqtSlot()
    def _preview_shipboard_voice(self) -> None:
        """Preview LYRA with the unsaved Audio & Voice form values."""
        if getattr(self, "_close_in_progress", False):
            return
        page = getattr(self, "_settings_page", None)
        controller = getattr(self, "_audio_controller", None)
        preview = getattr(controller, "preview_voice", None)
        draft = getattr(page, "audio_preview_settings", None)
        if not callable(preview) or not callable(draft):
            return
        try:
            spoken = bool(preview(draft()))
        except Exception:  # noqa: BLE001 - optional clip playback is isolated
            log.exception("Shipboard voice preview failed")
            spoken = False
        if not spoken:
            # One asynchronous playback rejection is not a capability probe.
            # Keep the verified catalog/backend state so the user can retry.
            log.warning("Shipboard voice preview did not start")

    @pyqtSlot(bool)
    def _on_music_mute_changed(self, muted: bool) -> None:
        """Persist only soundtrack mute without changing LYRA voice output."""
        muted = bool(muted)
        self._cfg["audio_music_muted"] = muted
        try:
            persisted = config.load()
            persisted["audio_music_muted"] = muted
            config.save(persisted)
        except OSError:
            # Music remains safely muted/unmuted for this process even if the
            # preference cannot be written; launcher actions remain unaffected.
            log.exception("Could not persist the soundtrack mute setting")

    @staticmethod
    def _normalized_evejs_root(candidate: dict) -> str:
        """Return one case-insensitive absolute identity for an EveJS root."""
        raw_root = str(candidate.get("evejs_root", "")).strip()
        return (
            str(Path(raw_root).resolve(strict=False)).casefold()
            if raw_root
            else ""
        )

    @classmethod
    def _native_runtime_identity(cls, candidate: dict) -> object:
        """Return one canonical Native root and client-endpoint identity."""
        if candidate.get("runtime_backend") != "native":
            return None
        root_identity = cls._normalized_evejs_root(candidate)
        raw_port = candidate.get("game_port", int(Ports.GAME_TCP))
        try:
            port_identity: object = validate_port(raw_port, label="EveJS game")
        except ValueError:
            # Non-strict Native runtime probes use the documented default when
            # recovering from an invalid persisted value.
            port_identity = int(Ports.GAME_TCP)
        raw_proxy = candidate.get("proxy_url", "http://127.0.0.1:26002")
        try:
            proxy_identity: object = validate_proxy_origin(str(raw_proxy))
        except ValueError:
            proxy_identity = ("invalid", type(raw_proxy).__name__, repr(raw_proxy))
        return ("native", root_identity, port_identity, proxy_identity)

    def _settings_save_rejection(self, draft: dict) -> str | None:
        """Reject unsafe Native endpoint changes before Settings writes disk."""
        from .core.application_operations import update_active
        if getattr(self, "_save_migration_worker", None) is not None:
            return "Wait for the current save operation to finish before changing settings."
        if getattr(self, "_drone_recovery_request", None) is not None:
            return "Wait for the active operation to finish before recovering drone groups."
        if update_active(self):
            return "Wait for the launcher update to finish before saving settings."
        proposed = dict(self._cfg)
        proposed.update(draft)

        proposed_mode = proposed.get("client_settings_mode", "separate")
        settings_selection_changed = proposed_mode != self._cfg.get("client_settings_mode", "separate")
        if proposed_mode == "shared" and proposed.get("shared_settings_source", {}) != self._cfg.get("shared_settings_source", {}):
            settings_selection_changed = True
        if proposed_mode == "shared" and not settings_selection_changed:
            before = str(self._cfg.get("shared_settings_folder", "")).strip()
            after = str(proposed.get("shared_settings_folder", "")).strip()
            settings_selection_changed = os.path.normcase(str(Path(before).resolve())) != os.path.normcase(str(Path(after).resolve()))
        tracker = getattr(self, "_tracker", None)
        if settings_selection_changed and (
            getattr(tracker, "running_count", 0)
            or getattr(self, "_pending_client_launches", set())
            or getattr(self, "_client_launch_thread", None) is not None
        ):
            return "Close EVE clients before applying the selected shared character profile."

        if proposed.get("runtime_backend") == "native":
            try:
                validate_port(
                    proposed.get("game_port", int(Ports.GAME_TCP)),
                    label="EveJS game",
                )
                validate_proxy_origin(
                    str(proposed.get("proxy_url", "http://127.0.0.1:26002"))
                )
            except ValueError:
                return "The Native client endpoints are invalid. Nothing was saved."

        if self._cfg.get("runtime_backend") != "native":
            return None

        previous_identity = self._native_runtime_identity(self._cfg)
        proposed_identity = self._native_runtime_identity(proposed)
        if proposed_identity == previous_identity:
            return None

        root_or_backend_changed = (
            proposed.get("runtime_backend") != "native"
            or self._normalized_evejs_root(proposed)
            != self._normalized_evejs_root(self._cfg)
        )

        try:
            previous_port = validate_port(
                self._cfg.get("game_port", int(Ports.GAME_TCP)),
                label="EveJS game",
            )
        except ValueError:
            previous_port = int(Ports.GAME_TCP)

        game_active = self._server_process_alive() or is_server_running(
            port=previous_port
        )
        market_active = root_or_backend_changed and self._is_market_running()
        if game_active or market_active:
            if game_active and market_active:
                active_services = (
                    f"Game server on port {previous_port} and Market server"
                )
            elif game_active:
                active_services = f"Game server on port {previous_port}"
            else:
                active_services = "Market server"
            return (
                f"Stop the Native {active_services} before changing the selected "
                "EveJS root, game port, proxy URL, or runtime backend. Nothing "
                "was saved."
            )
        return None

    def _on_settings_saved(self, cfg: dict) -> None:
        """Refresh in-memory config and character grid after settings save."""
        previous_profile = self._cfg.get("active_installation_profile")
        previous_root = str(self._cfg.get("evejs_root", ""))
        previous_docker_target = self._docker_target_identity()

        previous_lifecycle_target = (
            *previous_docker_target,
            self._native_runtime_identity(self._cfg),
        )
        proposed_cfg = dict(self._cfg)
        proposed_cfg.update(cfg)
        proposed_docker_target = (
            proposed_cfg.get("runtime_backend"),
            proposed_cfg.get("docker_control_policy"),
            proposed_cfg.get("evejs_root"),
            proposed_cfg.get("docker_compose_file"),
            proposed_cfg.get("docker_project_name"),
        )
        proposed_lifecycle_target = (
            *proposed_docker_target,
            self._native_runtime_identity(proposed_cfg),
        )
        if (
            self._lifecycle_active()
            and proposed_lifecycle_target != previous_lifecycle_target
        ):
            QMessageBox.warning(
                self,
                "Settings Deferred",
                "Runtime target settings cannot be applied while a server lifecycle "
                "is in progress. Try Save again when it finishes.",
            )
            return
        previous_monitor = (
            self._cfg.get("runtime_backend"), self._cfg.get("docker_compose_file"),
            self._cfg.get("docker_project_name"), previous_root,
            (
                None
                if self._docker_mode()
                else self._native_game_port()
            ),
        )
        self._cfg.update(cfg)
        docker_target_changed = (
            self._docker_target_identity() != previous_docker_target
        )
        if docker_target_changed:
            # Runtime evidence belongs to one exact backend/root/Compose target.
            # Clear it synchronously; the replacement monitor may never produce
            # an observation when Docker or the new target is unavailable.
            self._publish_mod_runtime_snapshot(None)
        if (
            docker_target_changed
            and getattr(self, "_docker_character_token", None) is not None
        ):
            self._abort_docker_character_creation(
                "Docker runtime settings changed while character creation was "
                "finishing. Verify the selected target before trying again."
            )
        audio_controller = getattr(self, "_audio_controller", None)
        apply_audio_settings = getattr(audio_controller, "apply_settings", None)
        if callable(apply_audio_settings):
            apply_audio_settings(self._cfg)
        self._settings_generation = getattr(self, "_settings_generation", 0) + 1
        current_root = str(self._cfg.get("evejs_root", ""))
        current_monitor = (
            self._cfg.get("runtime_backend"), self._cfg.get("docker_compose_file"),
            self._cfg.get("docker_project_name"), current_root,
            (
                None
                if self._docker_mode()
                else self._native_game_port()
            ),
        )
        if (current_monitor != previous_monitor
                or previous_profile != self._cfg.get("active_installation_profile")):
            # A terminal error belongs to the old installation. Never drop a
            # live process handle or an in-progress operation on a target change.
            if previous_monitor[0] != "docker_compose":
                for role in ("server", "market"):
                    proc = getattr(self, f"_{role}_proc", None)
                    if (getattr(self, f"_{role}_intent", None) is None
                            and (proc is None or proc.poll() is not None)):
                        setattr(self, f"_{role}_proc", None)
                        setattr(self, f"_{role}_error", None)
            self._cancel_launch_queue()
            if hasattr(self, "_account_thread"):
                self._cancel_data_loads()
            self._data_selection = None
            self._clear_data_load_error()
            self._accounts = []
            self._group_target_identity = None
            self._group_storage_identity = None
            self._group_state = TargetGroupState()
            portrait_invalidate = getattr(
                getattr(self, "_characters_page", None),
                "invalidate_portrait_target",
                None,
            )
            if callable(portrait_invalidate):
                portrait_invalidate()
            # Revoke the old view before returning to the event loop. The next
            # account read is asynchronous and may never produce a roster.
            self._last_roster_token = None
            self._character_order = ()
            self._character_order_writable = False
            self._refresh_character_views()
            self._close_console_for_target_change()
            self._monitor_generation = getattr(self, "_monitor_generation", 0) + 1
            self._service_monitor_restart_pending = True
            if self._docker_mode():
                snapshot = self._docker_unknown_snapshot()
                self._runtime_snapshot = snapshot
                self._apply_runtime_snapshot(snapshot)
            elif hasattr(self, "_runtime_snapshot"):
                self._publish_cached_runtime()
            if self._stop_service_monitor():
                self._service_monitor_restart_pending = False
                if not self._close_in_progress:
                    self._schedule_service_monitor_start()
        if current_root != previous_root:
            clear_solar_system_name_cache()
            PortraitCache.clear()
            runtime_page_context = getattr(self, "_runtime_page_context", None)
            if runtime_page_context is None or runtime_page_context[0] != current_root:
                snapshot = getattr(self, "_runtime_snapshot", None)
                if isinstance(snapshot, RuntimeSnapshot):
                    self._sync_runtime_pages(snapshot)
                else:
                    self._set_runtime_page_roots(current_root)
        if self._docker_mode() and current_monitor == previous_monitor:
            self._publish_cached_runtime()
        self._apply_runtime_settings()
        self._apply_update_settings()
        self._home_page.set_server_mode(self._effective_server_mode_label())
        self._refresh_characters()

    def _on_manual_update_check(self) -> None:
        return update_coordination._on_manual_update_check(self)

    def _on_check_failed_from_settings(self, error: str) -> None:
        return update_coordination._on_check_failed_from_settings(self, error)

    # ── Resize / close lifecycle ──────────────────────────────────────

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._schedule_service_monitor_start()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._console_panel.isVisible() and hasattr(self._console_panel, "_reposition"):
            self._console_panel._reposition()
        caption = getattr(self, "_shipboard_caption", None)
        if caption is not None and caption.isVisible():
            caption.reposition()

    def _resume_requested_close(self) -> None:
        # Worker failures can withdraw a close request before Qt dispatches
        # this callback, including while a modal error message is visible.
        if getattr(self, "_close_in_progress", False):
            self.close()

    def _complete_deferred_close(self) -> None:
        """Request the final close only after its lifecycle worker is released."""
        if getattr(self, "_close_after_lifecycle", False):
            QTimer.singleShot(0, self._resume_requested_close)

    def _wait_for_client_exit(self, event) -> bool:
        """Keep ownership during close until requested client exits are observed."""
        deadline = getattr(self, "_close_clients_deadline", None)
        if deadline is None:
            return False
        self._tracker.prune_dead()
        if self._tracker.running_count == 0:
            self._close_clients_deadline = None
            return False
        event.ignore()
        if time.monotonic() < deadline:
            QTimer.singleShot(250, self._resume_requested_close)
        else:
            self._close_clients_deadline = None
            self._close_in_progress = False
            QMessageBox.warning(
                self, "Clients Still Running",
                "Some EVE clients did not exit. They remain tracked. Close them and try again.",
            )
        return True

    def _cancel_background_views_for_close(self):
        if hasattr(self, "_account_thread"):
            self._cancel_data_loads()
        portraits = getattr(getattr(self, "_characters_page", None), "cancel_portrait_loads", None)
        if callable(portraits):
            portraits(invalidate=True)

    def closeEvent(self, event) -> None:  # noqa: N802
        tray = self.__dict__.get("_tray_controller")
        if tray is not None and tray.intercept_close(event):
            return
        close_launcher = getattr(self, "_close_launcher", None)
        if close_launcher is None:
            MainWindow._close_launcher(self, event)
        else:
            close_launcher(event)
        if tray is not None:
            tray.close_finished(event)

    def _close_launcher(self, event) -> None:
        """The existing guarded real shutdown, independent of X-to-tray."""
        if getattr(self, "_evejs_update_dialog", None) is not None:
            event.ignore()
            return
        if getattr(self, "_character_rename_thread", None) is not None:
            event.ignore()
            return
        if getattr(self, "_drone_recovery_request", None) is not None:
            event.ignore()
            return
        if self._wait_for_client_exit(event):
            return
        if getattr(self, "_mod_operation_request", None) is not None:
            self._close_in_progress = True
            self._cancel_background_views_for_close()
            self._shutdown_audio_for_close()
            event.ignore()
            return
        mod_coordinator = getattr(self, "_mod_coordinator", None)
        if mod_coordinator is not None and not mod_coordinator.close_settings():
            self._close_in_progress = False
            event.ignore()
            return
        settings_page = getattr(self, "_settings_page", None)
        stack = getattr(self, "_stack", None)
        if (
            settings_page is not None
            and stack is not None
            and stack.currentIndex() == int(Page.SETTINGS)
            and settings_page.is_dirty()
        ):
            if getattr(self, "_pending_settings_intent", None) is not None:
                event.ignore()
                return
            answer = self._ask_unsaved_settings()
            if answer == QMessageBox.StandardButton.Cancel:
                event.ignore()
                return
            if answer == QMessageBox.StandardButton.Save:
                self._pending_settings_intent = ("close", None)
                event.ignore()
                settings_page.save_settings()
                return
            if answer == QMessageBox.StandardButton.Discard:
                settings_page.discard_changes()
            else:
                event.ignore()
                return
        launch_queue = getattr(self, "_launch_queue", None)
        if launch_queue is not None:
            self._close_in_progress = True
            self._cancel_launch_queue()
        if getattr(self, "_client_launch_thread", None) is not None:
            self._close_in_progress = True
            self._shutdown_audio_for_close()
            event.ignore()
            return
        if (
            getattr(self, "_character_creation_thread", None) is not None
            or getattr(self, "_linux_maintenance_dialog", None) is not None
            or getattr(self, "_character_creation_request", None) is not None
            or getattr(self, "_character_deletion_thread", None) is not None
            or getattr(self, "_character_deletion_request", None) is not None
            or getattr(self, "_overview_patch_thread", None) is not None
        ):
            self._close_in_progress = True
            self._shutdown_audio_for_close()
            event.ignore()
            return
        if getattr(self, "_docker_preflight_thread", None) is not None:
            self._close_in_progress = True
            self._shutdown_audio_for_close()
            event.ignore()
            return
        from .core.application_operations import update_active
        if update_active(self):
            event.ignore()
            return
        if getattr(self, "_docker_log_thread", None) is not None:
            self._close_in_progress = True
            self._shutdown_audio_for_close()
            self._stop_docker_log_stream()
            event.ignore()
            return
        running = self._tracker.running_count
        if running > 0:
            reply = QMessageBox.question(
                self,
                "Clients Running",
                f"{running} client(s) still running.\nKill them and exit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._tracker.kill_all()
                self._close_in_progress = True
                self._close_clients_deadline = time.monotonic() + 10.0
                if self._wait_for_client_exit(event):
                    return
            else:
                self._close_in_progress = False
                event.ignore()
                return
        if hasattr(self, "_account_thread"):
            self._cancel_background_views_for_close()
            if self._background_data_active():
                self._close_in_progress = True
                event.ignore()
                return
        # Client handling must precede the Docker policy branch: after a
        # confirmed Kill+Exit, managed stop-on-exit is re-evaluated below.
        if self._docker_mode():
            self._close_in_progress = True
            # Connect-only is observational; it never constructs a lifecycle
            # worker. Managed policy may deliberately leave Compose running.
            managed_stop = self._docker_managed() and not bool(
                self._cfg.get("docker_keep_running_on_exit", True)
            )
            if self._lifecycle_active():
                self._docker_close_pending = managed_stop
                if getattr(self, "_startup_started_ns", None) is not None:
                    self._cancel_service_startup()
                event.ignore()
                return
            if managed_stop and not self._docker_close_stop_started:
                self._docker_close_pending = True
                self._docker_close_stop_started = True
                self._docker_close_stop_succeeded = False
                binding = self.__dict__.pop("_docker_cancel_close_binding", None)
                if binding is None:
                    stopping = self._begin_docker_lifecycle(DockerLifecycleAction.STOP_ALL)
                else:
                    target, epochs = binding
                    action = self._cancel_stop_action(epochs)
                    stopping = (
                        action is not None
                        and self._current_observed_docker_target_identity() == target
                        and self._begin_docker_lifecycle(
                            action, expected_target_identity=target, expected_stop_runtimes=epochs,
                        )
                    )
                if stopping:
                    event.ignore()
                    return
                self._docker_close_pending = False
                self._docker_close_stop_started = False
                self._close_in_progress = False
                event.ignore()
                return
            if managed_stop and not self._docker_close_stop_succeeded:
                event.ignore()
                return
            if not self._stop_service_monitor():
                event.ignore()
                return
            if self._has_running_update_checker():
                event.ignore()
                return
            self._shutdown_audio_for_close()
            self._release_mod_lifecycle_lease()
            event.accept()
            return
        if getattr(self, "_close_after_lifecycle", False):
            self._close_in_progress = True
            if self._lifecycle_active():
                event.ignore()
                return
            if not self._stop_service_monitor():
                event.ignore()
                return
            if self._has_running_update_checker():
                event.ignore()
                return
            self._shutdown_audio_for_close()
            self._release_mod_lifecycle_lease()
            event.accept()
            return

        if self._lifecycle_active():
            if isinstance(getattr(self, "_lifecycle_worker", None), ServiceStartWorker):
                self._close_in_progress = True
                self._close_after_lifecycle = True
                self._cancel_service_startup()
            log.info("Ignored close while a lifecycle operation is still active")
            event.ignore()
            return

        owns_game = self._server_process_alive()
        owns_market = (
            self._market_proc is not None and self._market_proc.poll() is None
        )
        if owns_game or owns_market or (getattr(self._market_proc, "linux_lu_market", False) is True or isinstance(getattr(self._market_proc, "stock_market_image", None), Path)):
            self._close_in_progress = True
            self._close_after_lifecycle = True
            if self._run_stop_sequence(
                stop_game=True,
                stop_market=True,
                on_complete=self._complete_deferred_close,
            ):
                event.ignore()
                return
            self._close_after_lifecycle = False
            self._close_in_progress = False
            event.ignore()
            return

        self._close_in_progress = True
        if not self._stop_service_monitor():
            event.ignore()
            return
        if self._has_running_update_checker():
            event.ignore()
            return
        self._shutdown_audio_for_close()
        self._release_mod_lifecycle_lease()
        event.accept()

    def _shutdown_audio_for_close(self) -> None:
        """Stop optional playback without delaying or initializing backends."""
        audio_controller = getattr(self, "_audio_controller", None)
        if audio_controller is not None:
            audio_controller.shutdown()
