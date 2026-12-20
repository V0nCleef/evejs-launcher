"""Private EveJS text. No changes to either reference checkout or to user content."""
import sys
import json
import importlib
from functools import lru_cache
from string import Formatter

CODES=('en','de','nl','fr','ru','zh_CN','ja','ko')
NAMES=('English','Deutsch','Nederlands','Français','Русский','简体中文','日本語','한국어')
_selected=None
_shared=None
_MAINTENANCE='Maintain the saved Native Linux installation. Use Docker tools for a Compose project.'

def language_options():
    return tuple(zip(CODES,NAMES))

def language():
    base=sys.modules.get('src.i18n')
    return base.current_language() if base and hasattr(base,'current_language') else _selected or 'en'

def choose_language(code):
    global _selected
    if code not in CODES: return
    _selected=code
    if _shared is not None:
        _shared.setValue('language',code)
        _shared.sync()
    base=sys.modules.get('src.i18n')
    if base:base.set_language(code)
    qt_language(code)
    if base:
        from PyQt6.QtWidgets import QApplication
        app=QApplication.instance()
        if app:
            for window in app.topLevelWidgets():
                # The combined Lab keeps its launcher inside one outer window.
                if getattr(window,'split',None) and getattr(window,'client',None):
                    window=window.client
                if getattr(window,'_mounted',False) and hasattr(window,'deck'):
                    combo=window._status_bar.language_combo
                    if combo.currentData()!=code:combo.setCurrentIndex(combo.findData(code))

def init_language(store,root):
    global _shared,_selected
    _shared=store
    value=store.value('language','')
    # Migrate the private Classic choice once. Never consult a live profile.
    if value not in CODES:
        path=root/('linux-regular' if sys.platform.startswith('linux') else 'regular')/('XDG_CONFIG_HOME' if sys.platform.startswith('linux') else 'APPDATA')/'EveJS-Launcher'/'config.json'
        try:
            if path.resolve()==path:value=json.loads(path.read_text('utf-8-sig')).get('language')
        except (OSError,ValueError,AttributeError):pass
    _selected=value if value in CODES else 'en'
    qt_language(_selected)
    return _selected

def key(text):
    return ' '.join(text.split())

@lru_cache(None)
def catalog():
    rows={}
    def fields(text):
        return sorted(name for _,name,_,_ in Formatter().parse(text) if name is not None)
    for name in ('strings_onboard','strings_audio','strings_deck','strings_lab','strings_pages','strings_updates','strings_errors','strings_crew','strings_tour','strings_menu','strings_home','strings_world'):
        lines=importlib.import_module(name).ROWS
        for line in lines.splitlines():
            if not line.strip():continue
            cols=tuple(s.strip().replace('\\n','\n') for s in line.split('|'))
            if len(cols)!=8 or not all(cols) or any(fields(t)!=fields(cols[0]) for t in cols[1:]):
                raise ValueError(f'Invalid translation row in {name}: {cols[0]}')
            rows.setdefault(key(cols[0]),dict(zip(CODES,cols)))
    return rows

def tr(english, **values):
    code=language()
    text=english
    if code!='en':
        row=catalog().get(key(english))
        if row:text=row[code]
        elif 'src.i18n' in sys.modules:
            text=sys.modules['src.i18n'].translate_ui_phrase(english,code)
    return text.format(**values) if values else text


def ensure_fonts():
    """Use installed fonts, including the host fonts on the private WSL test machine."""
    from pathlib import Path
    from PyQt6.QtGui import QFontDatabase as Fonts
    from PyQt6.QtCore import QCoreApplication
    app=QCoreApplication.instance()
    if not app or hasattr(app,'orbit_font_check'):return
    import os
    ws=Fonts.WritingSystem
    base=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts' if os.name=='nt' else Path('/mnt/c/Windows/Fonts')
    for script,filename in ((ws.SimplifiedChinese,'msyh.ttc'),(ws.Japanese,'YuGothR.ttc'),(ws.Korean,'malgun.ttf')):
        if Fonts.families(script):continue
        font=base/filename
        if font.is_file():Fonts.addApplicationFont(str(font))
    app.orbit_font_check=True


def qt_language(code):
    from PyQt6.QtCore import QCoreApplication, QLibraryInfo, QTranslator
    app=QCoreApplication.instance()
    ensure_fonts()
    if not app or getattr(app,'orbit_qt_language',None)==code:return
    old=getattr(app,'orbit_translator',None)
    if old:
        app.removeTranslator(old)
        old.deleteLater()
    app.orbit_translator=None
    app.orbit_qt_language=code
    if code!='en':
        translator=QTranslator(app)
        if translator.load('qtbase_'+code,QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(translator)
            app.orbit_translator=translator


def extend_pages():
    """Supplement the standard reviewed-phrase tables before page construction."""
    from src import i18n
    import strings_pages
    extra=set()
    for line in strings_pages.ROWS.splitlines():
        if not line.strip():continue
        source=line.partition('|')[0].strip().replace('\\n','\n')
        row=catalog()[key(source)]
        for code in CODES[1:]:
            i18n.UI_PHRASES_BY_LANGUAGE[code].setdefault(source,row[code])
        extra.add(source)
    i18n.SOURCE_PHRASE_SET=i18n.SOURCE_PHRASE_SET.union(extra)


def bind(root, *, children=True, combo=False):
    """Bind only declared static UI surfaces. Never visit roster rows or user input."""
    from PyQt6.QtWidgets import QWidget,QLabel,QAbstractButton,QComboBox,QLineEdit,QDialog
    from PyQt6.QtCore import QSignalBlocker
    def field(widget,tag,get,put):
        source=widget.property('orbitSource'+tag)
        text=get()
        if source is None or text!=widget.property('orbitRendered'+tag):
            if not text or key(text) not in catalog():return
            source=text
            widget.setProperty('orbitSource'+tag,text)
        rendered=tr(source)
        if rendered!=text:put(rendered)
        widget.setProperty('orbitRendered'+tag,rendered)
    for x in ([root]+root.findChildren(QWidget) if children else [root]):
        if x.property('orbitUserText') or x.property('i18nIgnore'):continue
        if isinstance(x,(QLabel,QAbstractButton)):
            field(x,'Label',x.text,x.setText)
        elif isinstance(x,QLineEdit):
            field(x,'Placeholder',x.placeholderText,x.setPlaceholderText)
        elif combo and isinstance(x,QComboBox):
            with QSignalBlocker(x):
                for i in range(x.count()):
                    field(x,'Choice'+str(i),lambda:x.itemText(i),lambda t:x.setItemText(i,t))
        if isinstance(x,QDialog):field(x,'Title',x.windowTitle,x.setWindowTitle)
        field(x,'Name',x.accessibleName,x.setAccessibleName)
        field(x,'Detail',x.accessibleDescription,x.setAccessibleDescription)
        field(x,'Tip',x.toolTip,x.setToolTip)


def refresh(w,*args):
    if not w._mounted:return
    from PyQt6.QtWidgets import QAbstractButton,QLabel
    qt_language(language())
    from src.constants import APP_VERSION
    w._settings_page.version_label.setText(tr('Version {version}',version=APP_VERSION))
    w._status_bar.version_label.setToolTip(tr("EveJS Launcher")+" · "+APP_VERSION)
    for button,label,shortcut in ((w.guide,"Quick tour","F1"),(w.style_key,"Appearance and sound","Ctrl+,"),(w._find,"Find a command","Ctrl+K")):
        button.setToolTip(tr(label)+'   '+shortcut)
        button.setAccessibleName(tr(label))
    for node in (w.picker,w.audio_widget,w._title_bar):
        bind(node)
    for item in (w._installation_bar, w._save_migration_page,w._settings_page.save_btn,
                 w._tools_page.evejs_update_button,*w._installation_bar.management_buttons,
                 w.deck.all,w.deck.back,w.deck.next):
        bind(item,children=False)
    for name in ('effects_demo','script_add_button','scripts_toggle'):
        if hasattr(w,name):bind(getattr(w,name),children=False)
    for name in ('linux_maintenance_button','check_btn','proxy_url_edit'):
        widget=getattr(w._settings_page,name,None)
        if widget is not None:bind(widget,children=False)
    if w.special:
        w._settings_page.check_btn.setToolTip(tr('Check for public EveJS Launcher updates.'))
    maintenance=getattr(w._settings_page,'linux_maintenance_button',None)
    if maintenance is not None:
        maintenance.setToolTip(tr(_MAINTENANCE))
    for card in w._tools_page.tool_cards():
        definition=card.tool.definition
        if not card._feedback_action_id:
            card.status_label.setToolTip(card.status_label.text()+'\n'+str(definition.relative_entrypoint))
        for action in card.tool.actions:
            button=card.action_buttons.get(action.id)
            if button is None:continue
            verb=tr(action.label)
            if action.available:
                target=tr('selected Docker Compose target') if action.dispatch_kind.value=='docker_compose' else str(definition.relative_entrypoint)
                button.setToolTip(verb+': '+target)
            else:button.setToolTip(tr(action.unavailable_reason))
            button.setAccessibleName(verb+' '+definition.name)
    if w.special:
        page=w._lu_page
        if not w.lab_mode and hasattr(page,'refresh_summary'):
            page.refresh_summary()
        if w.lab_mode:
            bind(page)
            page.feature_label.setText('\n'.join(tr(label)+': '+tr('enabled in config' if flag else 'disabled in config')
                for label,flag in page.inspection.features))
        if hasattr(w._settings_page,'startup_installation_combo'):
            box=w._settings_page.startup_installation_combo
            if box.count() and not box.itemData(0):box.setItemText(0,tr('Installation chooser'))
    studio=getattr(w,'studio',None)
    if studio:
        bind(studio.preferences.box,combo=True)
        if hasattr(studio,'logo'):bind(studio.logo,children=False)
        for item in (studio.page.add_zip_btn,studio.page.check_updates_btn,studio.page.sort_mods_btn):
            bind(item,children=False)
        if hasattr(studio,'retranslate'):studio.retranslate()
        else:studio.preferences.refresh()
        w._characters_page.set_launch_available(False)
        w.deck.controls()
    w.picker.sync()
    if hasattr(w,'settings_views'):w.settings_views.refresh()
    if w.lyra.dialog is not None:bind(w.lyra.dialog)
    w.lyra.changed.emit()
    w.deck.refresh()
    w.deck._arrange()
    w.deck.update()
    w.sync_chrome()
    w._status_bar._queue_footer_fit()


def mount(w):
    from PyQt6.QtCore import QObject,QEvent
    from PyQt6.QtWidgets import QApplication,QDialog,QFileDialog,QMessageBox
    class DialogLabels(QObject):
        def eventFilter(self,obj,event):
            # The backend selector refreshes this tooltip independently of language changes.
            if event.type()==QEvent.Type.ToolTipChange and obj is getattr(w._settings_page,'linux_maintenance_button',None):
                if obj.toolTip()==_MAINTENANCE and language()!='en':obj.setToolTip(tr(_MAINTENANCE))
            if event.type()==QEvent.Type.Show and isinstance(obj,QDialog) and w.isAncestorOf(obj):
                if isinstance(obj,(QFileDialog,QMessageBox)) or obj.property('orbitUserText'):return False
                if obj.objectName() in ('samplePicker','orbitPlaythrough','orbitSound'):
                    bind(obj)
            return False
    w._orbit_dialog_labels=DialogLabels(w)
    w._watch_ui(w._orbit_dialog_labels, QEvent.Type.Show, QEvent.Type.ToolTipChange)
    def changed(code):
        choose_language(code)
        refresh(w)
    w._status_bar.language_changed.connect(changed)
    refresh(w)
