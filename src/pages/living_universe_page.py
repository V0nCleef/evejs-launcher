"""The prototype LU page: discovery, read-only configuration and existing tools."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QThread, Qt, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

from src.constants import COLORS
from src.core.host import IS_LINUX
from src.core.living_universe import DOCS_URL, LUInspection, inspect_installation, inspect_path, sample_inspection
from src.widgets.flow_layout import FlowLayout
from src.widgets.page_header import PageHeader
from src.widgets.ui_translation import register_translatable_widget_tree, set_translatable_text


class _InspectionThread(QThread):
    result_ready = pyqtSignal(object)

    def __init__(self, request, parent):
        super().__init__(parent)
        self.request = request

    def run(self):
        try:
            context = self.request[1]
            root, backend, policy = context[:3]
            record = None
            if len(context) == 4 and backend == "docker_compose" and policy == "managed":
                from src.core.lu_docker_update_journal import read_profile_record
                profile, directory = context[3]
                record = read_profile_record(directory, profile)
            if record is not None and Path(root).is_absolute() and record.names_root(Path(root)):
                # Recovery must still be reachable if the selected copy is
                # missing. Never probe its files for discovery while pending.
                from src.i18n import translate_ui_phrase
                result = LUInspection(root, "review", recovery_pending=True,
                    message=translate_ui_phrase("Recover the interrupted update before starting Game and Market."))
            else:
                result = inspect_installation(root, backend=backend)
                if result.kind == 'current' and len(context)==4 and backend=='docker_compose' and policy=='managed':
                    from src.core.lu_offline_settings import configured_compose
                    result = configured_compose(result)
        except Exception:
            result = LUInspection(self.request[1][0], 'review', message='Inspection failed. No files were changed.')
        self.result_ready.emit((self.request, result))


class LivingUniversePage(QWidget):
    setup_requested = pyqtSignal()
    install_requested = pyqtSignal()
    existing_requested = pyqtSignal()
    world_update_requested = pyqtSignal()
    sandbox_requested = pyqtSignal()
    console_requested = pyqtSignal(str)
    scan_idle = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._context = ('', '', '')
        self._sequence = 0
        self._scan_thread = None
        self._scan_result = None
        self._thread_finished = False
        self._pending_scan = None
        self._closing = False
        self._sample = False
        self._config_dialog = None
        self.inspection = inspect_installation('')
        self.setObjectName('livingUniversePage')
        self.setStyleSheet(f'''
            #livingUniversePage QFrame[luPanel="true"] {{
                background: {COLORS['panel']}; border: 1px solid {COLORS['steel']}; border-radius: 8px;
            }}
            #livingUniversePage QLabel[luSection="true"] {{ color: {COLORS['teal']}; font-size: 15px; font-weight: 600; }}
            #livingUniversePage QLabel[luMuted="true"] {{ color: {COLORS['grey']}; }}
        ''')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(14)
        self.page_header = PageHeader('Living Universe', 'Manage your Living Universe installation and keep its world separate.',
                                      'PUBLIC RELEASE', self, wrap_actions=True)
        self.refresh_button = self._button('Refresh', self.refresh)
        self.page_header.add_action(self.refresh_button)
        layout.addWidget(self.page_header)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(14)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        info, info_layout = self._panel('Selected installation')
        self.root_label = self._label('No installation selected')
        self.root_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info_layout.addWidget(self.root_label)
        self.state_label = self._label('Not connected')
        self.state_label.setProperty('luSection', True)
        info_layout.addWidget(self.state_label)
        self.message_label = self._label('')
        info_layout.addWidget(self.message_label)
        form = QFormLayout()
        form.setSpacing(12)
        self.evejs_label, self.lu_label, self.population_label = (self._label('Unknown') for _ in range(3))
        form.addRow(self._label('Bundled EveJS'), self.evejs_label)
        form.addRow(self._label('World version'), self.lu_label)
        form.addRow(self._label('Configured pilots'), self.population_label)
        info_layout.addLayout(form)

        self.world_update_button = self._button('Update or roll back world…', self.world_update_requested.emit)
        info_layout.addWidget(self.world_update_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.world_update_note = self._label('')
        self.world_update_note.setProperty('luMuted', True)
        info_layout.addWidget(self.world_update_note)

        self.feature_label = self._label('')
        info_layout.addWidget(self.feature_label)
        self.sandbox_button = self._button('Edit sandbox…', self.sandbox_requested.emit)
        self.sandbox_button.setEnabled(False)
        info_layout.addWidget(self.sandbox_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.services_label = self._label('Game and Market status comes from the launcher.')
        info_layout.addWidget(self.services_label)
        self.backend_label = self._label('')
        self.backend_label.setProperty('luMuted', True)
        info_layout.addWidget(self.backend_label)
        self.content_layout.addWidget(info)

        actions, actions_layout = self._panel('Configuration and tools')
        self.config_button = self._button('View LU config', self.show_configuration)
        self.setup_button = self._button('Resume LU setup', self.install_requested.emit)
        self.install_button = self._button('Install Living Universe', self.install_requested.emit)
        self.existing_button = self._button('Use existing LU setup',self.existing_requested.emit)
        self.logs_button = self._button('Open log folder', self.open_logs)
        self.docs_button = self._button('LU documentation', self.open_documentation)
        self.server_console_button = self._button('Game console', lambda: self.console_requested.emit('server'))
        self.market_console_button = self._button('Market console', lambda: self.console_requested.emit('market'))
        flow = FlowLayout(spacing=10)
        for button in (self.install_button, self.existing_button, self.setup_button, self.config_button, self.logs_button, self.docs_button,
                       self.server_console_button, self.market_console_button):
            flow.addWidget(button)
        actions_layout.addLayout(flow)
        note = self._label('View LU config is read-only. LU includes its EveJS server. Choose a separate copied EVE client; LU performs first-time setup, including the market.')
        if IS_LINUX:
            self.install_button.setText("Set up LU with Docker")
            note.setText('Set up a separate Docker world and choose a prepared Proton client, or register an existing Linux installation.')
        note.setProperty('luMuted', True)
        actions_layout.addWidget(note)
        self.action_feedback = self._label('')
        actions_layout.addWidget(self.action_feedback)
        self.content_layout.addWidget(actions)

        self.content_layout.addStretch()
        register_translatable_widget_tree(self)
        self._render(self.inspection)

    def _label(self, text):
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    def _button(self, text, callback):
        button = QPushButton(text)
        button.setMinimumHeight(38)
        button.setProperty('class', 'signalSecondary')
        button.clicked.connect(lambda _checked=False: callback())
        return button

    def _panel(self, title):
        panel = QFrame()
        panel.setProperty('luPanel', True)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        heading = self._label(title)
        heading.setProperty('luSection', True)
        layout.addWidget(heading)
        return panel, layout

    def set_context(self, root, backend='', policy='', *, update_context=None):
        context = (str(root or ''), str(getattr(backend, 'value', backend)), str(getattr(policy, 'value', policy) or ''))
        if update_context is not None:
            context += (update_context,)
        if self._sample or context == self._context or self._closing:
            return
        self._context = context
        self.refresh()

    @property
    def scan_active(self):
        return self._scan_thread is not None

    def refresh(self):
        if self._sample or self._closing:
            return
        self._sequence += 1
        request = (self._sequence, self._context)
        self.config_button.setEnabled(False)
        self.logs_button.setEnabled(False)
        self.world_update_button.setEnabled(False)
        if self._config_dialog is not None:
            self._config_dialog.close()
        set_translatable_text(self.state_label, 'Inspecting configuration...')
        self.root_label.setText(self._context[0] or 'No installation selected')
        self._pending_scan = request
        self.refresh_summary()
        if self._scan_thread is None:
            self._start_pending_scan()

    def _start_pending_scan(self):
        request, self._pending_scan = self._pending_scan, None
        self._scan_result = None
        self._thread_finished = False
        self._scan_thread = _InspectionThread(request, self)
        self._scan_thread.result_ready.connect(self._receive_scan)
        self._scan_thread.finished.connect(self._scan_finished)
        self._scan_thread.start()

    @pyqtSlot(object)
    def _receive_scan(self, result):
        self._scan_result = result
        self._finish_scan()

    @pyqtSlot()
    def _scan_finished(self):
        self._thread_finished = True
        self._finish_scan()

    def _finish_scan(self):
        if not self._thread_finished or self._scan_result is None:
            return
        request, result = self._scan_result
        thread, self._scan_thread = self._scan_thread, None
        thread.deleteLater()
        if not self._closing and request == (self._sequence, self._context):
            self._render(result)
        if self._pending_scan is not None and not self._closing:
            self._start_pending_scan()
        else:
            self.scan_idle.emit()

    def begin_close(self):
        self._closing = True
        self._pending_scan = None

    def set_sample(self):
        if self.scan_active:
            raise RuntimeError('Sample data must be set before a real scan starts.')
        self._sample = True
        self.refresh_button.setEnabled(False)
        self.setup_button.setEnabled(False)
        self.install_button.setEnabled(False)
        self.existing_button.setEnabled(False)
        self._render(sample_inspection())

    def _render(self, result):
        self.inspection = result
        labels = {'unselected': 'No installation selected', 'current': 'Living Universe detected',
                  'legacy': 'Historical LU configuration detected', 'stock': 'Stock EveJS layout',
                  'unknown': 'LU not detected', 'unavailable': 'Installation unavailable',
                  'review': 'Inspection needs attention', 'sample': 'SAMPLE DATA - preview only'}
        set_translatable_text(self.state_label, labels[result.kind])
        self.root_label.setText(result.root or 'No installation selected')
        self.message_label.setText(result.message)
        self.evejs_label.setText(result.evejs_version)
        self.lu_label.setText(result.lu_version)
        self.refresh_summary()
        self.config_button.setEnabled(bool(result.documents))
        self.logs_button.setEnabled(bool(result.log_folders) and not self._sample)
        docker = 'docker' in self._context[1]
        managed = self._context[2] == 'managed'
        available = (result.kind == 'current' or result.recovery_pending) and (not docker or managed)
        self.world_update_button.setEnabled(available and not self._sample)
        set_translatable_text(
            self.world_update_button,
            'Recover world update…' if result.recovery_pending else 'Update or roll back world…',
        )
        if not available:
            note = ('Docker updates require an installation created by this launcher.' if docker and not managed else
                    'Select an LU installation to review a world update.')
        elif result.recovery_pending:
            note = 'Recover the interrupted update before starting Game and Market.'
        else:
            note = ('Review the latest public release from Daghie/living-universe. Stop Game and Market before updating.')
        set_translatable_text(self.world_update_note, note)
        self.server_console_button.setEnabled(bool(result.root) and not self._sample and result.kind not in {'unselected', 'unavailable', 'unknown'})
        self.market_console_button.setEnabled(self.server_console_button.isEnabled())
        if self._sample:
            self.services_label.setText('No services are controlled in this sample preview.')


    def refresh_summary(self):
        from orbit_i18n import tr
        from world_readout import format_population, setting_status, feature_text, context_hint
        result = self.inspection
        self.sandbox_button.setEnabled(not self._sample and not self._pending_scan and
                                       not self.scan_active and result.kind == 'current')
        if self._pending_scan is not None or self.scan_active:
            self.population_label.setText(setting_status('checking'))
            self.population_label.setToolTip('')
            self.feature_label.clear()
            self.feature_label.setToolTip('')
            self.backend_label.clear()
            return
        source = result.population_source
        self.population_label.setText(format_population(result.population) if result.population is not None
                                      else setting_status(source))
        self.population_label.setToolTip(source if result.population is not None else '')
        states = [f'{tr(label)} — {feature_text(result, i)}' for i, (label, _) in enumerate(result.features)]
        self.feature_label.setText('\n'.join(states))
        self.feature_label.setToolTip('\n'.join(f'{tr(label)} — {origin}' for (label, flag), origin in
                                                zip(result.features, result.feature_sources) if flag is not None))
        if 'docker' in self._context[1]:
            self.backend_label.setText(context_hint('container'))
        elif result.kind == 'current':
            self.backend_label.setText(context_hint(source))
        else:
            self.backend_label.setText('Source/config detection does not certify runtime compatibility.')

    def set_snapshot(self, snapshot):
        if not self._sample:
            self.services_label.setText(f'Launcher services: Game {snapshot.game.value} / Market {snapshot.market.value}. LU readiness is not verified.')

    def show_configuration(self):
        if self._closing or not self.config_button.isEnabled() or not self.inspection.documents:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle('Living Universe configuration - read only')
        dialog.resize(760, 580)
        layout = QVBoxLayout(dialog)
        layout.addWidget(self._label(self.inspection.root))
        tabs = QTabWidget()
        for document in self.inspection.documents:
            text = QPlainTextEdit(document.text)
            text.setReadOnly(True)
            tabs.addTab(text, document.relative_path)
        layout.addWidget(tabs)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        self._config_dialog = dialog
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.destroyed.connect(lambda: self._config_closed(dialog))
        dialog.open()

    def _config_closed(self, dialog):
        if self._config_dialog is dialog:
            self._config_dialog = None

    def open_logs(self):
        if self._sample or self._closing or not self.logs_button.isEnabled():
            return
        try:
            target = inspect_path(Path(self.inspection.root), self.inspection.log_folders[0], directory=True)
            success = QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
        except (OSError, ValueError):
            success = False
        self.action_feedback.setText('Opened the host log folder.' if success else 'Log folder is unavailable. Use the Game/Market consoles for Docker logs.')

    def open_documentation(self):
        if not QDesktopServices.openUrl(QUrl(DOCS_URL)):
            self.action_feedback.setText('Could not open the browser. Documentation: ' + DOCS_URL)
