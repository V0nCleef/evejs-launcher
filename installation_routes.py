"""Setup actions for the private split view and the playthrough bar."""
from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtGui import QPainter, QColor
from PyQt6.QtWidgets import QApplication, QMenu, QPushButton
from orbit_i18n import tr
from wardrobe import color_set


def menu_for(parent, race):
    colors = color_set(race)
    menu = QMenu(parent)
    menu.setObjectName("installationActions")
    menu.setStyleSheet("""
        QMenu {background:%(deep)s;color:#edf2f6;border:1px solid %(dim)s;padding:6px;}
        QMenu::item {padding:10px 24px 10px 14px;border:1px solid transparent;border-radius:4px;}
        QMenu::item:selected {color:%(ink)s;background:%(card)s;border:1px solid %(border)s;}
        QMenu::separator {height:1px;background:%(border)s;margin:5px 10px;}
    """ % colors)
    return menu


def link_existing(w, dialog):
    """Keep the original wizard responsible for checks, cancellation and cleanup."""
    page=dialog.destination_page
    if not hasattr(page, "hold_notice"):
        page.setSubTitle(tr("Set up a new world or link an existing Living Universe folder."))
    link=page.link_existing=QPushButton(tr("Use existing LU setup"))
    link.setAutoDefault(False)
    page._body_scroll.widget().layout().insertWidget(2 if hasattr(page, "hold_notice") else 1,link)
    requested=False
    previous=(w._cfg.get("active_installation_profile"),w._cfg.get("evejs_root"))

    def request():
        nonlocal requested
        if (w._lu_install_dialog is not dialog or dialog.currentPage() is not page
                or dialog._cancel_pending or w._close_in_progress or dialog._setup_started):
            return
        requested=True
        link.setEnabled(False)
        dialog.reject()

    def open_existing():
        picker=getattr(w,"connected_selector",None)
        if (w._close_in_progress or w._lu_install_dialog is not None or not picker
                or QApplication.activeModalWidget() or QApplication.activePopupWidget()
                or previous!=(w._cfg.get("active_installation_profile"),w._cfg.get("evejs_root"))):
            return
        if picker.phase=="idle":
            picker.management(side=1,existing=True)
        elif picker.phase=="closed":
            w._open_existing_lu()

    def done(result):
        if requested and not result:
            QTimer.singleShot(0,open_existing)

    link.clicked.connect(request)
    dialog.finished.connect(done)


class SetupRoutes:
    def back_to_home(self):
        if self.phase=="idle" and not self.shell._requires_chooser():
            self.finish()

    def add_menu(self,anchor):
        w=self.shell
        menu=menu_for(w,w.empire)
        actions={menu.addAction(tr("Choose EveJS folder")):w._setup_existing_installation}
        from src.core.edition_saves import living
        from src.ui.world_dialog import create,active
        bar=w._installation_bar
        cfg,src=active(w)
        donors=[e for e in cfg['installation_profiles'] if e['settings'].get('evejs_root') and not living(e['settings'])]
        if donors:
            selected=src if src in donors else donors[0]
            actions[menu.addAction(tr("New EveJS Classic playthrough…"))]=lambda: create(bar,cfg,src,True,selected['id'])
        menu.addSeparator()
        actions[menu.addAction(tr("Install Living Universe"))]=w._open_lu_installer
        actions[menu.addAction(tr("Use existing LU setup"))]=w._open_existing_lu
        point=anchor.mapToGlobal(QPoint(0,-menu.sizeHint().height()-4))
        try:
            return actions.get(menu.exec(point))
        finally:
            menu.deleteLater()

    def management(self, checked=False, *, side=None, anchor=None, existing=False):
        w=self.shell
        on_home=anchor is not None
        expected="closed" if on_home else "idle"
        if (self.phase!=expected or w._close_in_progress or w._lu_install_dialog is not None
                or QApplication.activeModalWidget() or getattr(w,"tour_active",False)):
            return
        if w.editions:
            w.editions.cancel_preference()
        self.focus_sound.stop()
        self.pressed=None
        before=self.registry()
        identity=w._cfg.get("active_installation_profile")
        if side is None:
            choice=self.add_menu(anchor or self.manage)
        elif side==0:
            choice=w._setup_existing_installation
        else:
            choice=w._open_existing_lu if existing else w._open_lu_installer
        if (not choice or w._close_in_progress or self.phase!=expected or before!=self.registry()
                or identity!=w._cfg.get("active_installation_profile") or w._lu_install_dialog is not None):
            return
        # The controller checks again at the actual operation. A menu can be
        # open long enough for a service, task, client, or settings draft to change.
        from src.ui.installation_coordinator import setup_rejection
        if choice in (w._open_lu_installer, w._open_existing_lu, w._setup_existing_installation):
            reason=setup_rejection(w._installation_bar)
        else:
            reason=w._installation_bar.rejection()
        if reason:
            from edition_guard import explain
            explain(w,reason)
            return
        was_required=w._requires_chooser()
        prior=(identity,w._cfg.get("evejs_root"))
        choice()
        if on_home:
            return

        def settled(*_):
            if self.phase!="idle" or w._close_in_progress:
                return
            self.sync()
            current=(w._cfg.get("active_installation_profile"),w._cfg.get("evejs_root"))
            if (self.phase=="idle" and not w._requires_chooser() and
                    (was_required or prior!=current)):
                w.return_home()
                self.finish()

        if w._lu_install_dialog is not None:
            # New LU setup is asynchronous. Cancel always leaves the split intact.
            w._lu_install_dialog.finished.connect(settled)
        else:
            settled()

    def paintEvent(self,event):
        if not getattr(self,"missing_art",False):
            return super().paintEvent(event)
        # Keep both routes reachable if a local image was damaged.
        p=QPainter(self)
        try:
            c=color_set(self.race)
            p.fillRect(self.rect(),QColor(c["deep"]))
            for side, edition in enumerate(("EveJS Classic","Living Universe")):
                rect=self.rect().adjusted(0,58,0,-55)
                rect.setWidth(self.width()//2)
                rect.moveLeft(side*(self.width()//2))
                p.fillRect(rect,QColor(c["card"] if self.hover==side else c["bg"]))
                p.setPen(QColor(c["ink"]))
                p.drawText(rect,Qt.AlignmentFlag.AlignCenter,edition+"\n\n"+self.labels(side,edition)[1])
            self.rail(p,0)
        finally:
            p.end()

    def side(self,pos):
        if getattr(self,"missing_art",False):
            return int(pos.x()>=self.width()/2) if 58<=pos.y()<self.height()-55 else None
        return super().side(pos)
