import pytest

from src.core import pilot_template as template
from src.core.pilot_mapping import MappingError


def row(name="ModifierRow", field=95):
    tag = {"type": "token", "value": "eve.common.script.paperDoll.paperDollDefinitions." + name}
    return {"type": "objectex2", "header": [[tag, 22, field, None]], "list": [], "dict": []}


def test_only_known_local_doll_rows_accept_type_markers():
    for name in ("AppearanceRow", "ColorSelectionRow", "ModifierRow", "SculptingRow"):
        template._doll(row(name), {140000005}, appearance=True)
    with pytest.raises(MappingError):
        template._doll(row(), set())
    for bad in (row("OtherRow"), row(field=140000005), row(field="password"),
                row(field="token"), dict(row(), extra="hidden"), dict(row(), header=[]),
                dict(row(), list=[1]), {"type": "token", "value": "ModifierRow"}):
        with pytest.raises(MappingError):
            template._doll(bad, {140000005}, appearance=True)


def test_wide_module_ids_are_local_only():
    from src.core import pilot_archive as archive
    item = dict(itemID=9988400000104, typeID=21857, ownerID=140000005,
                locationID=9988400000103, flagID=19, quantity=-1, stacksize=1,
                singleton=1, groupID=46, categoryID=7, moduleState={"skillPoints": 0})
    args = item, str(item["itemID"]), item["ownerID"]
    archive._item(*args, local_template=True)
    with pytest.raises(archive.ArchiveError):
        archive._item(*args)
    item["moduleState"]["skillPoints"] = 123
    with pytest.raises(archive.ArchiveError):
        archive._item(*args, local_template=True)


def test_pilot_setup_hint_clears_after_redesign():
    from PyQt6.QtWidgets import QApplication
    from src.widgets.character_card import CharacterCard, Status
    app = QApplication.instance() or QApplication([])
    card = CharacterCard("Pilot", "QA Template", 140010001)
    card.needs_appearance = True
    card.set_status(Status.READY)
    assert "SET UP PILOT" == card._launch_btn.text()
    assert "appearance" in card._launch_btn.toolTip()
    card.needs_appearance = False
    card.set_status(Status.READY)
    assert card._launch_btn.text() == "LAUNCH" and not card._launch_btn.toolTip()
    card.close()
