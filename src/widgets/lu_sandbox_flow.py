"""Fresh LU world setup. The owner selects player options before the first download."""
from dataclasses import dataclass
import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWizardPage, QLabel, QPushButton, QWizard
from src.i18n import current_language
from src.core.lu_sandbox import validate
from src.core.lu_setup_hold import HELD, notice

_LANG = ("en", "de", "nl", "fr", "ru", "zh_CN", "ja", "ko")
_COPY = {
    "open": "Sandbox options|Sandbox-Optionen|Sandboxopties|Options du bac à sable|Параметры песочницы|沙盒选项|サンドボックス設定|샌드박스 옵션",
    "review": "Review your world|Welt überprüfen|Wereld controleren|Vérifier votre univers|Проверка мира|检查宇宙设置|ワールド設定の確認|월드 설정 검토",
    "edit": "Back|Zurück|Terug|Retour|Назад|上一步|戻る|뒤로",
    "start": "Prepare files|Dateien vorbereiten|Bestanden voorbereiden|Préparer les fichiers|Подготовить файлы|准备文件|ファイルを準備|파일 준비",
    "preview": "Preview only. Closing this window discards these choices. No files will be downloaded or changed.|Nur Vorschau. Beim Schließen werden die Einstellungen verworfen. Es werden keine Dateien heruntergeladen oder geändert.|Alleen een voorbeeld. Bij sluiten vervallen je keuzes. Er worden geen bestanden gedownload of gewijzigd.|Aperçu uniquement. Fermer cette fenêtre annule vos choix. Aucun fichier ne sera téléchargé ou modifié.|Только просмотр. При закрытии окна выбор сбросится. Файлы не будут загружены или изменены.|仅供预览。关闭此窗口将放弃选择，不会下载或更改文件。|プレビュー専用です。閉じると選択は破棄され、ファイルのダウンロードや変更は行われません。|미리 보기 전용입니다. 닫으면 선택이 사라지며 파일을 다운로드하거나 변경하지 않습니다.",
    "scope": "These choices apply only to the new Living Universe world.|Diese Auswahl gilt nur für die neue Living-Universe-Welt.|Je keuzes gelden alleen voor de nieuwe Living Universe-wereld.|Ces choix s’appliquent uniquement au nouvel univers Living Universe.|Эти параметры относятся только к новому миру Living Universe.|这些选项仅适用于新建的 Living Universe 宇宙。|この設定は新しい Living Universe ワールドのみに適用されます。|이 설정은 새 Living Universe 월드에만 적용됩니다.",
    "changed": "Setup changed. Go back and review your options again.|Die Einrichtung hat sich geändert. Gehe zurück und prüfe die Optionen erneut.|De instellingen zijn veranderd. Ga terug en controleer je keuzes opnieuw.|La configuration a changé. Revenez en arrière et vérifiez vos choix.|Настройки изменились. Вернитесь и проверьте параметры.|设置已更改。请返回并重新检查选项。|設定が変更されました。戻って選択内容を確認してください。|설정이 변경되었습니다. 돌아가서 옵션을 다시 확인하세요.",
    "failed": "Could not apply Sandbox options to this build. No new world was created. Check the build and your settings.|Die Sandbox-Optionen konnten nicht angewendet werden. Keine neue Welt erstellt. Prüfe Version und Einstellungen.|Sandboxopties konden niet worden toegepast. Er is geen nieuwe wereld gemaakt. Controleer de versie en je instellingen.|Impossible d’appliquer ces options. Aucun univers créé. Vérifiez la version et les réglages.|Не удалось применить параметры. Мир не создан. Проверьте версию и настройки.|无法应用沙盒选项，未创建新宇宙。请检查版本和设置。|設定を適用できません。ワールドは作成されていません。バージョンと設定を確認してください。|샌드박스 옵션을 적용할 수 없어 새 월드가 생성되지 않았습니다. 버전과 설정을 확인하세요.",
}


def line(key):
    code = current_language()
    return _COPY[key].split("|")[_LANG.index(code) if code in _LANG else 0]


@dataclass(frozen=True)
class Selection:
    destination: object
    source: str
    backend: str
    package: object
    changes: tuple
    trusted_digest: str | None = None
    empty: tuple | None = None

    @classmethod
    def capture(cls, wizard):
        changes = validate(wizard.sandbox_page.changes())
        return cls(wizard.target, wizard.source, wizard.backend, wizard.package,
                   tuple(sorted(changes.items())), wizard.trusted_digest, getattr(wizard, "empty", None))

    def verify(self, wizard):
        if self != Selection.capture(wizard) or self.destination is None:
            raise ValueError(line("changed"))
        self.check_destination()
        return self

    def check_destination(self):
        from src.core.lu_destination import check_folder
        try:
            check_folder(self.destination, self.empty)
        except (ValueError, OSError) as exc:
            raise ValueError(line("changed")) from exc

    def apply(self, source, target, commit):
        self.check_destination()
        if target != self.destination or source.name != 'source' or (
                source.parent.parent != target.parent or not source.parent.name.startswith('.evejs-lu-download-')):
            raise ValueError(line("changed"))
        if self.backend not in ("docker", "native", "linux_native"):
            raise ValueError(line("changed"))
        from src.core.lu_sandbox import SandboxPreparationError, apply_fresh
        from src.core.public_lu_release import STAMP, _object
        if _object((source / STAMP).read_bytes()).get("commit") != commit:
            raise SandboxPreparationError(line("failed"))
        try:
            values = dict(self.changes)
            if validate(values) != values:
                raise ValueError()
            if self.backend == "docker":
                apply_fresh(source, values, docker=True)
                from src.core.lu_docker_sandbox import prepare_profile
                prepare_profile(source)
            else:
                apply_fresh(source, values)
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
            raise SandboxPreparationError(line("failed")) from error


def _label():
    item = QLabel()
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setWordWrap(True)
    item.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return item


class ReviewPage(QWizardPage):
    def __init__(self, owner, layout_for):
        super().__init__(owner)
        self.owner = owner
        self.selection = None
        box = layout_for(self)
        self.context, self.options, self.status = _label(), _label(), _label()
        for item in (self.context, self.options, self.status):
            box.addWidget(item)
        box.addStretch()
        self.status.setAccessibleName(line("review"))

    def initializePage(self):
        self.selection = None
        self.owner.sandbox_review = None
        self.refresh_text()
        self.completeChanged.emit()

    def refresh_text(self):
        self.setTitle(line("review"))
        self.setSubTitle(line("preview" if HELD else "scope"))
        self.setButtonText(QWizard.WizardButton.NextButton, line("start"))
        self.context.setVisible(not HELD)
        if not HELD:
            dst = self.owner.destination_page
            self.context.setText(f"{dst.source_combo.currentText()}   ·   {dst.backend_combo.currentText()}\n{self.owner.target}")
            if self.owner.package:
                self.context.setText(self.context.text() + "\n" + self.owner.package[0].name)
        try:
            candidate = Selection.capture(self.owner)
            if self.selection is None:
                self.selection = candidate
            elif self.selection != candidate:
                raise ValueError(line("changed"))
            self.options.setText(self.owner.sandbox_page.summary())
            self.status.setText(notice()[1] if HELD else "")
        except ValueError as exc:
            self.options.clear()
            self.selection = None
            self.status.setText(str(exc))

    def isComplete(self):
        return not HELD and self.selection is not None

    def validatePage(self):
        if not self.isComplete():
            return False
        try:
            self.owner.sandbox_review = self.selection.verify(self.owner)
            return True
        except ValueError as exc:
            self.status.setText(str(exc))
            self.owner.sandbox_review = None
            self.selection = None
            self.completeChanged.emit()
            return False


def setup_pages(wizard, layout_for):
    from .lu_sandbox_page import SandboxPage
    wizard.sandbox_review = None
    wizard.resuming = False
    wizard.sandbox_page = SandboxPage(wizard)
    wizard.review_page = ReviewPage(wizard, layout_for)
    wizard.sandbox_id = wizard.addPage(wizard.sandbox_page)
    wizard.review_id = wizard.addPage(wizard.review_page)
    wizard.sandbox_page.setButtonText(QWizard.WizardButton.NextButton, line("review"))
    if HELD:
        wizard.sandbox_page.setSubTitle(line("preview"))
        button = QPushButton(line("open"), wizard.destination_page)
        button.setAutoDefault(False)
        button.setObjectName("luPreviewSandbox")
        wizard.destination_page.sandbox_button = button
        button.clicked.connect(wizard.preview_sandbox)


def translate_pages(wizard):
    if not hasattr(wizard, "review_page"):
        return
    wizard.sandbox_page.refresh_text()
    wizard.sandbox_page.setButtonText(QWizard.WizardButton.NextButton, line("review"))
    if wizard.currentPage() is wizard.review_page:
        wizard.review_page.refresh_text()
    if HELD:
        wizard.sandbox_page.setSubTitle(line("preview"))
        wizard.setButtonText(QWizard.WizardButton.BackButton, line("edit"))
        wizard.destination_page.sandbox_button.setText(line("open"))
