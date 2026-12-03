"""Anrufbeantworter-Liste: Zeilen im Stil der Anrufliste, Filterleiste, Auswahl."""

from datetime import date

from fritz_callhistory.db.repository import (
    LocalPhonebookRepository,
    PhonebookRepository,
    VoicemailRepository,
)
from fritz_callhistory.gui.call_list import ITEM_ROLE, ROW_ROLE
from fritz_callhistory.gui.voicemail_view import VoicemailView
from fritz_callhistory.sync.caller_directory import CallerDirectory


def _insert_message(connection, **overrides):
    defaults = dict(
        tam_index=0,
        box_path="/download.lua?path=/data/tam/rec/rec.0.000",
        caller_number="+491712345678",
        called_number="+4969123456",
        message_date="2026-06-01T10:00:00",
        duration_seconds=4,
        raw_name="Georg",
        is_new=True,
    )
    defaults.update(overrides)
    VoicemailRepository(connection).insert_or_update(**defaults)


def _view(qtbot, connection):
    view = VoicemailView(connection)
    qtbot.addWidget(view)
    return view


def _rows(view):
    return [view._list.item(i).data(ROW_ROLE) for i in range(view._list.count())]


def test_row_for_phonebook_contact_shows_number_and_type(qtbot, connection):
    LocalPhonebookRepository(connection).create(
        display_name="Georgia",
        notes=None,
        numbers=[("+491712345678", "+491712345678", "mobile", False)],
    )
    CallerDirectory.for_connection(connection).refresh_names()
    _insert_message(connection, is_new=False)

    [row] = _rows(_view(qtbot, connection))

    assert row.kind == "vm"
    assert row.name == "Georgia"
    assert row.number == "+49 171 2345678"
    assert row.sub == "Mobil"
    assert row.duration == "0:04"
    assert row.unseen is False


def test_row_for_unknown_number_says_not_in_phonebook(qtbot, connection):
    _insert_message(connection, raw_name=None, caller_number="+491752222222")

    [row] = _rows(_view(qtbot, connection))

    assert row.name == "+49 175 2222222"
    assert row.number == ""
    assert row.sub == "nicht im Telefonbuch"


def test_row_with_box_raw_name_keeps_number_visible(qtbot, connection):
    _insert_message(connection, raw_name="Roh")

    [row] = _rows(_view(qtbot, connection))

    assert row.name == "Roh"
    assert row.number == "+49 171 2345678"
    assert row.sub == "nicht im Telefonbuch"


def test_row_for_anonymous_caller(qtbot, connection):
    _insert_message(connection, caller_number=None, raw_name=None)

    [row] = _rows(_view(qtbot, connection))

    assert row.name == "Anonym / unterdrückt"
    assert row.number == ""


def test_new_messages_are_unseen_and_newest_first(qtbot, connection):
    _insert_message(connection, box_path="a", is_new=False)
    _insert_message(connection, box_path="b", is_new=True, message_date="2026-06-02T10:00:00")

    rows = _rows(_view(qtbot, connection))

    assert [r.unseen for r in rows] == [True, False]


def test_telefonbuch_name_beats_box_raw_name(qtbot, connection):
    LocalPhonebookRepository(connection).create(
        display_name="Georgia",
        notes=None,
        numbers=[("+491712345678", "+491712345678", "home", False)],
    )
    CallerDirectory.for_connection(connection).refresh_names()
    _insert_message(connection, raw_name="Georg")

    assert [r.name for r in _rows(_view(qtbot, connection))] == ["Georgia"]


def test_box_telefonbuch_name_used_for_voicemail(qtbot, connection):
    PhonebookRepository(connection).replace_entries(0, [("Boxname", "+491712345678")])
    _insert_message(connection, raw_name=None)

    assert [r.name for r in _rows(_view(qtbot, connection))] == ["Boxname"]


def test_new_voicemail_count_ignores_filters(qtbot, connection):
    _insert_message(connection, box_path="a", is_new=True)
    _insert_message(connection, box_path="b", is_new=False)
    view = _view(qtbot, connection)
    view.filter_bar.search_edit.setText("gibt es nicht")
    view.reload()

    assert view.new_voicemail_count == 1
    assert view._list.count() == 0
    assert view._pages.currentWidget() is view.empty_label


def test_count_changed_signal_emits_on_reload(qtbot, connection):
    view = _view(qtbot, connection)
    _insert_message(connection, is_new=True)

    with qtbot.waitSignal(view.new_voicemail_count_changed, timeout=1000) as blocker:
        view.reload()

    assert blocker.args == [1]


def test_filter_bar_has_no_kind_switch_or_grouping(qtbot, connection):
    view = _view(qtbot, connection)
    view.show()

    assert not view.filter_bar.kind_seg.isVisibleTo(view)
    assert not view.filter_bar.group_check.isVisibleTo(view)
    assert view.filter_bar.search_edit.isVisibleTo(view)


def test_search_filters_by_name_and_number(qtbot, connection):
    _insert_message(connection, box_path="a", caller_number="+491751111111", raw_name="Roh")
    _insert_message(connection, box_path="b", caller_number="+491752222222", raw_name=None)
    view = _view(qtbot, connection)

    view.filter_bar.search_edit.setText("roh")
    view.reload()
    assert [r.name for r in _rows(view)] == ["Roh"]

    view.filter_bar.search_edit.setText("2222222")
    view.reload()
    assert [r.name for r in _rows(view)] == ["+49 175 2222222"]


def test_only_unseen_and_date_filter(qtbot, connection):
    _insert_message(connection, box_path="a", is_new=False, message_date="2026-06-01T10:00:00")
    _insert_message(connection, box_path="b", is_new=True, message_date="2026-06-05T10:00:00")
    view = _view(qtbot, connection)

    view.filter_bar.set_state(only_unseen=True)
    view.reload()
    assert [r.unseen for r in _rows(view)] == [True]

    view.filter_bar.set_state(date_to=date(2026, 6, 2))
    view.reload()
    assert [r.unseen for r in _rows(view)] == [False]


def test_selecting_row_emits_message_and_survives_reload(qtbot, connection):
    _insert_message(connection, box_path="a")
    _insert_message(connection, box_path="b", message_date="2026-06-02T10:00:00")
    view = _view(qtbot, connection)

    with qtbot.waitSignal(view.message_selected, timeout=1000) as blocker:
        view._list.setCurrentRow(1)
    assert blocker.args[0].box_path == "a"

    view.reload()
    assert view.selected_message().box_path == "a"


def test_double_click_activates_message(qtbot, connection):
    _insert_message(connection)
    view = _view(qtbot, connection)

    with qtbot.waitSignal(view.message_activated, timeout=1000):
        view._on_item_double_clicked(view._list.item(0))


def test_dial_selected_emits_call_requested_for_selected_message(qtbot, connection):
    _insert_message(connection, caller_number="+491712345678")
    view = _view(qtbot, connection)
    view._list.setCurrentRow(0)

    with qtbot.waitSignal(view.call_requested, timeout=1000) as blocker:
        view.dial_selected()

    assert blocker.args == ["+491712345678"]


def test_dial_selected_does_nothing_without_selection(qtbot, connection):
    _insert_message(connection)
    view = _view(qtbot, connection)
    spy = []
    view.call_requested.connect(spy.append)

    view.dial_selected()

    assert spy == []


def test_view_has_no_search_to_focus_method(qtbot, connection):
    assert not hasattr(_view(qtbot, connection), "focus_search")


def test_reload_resolves_identities_in_constant_queries(qtbot, connection):
    view = _view(qtbot, connection)

    def count(n):
        for i in range(n):
            _insert_message(
                connection,
                box_path=f"p{n}-{i}",
                caller_number=f"+4917000000{i:02d}",
                message_date=f"2026-06-01T10:{i:02d}:00",
            )
        statements = []
        connection.set_trace_callback(statements.append)
        view.reload()
        connection.set_trace_callback(None)
        return len(statements)

    assert count(10) == count(2)


def test_item_payload_is_message_record(qtbot, connection):
    _insert_message(connection)
    view = _view(qtbot, connection)

    assert view._list.item(0).data(ITEM_ROLE).caller_number == "+491712345678"
