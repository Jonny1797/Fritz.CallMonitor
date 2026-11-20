from datetime import date as Date
from datetime import timedelta
import threading

import pytest

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
)

from fritz_callhistory.config import Config
from fritz_callhistory.db.repository import (
    CallRepository,
    ContactRepository,
    LocalPhonebookRepository,
    SyncStateRepository,
    VoicemailRepository,
)
from fritz_callhistory.fritz.exceptions import (
    FritzBoxAuthError,
    FritzBoxConnectionError,
    FritzBoxError,
)
from fritz_callhistory.sync.history import GLOBAL_SEEN_KEY
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.gui.call_list import ROW_ROLE
from fritz_callhistory.gui.main_window import MainWindow
from fritz_callhistory.gui.phonebook_picker_dialog import PhonebookPickerDialog
from fritz_callhistory.gui.phonebook_view import PhonebookTab
from fritz_callhistory.gui.settings_dialog import SettingsDialog
from tests.conftest import has_window_focus
from tests.fakes import FakeGateway


def _make_window(
    connection,
    *,
    sync=None,
    dial=None,
    import_from_box=None,
    list_phonebooks=None,
    config=None,
    fritzbox_address=None,
    auto_sync_interval_minutes=None,
    show_incoming_call_popup=None,
    gateway=None,
):
    """Baut ein MainWindow mit FakeGateway. Die Schlüsselwörter sync/dial/import_from_box/
    list_phonebooks ersetzen die gleichnamige Gateway-Operation; ohne jede davon hat das Gateway keine Zugangsdaten. Ohne explizite
    Angabe gibt es keine Adresse (kein CallMonitor) und kein Auto-Sync-Intervall."""
    handlers = {
        name: fn
        for name, fn in (
            ("sync", sync),
            ("dial", dial),
            ("import_from_box", import_from_box),
            ("list_phonebooks", list_phonebooks),
        )
        if fn is not None
    }
    config = config or Config(
        address=fritzbox_address or "",
        sync_interval_minutes=auto_sync_interval_minutes or 0,
        **(
            {}
            if show_incoming_call_popup is None
            else {"show_incoming_call_popup": show_incoming_call_popup}
        ),
    )
    if gateway is None:
        gateway = FakeGateway(config, handlers=handlers, has_credentials=bool(handlers))
    return MainWindow(connection, config, gateway)


def test_sync_action_disabled_without_sync_fn(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    assert not window._sync_action.isEnabled()


def test_sync_action_updates_status_bar_and_reloads_on_success(qtbot, connection):
    window = _make_window(connection, sync=lambda: (2, 1))
    qtbot.addWidget(window)
    assert window._sync_action.isEnabled()

    window._sync_action.trigger()
    assert not window._sync_action.isEnabled()

    qtbot.waitUntil(lambda: "abgeschlossen" in window._layout.message(), timeout=3000)

    assert "2 neue Anrufe" in window._layout.message()
    assert window._sync_action.isEnabled()


def test_sync_runs_automatically_on_startup(qtbot, connection):
    window = _make_window(connection, sync=lambda: (2, 1))
    qtbot.addWidget(window)

    qtbot.waitUntil(lambda: "abgeschlossen" in window._layout.message(), timeout=3000)

    assert "2 neue Anrufe" in window._layout.message()


def test_sync_finished_clears_ended_live_calls(qtbot, connection):
    window = _make_window(connection, sync=lambda: (0, 0))
    qtbot.addWidget(window)
    window._layout._calls_tab.on_live_ring("1", "030 1234567", "069987654")
    window._layout._calls_tab.on_live_disconnected("1")
    assert window._layout._calls_tab.all_calls_view._list.count() == 1

    window._sync_action.trigger()
    qtbot.waitUntil(lambda: "abgeschlossen" in window._layout.message(), timeout=3000)

    assert window._layout._calls_tab.all_calls_view._list.count() == 0


def test_sync_action_shows_error_on_failure(qtbot, connection):
    def failing_sync():
        raise FritzBoxConnectionError("Box nicht erreichbar")

    window = _make_window(connection, sync=failing_sync)
    qtbot.addWidget(window)

    window._sync_action.trigger()
    qtbot.waitUntil(lambda: "fehlgeschlagen" in window._layout.message(), timeout=3000)

    assert "Box nicht erreichbar" in window._layout.message()
    assert window._sync_action.isEnabled()


def test_sync_action_auth_failure_manual_reprompts_and_retries(qtbot, connection, mocker):
    call_count = {"n": 0}

    def flaky_sync():
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise FritzBoxAuthError("401 Unauthorized")
        return (1, 0)

    # Der Start-Sync (QTimer.singleShot(0, ...)) würde sonst mit dem manuellen
    # Trigger um denselben sync-Aufruf konkurrieren, sobald der Event-Loop
    # während qtbot.waitUntil() läuft - hier deaktiviert, damit call_count
    # deterministisch nur den manuellen Trigger + dessen Retry zählt.
    mocker.patch("fritz_callhistory.gui.main_window.QTimer.singleShot")
    mocker.patch("fritz_callhistory.gui.main_window.config_module.load", return_value=Config())
    mock_warning = mocker.patch("fritz_callhistory.gui.main_window.QMessageBox.warning")
    mocker.patch(
        "fritz_callhistory.gui.main_window.CredentialsDialog.exec",
        return_value=QDialog.DialogCode.Accepted,
    )
    new_config = Config(username="admin2")
    mocker.patch(
        "fritz_callhistory.gui.main_window.CredentialsDialog.save", return_value=new_config
    )
    gateway = FakeGateway(handlers={"sync": flaky_sync})
    updated_configs = gateway.applied_configs

    window = _make_window(connection, gateway=gateway)
    qtbot.addWidget(window)

    window._sync_action.trigger()

    qtbot.waitUntil(lambda: "abgeschlossen" in window._layout.message(), timeout=3000)

    mock_warning.assert_called_once()
    assert updated_configs == [new_config]
    assert window._config is new_config
    assert window._sync_auth_declined is False
    assert call_count["n"] == 2


def test_on_sync_auth_failed_manual_decline_sets_declined_flag(qtbot, connection, mocker):
    mocker.patch("fritz_callhistory.gui.main_window.config_module.load", return_value=Config())
    mocker.patch("fritz_callhistory.gui.main_window.QMessageBox.warning")
    mocker.patch(
        "fritz_callhistory.gui.main_window.CredentialsDialog.exec",
        return_value=QDialog.DialogCode.Rejected,
    )

    window = _make_window(connection)
    qtbot.addWidget(window)
    window._last_sync_user_initiated = True

    window._on_sync_auth_failed("401 Unauthorized")

    assert window._sync_auth_declined is True
    assert "nicht geändert" in window._layout.message()


def test_on_sync_auth_failed_automatic_suppressed_after_decline(qtbot, connection, mocker):
    # Ohne diese Sperre würde der Auto-Sync-Timer den Dialog bei weiterhin
    # falschen Zugangsdaten alle sync_interval_minutes erneut aufpoppen lassen.
    mocker.patch("fritz_callhistory.gui.main_window.config_module.load", return_value=Config())
    mocker.patch("fritz_callhistory.gui.main_window.QMessageBox.warning")
    mock_exec = mocker.patch("fritz_callhistory.gui.main_window.CredentialsDialog.exec")

    window = _make_window(connection)
    qtbot.addWidget(window)
    window._sync_auth_declined = True
    window._last_sync_user_initiated = False

    window._on_sync_auth_failed("401 Unauthorized")

    mock_exec.assert_not_called()
    assert "Zugangsdaten prüfen" in window._layout.message()


def test_open_credentials_dialog_saves_and_updates_credentials_ref(qtbot, connection, mocker):
    mocker.patch("fritz_callhistory.gui.main_window.config_module.load", return_value=Config())
    mocker.patch(
        "fritz_callhistory.gui.main_window.CredentialsDialog.exec",
        return_value=QDialog.DialogCode.Accepted,
    )
    new_config = Config(username="admin2")
    mocker.patch(
        "fritz_callhistory.gui.main_window.CredentialsDialog.save", return_value=new_config
    )
    gateway = FakeGateway(has_credentials=False)
    updated_configs = gateway.applied_configs

    window = _make_window(connection, gateway=gateway)
    qtbot.addWidget(window)
    window._sync_auth_declined = True

    window._open_credentials_dialog()

    assert updated_configs == [new_config]
    assert window._config is new_config
    assert window._sync_auth_declined is False
    assert "gespeichert" in window._layout.message()


def test_close_while_task_running_hides_and_finishes_closing_when_task_ends(qtbot, connection):
    # Ein laufender Sync darf das Schliessen nur aufschieben: Fenster sofort
    # verstecken, echtes Schliessen erst, wenn BackgroundTasks idle meldet.
    release_sync = threading.Event()

    def slow_sync():
        release_sync.wait(5)
        return (0, 0)

    window = _make_window(connection, sync=slow_sync)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: window.background_tasks.is_running("sync"), timeout=2000)

    try:
        closed = window.close()

        assert closed is False  # close event was ignored, not accepted
        assert not window.isVisible()  # hidden immediately so it looks closed
        assert window.background_tasks.is_running("sync")  # task left untouched
    finally:
        release_sync.set()
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("sync"), timeout=2000)
    qtbot.wait(50)  # let the queued all_finished-triggered close() run

    assert window.close() is True


def test_finished_sync_while_quitting_does_not_touch_ui(qtbot, connection):
    release_sync = threading.Event()

    def slow_sync():
        release_sync.wait(5)
        return (1, 1)

    window = _make_window(connection, sync=slow_sync)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: window.background_tasks.is_running("sync"), timeout=2000)
    window.close()
    release_sync.set()
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("sync"), timeout=2000)

    assert "abgeschlossen" not in window._layout.message()


def test_auth_error_in_sync_reprompts_via_sync_error_handler(qtbot, connection, mocker):
    window = _make_window(connection, sync=lambda: (_ for _ in ()).throw(FritzBoxAuthError("x")))
    qtbot.addWidget(window)
    reprompt = mocker.patch.object(window, "_on_sync_auth_failed")

    qtbot.waitUntil(lambda: reprompt.called, timeout=3000)

    reprompt.assert_called_once_with("x")


def test_close_before_startup_sync_fires_prevents_new_sync_thread(qtbot, connection):
    # Regression test: the auto-sync at startup is queued via
    # QTimer.singleShot(0, self._trigger_sync), which only runs on a later
    # event-loop iteration. Closing the window before that fires must prevent
    # _trigger_sync() from starting a brand-new, untracked sync task
    # afterwards - otherwise it becomes a QThread nobody waits for at
    # interpreter shutdown (the same crash/hang class, just with different
    # timing - reproduced within the app's very first instant instead of a
    # few seconds in).
    window = _make_window(connection, sync=lambda: (0, 0))
    qtbot.addWidget(window)
    window.show()

    assert not window.background_tasks.is_running("sync")
    closed = window.close()
    assert closed is True  # nothing was running yet, closes immediately

    qtbot.wait(100)  # let the queued singleShot(0, _trigger_sync) fire, if it still would

    assert not window.background_tasks.is_running("sync")


def test_close_while_box_import_running_defers_until_import_finishes(qtbot, connection, mocker):
    # Same bug class as test_close_while_sync_running_defers_until_sync_finishes,
    # but for the Box import task (the "Von Box importieren" menu entry) - it is
    # the same single-blocking-network-call-with-no-cancellation-point pattern,
    # just user-triggered instead of started automatically on startup.
    release_import = threading.Event()

    def slow_import(phonebook_ids):
        release_import.wait(5)
        return 0

    mocker.patch("fritz_callhistory.gui.phonebook_view.QMessageBox.information")

    window = _make_window(connection, import_from_box=slow_import)
    qtbot.addWidget(window)
    window.show()
    window._layout._phonebook_tab.import_from_box([0])
    qtbot.waitUntil(lambda: window.background_tasks.is_running("box-import"), timeout=2000)

    closed = window.close()

    assert closed is False
    assert not window.isVisible()
    assert window.background_tasks.is_running("box-import")

    release_import.set()
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("box-import"), timeout=2000)
    qtbot.wait(50)

    assert window.close() is True


def test_close_while_settings_phonebook_list_running_defers_until_finished(
    qtbot, connection, mocker
):
    # Same bug class as test_close_while_sync_running_defers_until_sync_finishes,
    # but for the phonebook list task started by _open_settings_dialog() - it is
    # deliberately parented to MainWindow (not the dialog) so a slow fetch
    # survives the dialog being closed, which means closeEvent() must know
    # about it too.
    mocker.patch(
        "fritz_callhistory.gui.main_window.SettingsDialog.exec",
        return_value=QDialog.DialogCode.Rejected,
    )
    release_list = threading.Event()

    def slow_list_phonebooks():
        release_list.wait(5)
        return [(0, "Telefonbuch")]

    window = _make_window(connection, list_phonebooks=slow_list_phonebooks)
    qtbot.addWidget(window)
    window.show()
    window._open_settings_dialog()
    qtbot.waitUntil(lambda: window.background_tasks.is_running("phonebook-list-settings"))

    closed = window.close()

    assert closed is False
    assert not window.isVisible()
    assert window.background_tasks.is_running("phonebook-list-settings")

    release_list.set()
    qtbot.waitUntil(
        lambda: not window.background_tasks.is_running("phonebook-list-settings"), timeout=2000
    )
    qtbot.wait(50)

    assert window.close() is True


def test_close_while_phonebook_import_list_running_defers_until_finished(qtbot, connection, mocker):
    # Same bug class as above, but for the second phonebook list task -
    # the one started by _open_phonebook_import_dialog() and held separately as
    # its own key so both dialogs can fetch independently.
    mocker.patch(
        "fritz_callhistory.gui.main_window.PhonebookPickerDialog.exec",
        return_value=QDialog.DialogCode.Rejected,
    )
    release_list = threading.Event()

    def slow_list_phonebooks():
        release_list.wait(5)
        return [(0, "Telefonbuch")]

    window = _make_window(connection, list_phonebooks=slow_list_phonebooks)
    qtbot.addWidget(window)
    window.show()
    window._open_phonebook_import_dialog()
    qtbot.waitUntil(lambda: window.background_tasks.is_running("phonebook-list-import"))

    closed = window.close()

    assert closed is False
    assert not window.isVisible()
    assert window.background_tasks.is_running("phonebook-list-import")

    release_list.set()
    qtbot.waitUntil(
        lambda: not window.background_tasks.is_running("phonebook-list-import"), timeout=2000
    )
    qtbot.wait(50)

    assert window.close() is True


def test_close_without_busy_workers_quits_application_explicitly(qtbot, connection, mocker):
    # Regression test: relying purely on Qt's quitOnLastWindowClosed to end
    # app.exec() has proven unreliable in practice (window closes but the
    # process never terminates - suspected cause: the always-visible
    # QSystemTrayIcon, whose native backend can prevent the implicit quit
    # depending on platform/compositor). closeEvent() must explicitly call
    # QApplication.quit() itself once nothing is left running, instead of
    # just accepting the close event and hoping Qt notices.
    window = _make_window(connection)
    qtbot.addWidget(window)
    window.show()

    quit_spy = mocker.patch.object(QApplication.instance(), "quit")

    assert window.close() is True

    quit_spy.assert_called_once()


def test_close_minimizes_to_tray_when_setting_enabled(qtbot, connection, mocker):
    mock_thread_cls = mocker.patch("fritz_callhistory.gui.main_window.CallMonitorThread")
    mock_thread = mock_thread_cls.return_value

    window = _make_window(
        connection,
        fritzbox_address="192.168.178.1",
        config=Config(minimize_to_tray_on_close=True),
    )
    qtbot.addWidget(window)
    window.show()

    quit_spy = mocker.patch.object(QApplication.instance(), "quit")

    closed = window.close()

    assert closed is False  # close event was ignored, not accepted
    assert not window.isVisible()
    quit_spy.assert_not_called()
    mock_thread.stop.assert_not_called()  # call monitor must keep running while minimized


def test_close_quits_when_minimize_setting_disabled(qtbot, connection, mocker):
    window = _make_window(connection, config=Config(minimize_to_tray_on_close=False))
    qtbot.addWidget(window)
    window.show()

    quit_spy = mocker.patch.object(QApplication.instance(), "quit")

    assert window.close() is True
    quit_spy.assert_called_once()


def test_tray_quit_action_quits_even_when_minimize_to_tray_enabled(qtbot, connection, mocker):
    window = _make_window(connection, config=Config(minimize_to_tray_on_close=True))
    qtbot.addWidget(window)
    window.show()

    quit_spy = mocker.patch.object(QApplication.instance(), "quit")

    window._tray_quit_action.trigger()

    assert not window.isVisible()
    quit_spy.assert_called_once()


def test_tray_quit_action_defers_while_worker_busy_then_quits(qtbot, connection, mocker):
    release_sync = threading.Event()

    def slow_sync():
        release_sync.wait(5)
        return (0, 0)

    window = _make_window(connection, sync=slow_sync, config=Config(minimize_to_tray_on_close=True))
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: window.background_tasks.is_running("sync"), timeout=2000)

    quit_spy = mocker.patch.object(QApplication.instance(), "quit")

    window._tray_quit_action.trigger()

    assert not window.isVisible()
    assert window.background_tasks.is_running("sync")  # deferred, not force-closed
    quit_spy.assert_not_called()

    release_sync.set()
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("sync"), timeout=2000)
    qtbot.wait(50)  # let the queued finished-signal-triggered close() run

    quit_spy.assert_called_once()


def test_tray_icon_has_context_menu_with_show_and_quit_actions(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    menu = window._tray_icon.contextMenu()
    action_texts = [action.text() for action in menu.actions()]

    assert "Anzeigen" in action_texts
    assert "Beenden" in action_texts


def test_tray_icon_activated_trigger_restores_window(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)
    window.show()
    window.hide()

    window._on_tray_icon_activated(QSystemTrayIcon.ActivationReason.Trigger)

    assert window.isVisible() is True


def test_tray_show_action_restores_window(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)
    window.show()
    window.hide()

    window._tray_show_action.trigger()

    assert window.isVisible() is True


def test_no_call_monitor_started_without_address(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    assert window._call_monitor is None


def test_on_ring_shows_known_contact_name(qtbot, connection, mocker):
    contacts = ContactRepository(connection)
    contacts.upsert("+49301234567")
    LocalPhonebookRepository(connection).create(
        display_name="Max Mustermann",
        notes=None,
        numbers=[("030 1234567", "+49301234567", "home", False)],
    )

    window = _make_window(connection)
    qtbot.addWidget(window)
    show_message = mocker.patch.object(window._tray_icon, "showMessage")

    window._on_ring("0", "030 1234567", "069987654")

    show_message.assert_called_once()
    args = show_message.call_args.args
    assert args[0] == "Eingehender Anruf"
    assert args[1] == "Max Mustermann"

    popup = window._incoming_call_popups["0"]
    assert popup.connection_id == "0"


def test_on_ring_popup_shows_telefonbuch_contact_notes(qtbot, connection, mocker):
    # Notizen kommen über das Caller directory aus dem Telefonbuch-Kontakt.
    LocalPhonebookRepository(connection).create(
        display_name="Max Mustermann",
        notes="Ruft wegen der Heizung an",
        numbers=[("030 1234567", "+49301234567", "home", False)],
    )
    window = _make_window(connection)
    qtbot.addWidget(window)
    mocker.patch.object(window._tray_icon, "showMessage")

    window._on_ring("0", "030 1234567", "069987654")

    popup = window._incoming_call_popups["0"]
    texts = [label.text() for label in popup.findChildren(QLabel)]
    assert "Max Mustermann" in texts
    assert "Ruft wegen der Heizung an" in texts


def test_popup_show_contact_opens_the_phonebook_person(qtbot, connection, mocker):
    # Die Tabelle contacts (Anrufer) und das Telefonbuch zählen ihre ids getrennt.
    _store_call(connection, "+49999000111", "2026-11-01T10:00:00")
    _store_call(connection, "+49999000222", "2026-11-02T10:00:00")
    _store_call(connection, "+49301234567", "2026-11-03T10:00:00")
    phonebook_id = LocalPhonebookRepository(connection).create(
        display_name="Max Mustermann",
        notes="",
        numbers=[("030 1234567", "+49301234567", "home", False)],
    )
    CallerDirectory.for_connection(connection).refresh_names()
    window, _gateway = _people_window(qtbot, connection)
    mocker.patch.object(window._tray_icon, "showMessage")
    window._on_ring("0", "030 1234567", "069987654")

    popup = window._incoming_call_popups["0"]
    next(b for b in popup.findChildren(QPushButton) if b.text() == "Kontakt anzeigen").click()

    assert window._layout._thread.person_key == f"c{phonebook_id}"


def test_popup_show_contact_opens_unknown_number_by_number(qtbot, connection, mocker):
    _store_call(connection, "+49301234567", "2026-11-03T10:00:00")
    window, _gateway = _people_window(qtbot, connection)
    mocker.patch.object(window._tray_icon, "showMessage")
    window._on_ring("0", "030 1234567", "069987654")

    popup = window._incoming_call_popups["0"]
    next(b for b in popup.findChildren(QPushButton) if b.text() == "Kontakt anzeigen").click()

    assert window._layout._thread.person_key == "n+49301234567"


def test_on_ring_shows_number_for_unknown_contact(qtbot, connection, mocker):
    window = _make_window(connection)
    qtbot.addWidget(window)
    show_message = mocker.patch.object(window._tray_icon, "showMessage")

    window._on_ring("0", "030 1234567", "069987654")

    args = show_message.call_args.args
    assert args[1] == "+49 30 1234567"


def test_on_ring_shows_anonymous_for_suppressed_number(qtbot, connection, mocker):
    window = _make_window(connection)
    qtbot.addWidget(window)
    show_message = mocker.patch.object(window._tray_icon, "showMessage")

    window._on_ring("0", "", "069987654")

    args = show_message.call_args.args
    assert "unterdrückt" in args[1] or "Unbekannt" in args[1]


def test_on_ring_popup_disabled_via_config_flag(qtbot, connection, mocker):
    window = _make_window(connection, show_incoming_call_popup=False)
    qtbot.addWidget(window)
    mocker.patch.object(window._tray_icon, "showMessage")

    window._on_ring("0", "030 1234567", "069987654")

    assert window._incoming_call_popups == {}


def test_on_ring_popup_has_no_contact_action_for_anonymous_caller(qtbot, connection, mocker):
    window = _make_window(connection)
    qtbot.addWidget(window)
    mocker.patch.object(window._tray_icon, "showMessage")

    window._on_ring("0", "", "069987654")

    popup = window._incoming_call_popups["0"]
    button_labels = [button.text() for button in popup.findChildren(QPushButton)]
    assert "Kontakt anzeigen" not in button_labels
    assert "Schließen" in button_labels


def test_connected_signal_closes_matching_popup(qtbot, connection, mocker):
    window = _make_window(connection)
    qtbot.addWidget(window)
    mocker.patch.object(window._tray_icon, "showMessage")

    window._on_ring("0", "030 1234567", "069987654")
    popup = window._incoming_call_popups["0"]

    window._close_incoming_call_popup("0")
    assert popup.isVisible() is False
    qtbot.waitUntil(lambda: "0" not in window._incoming_call_popups, timeout=1000)


def test_disconnected_signal_closes_matching_popup(qtbot, connection, mocker):
    window = _make_window(connection)
    qtbot.addWidget(window)
    mocker.patch.object(window._tray_icon, "showMessage")

    window._on_ring("0", "030 1234567", "069987654")

    window._close_incoming_call_popup("0")
    qtbot.waitUntil(lambda: "0" not in window._incoming_call_popups, timeout=1000)


def test_close_incoming_call_popup_ignores_unknown_connection_id(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    window._close_incoming_call_popup("does-not-exist")  # muss nicht (mit KeyError) crashen


def test_two_simultaneous_calls_get_independent_popups(qtbot, connection, mocker):
    window = _make_window(connection)
    qtbot.addWidget(window)
    mocker.patch.object(window._tray_icon, "showMessage")

    window._on_ring("0", "030 1234567", "069987654")
    window._on_ring("1", "030 7654321", "069987654")

    assert set(window._incoming_call_popups) == {"0", "1"}

    window._close_incoming_call_popup("0")
    qtbot.waitUntil(lambda: "0" not in window._incoming_call_popups, timeout=1000)
    assert "1" in window._incoming_call_popups


def test_open_contact_requested_navigates_to_contact(qtbot, connection, mocker):
    contact_id = LocalPhonebookRepository(connection).create(
        display_name="Max Mustermann",
        notes=None,
        numbers=[("+49301234567", "+49301234567", "home", True)],
    )
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    CallerDirectory.for_connection(connection).refresh_names()

    window = _make_window(connection)
    qtbot.addWidget(window)
    mocker.patch.object(window._tray_icon, "showMessage")

    window._on_ring("0", "030 1234567", "069987654")
    popup = window._incoming_call_popups["0"]
    window._layout._nav.setCurrentRow(2)

    next(b for b in popup.findChildren(QPushButton) if b.text() == "Kontakt anzeigen").click()

    assert window._layout._nav.currentRow() == 0
    assert window._layout._calls_tab.grouped_view.selected_key() == f"c{contact_id}"


def test_call_monitor_connection_lost_message_shown_only_once(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    window._on_call_monitor_connection_lost("Connection refused")
    assert "#96*5*" in window._layout.message()

    window._layout.show_message("")
    window._on_call_monitor_connection_lost("Connection refused again")
    assert window._layout.message() == ""


def test_main_window_has_three_tabs(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    assert window._layout._nav.count() == 4
    assert window._layout._nav.label(0) == "Anrufliste"
    assert window._layout._nav.label(1) == "Anrufbeantworter"
    assert window._layout._nav.label(2) == "Kontakte"


def test_all_calls_tab_label_shows_new_missed_count_on_startup(qtbot, connection):
    SyncStateRepository(connection).set(GLOBAL_SEEN_KEY, "2026-06-01T00:00:00")
    contacts = ContactRepository(connection)
    calls = CallRepository(connection)
    contact_id = contacts.upsert("+491234567")
    calls.insert(
        contact_id=contact_id,
        call_type=2,
        caller_number="+491234567",
        called_number=None,
        port="1",
        device="Fritz!Fon",
        call_date="2026-06-05T10:00:00",
        duration_seconds=0,
        raw_name=None,
    )

    window = _make_window(connection)
    qtbot.addWidget(window)

    assert window._layout._nav.badge(0) == "1"


def test_all_calls_tab_label_stays_plain_when_no_new_missed_calls(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    assert window._layout._nav.label(0) == "Anrufliste"
    assert window._layout._nav.badge(0) == ""


def test_all_calls_tab_label_updates_after_manual_reload(qtbot, connection):
    SyncStateRepository(connection).set(GLOBAL_SEEN_KEY, "2026-06-01T00:00:00")
    window = _make_window(connection)
    qtbot.addWidget(window)
    assert window._layout._nav.badge(0) == ""

    contacts = ContactRepository(connection)
    calls = CallRepository(connection)
    contact_id = contacts.upsert("+491234567")
    calls.insert(
        contact_id=contact_id,
        call_type=2,
        caller_number="+491234567",
        called_number=None,
        port="1",
        device="Fritz!Fon",
        call_date="2026-06-05T10:00:00",
        duration_seconds=0,
        raw_name=None,
    )
    window._layout._calls_tab.reload()

    assert window._layout._nav.badge(0) == "1"


def test_live_call_ended_triggers_sync(qtbot, connection):
    window = _make_window(connection, sync=lambda: (0, 0))
    qtbot.addWidget(window)

    window._layout._calls_tab.live_call_ended.emit()

    qtbot.waitUntil(lambda: "abgeschlossen" in window._layout.message(), timeout=3000)


def test_call_monitor_signals_wired_to_calls_tab(qtbot, connection, mocker):
    mock_thread_cls = mocker.patch("fritz_callhistory.gui.main_window.CallMonitorThread")
    mock_thread = mock_thread_cls.return_value

    window = _make_window(connection, fritzbox_address="192.168.178.1")
    qtbot.addWidget(window)

    assert window._call_monitor is mock_thread
    mock_thread.ring.connect.assert_any_call(window._on_ring)
    for signal, hook, args in (
        (mock_thread.ring, "on_live_ring", ("1", "+4930123", "")),
        (mock_thread.connected, "on_live_connected", ("1",)),
        (mock_thread.disconnected, "on_live_disconnected", ("1",)),
    ):
        spy = mocker.patch.object(window._layout, hook)
        for call in signal.connect.call_args_list:
            call.args[0](*args)
        spy.assert_called_once_with(*args)
    mock_thread.connected.connect.assert_any_call(window._close_incoming_call_popup)
    mock_thread.disconnected.connect.assert_any_call(window._close_incoming_call_popup)
    mock_thread.connection_lost.connect.assert_any_call(window._on_call_monitor_connection_lost)
    spy = mocker.patch.object(window._layout, "clear_live_calls")
    for call in mock_thread.connection_lost.connect.call_args_list:
        call.args[0]("Verbindung verloren")
    spy.assert_called_once_with()
    mock_thread.start.assert_called_once()


def _activate(qtbot, window) -> None:
    """Nötig für alles, das echten Tastatur-Fokus prüft (hasFocus()) - auf der
    offscreen-QPA-Plattform (siehe conftest.py) reicht show()/waitExposed()
    dafür nicht, die eigentliche Aktivierung läuft dort asynchron über die
    Event-Loop."""
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    window.raise_()
    qtbot.waitUntil(window.isActiveWindow, timeout=2000)


# Die folgenden Tests lösen die QShortcuts direkt über activated.emit() aus
# statt über einen simulierten Tastendruck (qtbot.keyClick): ob ein
# Qt.WindowShortcut auf einen echten Tastendruck reagiert, hängt vom
# Fenster-Aktivierungsstatus ab, den die offscreen-QPA-Plattform über viele
# in derselben Suite nacheinander erzeugte Top-Level-Fenster hinweg nicht
# zuverlässig genug abbildet (beobachtete Flakiness in der vollen Suite,
# isoliert nicht reproduzierbar) - activated.emit() prüft trotzdem die
# eigentlich interessante Logik (richtige Taste verbunden mit der richtigen
# Dispatch-Methode), ohne von Qt's Fenstermanager-Simulation abzuhängen.
def test_focus_search_shortcuts_are_wired_to_active_tab(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)
    assert window._focus_search_shortcut.key() == QKeySequence("/")
    assert window._focus_search_shortcut_ctrl_f.key() == QKeySequence("Ctrl+F")
    _activate(qtbot, window)

    window._focus_search_shortcut.activated.emit()
    assert has_window_focus(window._layout._calls_tab.all_calls_view.filter_bar.search_edit)

    window._layout._calls_tab.all_calls_view.filter_bar.search_edit.clearFocus()
    window._focus_search_shortcut_ctrl_f.activated.emit()
    assert has_window_focus(window._layout._calls_tab.all_calls_view.filter_bar.search_edit)


def test_section_shortcuts_are_wired_to_correct_indices(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)
    assert [sc.key() for sc in window._section_shortcuts] == [
        QKeySequence("Ctrl+1"),
        QKeySequence("Ctrl+2"),
        QKeySequence("Ctrl+3"),
        QKeySequence("Ctrl+4"),
    ]

    window._section_shortcuts[1].activated.emit()
    assert window._layout._nav.currentRow() == 1

    window._section_shortcuts[2].activated.emit()
    assert window._layout._nav.currentRow() == 2

    window._section_shortcuts[0].activated.emit()
    assert window._layout._nav.currentRow() == 0


def test_ctrl_d_shortcut_is_wired_to_dial_selected_row_in_active_tab(qtbot, connection):
    contacts = ContactRepository(connection)
    contact_id = contacts.upsert("+491234567")
    CallRepository(connection).insert(
        contact_id=contact_id,
        call_type=1,
        caller_number="+491234567",
        called_number=None,
        port="1",
        device="Fritz!Fon",
        call_date="2026-06-01T10:00:00",
        duration_seconds=30,
        raw_name=None,
    )
    window = _make_window(connection)
    qtbot.addWidget(window)
    assert window._dial_selected_shortcut.key() == QKeySequence("Ctrl+D")
    window._layout._calls_tab.all_calls_view.reload()
    window._layout._calls_tab.all_calls_view._list.setCurrentRow(0)
    received = []
    window._layout._calls_tab.call_requested.connect(received.append)

    window._dial_selected_shortcut.activated.emit()

    assert received == ["+491234567"]


def test_ctrl_d_shortcut_does_nothing_without_selection(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)
    received = []
    window._layout._calls_tab.call_requested.connect(received.append)

    window._dial_selected_shortcut.activated.emit()

    assert received == []


def test_dial_number_shows_unavailable_message_without_dial_fn(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    window._dial_number("+491234567")

    assert "nicht verfügbar" in window._layout.message()
    assert not window.background_tasks.is_running("dial")


def test_dial_number_shows_success_message_and_calls_dial_fn(qtbot, connection, mocker):
    # Der Start-Sync würde sonst die Statusmeldung des Anrufs überschreiben.
    mocker.patch("fritz_callhistory.gui.main_window.QTimer.singleShot")
    dialed = []
    window = _make_window(connection, dial=dialed.append)
    qtbot.addWidget(window)

    window._dial_number("+491234567")

    qtbot.waitUntil(lambda: "ausgelöst" in window._layout.message(), timeout=2000)
    assert dialed == ["+491234567"]
    assert "+49 1234567" in window._layout.message()


def test_phonebook_tab_call_requested_is_wired_to_dial_number(qtbot, connection):
    dialed = []
    window = _make_window(connection, dial=dialed.append)
    qtbot.addWidget(window)

    window._layout._phonebook_tab.call_requested.emit("+491234567")

    qtbot.waitUntil(lambda: dialed == ["+491234567"], timeout=2000)


def test_dial_number_shows_error_on_failure(qtbot, connection, mocker):
    # Der Start-Sync würde sonst die Statusmeldung des Anrufs überschreiben.
    mocker.patch("fritz_callhistory.gui.main_window.QTimer.singleShot")

    def failing_dial_fn(number):
        raise FritzBoxConnectionError("Box nicht erreichbar")

    window = _make_window(connection, dial=failing_dial_fn)
    qtbot.addWidget(window)

    window._dial_number("+491234567")

    qtbot.waitUntil(lambda: "fehlgeschlagen" in window._layout.message(), timeout=2000)
    assert "Box nicht erreichbar" in window._layout.message()


def test_dial_number_ignores_second_call_while_one_in_flight(qtbot, connection):
    # release_dial.set() must run even if an assertion below fails - otherwise
    # the dial task is still blocked in its network call when qtbot tears the
    # window down at test end, and Qt aborts the process (SIGABRT) trying to
    # destroy a still-running QThread (same bug class as
    # test_close_while_sync_running_defers_until_sync_finishes, just in test code).
    release_dial = threading.Event()
    calls = []

    def slow_dial(number):
        calls.append(number)
        release_dial.wait(5)

    window = _make_window(connection, dial=slow_dial)
    qtbot.addWidget(window)

    try:
        window._dial_number("+491111111")
        # isRunning() flips True before slow_dial's first line actually runs -
        # wait on the observable side effect itself, not the thread's state.
        qtbot.waitUntil(lambda: len(calls) == 1, timeout=2000)
        window._dial_number("+492222222")

        assert calls == ["+491111111"]
        assert "läuft bereits" in window._layout.message()
    finally:
        release_dial.set()
        qtbot.waitUntil(lambda: not window.background_tasks.is_running("dial"), timeout=2000)


def test_dial_while_quitting_shows_no_message_and_starts_nothing(qtbot, connection):
    dialed = []
    window = _make_window(connection, dial=dialed.append)
    qtbot.addWidget(window)
    window.background_tasks.begin_quit()

    window._dial_number("+491234567")
    qtbot.wait(50)

    assert dialed == []
    assert window._layout.message() == ""


def test_open_settings_dialog_saves_config_and_applies_live(qtbot, connection, mocker):
    mock_exec = mocker.patch(
        "fritz_callhistory.gui.main_window.SettingsDialog.exec",
        return_value=QDialog.DialogCode.Accepted,
    )
    new_config = Config(sync_interval_minutes=99, show_incoming_call_popup=False)
    mocker.patch("fritz_callhistory.gui.main_window.SettingsDialog.save", return_value=new_config)
    gateway = FakeGateway(has_credentials=False)
    updated_configs = gateway.applied_configs

    window = _make_window(connection, gateway=gateway)
    qtbot.addWidget(window)

    window._open_settings_dialog()

    mock_exec.assert_called_once()
    assert window._config is new_config
    assert window._show_incoming_call_popup is False
    assert updated_configs == [new_config]
    assert "gespeichert" in window._layout.message()


def test_apply_settings_change_creates_timer_if_not_created_at_startup(qtbot, connection):
    window = _make_window(connection, sync=lambda: (0, 0))
    qtbot.addWidget(window)
    assert window._auto_sync_timer is None

    window._apply_settings_change(Config(sync_interval_minutes=5))

    assert window._auto_sync_timer is not None
    assert window._auto_sync_timer.interval() == 5 * 60 * 1000
    assert window._auto_sync_timer.isActive()


def test_apply_settings_change_restarts_existing_timer_with_new_interval(qtbot, connection):
    window = _make_window(connection, sync=lambda: (0, 0), auto_sync_interval_minutes=30)
    qtbot.addWidget(window)
    original_timer = window._auto_sync_timer

    window._apply_settings_change(Config(sync_interval_minutes=7))

    assert window._auto_sync_timer is original_timer
    assert window._auto_sync_timer.interval() == 7 * 60 * 1000
    assert window._auto_sync_timer.isActive()


def test_apply_settings_change_skips_timer_without_sync_fn(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    window._apply_settings_change(Config(sync_interval_minutes=5))

    assert window._auto_sync_timer is None


def test_open_settings_dialog_without_list_phonebooks_fn_marks_unavailable(
    qtbot, connection, mocker
):
    mocker.patch(
        "fritz_callhistory.gui.main_window.SettingsDialog.exec",
        return_value=QDialog.DialogCode.Rejected,
    )
    mock_set_unavailable = mocker.patch(
        "fritz_callhistory.gui.main_window.SettingsDialog.set_phonebooks_unavailable"
    )
    window = _make_window(connection, list_phonebooks=None)
    qtbot.addWidget(window)

    window._open_settings_dialog()

    mock_set_unavailable.assert_called_once()
    assert not window.background_tasks.is_running("phonebook-list-settings")
    assert not window.background_tasks.is_running("phonebook-list-import")


def _exec_until(qtbot, condition):
    """Ersatz für QDialog.exec(): kehrt erst zurück, wenn *condition* erfüllt ist."""

    def fake_exec(self):
        qtbot.waitUntil(condition, timeout=2000)
        return QDialog.DialogCode.Rejected

    return fake_exec


def test_open_settings_dialog_starts_phonebook_list_worker_when_available(
    qtbot, connection, mocker
):
    mock_set = mocker.patch("fritz_callhistory.gui.main_window.SettingsDialog.set_phonebooks")
    # Wie im echten exec(): der Dialog ist offen, bis das Ergebnis da ist.
    mocker.patch.object(SettingsDialog, "exec", _exec_until(qtbot, lambda: mock_set.called))

    window = _make_window(connection, list_phonebooks=lambda: [(0, "Telefonbuch")])
    qtbot.addWidget(window)

    window._open_settings_dialog()

    qtbot.waitUntil(lambda: mock_set.called, timeout=2000)
    mock_set.assert_called_once_with([(0, "Telefonbuch")])


def test_open_phonebook_import_dialog_without_list_phonebooks_fn_marks_unavailable(
    qtbot, connection, mocker
):
    mocker.patch(
        "fritz_callhistory.gui.main_window.PhonebookPickerDialog.exec",
        return_value=QDialog.DialogCode.Rejected,
    )
    mock_set_unavailable = mocker.patch(
        "fritz_callhistory.gui.main_window.PhonebookPickerDialog.set_phonebooks_unavailable"
    )
    window = _make_window(connection, list_phonebooks=None)
    qtbot.addWidget(window)

    window._open_phonebook_import_dialog()

    mock_set_unavailable.assert_called_once()
    assert not window.background_tasks.is_running("phonebook-list-settings")
    assert not window.background_tasks.is_running("phonebook-list-import")


def test_open_phonebook_import_dialog_starts_phonebook_list_worker_when_available(
    qtbot, connection, mocker
):
    mock_set = mocker.patch(
        "fritz_callhistory.gui.main_window.PhonebookPickerDialog.set_phonebooks"
    )
    # Wie im echten exec(): der Dialog ist offen, bis das Ergebnis da ist.
    mocker.patch.object(PhonebookPickerDialog, "exec", _exec_until(qtbot, lambda: mock_set.called))

    window = _make_window(connection, list_phonebooks=lambda: [(0, "Telefonbuch")])
    qtbot.addWidget(window)

    window._open_phonebook_import_dialog()

    qtbot.waitUntil(lambda: mock_set.called, timeout=2000)
    mock_set.assert_called_once_with([(0, "Telefonbuch")])


def test_phonebook_list_error_marks_dialog_unavailable(qtbot, connection, mocker):
    mock_unavailable = mocker.patch(
        "fritz_callhistory.gui.main_window.SettingsDialog.set_phonebooks_unavailable"
    )
    # Wie im echten exec(): der Dialog ist offen, bis das Ergebnis da ist.
    mocker.patch.object(SettingsDialog, "exec", _exec_until(qtbot, lambda: mock_unavailable.called))

    def failing_list():
        raise FritzBoxError("Box nicht erreichbar")

    window = _make_window(connection, list_phonebooks=failing_list)
    qtbot.addWidget(window)

    window._open_settings_dialog()

    qtbot.waitUntil(lambda: mock_unavailable.called, timeout=2000)
    mock_unavailable.assert_called_once_with("Box nicht erreichbar")


def test_settings_and_import_phonebook_lists_load_independently(qtbot, connection, mocker):
    mocker.patch(
        "fritz_callhistory.gui.main_window.SettingsDialog.exec",
        return_value=QDialog.DialogCode.Rejected,
    )
    mocker.patch(
        "fritz_callhistory.gui.main_window.PhonebookPickerDialog.exec",
        return_value=QDialog.DialogCode.Rejected,
    )
    release = threading.Event()

    def slow_list():
        release.wait(5)
        return [(0, "Telefonbuch")]

    window = _make_window(connection, list_phonebooks=slow_list)
    qtbot.addWidget(window)

    window._open_settings_dialog()
    window._open_phonebook_import_dialog()

    assert window.background_tasks.is_running("phonebook-list-settings")
    assert window.background_tasks.is_running("phonebook-list-import")
    release.set()
    qtbot.waitUntil(
        lambda: (
            not window.background_tasks.is_running("phonebook-list-settings")
            and not window.background_tasks.is_running("phonebook-list-import")
        ),
        timeout=2000,
    )


@pytest.mark.parametrize(
    ("dialog_cls", "open_method", "key"),
    [
        (SettingsDialog, "_open_settings_dialog", "phonebook-list-settings"),
        (PhonebookPickerDialog, "_open_phonebook_import_dialog", "phonebook-list-import"),
    ],
)
def test_closing_dialog_while_phonebook_list_loads_drops_late_result(
    qtbot, connection, mocker, dialog_cls, open_method, key
):
    # Der Dialog wird nach exec() vom MainWindow selbst gelöscht - ein spätes
    # Ergebnis darf den geschlossenen Dialog nicht mehr erreichen.
    mocker.patch.object(dialog_cls, "exec", return_value=QDialog.DialogCode.Rejected)
    late_results = []
    mocker.patch.object(
        dialog_cls, "set_phonebooks", lambda self, books: late_results.append(books)
    )
    release = threading.Event()

    def slow_list():
        release.wait(5)
        return [(0, "Telefonbuch")]

    window = _make_window(connection, list_phonebooks=slow_list)
    qtbot.addWidget(window)

    getattr(window, open_method)()
    qtbot.waitUntil(lambda: not window.findChildren(dialog_cls), timeout=2000)
    release.set()
    qtbot.waitUntil(lambda: not window.background_tasks.is_running(key), timeout=2000)
    qtbot.wait(50)

    assert late_results == []
    assert window.isEnabled()


def test_open_phonebook_import_dialog_calls_import_from_box_with_selected_ids_on_accept(
    qtbot, connection, mocker
):
    mocker.patch(
        "fritz_callhistory.gui.main_window.PhonebookPickerDialog.exec",
        return_value=QDialog.DialogCode.Accepted,
    )
    mocker.patch(
        "fritz_callhistory.gui.main_window.PhonebookPickerDialog.selected_phonebook_ids",
        return_value=[0, 2],
    )
    mock_import_from_box = mocker.patch.object(PhonebookTab, "import_from_box")

    window = _make_window(connection, list_phonebooks=None)
    qtbot.addWidget(window)

    window._open_phonebook_import_dialog()

    mock_import_from_box.assert_called_once_with([0, 2])


def _accept_credentials(mocker, gateway, new_config):
    """Der Dialog gilt als angenommen; das Speichern lässt die Zugangsdaten gültig werden."""
    mocker.patch("fritz_callhistory.gui.main_window.config_module.load", return_value=Config())
    mocker.patch(
        "fritz_callhistory.gui.main_window.CredentialsDialog.exec",
        return_value=QDialog.DialogCode.Accepted,
    )

    def save(*_args):
        gateway.has_credentials = True
        return new_config

    mocker.patch("fritz_callhistory.gui.main_window.CredentialsDialog.save", side_effect=save)


def test_credentials_saved_after_start_without_them_enable_all_box_features(
    qtbot, connection, mocker
):
    # Regression #20: Start ohne Passwort, später Zugangsdaten speichern - ohne Neustart.
    mocker.patch("fritz_callhistory.gui.main_window.QTimer.singleShot")
    mocker.patch("fritz_callhistory.gui.phonebook_view.QMessageBox.information")
    gateway = FakeGateway(has_credentials=False)
    config = Config(address="", sync_interval_minutes=30)
    window = MainWindow(connection, config, gateway)
    qtbot.addWidget(window)
    assert not window._sync_action.isEnabled()
    assert window._auto_sync_timer is None
    assert not window._layout._backup_panel.import_from_box_button.isEnabled()

    _accept_credentials(mocker, gateway, Config(address="", username="admin"))
    window._open_credentials_dialog()

    assert window._sync_action.isEnabled()
    assert window._auto_sync_timer is not None and window._auto_sync_timer.isActive()
    assert window._layout._backup_panel.import_from_box_button.isEnabled()

    window._sync_action.trigger()
    qtbot.waitUntil(lambda: gateway.count("sync") == 1, timeout=3000)

    window._dial_number("+491234567")
    qtbot.waitUntil(lambda: ("dial", "+491234567") in gateway.calls, timeout=3000)

    window._layout._phonebook_tab.import_from_box([1])
    qtbot.waitUntil(lambda: ("import_from_box", [1]) in gateway.calls, timeout=3000)
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("box-import"), timeout=3000)


def test_voicemail_actions_start_after_credentials_become_available(qtbot, connection):
    gateway = FakeGateway(has_credentials=False)
    view_window = MainWindow(connection, Config(address=""), gateway)
    qtbot.addWidget(view_window)
    VoicemailRepository(connection).insert_or_update(
        tam_index=0,
        box_path="/p",
        caller_number="+491712345678",
        called_number="+4969123456",
        message_date="2026-06-01T10:00:00",
        duration_seconds=4,
        raw_name=None,
        is_new=True,
    )
    view_window._layout.show_section(1)
    view_window._layout._voicemail_view.reload()
    view_window._layout._voicemail_view._list.setCurrentRow(0)
    qtbot.wait(100)
    assert gateway.count("voicemail_mark_read") == 0

    gateway.has_credentials = True
    view_window._layout._detail.show_voicemail(
        view_window._layout._voicemail_view.selected_message()
    )

    qtbot.waitUntil(lambda: gateway.count("voicemail_mark_read") == 1, timeout=3000)


def test_removed_credentials_disable_sync_and_stop_auto_sync(qtbot, connection, mocker):
    mocker.patch("fritz_callhistory.gui.main_window.QTimer.singleShot")
    gateway = FakeGateway(has_credentials=True)
    window = MainWindow(connection, Config(address="", sync_interval_minutes=30), gateway)
    qtbot.addWidget(window)
    assert window._sync_action.isEnabled()
    assert window._auto_sync_timer.isActive()

    gateway.has_credentials = False
    window._apply_settings_change(Config(address="", sync_interval_minutes=30))

    assert not window._sync_action.isEnabled()
    assert not window._auto_sync_timer.isActive()


def test_settings_change_reaches_gateway_and_restarts_timer(qtbot, connection):
    gateway = FakeGateway(has_credentials=True)
    window = MainWindow(connection, Config(address="", sync_interval_minutes=30), gateway)
    qtbot.addWidget(window)
    new_config = Config(address="", sync_interval_minutes=5, phonebook_ids=[2])

    window._apply_settings_change(new_config)

    assert gateway.applied_configs == [new_config]
    assert window._auto_sync_timer.interval() == 5 * 60 * 1000


def test_finished_sync_does_not_restart_auto_sync_countdown(qtbot, connection, mocker):
    gateway = FakeGateway(has_credentials=True)
    window = MainWindow(connection, Config(address="", sync_interval_minutes=1), gateway)
    qtbot.addWidget(window)
    start_spy = mocker.spy(window._auto_sync_timer, "start")

    window._on_sync_finished(0, 0)
    window._on_sync_failed("Box nicht erreichbar")

    start_spy.assert_not_called()
    assert window._auto_sync_timer.isActive()


def test_unchanged_interval_keeps_auto_sync_countdown(qtbot, connection, mocker):
    gateway = FakeGateway(has_credentials=True)
    window = MainWindow(connection, Config(address="", sync_interval_minutes=1), gateway)
    qtbot.addWidget(window)
    start_spy = mocker.spy(window._auto_sync_timer, "start")

    window._apply_settings_change(Config(address="", sync_interval_minutes=1, phonebook_ids=[2]))

    start_spy.assert_not_called()
    assert window._auto_sync_timer.isActive()


def test_focus_search_shortcut_on_voicemail_tab_does_nothing_and_does_not_raise(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)
    _activate(qtbot, window)
    window._layout._nav.setCurrentRow(1)

    window._focus_search_shortcut.activated.emit()
    window._focus_search_shortcut_ctrl_f.activated.emit()

    assert not has_window_focus(window._layout._calls_tab.all_calls_view.filter_bar.search_edit)


def test_about_dialog_shows_name_version_repo_python_and_qt(qtbot, connection, mocker):
    import platform

    from PySide6.QtCore import qVersion
    from PySide6.QtWidgets import QMessageBox

    shown = {}

    def fake_exec(box):
        shown["text"] = box.text()
        return 0

    mocker.patch.object(QMessageBox, "exec", fake_exec)
    window = _make_window(connection)
    qtbot.addWidget(window)

    window._about_action.trigger()

    text = shown["text"]
    assert "Fritz!Box Anrufhistorie" in text
    assert "Version " in text
    assert "https://github.com/Jonny1797/Fritz.CallMonitor" in text
    assert f"Python {platform.python_version()}" in text
    assert f"Qt {qVersion()}" in text


class FakeAppUpdater:
    def __init__(self, result=None, error=None):
        self._result = result
        self._error = error
        self.check_count = 0

    def check(self):
        self.check_count += 1
        if self._error:
            raise self._error
        return self._result


def _update_window(qtbot, connection, mocker, updater):
    from fritz_callhistory.config import Config

    mocker.patch("fritz_callhistory.gui.main_window.QTimer.singleShot")
    window = MainWindow(connection, Config(address=""), FakeGateway(has_credentials=False), updater)
    qtbot.addWidget(window)
    return window


def _available(can_self_update=True, reason=None):
    from fritz_callhistory.app_update import ReleaseAvailable

    return ReleaseAvailable(
        version="1.2.0",
        installed="1.1.0",
        notes="Neu: Dinge",
        page_url="https://example.test/release",
        can_self_update=can_self_update,
        fallback_reason=reason,
    )


def _run_check(qtbot, window):
    window._check_update_action.trigger()
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("app-update-check"))
    qtbot.wait(50)


def test_check_update_action_disabled_without_updater(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    assert not window._check_update_action.isEnabled()


def test_no_network_check_without_user_action(qtbot, connection, mocker):
    updater = FakeAppUpdater()
    _update_window(qtbot, connection, mocker, updater)

    assert updater.check_count == 0


def test_check_up_to_date_shows_message(qtbot, connection, mocker):
    from fritz_callhistory.app_update import UpToDate

    info = mocker.patch("fritz_callhistory.gui.update_dialogs.QMessageBox.information")
    window = _update_window(qtbot, connection, mocker, FakeAppUpdater(UpToDate("1.1.0")))

    _run_check(qtbot, window)

    assert "Fritz!Box Anrufhistorie ist aktuell (1.1.0)" in info.call_args.args[2]


def _stub_box(mocker, clicked_label):
    """Ersetzt QMessageBox.exec; „klickt“ den Button mit dem Text und liefert die Box."""
    from PySide6.QtWidgets import QMessageBox

    seen = {}

    def fake_exec(box):
        seen["text"] = box.text()
        seen["details"] = box.detailedText()
        seen["buttons"] = [b.text() for b in box.buttons() if b.text() != "Show Details..."]
        for b in box.buttons():
            if b.text() == clicked_label:
                box.clickedButton = lambda b=b: b
        return 0

    mocker.patch.object(QMessageBox, "exec", fake_exec)
    return seen


def test_check_available_shows_versions_and_notes(qtbot, connection, mocker):
    seen = _stub_box(mocker, "Später")
    window = _update_window(qtbot, connection, mocker, FakeAppUpdater(_available()))

    _run_check(qtbot, window)

    assert "Version 1.2.0 ist verfügbar (installiert: 1.1.0)" in seen["text"]
    assert seen["details"] == "Neu: Dinge"
    assert {"Jetzt aktualisieren", "Später"} <= set(seen["buttons"])


def test_check_available_later_does_not_open_page(qtbot, connection, mocker):
    _stub_box(mocker, "Später")
    opened = mocker.patch("fritz_callhistory.gui.main_window.QDesktopServices.openUrl")
    window = _update_window(qtbot, connection, mocker, FakeAppUpdater(_available()))

    _run_check(qtbot, window)

    opened.assert_not_called()


def test_check_fallback_names_reason_and_opens_release_page(qtbot, connection, mocker):
    seen = _stub_box(mocker, "Release-Seite öffnen")
    opened = mocker.patch("fritz_callhistory.gui.main_window.QDesktopServices.openUrl")
    updater = FakeAppUpdater(_available(False, "Der Ordner der App ist nicht beschreibbar."))
    window = _update_window(qtbot, connection, mocker, updater)

    _run_check(qtbot, window)

    assert "nicht beschreibbar" in seen["text"]
    assert opened.call_args.args[0].toString() == "https://example.test/release"


def test_check_error_shows_one_line_reason(qtbot, connection, mocker):
    from fritz_callhistory.app_update import UpdateError

    warn = mocker.patch("fritz_callhistory.gui.update_dialogs.QMessageBox.warning")
    window = _update_window(
        qtbot, connection, mocker, FakeAppUpdater(error=UpdateError("Keine Verbindung zu GitHub."))
    )

    _run_check(qtbot, window)

    assert warn.call_args.args[2] == "Keine Verbindung zu GitHub."


class FakeInstallingUpdater(FakeAppUpdater):
    def __init__(self, result, error=None, steps=(50, 100), wait_for_cancel=False):
        super().__init__(result)
        self.install_error = error
        self.steps = steps
        self.wait_for_cancel = wait_for_cancel
        self.saw_cancel = False
        self.installed = []
        self.restart = ["/opt/app/fritz-callhistory"]

    def install(self, release, on_progress, is_cancelled):
        import time

        from fritz_callhistory.app_update import UpdateCancelled

        if self.wait_for_cancel:
            for _ in range(1000):  # höchstens ~5 s, damit ein Testfehler nicht hängt
                if is_cancelled():
                    self.saw_cancel = True
                    break
                time.sleep(0.005)
            raise self.install_error or UpdateCancelled()
        for step in self.steps:
            on_progress(step)
        if self.install_error:
            raise self.install_error
        self.installed.append(release.version)

    def restart_command(self):
        return self.restart


def _stub_dialogs(mocker, clicks):
    """Wie _stub_box, aber „klickt“ je Aufruf den nächsten Button aus *clicks*."""
    from PySide6.QtWidgets import QMessageBox

    texts = []
    queue = list(clicks)

    def fake_exec(box):
        texts.append(box.text())
        label = queue.pop(0)
        for b in box.buttons():
            if b.text() == label:
                box.clickedButton = lambda b=b: b
        return 0

    mocker.patch.object(QMessageBox, "exec", fake_exec)
    return texts


def _wait_install(qtbot, window):
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("app-update-install"))
    qtbot.wait(50)


def test_update_installs_and_restart_later_does_not_quit(qtbot, connection, mocker):
    updater = FakeInstallingUpdater(_available())
    texts = _stub_dialogs(mocker, ["Jetzt aktualisieren", "Später"])
    popen = mocker.patch("fritz_callhistory.gui.main_window.subprocess.Popen")
    window = _update_window(qtbot, connection, mocker, updater)

    _run_check(qtbot, window)
    _wait_install(qtbot, window)

    assert updater.installed == ["1.2.0"]
    assert "Version 1.2.0 wurde installiert" in texts[1]
    popen.assert_not_called()
    assert window.background_tasks.is_idle()


def test_update_progress_dialog_shows_percent_and_has_cancel_button(qtbot, connection, mocker):
    from PySide6.QtWidgets import QProgressDialog

    values = []
    original = QProgressDialog.setValue

    def spy(self, value):
        values.append(value)
        original(self, value)

    mocker.patch.object(QProgressDialog, "setValue", spy)
    _stub_dialogs(mocker, ["Jetzt aktualisieren", "Später"])
    window = _update_window(qtbot, connection, mocker, FakeInstallingUpdater(_available()))

    _run_check(qtbot, window)
    _wait_install(qtbot, window)

    assert values[-2:] == [50, 100]


def test_progress_dialog_has_abbrechen_button_and_percent_range(qtbot, connection, mocker):
    from PySide6.QtWidgets import QPushButton

    from fritz_callhistory.gui import update_dialogs

    window = _update_window(qtbot, connection, mocker, FakeAppUpdater())

    dialog = update_dialogs.make_progress_dialog(window, "1.2.0")
    qtbot.addWidget(dialog)

    assert (dialog.minimum(), dialog.maximum()) == (0, 100)
    assert [b.text() for b in dialog.findChildren(QPushButton)] == ["Abbrechen"]


def test_update_cancel_leaves_no_error_and_no_restart_question(qtbot, connection, mocker):
    from PySide6.QtWidgets import QProgressDialog, QPushButton

    updater = FakeInstallingUpdater(_available(), wait_for_cancel=True)
    texts = _stub_dialogs(mocker, ["Jetzt aktualisieren"])
    warn = mocker.patch("fritz_callhistory.gui.update_dialogs.QMessageBox.warning")
    window = _update_window(qtbot, connection, mocker, updater)
    shown = []
    mocker.patch.object(QProgressDialog, "show", lambda self: shown.append(self))

    window._check_update_action.trigger()
    qtbot.waitUntil(lambda: bool(shown))
    shown[0].findChild(QPushButton).click()  # Klick auf „Abbrechen“
    _wait_install(qtbot, window)

    warn.assert_not_called()
    assert len(texts) == 1
    assert "abgebrochen" in window._layout.message()


def test_update_real_error_after_cancel_click_is_still_shown(qtbot, connection, mocker):
    from PySide6.QtWidgets import QProgressDialog, QPushButton

    from fritz_callhistory.app_update import UpdateError

    updater = FakeInstallingUpdater(
        _available(),
        error=UpdateError("Die App-Datei konnte nicht ersetzt werden: gesperrt"),
        wait_for_cancel=True,
    )
    _stub_dialogs(mocker, ["Jetzt aktualisieren"])
    warn = mocker.patch("fritz_callhistory.gui.update_dialogs.QMessageBox.warning")
    window = _update_window(qtbot, connection, mocker, updater)
    shown = []
    mocker.patch.object(QProgressDialog, "show", lambda self: shown.append(self))

    window._check_update_action.trigger()
    qtbot.waitUntil(lambda: bool(shown))
    shown[0].findChild(QPushButton).click()
    _wait_install(qtbot, window)

    assert "nicht ersetzt werden" in warn.call_args.args[2]


def test_quit_during_update_download_cancels_the_install(qtbot, connection, mocker):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QProgressDialog

    updater = FakeInstallingUpdater(_available(), wait_for_cancel=True)
    _stub_dialogs(mocker, ["Jetzt aktualisieren"])
    window = _update_window(qtbot, connection, mocker, updater)
    shown = []
    mocker.patch.object(QProgressDialog, "show", lambda self: shown.append(self))

    window._check_update_action.trigger()
    qtbot.waitUntil(lambda: bool(shown))
    # Der Dialog blockiert weder Fenster noch Tray-Menü: „Beenden“ aus dem Tray geht.
    assert shown[0].windowModality() == Qt.WindowModality.NonModal
    window._tray_quit_action.trigger()
    _wait_install(qtbot, window)

    assert updater.saw_cancel
    assert window.background_tasks.is_idle()


def test_no_second_update_check_while_installing(qtbot, connection, mocker):
    from PySide6.QtWidgets import QProgressDialog, QPushButton

    updater = FakeInstallingUpdater(_available(), wait_for_cancel=True)
    _stub_dialogs(mocker, ["Jetzt aktualisieren"])
    window = _update_window(qtbot, connection, mocker, updater)
    shown = []
    mocker.patch.object(QProgressDialog, "show", lambda self: shown.append(self))

    window._check_update_action.trigger()
    qtbot.waitUntil(lambda: bool(shown))

    assert not window._check_update_action.isEnabled()

    shown[0].findChild(QPushButton).click()
    _wait_install(qtbot, window)

    assert window._check_update_action.isEnabled()


def test_update_install_error_shows_reason(qtbot, connection, mocker):
    from fritz_callhistory.app_update import UpdateError

    updater = FakeInstallingUpdater(
        _available(), error=UpdateError("Die Prüfsumme der Datei stimmt nicht; Update abgebrochen.")
    )
    _stub_dialogs(mocker, ["Jetzt aktualisieren"])
    warn = mocker.patch("fritz_callhistory.gui.update_dialogs.QMessageBox.warning")
    window = _update_window(qtbot, connection, mocker, updater)

    _run_check(qtbot, window)
    _wait_install(qtbot, window)

    assert "Prüfsumme" in warn.call_args.args[2]


def test_restart_now_quits_through_normal_path_and_starts_new_file(qtbot, connection, mocker):
    updater = FakeInstallingUpdater(_available())
    _stub_dialogs(mocker, ["Jetzt aktualisieren", "Jetzt neu starten"])
    popen = mocker.patch("fritz_callhistory.gui.main_window.subprocess.Popen")
    window = _update_window(qtbot, connection, mocker, updater)

    _run_check(qtbot, window)
    _wait_install(qtbot, window)

    assert window.background_tasks.is_quitting
    assert popen.call_args.args[0] == ["/opt/app/fritz-callhistory"]
    assert popen.call_args.kwargs["start_new_session"] is True


def test_restart_pending_check_offers_restart_without_second_install(qtbot, connection, mocker):
    from fritz_callhistory.app_update import RestartPending

    updater = FakeInstallingUpdater(RestartPending("1.2.0"))
    texts = _stub_dialogs(mocker, ["Später"])
    popen = mocker.patch("fritz_callhistory.gui.main_window.subprocess.Popen")
    window = _update_window(qtbot, connection, mocker, updater)

    _run_check(qtbot, window)

    assert texts == ["Version 1.2.0 ist bereits installiert – Neustart ausstehend."]
    assert updater.installed == []
    popen.assert_not_called()


def test_restart_pending_restart_now_starts_new_file(qtbot, connection, mocker):
    from fritz_callhistory.app_update import RestartPending

    _stub_dialogs(mocker, ["Jetzt neu starten"])
    popen = mocker.patch("fritz_callhistory.gui.main_window.subprocess.Popen")
    window = _update_window(
        qtbot, connection, mocker, FakeInstallingUpdater(RestartPending("1.2.0"))
    )

    _run_check(qtbot, window)

    assert popen.call_args.args[0] == ["/opt/app/fritz-callhistory"]


def test_people_layout_lists_people_by_last_activity(qtbot, connection):
    contacts = ContactRepository(connection)
    calls = CallRepository(connection)
    for number, date in (
        ("+49301111111", "2026-06-01T10:00:00"),
        ("+49302222222", "2026-06-02T10:00:00"),
    ):
        calls.insert(
            contact_id=contacts.upsert(number),
            call_type=1,
            caller_number=number,
            called_number=None,
            port=None,
            device=None,
            call_date=date,
            duration_seconds=1,
            raw_name=None,
        )

    window = _make_window(connection, config=Config(layout="people"))
    qtbot.addWidget(window)

    sidebar = window._layout._people_list
    assert sidebar.count() == 2
    assert "+49 30 2222222" in sidebar.item(0).text()
    assert "Eingehend" in sidebar.item(0).text()
    assert window._layout._placeholder.text() == "Person links auswählen."


def test_layout_is_classic_by_default(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    assert window._layout.section_count == 4


def test_switching_layout_in_settings_swaps_central_area(qtbot, connection, mocker):
    window = _make_window(connection)
    qtbot.addWidget(window)
    classic = window._layout
    mocker.patch(
        "fritz_callhistory.gui.main_window.SettingsDialog.exec",
        return_value=QDialog.DialogCode.Accepted,
    )
    mocker.patch(
        "fritz_callhistory.gui.main_window.SettingsDialog.save",
        return_value=Config(layout="people"),
    )

    window._open_settings_dialog()

    assert window._layout is not classic
    assert window.centralWidget().isAncestorOf(window._layout)
    assert window._layout.section_count == 0
    # Und zurück, ohne Neustart.
    mocker.patch(
        "fritz_callhistory.gui.main_window.SettingsDialog.save",
        return_value=Config(layout="classic"),
    )
    window._open_settings_dialog()
    assert window._layout.section_count == 4


def test_switching_layout_keeps_running_background_task(qtbot, connection, mocker):
    release = threading.Event()
    window = _make_window(connection, sync=lambda: release.wait(5) and (0, 0))
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window.background_tasks.is_running("sync"))

    window._apply_settings_change(Config(layout="people"))

    assert window.background_tasks.is_running("sync")
    release.set()
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("sync"))


def _people_window(qtbot, connection, **gateway_kwargs):
    config = Config(layout="people")
    gateway = FakeGateway(config, has_credentials=True, **gateway_kwargs)
    window = MainWindow(connection, config, gateway)
    qtbot.addWidget(window)
    return window, gateway


def _buttons(widget, text):
    return [
        b for b in widget.findChildren(QPushButton) if b.text() == text and b.isVisibleTo(widget)
    ]


def _store_call(connection, number, date, call_type=1):
    CallRepository(connection).insert(
        contact_id=ContactRepository(connection).upsert(number),
        call_type=call_type,
        caller_number=number,
        called_number=None,
        port=None,
        device=None,
        call_date=date,
        duration_seconds=65,
        raw_name=None,
    )


def _store_voicemail(connection, number, date):
    VoicemailRepository(connection).insert_or_update(
        tam_index=0,
        box_path=f"/p/{date}",
        caller_number=number,
        called_number=None,
        message_date=date,
        duration_seconds=5,
        raw_name=None,
        is_new=True,
    )


def test_people_thread_dials_chosen_number_of_contact(qtbot, connection):
    contact_id = LocalPhonebookRepository(connection).create(
        display_name="Anna",
        notes=None,
        numbers=[
            ("+491761111111", "+491761111111", "mobile", True),
            ("+49301234567", "+49301234567", "home", False),
        ],
    )
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    CallerDirectory.for_connection(connection).refresh_names()
    window, gateway = _people_window(qtbot, connection)

    window._layout.show_person(f"c{contact_id}")
    [button] = _buttons(window._layout, "Privat anrufen")
    assert _buttons(window._layout, "Mobil anrufen")
    button.click()

    qtbot.waitUntil(lambda: gateway.count("dial") == 1, timeout=2000)
    assert ("dial", "+49301234567") in gateway.calls


def test_people_thread_has_no_call_button_for_anonymous_caller(qtbot, connection):
    _store_call(connection, "anonymous", "2026-06-01T10:00:00", call_type=2)
    window, _gateway = _people_window(qtbot, connection)

    window._layout.show_person("nanonymous")

    assert not [b for b in window._layout.findChildren(QPushButton) if "nrufen" in b.text()]


def test_people_thread_play_marks_via_audio_and_never_deletes(qtbot, connection):
    _store_voicemail(connection, "+49301234567", "2026-06-01T10:00:00")
    window, gateway = _people_window(qtbot, connection)
    window._layout.show_person("n+49301234567")

    [play] = window._layout.findChildren(QPushButton, "playButton")
    play.click()

    qtbot.waitUntil(lambda: gateway.count("voicemail_audio") == 1, timeout=2000)
    qtbot.wait(100)
    assert gateway.count("voicemail_delete") == 0


def test_people_thread_delete_only_after_confirmation(qtbot, connection, mocker):
    _store_voicemail(connection, "+49301234567", "2026-06-01T10:00:00")
    window, gateway = _people_window(qtbot, connection)
    window._layout.show_person("n+49301234567")
    question = mocker.patch(
        "fritz_callhistory.gui.person_thread.QMessageBox.question",
        return_value=QMessageBox.StandardButton.No,
    )

    _buttons(window._layout, "Löschen")[0].click()
    qtbot.wait(100)
    assert gateway.count("voicemail_delete") == 0
    assert "Fritz!Box" in question.call_args.args[2]

    question.return_value = QMessageBox.StandardButton.Yes
    _buttons(window._layout, "Löschen")[0].click()
    qtbot.waitUntil(lambda: gateway.count("voicemail_delete") == 1, timeout=2000)


def _sidebar_labels(window):
    lst = window._layout._people_list
    return [lst.item(i).text().split("\n")[0] for i in range(lst.count())]


def test_people_sidebar_search_and_date_narrow_whole_list(qtbot, connection):
    _store_call(connection, "+49171111", "2026-11-10T10:00:00")
    _store_call(connection, "+4930222", "2026-11-05T10:00:00")
    window, _gateway = _people_window(qtbot, connection)
    layout = window._layout
    assert len(_sidebar_labels(window)) == 2

    layout.search_edit.setText("0171")
    layout._search_timer.timeout.emit()
    assert len(_sidebar_labels(window)) == 1

    layout.reset_filters()
    layout.from_edit.setDate(QDate(2026, 11, 8))
    assert len(_sidebar_labels(window)) == 1
    assert layout.reset_button.isVisibleTo(layout)

    layout.reset_button.click()
    assert len(_sidebar_labels(window)) == 2
    assert not layout.reset_button.isVisibleTo(layout)


def test_people_sidebar_kind_filter_missed_excludes_rejected(qtbot, connection):
    _store_call(connection, "+491", "2026-11-10T10:00:00", call_type=2)
    _store_call(connection, "+492", "2026-11-10T11:00:00", call_type=10)
    window, _gateway = _people_window(qtbot, connection)

    window._layout.kind_seg.set_value("missed")

    assert len(_sidebar_labels(window)) == 1


def test_people_chronicle_lists_entries_and_click_opens_person(qtbot, connection):
    _store_call(connection, "+491", "2026-11-10T10:00:00")
    _store_call(connection, "+491", "2026-11-11T10:00:00")
    _store_call(connection, "+492", "2026-11-09T10:00:00")
    window, _gateway = _people_window(qtbot, connection)
    layout = window._layout

    layout.mode_seg.set_value("chronicle")
    assert layout._people_list.count() == 3
    layout._people_list.setCurrentRow(2)

    assert layout._thread.person_key == "n+492"


def test_filter_survives_layout_switch_both_ways(qtbot, connection):
    _store_call(connection, "+49171111", "2026-11-10T10:00:00")
    window, _gateway = _people_window(qtbot, connection)
    layout = window._layout
    layout.search_edit.setText("0171")
    layout.from_edit.setDate(QDate(2026, 11, 8))

    window._apply_settings_change(Config(layout="classic"))
    # Sichtbar in der Filterleiste der Anrufliste, nicht nur durchgereicht.
    bar = window._layout._calls_tab.all_calls_view.filter_bar
    assert bar.search_edit.text() == "0171"
    assert bar.date_from() == Date(2026, 11, 8)
    window._apply_settings_change(Config(layout="people"))

    state = window._layout.filter_state()
    assert state["search"] == "0171"
    assert state["date_from"] == Date(2026, 11, 8)


def test_people_thread_respects_date_range_and_shows_reset(qtbot, connection):
    _store_call(connection, "+491", "2026-11-05T10:00:00")
    _store_call(connection, "+491", "2026-11-10T10:00:00")
    window, _gateway = _people_window(qtbot, connection)
    layout = window._layout
    layout._people_list.setCurrentRow(0)
    layout.from_edit.setDate(QDate(2026, 11, 8))
    thread = layout._thread

    assert "Gefiltert" in thread.filter_note.text()
    assert thread.filter_reset_button.isVisibleTo(thread)
    thread.filter_reset_button.click()
    assert not thread.filter_reset_button.isVisibleTo(thread)


def test_people_search_shortcut_focuses_sidebar_search(qtbot, connection):
    window, _gateway = _people_window(qtbot, connection)
    window.show()

    window._layout.focus_search()

    assert has_window_focus(window._layout.search_edit)


def _classic_window(qtbot, connection):
    config = Config(layout="classic")
    gateway = FakeGateway(config, has_credentials=True)
    window = MainWindow(connection, config, gateway)
    qtbot.addWidget(window)
    return window, gateway


def _contact_with_two_numbers(connection):
    contact_id = LocalPhonebookRepository(connection).create(
        display_name="Anna",
        notes="Nachbarin",
        numbers=[
            ("+491761111111", "+491761111111", "mobile", True),
            ("+49301234567", "+49301234567", "home", False),
        ],
    )
    CallerDirectory.for_connection(connection).refresh_names()
    return contact_id


def test_classic_selecting_call_shows_person_details_and_full_history(qtbot, connection):
    _contact_with_two_numbers(connection)
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    _store_call(connection, "+491761111111", "2026-06-02T11:00:00", call_type=2)
    window, _gateway = _classic_window(qtbot, connection)
    calls = window._layout._calls_tab.all_calls_view

    calls._list.setCurrentRow(1)  # ältester Anruf (Sortierung: neueste zuerst)

    detail = window._layout._detail
    assert "Eingehend" in detail.call_panel.summary_label.text()
    assert "01.06.2026 10:00" in detail.call_panel.summary_label.text()
    assert "1:05" in detail.call_panel.summary_label.text()
    thread = detail
    assert thread._title.text() == "Anna"
    assert thread._notes.text() == "Nachbarin"
    # Verlauf: beide Nummern der Person
    assert any(row.type_label.text() == "Verpasst" for row in thread.history_rows)
    assert _buttons(window._layout, "Mobil anrufen")


def test_classic_anrufen_in_detail_pane_dials_through_gateway(qtbot, connection):
    _contact_with_two_numbers(connection)
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    window, gateway = _classic_window(qtbot, connection)
    window._layout._calls_tab.all_calls_view._list.setCurrentRow(0)

    [button] = _buttons(window._layout, "Privat anrufen")
    button.click()

    qtbot.waitUntil(lambda: gateway.count("dial") == 1, timeout=2000)
    assert ("dial", "+49301234567") in gateway.calls


def test_classic_selecting_voicemail_shows_details_and_person(qtbot, connection):
    _store_voicemail(connection, "+49301234567", "2026-06-03T09:00:00")
    window, _gateway = _classic_window(qtbot, connection)
    window._layout.show_section(1)

    window._layout._voicemail_view._list.setCurrentRow(0)

    detail = window._layout._detail
    assert "Nachricht vom" in detail.voicemail_panel.title_label.text()
    assert detail.person_key == "n+49301234567"
    assert window._layout._stack.currentIndex() == 1


def test_classic_voicemail_badge_and_unseen_row_clear_after_selecting(qtbot, connection):
    _store_voicemail(connection, "+49301234567", "2026-06-03T09:00:00")
    window, gateway = _classic_window(qtbot, connection)
    window._layout.show_section(1)
    view = window._layout._voicemail_view
    assert window._layout._nav.badge(1) == "1"
    assert view._list.item(0).data(ROW_ROLE).unseen

    view._list.setCurrentRow(0)  # Person öffnen markiert die Nachricht auf der Box gelesen

    qtbot.waitUntil(lambda: gateway.count("voicemail_mark_read") == 1, timeout=2000)
    qtbot.waitUntil(lambda: window._layout._nav.badge(1) == "", timeout=2000)
    assert not view._list.item(0).data(ROW_ROLE).unseen
    assert gateway.count("voicemail_delete") == 0


def test_classic_voicemail_play_from_detail_pane_never_deletes(qtbot, connection):
    _store_voicemail(connection, "+49301234567", "2026-06-03T09:00:00")
    window, gateway = _classic_window(qtbot, connection)
    window._layout.show_section(1)
    window._layout._voicemail_view._list.setCurrentRow(0)

    window._layout._detail.voicemail_panel.play_button.click()

    qtbot.waitUntil(lambda: gateway.count("voicemail_audio") == 1, timeout=2000)
    qtbot.wait(100)
    assert gateway.count("voicemail_delete") == 0


def test_classic_voicemail_delete_from_detail_pane_needs_confirmation(qtbot, connection, mocker):
    _store_voicemail(connection, "+49301234567", "2026-06-03T09:00:00")
    window, gateway = _classic_window(qtbot, connection)
    window._layout.show_section(1)
    view = window._layout._voicemail_view
    view._list.setCurrentRow(0)
    question = mocker.patch(
        "fritz_callhistory.gui.voicemail_panel.QMessageBox.question",
        return_value=QMessageBox.StandardButton.No,
    )
    panel = window._layout._detail.voicemail_panel

    panel.delete_button.click()
    qtbot.wait(100)
    assert gateway.count("voicemail_delete") == 0
    assert "Fritz!Box" in question.call_args.args[2]
    assert view._list.count() == 1

    question.return_value = QMessageBox.StandardButton.Yes
    panel.delete_button.click()
    qtbot.waitUntil(lambda: gateway.count("voicemail_delete") == 1, timeout=2000)
    qtbot.waitUntil(lambda: view._list.count() == 0, timeout=2000)


def test_classic_selecting_contact_shows_header(qtbot, connection):
    contact_id = _contact_with_two_numbers(connection)
    window, _gateway = _classic_window(qtbot, connection)
    window._layout.show_section(2)

    window._layout._phonebook_tab.contact_list.setCurrentRow(0)

    detail = window._layout._detail
    assert detail.editing_contact
    assert detail.contact_editor.contact_id == contact_id


def test_classic_section_four_is_backup_placeholder_and_ctrl_4_switches(qtbot, connection):
    window, _gateway = _classic_window(qtbot, connection)

    window._section_shortcuts[3].activated.emit()

    assert window._layout._nav.label(3) == "Sicherung & Import"
    assert window._layout._stack.currentIndex() == 3


# --- Unseen (beide Anordnungen) ---


def _seen_baseline(connection):
    SyncStateRepository(connection).set(GLOBAL_SEEN_KEY, "2026-06-01T00:00:00")


def _unseen_fixture(connection):
    _seen_baseline(connection)
    _store_call(connection, "+49301234567", "2026-06-02T10:00:00", call_type=2)
    _store_call(connection, "+49891111111", "2026-06-02T11:00:00", call_type=2)


def test_people_opening_person_clears_their_unseen_count(qtbot, connection):
    _unseen_fixture(connection)
    window, _gateway = _people_window(qtbot, connection)
    counts = []
    window._layout.unseen_counts_changed.connect(lambda m, v: counts.append((m, v)))
    window._layout.reload()
    assert counts[-1] == (2, 0)
    assert sum("(1 neu)" in text for text in _sidebar_labels(window)) == 2

    window._layout.show_person("n+49301234567")

    assert counts[-1] == (1, 0)
    assert sum("(1 neu)" in text for text in _sidebar_labels(window)) == 1


def test_people_mark_all_seen_clears_everything(qtbot, connection):
    _unseen_fixture(connection)
    window, _gateway = _people_window(qtbot, connection)
    counts = []
    window._layout.unseen_counts_changed.connect(lambda m, v: counts.append((m, v)))

    window._layout.mark_all_seen_button.click()

    assert counts[-1] == (0, 0)
    assert not any("neu)" in text for text in _sidebar_labels(window))


def test_people_opening_person_marks_new_voicemail_read_on_box(qtbot, connection):
    _store_voicemail(connection, "+49301234567", "2026-06-02T10:00:00")
    window, gateway = _people_window(qtbot, connection)

    window._layout.show_person("n+49301234567")

    qtbot.waitUntil(lambda: gateway.count("voicemail_mark_read") == 1)
    qtbot.waitUntil(lambda: window.background_tasks.is_idle())
    assert gateway.count("voicemail_delete") == 0
    assert "neu)" not in " ".join(_sidebar_labels(window))


def test_classic_opening_person_clears_unseen_count_and_mark_all_seen(qtbot, connection):
    _unseen_fixture(connection)
    window, _gateway = _classic_window(qtbot, connection)
    calls_tab = window._layout._calls_tab
    assert calls_tab.new_missed_calls_count == 2

    calls_tab.all_calls_view._list.setCurrentRow(0)  # neuester Anruf: +49 891111111

    assert calls_tab.new_missed_calls_count == 1
    assert window._layout._nav.badge(0) == "1"

    calls_tab.all_calls_view.filter_bar.mark_seen_button.click()
    assert calls_tab.new_missed_calls_count == 0


# Laufende Live-Anrufe: Leiste ("Drei Spalten") bzw. Karte ("Personen")


def _running_window(qtbot, connection, layout):
    config = Config(layout=layout)
    gateway = FakeGateway(config, has_credentials=True)
    window = MainWindow(connection, config, gateway)
    qtbot.addWidget(window)
    return window, gateway


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_running_call_shows_ringing_then_connected_with_label(qtbot, connection, layout):
    _contact_with_two_numbers(connection)
    window, _gateway = _running_window(qtbot, connection, layout)
    display = window._layout._running_call
    assert display.isHidden()

    window._layout.on_live_ring("1", "+491761111111", "")
    assert not display.isHidden()
    assert display.state_label.text() == "Klingelt"
    # Vor dem Annehmen ist es noch kein Gespräch.
    assert display.headline_label.text() == "Eingehender Anruf"
    assert "Anna" in display.label.text()
    assert "+49 176 1111111" in display.label.text()
    assert display.duration_label.text() == "0:00"

    window._layout.on_live_connected("1")
    assert display.state_label.text() == "Verbunden"
    assert display.headline_label.text() == "Gespräch läuft"
    assert "Anna" in display.label.text()


@pytest.mark.parametrize(("start", "target"), [("classic", "people"), ("people", "classic")])
def test_layout_switch_keeps_running_call(qtbot, connection, start, target):
    window, _gateway = _running_window(qtbot, connection, start)
    window._on_live_ring("1", "+491761111111", "")
    window._on_live_connected("1")
    window._active_calls["1"].connected_at -= timedelta(seconds=75)

    window._switch_layout(target)

    display = window._layout._running_call
    assert not display.isHidden()
    assert display.state_label.text() == "Verbunden"
    # Die Dauer läuft weiter statt nach dem Wechsel bei 0:00 neu zu beginnen.
    assert display.duration_label.text() in ("1:15", "1:16")

    window._on_live_disconnected("1")
    assert display.isHidden()
    window._switch_layout(start)
    assert window._layout._running_call.isHidden()


def test_people_running_call_card_leaves_bottom_bar_free(qtbot, connection):
    window, _gateway = _running_window(qtbot, connection, "people")
    window.resize(1000, 700)
    window.show()
    qtbot.waitExposed(window)

    window._layout.on_live_ring("1", "+491761111111", "")

    card = window._layout._running_call
    assert card.geometry().bottom() < window._layout.chrome.geometry().top()


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_running_call_disconnect_hides_display_and_triggers_sync(qtbot, connection, layout):
    window, gateway = _running_window(qtbot, connection, layout)
    window._layout.on_live_ring("1", "+491761111111", "")
    window._layout.on_live_connected("1")

    window._layout.on_live_disconnected("1")

    assert window._layout._running_call.isHidden()
    qtbot.waitUntil(lambda: gateway.count("sync") == 1, timeout=3000)


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_disconnect_of_unknown_connection_triggers_no_sync(qtbot, connection, layout):
    window, gateway = _running_window(qtbot, connection, layout)
    ended = []
    window._layout.live_call_ended.connect(lambda: ended.append(True))

    window._layout.on_live_connected("7")  # z.B. ausgehender Anruf, nie "Klingelt"
    window._layout.on_live_disconnected("7")

    assert ended == []


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_running_call_cleared_by_clear_live_calls(qtbot, connection, layout):
    window, _gateway = _running_window(qtbot, connection, layout)
    window._layout.on_live_ring("1", "+491761111111", "")

    window._layout.clear_live_calls()

    assert window._layout._running_call.isHidden()


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_running_call_click_opens_person(qtbot, connection, layout):
    contact_id = _contact_with_two_numbers(connection)
    _store_call(connection, "+491761111111", "2026-06-01T10:00:00")
    window, _gateway = _running_window(qtbot, connection, layout)
    window._layout.on_live_ring("1", "+491761111111", "")

    with qtbot.waitSignal(window._layout._running_call.person_requested) as blocker:
        qtbot.mouseClick(window._layout._running_call, Qt.MouseButton.LeftButton)

    assert blocker.args == [f"c{contact_id}"]
    thread = window._layout._thread if layout == "people" else window._layout._detail
    assert thread.person_key == f"c{contact_id}"


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_running_call_click_opens_person_without_history(qtbot, connection, layout):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    window, _gateway = _running_window(qtbot, connection, layout)
    window._layout.on_live_ring("1", "+49891111111", "")  # Erstanrufer, noch kein Eintrag

    qtbot.mouseClick(window._layout._running_call, Qt.MouseButton.LeftButton)

    thread = _thread_of(window)
    assert thread.person_key == "n+49891111111"
    assert thread.isVisibleTo(window._layout)


# --- Telefonbuch-Kontakte aus den Personenansichten bearbeiten (beide Anordnungen) ---


def _fill_contact_dialog(mocker, name=None, numbers=None):
    """Ersetzt ContactEditDialog.exec: trägt Eingaben ein und "klickt" Speichern."""
    from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog

    def fake_exec(self):
        if name is not None:
            self._name_edit.setText(name)
        for number in numbers or []:
            self._add_number_row(number)
        return ContactEditDialog.DialogCode.Accepted

    mocker.patch.object(ContactEditDialog, "exec", fake_exec)


def _contact_window(qtbot, connection, layout):
    maker = _people_window if layout == "people" else _classic_window
    window, _gateway = maker(qtbot, connection)
    return window


def _show(window, layout, key):
    if layout == "classic":
        window._layout._detail.show_person(key)
    else:
        window._layout.show_person(key)


def _thread_of(window):
    layout = window._layout
    return layout._thread if hasattr(layout, "_thread") else layout._detail


def _contact_names(connection):
    return [c.display_name for c in LocalPhonebookRepository(connection).list_all()]


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_save_unknown_caller_as_contact_moves_entries_under_new_person(
    qtbot, connection, mocker, layout
):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    window = _contact_window(qtbot, connection, layout)
    _show(window, layout, "n+49301234567")
    assert _thread_of(window).edit_button.isHidden()
    _fill_contact_dialog(mocker, name="Berta")

    button = _thread_of(window).save_contact_button
    prefilled = []
    from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog

    real_init = ContactEditDialog.__init__

    def spy(self, *args, **kwargs):
        prefilled.append(kwargs.get("prefill_number"))
        real_init(self, *args, **kwargs)

    mocker.patch.object(ContactEditDialog, "__init__", spy)
    button.click()

    assert prefilled == ["+49301234567"]
    assert _contact_names(connection) == ["Berta"]
    thread = _thread_of(window)
    assert thread._title.text() == "Berta"
    assert thread.person_key.startswith("c")
    assert _thread_of(window).save_contact_button.isHidden()


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_adding_number_to_contact_merges_that_numbers_history(qtbot, connection, mocker, layout):
    contact_id = LocalPhonebookRepository(connection).create(
        display_name="Anna",
        notes=None,
        numbers=[("+491761111111", "+491761111111", "mobile", False)],
    )
    CallerDirectory.for_connection(connection).refresh_names()
    _store_call(connection, "+491761111111", "2026-06-01T10:00:00")
    _store_call(connection, "+49301234567", "2026-06-02T10:00:00", call_type=2)
    window = _contact_window(qtbot, connection, layout)
    _show(window, layout, f"c{contact_id}")
    thread = _thread_of(window)
    assert not any("Verpasst" in lb.text() for lb in thread.findChildren(QLabel))
    _fill_contact_dialog(mocker, numbers=["+49301234567"])

    _thread_of(window).edit_button.click()

    assert any("Verpasst" in lb.text() for lb in thread.findChildren(QLabel))
    assert len(thread._call_buttons) == 2


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_deleting_contact_keeps_entries_as_callers(qtbot, connection, mocker, layout):
    contact_id = LocalPhonebookRepository(connection).create(
        display_name="Anna",
        notes=None,
        numbers=[("+49301234567", "+49301234567", "home", False)],
    )
    CallerDirectory.for_connection(connection).refresh_names()
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    window = _contact_window(qtbot, connection, layout)
    _show(window, layout, f"c{contact_id}")
    question = mocker.patch(
        "fritz_callhistory.gui.person_thread.QMessageBox.question",
        return_value=QMessageBox.StandardButton.No,
    )

    _thread_of(window).delete_contact_button.click()
    assert _contact_names(connection) == ["Anna"]
    assert "Verlauf" in question.call_args.args[2]

    question.return_value = QMessageBox.StandardButton.Yes
    _thread_of(window).delete_contact_button.click()

    assert _contact_names(connection) == []
    thread = _thread_of(window)
    assert thread.person_key == "n+49301234567"
    assert any("Eingehend" in lb.text() for lb in thread.findChildren(QLabel))
    assert not _thread_of(window).save_contact_button.isHidden()


def test_people_plus_contact_button_creates_contact_and_opens_it(qtbot, connection, mocker):
    window, _gateway = _people_window(qtbot, connection)
    _fill_contact_dialog(mocker, name="Carla", numbers=["+49401234567"])

    button = window._layout.new_contact_button
    button.click()

    assert _contact_names(connection) == ["Carla"]
    assert _thread_of(window)._title.text() == "Carla"


def test_contact_form_says_changes_stay_in_app(qtbot):
    from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog

    dialog = ContactEditDialog()
    qtbot.addWidget(dialog)

    texts = " ".join(label.text() for label in dialog.findChildren(QLabel))
    assert "Fritz!Box" in texts and "bleiben in der App" in texts


def test_contact_changes_relabel_calls_list_in_classic(qtbot, connection, mocker):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    window = _contact_window(qtbot, connection, "classic")
    _show(window, "classic", "n+49301234567")
    _fill_contact_dialog(mocker, name="Berta")

    _thread_of(window).save_contact_button.click()

    view = window._layout._calls_tab.all_calls_view
    assert view._list.item(0).data(ROW_ROLE).name == "Berta"


# --- Sicherung & Import ---


def _backup_window(qtbot, tmp_path, layout):
    from fritz_callhistory.db.connection import connect

    connection = connect(tmp_path / "live.sqlite3")
    config = Config(address="", layout=layout)
    window = MainWindow(connection, config, FakeGateway(config, has_credentials=False))
    qtbot.addWidget(window)
    return window, connection


def _count(connection, table):
    return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_backup_then_restore_round_trip(qtbot, tmp_path, mocker, layout):
    window, connection = _backup_window(qtbot, tmp_path, layout)
    _store_call(connection, "+491761111111", "2026-06-01T10:00:00")
    _store_voicemail(connection, "+491761111111", "2026-06-01T11:00:00")
    LocalPhonebookRepository(connection).create(
        display_name="Anna",
        notes=None,
        numbers=[("+491761111111", "+491761111111", "mobile", True)],
    )
    backup_file = tmp_path / "sicherung.sqlite"
    mocker.patch(
        "fritz_callhistory.gui.main_window.QFileDialog.getSaveFileName",
        return_value=(str(backup_file), ""),
    )

    window._layout._backup_panel.backup_button.click()

    qtbot.waitUntil(lambda: "Sicherung gespeichert" in window._layout.message(), timeout=3000)
    assert backup_file.exists()
    assert (
        "1 Anrufe, 1 Nachrichten, 1 Kontakte"
        in window._layout._backup_panel.last_backup_label.text()
    )

    # Danach ändert sich der Bestand; Wiederherstellen bringt den alten Stand zurück.
    _store_call(connection, "+49301234567", "2026-06-02T10:00:00")
    connection.execute("DELETE FROM voicemail_messages")
    connection.commit()
    mocker.patch(
        "fritz_callhistory.gui.main_window.QFileDialog.getOpenFileName",
        return_value=(str(backup_file), ""),
    )
    mocker.patch(
        "fritz_callhistory.gui.main_window.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Yes,
    )

    window._layout._backup_panel.restore_button.click()

    assert _count(connection, "calls") == 1
    assert _count(connection, "voicemail_messages") == 1
    assert _count(connection, "phonebook_contacts") == 1
    assert "wiederhergestellt" in window._layout.message()


def test_restore_reloads_contacts_section_in_classic(qtbot, tmp_path, mocker):
    window, connection = _backup_window(qtbot, tmp_path, "classic")
    backup_file = tmp_path / "sicherung.sqlite"
    mocker.patch(
        "fritz_callhistory.gui.main_window.QFileDialog.getSaveFileName",
        return_value=(str(backup_file), ""),
    )
    window._layout._backup_panel.backup_button.click()
    qtbot.waitUntil(lambda: backup_file.exists(), timeout=3000)
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("backup"), timeout=3000)
    LocalPhonebookRepository(connection).create(
        display_name="Anna",
        notes=None,
        numbers=[("+491761111111", "+491761111111", "mobile", True)],
    )
    phonebook = window._layout._phonebook_tab
    phonebook.reload()
    assert phonebook.contact_list.count() == 1
    mocker.patch(
        "fritz_callhistory.gui.main_window.QFileDialog.getOpenFileName",
        return_value=(str(backup_file), ""),
    )
    mocker.patch(
        "fritz_callhistory.gui.main_window.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Yes,
    )

    window._layout._backup_panel.restore_button.click()

    assert phonebook.contact_list.count() == 0


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_restore_refuses_non_backup_file_and_keeps_data(qtbot, tmp_path, mocker, layout):
    window, connection = _backup_window(qtbot, tmp_path, layout)
    _store_call(connection, "+491761111111", "2026-06-01T10:00:00")
    junk = tmp_path / "kein-backup.sqlite"
    junk.write_bytes(b"not sqlite at all" * 50)
    mocker.patch(
        "fritz_callhistory.gui.main_window.QFileDialog.getOpenFileName",
        return_value=(str(junk), ""),
    )
    warning = mocker.patch("fritz_callhistory.gui.main_window.QMessageBox.warning")
    question = mocker.patch("fritz_callhistory.gui.main_window.QMessageBox.question")

    window._layout._backup_panel.restore_button.click()

    assert warning.call_count == 1
    assert "keine SQLite" in warning.call_args.args[2]
    question.assert_not_called()
    assert _count(connection, "calls") == 1


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_restore_declined_keeps_data(qtbot, tmp_path, mocker, layout):
    window, connection = _backup_window(qtbot, tmp_path, layout)
    other = tmp_path / "other.sqlite3"
    from fritz_callhistory.db.connection import connect

    connect(other).close()
    mocker.patch(
        "fritz_callhistory.gui.main_window.QFileDialog.getOpenFileName",
        return_value=(str(other), ""),
    )
    mocker.patch(
        "fritz_callhistory.gui.main_window.QMessageBox.question",
        return_value=QMessageBox.StandardButton.No,
    )
    _store_call(connection, "+491761111111", "2026-06-01T10:00:00")

    window._layout._backup_panel.restore_button.click()

    assert _count(connection, "calls") == 1


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_backup_cannot_start_while_app_update_installs(qtbot, tmp_path, mocker, layout):
    window, _connection = _backup_window(qtbot, tmp_path, layout)
    mocker.patch.object(
        window.background_tasks, "is_running", side_effect=lambda key: key == "app-update-install"
    )
    dialog = mocker.patch("fritz_callhistory.gui.main_window.QFileDialog.getSaveFileName")

    window._layout._backup_panel.backup_button.click()

    dialog.assert_not_called()
    assert "Update" in window._layout.message()


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_backup_runs_as_background_task_with_key_backup(qtbot, tmp_path, mocker, layout):
    window, _connection = _backup_window(qtbot, tmp_path, layout)
    mocker.patch(
        "fritz_callhistory.gui.main_window.QFileDialog.getSaveFileName",
        return_value=(str(tmp_path / "b.sqlite"), ""),
    )
    started = []
    original = window.background_tasks.start

    def spy(*args, **kwargs):
        started.append(kwargs.get("key"))
        return original(*args, **kwargs)

    mocker.patch.object(window.background_tasks, "start", side_effect=spy)

    window._layout._backup_panel.backup_button.click()

    assert started == ["backup"]
    qtbot.waitUntil(lambda: "Sicherung gespeichert" in window._layout.message(), timeout=3000)


def test_nav_foot_counts_stored_entries(qtbot, connection):
    _store_call(connection, "+491111111", "2026-06-05T10:00:00")
    _store_call(connection, "+492222222", "2026-06-06T10:00:00")
    window = _make_window(connection)
    qtbot.addWidget(window)

    assert window._layout._nav.foot_text() == "2 Einträge lokal gespeichert"

    _store_call(connection, "+493333333", "2026-06-07T10:00:00")
    window._layout.reload()

    assert window._layout._nav.foot_text() == "3 Einträge lokal gespeichert"


def test_nav_click_switches_section(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    window._layout._nav.button(2).click()

    assert window._layout._stack.currentIndex() == 2
    assert window._layout._nav.currentRow() == 2


def test_running_call_strip_shows_headline_and_open_button(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)
    display = window._layout._running_call

    window.show()
    window._layout.on_live_ring("1", "+49 176 1111111", "")

    assert display.headline_label.text() == "Eingehender Anruf"
    assert display.open_button.text() == "Verlauf öffnen"
    assert display.open_button.isVisibleTo(display)


def test_classic_filter_state_survives_switch_to_people_and_back(qtbot, connection):
    from datetime import date

    _store_call(connection, "+49301234567", "2026-06-01T10:00:00", call_type=2)
    window, _gateway = _classic_window(qtbot, connection)
    bar = window._layout._calls_tab.all_calls_view.filter_bar
    bar.set_state(
        search="301", date_from=date(2026, 5, 1), date_to=date(2026, 6, 30), kind="missed"
    )

    window._apply_settings_change(Config(layout="people"))
    people_state = window._layout.filter_state()
    assert people_state["search"] == "301"
    assert people_state["kind"] == "missed"
    assert people_state["date_from"] == date(2026, 5, 1)

    window._apply_settings_change(Config(layout="classic"))
    bar = window._layout._calls_tab.all_calls_view.filter_bar
    assert bar.search_text() == "301"
    assert bar.kind() == "missed"
    assert bar.date_to() == date(2026, 6, 30)


def test_backup_section_hides_detail_pane_and_restores_it(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)
    window.show()
    layout = window._layout
    assert layout._detail.isVisibleTo(window)

    layout.show_section(3)
    assert not layout._detail.isVisibleTo(window)

    layout.show_section(0)
    assert layout._detail.isVisibleTo(window)


def test_backup_panel_has_two_cards_with_actions(qtbot, connection):
    from fritz_callhistory.gui.backup_panel import BackupPanel

    panel = BackupPanel(connection)
    qtbot.addWidget(panel)

    cards = panel.cards()
    assert len(cards) == 2
    assert panel.backup_button.parent() is cards[0]
    assert panel.restore_button.parent() is cards[0]
    assert panel.import_from_box_button.parent() is cards[1]
    assert panel.import_from_file_button.parent() is cards[1]
    assert panel.export_to_file_button.parent() is cards[1]
    assert panel.last_backup_label.text().startswith("Letzte Sicherung:")


def test_backup_panel_grid_wraps_cards_when_narrow(qtbot, connection):
    from fritz_callhistory.gui.backup_panel import BackupPanel

    panel = BackupPanel(connection)
    qtbot.addWidget(panel)
    panel.resize(900, 400)
    panel.show()
    first, second = panel.cards()
    assert first.geometry().y() == second.geometry().y()

    panel.resize(300, 600)
    qtbot.waitUntil(lambda: first.geometry().y() < second.geometry().y())


def test_detail_pane_gets_mockup_share_of_width(qtbot, connection):
    """Liste : Detail startet wie im Mockup bei 1,25 : 1, auch beim Zurückkommen aus
    "Sicherung & Import" - das Detail wird nicht von der Filterleiste zusammengedrückt."""
    window = _make_window(connection)
    qtbot.addWidget(window)
    window.resize(1400, 900)
    window.show()
    qtbot.waitExposed(window)
    layout = window._layout

    def detail_share() -> float:
        list_width, detail_width = layout._splitter.sizes()
        return detail_width / (list_width + detail_width)

    assert detail_share() >= 0.42
    layout.show_section(3)
    layout.show_section(0)
    assert detail_share() >= 0.42


# --- Review-Nachträge zu PR #49 ---


def test_restore_refused_while_any_background_task_runs(qtbot, tmp_path, mocker):
    window, _connection = _backup_window(qtbot, tmp_path, "classic")
    release = threading.Event()
    # z.B. ein Markieren-als-gelesen, das danach lokal in die Datenbank schreibt
    window.background_tasks.start(
        release.wait, window, lambda _r: None, lambda _e: None, key="voicemail-mark-read"
    )
    open_dialog = mocker.patch("fritz_callhistory.gui.main_window.QFileDialog.getOpenFileName")

    window._layout._backup_panel.restore_button.click()

    open_dialog.assert_not_called()
    assert "Wiederherstellen nicht möglich" in window._layout.message()
    release.set()
    qtbot.waitUntil(lambda: window.background_tasks.is_idle(), timeout=3000)


def test_restore_brings_back_the_global_seen_time_in_classic(qtbot, tmp_path, mocker):
    from fritz_callhistory.db.connection import connect

    connection = connect(tmp_path / "live.sqlite3")
    _seen_baseline(connection)
    _store_call(connection, "+49301234567", "2026-06-02T10:00:00", call_type=2)
    config = Config(address="", layout="classic")
    window = MainWindow(connection, config, FakeGateway(config, has_credentials=False))
    qtbot.addWidget(window)
    view = window._layout._calls_tab.all_calls_view
    assert window._layout._calls_tab.new_missed_calls_count == 1
    backup_file = tmp_path / "sicherung.sqlite"
    mocker.patch(
        "fritz_callhistory.gui.main_window.QFileDialog.getSaveFileName",
        return_value=(str(backup_file), ""),
    )
    window._layout._backup_panel.backup_button.click()
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("backup"), timeout=3000)
    view.filter_bar.mark_seen_button.click()
    assert window._layout._calls_tab.new_missed_calls_count == 0
    mocker.patch(
        "fritz_callhistory.gui.main_window.QFileDialog.getOpenFileName",
        return_value=(str(backup_file), ""),
    )
    mocker.patch(
        "fritz_callhistory.gui.main_window.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Yes,
    )

    window._layout._backup_panel.restore_button.click()

    # Die Sicherung kannte den Anruf noch als ungesehen.
    assert window._layout._calls_tab.new_missed_calls_count == 1


@pytest.mark.parametrize("layout", ["classic", "people"])
def test_opening_second_person_during_mark_read_still_marks_theirs(qtbot, connection, layout):
    _store_voicemail(connection, "+49301234567", "2026-06-02T10:00:00")
    _store_voicemail(connection, "+49891111111", "2026-06-02T11:00:00")
    release = threading.Event()

    def mark_read(message):
        if message.caller_number == "+49301234567":
            release.wait()

    config = Config(layout=layout)
    gateway = FakeGateway(config, has_credentials=True, handlers={"voicemail_mark_read": mark_read})
    window = MainWindow(connection, config, gateway)
    qtbot.addWidget(window)

    window._layout.show_person("n+49301234567")
    window._layout.show_person("n+49891111111")

    qtbot.waitUntil(lambda: gateway.count("voicemail_mark_read") == 2, timeout=3000)
    release.set()
    qtbot.waitUntil(lambda: window.background_tasks.is_idle(), timeout=3000)


def test_playing_voicemail_in_people_thread_clears_sidebar_new_count(qtbot, connection):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    window, gateway = _people_window(qtbot, connection)
    # Der Start-Sync lädt danach alles neu - das würde den Fehler verdecken.
    qtbot.waitUntil(lambda: gateway.count("sync") == 1, timeout=3000)
    qtbot.waitUntil(lambda: window.background_tasks.is_idle(), timeout=3000)
    window._layout.show_person("n+49301234567")
    # Kommt erst nach dem Öffnen dazu (z.B. per Sync), ist also noch neu.
    _store_voicemail(connection, "+49301234567", "2026-06-02T10:00:00")
    window._layout.reload()
    assert any("(1 neu)" in text for text in _sidebar_labels(window))
    thread = window._layout._thread
    [bubble] = thread._bubbles.values()

    bubble.play_button.click()

    qtbot.waitUntil(lambda: gateway.count("voicemail_audio") == 1, timeout=2000)
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("voicemail-audio"))
    assert not any("neu)" in text for text in _sidebar_labels(window))
