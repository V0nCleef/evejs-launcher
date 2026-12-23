"""Read-only navigation in the existing Lyra spotlight. No dialogs or save actions."""
from PyQt6.QtCore import QEvent, QTimer
from PyQt6.QtWidgets import QPushButton

from .save_lessons import phrase


class LaunchButton(QPushButton):
    def __init__(self,page):
        super().__init__()
        self.page=page
        self.setObjectName("savesTour")
        self.setProperty("i18nIgnore",True)
        self.setAutoDefault(False)
        self.label()
        self.clicked.connect(self.open_guide)
        self.reminder=QTimer(self)
        self.reminder.setSingleShot(True)
        self.reminder.timeout.connect(self.first_visit)
        page.installEventFilter(self)

    def eventFilter(self,obj,event):
        if obj is self.page:
            if event.type()==QEvent.Type.Hide:
                self.reminder.stop()
            elif event.type()==QEvent.Type.Show and not getattr(obj.window(),"tour_active",False):
                self.reminder.start(350)
        return super().eventFilter(obj,event)

    def first_visit(self):
        page=self.page
        host=page.window()
        prefs=getattr(host,"intro_prefs",None)
        if (not page.isVisible() or getattr(host,"_save_migration_page",None) is not page
                or host._stack.currentWidget() is not page or getattr(host,"tour_active",False)
                or getattr(host,"audit",False) or getattr(host,"_close_in_progress",False)
                or prefs is None or prefs.value(SAVES_SEEN,False,type=bool)):
            return
        self.open_guide()

    def label(self):
        self.setText(phrase("button"))
        self.setAccessibleName(phrase("button"))
        self.setToolTip(phrase("help"))

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.Type.LanguageChange:
            self.label()

    def showEvent(self,event):
        self.label()
        super().showEvent(event)

    def open_guide(self):
        from tour_bubble import show
        host=self.page.window()
        if getattr(host,"_save_migration_page",None) is self.page and not self.page.busy:
            show(host,saves="saves")


def launch_button(page):
    return LaunchButton(page)


SAVES_SEEN="savesTourShownV1"


class SaveTour:
    def __init__(self,w):
        self.host=w
        self.page=getattr(w,"_save_migration_page",None)
        self.page_index=w._stack.indexOf(self.page) if self.page is not None else -1
        self.tab=None
        self.legs={}
        self.serial=0
        self.touched=False

    def available(self):
        page=self.page
        return bool(page and not page.busy and hasattr(page,"save_guide_scroll")
                    and hasattr(page.pilot_hangar.destinations,"shelf")
                    and self.page_index>=0)

    def remember_opened(self):
        self.host.intro_prefs.setValue(SAVES_SEEN,True)
        self.host.intro_prefs.sync()

    def steps(self):
        page=self.page
        self.tab=page.sections.currentIndex()
        self.scroll=page.save_guide_scroll
        self.offset=self.scroll.verticalScrollBar().value()
        self.side=self.scroll.horizontalScrollBar().value()
        rail=page.pilot_hangar.destinations
        self.rail=rail
        self.rail_offset=rail.verticalScrollBar().value()
        rows=[
            (0,page.backup_action,"backup"),
            (1,page.restore_action,"restore"),
            (2,page.source,"whole"),
            (2,page.bring,"market"),
            (2,page.review,"move"),
            (3,page.pilot_hangar.search,"inspect"),
            (3,rail.home,"drag"),
            (3,rail.shelf.put,"store"),
            (3,rail.shelf.copy,"copy"),
            (3,rail.home,"settings"),
            (3,rail.home,"paste"),
            (3,rail.add,"add"),
            (3,rail.manage,"edit"),
            (3,rail.manage,"rebuild"),
        ]
        items=[]
        for index,target,key in rows:
            heading=phrase(key)
            self.legs[heading]=index
            body=phrase(key+"_body")
            if index==3:
                warning=phrase("caution") if key in ("inspect","rebuild") else phrase("experimental")+" ·"
                body=warning+" "+body
            items.append((self.page_index,target,heading,body))
        return items

    def visit(self,target,heading,layer):
        self.serial+=1
        serial=self.serial
        slide=self.host._slide
        self.touched=True
        self.page.sections.setCurrentIndex(self.legs[heading])
        self.page._section_reveal.finish()
        def reveal():
            if self.serial!=serial or self.host._tour_layer is not layer or self.host._slide!=slide:
                return
            if target.isVisible():
                self.scroll.ensureWidgetVisible(target,10,12)
        # Tab changes and the compact board schedule their final geometry separately.
        QTimer.singleShot(0,reveal)
        QTimer.singleShot(170,reveal)

    def restore(self):
        self.serial+=1
        if not self.touched:return
        self.page.sections.setCurrentIndex(self.tab)
        self.page._section_reveal.finish()
        self.page.layout().activate()
        self.scroll.verticalScrollBar().setValue(self.offset)
        self.scroll.horizontalScrollBar().setValue(self.side)
        self.rail.verticalScrollBar().setValue(self.rail_offset)

    def focus(self,saves):
        if saves and self.page.save_guide_button.isVisible():self.page.save_guide_button.setFocus()
        else:self.host.guide.setFocus()

