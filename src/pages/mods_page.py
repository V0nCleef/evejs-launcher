"""Deep Signal presentation for installed EveJS mods.

The page presents legacy ``loader.js`` preloads, reviewed manifest-declared
source integrations, and automatic client packages. Filesystem mutation stays
outside the widgets; controls only request supported explicit state changes.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from PyQt6.QtCore import QUrl, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QShowEvent
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QStyle,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src import config
from src.constants import SPACING
from src.i18n import translate_ui_phrase
from src.core.dlss5 import discover_dlss5_client_mod
from src.core.mod_activation_state import (
    ModActivationProjection,
    ModActivationStateError,
    ModActivationStatus,
    project_mod_activation,
    read_mod_activation_state,
)
from src.core.mod_manager import (
    ActivationKind,
    Mod,
    active_loader_names,
    legacy_mods_directory,
    request_mod_activation,
    scan_mods,
)
from src.core.mod_management import (
    ManagedModRegistration,
    ModManagementError,
    ModNotManagedError,
    managed_mod_registry_path,
    read_managed_mod_registration,
)
from src.core.mod_runtime_state import ModRuntimeSnapshot
from src.core.mod_runtime_state import mod_state_key
from src.core.mod_inventory import ModInventory, folder_key, load_mod_inventory
from src.core.mod_client_delivery import LEGACY_GUIDE_URL, reported_delivery
from src.core.service_status import DockerControlPolicy, RuntimeBackend
from src.widgets.page_header import PageHeader
from src.widgets.flow_layout import FlowLayout
from src.widgets.localized_dialogs import LocalizedMessageBox as QMessageBox
from src.widgets.toggle_switch import ToggleSwitch
from src.pages.startup_scripts_panel import StartupScriptsPanel
from src.widgets.update_button import UpdateButton
from src.widgets.ui_translation import (
    mark_translatable,
    register_translatable_widget_tree,
    set_translatable_accessible_description,
    set_translatable_accessible_name,
    set_translatable_text,
    set_translatable_text_template,
    set_translatable_tooltip,
    set_translatable_tooltip_template,
)


MOD_AUTHORING_GUIDE_URL = "docs/how-to-make-a-mod/00-start-here.md"


class ModFolderError(RuntimeError):
    """A configured Mods-folder path is missing, unsafe, or unusable."""


def _localized_mod_folder_detail(exc: BaseException) -> str:
    """Translate launcher-owned framing while preserving inserted diagnostics."""

    detail = str(exc) or type(exc).__name__
    return translate_ui_phrase(
        detail,
        allow_templates=True,
        template_min_literal=8,
    )


def _path_entry_exists(path: Path) -> bool:
    """Return whether *path* exists, including a broken link or junction."""

    return os.path.lexists(str(path))


def _validated_mod_folder(
    evejs_root: str,
    *,
    require_existing: bool = False,
) -> tuple[Path, Path, bool]:
    """Resolve the canonical ``<EveJS>/mods`` path without escaping its root.

    The return value is ``(resolved_root, folder, exists)``. Missing folders
    are reported without creating anything so that filesystem mutation only
    happens after the user presses the explicit Create button.
    """

    raw_root = str(evejs_root or "")
    if not raw_root.strip():
        raise ModFolderError("No EveJS root is configured.")

    selected_root = Path(raw_root).expanduser()
    if not selected_root.is_absolute():
        raise ModFolderError(
            f"The configured EveJS root is not an absolute path: {raw_root}"
        )
    try:
        resolved_root = selected_root.resolve(strict=True)
    except OSError as exc:
        raise ModFolderError(
            f"The configured EveJS root could not be resolved: {raw_root}. {exc}"
        ) from exc
    if not resolved_root.is_dir():
        raise ModFolderError(
            f"The configured EveJS root is not a folder: {raw_root}"
        )

    folder = legacy_mods_directory(resolved_root)
    if not _path_entry_exists(folder):
        if require_existing:
            raise ModFolderError(f"The Mods folder does not exist: {folder}")
        return resolved_root, folder, False
    if not folder.is_dir():
        raise ModFolderError(
            f"The Mods path exists but is not a folder: {folder}"
        )

    try:
        resolved_folder = folder.resolve(strict=True)
    except OSError as exc:
        raise ModFolderError(
            f"The Mods folder could not be resolved: {folder}. {exc}"
        ) from exc
    if resolved_root not in resolved_folder.parents:
        raise ModFolderError(
            "The Mods folder resolves outside the configured EveJS root: "
            f"{folder} -> {resolved_folder}"
        )
    return resolved_root, resolved_folder, True


def _client_package_projection(mod: Mod) -> ModActivationProjection:
    """Build the non-server UI projection for one automatic client package."""

    return ModActivationProjection(
        status=(
            ModActivationStatus.VERIFIED
            if mod.valid
            else ModActivationStatus.STALE_CONTRACT
        ),
        configured=bool(mod.valid and mod.active),
        effective=bool(mod.valid and mod.active) if mod.valid else None,
        desired=bool(mod.valid and mod.active),
        intent_phase=None,
        error_code=None,
        reason_code="automatic-client-package",
    )


class ModRow(QFrame):
    """One keyboard-accessible installed-mod instrument."""

    state_changed = pyqtSignal()
    remove_requested = pyqtSignal(object)
    configure_requested = pyqtSignal(object)
    activation_requested = pyqtSignal(object, bool)
    move_requested = pyqtSignal(object, int)
    helper_requested = pyqtSignal(object, str)
    update_requested = pyqtSignal(object)

    def __init__(
        self,
        mod: Mod,
        *,
        projection: ModActivationProjection,
        projection_resolver: Callable[[Mod], ModActivationProjection],
        can_toggle: bool = True,
        disabled_reason: str = "",
        disabled_state: str = "READ ONLY",
        management: ManagedModRegistration | None = None,
        management_error: str = "",
        can_remove: bool = False,
        local_removable: bool = False,
        delegated_activation: bool = False,
        can_move_up: bool = False,
        can_move_down: bool = False,
        cleanup: dict | None = None,
        client_script_delivery: str | None = None,
        copied_registry_root: str | None = None,
        ownership_error: str = "",
        preload_review=None,
        preload_docker: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.mod = mod
        self._can_toggle = can_toggle
        self._disabled_reason = disabled_reason
        self._disabled_state = disabled_state
        self._projection = projection
        self._projection_resolver = projection_resolver
        self._management = management
        self._management_error = management_error
        self._can_remove = can_remove
        self._local_removable = local_removable
        self._delegated_activation = delegated_activation
        self._cleanup = cleanup
        self._client_script_delivery = client_script_delivery
        self._copied_registry_root = copied_registry_root
        self._ownership_error = ownership_error
        self._can_show_repair = management is None and bool(management_error)
        self._operation_error = ""
        self._lifecycle_busy = False
        is_loader = mod.activation_kind is ActivationKind.LOADER_RENAME
        is_client_package = mod.activation_kind is ActivationKind.CLIENT_PACKAGE
        self.setObjectName(f"modRow-{mod.name.casefold().replace(' ', '-')}")
        self.setProperty("class", "modInstrument")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(64)
        set_translatable_accessible_name(
            self,
            f"Mod {mod.name}",
            allow_templates=True,
        )
        set_translatable_accessible_description(
            self,
            disabled_reason
            or (
                "Toggle this JavaScript preload mod. The configured state "
                "takes effect after the server restarts."
                if is_loader
                else (
                    "This client package is detected automatically and verified "
                    "before every client launch."
                    if is_client_package
                    else "Toggle this source-integrated mod through its declared "
                    "configuration. The configured state takes effect after the "
                    "Game server restarts."
                )
            )
        )

        # A reviewed mod's warning must never compete with translated
        # action labels for horizontal space. Keep the same widget owners
        # and tab order, using the scroll area for the extra height.
        if preload_review:
            body = QVBoxLayout(self)
            body.setContentsMargins(14, 10, 14, 10)
            body.setSpacing(6)
            layout = QHBoxLayout()
            body.addLayout(layout)
        else:
            layout = QHBoxLayout(self)
            layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(SPACING["md"])

        self.kind_badge = QLabel(
            "JS" if is_loader else ("GPU" if is_client_package else "CFG"), self
        )
        self.kind_badge.setProperty("class", "modIconPlate")
        self.kind_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.kind_badge.setFixedSize(40, 40)
        self.kind_badge.setToolTip(
            "PRELOAD MOD"
            if is_loader
            else (
                "AUTOMATIC CLIENT MOD"
                if is_client_package
                else "SOURCE-INTEGRATED MOD"
            )
        )
        self.kind_badge.setAccessibleName(self.kind_badge.toolTip())
        self.kind_badge.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )
        layout.addWidget(self.kind_badge)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)

        self.name_label = QLabel(mod.name, self)
        self.name_label.setProperty("i18nIgnore", True)
        self.name_label.setProperty("class", "modName")
        self.name_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        text_col.addWidget(self.name_label)

        # Keep normal presentation privacy-safe while retaining the absolute
        # path for local troubleshooting in the tooltip.
        if is_loader:
            folder_name = mod.path.name or mod.name
            display_path = f"mods / {folder_name} / loader.js"
            troubleshooting_path = mod.path
        elif is_client_package or mod.activation_kind is ActivationKind.PACKAGE:
            folder_name = mod.path.name or mod.name
            manifest_path = mod.manifest_path
            manifest_name = (
                manifest_path.name
                if manifest_path is not None
                else "evejs-launcher.client-mod.json"
            )
            troubleshooting_path = manifest_path or mod.path
            try:
                relative_path = troubleshooting_path.relative_to(mod.evejs_root)
            except (TypeError, ValueError):
                display_path = f"{folder_name} / {manifest_name}"
            else:
                display_path = " / ".join(relative_path.parts)
        else:
            config_path = mod.config_path
            config_name = config_path.name if config_path else "configuration.json"
            config_key = mod.config_key or "enabled"
            display_path = f"config / mods / {config_name} → {config_key}"
            troubleshooting_path = config_path or mod.manifest_path or mod.path
        # Package folders stay stable across updates because settings ownership
        # depends on their identity. Show the declared version, not a stale
        # version embedded in an installation folder such as AutoMining-1.0.0.
        self.path_label = QLabel(f"v{mod.version}" if mod.version else display_path, self)
        self.path_label.setProperty("i18nIgnore", True)
        self.path_label.setProperty("class", "modPath")
        self.path_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        self.path_label.setToolTip(
            f"{display_path}\n{troubleshooting_path}"
            if mod.version else str(troubleshooting_path)
        )
        text_col.addWidget(self.path_label)
        self._preload_review = preload_review
        self._preload_docker = preload_docker
        if preload_review:
            notice = QLabel(self)
            notice.setObjectName("preloadReview")
            notice.setTextFormat(Qt.TextFormat.PlainText)
            notice.setProperty("class", "modDeliveryNotice")
            notice.setWordWrap(True)
            notice.setMinimumWidth(1)
            notice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._preload_notice = notice
            notice.setProperty("i18nIgnore", True)
            self.retranslate_preload()
            body.addWidget(notice)

        # Visibility is set before nested layouts are attached. Give every row
        # control its owner immediately so it can never become a desktop window.
        self.delivery_notice = QLabel("Legacy client script patch — still supported", self)
        self.delivery_notice.setTextFormat(Qt.TextFormat.PlainText)
        self.delivery_notice.setProperty("class", "modDeliveryNotice")
        self.delivery_notice.setWordWrap(True)
        set_translatable_tooltip(self.delivery_notice,
            "This mod last reported directly modifying client scripts for this client and backend. "
            "It remains supported, but authors should migrate to login-handshake delivery where possible.")
        self.delivery_notice.setVisible(mod.active and client_script_delivery == "client-script-patch")
        text_col.addWidget(self.delivery_notice)
        self.delivery_help = QPushButton("What does this mean?", self)
        self.delivery_help.setProperty("class", "modDeliveryHelp")
        self.delivery_help.setCursor(Qt.CursorShape.PointingHandCursor)
        set_translatable_tooltip(self.delivery_help,
            "Open the explanation and migration steps in How to make a mod on GitHub.")
        self.delivery_help.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(LEGACY_GUIDE_URL)))
        text_col.addWidget(self.delivery_help, alignment=Qt.AlignmentFlag.AlignLeft)

        layout.addLayout(text_col, stretch=1)

        self.state_label = QLabel(self)
        self.state_label.setProperty("class", "modState")
        self.state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state_label.setMinimumWidth(124)
        mark_translatable(self.state_label)
        layout.addWidget(self.state_label)
        if preload_review:
            layout = QHBoxLayout()
            layout.setSpacing(8)
            layout.addStretch(1)
            body.addLayout(layout)

        self.remove_btn = QPushButton(self)
        self.remove_btn.setProperty("class", "modManagementAction")
        self.remove_btn.setFixedSize(94, 32)
        set_translatable_accessible_name(
            self.remove_btn,
            f"Remove {mod.name}",
            allow_templates=True,
        )
        if is_client_package and mod.id == "evejs-dlss5":
            self.remove_btn.setProperty("managementRole", "remove")
            self.remove_btn.setText("UNINSTALL")
            set_translatable_accessible_name(self.remove_btn, "Uninstall EveJS DLSS5")
            uninstall_reason = (
                "Restore the original client files and archive this DLSS5 package. "
                "Backups and saved game data are kept. Close all clients first."
                if can_remove else
                "DLSS5 uninstall requires a valid, trusted package and the Native backend."
            )
            set_translatable_accessible_description(self.remove_btn, uninstall_reason)
            set_translatable_tooltip(self.remove_btn, uninstall_reason)
        elif self._ownership_error:
            self.remove_btn.setProperty("managementRole", "ownership")
            self.remove_btn.setText("OWNERSHIP")
            set_translatable_accessible_description(self.remove_btn, self._ownership_error)
            set_translatable_tooltip(self.remove_btn, self._ownership_error)
        elif management is not None:
            self.remove_btn.setProperty("managementRole", "remove")
            self.remove_btn.setText("REMOVE")
            set_translatable_accessible_description(
                self.remove_btn,
                "Remove this mod through its verified launcher-compatible installer."
            )
            set_translatable_tooltip(
                self.remove_btn,
                "Remove this mod from EveJS. Saved data handling is chosen next."
                if can_remove
                else management_error
            )
        elif local_removable:
            self.remove_btn.setProperty("managementRole", "remove")
            self.remove_btn.setText("REMOVE")
            set_translatable_tooltip(self.remove_btn, "Move this mod to recovery storage. You can undo removal.")
        elif management_error:
            self.remove_btn.setProperty("managementRole", "repair")
            self.remove_btn.setText("REPAIR")
            set_translatable_accessible_name(
                self.remove_btn,
                f"Explain removal repair for {mod.name}",
                allow_templates=True,
            )
            set_translatable_accessible_description(
                self.remove_btn,
                management_error,
            )
            set_translatable_tooltip(self.remove_btn, management_error)
        else:
            self.remove_btn.setProperty("managementRole", "external")
            self.remove_btn.setText("EXTERNAL")
            if self._copied_registry_root:
                unmanaged_reason = (
                    "This EveJS folder has a copied launcher mod registry from "
                    f"{self._copied_registry_root}. Use Register mods here to "
                    "restore launcher ownership for recorded mods. If this mod "
                    "has no launcher record, no verified removal provider is available."
                )
            else:
                unmanaged_reason = (
                    "No verified launcher removal provider is available for this mod."
                )
            set_translatable_accessible_description(
                self.remove_btn,
                unmanaged_reason,
            )
            set_translatable_tooltip(self.remove_btn, unmanaged_reason)
        mark_translatable(self.remove_btn)
        self.remove_btn.setEnabled(can_remove or self._can_show_repair)
        self._sync_remove_cursor()
        self.remove_btn.clicked.connect(self._on_remove_clicked)
        layout.addWidget(self.remove_btn)

        self.configure_btn = QPushButton("Configure", self)
        self.configure_btn.setProperty("class", "signalSecondary")
        self.configure_btn.setVisible(bool(getattr(mod, "settings_schema", None)))
        self.configure_btn.clicked.connect(lambda: self.configure_requested.emit(self.mod))
        mark_translatable(self.configure_btn)
        layout.addWidget(self.configure_btn)

        self.update_btn = UpdateButton(self)
        self.update_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.update_btn.clicked.connect(lambda: self.update_requested.emit(self.mod))
        mark_translatable(self.update_btn)
        layout.addWidget(self.update_btn)

        self.update_status = QLabel(self)
        self.update_status.setTextFormat(Qt.TextFormat.PlainText)
        self.update_status.hide()
        layout.addWidget(self.update_status)

        self.helper_btn = QPushButton("Actions", self)
        self.helper_btn.setProperty("class", "signalSecondary")
        api = mod.api_descriptor.launcher_api if mod.api_descriptor else None
        capabilities = api.capabilities if api else ()
        menu = QMenu(self.helper_btn)
        for action, label in (("install", "Install / Update"), ("verify", "Verify"), ("recover", "Recover")):
            if action in capabilities:
                entry = menu.addAction(translate_ui_phrase(label))
                entry.triggered.connect(lambda _checked=False, action=action: self.helper_requested.emit(self.mod, action))
        self.helper_btn.setMenu(menu)
        self.helper_btn.setVisible(not menu.isEmpty())
        mark_translatable(self.helper_btn)
        layout.addWidget(self.helper_btn)

        self.move_up_btn = QPushButton(self)
        self.move_down_btn = QPushButton(self)
        self.move_up_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowUp))
        self.move_down_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowDown))
        for button, amount, label in ((self.move_up_btn, -1, "Move mod earlier"), (self.move_down_btn, 1, "Move mod later")):
            button.setProperty("class", "signalSecondary")
            button.setFixedWidth(28)
            set_translatable_tooltip(button, label)
            set_translatable_accessible_name(button, label)
            available = can_move_up if amount < 0 else can_move_down
            button.setVisible(mod.valid and is_loader and delegated_activation and available)
            button.clicked.connect(lambda _checked=False, amount=amount: self.move_requested.emit(self.mod, amount))
            layout.addWidget(button)

        self.toggle = ToggleSwitch(self)
        self.toggle.setChecked(mod.active)
        self.toggle.setEnabled(can_toggle)
        set_translatable_tooltip(
            self.toggle,
            disabled_reason if not can_toggle else "",
        )
        set_translatable_accessible_name(
            self.toggle,
            f"Enable {mod.name}",
            allow_templates=True,
        )
        set_translatable_accessible_description(
            self.toggle,
            disabled_reason
            or (
                "Set the reviewed loader mod to the selected state."
                if is_loader
                else (
                    "Automatic client packages have no opt-in toggle."
                    if is_client_package
                    else "Set the source-integrated mod's declared enabled flag "
                    "to the selected state."
                )
            )
        )
        self.toggle.toggled.connect(self._on_toggled)
        layout.addWidget(self.toggle)
        self._update_state_presentation()
        register_translatable_widget_tree(self)

    def retranslate_preload(self):
        if self._preload_review:
            text = self._preload_review.describe(self._preload_docker)
            self._preload_notice.setText(text)
            self._preload_notice.setToolTip(text)
            self._preload_notice.setAccessibleName(text)

    def _update_state_presentation(self) -> None:
        self.delivery_notice.setVisible(self.mod.valid and self.mod.active
                                        and self._client_script_delivery == "client-script-patch")
        self.delivery_help.setVisible(not self.delivery_notice.isHidden())
        if not self.mod.valid:
            text, state = "INVALID", "error"
        elif self._operation_error:
            text, state = "VERIFICATION FAILED", "error"
        elif self._cleanup and self._cleanup.get("ready") is False:
            text, state = "CLEANUP PENDING", "pending"
            self.setToolTip(str(self._cleanup.get("message", "")))
        elif self._lifecycle_busy and self._can_toggle:
            text, state = "SERVER BUSY", "readonly"
        elif self.mod.api_descriptor is not None and self.mod.activation_kind in {ActivationKind.CLIENT_PACKAGE, ActivationKind.PACKAGE}:
            text, state = ("CONFIGURED ON", "enabled") if self.mod.active else ("CONFIGURED OFF", "disabled")
        elif not self._can_toggle:
            text, state = self._disabled_state, "readonly"
        else:
            status = self._projection.status
            if status is ModActivationStatus.VERIFIED:
                if self._projection.effective:
                    text, state = "ENABLED · VERIFIED", "enabled"
                else:
                    text, state = "DISABLED · VERIFIED", "disabled"
            elif status is ModActivationStatus.RESTART_REQUIRED:
                text, state = "RESTART REQUIRED", "pending"
            elif status is ModActivationStatus.RUNTIME_UNVERIFIED:
                text, state = "RUNTIME UNVERIFIED", "readonly"
            elif status is ModActivationStatus.VERIFICATION_FAILED:
                text, state = "VERIFICATION FAILED", "error"
            else:
                text, state = "CONTRACT CHANGED", "error"
        set_translatable_text(self.state_label, text)
        self.state_label.setProperty("state", state)
        self.setProperty("state", state)
        for widget in (self, self.state_label):
            style = widget.style()
            style.unpolish(widget)
            style.polish(widget)
            widget.update()

    def _on_toggled(self, checked: bool) -> None:
        if not self._can_toggle or self._lifecycle_busy:
            if self.toggle.isChecked() != self.mod.active:
                self.toggle.blockSignals(True)
                self.toggle.setChecked(self.mod.active)
                self.toggle.blockSignals(False)
            return
        if self._delegated_activation:
            self.toggle.blockSignals(True)
            self.toggle.setChecked(self.mod.active)
            self.toggle.blockSignals(False)
            self.activation_requested.emit(self.mod, bool(checked))
            return
        try:
            # Pass the control's explicit desired value.  Inverting the model
            # here would race a refresh or external config edit and could apply
            # the exact opposite of what the user selected.  Delightful.
            new_state = request_mod_activation(self.mod, bool(checked))
            self.mod.active = new_state
            # Guard against desync if the filesystem operation changed state
            # differently from the optimistic control value.
            if self.toggle.isChecked() != new_state:
                self.toggle.blockSignals(True)
                self.toggle.setChecked(new_state)
                self.toggle.blockSignals(False)
            self._operation_error = ""
            self.setToolTip("")
            self.toggle.setToolTip("")
            self._projection = self._projection_resolver(self.mod)
            self._update_state_presentation()
            self.state_changed.emit()
        except Exception as exc:  # filesystem and validation errors
            self.toggle.blockSignals(True)
            self.toggle.setChecked(self.mod.active)
            self.toggle.blockSignals(False)
            self._operation_error = str(exc) or "Unknown mod activation error."
            try:
                self._projection = self._projection_resolver(self.mod)
            except Exception:
                pass
            failure_message = (
                f"Failed to change this mod's state: {self._operation_error}"
            )
            set_translatable_tooltip_template(self, failure_message)
            set_translatable_tooltip_template(self.toggle, failure_message)
            self._update_state_presentation()
            self.state_changed.emit()

    def _on_remove_clicked(self) -> None:
        if self._lifecycle_busy:
            return
        if self._local_removable and self._can_remove:
            self.remove_requested.emit(self.mod)
            return
        if self.mod.activation_kind is ActivationKind.CLIENT_PACKAGE:
            if self._can_remove and self.mod.id == "evejs-dlss5":
                self.remove_requested.emit(self.mod)
            return
        if self._management is None:
            if self._can_show_repair:
                QMessageBox.warning(
                    self,
                    "Mod Removal Needs Repair",
                    self._management_error + "\n\nNothing was changed.",
                )
            return
        if (
            not self._can_remove
        ):
            return
        self.remove_requested.emit(self.mod)

    def set_lifecycle_busy(self, busy: bool) -> None:
        """Temporarily lock mutation without changing backend capability."""
        self._lifecycle_busy = bool(busy or self._ownership_error)
        self.configure_btn.setEnabled(not self._lifecycle_busy)
        self.helper_btn.setEnabled(not self._lifecycle_busy and self._can_toggle)
        self.update_btn.setEnabled(not self._lifecycle_busy and self._can_toggle)
        self.move_up_btn.setEnabled(not self._lifecycle_busy and self._can_toggle)
        self.move_down_btn.setEnabled(not self._lifecycle_busy and self._can_toggle)
        self.toggle.setEnabled(self._can_toggle and not self._lifecycle_busy)
        self.remove_btn.setEnabled(
            (self._can_remove or self._can_show_repair)
            and not self._lifecycle_busy
        )
        self._sync_remove_cursor()
        if self._lifecycle_busy and self._can_toggle:
            reason = "A Game server lifecycle operation is currently running."
        else:
            reason = self._disabled_reason if not self._can_toggle else ""
        set_translatable_tooltip(self.toggle, reason)
        self._update_state_presentation()

    def show_update_offer(self, version: str, *, blocked_reason: str = "") -> None:
        self.update_status.setVisible(bool(version and blocked_reason))
        if version and blocked_reason:
            set_translatable_text_template(self.update_status, f"Available version {version}")
            set_translatable_tooltip(self.update_status, blocked_reason)
        if version and not blocked_reason:
            self.update_btn.set_update_available(version)
        else:
            self.update_btn.set_up_to_date()

    def _sync_remove_cursor(self) -> None:
        cursor = (
            Qt.CursorShape.PointingHandCursor
            if self.remove_btn.isEnabled()
            else Qt.CursorShape.ArrowCursor
        )
        self.remove_btn.setCursor(cursor)


class ModsPage(QWidget):
    """Scan, present and configure mods, then request their restart scope."""

    apply_restart_clicked = pyqtSignal()
    remove_mod_requested = pyqtSignal(object)
    configure_mod_requested = pyqtSignal(object)
    import_requested = pyqtSignal(str)
    update_mod_requested = pyqtSignal(object)
    check_updates_requested = pyqtSignal()
    runtime_context_changed = pyqtSignal()
    recover_update_requested = pyqtSignal()
    undo_requested = pyqtSignal()
    recover_requested = pyqtSignal()
    activation_requested = pyqtSignal(object, bool)
    move_requested = pyqtSignal(object, int)
    helper_requested = pyqtSignal(object, str)
    sort_requested = pyqtSignal()
    registry_relocation_requested = pyqtSignal(object)
    registry_repair_requested = pyqtSignal(object)
    forget_compatibility_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None, *, defer_inventory: bool = False) -> None:
        super().__init__(parent)
        self.setProperty("deepSignal", True)
        self.setAccessibleName("Mods")
        self.setAccessibleDescription(
            "Inspect and apply reviewed EveJS mod activation state."
        )
        self._evejs_root = str(config.get_setting("evejs_root") or "")
        self._rows: list[ModRow] = []
        self._runtime_backend = RuntimeBackend.NATIVE
        self._docker_policy = DockerControlPolicy.CONNECT_ONLY
        self._mod_runtime_snapshot: ModRuntimeSnapshot | None = None
        self._activation_state_error = ""
        self._lifecycle_busy = False
        self._mod_folder_path: Path | None = None
        self._mod_folder_error = ""
        self._mod_folder_can_create = False
        self._inventory = ModInventory(self._evejs_root)
        self._refresh_handler = None
        self._defer_inventory = defer_inventory
        self._restore_scroll_position = 0
        self._restore_scroll_timer = QTimer(self)
        self._restore_scroll_timer.setSingleShot(True)
        self._restore_scroll_timer.timeout.connect(self._restore_scroll)
        self._build_ui()
        from src.ui.mod_feedback import ModFeedback
        self._feedback = ModFeedback(self)
        self._feedback_snapshot = None
        self._suppress_feedback_once = False
        register_translatable_widget_tree(self)
        self.refresh_mods()

    # ── UI construction ──────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(
            SPACING["xl"],
            SPACING["lg"],
            SPACING["xl"],
            SPACING["lg"],
        )
        root.setSpacing(SPACING["md"])

        self.page_header = PageHeader(
            "MODS",
            "Review installed loaders and source integrations before changing server state.",
            "EXTENSION CONTROL",
            self,
            wrap_actions=True,
        )
        self.count_label = QLabel("0 CONFIGURED ON / 0 INSTALLED")
        self.count_label.setProperty("class", "signalPill")
        self.count_label.setAccessibleName("Mod availability count")
        self.page_header.add_action(self.count_label)

        self.refresh_btn = QPushButton("REFRESH")
        self.refresh_btn.setProperty("class", "signalSecondary")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setAccessibleName("Refresh mods")
        self.refresh_btn.setAccessibleDescription(
            "Rescan supported mod locations in the configured EveJS root."
        )
        self.refresh_btn.clicked.connect(
            lambda _checked=False: self.refresh_mods()
        )
        self.page_header.add_action(self.refresh_btn)
        self.check_updates_btn = QPushButton("Check mod updates")
        self.check_updates_btn.setProperty("class", "signalSecondary")
        mark_translatable(self.check_updates_btn)
        self.check_updates_btn.clicked.connect(self.check_updates_requested.emit)
        self.page_header.add_action(self.check_updates_btn)
        self.recover_update_btn = QPushButton("Recover mod update")
        self.recover_update_btn.setProperty("class", "signalSecondary")
        mark_translatable(self.recover_update_btn)
        self.recover_update_btn.clicked.connect(self.recover_update_requested.emit)
        self.page_header.add_action(self.recover_update_btn)
        self.recover_update_btn.hide()
        root.addWidget(self.page_header)

        self.registry_banner = QFrame(self)
        self.registry_banner.setProperty("class", "modsRegistryBanner")
        self.registry_banner.setVisible(False)
        registry_banner_layout = QHBoxLayout(self.registry_banner)
        registry_banner_layout.setContentsMargins(18, 14, 18, 14)
        registry_banner_layout.setSpacing(SPACING["md"])
        registry_copy = QVBoxLayout()
        registry_copy.setSpacing(3)
        self.registry_banner_title = QLabel("Finish setting up mods for this folder")
        self.registry_banner_title.setProperty("class", "modsRegistryTitle")
        mark_translatable(self.registry_banner_title)
        registry_copy.addWidget(self.registry_banner_title)
        self.registry_banner_description = QLabel(
            "This EveJS folder looks like it was copied or moved. Register it here so the launcher can recognize the mods it manages. Existing mod files and enabled states stay as they are."
        )
        self.registry_banner_description.setProperty("class", "modsRegistryDescription")
        self.registry_banner_description.setWordWrap(True)
        self.registry_banner_description.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        mark_translatable(self.registry_banner_description)
        registry_copy.addWidget(self.registry_banner_description)
        registry_banner_layout.addLayout(registry_copy, stretch=1)
        self.register_mods_btn = QPushButton("Register mods here")
        self.register_mods_btn.setProperty("class", "modsRegistryAction")
        self.register_mods_btn.setMinimumHeight(46)
        self.register_mods_btn.setMinimumWidth(190)
        self.register_mods_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        set_translatable_accessible_description(
            self.register_mods_btn,
            "Register this copied EveJS folder after confirmation. Existing mod files and enabled states stay as they are, and a backup is kept.",
        )
        mark_translatable(self.register_mods_btn)
        self.register_mods_btn.clicked.connect(self._request_registry_action)
        registry_banner_layout.addWidget(self.register_mods_btn)
        root.addWidget(self.registry_banner)

        approval_controls = QHBoxLayout()
        approval_note = QLabel("Local user approvals are separate from author support.")
        approval_note.setWordWrap(True)
        mark_translatable(approval_note)
        approval_controls.addWidget(approval_note, 1)
        self.forget_compatibility_btn = QPushButton("Forget local approvals")
        mark_translatable(self.forget_compatibility_btn)
        self.forget_compatibility_btn.setAccessibleName("Forget local approvals")
        set_translatable_tooltip(self.forget_compatibility_btn, "Show compatibility prompts again for this installation. Mod files and author declarations stay unchanged.")
        self.forget_compatibility_btn.clicked.connect(self.forget_compatibility_requested.emit)
        approval_controls.addWidget(self.forget_compatibility_btn)
        root.addLayout(approval_controls)

        self.runtime_panel = QFrame(self)
        self.runtime_panel.setProperty("class", "modsRuntimePanel")
        runtime_layout = QHBoxLayout(self.runtime_panel)
        runtime_layout.setContentsMargins(16, 11, 16, 11)
        runtime_layout.setSpacing(SPACING["md"])

        runtime_mark = QLabel("RT")
        runtime_mark.setProperty("class", "modsRuntimeMark")
        runtime_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        runtime_mark.setFixedSize(38, 38)
        runtime_layout.addWidget(runtime_mark)

        runtime_copy = QVBoxLayout()
        runtime_copy.setSpacing(2)
        runtime_eyebrow = QLabel("RUNTIME POLICY")
        runtime_eyebrow.setProperty("class", "modsRuntimeEyebrow")
        runtime_copy.addWidget(runtime_eyebrow)
        self.lbl_backend = QLabel()
        self.lbl_backend.setWordWrap(True)
        self.lbl_backend.setProperty("class", "modsRuntimeDescription")
        self.lbl_backend.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        runtime_copy.addWidget(self.lbl_backend)
        runtime_layout.addLayout(runtime_copy, stretch=1)

        self.runtime_state_label = QLabel()
        self.runtime_state_label.setProperty("class", "signalPill")
        self.runtime_state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.runtime_state_label.setAccessibleName("Current mod runtime policy")
        runtime_layout.addWidget(self.runtime_state_label)
        root.addWidget(self.runtime_panel)

        self.folder_panel = QFrame(self)
        self.folder_panel.setProperty("class", "modsFolderPanel")
        folder_layout = QHBoxLayout(self.folder_panel)
        folder_layout.setContentsMargins(16, 11, 16, 11)
        folder_layout.setSpacing(SPACING["md"])

        self.folder_mark = QLabel("DIR")
        self.folder_mark.setProperty("class", "modsRuntimeMark")
        self.folder_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.folder_mark.setFixedSize(38, 38)
        folder_layout.addWidget(self.folder_mark)

        folder_copy = QVBoxLayout()
        folder_copy.setSpacing(2)
        self.folder_title = QLabel("MOD FOLDER")
        self.folder_title.setProperty("class", "modsRuntimeEyebrow")
        folder_copy.addWidget(self.folder_title)
        self.folder_guidance = QLabel()
        self.folder_guidance.setProperty("class", "modsRuntimeDescription")
        self.folder_guidance.setWordWrap(True)
        self.folder_guidance.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        folder_copy.addWidget(self.folder_guidance)

        self.author_guide_label = QLabel(
            "Build a mod with launcher support. Follow the illustrated guide."
        )
        self.author_guide_label.setProperty("class", "modsRuntimeDescription")
        self.author_guide_label.setWordWrap(True)
        folder_copy.addWidget(self.author_guide_label)
        folder_layout.addLayout(folder_copy, stretch=1)

        self.create_mod_folder_btn = QPushButton("CREATE MOD FOLDER")
        self.create_mod_folder_btn.setProperty("class", "signalSecondary")
        self.create_mod_folder_btn.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        set_translatable_accessible_name(
            self.create_mod_folder_btn,
            "Create Mod Folder",
        )
        set_translatable_accessible_description(
            self.create_mod_folder_btn,
            "Create the canonical Mods folder inside the configured EveJS root.",
        )
        self.create_mod_folder_btn.clicked.connect(
            self._create_mod_folder
        )
        folder_layout.addWidget(self.create_mod_folder_btn)

        self.open_mod_folder_btn = QPushButton("OPEN MOD FOLDER")
        self.open_mod_folder_btn.setProperty("class", "signalSecondary")
        self.open_mod_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        set_translatable_accessible_name(
            self.open_mod_folder_btn,
            "Open Mod Folder",
        )
        set_translatable_accessible_description(
            self.open_mod_folder_btn,
            "Open the configured Mods folder in File Explorer.",
        )
        self.open_mod_folder_btn.clicked.connect(self._open_mod_folder)
        folder_layout.addWidget(self.open_mod_folder_btn)

        self.mod_author_guide_btn = QPushButton("MAKE A MOD")
        self.mod_author_guide_btn.setProperty("class", "signalPrimary")
        self.mod_author_guide_btn.setMinimumHeight(42)
        self.mod_author_guide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        set_translatable_accessible_name(
            self.mod_author_guide_btn,
            "Open the mod integration guide",
        )
        set_translatable_accessible_description(
            self.mod_author_guide_btn,
            "Read the illustrated guide in your language, without leaving the launcher.",
        )
        self.mod_author_guide_btn.clicked.connect(self._open_mod_author_guide)
        folder_layout.addWidget(self.mod_author_guide_btn)
        root.addWidget(self.folder_panel)

        self.manifest_panel = QFrame(self)
        self.manifest_panel.setProperty("class", "modsManifestPanel")
        manifest_layout = QVBoxLayout(self.manifest_panel)
        manifest_layout.setContentsMargins(14, 12, 14, 12)
        manifest_layout.setSpacing(SPACING["sm"])

        manifest_header = QHBoxLayout()
        self.manifest_title = QLabel("MOD MANIFEST")
        self.manifest_title.setProperty("class", "modsManifestTitle")
        manifest_header.addWidget(self.manifest_title)
        manifest_header.addStretch()
        self.manifest_meta_label = QLabel("LOADERS AND SOURCE INTEGRATIONS")
        self.manifest_meta_label.setProperty("class", "modsManifestMeta")
        manifest_header.addWidget(self.manifest_meta_label)
        manifest_layout.addLayout(manifest_header)

        package_actions = FlowLayout(spacing=SPACING["sm"])
        self.add_zip_btn = QPushButton("Add ZIP")
        set_translatable_tooltip(self.add_zip_btn, "Add a mod or review a replacement for an installed standalone loader.")
        self.add_folder_btn = QPushButton("Add Folder")
        self.undo_remove_btn = QPushButton("Undo Removal")
        self.recover_mods_btn = QPushButton("Recover Interrupted Operation")
        self.sort_mods_btn = QPushButton("Sort by dependencies")
        self.sort_mods_btn.setEnabled(False)
        for button in (self.add_zip_btn, self.add_folder_btn, self.undo_remove_btn, self.sort_mods_btn, self.recover_mods_btn):
            button.setProperty("class", "signalSecondary")
            mark_translatable(button)
            package_actions.addWidget(button)
        self.add_zip_btn.clicked.connect(lambda: self.import_requested.emit("zip"))
        self.add_folder_btn.clicked.connect(lambda: self.import_requested.emit("folder"))
        self.undo_remove_btn.clicked.connect(self.undo_requested.emit)
        self.recover_mods_btn.clicked.connect(self.recover_requested.emit)
        self.sort_mods_btn.clicked.connect(self.sort_requested.emit)
        manifest_layout.addLayout(package_actions)
        self.operation_notice = QLabel()
        self.operation_notice.setWordWrap(True)
        self.operation_notice.setProperty("class", "modsRuntimeDescription")
        self.operation_notice.setVisible(False)
        manifest_layout.addWidget(self.operation_notice)

        divider = QFrame()
        divider.setProperty("modsDivider", True)
        divider.setFixedHeight(1)
        manifest_layout.addWidget(divider)

        self._scroll = QScrollArea()
        self._scroll.setObjectName("modsManifestScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._scroll.setAccessibleName("Installed mod manifest")

        self._list_container = QWidget()
        self._list_container.setProperty("deepSignal", True)
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(0, 0, 2, 0)
        self._list_layout.setSpacing(SPACING["sm"])
        self._list_layout.addStretch()
        self._scroll.setWidget(self._list_container)
        manifest_layout.addWidget(self._scroll, stretch=1)
        self.startup_scripts = StartupScriptsPanel(self.manifest_panel)
        self.startup_scripts.set_root(self._evejs_root)
        manifest_layout.addWidget(self.startup_scripts)
        root.addWidget(self.manifest_panel, stretch=1)

        self.action_rail = QFrame(self)
        self.action_rail.setProperty("class", "modsActionRail")
        action_layout = QHBoxLayout(self.action_rail)
        action_layout.setContentsMargins(16, 10, 12, 10)
        action_layout.setSpacing(SPACING["md"])

        action_copy = QVBoxLayout()
        action_copy.setSpacing(1)
        action_title = QLabel("APPLY MOD STATE")
        action_title.setProperty("class", "modsActionTitle")
        action_copy.addWidget(action_title)
        self.warning_label = QLabel(
            "Changes are confirmed only after a verified Game restart."
        )
        self.warning_label.setProperty("class", "modsActionDescription")
        self.warning_label.setWordWrap(True)
        action_copy.addWidget(self.warning_label)
        action_layout.addLayout(action_copy, stretch=1)

        self.apply_btn = QPushButton("APPLY & RESTART SERVER")
        self.apply_btn.setProperty("class", "modsApply")
        self.apply_btn.setMinimumHeight(42)
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.setAccessibleName("Apply configured mods and restart server")
        self.apply_btn.clicked.connect(self._on_apply_clicked)
        action_layout.addWidget(self.apply_btn)
        root.addWidget(self.action_rail)
        self._apply_runtime_presentation()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt API
        """Rescan folder state whenever the user opens the Mods page."""

        super().showEvent(event)
        self.refresh_mods()

    def _refresh_mod_folder_controls(self) -> None:
        """Render the canonical Mods-folder state without mutating the disk."""

        self._mod_folder_path = None
        self._mod_folder_error = ""
        self._mod_folder_can_create = False

        if not self._evejs_root.strip():
            guidance = "Set the EveJS root folder in Settings first."
        else:
            try:
                _root, folder, exists = _validated_mod_folder(
                    self._evejs_root
                )
            except ModFolderError as exc:
                self._mod_folder_error = str(exc)
                guidance = (
                    "The Mods folder is unavailable. Check the configured "
                    "EveJS root in Settings."
                )
            else:
                self._mod_folder_path = folder
                if exists:
                    guidance = (
                        "To add a mod, place the mod's folder inside this "
                        "folder, then click Refresh."
                    )
                else:
                    guidance = (
                        "Create the Mods folder first. Then place each mod's "
                        "folder inside it and click Refresh."
                    )
                    self._mod_folder_can_create = True

        set_translatable_text(self.folder_guidance, guidance)
        set_translatable_tooltip_template(
            self.folder_guidance,
            self._mod_folder_error,
        )

        folder_exists = self._mod_folder_path is not None and not (
            self._mod_folder_can_create or self._mod_folder_error
        )
        self.create_mod_folder_btn.setVisible(not folder_exists)
        self.create_mod_folder_btn.setEnabled(
            self._mod_folder_can_create
            and self._can_mutate()
            and not self._lifecycle_busy
        )
        self.create_mod_folder_btn.setCursor(
            Qt.CursorShape.PointingHandCursor
            if self.create_mod_folder_btn.isEnabled()
            else Qt.CursorShape.ArrowCursor
        )
        set_translatable_tooltip_template(
            self.create_mod_folder_btn,
            self._mod_folder_error
            or (
                self._disabled_reason()
                if self._mod_folder_can_create and not self._can_mutate()
                else ""
            ),
        )

        self.open_mod_folder_btn.setVisible(folder_exists)
        self.open_mod_folder_btn.setEnabled(folder_exists)
        self.open_mod_folder_btn.setCursor(
            Qt.CursorShape.PointingHandCursor
            if folder_exists
            else Qt.CursorShape.ArrowCursor
        )
        set_translatable_tooltip(
            self.open_mod_folder_btn,
            str(self._mod_folder_path) if folder_exists else "",
        )

    def _create_mod_folder(self, _checked: bool = False) -> None:
        """Create only the canonical child after an explicit user click."""

        if self._lifecycle_busy or not self._can_mutate():
            return
        try:
            _root, folder, exists = _validated_mod_folder(self._evejs_root)
            if not exists:
                folder.mkdir()
            _root, folder, _exists = _validated_mod_folder(
                self._evejs_root,
                require_existing=True,
            )
            self._mod_folder_path = folder
        except (ModFolderError, OSError) as exc:
            detail = _localized_mod_folder_detail(exc)
            QMessageBox.critical(
                self,
                "Mod Folder Error",
                "The Mods folder could not be created.\n\n"
                f"Details: {detail}",
            )
            self._refresh_mod_folder_controls()
            return
        self.refresh_mods()

    def _open_mod_folder(self, _checked: bool = False) -> None:
        """Open the validated local folder through Qt's Unicode-safe URL API."""

        try:
            _root, folder, _exists = _validated_mod_folder(
                self._evejs_root,
                require_existing=True,
            )
            opened = QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(folder))
            )
            if not opened:
                raise ModFolderError(
                    f"File Explorer did not accept the folder URL: {folder}"
                )
        except (ModFolderError, OSError) as exc:
            detail = _localized_mod_folder_detail(exc)
            QMessageBox.warning(
                self,
                "Mod Folder Error",
                "The Mods folder could not be opened.\n\n"
                f"Details: {detail}",
            )
            self._refresh_mod_folder_controls()

    def _open_mod_author_guide(self, _checked: bool = False) -> None:
        """Show the guide bundled with this exact launcher version."""
        from src.widgets.mod_authoring_guide import ModAuthoringGuide
        try:
            guide = getattr(self, "_authoring_guide", None)
            if guide is None:
                guide = ModAuthoringGuide(self)
                self._authoring_guide = guide
            guide.show()
            guide.raise_()
            guide.activateWindow()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Mod integration guide", str(exc))

    def set_evejs_root(self, evejs_root: str) -> None:
        """Select the root scanned by both Native and Docker mod views."""
        if evejs_root != self._evejs_root:
            self._mod_runtime_snapshot = None
        self._evejs_root = evejs_root
        self.startup_scripts.set_root(evejs_root)
        self.refresh_mods()

    def set_runtime_context(
        self,
        backend: RuntimeBackend,
        docker_policy: DockerControlPolicy,
    ) -> None:
        """Expose only controls the selected backend can actually perform."""
        if (
            backend is self._runtime_backend
            and docker_policy is self._docker_policy
        ):
            return
        if backend is not self._runtime_backend:
            self._mod_runtime_snapshot = None
        self.startup_scripts.invalidate_selection()
        self._runtime_backend = backend
        self._docker_policy = docker_policy
        self._apply_runtime_presentation()
        self._update_summary_and_actions()
        self.runtime_context_changed.emit()
        self.refresh_mods()

    def set_mod_runtime_snapshot(
        self,
        snapshot: ModRuntimeSnapshot | None,
    ) -> None:
        """Publish current attested mod evidence, or clear it as unverified."""

        if snapshot is not None and not isinstance(snapshot, ModRuntimeSnapshot):
            raise TypeError("snapshot must be a ModRuntimeSnapshot or None.")
        self._mod_runtime_snapshot = snapshot
        self.refresh_mods()

    def set_lifecycle_busy(self, busy: bool) -> None:
        """Lock all mod mutation while a server lifecycle action owns state."""
        busy = bool(busy)
        if busy == self._lifecycle_busy:
            return
        self._lifecycle_busy = busy
        for row in self._rows:
            row.set_lifecycle_busy(busy)
        self.refresh_btn.setEnabled(not busy)
        self.check_updates_btn.setEnabled(not busy)
        self.recover_update_btn.setEnabled(not busy)
        self._refresh_mod_folder_controls()
        self._update_summary_and_actions()

    def selected_loader_names(self) -> tuple[str, ...]:
        """Return only active loader preloads in deterministic scan order."""
        return active_loader_names(self.mods())

    def selected_mod_names(self) -> tuple[str, ...]:
        """Compatibility alias for older application call sites.

        Docker must never receive config-backed mod IDs as ``NODE_OPTIONS``
        preloads, so even this legacy spelling deliberately returns loaders
        only.
        """
        return self.selected_loader_names()

    def _can_mutate(self) -> bool:
        return (
            self._runtime_backend is RuntimeBackend.NATIVE
            or self._docker_policy is DockerControlPolicy.MANAGED
        )

    def _disabled_reason(self) -> str:
        if self._runtime_backend is RuntimeBackend.DOCKER_COMPOSE:
            return "Connect-only Docker mode cannot change mod or Compose state."
        return ""

    def _row_capability(self, mod: Mod) -> tuple[bool, str, str]:
        """Return whether this backend may mutate ``mod`` and why not."""
        from src.core.mod_host import mod_unavailable_reason
        reason = mod_unavailable_reason(mod)
        if reason:
            return False, reason, 'LINUX UNSUPPORTED'
        if not mod.valid:
            return False, mod.error or "This mod manifest is invalid.", "INVALID"
        if mod.activation_kind is ActivationKind.CLIENT_PACKAGE and mod.api_descriptor is None:
            return (
                False,
                "Detected and enabled automatically; verified before each client launch.",
                "ENABLED · AUTO",
            )
        if self._activation_state_error:
            return (
                False,
                "The launcher activation journal is invalid or unavailable: "
                + self._activation_state_error,
                "STATE ERROR",
            )

        if self._runtime_backend is RuntimeBackend.NATIVE:
            if "native" not in mod.supported_backends:
                return (
                    False,
                    "This mod does not declare support for the Native backend.",
                    "UNSUPPORTED",
                )
            return True, "", ""

        if mod.activation_kind is ActivationKind.JSON_BOOLEAN and not (
                mod.api_descriptor is not None and mod.api_descriptor.docker is not None
                and mod.api_descriptor.docker.image is not None):
            return (
                False,
                "Source-integrated mods are available on Native servers only.",
                "NATIVE ONLY",
            )

        if "docker" not in mod.supported_backends:
            return (
                False,
                "This mod does not declare support for managed Docker.",
                "UNSUPPORTED",
            )

        if self._docker_policy is DockerControlPolicy.CONNECT_ONLY:
            return False, self._disabled_reason(), "READ ONLY"
        return True, "", ""

    def _set_runtime_state(self, text: str, state: str) -> None:
        set_translatable_text(self.runtime_state_label, text)
        self.runtime_state_label.setProperty("state", state)
        style = self.runtime_state_label.style()
        style.unpolish(self.runtime_state_label)
        style.polish(self.runtime_state_label)
        self.runtime_state_label.update()

    def _apply_runtime_presentation(self) -> None:
        if self._runtime_backend is RuntimeBackend.NATIVE:
            set_translatable_text(
                self.lbl_backend,
                "Native: configured mod changes take effect after a Game server restart."
            )
            set_translatable_text(
                self.warning_label,
                "Configured changes are confirmed only after a verified Game restart."
            )
            set_translatable_text(self.apply_btn, "Apply && Restart Server")
            set_translatable_tooltip(self.apply_btn, "")
            set_translatable_accessible_description(
                self.apply_btn,
                "Apply the configured mod state and restart the Native Game server."
            )
            self._set_runtime_state("NATIVE HOST", "ready")
            return
        if self._docker_policy is DockerControlPolicy.MANAGED:
            set_translatable_text(
                self.lbl_backend,
                "Managed Docker: supported loader.js preloads are bind-mounted "
                "and applied by recreating the server container."
            )
            set_translatable_text(
                self.warning_label,
                "Applying disconnects clients while the server container is recreated."
            )
            set_translatable_text(self.apply_btn, "Apply && Recreate Server")
            set_translatable_tooltip(
                self.apply_btn,
                "Write the launcher-owned override and recreate the server container."
            )
            set_translatable_accessible_description(
                self.apply_btn,
                "Write the launcher-owned override and recreate the server container.",
            )
            self._set_runtime_state("DOCKER · MANAGED", "online")
            return
        reason = self._disabled_reason()
        set_translatable_text(
            self.lbl_backend,
            "Connect-only Docker: mods are visible, but the launcher cannot "
            "change mod or Compose state."
        )
        set_translatable_text(
            self.warning_label,
            "Connect-only mode is observational and read-only.",
        )
        set_translatable_text(self.apply_btn, "Connect-only — Read Only")
        set_translatable_tooltip(self.apply_btn, reason)
        set_translatable_accessible_description(self.apply_btn, reason)
        self._set_runtime_state("DOCKER · CONNECT ONLY", "idle")

    def _on_apply_clicked(self) -> None:
        if self._can_mutate() and self.apply_btn.isEnabled():
            self.apply_restart_clicked.emit()

    # ── Data ─────────────────────────────────────────────────────────────────
    def _current_mod_snapshot(self) -> ModRuntimeSnapshot | None:
        snapshot = self._mod_runtime_snapshot
        if snapshot is None or not self._evejs_root:
            return None
        try:
            snapshot_root = snapshot.root.resolve(strict=True)
            selected_root = Path(self._evejs_root).resolve(strict=True)
        except (OSError, TypeError, ValueError):
            return None
        expected_backend = self._runtime_backend.value
        if snapshot_root != selected_root or snapshot.backend != expected_backend:
            return None
        return snapshot

    def _resolve_projection(self, mod: Mod) -> ModActivationProjection:
        if not mod.valid:
            return project_mod_activation(mod, self._current_mod_snapshot())
        if mod.activation_kind is ActivationKind.CLIENT_PACKAGE and mod.api_descriptor is None:
            return _client_package_projection(mod)
        state = read_mod_activation_state(mod.evejs_root or self._evejs_root)
        return project_mod_activation(
            mod,
            self._current_mod_snapshot(),
            state.for_mod(mod_state_key(mod)),
        )

    def retranslate_ui(self):
        for row in self._rows:
            row.retranslate_preload()

    def refresh_mods(self) -> None:
        """The application delegates disk discovery to its retained worker."""
        if self._refresh_handler is not None:
            self._refresh_handler()
        elif not self._defer_inventory:
            self.show_inventory(load_mod_inventory(self._evejs_root))

    def set_refresh_handler(self, handler) -> None:
        self._refresh_handler = handler
        self.refresh_mods()

    def show_inventory(self, inventory: ModInventory) -> None:
        if inventory.root != self._evejs_root:
            return
        previous = self._feedback_snapshot
        same_target = previous is not None and previous[0] == inventory.root
        decorate = same_target and not self._suppress_feedback_once
        self._suppress_feedback_once = False
        old_states = previous[1] if same_target else {}
        self._feedback_snapshot = (inventory.root, {folder_key(mod): mod.active for mod in inventory.mods})
        old_rows = {folder_key(row.mod): row for row in self._rows}
        existing_widgets = [self._list_layout.itemAt(index).widget()
                            for index in range(self._list_layout.count() - 1)]
        new_keys = {folder_key(mod) for mod in inventory.mods}
        ghosts, departures = [], []
        for index, widget in enumerate(existing_widgets):
            if widget is None:
                continue
            if widget.objectName() == 'departingModSpace':
                if same_target:
                    ghosts.append((index, widget))
                else:
                    self._feedback.forget_row(widget)
            elif widget in self._rows and folder_key(widget.mod) not in new_keys:
                ghost = self._feedback.departure(widget) if decorate else None
                if ghost is not None:
                    ghosts.append((index, ghost))
                    departures.append(ghost)
            elif widget not in self._rows:
                widget.deleteLater()
        self._inventory = inventory
        evejs_root, mods = inventory.root, inventory.mods
        scroll_position = self._scroll.verticalScrollBar().value()
        self._refresh_mod_folder_controls()
        activation_state = inventory.activation_state
        self._activation_state_error = inventory.state_error
        runtime_snapshot = self._current_mod_snapshot()
        loader_keys = [folder_key(mod) for mod in mods
                       if mod.valid and mod.activation_kind is ActivationKind.LOADER_RENAME]

        self._rows.clear()
        # Detach layout items only; unaffected widgets and in-flight silhouettes survive.
        while self._list_layout.count() > 1:
            self._list_layout.takeAt(0)
        changes = []

        if not mods:
            empty = QFrame()
            empty.setProperty("class", "modsEmptyState")
            empty_layout = QVBoxLayout(empty)
            empty_layout.setContentsMargins(24, 32, 24, 32)
            empty_layout.setSpacing(SPACING["sm"])
            empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_mark = QLabel("NO MODS")
            empty_mark.setProperty("class", "modsEmptyTitle")
            empty_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(empty_mark)
            empty_message = QLabel(
                "No supported loader mods, source integrations, or client packages were found."
                if evejs_root
                else "Set the EveJS root folder in Settings first."
            )
            empty_message.setProperty("class", "modsEmptyDescription")
            empty_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_message.setWordWrap(True)
            empty_layout.addWidget(empty_message)
            register_translatable_widget_tree(empty)
            self._list_layout.insertWidget(0, empty)
        else:
            for index, mod in enumerate(mods):
                if mod.activation_kind is ActivationKind.CLIENT_PACKAGE and mod.api_descriptor is None:
                    projection = _client_package_projection(mod)
                elif activation_state is None or not mod.valid:
                    projection = project_mod_activation(mod, runtime_snapshot)
                else:
                    projection = project_mod_activation(
                        mod,
                        runtime_snapshot,
                        activation_state.for_mod(mod_state_key(mod)),
                    )
                can_toggle, disabled_reason, disabled_state = (
                    self._row_capability(mod)
                )
                key = folder_key(mod)
                management = inventory.management.get(key)
                management_error = inventory.management_errors.get(key, "")
                local_removable = key in inventory.local_removable
                can_remove = (
                    (management is not None or local_removable or (
                        mod.activation_kind is ActivationKind.CLIENT_PACKAGE
                        and mod.id == "evejs-dlss5"
                        and mod.valid
                        and mod.manager_path is not None
                        and bool(mod.manager_sha256)
                    ))
                    and (self._runtime_backend is RuntimeBackend.NATIVE or (local_removable and self._can_mutate()))
                )
                if management is not None and not can_remove:
                    if self._runtime_backend is not RuntimeBackend.NATIVE:
                        management_error = (
                            "Managed mod removal is available from the Native backend only."
                        )
                ownership_error = ""
                if inventory.registry_conflict:
                    ownership_error = "Review mod ownership using the banner above before changing mods."
                    can_toggle = can_remove = False
                    disabled_reason = ownership_error
                    disabled_state = "REPAIR REQUIRED"
                review = inventory.preload_reviews.get(key)
                options = dict(
                    preload_review=review,
                    preload_docker=self._runtime_backend is RuntimeBackend.DOCKER_COMPOSE,
                    client_script_delivery=reported_delivery(mod, config.get_setting("client_path") or None,
                                                             "native" if self._runtime_backend is RuntimeBackend.NATIVE else "docker"),
                    projection=projection,
                    projection_resolver=self._resolve_projection,
                    can_toggle=can_toggle,
                    disabled_reason=disabled_reason,
                    disabled_state=disabled_state,
                    management=management,
                    management_error=management_error,
                    can_remove=can_remove,
                    local_removable=local_removable,
                    ownership_error=ownership_error,
                    copied_registry_root=(
                        inventory.relocation_preview.saved_root
                        if inventory.relocation_preview is not None
                        else None
                    ),
                    delegated_activation=self._refresh_handler is not None,
                    can_move_up=not inventory.registry_conflict and key in loader_keys and loader_keys.index(key) > 0,
                    can_move_down=not inventory.registry_conflict and key in loader_keys and loader_keys.index(key) < len(loader_keys) - 1,
                    cleanup=(inventory.local_records[key].cleanup if key in inventory.local_records else None),
                )
                signature = repr((mod, projection, {name: value for name, value in options.items()
                                                    if name not in {'can_move_up', 'can_move_down'}}))
                row = old_rows.pop(key, None)
                if row is None or getattr(row, '_presentation_signature', None) != signature:
                    if row is not None:
                        self._feedback.forget_row(row)
                        row.hide()
                        row.deleteLater()
                    row = ModRow(mod, parent=self._list_container, **options)
                    row._presentation_signature = signature
                    row.state_changed.connect(self._update_summary_and_actions)
                    row.remove_requested.connect(self.remove_mod_requested.emit)
                    row.configure_requested.connect(self.configure_mod_requested.emit)
                    row.activation_requested.connect(self.activation_requested.emit)
                    row.move_requested.connect(self.move_requested.emit)
                    row.helper_requested.connect(self.helper_requested.emit)
                    row.update_requested.connect(self.update_mod_requested.emit)
                if decorate:
                    if key not in old_states:
                        if mod.valid:
                            changes.append((row, 'arrival'))
                    elif old_states[key] != mod.active:
                        changes.append((row, 'power'))
                row.set_lifecycle_busy(self._lifecycle_busy)
                for button, option in ((row.move_up_btn, 'can_move_up'), (row.move_down_btn, 'can_move_down')):
                    button.setVisible(mod.valid and mod.activation_kind is ActivationKind.LOADER_RENAME
                                      and self._refresh_handler is not None and options[option])
                self._rows.append(row)
                self._list_layout.insertWidget(index, row)

        for row in old_rows.values():
            self._feedback.forget_row(row)
            row.hide()
            row.deleteLater()
        for index, ghost in ghosts:
            self._list_layout.insertWidget(min(index, self._list_layout.count() - 1), ghost)
            ghost.show()
        for row in self._rows:
            row.show()
        self._list_layout.activate()
        for ghost in departures:
            self._feedback.start_departure(ghost)
        for row, kind in changes:
            self._feedback.present(row, kind)
        self._update_summary_and_actions()
        self._restore_scroll_position = scroll_position
        self._restore_scroll_timer.start(0)

    def suppress_next_inventory_feedback(self) -> None:
        """Advance the baseline silently after an operation reports failure."""
        self._suppress_feedback_once = True

    def _restore_scroll(self):
        self._scroll.verticalScrollBar().setValue(self._restore_scroll_position)

    def _request_registry_action(self):
        if self._inventory.registry_repair_preview is not None:
            self.registry_repair_requested.emit(self._inventory.registry_repair_preview)
        elif self._inventory.relocation_preview is not None:
            self.registry_relocation_requested.emit(self._inventory.relocation_preview)

    def _update_summary_and_actions(self) -> None:
        """Refresh count and Apply capability after an in-row mutation."""
        mods = self.mods()
        active = sum(1 for mod in mods if mod.valid and mod.active)
        set_translatable_text_template(
            self.count_label,
            f"{active} CONFIGURED ON / {len(mods)} INSTALLED"
        )
        set_translatable_tooltip_template(
            self.count_label,
            f"{active} configured enabled mods out of {len(mods)} installed"
        )

        native_capable = any(
            mod.valid and "native" in mod.supported_backends for mod in mods
        )
        loader_capable = any(
            mod.valid
            and mod.activation_kind is ActivationKind.LOADER_RENAME
            and "docker" in mod.supported_backends
            for mod in mods
        )
        can_apply_empty_docker = (
            self._runtime_backend is RuntimeBackend.DOCKER_COMPOSE
            and self._docker_policy is DockerControlPolicy.MANAGED
            and bool(self._evejs_root)
            and not mods
        )
        if self._runtime_backend is RuntimeBackend.NATIVE:
            can_apply = native_capable
        elif self._docker_policy is DockerControlPolicy.MANAGED:
            can_apply = loader_capable or can_apply_empty_docker
        else:
            can_apply = False
        if self._lifecycle_busy:
            can_apply = False
        if self._activation_state_error or self._inventory.registry_error:
            can_apply = False
        self.apply_btn.setEnabled(can_apply)
        editable = self._can_mutate() and not self._lifecycle_busy and bool(self._evejs_root)
        self.sort_mods_btn.setEnabled(editable and len(mods) > 1 and not (
            self._inventory.registry_error or self._inventory.recovery_pending))
        self.forget_compatibility_btn.setEnabled(not self._lifecycle_busy and bool(self._evejs_root))
        for button in (self.add_zip_btn, self.add_folder_btn):
            button.setEnabled(editable and not self._inventory.registry_error)
        preview = self._inventory.relocation_preview
        repair = self._inventory.registry_repair_preview
        conflict = self._inventory.registry_conflict
        missing = repair is not None and bool(repair.missing_folders)
        self.registry_banner.setVisible(preview is not None or conflict or missing)
        set_translatable_text(self.registry_banner_title,
                              "Missing mod folders" if missing else
                              "Mod ownership needs repair" if conflict else "Finish setting up mods for this folder")
        set_translatable_text(self.registry_banner_description, (
            "Some loader folders were removed outside the launcher. Review which registrations to clear."
            if missing else
            "Duplicate records claim the same mod folder. Review a verified repair before applying mods. Your mod files and enabled states stay as they are."
            if conflict and repair is not None else
            "Duplicate records claim the same mod folder, but a safe repair could not be verified. Keep the registry for individual review."
            if conflict else
            "This EveJS folder looks like it was copied or moved. Register it here so the launcher can recognize the mods it manages. Existing mod files and enabled states stay as they are."
        ))
        set_translatable_text(self.register_mods_btn,
                              "Review missing mods" if missing else "Review repair" if conflict else "Register mods here")
        set_translatable_accessible_description(
            self.register_mods_btn,
            "Review missing mod registrations. An exact backup is kept."
            if missing else
            "Review a verified repair of duplicate mod ownership. An exact backup is kept."
            if conflict else
            "Register this copied EveJS folder after confirmation. Existing mod files and enabled states stay as they are, and a backup is kept.",
        )
        register_reason = (
            "Register this folder with one confirmation. A backup is kept and existing mod files are unchanged."
        )
        if conflict:
            register_reason = (
                "Review a verified repair of duplicate mod ownership. An exact backup is kept."
                if repair is not None else
                "A safe ownership repair could not be verified. Keep the registry for individual review."
            )
        if missing:
            register_reason = "Review missing mod registrations. An exact backup is kept."
        if not self._can_mutate():
            register_reason = self._disabled_reason()
        elif self._lifecycle_busy:
            register_reason = "Wait for the active server lifecycle operation to finish."
        set_translatable_tooltip(self.register_mods_btn, register_reason)
        self.register_mods_btn.setEnabled(
            editable and (repair is not None if conflict or missing else
                          preview is not None and not self._inventory.registry_error)
        )
        self.undo_remove_btn.setEnabled(editable and bool(self._inventory.quarantined))
        self.recover_mods_btn.setVisible(self._inventory.recovery_pending)
        self.recover_mods_btn.setEnabled(editable)
        notice = (
            self._inventory.registry_error
            or self._inventory.state_error
            or getattr(self._inventory, "moved_mod_notice", "")
        )
        self.operation_notice.setText(notice)
        self.operation_notice.setVisible(bool(notice))

    def mods(self) -> list[Mod]:
        """Return the currently displayed mods."""
        return [row.mod for row in self._rows]
