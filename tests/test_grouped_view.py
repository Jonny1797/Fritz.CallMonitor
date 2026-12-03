"""Gruppierte Anrufliste ("Nach Person gruppieren") in "Drei Spalten" über MainWindow."""

from datetime import datetime, timedelta

from PySide6.QtCore import QDate

from fritz_callhistory.db.repository import (
    CallRepository,
    ContactRepository,
    LocalPhonebookRepository,
    VoicemailRepository,
)
from fritz_callhistory.gui.grouped_view import GroupRow
from fritz_callhistory.gui.person_list import ROW_ROLE
from fritz_callhistory.sync.caller_directory import CallerDirectory
from tests.test_main_window import _make_window

_SEEN_KEY = "missed_calls_last_seen_at"


def _store_call(connection, number, when, call_type=1):
    CallRepository(connection).insert(
        contact_id=ContactRepository(connection).upsert(number, is_anonymous=number == "anonymous"),
        call_type=call_type,
        caller_number=number,
        called_number=None,
        port=None,
        device=None,
        call_date=when,
        duration_seconds=65,
        raw_name=None,
    )


def _store_voicemail(connection, number, when):
    VoicemailRepository(connection).insert_or_update(
        tam_index=0,
        box_path=f"/p/{when}",
        caller_number=number,
        called_number=None,
        message_date=when,
        duration_seconds=5,
        raw_name=None,
        is_new=True,
    )


def _set_seen(connection, when):
    connection.execute(
        "INSERT OR REPLACE INTO sync_state (key, value) VALUES (?, ?)", (_SEEN_KEY, when)
    )


def _grouped_window(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)
    tab = window._layout._calls_tab
    tab._filter_bar.group_check.setChecked(True)
    return window, tab


def _rows(tab) -> list[GroupRow]:
    view = tab.grouped_view._list
    return [view.item(i).data(ROW_ROLE) for i in range(view.count())]


def _ago(**delta) -> str:
    return (datetime.now() - timedelta(**delta)).isoformat(timespec="seconds")


def test_one_row_per_person_with_counts_last_time_and_badge(qtbot, connection):
    LocalPhonebookRepository(connection).create(
        display_name="Mama",
        notes=None,
        numbers=[
            ("+491761111111", "+491761111111", "mobile", True),
            ("+49301234567", "+49301234567", "home", False),
        ],
    )
    _store_call(connection, "+491761111111", _ago(days=3), call_type=1)
    _store_call(connection, "+49301234567", _ago(days=2), call_type=1)
    _store_call(connection, "+49301234567", _ago(days=1), call_type=3)
    _store_call(connection, "+49301234567", _ago(hours=2), call_type=2)
    _store_voicemail(connection, "+49301234567", _ago(hours=5))
    _store_call(connection, "+49891111111", _ago(days=4), call_type=1)
    CallerDirectory.for_connection(connection).refresh_names()
    _set_seen(connection, _ago(days=10))

    _window, tab = _grouped_window(qtbot, connection)

    rows = _rows(tab)
    assert len(rows) == 2  # Mama (zwei Nummern, ein Eintrag) und die fremde Nummer
    mama = rows[0]
    assert mama.name == "Mama"
    assert mama.entry_count == 5
    assert mama.counts == {"in": 2, "out": 1, "missed": 1, "vm": 1}
    assert mama.unseen == 2  # verpasster Anruf + neue Nachricht
    assert mama.sub.startswith("5 Einträge · zuletzt ")


def test_all_anonymous_callers_form_one_row(qtbot, connection):
    _store_call(connection, "anonymous", _ago(days=2), call_type=2)
    _store_call(connection, "anonymous", _ago(days=1), call_type=2)

    _window, tab = _grouped_window(qtbot, connection)

    [row] = _rows(tab)
    assert row.name == "Anonym / unterdrückt"
    assert row.entry_count == 2


def test_filters_narrow_the_grouped_rows(qtbot, connection):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00", call_type=1)
    _store_call(connection, "+49891111111", "2026-06-10T10:00:00", call_type=2)
    _set_seen(connection, "2026-06-05T00:00:00")
    _window, tab = _grouped_window(qtbot, connection)
    bar = tab._filter_bar
    assert len(_rows(tab)) == 2

    bar.kind_seg.set_value("missed")
    assert [r.counts for r in _rows(tab)] == [{"missed": 1}]

    bar.kind_seg.set_value("all")
    bar.unseen_check.setChecked(True)
    assert [r.counts for r in _rows(tab)] == [{"missed": 1}]

    bar.unseen_check.setChecked(False)
    bar.search_edit.setText("0301")
    qtbot.waitUntil(lambda: len(_rows(tab)) == 1, timeout=2000)
    assert _rows(tab)[0].counts == {"in": 1}

    bar.search_edit.setText("")
    qtbot.waitUntil(lambda: len(_rows(tab)) == 2, timeout=2000)
    bar.from_edit.setDate(QDate(2026, 6, 5))
    assert [r.counts for r in _rows(tab)] == [{"missed": 1}]


def test_selecting_a_row_shows_the_person_and_marks_them_seen(qtbot, connection):
    _store_call(connection, "+49301234567", _ago(hours=3), call_type=2)
    _set_seen(connection, _ago(days=2))
    window, tab = _grouped_window(qtbot, connection)
    assert _rows(tab)[0].unseen == 1

    tab.grouped_view._list.setCurrentRow(0)

    detail = window._layout._detail
    assert detail.person_key == "n+49301234567"
    assert _rows(tab)[0].unseen == 0
    assert tab.grouped_view.selected_key() == "n+49301234567"


def test_old_grouped_view_is_gone(qtbot, connection):
    window = _make_window(connection)
    qtbot.addWidget(window)

    assert not hasattr(window._layout._calls_tab, "contacts_view")
