"""Missing installations have an inline message and an explicit manual warning."""
from types import SimpleNamespace


def test_a_missing_old_folder_is_not_a_mod_failure_in_the_new_world():
    from error_sources import _inventory_notice
    from src.core.discovery import MISSING_INSTALLATION
    from src.i18n import translate_ui_phrase

    status = SimpleNamespace(registry_error=translate_ui_phrase(MISSING_INSTALLATION))
    assert _inventory_notice(status) == ""
    status.state_error = "Invalid mod state"
    status.management_errors = {"a": "Unable to update", "b": "Unable to update"}
    assert _inventory_notice(status) == "Invalid mod state\nUnable to update"
    status.registry_error = "Unreadable registry"
    assert _inventory_notice(status).splitlines() == ["Unreadable registry", "Invalid mod state", "Unable to update"]
