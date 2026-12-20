"""Mod update UI orchestration using the existing reserved mod worker."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import logging
import time
from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QDialog
from src.i18n import translate_ui_phrase as tr
from src.core.application_operations import active_mutations
from src.core.discovery import MISSING_INSTALLATION, installation_folder_present
from src.core.mod_inventory import ModInventory, folder_key
from src.core.mod_review_target import Review
from src.core.local_mod_packages import LocalModPackages
from src.core.mod_loader_state import resolve_loader_state
from src.core.mod_manifest import ActivationKind
from src.core.managed_mod_update import host_helper
from src.core.managed_market_update import eligible as market_helper
from src.core.mod_update_source import check_update
from src.core.mod_evejs_compatibility import installed_evejs_version
from src.core.mod_updates import install_release, pending_updates, recover_update, review_host_update, supports_docker_package_update
from src.core.overview_patch import is_eve_client_running
from src.core.service_status import RuntimeBackend
from src.widgets.localized_dialogs import LocalizedMessageBox as QMessageBox
from src.widgets.mod_update_dialog import ModUpdateDialog

log = logging.getLogger(__name__)
DOCKER_UPDATE_UNAVAILABLE = 'This mod does not support in-launcher Docker updates.'



UPDATE_CHANGED = 'The selected installation, mod or update changed. Refresh Mods and review the update again.'


def _reviewed_paths(context, mod):
    """Cheap identity checks on the UI thread. Leave package scans to the worker."""
    def identity(path, *, folder=False):
        if path is None:
            raise ValueError(UPDATE_CHANGED)
        resolved = path.resolve(strict=True)
        info = resolved.stat()
        if not info.st_ino or (resolved != path or resolved.is_dir() != folder):
            raise ValueError(UPDATE_CHANGED)
        content = () if folder else (info.st_size, info.st_mtime_ns)
        return resolved, info.st_dev, info.st_ino, content

    entries = [identity(mod.path, folder=True), identity(mod.manifest_path)]
    if context.client_root is not None:
        entries.append(identity(context.client_root, folder=True))
    if mod.activation_kind is ActivationKind.LOADER_RENAME:
        state = resolve_loader_state(mod.path, root=context.evejs_root)
        entries.append(identity(state.selected_path))
    return tuple(entries)


class ModUpdateController(QObject):
    def __init__(self, coordinator):
        super().__init__(coordinator)
        self.host = coordinator
        self.offers = {}
        self.checked = {}
        self.pending = []
        self.checked_roots = set()
        self._missing_root = None
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(60_000)
        self.poll_timer.timeout.connect(self.check)
        self.poll_timer.start()

    def attach(self, page):
        page.check_updates_requested.connect(lambda: self.check(manual=True))
        page.update_mod_requested.connect(self.update)
        page.recover_update_requested.connect(self.recover)
        page.runtime_context_changed.connect(self.refresh_offers)

    def key(self, mod):
        version = self.host._page._inventory.evejs_version
        return (str(mod.evejs_root), str(mod.path), mod.version, repr(mod.api_descriptor), version,
                self.host._page._runtime_backend if (host_helper(mod.api_descriptor) or market_helper(mod.api_descriptor)) else None)

    def inventory_ready(self):
        self._missing_root = None
        page = self.host._page
        page.recover_update_btn.setVisible(page._inventory.update_recovery_pending)
        self.refresh_offers()
        QTimer.singleShot(0, self.check)

    def refresh_offers(self):
        for row in self.host._page._rows:
            self.show_offer(row)
        self.update_badge()

    def _offer_blocked_reason(self, mod):
        page = self.host._page
        if not page._can_mutate():
            return page._disabled_reason()
        if (page._runtime_backend is RuntimeBackend.DOCKER_COMPOSE
                and mod.activation_kind is not ActivationKind.CLIENT_PACKAGE
                and not supports_docker_package_update(mod.api_descriptor, self.offers.get(self.key(mod)))):
            return DOCKER_UPDATE_UNAVAILABLE
        return ''

    def show_offer(self, row):
        offer = self.offers.get(self.key(row.mod))
        reason = self._offer_blocked_reason(row.mod) if offer else ''
        row.show_update_offer(offer.version if offer else '', blocked_reason=reason)

    def update_badge(self):
        navigation = getattr(getattr(self.host, 'window', None), '_nav', None)
        if navigation is not None:
            count = sum(self.key(mod) in self.offers and not self._offer_blocked_reason(mod)
                        for mod in self.host._page.mods())
            navigation.set_mod_update_count(count)

    def skip_missing(self, *, manual=False):
        page = self.host._page
        root = page._evejs_root
        if installation_folder_present(root):
            return False
        self._missing_root = root
        self.checked_roots.discard(root)
        self.pending = []
        for cache in (self.offers, self.checked):
            for key in tuple(cache):
                if key[0] == root:
                    cache.pop(key)
        page._mod_runtime_snapshot = None
        page.show_inventory(ModInventory(root, registry_error=tr(MISSING_INSTALLATION)))
        page.recover_update_btn.setVisible(False)
        self.update_badge()
        if manual:
            QMessageBox.warning(self.host.window, tr('Mod update'), tr(MISSING_INSTALLATION))
        return True

    def check(self, *, manual=False):
        host, page = self.host, self.host._page
        if (host._token is not None or not page or not page._evejs_root
                or active_mutations(host.window)
                or getattr(host, '_guided_import_pending', None) is not None
                or getattr(host.window, '_close_in_progress', False)):
            return
        if self.skip_missing(manual=manual):
            return
        if page._inventory.root != page._evejs_root or self._missing_root == page._evejs_root:
            host.refresh()
            return
        mods = [mod for mod in page.mods() if mod.valid and mod.api_descriptor and mod.api_descriptor.updates]
        # Descriptor contains author dictionaries, so use an immutable repr key.
        due = [mod for mod in mods if manual or time.monotonic() - self.checked.get(self.key(mod), -3601) > 3600]
        if not due and not manual and page._evejs_root in self.checked_roots:
            return
        root = page._evejs_root
        backend = page._runtime_backend
        def operation():
            if not installation_folder_present(root):
                return None
            try:
                return query()
            except OSError:
                if installation_folder_present(root):
                    raise
                return None
        def query():
            evejs_version = installed_evejs_version(root)
            def one(mod):
                try:
                    options = {'managed_host': True} if backend is RuntimeBackend.DOCKER_COMPOSE and (host_helper(mod.api_descriptor) or market_helper(mod.api_descriptor)) else {}
                    return mod, check_update(mod.api_descriptor.updates, mod.version,
                        evejs_version=evejs_version, expected_mod_id=mod.id, **options), ''
                except Exception as exc:
                    return mod, None, str(exc)
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(one, due))
            return (results, pending_updates(root)) if installation_folder_present(root) else None
        def present(result):
            if root != page._evejs_root or backend != page._runtime_backend:
                return
            if self.skip_missing(manual=manual):
                return
            if result.success and result.value is None:
                host._refresh_pending = True
                return
            if not result.success:
                if manual:
                    QMessageBox.warning(host.window, tr('Mod update'), tr('Mod updates could not be checked.') + '\n' + result.error)
                return
            results, self.pending = result.value
            self.checked_roots.add(root)
            errors = []
            for mod, offer, error in results:
                key = self.key(mod)
                self.checked[key] = time.monotonic()
                self.offers.pop(key, None)
                if offer:
                    self.offers[key] = offer
                if error:
                    errors.append(mod.name + ': ' + error)
            self.refresh_offers()
            page.recover_update_btn.setVisible(bool(self.pending))
            if manual and errors:
                QMessageBox.warning(host.window, tr('Mod update'), tr('Mod updates could not be checked.') + '\n' + '\n'.join(errors))
            elif manual:
                reasons = {self._offer_blocked_reason(mod) for mod in mods if self.key(mod) in self.offers}
                if not reasons:
                    QMessageBox.information(host.window, tr('Mod update'), tr('No mod updates are available.'))
                elif '' not in reasons:
                    QMessageBox.information(host.window, tr('Mod update'), '\n'.join(tr(reason) for reason in sorted(reasons)))
        host.run(operation, present)

    def guard(self, *, backend, client_package=False):
        page = self.host._page
        if not page._can_mutate():
            raise RuntimeError(tr(page._disabled_reason()))
        selected_backend = 'docker' if self.host.window._docker_mode() else 'native'
        if selected_backend != backend:
            raise RuntimeError('The selected runtime changed. Reopen the mod update.')
        # No process is stopped automatically. This also catches clients opened
        # outside this launcher; package providers apply their own scoped guards.
        if is_eve_client_running():
            raise RuntimeError('Close EVE clients before updating mods, then retry.')
        if not client_package and backend == 'native' and self.host.window._native_game_running(fail_closed=True):
            raise RuntimeError('Stop the game server before updating mods, then retry.')

    def update(self, mod):
        offer = self.offers.get(self.key(mod))
        if not offer:
            return
        reason = self._offer_blocked_reason(mod)
        if reason:
            QMessageBox.information(self.host.window, tr('Mod update'), tr(reason))
            return
        try:
            context = self.host._context(mod)
        except Exception as exc:
            QMessageBox.warning(self.host.window, tr('Mod update'), str(exc))
            return

        page, window = self.host._page, self.host.window
        review = Review.capture(window, page, context.evejs_root)
        if review is None or not review.current(window, page):
            return QMessageBox.warning(window, tr('Mod update'), tr(UPDATE_CHANGED))
        try:
            original_paths = _reviewed_paths(context, mod)
            record = page._inventory.local_records.get(folder_key(mod))
            version = page._inventory.evejs_version
        except (OSError, RuntimeError, TypeError, ValueError):
            return QMessageBox.warning(window, tr('Mod update'), tr(UPDATE_CHANGED))

        def same_target():
            try:
                return (self.host._page is page and self.offers.get(self.key(mod)) == offer
                        and Review.capture(window, page, context.evejs_root) == review
                        and _reviewed_paths(context, mod) == original_paths)
            except (OSError, RuntimeError, TypeError, ValueError):
                return False

        def check_original(current):
            # Only the mod worker owns the current reservation. A different
            # mutation can appear while a release is downloading.
            if active_mutations(window, exclude=('mod_operation',)):
                raise RuntimeError(tr('Wait for the active operation to finish before changing mods.'))
            # This worker already holds the UI reservation. Review.current()
            # would see our own busy state. Recheck the selection and owner
            # before download and before changing the original, never during
            # the intentional swap or rollback.
            if (not same_target() or current.active != mod.active
                    or installed_evejs_version(context.evejs_root) != version):
                raise RuntimeError(tr(UPDATE_CHANGED))
            records = LocalModPackages(context.evejs_root).records()
            installed = [item for item in records if item.status == 'installed'
                         and (context.evejs_root / item.relative_path) == mod.path]
            if installed != ([] if record is None else [record]):
                raise RuntimeError(tr(UPDATE_CHANGED))

        dialog = ModUpdateDialog(mod, offer, self.host.window)
        needs_review = context.backend == 'docker' and (host_helper(mod.api_descriptor) or market_helper(mod.api_descriptor))
        if needs_review:
            dialog.update_btn.setEnabled(False)
            dialog.running = True
            dialog.status.setText(tr('Checking the selected managed Docker project…'))
            dialog.status.show()
            def reviewed(result):
                dialog.running = False
                if result.success:
                    dialog.host_contract = result.value
                    dialog.update_btn.setEnabled(True)
                    dialog.status.hide()
                else:
                    dialog.status.setText(result.error)
            if not self.host.run(lambda: review_host_update(mod, offer, context), reviewed):
                dialog.deleteLater()
                return

        def completed(result):
            self.offers.pop(self.key(mod), None)
            self.checked.pop(self.key(mod), None)
            self.update_badge()
            self.host._refresh_pending = True
            dialog.finish(result)

        def start():
            if dialog.running:
                return
            if not review.current(window, page) or not same_target():
                dialog.reject()
                QMessageBox.warning(window, tr('Mod update'), tr(UPDATE_CHANGED))
                return
            reason = self._offer_blocked_reason(mod)
            if reason:
                QMessageBox.information(dialog, tr('Mod update'), tr(reason))
                return
            dialog.begin()
            last_phase = None
            def progress(phase, done=0, total=0):
                nonlocal last_phase
                if phase != last_phase:
                    log.info("Mod update phase mod=%s from_version=%s to_version=%s phase=%s",
                             mod.id, mod.version, offer.version, phase)
                    last_phase = phase
                dialog.progress_received.emit(phase, done, total)
            def guard():
                self.guard(backend=context.backend, client_package=mod.activation_kind is ActivationKind.CLIENT_PACKAGE)

            options = {'approved_host_release': dialog.approved_host_release} if needs_review else {}
            def operation():
                guard()
                check_original(context.current(mod))
                return install_release(mod, offer, context, guard=guard, progress=progress,
                                       check_original=check_original, **options)

            launched = self.host.run(operation, completed)
            if not launched:
                dialog.running = False
                dialog.reject()

        dialog.start_requested.connect(start)
        dialog.exec()
        dialog.deleteLater()

    def recover(self):
        try:
            context = self.host._context()
        except Exception as exc:
            QMessageBox.warning(self.host.window, tr('Mod update'), str(exc))
            return
        def operation():
            from src.core.mod_updates import RestoredDisabled
            notes = []
            for journal, data in pending_updates(context.evejs_root):
                try:
                    result = recover_update(journal, context, guard=lambda: self.guard(
                        backend=context.backend, client_package=data.get('packageKind') == 'client-package',
                    ))
                except Exception as error:
                    if notes:
                        raise RuntimeError("\n".join([*notes, str(error)])) from error
                    raise
                if isinstance(result, RestoredDisabled):
                    notes.append(result.message)
            if notes:
                return RestoredDisabled("\n".join(notes))
        self.host.run(operation, self.host._operation_result)
