"""Kopf- bzw. Statusleiste statt Menü- und Statusleiste (#52), über MainWindow + FakeGateway."""

import re

import pytest
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QStatusBar

from fritz_callhistory.config import Config
from fritz_callhistory.fritz.exceptions import FritzBoxConnectionError
from fritz_callhistory.gui.main_window import MainWindow
from tests.fakes import FakeGateway

LAYOUTS = ["classic", "people"]


def _window(qtbot, connection, layout, *, has_credentials=True, **gateway_kwargs):
    config = Config(layout=layout)
    gateway = FakeGateway(config, has_credentials=has_credentials, **gateway_kwargs)
    window = MainWindow(connection, config, gateway)
    qtbot.addWidget(window)
    return window, gateway


def _settled(qtbot, window, gateway):
    qtbot.waitUntil(lambda: gateway.count("sync") == 1, timeout=3000)
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("sync"))


def _menu_actions(window):
    return {a.text(): a for a in window._layout.chrome.menu_button.menu().actions()}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_no_menu_bar_and_no_status_bar(qtbot, connection, layout):
    window, _ = _window(qtbot, connection, layout)

    assert window.findChildren(QStatusBar) == []
    assert window.menuWidget() is None


@pytest.mark.parametrize("layout", LAYOUTS)
def test_menu_button_lists_the_former_menu_actions(qtbot, connection, layout):
    window, _ = _window(qtbot, connection, layout)

    assert list(_menu_actions(window)) == [
        "Dunkles Design",
        "Einstellungen…",
        "Zugangsdaten ändern…",
        "Nach Updates suchen…",
        "Über…",
    ]
    assert not _menu_actions(window)["Nach Updates suchen…"].isEnabled()


@pytest.mark.parametrize("layout", LAYOUTS)
def test_menu_entries_open_their_dialogs(qtbot, connection, mocker, layout):
    settings = mocker.patch("fritz_callhistory.gui.main_window.SettingsDialog.exec", return_value=0)
    credentials = mocker.patch(
        "fritz_callhistory.gui.main_window.CredentialsDialog.exec", return_value=0
    )
    about = mocker.patch("fritz_callhistory.gui.main_window.show_about_dialog")
    window, _ = _window(qtbot, connection, layout)
    actions = _menu_actions(window)

    actions["Einstellungen…"].trigger()
    actions["Zugangsdaten ändern…"].trigger()
    actions["Über…"].trigger()

    settings.assert_called_once()
    credentials.assert_called_once()
    about.assert_called_once_with(window)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_refresh_button_syncs_and_shows_stand_and_connection(qtbot, connection, layout):
    window, gateway = _window(qtbot, connection, layout)
    _settled(qtbot, window, gateway)
    chrome = window._layout.chrome
    assert chrome.connection_label.text() == "fritz.box verbunden"
    assert chrome.connection_dot.property("state") == "ok"
    assert re.fullmatch(r"Stand \d\d:\d\d", chrome.synced_label.text())

    chrome.refresh_button.click()

    qtbot.waitUntil(lambda: gateway.count("sync") == 2, timeout=3000)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_refresh_button_is_disabled_without_credentials(qtbot, connection, layout):
    window, _ = _window(qtbot, connection, layout, has_credentials=False)

    assert not window._layout.chrome.refresh_button.isEnabled()


@pytest.mark.parametrize("layout", LAYOUTS)
def test_sync_failure_shows_connection_lost_and_error(qtbot, connection, layout):
    window, _ = _window(
        qtbot, connection, layout, errors={"sync": FritzBoxConnectionError("keine Verbindung")}
    )
    chrome = window._layout.chrome

    qtbot.waitUntil(lambda: chrome.connection_dot.property("state") == "error", timeout=3000)
    assert chrome.connection_label.text() != "fritz.box verbunden"
    assert "keine Verbindung" in chrome.message()


@pytest.mark.parametrize("layout", LAYOUTS)
def test_call_monitor_connection_loss_marks_connection_lost(qtbot, connection, layout):
    window, gateway = _window(qtbot, connection, layout)
    _settled(qtbot, window, gateway)

    window._on_call_monitor_connection_lost("refused")

    assert window._layout.chrome.connection_dot.property("state") == "error"


@pytest.mark.parametrize("layout", LAYOUTS)
def test_dial_feedback_appears_in_the_chrome(qtbot, connection, layout):
    window, gateway = _window(qtbot, connection, layout)
    _settled(qtbot, window, gateway)

    window._dial_number("+491234567")

    qtbot.waitUntil(lambda: "Anruf ausgelöst" in window._layout.message(), timeout=3000)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_f5_still_triggers_sync(qtbot, connection, layout):
    window, gateway = _window(qtbot, connection, layout)
    _settled(qtbot, window, gateway)

    assert window._sync_action.shortcut() == QKeySequence("F5")
    assert window._sync_action in window.actions()
    window._sync_action.trigger()

    qtbot.waitUntil(lambda: gateway.count("sync") == 2, timeout=3000)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_other_shortcuts_remain(qtbot, connection, layout):
    window, _ = _window(qtbot, connection, layout)

    assert window._focus_search_shortcut.key() == QKeySequence("/")
    assert window._focus_search_shortcut_ctrl_f.key() == QKeySequence("Ctrl+F")
    assert window._dial_selected_shortcut.key() == QKeySequence("Ctrl+D")
    assert [s.key().toString() for s in window._section_shortcuts] == [
        "Ctrl+1",
        "Ctrl+2",
        "Ctrl+3",
        "Ctrl+4",
    ]


@pytest.mark.parametrize("layout", LAYOUTS)
def test_import_from_box_enabled_follows_credentials(qtbot, connection, layout):
    window, _ = _window(qtbot, connection, layout, has_credentials=False)
    button = window._layout._backup_panel.import_from_box_button
    assert button.isEnabled() is window._layout.can_import_from_box

    window2, _ = _window(qtbot, connection, layout)
    button2 = window2._layout._backup_panel.import_from_box_button
    assert button2.isEnabled() is window2._layout.can_import_from_box


def test_switching_layout_keeps_header_and_strip_working(qtbot, connection):
    window, gateway = _window(qtbot, connection, "classic")
    _settled(qtbot, window, gateway)
    stand = window._layout.chrome.synced_label.text()
    window._layout.show_message("Hallo")

    window._apply_settings_change(Config(layout="people"))

    chrome = window._layout.chrome
    assert chrome.synced_label.text() == stand
    assert chrome.connection_label.text() == "fritz.box verbunden"
    assert chrome.message() == "Hallo"
    assert "Einstellungen…" in _menu_actions(window)
    chrome.refresh_button.click()
    qtbot.waitUntil(lambda: gateway.count("sync") == 2, timeout=3000)

    window._apply_settings_change(Config(layout="classic"))
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("sync"))
    window._layout.chrome.refresh_button.click()
    qtbot.waitUntil(lambda: gateway.count("sync") == 3, timeout=3000)


def test_people_strip_holds_backup_button(qtbot, connection):
    window, _ = _window(qtbot, connection, "people")

    assert window._layout.backup_button.parent() is window._layout.chrome


@pytest.mark.parametrize("layout", LAYOUTS)
def test_phonebook_and_backup_actions_are_reachable_in_backup_and_import(
    qtbot, connection, mocker, layout
):
    """Die früheren Menüpunkte (Telefonbuch importieren/exportieren, Von Box, Sicherung)
    liegen ohne Menüleiste im Bereich "Sicherung & Import"."""
    # Klassenweit ersetzen, bevor das Fenster seine Signale verbindet (sonst öffnen Dialoge).
    backup = mocker.patch.object(MainWindow, "_start_backup")
    restore = mocker.patch.object(MainWindow, "_start_restore")
    from_box = mocker.patch.object(MainWindow, "_open_phonebook_import_dialog")
    window, _ = _window(qtbot, connection, layout)
    shown = window._layout
    panel = shown._backup_panel
    imported = mocker.patch.object(shown._phonebook_tab, "import_from_file")
    exported = mocker.patch.object(shown._phonebook_tab, "export_to_file")

    panel.import_from_file_button.click()
    panel.export_to_file_button.click()
    panel.import_from_box_button.click()
    panel.backup_button.click()
    panel.restore_button.click()

    imported.assert_called_once()
    exported.assert_called_once()
    from_box.assert_called_once()
    backup.assert_called_once()
    restore.assert_called_once()
