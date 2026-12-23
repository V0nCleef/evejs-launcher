"""Regression for a returning player whose intro tour never ran."""
from PyQt6.QtCore import QSettings
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QStackedWidget, QWidget

from src.ui.save_guide import launch_button, SAVES_SEEN


def test_saves_reminder_before_any_tour_and_fast_character_switch(qapp, tmp_path, monkeypatch):
    stack = QStackedWidget()
    stack._stack = stack
    stack.intro_prefs = QSettings(str(tmp_path / "intro.ini"), QSettings.Format.IniFormat)
    page = stack._save_migration_page = QWidget()
    characters = QWidget()
    stack.addWidget(characters)
    stack.addWidget(page)
    button = launch_button(page)
    shown = []
    monkeypatch.setattr(button, "open_guide", lambda: shown.append(stack.currentWidget()))
    try:
        stack.show()
        stack.setCurrentWidget(page)
        assert button.reminder.isActive()
        stack.setCurrentWidget(characters)
        assert not button.reminder.isActive()
        button.first_visit()
        assert not shown
        stack.setCurrentWidget(page)
        QTest.qWait(450)
        assert shown == [page]
        stack.tour_active = True
        button.first_visit()
        stack.tour_active = False
        stack.intro_prefs.setValue(SAVES_SEEN, True)
        button.first_visit()
        assert shown == [page]
    finally:
        stack.close()
        stack.deleteLater()
