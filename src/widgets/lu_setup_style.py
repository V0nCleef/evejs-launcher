"""Faction surfaces for launcher-owned LU setup. No backend or audio access."""
from pathlib import Path
from PyQt6.QtCore import QSettings, Qt, QRectF, QPoint, QEvent
from PyQt6.QtGui import QPixmap, QColor, QPainter, QLinearGradient, QPalette, QIcon
from PyQt6.QtWidgets import (QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
                             QSizePolicy, QWizard, QWidget)
from src import config
from src.i18n import current_language
from functools import lru_cache
import hashlib, json
from empires import PALETTES, selected
from wardrobe import color_set, mix
from lyra_uniforms import costume

_LANG = ("en", "de", "nl", "fr", "ru", "zh_CN", "ja", "ko")
_COPY = {
    "help": "Ask Lyra|Lyra fragen|Vraag Lyra|Demander à Lyra|Спросить Лиру|询问莱拉|ライラに聞く|라이라에게 묻기",
    "ok": "Got it|Verstanden|Begrepen|Compris|Понятно|知道了|了解|확인",
    "tip": (
        "I’d start with 10,000 AI pilots. Choose 5,000 to use less memory or 15,000 for a busier world. Only 20,000 is experimental.",
        "Ich würde mit 10.000 KI-Piloten starten. Wähle 5.000 für weniger Speicherbedarf oder 15.000 für mehr Betrieb. Nur 20.000 sind experimentell.",
        "Ik zou beginnen met 10.000 AI-piloten. Kies 5.000 om geheugen te besparen of 15.000 voor een drukkere wereld. Alleen de optie met 20.000 is experimenteel.",
        "Je commencerais avec 10 000 pilotes IA. Choisissez 5 000 pour économiser de la mémoire ou 15 000 pour un univers plus animé. Seule l’option à 20 000 est expérimentale.",
        "Я бы начала с 10 000 ИИ-пилотов. Для экономии памяти выберите 5 000, а для более оживлённой вселенной — 15 000. Только вариант с 20 000 пилотов экспериментальный.",
        "建议先选择 10,000 名 AI 飞行员。选择 5,000 名可节省内存，选择 15,000 名可让宇宙更热闹。只有 20,000 名是实验性选项。",
        "まずは AI パイロット 10,000 人がおすすめ。メモリを節約するなら 5,000 人、よりにぎやかな宇宙にするなら 15,000 人を選んでください。試験運用中の設定は 20,000 人だけです。",
        "AI 파일럿 10,000명으로 시작하는 걸 추천해요. 메모리를 아끼려면 5,000명, 더 활기찬 우주를 원한다면 15,000명을 선택하세요. 20,000명만 실험적인 설정이에요."
    )
}


def words(key):
    code = current_language()
    values = _COPY[key]
    if isinstance(values, str):
        values = values.split("|")
    return values[_LANG.index(code) if code in _LANG else 0]


def faction(dialog):
    owner = dialog.parentWidget()
    while owner is not None:
        for value in (getattr(owner, "empire", None), owner.property("orbitFaction")):
            if value in PALETTES:
                return value
        owner = owner.parentWidget()
    return selected(QSettings(str(config.CONFIG_DIR / "orbit.ini"), QSettings.Format.IniFormat))


def sheet(colors):
    qss = """
    QDialog, QWizard, QWizardPage, QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget
        {background:@deep; color:#f2f4f8; border:none;}
    QLabel {background:transparent; color:#e7ebf0;}
    QFrame[frameShape="4"], QFrame[frameShape="5"] {background:@border; border:0; max-height:1px;}
    QLabel[setupHeading="true"] {color:@ink; font-size:15px; font-weight:600;}
    QLabel#luSection {color:#f5f6fb; font-size:19px; font-weight:600;}
    QLabel#luFaction {font-size:11px; font-weight:600; color:@ink; letter-spacing:2px;}
    QLabel#luSandboxFeedback {font-weight:600;}
    QLabel#luReviewSummary {background:@card; border-left:2px solid @ink; padding:10px 12px;}
    QLabel#luSetupNotice {color:#ffd39e; padding:6px 0px;}
    QPushButton#luAskLyra {color:@ink;}
    QPushButton, QToolButton#luMoreOptions {color:#eff1f6; background:@card; padding:6px 12px;
        min-height:19px; border:1px solid @border; border-radius:5px;}
    QPushButton:hover, QToolButton#luMoreOptions:hover {color:@ink; border-color:@dim; background:@soft;}
    QPushButton:pressed {background:@border;}
    QPushButton[setupChoice="true"] {background:@card; padding:8px; border:1px solid @border; font-size:14px;}
    QPushButton[setupChoice="true"]:hover {border-color:@dim; background:@soft;}
    QPushButton[setupChoice="true"]:checked {color:@ink; font-weight:600; background:@soft; border:2px solid @ink; padding:7px;}
    QPushButton[setupPrimary="true"] {color:@deep; background:@ink; border:1px solid @ink; font-weight:600;}
    QPushButton[setupPrimary="true"]:hover {background:@hover; border-color:@hover;}
    QPushButton:focus, QPushButton[setupChoice="true"]:focus, QToolButton#luMoreOptions:focus {border:1px dashed #ffffff;}
    QPushButton[setupChoice="true"]:checked:focus {border:2px dashed @ink;}
    QPushButton[setupPrimary="true"]:focus {border:1px dashed @deep;}
    QPushButton:disabled, QPushButton[setupPrimary="true"]:disabled, QPushButton[setupChoice="true"]:disabled {
        background:@bg; color:@muted; border-color:@border;}
    QLineEdit, QComboBox, QPlainTextEdit {color:#f7f8ff; background:@bg; border:1px solid @border;
        border-radius:4px; padding:6px 8px; selection-background-color:@ink;selection-color:@deep;}
    QLineEdit:focus,QComboBox:focus {border-color:@ink;}
    QComboBox QAbstractItemView {background:@card; selection-color:@deep; selection-background-color:@ink;}
    QRadioButton {spacing:8px; color:#eff3f7;}
    QRadioButton::indicator {width:16px; height:16px; border-radius:9px;
        border:1px solid @muted; background:@deep;}
    QRadioButton::indicator:checked {border-color:@ink;
        background:qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,
            stop:0 @hover, stop:0.60 @ink, stop:0.70 @dim, stop:0.78 @deep, stop:1 @deep);}
    QRadioButton:checked {color:@ink;}
    QRadioButton::indicator:hover, QRadioButton:focus::indicator {border-color:white;}
    QRadioButton:disabled {color:@muted;}
    QRadioButton::indicator:disabled {border-color:@border;}
    QRadioButton::indicator:disabled:checked {background:@muted;}
    QCheckBox {spacing:8px; color:#eff3f7;}
    QCheckBox::indicator {width:15px; height:15px; border:1px solid @dim; background:@deep; border-radius:3px;}
    QCheckBox::indicator:checked {background:@ink; border:2px solid @border;}
    QCheckBox::indicator:hover, QCheckBox::indicator:focus {border-color:white;}
    QCheckBox:disabled, QLineEdit:disabled, QComboBox:disabled {color:@muted;}
    QSlider::groove:horizontal {height:4px; background:@border; border-radius:2px;}
    QSlider::sub-page:horizontal {background:@dim; border-radius:2px;}
    QSlider::handle:horizontal {background:@ink; border:1px solid @ink; width:12px; margin:-5px 0; border-radius:7px;}
    QSlider::handle:horizontal:focus, QSlider::handle:horizontal:hover {border-color:#ffffff;}
    QSlider::handle:horizontal:disabled,QSlider::sub-page:horizontal:disabled {background:@border; border-color:@border;}
    QProgressBar {background:@bg; border:1px solid @border; color:white;}
    QProgressBar::chunk {background:@dim;}
    QScrollBar:vertical {background:transparent;width:9px;}
    QScrollBar::handle:vertical {background:@border;min-height:26px;border-radius:4px;}
    QScrollBar::handle:vertical:hover {background:@dim;}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
    QFrame#luAdvice {border:1px solid @dim; background:@card; border-radius:8px;}
    QLabel#luAdviceText {font-size:14px;}
    """
    for key,value in dict(colors, hover=mix(colors['ink'], '#ffffff', .32)).items():
        qss=qss.replace('@'+key,value)
    return qss


@lru_cache(maxsize=4)
def frigate(race):
    # The Home posters are the closing frames of the four approved local films.
    # No player, audio output or MP4 decoding is needed for setup.
    try:
        from home_film import APPROVED, ROOT, DIGESTS, shots
        ship, = APPROVED[race]
        def checked_bytes(ext):
            path=ROOT/(ship+ext)
            if path.resolve(strict=True)!=path.absolute() or path.stat().st_size>4*1024*1024:
                raise ValueError('Unexpected poster or shot data')
            raw=path.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=DIGESTS[path.name]:
                raise ValueError('Changed poster or shot data')
            return raw
        shot=shots(json.loads(checked_bytes('.json')))[-1]
        pix=QPixmap()
        if pix.loadFromData(checked_bytes('-last.webp'),'WEBP') and pix.width()==pix.height()*4:
            return pix,shot
    except (OSError,ValueError,TypeError,KeyError,IndexError):
        pass
    return QPixmap(),None


class Strip(QWidget):
    """Use a protected crop of the faction film with room for a translated title."""
    def __init__(self, owner, title=None):
        super().__init__()
        self.owner=owner
        self.setMinimumHeight(88 if title else 68)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Minimum)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        col=QVBoxLayout(self)
        col.setContentsMargins(17,9,120,9)
        col.setSpacing(3)
        self.name=QLabel()
        self.name.setObjectName("luFaction")
        self.name.setProperty("i18nIgnore",True)
        col.addWidget(self.name)
        if title:
            title.setObjectName("luSection")
            col.addWidget(title)

    def sync(self, race):
        self.race=race
        self.art,self.shot=frigate(race)
        self.name.setText("LIVING UNIVERSE    /    "+race.upper())
        self.update()

    def paintEvent(self,event):
        c=color_set(self.race)
        p=QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.fillRect(self.rect(),QColor(c["bg"]))
            if not self.art.isNull():
                # Keep the protected ship area inside the strip, even for the tall Incursus.
                x, y = self.shot.focus
                l, t, r, b = self.shot.safe
                h = min(self.width()*.163, self.height()*.90 / (b-t))
                w = h * 4
                dx = self.width()*.757 - w*x
                dy = min(self.height()*.95-b*h, max(self.height()*.05-t*h, self.height()*.49-y*h))
                p.drawPixmap(QRectF(dx,dy,w,h),self.art,QRectF(self.art.rect()))
                shade=QLinearGradient(0,0,self.width(),0)
                left=max(.40,dx/self.width())
                for pos,a in ((0,255),(left,255),(max(.64,left+.08),0),(.90,0),(1,205)):
                    color=QColor(c["bg"])
                    color.setAlpha(a)
                    shade.setColorAt(pos,color)
                p.fillRect(self.rect(),shade)
            p.fillRect(0,0,3,self.height(),QColor(c['ink']))
        finally:
            p.end()


class Advice(QFrame):
    def __init__(self, button):
        super().__init__(button, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("luAdvice")
        self.setProperty("i18nIgnore", True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        self.entry=button
        self.art=QLabel()
        self.art.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.text=QLabel()
        self.text.setWordWrap(True)
        self.text.setObjectName('luAdviceText')
        self.ok=QPushButton()
        self.ok.setProperty('setupPrimary',True)
        self.ok.setAutoDefault(False)
        self.ok.clicked.connect(self.close)
        body=QHBoxLayout(self)
        body.setContentsMargins(12,16,19,16)
        body.addWidget(self.art)
        col=QVBoxLayout()
        col.setSpacing(10)
        body.addLayout(col,1)
        title=QLabel("LYRA")
        title.setObjectName("luFaction")
        col.addWidget(title)
        col.addWidget(self.text)
        col.addWidget(self.ok,0,Qt.AlignmentFlag.AlignRight)
        self.setFocusProxy(self.ok)

    def present(self, race):
        self.setStyleSheet(sheet(color_set(race)))
        self.setProperty('ownPalette',True)
        self.setAccessibleName(words("help"))
        self.text.setText(words("tip"))
        self.ok.setText(words("ok"))
        base=QPixmap(str(Path(__file__).resolve().parents[2]/"art"/"doll.webp"))
        if not base.isNull():
            ratio=self.devicePixelRatioF()
            doll=costume(base.scaledToWidth(406,Qt.TransformationMode.SmoothTransformation),race,110,ratio)
            doll.setDevicePixelRatio(ratio)
            self.art.setPixmap(doll)
        screen=self.entry.screen().availableGeometry()
        self.setFixedWidth(min(460,screen.width()-18))
        self.ensurePolished()
        self.layout().invalidate()
        self.setFixedHeight(max(184, self.text.heightForWidth(max(80,self.width()-165)) + 114))
        near=self.entry.mapToGlobal(QPoint(0,0))
        y=near.y()-self.height()-6
        if y<screen.top(): y=near.y()+self.entry.height()+6
        self.move(max(screen.left(),min(near.x(),screen.right()-self.width()+1)),
                  max(screen.top(),min(y,screen.bottom()-self.height()+1)))
        self.show()
        self.ok.setFocus()

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key.Key_Escape,Qt.Key.Key_Return,Qt.Key.Key_Enter):
            self.close()
        else:
            super().keyPressEvent(event)


def apply(dialog, race):
    colors=color_set(race)
    dialog.setProperty('orbitFaction',race)
    dialog.setProperty('ownPalette',True)
    dialog.setProperty('luFrameColor',colors['bg'])
    dialog.orbit_accent=colors['ink']
    palette=dialog.palette()
    for role, name in ((QPalette.ColorRole.Mid,'border'),(QPalette.ColorRole.Midlight,'border'),
                       (QPalette.ColorRole.Dark,'border'),(QPalette.ColorRole.Light,'border'),
                       (QPalette.ColorRole.Window,'deep'),(QPalette.ColorRole.Highlight,'ink'),
                       (QPalette.ColorRole.HighlightedText,'deep')):
        palette.setColor(role,QColor(colors[name]))
    dialog.setPalette(palette)
    dialog.setStyleSheet(sheet(colors))
    if hasattr(dialog,'_window_header'):
        dialog._window_header.accent=colors['ink']
        dialog._window_header.update()
    for strip in dialog.findChildren(Strip):
        strip.sync(race)
    if isinstance(dialog,QWizard):
        page=dialog.sandbox_page
        page._tones=colors
        base=QPixmap(str(Path(__file__).resolve().parents[2]/"art"/"doll.webp"))
        if not base.isNull():
            portrait=costume(base.scaledToWidth(406,Qt.TransformationMode.SmoothTransformation),race,82,1)
            page.ask.setIcon(QIcon(portrait.copy(0,0,portrait.width(),portrait.width())))
        page._edited()


def path_font(*fields):
    """Some Windows fallback fonts draw the path separator as a won sign."""
    from src.core.host import IS_WINDOWS
    if IS_WINDOWS:
        from PyQt6.QtGui import QFontDatabase
        if "Segoe UI" not in QFontDatabase.families():
            # The offscreen Windows plugin can start without the system fonts.
            import os
            font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/segoeui.ttf"
            if not font.is_file() or QFontDatabase.addApplicationFont(str(font)) < 0:
                return
        for field in fields:
            field.setStyleSheet("font-family: 'Segoe UI';")


def decorate(dialog):
    if isinstance(dialog,QWizard):
        destination = dialog.destination_page
        path_font(destination.path_edit, destination.client_edit, destination.package_edit,
                  destination.sha_edit, destination.client_picker)
        page=dialog.sandbox_page
        for button in (dialog.button(QWizard.WizardButton.NextButton),dialog.button(QWizard.WizardButton.FinishButton),
                       dialog.destination_page.check_button,dialog.setup_page.start_button,
                       getattr(dialog.destination_page,'sandbox_button',None)):
            if button is not None:button.setProperty("setupPrimary",True)
        for part in (dialog.destination_page,dialog.review_page,dialog.download_page,dialog.setup_page):
            part._body_scroll.widget().layout().insertWidget(0,Strip(dialog))
        page._body_scroll.widget().layout().insertWidget(0,Strip(dialog,page.labels["livingUniversePopulationSize"]))
        dialog.review_page.options.setObjectName("luReviewSummary")
        dialog.review_page.status.setObjectName("luSetupNotice")
        if hasattr(dialog.destination_page,'hold_notice'):
            dialog.destination_page.hold_notice.setObjectName("luSetupNotice")
        page.advice=Advice(page.ask)
        page.ask.clicked.connect(lambda:page.advice.present(dialog.property("orbitFaction")))
        dialog.currentIdChanged.connect(lambda *_:page.advice.hide())
        dialog.finished.connect(lambda *_:page.advice.hide())
    elif hasattr(dialog,'use_button'):
        path_font(dialog.root_edit, dialog.client_edit)
        if hasattr(dialog, 'clients'):
            path_font(dialog.clients)
        dialog.use_button.setProperty("setupPrimary",True)
        dialog.layout().insertWidget(0,Strip(dialog))
    apply(dialog,faction(dialog))
