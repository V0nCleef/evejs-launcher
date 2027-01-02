"""Isolated LU build integration; the upstream MainWindow remains unchanged."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import logging

from PyQt6.QtCore import QTimer,Qt
from PyQt6.QtWidgets import QDialog,QLabel,QFrame,QHBoxLayout,QPushButton

from src import config
from src.core.host import IS_LINUX
from src.app import MainWindow
from src.i18n import translate_ui_phrase
from src.ui.installation_coordinator import setup_rejection
from src.pages.living_universe_page import LivingUniversePage
from src.widgets.nav_panel import NavButton
from src.widgets.command_deck_icons import command_icon
from src.widgets.localized_dialogs import LocalizedMessageBox as QMessageBox
from src.widgets.ui_translation import set_translatable_text

log = logging.getLogger(__name__)


_DOCKER_SELECTION = (
            "active_installation_profile", "evejs_root", "installation_kind", "runtime_backend", "lu_source_mode",
            "client_path", "game_port", "proxy_url", "docker_compose_file", "docker_project_name",
            "docker_control_policy", "lu_docker_previous_root", "lu_docker_previous_image",
            "lu_docker_transaction_id",
        )


def _lu_selection_check(settings):
    # Capture immutable values before the worker starts or config.save mutates
    # its argument. Both the registry and its top-level mirror must agree.
    import json
    from src.core.lu_installation import _check_plain

    expected = {key: settings.get(key) for key in _DOCKER_SELECTION}
    profile = expected["active_installation_profile"]

    def unique(items):
        record = dict(items)
        if len(record) != len(items):
            raise ValueError
        return record

    def confirm():
        try:
            _check_plain(config.CONFIG_DIR)
            _check_plain(config.CONFIG_FILE)
            disk = json.loads(config.CONFIG_FILE.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
            selected, = (entry["settings"] for entry in disk["installation_profiles"] if entry["id"] == profile)
            if "lu_recovery_return" in disk or "lu_recovery_return" in selected:
                raise ValueError
            for key, value in expected.items():
                if type(disk[key]) is not type(value) or disk[key] != value:
                    raise ValueError
                if key != "active_installation_profile" and (
                        type(selected[key]) is not type(value) or selected[key] != value):
                    raise ValueError
        except (OSError, KeyError, TypeError, RecursionError, ValueError) as error:
            raise ValueError("The saved Docker selection could not be confirmed.") from error
    return confirm


def _lu_docker_journal_dir():
    return config.CONFIG_DIR / "lu-docker-updates"

LU_PAGE_INDEX = 5  # Preserve all five upstream page IDs.
SAVE_MIGRATION_PAGE_INDEX = 6


class LivingUniverseLauncher(MainWindow):
    def __init__(self, *, preview=False, **kwargs):
        self._lu_preview = preview
        self._lu_chooser_open = True
        self._lu_close_pending = False
        self._lu_install_dialog = None
        self._lu_world_update_dialog = None
        self._lu_release_offer = None
        self._lu_pill_version = None
        self._save_migration_worker = None
        super().__init__(**kwargs)
        self._refresh_lu_home()
        if preview:
            self._switch_page_now(LU_PAGE_INDEX)

    def apply_startup_installation(self, recovered):
        """Open the saved installation after the updater has recovered ownership."""
        if self._lu_preview:
            return
        preferred = self._startup_installation()
        if preferred is None:
            if not (recovered.game or recovered.market or recovered.clients):
                self._open_missing_lu_review(self._cfg.get("startup_installation_profile"), self._cfg.get("evejs_root"))
            return
        identity = preferred["id"]
        if identity != self._cfg.get("active_installation_profile"):
            if recovered.game or recovered.market or recovered.clients or self._installation_bar.rejection():
                return
        try:
            self._open_home_installation(identity)
        except OSError:
            log.warning("Could not select the preferred startup installation", exc_info=True)
            self._show_installation_chooser()


    def _missing_lu_review(self, identity, root):
        """Check the selected profile without changing it or probing another installation."""
        cfg = self._cfg
        if (self._lu_preview or not identity or not root
                or cfg.get("active_installation_profile") != identity
                or cfg.get("evejs_root") != root
                or cfg.get("installation_kind") != "living_universe"
                or cfg.get("runtime_backend") != "docker_compose"
                or cfg.get("docker_control_policy") != "managed"
                or not cfg.get("lu_docker_transaction_id")):
            return False
        from src.core.lu_docker_update import DockerWorldUpdater
        from src.core.lu_docker_update_journal import read_profile_record
        from src.core.lu_installation import _check_plain

        try:
            path = Path(root)
            if not path.is_absolute() or ".." in path.parts or path.drive.startswith("\\\\"):
                return False
            for parent in reversed(path.parents):
                _check_plain(parent)
            try:
                path.lstat()
            except FileNotFoundError:
                pass
            else:
                return False
            _lu_selection_check(cfg)()
            journal = _lu_docker_journal_dir()
            record = read_profile_record(journal, identity)
            if (record is None or record.state != "ready" or record.candidate_root != path
                    or record.transaction_id != cfg["lu_docker_transaction_id"]):
                return False
            return DockerWorldUpdater(path, cfg, profile_id=identity, journal_dir=journal).can_return
        except (OSError, KeyError, TypeError, RecursionError, ValueError):
            return False

    def _open_missing_lu_review(self, identity, root):
        # This is only navigation. The update dialog separately confirms
        # the user's choice and verifies the original before restoring it.
        from src.core.application_operations import active_mutations, running_runtime_components
        if (not self._missing_lu_review(identity, root)
                or self._close_in_progress or self._lifecycle_active() or active_mutations(self)
                or "EVE clients" in running_runtime_components(self) or self._settings_page.is_dirty()
                or self._installation_bar.selector.currentData() != identity
                or self._lu_install_dialog is not None or self._lu_world_update_dialog is not None):
            return False
        self._lu_chooser_open = False
        self._switch_page_now(LU_PAGE_INDEX)
        self._refresh_lu_home()
        return True

    def _startup_installation(self):
        from src.core.discovery import installation_folder_present
        identity = self._cfg.get("startup_installation_profile")
        return next((entry for entry in self._cfg.get("installation_profiles", [])
                     if entry["id"] == identity and entry["settings"].get("evejs_root")
                     and installation_folder_present(entry["settings"]["evejs_root"])), None)

    def _build_ui(self):
        super()._build_ui()
        from src.widgets.lu_home_context import InstallationWelcome
        self._lu_welcome=InstallationWelcome(self._home_page._foreground)
        self._lu_home_choices=self._lu_welcome.choices
        self._lu_home_choices.manual_requested.connect(self._setup_existing_installation)
        self._lu_home_choices.lu_requested.connect(self._open_lu_installer)
        self._lu_home_choices.existing_lu_requested.connect(self._open_existing_lu)
        self._lu_home_choices.installation_selected.connect(self._open_home_installation)
        canvas=self._home_page._foreground.layout()
        canvas.insertStretch(0,1)
        canvas.insertWidget(1,self._lu_welcome,1)
        command_layout=self._home_page.command_column.layout()
        command_layout.insertStretch(0,1)
        navigation=QFrame();navigation.setProperty('deepSignal',True)
        navigation_row=QHBoxLayout(navigation);navigation_row.setContentsMargins(0,0,0,0)
        self._lu_back_button=QPushButton()
        set_translatable_text(self._lu_back_button, "Back to installations")
        self._lu_back_button.setProperty('class','signalSecondary');self._lu_back_button.setMinimumHeight(34)
        self._lu_back_button.setToolTip('Return to the EveJS and Living Universe choices. Your active installation stays selected.')
        self._lu_back_button.clicked.connect(self._show_installation_chooser)
        navigation_row.addWidget(self._lu_back_button)
        navigation_row.addStretch(1)
        command_layout.insertWidget(1,navigation)
        self._lu_home_context=QLabel()
        self._lu_home_context.setStyleSheet('color:#6be2f0; font-size:13px; background:transparent; border:none; padding:5px;')
        self._lu_home_context.setWordWrap(True)
        self._lu_home_context.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
        navigation_row.addWidget(self._lu_home_context,1)
        self._lu_home_strip=QFrame();self._lu_home_strip.setProperty('class','signalInstrument')
        strip=QHBoxLayout(self._lu_home_strip);strip.setContentsMargins(10,8,10,8)
        from src.widgets.update_button import UpdateButton

        self._lu_installed_version = QLabel()
        self._lu_installed_version.setWordWrap(True)
        self._lu_installed_version.setStyleSheet('color:#a7d3e1; background:transparent;')
        strip.addWidget(self._lu_installed_version, 1)
        self._lu_update_pill = UpdateButton(self)
        self._lu_update_pill.clicked.connect(self._open_lu_update_offer)
        strip.addWidget(self._lu_update_pill)
        review = QPushButton()
        set_translatable_text(review, "Update or roll back world…")
        review.setProperty("class", "signalSecondary")
        review.clicked.connect(lambda: self._open_lu_world_update())
        strip.addWidget(review)
        manage = QPushButton()
        set_translatable_text(manage, "Manage LU")
        manage.setProperty("class", "signalSecondary")
        manage.clicked.connect(lambda: self._switch_page_now(LU_PAGE_INDEX))
        strip.addWidget(manage)
        self._orbit_world_actions=(self._lu_update_pill,review,manage)
        self._home_page.command_column.layout().insertWidget(self._home_page.command_column.layout().count()-1,self._lu_home_strip)
        self._lu_page = LivingUniversePage(self)
        self._lu_open_home=QPushButton('Open LU Home')
        self._lu_open_home.clicked.connect(self._select_registered_lu)
        self._lu_page.page_header.add_action(self._lu_open_home)
        assert self._stack.addWidget(self._lu_page) == LU_PAGE_INDEX
        self._nav.btn_living_universe = NavButton('Living Universe', command_icon('living_universe'))
        if IS_LINUX:
            # This button has no badge; let Linux fallback fonts use its reserved badge space.
            self._nav.btn_living_universe.setStyleSheet(self._nav.btn_living_universe.styleSheet()+'\nQPushButton { padding-right: 8px; }')
        self._nav.nav_group.addButton(self._nav.btn_living_universe, LU_PAGE_INDEX)
        layout = self._nav.layout()
        layout.insertWidget(layout.indexOf(self._nav.btn_mods), self._nav.btn_living_universe)
        from src.core.lu_save_migration import verify_game
        from src.pages.save_migration_page import SaveMigrationPage
        from src.widgets.lu_home_context import installation_label
        self._save_migration_page = SaveMigrationPage(
            verifier=verify_game, can_start=self._can_migrate_save,
            installation_label=installation_label, parent=self,
        )
        self._save_migration_page.busy_changed.connect(self._set_save_migration_worker)
        self._save_migration_page.transfer_finished.connect(self._save_migration_finished)
        self._save_migration_page.restore_finished.connect(self._save_restore_finished)
        assert self._stack.addWidget(self._save_migration_page) == SAVE_MIGRATION_PAGE_INDEX
        self._nav.btn_save_migration = NavButton(translate_ui_phrase("Saves"), command_icon("save_migration"))
        self._nav.btn_save_migration.setStyleSheet(
            self._nav.btn_save_migration.styleSheet() + "\nQPushButton { padding-right: 8px; }"
        )
        self._nav.nav_group.addButton(self._nav.btn_save_migration, SAVE_MIGRATION_PAGE_INDEX)
        layout.insertWidget(layout.indexOf(self._nav.btn_mods), self._nav.btn_save_migration)
        for kind in ("home", "characters", "mods", "tools", "settings"):
            getattr(self._nav, f"btn_{kind}").setIcon(command_icon(kind))
        for button in self._nav.nav_group.buttons():
            button.setFixedHeight(44)
        self._lu_page.setup_requested.connect(self._setup_existing_installation)
        self._lu_page.install_requested.connect(self._open_lu_installer)
        self._lu_page.existing_requested.connect(self._open_existing_lu)
        self._lu_page.world_update_requested.connect(self._open_lu_world_update)
        self._lu_page.sandbox_requested.connect(self._edit_lu_options)
        self._lu_page.console_requested.connect(self._on_console_toggled)
        self._lu_page.scan_idle.connect(self._resume_lu_close)
        self._settings_page.check_btn.setToolTip('Check for public EveJS Launcher updates.')
        if self._lu_preview:
            self._lu_page.set_sample()

    def _create_installation_bar(self):
        from src.widgets.lu_home_context import PrototypeInstallationBar
        return PrototypeInstallationBar(self)

    def _refresh_lu_home(self):
        if not hasattr(self,'_lu_home_choices'):return
        from src.widgets.lu_home_context import installation_label,installation_kind
        cfg=self._cfg;root=cfg.get('evejs_root','')
        entry=next((e for e in cfg.get('installation_profiles',[]) if e['id']==cfg.get('active_installation_profile')),{'name':'Default','settings':cfg})
        self._lu_home_context.setText(installation_label(entry) if root else 'Choose an installation')
        chooser=self._lu_chooser_open or not bool(root)
        self._lu_home_choices.set_installations(cfg.get('installation_profiles',[]),cfg.get('active_installation_profile'))
        self._lu_welcome.setVisible(chooser)
        self._home_page.command_column.setVisible(not chooser)
        canvas=self._home_page._foreground.layout()
        canvas.setStretch(0,0 if chooser else 1)
        canvas.setStretch(1,1 if chooser else 0)
        canvas.setStretch(canvas.count()-1,0 if chooser else 1)
        for widget in (self._home_page.btn_start_servers,self._home_page.group_combo,self._home_page.btn_launch_all,self._home_page.recent_activity):widget.setVisible(not chooser)
        show_lu = bool(root) and self._lu_runtime_selected()
        self._lu_home_strip.setVisible(show_lu)
        # A registered LU world is not necessarily the active playthrough.
        allow_lu = self._lu_preview or (show_lu and not chooser)
        self._nav.btn_living_universe.setVisible(allow_lu)
        self._nav.btn_living_universe.setEnabled(allow_lu)
        self._save_migration_page.set_lu_navigation(allow_lu)
        if not allow_lu and self._stack.currentIndex() == LU_PAGE_INDEX:
            self._switch_page_now(0)
        self._tools_page.evejs_update_button.setVisible(bool(root) and not show_lu and not self._lu_preview)
        self._refresh_lu_version(Path(root) if show_lu else None)

    def _refresh_lu_version(self, root):
        from src.core.lu_world_update import read_world_version

        version = None
        if root is not None:
            try:
                version = read_world_version(root)
            except (OSError, ValueError):
                pass
        self._lu_installed_version.setText(version.label if version else 'Living Universe version unavailable')
        offer = self._lu_release_offer
        available = (offer.version if offer and version
                     and offer.is_newer_than(version.lu, version.commit) else None)
        if available != self._lu_pill_version:
            self._lu_pill_version = available
            if available:
                self._lu_update_pill.set_update_available(available)
            else:
                self._lu_update_pill.set_up_to_date()

    def _on_lu_world_release(self, offer):
        self._lu_release_offer = offer
        self._refresh_lu_home()

    def _open_lu_update_offer(self):
        if self._lu_pill_version and self._lu_release_offer:
            self._open_lu_world_update(offer=self._lu_release_offer)

    def _show_installation_chooser(self):
        # This is a view change only. Keep the selected world, groups and runtime.
        reveal = not self._lu_chooser_open and self._stack.currentIndex() == 0
        self._lu_chooser_open=True
        self._switch_page_now(0)
        self._refresh_lu_home()
        if reveal:
            self._page_reveal.start(self._home_page)

    def _open_home_installation(self,identity):
        if not self._lu_preview:
            self._activate_home_installation(identity)

    def _activate_home_installation(self, identity):
        selector=self._installation_bar.selector
        index=selector.findData(identity)
        if index<0:return
        selector.setCurrentIndex(index)  # Retain the normal guarded switch path.
        if self._cfg.get('active_installation_profile')==identity:
            on_home = self._stack.currentIndex() == 0
            self._lu_chooser_open=False
            self._switch_page_now(0)
            self._refresh_lu_home()
            if on_home:
                self._page_reveal.start(self._home_page)

    def _on_settings_saved(self,cfg):
        from src.widgets.lu_home_context import installation_kind, official_lu_installation
        installation_kind.cache_clear()
        official_lu_installation.cache_clear()
        super()._on_settings_saved(cfg)
        self._refresh_lu_home()
        if self._stack.currentIndex() == SAVE_MIGRATION_PAGE_INDEX:
            self._refresh_save_migration()

    def _switch_page_now(self, index):
        # Recheck deferred clicks and Settings continuations after profile changes.
        if index == LU_PAGE_INDEX and self._nav.btn_living_universe.isHidden():
            self._nav.set_active_page(self._stack.currentIndex())
            return
        super()._switch_page_now(index)

    def _on_page_changed(self, index):
        super()._on_page_changed(index)
        if index == LU_PAGE_INDEX:
            self._refresh_lu_context()
        elif index == SAVE_MIGRATION_PAGE_INDEX:
            self._refresh_save_migration()

    def _on_language_changed(self, code):
        super()._on_language_changed(code)
        if hasattr(self, "_save_migration_page"):
            self._save_migration_page.retranslate_ui()
            self._nav.btn_save_migration.setText(translate_ui_phrase("Saves"))

    def _make_client_launch_request(self, username, character_name, character_id=None, **kwargs):
        request = super()._make_client_launch_request(username, character_name, character_id, **kwargs)
        if request is None or IS_LINUX:
            return request
        from src.core.installation_profiles import client_profiles_root
        from src.core.profiles import PROFILES_ROOT, account_profiles_root

        base = client_profiles_root(self._cfg, PROFILES_ROOT)
        roster = tuple(account.username for account in getattr(self, "_accounts", ()))
        compact = account_profiles_root(base, username, roster, compact=True)
        if compact == base:
            return request
        previous = account_profiles_root(base, username, roster, compact=False)
        return replace(request, profiles_root=compact, previous_profiles_root=previous,
                       hide_console=request.hide_console or self._cfg.get("installation_kind") == "living_universe")

    def _refresh_save_migration(self):
        from src.core.installation_profiles import sync_active_profile
        current = sync_active_profile(self._cfg)
        self._save_migration_page.set_installations(
            current["installation_profiles"], current["active_installation_profile"]
        )

    def _can_migrate_save(self, *installations):
        if self._lu_preview or not self._check_playthrough_recovery():
            return False
        from src.core.application_operations import active_mutations, running_runtime_components
        owned = [process for process in (self._server_proc, self._market_proc)
                 if process is not None and process.poll() is None]
        dialog = self._lu_install_dialog
        if owned or active_mutations(self) or (dialog and dialog.busy):
            QMessageBox.information(self, "Save Migration",
                "Wait for the current launcher operation and stop any managed Game and Market services.")
            return False
        if "EVE clients" in running_runtime_components(self):
            QMessageBox.information(self, "Save Migration", "Close the running EVE clients before transferring.")
            return False
        from src.core.lu_docker_update import docker_update_pending

        try:
            for installation in installations:
                if (installation is not None
                        and installation.settings.get("runtime_backend") == "docker_compose"
                        and docker_update_pending(installation.root, _lu_docker_journal_dir())):
                    raise ValueError("Recover the interrupted Docker update for a selected installation before transferring.")
        except (OSError, ValueError) as error:
            QMessageBox.information(self, "Save Migration", str(error))
            return False
        return True

    def _set_save_migration_worker(self, worker):
        self._save_migration_worker = worker
        if worker is not None:
            self._cancel_data_loads()
            self._characters_page.cancel_portrait_loads(invalidate=True)
        self._set_operation_controls_busy(worker is not None)
        if worker is None:
            self._refresh_characters()

    def _save_migration_finished(self, request):
        active = Path(self._cfg.get("evejs_root", "")).resolve()
        if active in (request.source.root, request.destination.root):
            self._refresh_characters()

    def _save_restore_finished(self, installation):
        if Path(self._cfg.get("evejs_root", "")).resolve() == installation.root:
            self._refresh_characters()

    def _registered_lu(self):
        from src.widgets.lu_home_context import installation_kind, official_lu_installation
        entries=[entry for entry in self._cfg.get('installation_profiles',[])
                 if entry['settings'].get('installation_kind')=='living_universe'
                 or installation_kind(entry['settings'].get('evejs_root',''))=='living_universe']
        selected=next((entry for entry in entries
                       if entry['id']==self._cfg.get('active_installation_profile')),None)
        if selected is not None:
            return selected
        return next((entry for entry in entries
                     if official_lu_installation(entry['settings'].get('evejs_root',''))),
                    entries[0] if entries else None)

    def _refresh_lu_context(self):
        if not hasattr(self,'_lu_page'):return
        entry=self._registered_lu()
        settings=entry['settings'] if entry else {}
        update_context = None
        if (entry and entry["id"] == self._cfg.get("active_installation_profile")
                and settings.get("runtime_backend") == "docker_compose"
                and settings.get("docker_control_policy") == "managed"
                and settings.get("installation_kind") == "living_universe"
                and settings.get("evejs_root") == self._cfg.get("evejs_root")):
            update_context = (entry["id"], _lu_docker_journal_dir())
        self._lu_page.set_context(settings.get("evejs_root", ""), settings.get("runtime_backend", "native"),
                                  settings.get("docker_control_policy", ""), update_context=update_context)
        self._lu_open_home.setEnabled(entry is not None)
        if entry and entry['id']!=self._cfg.get('active_installation_profile'):
            self._lu_page.services_label.setText('Select this LU installation to view its server and market status.')

    def _select_registered_lu(self):
        entry=self._registered_lu()
        if entry:
            self._open_home_installation(entry['id'])

    def _set_runtime_page_roots(self, root):
        super()._set_runtime_page_roots(root)
        if hasattr(self, '_lu_page'):
            self._refresh_lu_context()

    def _apply_runtime_snapshot(self, snapshot):
        super()._apply_runtime_snapshot(snapshot)
        if not hasattr(self, '_lu_page'):
            return
        self._refresh_lu_context()
        entry=self._registered_lu()
        if entry and entry['id']==self._cfg.get('active_installation_profile'):
            self._lu_page.set_snapshot(snapshot)
        self._refresh_lu_home()
        if self._lu_preview:
            for button in self._nav.nav_group.buttons():
                button.setEnabled(button is self._nav.btn_living_universe)
            for button in (self._nav.btn_server, self._nav.btn_market, self._nav.btn_kill_all):
                button.setEnabled(False)

    def _setup_existing_installation(self, root_hint=None):
        if self._lu_preview:
            return
        reason = setup_rejection(self._installation_bar)
        if reason:
            QMessageBox.information(self, 'Installation setup', reason)
            return
        from src.wizard import SetupWizard
        from src.core.client_copy import client_copy_sources
        before = config.load()
        copy_sources = client_copy_sources(before, 'living_universe')
        wizard = SetupWizard(lu_client_sources=copy_sources, registration_only=True)
        wizard.setWindowTitle('Existing installation setup - EveJS')
        if root_hint:
            wizard._path_input.setText(root_hint)
        try:
            if wizard.exec() != QDialog.DialogCode.Accepted:
                return
            candidate = wizard.registration_settings
        finally:
            wizard.deleteLater()

        from src.core.installation_profiles import add_profile, select_profile, fresh_launch_settings
        from src.core.discovery import installation_folder_present
        try:
            # The modal can stay open through a drive reconnect, a service
            # startup or a registry edit. Never restore an old snapshot over it.
            current = config.load()
            for key in ("installation_profiles", "active_installation_profile", "startup_installation_profile"):
                if current.get(key) != before.get(key) or self._cfg.get(key) != before.get(key):
                    raise ValueError("The playthrough list changed. Reopen setup.")
            if not candidate or not installation_folder_present(candidate.get("evejs_root")):
                raise ValueError("The selected folder is no longer available.")
            target = Path(candidate["evejs_root"]).resolve(strict=True)
            existing = next((entry for entry in current["installation_profiles"]
                             if entry["settings"].get("evejs_root")
                             and Path(entry["settings"]["evejs_root"]).resolve() == target), None)
            if existing:
                if existing["settings"].get("installation_kind") == "living_universe":
                    raise ValueError("Open this playthrough from Living Universe.")
                result = select_profile(current, existing["id"])
            else:
                name, number = "My EveJS", 2
                names = {entry["name"].casefold() for entry in current["installation_profiles"]}
                while name.casefold() in names:
                    name, number = f"My EveJS {number}", number + 1
                added = add_profile(current, name, {**candidate, **fresh_launch_settings()})
                result = select_profile(added, added["installation_profiles"][-1]["id"])
            reason = setup_rejection(self._installation_bar)
            if reason or self._close_in_progress:
                if reason:
                    QMessageBox.information(self, "Installation setup", reason)
                return
            config.save(result)
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            QMessageBox.warning(self, "Installation registration", "Your previous installations were kept. " + str(error))
            return
        self._lu_chooser_open = False
        self._on_settings_saved(result)
        self._settings_page.load_settings()
        self._installation_bar.refresh()
        self._switch_page_now(0)

    def _pause_world_reads(self):
        # The updater may temporarily replace or restore the active GameStore.
        # This includes the first launcher restart after a crash.
        if self._lu_world_update_dialog is not None:
            return True
        cfg = self._cfg
        root = cfg.get("evejs_root")
        if (not root or cfg.get("runtime_backend") == "docker_compose"
                or cfg.get("installation_kind") != "living_universe"):
            return False
        from src.core.lu_world_update import recovery_pending
        try:
            return Path(root).is_dir() and recovery_pending(Path(root))
        except (OSError, ValueError):
            return True

    def _refresh_characters(self):
        if not self._pause_world_reads():
            return super()._refresh_characters()

    def _on_character_selected(self, username, character_name, character_id):
        if not self._pause_world_reads():
            return super()._on_character_selected(username, character_name, character_id)

    def _edit_lu_options(self, focus=0):
        from src.widgets.lu_offline_dialog import edit
        edit(self, focus)

    def _open_lu_world_update(self, *, offer=None, advanced=False):
        if self._lu_preview or self._lu_world_update_dialog is not None:
            return
        entry = self._registered_lu()
        if entry is None or entry['id'] != self._cfg.get('active_installation_profile'):
            QMessageBox.information(self, 'Update Living Universe',
                                    'Open this Living Universe installation first, then return to the Living Universe tab.')
            return
        from src.core.application_operations import active_mutations
        from src.core.lu_world_update import LUWorldUpdater
        from src.widgets.lu_world_update_dialog import LUWorldUpdateDialog

        if self._data_load_active() or active_mutations(self) or self._lu_install_dialog is not None:
            QMessageBox.information(self, 'Update Living Universe', 'Finish the current launcher operation first.')
            return
        if not advanced:
            from src.ui.lu_batch_controller import BatchController
            BatchController(self).open()
            return
        try:
            root = Path(self._cfg['evejs_root'])
            def identity():
                cfg = self._cfg
                folder = Path(cfg['evejs_root'])
                try:
                    if self._docker_mode() and cfg.get("lu_docker_transaction_id"):
                        import stat
                        info = folder.lstat()
                        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                            raise ValueError("The saved Docker selection could not be confirmed.")
                    else:
                        info = folder.stat()
                except FileNotFoundError:
                    # Only a journal-backed return can work without a candidate directory.
                    if not self._docker_mode() or not cfg.get("lu_docker_transaction_id"):
                        raise
                    folder_id = (None, None)
                else:
                    folder_id = (info.st_dev, info.st_ino)
                return (
                    cfg.get('active_installation_profile'), str(folder), *folder_id,
                    getattr(self, '_settings_generation', 0), getattr(self, '_monitor_generation', 0),
                    *(cfg.get(key) for key in ('runtime_backend', 'installation_kind', 'docker_compose_file',
                        'docker_control_policy', 'docker_project_name', 'lu_docker_previous_root',
                        'lu_docker_previous_image', 'lu_docker_transaction_id')),
                )

            original = identity()

            def current():
                try:
                    valid = (not getattr(self, '_close_in_progress', False)
                             and self._lu_world_update_dialog is dialog and identity() == original)
                except (KeyError, OSError, TypeError, ValueError):
                    valid = False
                if not valid:
                    dialog._show_status('The installation selection changed during the update. The current profile was kept.')
                return valid

            def permitted(*, recovering=False):
                if not current() or not self._can_change_lu_world(recovering=recovering):
                    return False
                if recovering:
                    try:
                        updater.confirm_persisted_selection()
                    except (OSError, ValueError):
                        dialog._show_status("Restart the launcher to reload the saved selection and check its recovery status.")
                        return False
                return True

            if self._docker_mode():
                from src.core.lu_docker_update import DockerWorldUpdater
                from src.widgets.lu_world_update_dialog import LUDockerUpdateDialog

                updater = DockerWorldUpdater(
                    root, dict(self._cfg), profile_id=entry['id'], journal_dir=_lu_docker_journal_dir(),
                )
                updater.confirm_persisted_selection = _lu_selection_check(self._cfg)
                if original[2] is None and not updater.can_return:
                    raise ValueError("The saved Docker selection could not be confirmed.")
                dialog = LUDockerUpdateDialog(
                    updater, can_change=permitted,
                    can_recover=lambda: permitted(recovering=True),
                    activate=lambda change: self._activate_lu_docker_world(
                        entry['id'], root, change, updater=updater,
                    ),
                    parent=self,
                )
            else:
                updater = LUWorldUpdater(root, self._cfg.get('runtime_backend', 'native'))
                dialog = LUWorldUpdateDialog(
                    updater, can_change=permitted,
                    check_status_on_open=True, parent=self,
                )
                from src.core.lu_batch import rollback_available, restore_native
                if rollback_available(self._cfg):
                    original_settings = config.load()
                    dialog.previous_installation = lambda: restore_native(original_settings)
                    dialog._render()
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(self, 'Update Living Universe', str(error))
            return
        dialog.selection_current = current
        self._lu_world_update_dialog = dialog
        self._cancel_data_loads()
        dialog.finished.connect(self._lu_world_update_closed)
        dialog.open()
        if offer is not None:
            dialog.review_github_offer(offer)

    def _activate_lu_docker_world(self, profile, previous_root, change, *, updater=None):
        from src.core.installation_profiles import sync_active_profile
        from src.core.lu_shared_settings import shared_source_move

        saved = config.load()
        if (saved.get('active_installation_profile') != profile
                or Path(saved.get('evejs_root', '')) != previous_root):
            raise ValueError('The installation selection changed during the update. The current profile was kept.')
        expected = getattr(updater, "settings", None)
        selection = _DOCKER_SELECTION
        if (not isinstance(expected, dict) or updater.profile_id != profile
                or expected.get("runtime_backend") != "docker_compose"
                or expected.get("docker_control_policy") != "managed"
                or expected.get("installation_kind") != "living_universe"
                or any(saved.get(key) != expected.get(key) for key in selection)):
            raise ValueError('The installation selection changed during the update. The current profile was kept.')
        change = dict(change)
        if "shared_settings_source" in change:
            raise ValueError("The saved Docker selection could not be confirmed.")
        returning = 'lu_recovery_return' in change
        return_id = change.pop('lu_recovery_return', None)
        transaction_id = change.get('lu_docker_transaction_id', '')
        if returning:
            import re
            from src.core.lu_docker import COMPOSE_NAME, _project

            root = Path(expected.get("lu_docker_previous_root", ""))
            approved = {
                "evejs_root": str(root), "docker_compose_file": str(root / COMPOSE_NAME),
                "docker_project_name": _project(root), "lu_source_mode": "downloaded",
                "lu_docker_previous_root": "", "lu_docker_previous_image": "",
                "lu_docker_transaction_id": "",
            }
            if (not isinstance(return_id, str) or not re.fullmatch("[0-9a-f]{32}", return_id)
                    or return_id != expected.get("lu_docker_transaction_id")
                    or not root.is_absolute() or root == previous_root or root.parent != previous_root.parent
                    or change != approved or saved.get("installation_profile_error")
                    or "lu_recovery_return" in saved):
                raise ValueError("The saved Docker selection could not be confirmed.")
            updater.validate_return(root, return_id)
        else:
            root = Path(change["evejs_root"])
        if transaction_id:
            updater.validate_activation(root, transaction_id)
        elif root != Path(expected.get("lu_docker_previous_root", "")) or not root.is_absolute():
            raise ValueError('The installation selection changed during the update. The current profile was kept.')
        # Verification may touch the disk for some time. Retain any unrelated newer settings too.
        if config.load() != saved:
            raise ValueError('The installation selection changed during the update. The current profile was kept.')
        source_change = shared_source_move(saved, previous_root, root)
        proposed = {**saved, **change, **source_change, 'lu_docker_transaction_id': transaction_id}
        updated = sync_active_profile(proposed)
        before_switch = _lu_selection_check(expected)
        after_switch = _lu_selection_check(proposed)
        before_switch()
        config.save(updated)

        notice = None
        if returning:
            try:
                persisted = config.load()
                if (persisted.get("installation_profile_error")
                        or "lu_recovery_return" in persisted
                        or any(persisted.get(k) != updated.get(k) for k in selection)
                        or persisted.get("installation_profiles") != updated["installation_profiles"]):
                    raise ValueError("The saved Docker selection could not be confirmed.")
            except (OSError, ValueError) as error:
                raise ValueError("Restart the launcher to reload the saved selection and check its recovery status.") from error
            try:
                after_switch()
                updater.confirm_persisted_selection = after_switch
                updater.finalize_return(Path(persisted["evejs_root"]), return_id)
            except (OSError, ValueError):
                log.warning("Original Docker profile saved before recovery finalization", exc_info=True)
                notice = "Reopen Update Living Universe and select Recover to finish recording this switch."
            updated = persisted
        elif transaction_id:
            try:
                persisted = config.load()
                if (persisted.get('active_installation_profile') != profile
                        or Path(persisted.get('evejs_root', '')) != root
                        or persisted.get('lu_docker_transaction_id') != transaction_id):
                    raise ValueError('The saved Docker selection could not be confirmed.')
                after_switch()
                updater.confirm_persisted_selection = after_switch
                updater.finalize_activation(root, transaction_id)
            except (OSError, ValueError):
                log.warning('Docker profile saved before update record finalization', exc_info=True)
                notice = 'Reopen Update Living Universe and select Recover to finish recording this switch.'
        try:
            self._on_settings_saved(updated)
            self._settings_page.load_settings()
            self._installation_bar.refresh()
            self._refresh_lu_context()
        except (OSError, ValueError, RuntimeError):
            log.warning('Docker profile saved before the launcher view could refresh', exc_info=True)
            return 'Restart the launcher to reload the saved selection and check its recovery status.'
        return notice

    def _can_change_lu_world(self, *, recovering=False):
        from src.core.application_operations import active_mutations, running_runtime_components

        running = running_runtime_components(self)
        if (self._data_load_active() or active_mutations(self, exclude=('lu_world_update',))
                or self._lu_install_dialog is not None):
            QMessageBox.information(self, 'Update Living Universe', 'Finish the current launcher operation first.')
            return False
        if not recovering and ('Game' in running or 'Market' in running):
            QMessageBox.information(self, 'Update Living Universe',
                                    'Stop Game and Market for this installation before changing its files.')
            return False
        if self._docker_mode() and 'EVE clients' in running:
            QMessageBox.information(self, 'Update Living Universe', 'Close the running EVE clients before updating.')
            return False
        return True

    def _lu_world_update_closed(self):
        dialog, self._lu_world_update_dialog = self._lu_world_update_dialog, None
        if dialog is not None and not getattr(self, "_close_in_progress", False):
            if getattr(dialog, "restored_installation", False):
                self._on_settings_saved(config.load())
                self._settings_page.load_settings()
                self._installation_bar.refresh()
            if dialog.next_page == "home":
                self._switch_page(0)
            elif dialog.next_page == "migration":
                self._open_lu_installer(migration=dialog.updater.root, archive=dialog.local_archive)
        if dialog is not None:
            dialog.deleteLater()
        self._lu_page.refresh()
        self._refresh_lu_home()
        self._refresh_characters()


    def _open_lu_installer(self, *, migration=None, archive=None):
        if self._lu_preview:
            return
        if self._lu_install_dialog is not None:
            self._lu_install_dialog.show()
            self._lu_install_dialog.raise_()
            return
        reason = setup_rejection(self._installation_bar)
        if reason:
            QMessageBox.information(self, 'Living Universe setup', reason)
            return
        from src.widgets.lu_install_wizard import LUInstallWizard
        from src.core.lu_inputs import InstallationInputs, living_universe_clients, regular_evejs_clients
        from src.core.client_copy import client_copy_sources
        client_selection = ""  # A fresh world must never suggest the active client as a patch target.
        source = InstallationInputs(
            base_root=str(self._cfg.get("lu_base_files", "")),
            client_path=str(client_selection),
            regular_evejs_clients=regular_evejs_clients(self._cfg),
            living_universe_clients=living_universe_clients(self._cfg),
        )
        from src.core.edition_clients import choices
        from src.core.lu_setup_pair import BUILD
        candidates = tuple(c for c in choices(self._cfg, True) if c.build == BUILD)
        from src.core import lu_pending
        paused = lu_pending.pending()
        if migration and paused:
            QMessageBox.information(self, "Living Universe setup",
                                    "Finish or discard the paused setup before starting a migration.")
            return
        dialog=LUInstallWizard(self, inputs=source, copy_sources=client_copy_sources(self._cfg, 'evejs'),
                               clients=candidates, paused=paused)
        if paused:
            try:
                dialog.restore_pending()
            except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as error:
                dialog.deleteLater()
                if QMessageBox.question(self, "Living Universe setup",
                        f"Cannot resume this setup. {str(error)[:250]}\n\nForget the saved step? "
                        "All server and client files will stay in place.",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                    try:
                        lu_pending.file().unlink(missing_ok=True)
                    except OSError as exc:
                        QMessageBox.warning(self, "Living Universe setup", str(exc))
                return
        if migration:
            dialog.prepare_migration(migration, archive)
        self._lu_install_dialog=dialog
        baseline = config.load().get("installation_profiles")
        dialog.register_public = lambda: self._register_public(dialog, baseline)
        dialog.finished.connect(self._lu_installer_finished)
        dialog.open()

    def _register_public(self, dialog, baseline):
        from pathlib import Path
        from src.core.installation_profiles import add_profile, select_profile, WORLD_DEFAULTS, fresh_launch_settings
        from src.core.discovery import resolve_client_tq_path
        from src.core.lu_installation import load_download
        from src.core.public_context import check_location
        from src.core.public_install import require
        root = dialog.target
        before = config.load()
        require(before.get("installation_profiles") == baseline, "The playthrough list changed. Reopen setup.")
        require(dialog.setup_succeeded and load_download(root) == dialog.download)
        check_location(root)
        settings = dict(WORLD_DEFAULTS)
        settings.update(fresh_launch_settings())
        client = dialog.inputs.client_path
        settings.update(evejs_root=str(root), client_path=str(resolve_client_tq_path(client) or client),
                        runtime_backend="native", installation_kind="living_universe", lu_source_mode="downloaded")
        if dialog.backend == "docker":
            require(dialog.docker_settings and dialog.docker_settings["runtime_backend"] == "docker_compose")
            settings.update(dialog.docker_settings)
        elif IS_LINUX:
            from src.core.linux_installation import imported_settings
            settings.update(imported_settings(str(root)))
            settings['linux_setup_root'] = client
        else:
            from src.core.lu_inputs import verify_prepared_install
            verify_prepared_install(root,dialog.inputs)
        names = {p["name"].casefold() for p in (baseline or [])}
        name = "Living Universe"
        n = 1
        while name.casefold() in names:
            n += 1
            name = f"Living Universe {n}"
        added = add_profile(before, name, settings)
        result = select_profile(added, added["installation_profiles"][-1]["id"])
        config.save(result)
        self._lu_chooser_open = False
        self._on_settings_saved(result)
        self._settings_page.load_settings()
        self._installation_bar.refresh()
        self._switch_page_now(0)

    def _register_lu_installation(self, root, client, base_files="", *, source_mode="downloaded",
                                  docker_settings=None, reviewed=None, registry=None):
        from src.core.lu_setup_hold import recheck_link, link_available, platform_binding, LinkLine, link_feedback
        from src.core.installation_profiles import add_profile, select_profile, WORLD_DEFAULTS
        try:
            recheck_link(root, client, source_mode=source_mode, docker_settings=docker_settings, reviewed=reviewed)
            reason = setup_rejection(self._installation_bar)
            if reason or self._close_in_progress:
                return LinkLine("closing" if self._close_in_progress else "busy")
            from src.core.lu_docker_link import DockerReview
            docker = isinstance(reviewed, DockerReview)
            before = link_available(self._cfg, registry, root, docker=docker)
            from src.core.edition_clients import reject_other_edition
            reject_other_edition(before, client, True)
            settings = dict(WORLD_DEFAULTS, evejs_root=root, client_path=client, runtime_backend="native",
                            installation_kind="living_universe", lu_source_mode="existing")
            if docker:
                settings.update(reviewed.settings(before))
            elif IS_LINUX:
                binding = platform_binding(root, client)
                if binding != reviewed[-1]:
                    return LinkLine("linuxCheck")
                settings.update(dict(binding[0]))
            names = {entry["name"].casefold() for entry in before["installation_profiles"]}
            name, number = "Living Universe", 2
            while name.casefold() in names:
                name, number = f"Living Universe {number}", number + 1
            added = add_profile(before, name, settings)
            result = select_profile(added, added["installation_profiles"][-1]["id"])
            if result["installation_profiles"][:-1] != before["installation_profiles"]:
                return LinkLine("stale")
            # No nested event loop, installer dispatch or edit to any prior row.
            recheck_link(root, client, source_mode=source_mode, docker_settings=docker_settings, reviewed=reviewed)
            link_available(self._cfg, registry, root, docker=docker)
            try:
                config.save(result)
            except OSError:
                return LinkLine("save")
        except (ValueError, OSError, KeyError, TypeError, RuntimeError) as error:
            return link_feedback(error)
        self._lu_chooser_open = False
        try:
            self._on_settings_saved(result)
            self._settings_page.load_settings()
            self._installation_bar.refresh()
            self._switch_page_now(0)
        except (ValueError, OSError, RuntimeError):
            QMessageBox.warning(self, LinkLine("title"), LinkLine("refresh"))
        return True

    def _open_existing_lu(self):
        from src.core.lu_setup_hold import LinkLine, link_feedback
        if self._lu_preview:
            return
        reason = setup_rejection(self._installation_bar)
        if reason:
            QMessageBox.information(self, LinkLine("title"), LinkLine("busy"))
            return
        from src.widgets.lu_existing_dialog import ExistingLUDialog
        from src.core.lu_setup_hold import registry_review, link_available
        try:
            registry, _ = registry_review(self._cfg)
        except ValueError as error:
            QMessageBox.warning(self, LinkLine("title"), link_feedback(error))
            return
        from src.core.edition_clients import choices
        dialog = ExistingLUDialog(self, client="", clients=choices(self._cfg, True))
        dialog.check_folder = lambda root: link_available(self._cfg, registry, root, docker=dialog.docker.isChecked())
        dialog.register_selection = lambda root, client, reviewed: self._register_lu_installation(
            root, client, source_mode="existing", reviewed=reviewed, registry=registry)
        dialog.exec()
        previous = dialog.public_source
        dialog.deleteLater()
        if previous is not None:
            self._open_lu_installer()
            if self._lu_install_dialog:
                page = self._lu_install_dialog.destination_page
                page.previous_world = previous
                page.path_edit.setText(str(previous.with_name(previous.name + "-Public")))
                page.use_existing.setChecked(True)

    def _lu_installer_finished(self):
        dialog, self._lu_install_dialog = self._lu_install_dialog, None
        if dialog is not None:
            dialog.deleteLater()

    def _lu_runtime_selected(self, root=None):
        from src.core.lu_authors import lu_source_registration
        selected_root=str(self._cfg.get('evejs_root',''))
        target=selected_root if root is None else str(root)
        return ((target==selected_root and self._cfg.get('installation_kind')=='living_universe')
                or lu_source_registration(target) is not None)

    def _stack_requires_market(self):
        return self._lu_runtime_selected()

    def _native_start_message(self, error):
        from src.core.lu_authors import _RUNTIME_CHANGED
        # Only the local guard's own constant. Never format arbitrary exceptions.
        if type(error) is ValueError and len(error.args) == 1 and error.args[0] is _RUNTIME_CHANGED:
            return _RUNTIME_CHANGED
        return super()._native_start_message(error)

    def _native_service_start_options(self):
        binding = getattr(self, '_native_start_binding', None)
        options = {}
        if binding is not None:
            from src.core.lu_authors import verify_native_selection, _RUNTIME_CHANGED
            source, profile = binding
            if profile != self._cfg.get('active_installation_profile'):
                raise ValueError(_RUNTIME_CHANGED)
            verify_native_selection(self._cfg.get('evejs_root'), source, self._lu_runtime_selected())
            options['native_selection'] = source
        if not self._lu_runtime_selected():
            return options
        market=self._market_proc
        return {**options, 'market_readiness_timeout_sec':240,
                'check_lu_pair': True,
                'existing_market_process':market if market is not None and market.poll() is None else None}

    def _native_market_preflight(self, root):
        from src.core.lu_authors import effective_lu_source_mode
        if self._lu_runtime_selected(root) and effective_lu_source_mode(self._cfg,str(root))!='existing':
            from src.core.lu_installation import prepare_market
            from pathlib import Path
            if IS_LINUX:
                from src.core.linux_installation import LinuxInstallation
                LinuxInstallation.load(root).verified_market_binary()
            else:
                prepare_market(Path(root))
        return super()._native_market_preflight(root)

    def _begin_docker_lifecycle(self, action, **kwargs):
        from src.core.runtime.docker_controller import DockerLifecycleAction

        stopping = {DockerLifecycleAction.STOP_ALL, DockerLifecycleAction.STOP_GAME, DockerLifecycleAction.STOP_MARKET}
        if action not in stopping and self._cfg.get('evejs_root'):
            from src.core.lu_docker_update import docker_update_pending

            try:
                if self._lu_world_update_dialog is not None and self._lu_runtime_selected():
                    raise ValueError('Close the Living Universe update window first.')
                if docker_update_pending(Path(self._cfg['evejs_root']), _lu_docker_journal_dir()):
                    raise ValueError('Recover the interrupted Docker update from the Living Universe tab first.')
                if self._lu_runtime_selected():
                    from src.core.lu_client_guard import check_start
                    check_start(self._cfg)
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, 'Living Universe update', str(error))
                return False
        return super()._begin_docker_lifecycle(action, **kwargs)

    def _start_service_sequence(self, **kwargs):
        if self._save_migration_worker is not None or self._lu_world_update_dialog is not None:
            return False
        from src.core.lu_authors import native_selection, _RUNTIME_CHANGED
        try:
            source = native_selection(self._cfg.get('evejs_root'))
            profile = self._cfg.get('active_installation_profile')
            if source[-1] != self._lu_runtime_selected():
                raise ValueError(_RUNTIME_CHANGED)
        except ValueError as error:
            QMessageBox.warning(self, 'Installation', self._native_start_message(error))
            return False
        if source[-1]:
            from src.core.lu_numbered_receipt import verify_managed, snapshot
            from pathlib import Path
            try:
                from src.core.lu_authors import effective_lu_source_mode
                from src.core.lu_installation import resolve_linux_parent
                from src.core.lu_world_update import recovery_pending
                root = resolve_linux_parent(Path(self._cfg['evejs_root']))
                if recovery_pending(root):
                    raise ValueError('An LU update or restore was interrupted. Recover it from the Living Universe tab first.')
                from src.core.lu_client_guard import check_start
                check_start(self._cfg)
                if effective_lu_source_mode(self._cfg) == 'existing':
                    from src.core.lu_authors import validate_existing_lu
                    validate_existing_lu(str(root), self._cfg.get('client_path', ''))
                    snapshot(root)  # Existing can also point to a managed folder.
                else:
                    verify_managed(root)
            except (OSError,ValueError,KeyError,TypeError) as error:
                QMessageBox.warning(self,'Living Universe source',str(error))
                return False
            owns_game=self._server_process_alive()
            owns_market=self._market_proc is not None and self._market_proc.poll() is None
            if ((self._native_game_running() and not owns_game)
                    or (self._is_market_running() and not owns_market)):
                QMessageBox.warning(self,'Living Universe service ownership',
                    'An EveJS server or market is running outside this installation. '
                    'Stop it from its owner before starting LU. No process was stopped or adopted.')
                return False
            if kwargs.get('start_game'):
                kwargs['start_market']=not owns_market
        previous = getattr(self, '_native_start_binding', None)
        self._native_start_binding = (source, profile)
        try:
            return super()._start_service_sequence(**kwargs)
        finally:
            self._native_start_binding = previous

    # Preview windows cannot check or install updates. The real edition uses
    # the existing worker lifecycle, using separate public launcher and world feeds.
    def _create_update_checker(self):
        checker = super()._create_update_checker()
        checker.check_world = self._lu_runtime_selected()
        checker.world_release_found.connect(self._on_lu_world_release)
        return checker

    def _start_automatic_update_check(self):
        if not self._lu_preview:
            return super()._start_automatic_update_check()

    def _start_update_checker(self, checker):
        if not self._lu_preview:
            return super()._start_update_checker(checker)

    def _apply_update_settings(self):
        if self._lu_preview:
            self._update_timer.stop()
        else:
            return super()._apply_update_settings()

    def _on_manual_update_check(self):
        if not self._lu_preview:
            return super()._on_manual_update_check()

    def _on_check_failed_from_settings(self,error):
        super()._on_check_failed_from_settings(error)
        QMessageBox.warning(self,'EveJS updates',error)

    def _on_update_clicked(self):
        if not self._lu_preview:
            return super()._on_update_clicked()

    def _begin_update_install(self):
        if not self._lu_preview:
            return super()._begin_update_install()

    def _start_all_servers(self):
        if not self._lu_preview:
            return super()._start_all_servers()

    def _on_server_toggle(self):
        if not self._lu_preview:
            return super()._on_server_toggle()

    def _on_market_toggle(self):
        if not self._lu_preview:
            return super()._on_market_toggle()

    def _start_server(self):
        if not self._lu_preview:
            return super()._start_all_servers() if self._lu_runtime_selected() else super()._start_server()

    def _start_market(self):
        if not self._lu_preview:
            return super()._start_all_servers() if self._lu_runtime_selected() else super()._start_market()

    def _begin_lifecycle_worker(self, worker, completed_handler):
        # The Monitor holds Market open. Close it before stopping Market or
        # checking a stopped world for the next start. Keep Game-only stops independent.
        monitor = getattr(self, "_lu_monitor", None)
        if monitor is not None and getattr(worker, "changes_market", False):
            worker.monitor_closed = monitor.release_market()
        return super()._begin_lifecycle_worker(worker, completed_handler)

    def _stop_all_servers(self):
        if not self._lu_preview:
            return super()._stop_all_servers()

    def _stop_server(self):
        if not self._lu_preview:
            return super()._stop_all_servers() if self._lu_runtime_selected() else super()._stop_server()

    def _stop_market(self):
        if not self._lu_preview:
            return super()._stop_all_servers() if self._lu_runtime_selected() else super()._stop_market()

    def closeEvent(self, event):
        if self._lu_world_update_dialog is not None:
            event.ignore()
            self._lu_world_update_dialog.raise_()
            return
        if self._save_migration_worker is not None:
            event.ignore()
            return
        dialog = self._lu_install_dialog
        if dialog and dialog.download and not dialog._setup_started and not dialog.busy:
            dialog.reject()
            if self._lu_install_dialog is not None:
                event.ignore()
                return
        if self._lu_install_dialog is not None and self._lu_install_dialog.busy:
            event.ignore()
            self._lu_install_dialog.show()
            self._lu_install_dialog.raise_()
            return
        monitor = getattr(self, '_lu_monitor', None)
        if monitor is not None and monitor.begin_close():
            event.ignore()
            return
        if self._lu_page.scan_active:
            self._lu_page.begin_close()
            event.ignore()
            self._lu_close_pending = True
            return
        super().closeEvent(event)

    def _resume_lu_close(self):
        if self._lu_close_pending:
            self._lu_close_pending = False
            self._lu_page._closing = False
            QTimer.singleShot(0, self.close)
