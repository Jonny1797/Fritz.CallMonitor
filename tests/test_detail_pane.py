"""Detailbereich in "Drei Spalten": Personenkopf, Panel zum gewählten Eintrag, kompakter Verlauf."""

from PySide6.QtWidgets import QMessageBox, QPushButton

from fritz_callhistory.db.repository import LocalPhonebookRepository, SyncStateRepository
from fritz_callhistory.sync.history import GLOBAL_SEEN_KEY
from fritz_callhistory.sync.caller_directory import CallerDirectory
from tests.test_main_window import (
    _buttons,
    _classic_window,
    _store_call,
    _store_voicemail,
)


def _anna(connection):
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


def _detail(window):
    return window._layout._detail


def test_empty_pane_shows_hint_only(qtbot, connection):
    window, _ = _classic_window(qtbot, connection)
    detail = _detail(window)
    window.show()

    assert detail.person_key is None
    assert detail.empty_label.isVisibleTo(detail)
    assert not detail.header.isVisibleTo(detail)
    assert not detail.call_panel.isVisibleTo(detail)
    assert not detail.voicemail_panel.isVisibleTo(detail)


def test_selecting_call_shows_call_panel_and_history(qtbot, connection):
    _anna(connection)
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    _store_call(connection, "+491761111111", "2026-06-02T11:00:00", call_type=2)
    window, _ = _classic_window(qtbot, connection)
    window.show()

    window._layout._calls_tab.all_calls_view._list.setCurrentRow(1)  # ältester

    detail = _detail(window)
    assert detail.header.title_label.text() == "Anna"
    assert detail.call_panel.isVisibleTo(detail)
    assert not detail.voicemail_panel.isVisibleTo(detail)
    assert detail.call_panel.title_label.text() == "Ausgewählter Anruf"
    text = detail.call_panel.summary_label.text()
    assert "Eingehend" in text
    assert "01.06.2026 10:00" in text
    assert "Dauer" in text and "1:05" in text
    assert "+49 30 1234567" in detail.call_panel.meta_label.text()
    assert detail.history_title.text() == "Verlauf mit Anna (2)"
    assert len(detail.history_rows) == 2
    assert _buttons(detail, "Mobil anrufen")


def test_history_rows_show_type_and_time_and_unseen_is_bold(qtbot, connection):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00", call_type=2)
    SyncStateRepository(connection).set(GLOBAL_SEEN_KEY, "2000-01-01T00:00:00")
    window, _ = _classic_window(qtbot, connection)
    detail = _detail(window)

    detail.show_person("n+49301234567")

    [row] = detail.history_rows
    assert row.type_label.text() == "Verpasst"
    assert "·" in row.when_label.text()
    assert row.property("unseen") is True


def test_selecting_voicemail_shows_voicemail_panel(qtbot, connection):
    _store_voicemail(connection, "+49301234567", "2026-06-03T09:00:00")
    window, _ = _classic_window(qtbot, connection)
    window.show()
    window._layout.show_section(1)

    window._layout._voicemail_view._list.setCurrentRow(0)

    detail = _detail(window)
    panel = detail.voicemail_panel
    assert detail.voicemail_panel.isVisibleTo(detail)
    assert not detail.call_panel.isVisibleTo(detail)
    assert "Nachricht vom" in panel.title_label.text()
    assert "markiert die Nachricht auch auf der Fritz!Box als gelesen" in panel.note_label.text()
    assert panel.delete_button.text() == "Auf der Fritz!Box löschen"
    assert detail.person_key == "n+49301234567"


def test_listen_button_in_history_selects_and_plays_voicemail(qtbot, connection):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    _store_voicemail(connection, "+49301234567", "2026-06-02T10:00:00")
    window, gateway = _classic_window(qtbot, connection)
    window.show()
    detail = _detail(window)
    detail.show_person("n+49301234567")
    assert not detail.voicemail_panel.isVisibleTo(detail)

    [listen] = _buttons(detail, "anhören")
    listen.click()

    assert detail.voicemail_panel.isVisibleTo(detail)
    qtbot.waitUntil(lambda: gateway.count("voicemail_audio") == 1, timeout=2000)
    assert gateway.count("voicemail_delete") == 0


def test_voicemail_delete_needs_confirmation_and_deletes_on_box(qtbot, connection, mocker):
    _store_voicemail(connection, "+49301234567", "2026-06-02T10:00:00")
    window, gateway = _classic_window(qtbot, connection)
    window.show()
    detail = _detail(window)
    detail.show_person("n+49301234567")
    [listen] = _buttons(detail, "anhören")
    listen.click()
    question = mocker.patch(
        "fritz_callhistory.gui.voicemail_panel.QMessageBox.question",
        return_value=QMessageBox.StandardButton.No,
    )

    detail.voicemail_panel.delete_button.click()
    assert gateway.count("voicemail_delete") == 0

    question.return_value = QMessageBox.StandardButton.Yes
    detail.voicemail_panel.delete_button.click()
    qtbot.waitUntil(lambda: gateway.count("voicemail_delete") == 1, timeout=2000)
    qtbot.waitUntil(lambda: not detail.voicemail_panel.isVisibleTo(detail), timeout=2000)


def test_opening_person_marks_new_voicemail_read_on_box(qtbot, connection):
    _store_voicemail(connection, "+49301234567", "2026-06-02T10:00:00")
    window, gateway = _classic_window(qtbot, connection)

    _detail(window).show_person("n+49301234567")

    qtbot.waitUntil(lambda: gateway.count("voicemail_mark_read") == 1, timeout=2000)
    assert gateway.count("voicemail_delete") == 0


def test_dial_from_pane_header(qtbot, connection):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    window, gateway = _classic_window(qtbot, connection)
    _detail(window).show_person("n+49301234567")

    [button] = _buttons(_detail(window), "Anrufen")
    button.click()

    qtbot.waitUntil(lambda: gateway.count("dial") == 1, timeout=2000)


def test_switching_section_clears_pane(qtbot, connection):
    _anna(connection)
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    window, _ = _classic_window(qtbot, connection)
    window.show()
    window._layout._calls_tab.all_calls_view._list.setCurrentRow(0)
    detail = _detail(window)
    assert detail.person_key is not None

    window._layout.show_section(2)

    assert detail.person_key is None
    assert detail.empty_label.isVisibleTo(detail)
    assert not detail.header.isVisibleTo(detail)
    assert not detail.history_frame.isVisibleTo(detail)


def test_buttons_are_plain_push_buttons(qtbot, connection):
    window, _ = _classic_window(qtbot, connection)
    assert all(isinstance(b, QPushButton) for b in _detail(window).findChildren(QPushButton))


def test_switching_sections_clears_list_selection_so_entry_can_be_reselected(qtbot, connection):
    # Bug: Ansicht verlassen leert den Detailbereich, die Liste behielt aber die
    # Auswahl - ein erneuter Klick auf den einzigen Eintrag löste nichts mehr aus.
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    _store_voicemail(connection, "+49301234567", "2026-06-03T09:00:00")
    _anna(connection)
    window, _ = _classic_window(qtbot, connection)
    window.show()
    layout = window._layout
    detail = _detail(window)
    lists = {
        0: layout._calls_tab.all_calls_view._list,
        1: layout._voicemail_view._list,
        2: layout._phonebook_tab.contact_list,
    }

    for section, entries in lists.items():
        layout.show_section(section)
        entries.setCurrentRow(0)
        assert detail.person_key is not None or detail.editing_contact

        layout.show_section(3 if section != 3 else 0)
        layout.show_section(section)

        assert entries.currentItem() is None
        assert not entries.selectedItems()
        entries.setCurrentRow(0)
        assert detail.person_key is not None or detail.editing_contact
