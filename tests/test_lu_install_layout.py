"""Client source and destination must be distinguishable before running setup."""
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QLabel

from src.core import lu_linux_client
from src.core.discovery import resolve_client_tq_path
from src.widgets import lu_install_wizard as wizard


@pytest.mark.parametrize("backend", ["native", "docker"])
def test_install_folder_guidance_tracks_backend_and_reuse(qapp, tmp_path, monkeypatch, backend):
    monkeypatch.setattr(lu_linux_client, "steam_paths", lambda: ("", ""))
    dialog = wizard.LUInstallWizard(paused=True)
    page = dialog.destination_page
    try:
        mode = "linux_native" if wizard.IS_LINUX and backend == "native" else backend
        page.backend_combo.setCurrentIndex(page.backend_combo.findData(mode))
        assert page.backend_combo.currentData() == mode
        dialog.resize(720, 550)
        dialog.show()
        qapp.processEvents()
        body = page._body_scroll.widget()
        labels = {item.buddy(): item for item in body.findChildren(QLabel) if item.buddy()}
        assert labels[page.path_edit].property("setupHeading")
        assert page.path_edit.geometry().bottom() + 10 < page.use_existing.geometry().top()
        assert labels[page.client_edit].text() == page.client_edit.accessibleName()
        assert labels[page.client_edit].property("setupHeading")
        assert labels[page.client_edit].geometry().bottom() < page.client_help.geometry().top()
        assert page.client_help.geometry().bottom() < page.client_edit.geometry().top()
        assert page.client_edit.accessibleDescription() == page.client_help.text()
        assert page.client_help.height() >= page.client_help.heightForWidth(page.client_help.width())
        assert page.client_edit.width() > 0
        can_copy = wizard.IS_LINUX or backend == "docker"
        assert page.extracted_panel.isVisible() == can_copy
        assert "Select tq itself or the folder containing" in page.client_help.text()
        assert "ResFiles" in page.client_help.text()
        # Both examples describe a single input. Neither is the copy destination.
        examples = page.client_edit.placeholderText()
        direct, parent = (Path(value.strip()) for value in examples.split(" or "))
        assert direct.name == "tq" and direct.parent == parent
        assert page.client_edit.text() == ""
        assert page.client_edit.fontMetrics().horizontalAdvance(examples) < page.client_edit.width()
        if can_copy:
            assert page.extracted_panel.geometry().top() > page.client_edit.geometry().bottom()
            assert labels[page.copy_edit].text() != labels[page.client_edit].text()
            assert labels[page.copy_edit].property("setupHeading")
            assert "empty folder" in page.copy_edit.accessibleDescription()
            page.copy_edit.setText(str(tmp_path / "empty destination"))
        tq = tmp_path / "EVE" / "tq"
        (tq / "bin64").mkdir(parents=True)
        (tq / "start.ini").touch()
        (tq / "bin64" / "exefile.exe").touch()
        for folder in (tq.parent, tq):
            page.client_edit.setText(str(folder))
            inputs = page.current_inputs()
            assert Path(inputs.client_path) == folder
            assert resolve_client_tq_path(inputs.client_path) == tq
            assert (inputs.extracted is not None) == can_copy
            if can_copy:
                assert inputs.extracted.destination == page.copy_edit.text()
        page.use_existing.setChecked(True)
        qapp.processEvents()
        assert page.extracted_panel.isHidden()
        assert "Select tq itself or" not in page.client_help.text()
        assert "EVE-Copy" not in page.client_edit.placeholderText()
        assert "LU-Client" in page.client_edit.placeholderText()
        assert page.client_edit.accessibleDescription() == page.client_help.text()
        assert page.current_inputs().extracted is None
        page.use_separate.setChecked(True)
        qapp.processEvents()
        assert page.client_edit.placeholderText() == examples
        assert page.client_edit.text() == ""
        page._body_scroll.ensureWidgetVisible(page.check_button)
        qapp.processEvents()
        assert not page.check_button.visibleRegion().isEmpty()
        assert not dialog.busy
    finally:
        dialog.close()
        dialog.deleteLater()
        qapp.processEvents()
