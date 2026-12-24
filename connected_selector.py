"""The Authors installation registry, presented in EveJS's diagonal selector."""
from time import monotonic

from PyQt6.QtCore import QEvent, QTimer, QSize, Qt, QSignalBlocker
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel,
                             QMenu, QPushButton, QSizeGrip, QWidget)

from banner_motion import BannerMotion
import empires
import orbit_i18n
from orbit_i18n import tr
from selector_scene import CAST, STUDIO, SelectorScene, hull


from installation_routes import SetupRoutes, menu_for
from src.core.discovery import installation_folder_present


class ConnectedSelector(SetupRoutes, SelectorScene):
    def __init__(self, window):
        super().__init__(window)
        self.hide()
        self.phase = "closed"
        self.pressed = None
        self.introduced = False
        self.awaiting_profile = window._requires_chooser()
        self.rows = ((), ())
        self._recovery_row = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header = QFrame(self)
        top = QHBoxLayout(self.header)
        top.setContentsMargins(146, 0, 6, 0)
        top.setSpacing(3)
        self.heading = QLabel()
        self.heading.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        top.addWidget(self.heading)
        top.addStretch()
        self.lang = QComboBox()
        for code, name in orbit_i18n.language_options():
            self.lang.addItem(name, code)
        self.lang.currentIndexChanged.connect(self.change_language)
        top.addWidget(self.lang)
        top.addSpacing(16)
        for key in ("music", "voice", "mute"):
            b = QPushButton()
            b.setFixedSize(44, 44)
            b.setIconSize(QSize(22, 22))
            setattr(self, key, b)
            top.addWidget(b)
        for label, slot in (("—", window.showMinimized), ("□", self.zoom), ("✕", window.close)):
            b = QPushButton(label)
            b.setFixedSize(46, 36)
            b.clicked.connect(slot)
            top.addWidget(b)
        self.footer = QFrame(self)
        bottom = QHBoxLayout(self.footer)
        bottom.setContentsMargins(23, 0, 12, 0)
        self.back = QPushButton()
        self.back.clicked.connect(self.back_to_home)
        bottom.addWidget(self.back)
        self.manage = QPushButton()
        self.manage.setObjectName("manageInstallations")
        self.manage.clicked.connect(self.management)
        bottom.addWidget(self.manage)
        bottom.addStretch()
        bottom.addWidget(QLabel("EveJS    /    CHOOSE A PLAYTHROUGH"))
        bottom.addWidget(QSizeGrip(self.footer))
        for bar in (self.header, self.footer):
            bar.setCursor(Qt.CursorShape.ArrowCursor)
            for b in bar.findChildren((QComboBox, QPushButton)):
                b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bind_audio(window.lyra)
        self.setGeometry(window.rect())
        self.stamp = monotonic()
        self.logo = QPushButton(window.wordmark)
        window.wordmark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.logo.setGeometry(window.wordmark.rect())
        self.logo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logo.setStyleSheet("QPushButton{border:none;background:transparent}"
                               "QPushButton:hover,QPushButton:focus{border-bottom:2px solid #78c2ee}")
        self.logo.clicked.connect(self.choose)
        self.logo.show()
        window._status_bar.language_changed.connect(self.retranslate)
        self.retranslate()

    def retranslate(self):
        self.heading.setText(tr("Choose your edition"))
        self.back.setText("‹  "+tr("Back"))
        self.back.setVisible(not self.shell._requires_chooser())
        self.manage.setText("+  "+tr("Add installation"))
        self.logo.setAccessibleName(tr("Switch editions"))
        self.logo.setToolTip(tr("Switch editions"))
        self.setAccessibleName(self.heading.text() + "   ←   EveJS Classic      Living Universe   →")
        with QSignalBlocker(self.lang):
            self.lang.setCurrentIndex(self.lang.findData(orbit_i18n.language()))
        self.sync_audio()
        self.update()

    def change_language(self):
        orbit_i18n.choose_language(self.lang.currentData())
        self.retranslate()

    def registry(self):
        # Reuse the controller's installation_kind resolution and labels. Do
        # not scan folders or change either stock selector during hover.
        w = self.shell
        choices = w._lu_home_choices
        bar = w._installation_bar.selector
        entries = {item["id"]: item["settings"].get("evejs_root", "")
                   for item in w._cfg.get("installation_profiles", [])}
        groups = []
        for combo in (choices.evejs_selector, choices.lu_selector):
            rows = []
            for n in range(combo.count()):
                identity = combo.itemData(n)
                index = bar.findData(identity)
                if identity and index >= 0 and entries.get(identity):
                    rows.append((identity, bar.itemText(index), entries[identity]))
            groups.append(tuple(rows))
        return tuple(groups)

    def labels(self, side, edition):
        rows = self.rows[side]
        if not rows:
            from src.core.lu_pending import pending
            if side == 1 and pending():
                return "Setup paused", "Continue Living Universe setup"
            return tr("No installation yet"), tr("Set up {edition}", edition=edition)
        if side == 1:
            from src.core.lu_pending import pending
            if pending():
                return "Setup paused", "Continue setup or open a playthrough"
        if len(rows) == 1:
            if side == 1 and rows[0] == self._recovery_row:
                from src.i18n import translate_ui_phrase
                return rows[0][1], translate_ui_phrase("Recover world update…")
            return rows[0][1], tr("Open {edition}", edition=edition)
        return tr("Playthrough") + f"   ×   {len(rows)}", tr("Choose installation")

    def sync(self):
        if self.phase == "closed" and not self.shell._requires_chooser() and not self.introduced:
            self.introduced = True
            import welcome
            welcome.start(self.shell)
        elif self.phase == "idle":
            # main.py applies the saved startup profile after ownership
            # recovery. Only follow a successful stock opening.
            if self.awaiting_profile and not self.shell._requires_chooser():
                self.finish()
                return
            self.rows = self.registry()
            self.update()

    def choose(self):
        w = self.shell
        if self.phase != "closed" or w._close_in_progress or getattr(w, "tour_active", False):
            return
        if w.editions and not w._requires_chooser() and not w.editions.allow(navigate=True):
            return
        if w._stack.currentIndex() != 0:
            w.go_page(0)
            if w._stack.currentIndex() != 0:
                return
        w._page_reveal.finish()
        self.rows = self.registry()
        # One lookup when the chooser opens. Never inspect files while painting.
        self._recovery_row = next((row for row in self.rows[1]
                                   if w._missing_lu_review(row[0], row[2])), None)
        w.deck.film.pause()
        self.race = w.empire
        self.cast = CAST[self.race]
        self.sky = QPixmap(str(STUDIO / "sky" / (self.race + ".png")))
        self.missing_art = False
        try:
            if self.sky.isNull() or any(hull(name).isNull() for name in self.cast):
                raise ValueError("Missing selector art")
        except ValueError:
            self.missing_art = True
        self.ink, bg, border = empires.PALETTES[self.race]
        self.setStyleSheet("""
            QFrame,QLabel {background:transparent;color:#d8e0e5;border:none;font-size:13px}
            QPushButton,QComboBox {background:transparent;color:#e4edf5;border:1px solid transparent;
                                   border-radius:4px;padding:5px;font-size:14px}
            QComboBox {min-width:100px;padding-right:20px}
            QComboBox,QPushButton#manageInstallations {background:@bg;border:1px solid @border}
            QComboBox QAbstractItemView {background:@bg;color:white;selection-background-color:@border}
            QPushButton:hover,QPushButton:focus {color:@ink;background:@border}
        """.replace("@bg", bg).replace("@ink", self.ink).replace("@border", border))
        self.reduced = self.missing_art or w._pref_reduced
        self.retranslate()
        QApplication.instance().installEventFilter(self)
        self.audio.music_meter.bind(self.music)
        self.stamp = monotonic()
        self.setGeometry(w.rect())
        if not w._requires_chooser() and w.deck.isVisible():
            self.audio.event_cue("ui-undock")
            if not self.reduced:
                self.picked = int(w.deck.station_view)
                self.bias = -1. if self.picked else 1.
                self.travel = 1.
                self.banner(True)
                return
        self.idle()

    def idle(self):
        self.phase = "idle"
        self.bias = self.travel = self.dock = 0.
        self.pressed = self.hover = self.picked = self.hit = self.motion = None
        self.transit(False)
        self.show()
        self.raise_()
        self.setFocus()
        if self.reduced:
            self.clock.stop()
        else:
            self.clock.start()
        self.update()

    def select(self, side):
        w = self.shell
        if self.phase != "idle" or w._close_in_progress:
            return
        if w.editions:w.editions.cancel_preference()
        self.focus_sound.stop()
        rows = self.rows[side]
        if not rows:
            self.management(side=side)
            return
        self.phase = "choosing"
        row = rows[0]
        from src.core.lu_pending import pending
        paused = side == 1 and pending()
        if len(rows) > 1 or paused:
            menu = menu_for(self, self.race)
            resume = menu.addAction("Continue Living Universe setup") if paused else None
            from src.i18n import translate_ui_phrase
            options = {}
            for item in rows:
                label = item[1].replace("&", "&&")
                if side == 1 and item == self._recovery_row:
                    label += "  ·  " + translate_ui_phrase("Recover world update…")
                options[menu.addAction(label)] = item
            pos = self.rect().center()
            pos.setX(self.width() * (3 if side else 1) // 4)
            selected = menu.exec(self.mapToGlobal(pos))
            menu.deleteLater()
            if resume is not None and selected is resume:
                self.phase = "idle"
                self.management(side=side)
                return
            row = options.get(selected)
        bar = w._installation_bar.selector
        if not row or w._close_in_progress or not bar.isEnabled() or rows != self.registry()[side]:
            self.phase = "idle"
            self.sync()
            return
        if not installation_folder_present(row[2]):
            if side == 1 and w._open_missing_lu_review(row[0], row[2]):
                self.finish()
                return
            self.phase = "idle"
            self.missing_installation(row, side)
            return
        identity = row[0]
        # This is the exact stock chooser action. It owns Settings draft,
        # runtime and operation rejection, profile persistence and Home routing.
        w._open_home_installation(identity)
        if (w._requires_chooser() or w._cfg.get("active_installation_profile") != identity
                or bar.currentData() != identity or w._stack.currentIndex() != 0):
            self.phase = "idle"
            self.sync()
            return
        w.return_home()
        w._page_reveal.finish()
        w.deck.refresh()
        self.raise_()
        self.audio.event_cue("ui-open")
        if self.reduced or not w.deck.isVisible() or w.deck.station_view != bool(side):
            self.finish()
            return
        self.picked = side
        self.transit(True)
        self.phase = "expand"
        self.started = monotonic()
        self.clock.start()

    def missing_installation(self, row, side, *, anchor=None):
        """Keep the original registration intact and offer the normal checked setup."""
        from PyQt6.QtWidgets import QMessageBox
        w = self.shell
        previous = w._cfg.get("active_installation_profile")
        notice = QMessageBox(w)
        notice.setWindowTitle(tr("Choose installation"))
        notice.setIcon(QMessageBox.Icon.Information)
        notice.setTextFormat(Qt.TextFormat.PlainText)
        notice.setText(tr("Playthrough folder unavailable") + "\n\n" + row[1] + "\n" + row[2])
        notice.setInformativeText(tr(
            "Reconnect the drive and try again, or choose another folder. "
            "Your saved entry stays in the list. No game files will be moved or deleted."))
        choose = notice.addButton(tr("Use existing LU setup" if side else "Choose EveJS folder"),
                                  QMessageBox.ButtonRole.ActionRole)
        add = notice.addButton(tr("Add installation"), QMessageBox.ButtonRole.ActionRole)
        # The active entry cannot be removed; any other can, registration only.
        remove = (notice.addButton(tr("Remove this entry"), QMessageBox.ButtonRole.DestructiveRole)
                  if row[0] != previous else None)
        cancel = notice.addButton(QMessageBox.StandardButton.Cancel)
        notice.setDefaultButton(cancel)
        notice.exec()
        clicked = notice.clickedButton()
        notice.deleteLater()
        if (self.phase != ("closed" if anchor is not None else "idle") or w._close_in_progress
                or w._cfg.get("active_installation_profile") != previous
                or row not in self.registry()[side]):
            return
        route = {"anchor": anchor} if anchor is not None else {}
        if clicked is choose:
            # Registration still runs all normal runtime, version and folder checks.
            self.management(side=side, existing=True, **route)
        elif clicked is add:
            self.management(**route)
        elif remove is not None and clicked is remove:
            # Registration only; the dialog above says no files are touched.
            bar = w._installation_bar
            if not bar.rejection():
                from src.core.installation_profiles import remove_profile, InstallationProfileError
                try:
                    bar._apply(remove_profile(w._cfg, row[0]))
                except (InstallationProfileError, OSError):
                    pass

    def finish(self):
        self.clock.stop()
        self.focus_sound.stop()
        self.hide()
        QApplication.instance().removeEventFilter(self)
        self.phase = "closed"
        self.shell.deck.film.pending.start()
        self.awaiting_profile = False
        self.motion = None
        self.audio.music_meter.bind(self.shell.music)
        self.audio.place()
        self.shell.setFocus()
        self.sync()

    def transit(self, on):
        for item in (self.heading, self.lang, self.footer):
            item.setVisible(not on)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, self.motion is None)

    def banner(self, outward):
        self.phase = "undock" if outward else "dock"
        self.dock = float(outward)
        self.motion = BannerMotion(self, self.shell.deck, hull)
        self.started = self.stamp = monotonic()
        self.transit(True)
        self.show()
        self.raise_()
        self.setFocus()
        self.clock.start()
        self.update()

    def tick(self):
        now = monotonic()
        dt = min(.25, now - self.stamp)
        self.stamp = now
        if self.shell.isMinimized() or not self.isVisible():
            return
        if self.motion is None:
            self.time += dt
        if self.phase == "idle":
            target = 0 if self.hover is None else 1 - 2 * self.hover
            self.bias += (target - self.bias) * (1 - .001 ** (dt * 1.6))
        elif self.phase == "expand":
            self.travel = empires.ease((now - self.started) / .43)
            if self.travel >= 1:
                self.shell.deck.arrive()
                self.banner(False)
                return
        elif self.phase in ("dock", "undock"):
            outward = self.phase == "undock"
            t = min(1., (now - self.started) / (.48 if outward else .69))
            self.dock = 1. - t if outward else t
            if t >= 1:
                if not outward:
                    self.finish()
                    return
                self.motion = None
                self.phase = "part"
                self.started = now
                self.transit(True)
        elif self.phase == "part":
            self.travel = 1. - empires.ease((now - self.started) / .34)
            if self.travel <= 0:
                self.idle()
                return
        self.update()

    def sound_focus(self):
        if self.isVisible() and self.phase == "idle" and self.hover is not None and not self.shell.isMinimized():
            self.audio.event_cue("ui-living" if self.hover else "ui-classic")

    def leaveEvent(self, event):
        self.hover_at(None)

    def mousePressEvent(self, event):
        if self.phase == "idle" and event.button() == Qt.MouseButton.LeftButton:
            self.pressed = (self.side(event.position()), self.rows)

    def mouseReleaseEvent(self, event):
        side = self.side(event.position())
        pressed, self.pressed = self.pressed, None
        if event.button() == Qt.MouseButton.LeftButton and side is not None and pressed == (side, self.rows):
            self.select(side)

    def keyPressEvent(self, event):
        if self.phase != "idle" or event.isAutoRepeat():
            return
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.hover_at(int(event.key() == Qt.Key.Key_Right))
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self.hover is not None:
            self.select(self.hover)
        elif event.key() == Qt.Key.Key_Escape:
            self.back_to_home()
        else:
            super().keyPressEvent(event)

    def zoom(self):
        if self.shell.isMaximized():
            self.shell.showNormal()
        else:
            self.shell.showMaximized()

    def resizeEvent(self, event):
        self.header.setGeometry(0, 0, self.width(), 56)
        self.footer.setGeometry(0, self.height() - 55, self.width(), 55)

    def showEvent(self, event):
        self.stamp = monotonic()
        if not self.reduced:
            self.clock.start()

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.Enter and obj in (self.header, self.footer):
            self.hover_at(None)
        if kind == QEvent.Type.ShortcutOverride and isinstance(obj, QWidget) and obj.window() is self.shell:
            event.accept()
            return True
        if kind == QEvent.Type.FocusIn and isinstance(obj, QWidget) and obj.window() is self.shell:
            if obj is not self and not self.isAncestorOf(obj) and self.isVisible():
                self.setFocus()
                return True
        if kind == QEvent.Type.ZOrderChange and obj is self.audio.doll and self.isVisible():
            QTimer.singleShot(0, self.raise_)
        if obj is self.shell and kind in (QEvent.Type.Resize, QEvent.Type.Show):
            self.setGeometry(obj.rect())
            if not self.isHidden():
                QTimer.singleShot(0, self.raise_)
        if obj is self.header:
            if kind == QEvent.Type.MouseButtonDblClick:
                self.zoom()
            elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                if self.shell.windowHandle():
                    self.shell.windowHandle().startSystemMove()
        return False


def mount(window):
    window.connected_selector = selector = ConnectedSelector(window)
    window._lu_welcome.hide()
    if window._requires_chooser():
        selector.choose()
    else:
        selector.sync()
    return selector
