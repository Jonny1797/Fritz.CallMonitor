from datetime import date, datetime

from PySide6.QtCore import QDate

from fritz_callhistory.db.repository import (
    CallRepository,
    ContactRepository,
    LocalPhonebookRepository,
    SyncStateRepository,
)
from fritz_callhistory.gui.all_calls_view import AllCallsView
from fritz_callhistory.sync.history import GLOBAL_SEEN_KEY
from fritz_callhistory.gui.call_list import ITEM_ROLE, ROW_ROLE
from fritz_callhistory.gui.live_calls import LiveCall, LiveCallState
from tests.conftest import has_window_focus


def _insert_call(calls, *, contact_id, call_date, call_type=1, number="+491234567", duration=30):
    calls.insert(
        contact_id=contact_id,
        call_type=call_type,
        caller_number=number,
        called_number=None,
        port="1",
        device="Fritz!Fon",
        call_date=call_date,
        duration_seconds=duration,
        raw_name=None,
    )


def _fixed_today():
    return date(2026, 6, 15)


def _fixed_now():
    return datetime(2026, 6, 15, 12, 0, 0)


def _view(qtbot, connection, **kwargs):
    kwargs.setdefault("today_provider", _fixed_today)
    kwargs.setdefault("now_provider", _fixed_now)
    view = AllCallsView(connection, **kwargs)
    qtbot.addWidget(view)
    return view


def _items(view):
    return [view._list.item(i) for i in range(view._list.count())]


def _rows(view):
    return [item.data(ROW_ROLE) for item in _items(view)]


def _calls(view):
    return [item.data(ITEM_ROLE) for item in _items(view)]


def _seed(connection, *specs):
    """specs: (Nummer, call_date, call_type)"""
    contacts = ContactRepository(connection)
    calls = CallRepository(connection)
    for number, call_date, call_type in specs:
        _insert_call(
            calls,
            contact_id=contacts.upsert(number),
            call_date=call_date,
            call_type=call_type,
            number=number,
        )


def _phonebook(connection, name, number, number_type="mobile"):
    ContactRepository(connection).upsert(number)
    LocalPhonebookRepository(connection).create(
        display_name=name, notes=None, numbers=[(number, number, number_type, True)]
    )
    from fritz_callhistory.sync.caller_directory import CallerDirectory

    CallerDirectory.for_connection(connection).refresh_names()


# --- Zeilen -------------------------------------------------------------------------


def test_lists_calls_across_contacts_newest_first(qtbot, connection):
    _seed(
        connection,
        ("+491111", "2026-06-01T10:00:00", 1),
        ("+492222", "2026-06-02T10:00:00", 1),
    )

    view = _view(qtbot, connection)

    assert [c.call_date for c in _calls(view)] == ["2026-06-02T10:00:00", "2026-06-01T10:00:00"]


def test_phonebook_contact_row_shows_name_number_and_number_type(qtbot, connection):
    _phonebook(connection, "Erika Muster", "+49176555", "mobile")
    _seed(connection, ("+49176555", "2026-06-14T21:13:00", 1))

    [row] = _rows(_view(qtbot, connection))

    assert row.name == "Erika Muster"
    assert row.number
    assert row.sub == "Mobil"
    assert row.kind == "in"
    assert row.when == "Gestern 21:13"
    assert row.duration == "0:30"


def test_unknown_number_row_says_not_in_phonebook(qtbot, connection):
    _seed(connection, ("+49301234567", "2026-06-15T21:13:00", 2))

    [row] = _rows(_view(qtbot, connection))

    assert row.name.replace(" ", "").endswith("301234567")
    assert row.number == ""
    assert row.sub == "Verpasst · nicht im Telefonbuch"
    assert row.kind == "missed"
    assert row.when == "21:13"


def test_anonymous_row_shows_only_the_call_type(qtbot, connection):
    contact_id = ContactRepository(connection).upsert("anonymous", is_anonymous=True)
    _insert_call(CallRepository(connection), contact_id=contact_id, call_date="2026-06-15T09:00:00")

    [row] = _rows(_view(qtbot, connection))

    assert row.name == "Anonym / unterdrückt"
    assert row.sub == "Eingehend"


def test_older_calls_show_date_and_missing_duration_a_dash(qtbot, connection):
    contact_id = ContactRepository(connection).upsert("+491234567")
    _insert_call(
        CallRepository(connection),
        contact_id=contact_id,
        call_date="2026-06-01T23:27:00",
        call_type=2,
        duration=0,
    )

    [row] = _rows(_view(qtbot, connection))

    assert row.when == "01.06. 23:27"
    assert row.duration == "—"


# --- Filter -------------------------------------------------------------------------


def test_date_fields_narrow_the_list_and_can_be_emptied(qtbot, connection):
    _seed(
        connection,
        ("+491111", "2026-06-01T10:00:00", 1),
        ("+492222", "2026-06-10T10:00:00", 1),
        ("+493333", "2026-06-12T10:00:00", 1),
    )
    view = _view(qtbot, connection)
    bar = view.filter_bar

    bar.from_edit.setDate(QDate(2026, 6, 5))
    assert len(_calls(view)) == 2
    bar.to_edit.setDate(QDate(2026, 6, 10))
    assert [c.call_date for c in _calls(view)] == ["2026-06-10T10:00:00"]

    bar.set_state(search="")
    view.reload()
    assert len(_calls(view)) == 3


def test_kind_switch_filters_by_call_type(qtbot, connection):
    _seed(
        connection,
        ("+491111", "2026-06-01T10:00:00", 1),
        ("+492222", "2026-06-02T10:00:00", 3),
        ("+493333", "2026-06-03T10:00:00", 2),
        ("+494444", "2026-06-04T10:00:00", 10),
    )
    view = _view(qtbot, connection)

    view.filter_bar.kind_seg.set_value("in")
    assert [r.kind for r in _rows(view)] == ["in"]
    view.filter_bar.kind_seg.set_value("out")
    assert [r.kind for r in _rows(view)] == ["out"]
    view.filter_bar.kind_seg.set_value("missed")
    assert [r.kind for r in _rows(view)] == ["missed"]
    view.filter_bar.kind_seg.set_value("all")
    assert len(_rows(view)) == 4


def test_only_unseen_shows_just_unseen_missed_calls(qtbot, connection):
    SyncStateRepository(connection).set(GLOBAL_SEEN_KEY, "2026-06-10T00:00:00")
    _seed(
        connection,
        ("+491111", "2026-06-05T10:00:00", 2),  # alt
        ("+492222", "2026-06-12T10:00:00", 1),  # neu, nicht verpasst
        ("+493333", "2026-06-13T10:00:00", 2),  # neu verpasst
    )
    view = _view(qtbot, connection)
    assert len(_calls(view)) == 3

    view.filter_bar.unseen_check.setChecked(True)

    assert [c.call_date for c in _calls(view)] == ["2026-06-13T10:00:00"]
    assert _rows(view)[0].unseen


def test_empty_result_shows_empty_state_text(qtbot, connection):
    view = _view(qtbot, connection)

    assert view.empty_label.text() == "Keine Einträge für diese Suche oder diesen Zeitraum."
    assert view._pages.currentWidget() is view.empty_label

    _seed(connection, ("+491111", "2026-06-01T10:00:00", 1))
    view.reload()

    assert view._pages.currentWidget() is view._list


def test_search_filters_by_display_name_and_number_fragment(qtbot, connection):
    _phonebook(connection, "Erika Muster", "+49176555")
    _seed(
        connection,
        ("+49176555", "2026-06-01T10:00:00", 1),
        ("+49301234", "2026-06-02T10:00:00", 1),
    )
    view = _view(qtbot, connection)

    for query, expected in (("erika", 1), ("0301234", 1), ("kein-treffer", 0), ("", 2)):
        view.set_search_text(query)  # ohne textChanged: sonst feuert der Debounce nach dem Test
        view.reload()
        assert len(_calls(view)) == expected, query


def test_typing_in_search_filters_after_debounce(qtbot, connection):
    _seed(connection, ("+491111", "2026-06-01T10:00:00", 1))
    view = _view(qtbot, connection)

    view.filter_bar.search_edit.setText("kein-treffer")
    qtbot.waitUntil(lambda: len(_calls(view)) == 0, timeout=2000)


def test_filter_state_round_trip(qtbot, connection):
    _seed(connection, ("+491111", "2026-06-01T10:00:00", 1))
    view = _view(qtbot, connection)

    view.set_filter_state(
        {
            "search": "xyz",
            "date_from": date(2026, 6, 1),
            "date_to": date(2026, 6, 30),
            "kind": "out",
            "only_unseen": True,
        }
    )

    state = view.filter_state()
    assert state["search"] == "xyz"
    assert state["date_from"] == date(2026, 6, 1)
    assert state["date_to"] == date(2026, 6, 30)
    assert state["kind"] == "out"
    assert state["only_unseen"] is True


def test_people_style_new_kind_maps_to_only_unseen(qtbot, connection):
    view = _view(qtbot, connection)

    view.set_filter_state({"kind": "new"})

    assert view.filter_bar.only_unseen()
    assert view.filter_bar.kind() == "all"
    assert view.filter_state()["kind"] == "new"


# --- Auswahl ------------------------------------------------------------------------


def test_selecting_a_row_emits_call_selected(qtbot, connection):
    _seed(connection, ("+491234567", "2026-06-01T10:00:00", 1))
    view = _view(qtbot, connection)

    with qtbot.waitSignal(view.call_selected, timeout=1000) as blocker:
        view._list.setCurrentRow(0)

    assert blocker.args[0].caller_number == "+491234567"


def test_selection_survives_a_reload(qtbot, connection):
    _seed(
        connection,
        ("+491111", "2026-06-01T10:00:00", 1),
        ("+492222", "2026-06-02T10:00:00", 1),
    )
    view = _view(qtbot, connection)
    view._list.setCurrentRow(1)
    selected = view._list.currentItem().data(ITEM_ROLE).id

    view.reload()

    assert view._list.currentItem().data(ITEM_ROLE).id == selected


def test_double_clicking_a_row_emits_person_selected(qtbot, connection):
    contact_id = ContactRepository(connection).upsert("+491234567")
    _insert_call(CallRepository(connection), contact_id=contact_id, call_date="2026-06-01T10:00:00")
    view = _view(qtbot, connection)

    with qtbot.waitSignal(view.person_selected, timeout=1000) as blocker:
        view._list.itemDoubleClicked.emit(view._list.item(0))

    assert blocker.args == ["n+491234567"]


def test_single_click_does_not_navigate(qtbot, connection):
    _seed(connection, ("+491234567", "2026-06-01T10:00:00", 1))
    view = _view(qtbot, connection)
    spy = []
    view.person_selected.connect(spy.append)

    view._list.itemClicked.emit(view._list.item(0))

    assert spy == []


def test_dial_selected_emits_call_requested_for_selected_row(qtbot, connection):
    _seed(connection, ("+491234567", "2026-06-01T10:00:00", 1))
    view = _view(qtbot, connection)
    view._list.setCurrentRow(0)

    with qtbot.waitSignal(view.call_requested, timeout=1000) as blocker:
        view.dial_selected()

    assert blocker.args == ["+491234567"]


def test_dial_selected_does_nothing_without_selection(qtbot, connection):
    _seed(connection, ("+491234567", "2026-06-01T10:00:00", 1))
    view = _view(qtbot, connection)
    spy = []
    view.call_requested.connect(spy.append)

    view.dial_selected()

    assert spy == []


def test_dial_selected_does_nothing_for_anonymous_contact_and_live_call(qtbot, connection):
    contact_id = ContactRepository(connection).upsert("anonymous", is_anonymous=True)
    _insert_call(CallRepository(connection), contact_id=contact_id, call_date="2026-06-01T10:00:00")
    view = _view(qtbot, connection)
    spy = []
    view.call_requested.connect(spy.append)

    view._list.setCurrentRow(0)
    view.dial_selected()
    view.on_live_ring("1", "030 1234567", "069987654")
    view._list.setCurrentRow(0)
    view.dial_selected()

    assert spy == []


def test_focus_search_focuses_search_edit(qtbot, connection):
    view = _view(qtbot, connection)
    view.filter_bar.show()

    view.focus_search()

    assert has_window_focus(view.filter_bar.search_edit)


# --- Gesehen ------------------------------------------------------------------------


def test_last_seen_at_is_lazily_initialized_on_first_use(qtbot, connection):
    view = _view(qtbot, connection)

    stored = SyncStateRepository(connection).get(GLOBAL_SEEN_KEY)
    assert stored == _fixed_now().isoformat()
    assert view._last_seen_at == stored


def test_last_seen_at_is_not_overwritten_if_already_set(qtbot, connection):
    SyncStateRepository(connection).set(GLOBAL_SEEN_KEY, "2020-01-01T00:00:00")

    view = _view(qtbot, connection)

    assert view._last_seen_at == "2020-01-01T00:00:00"


def test_existing_missed_calls_are_not_unseen_on_first_ever_start(qtbot, connection):
    _seed(connection, ("+491234567", "2020-01-01T10:00:00", 2))

    view = _view(qtbot, connection)

    assert not _rows(view)[0].unseen
    assert not view.filter_bar.mark_seen_button.isVisibleTo(view.filter_bar)


def test_mark_seen_button_only_shows_while_unseen_calls_exist(qtbot, connection):
    SyncStateRepository(connection).set(GLOBAL_SEEN_KEY, "2026-06-01T00:00:00")
    _seed(connection, ("+491234567", "2026-06-05T10:00:00", 2))
    view = _view(qtbot, connection)
    button = view.filter_bar.mark_seen_button
    assert button.isVisibleTo(view.filter_bar)

    button.click()

    assert not button.isVisibleTo(view.filter_bar)


def test_mark_seen_persists_clears_highlight_and_emits_count(qtbot, connection):
    SyncStateRepository(connection).set(GLOBAL_SEEN_KEY, "2026-06-01T00:00:00")
    _seed(connection, ("+491234567", "2026-06-05T10:00:00", 2))
    view = _view(qtbot, connection)
    assert _rows(view)[0].unseen
    assert view.new_missed_calls_count == 1

    with qtbot.waitSignal(view.new_missed_calls_changed, timeout=1000) as blocker:
        view.filter_bar.mark_seen_button.click()

    assert blocker.args == [0]
    assert SyncStateRepository(connection).get(GLOBAL_SEEN_KEY) == _fixed_now().isoformat()
    assert not _rows(view)[0].unseen


def test_new_missed_count_is_independent_of_search(qtbot, connection):
    SyncStateRepository(connection).set(GLOBAL_SEEN_KEY, "2026-06-01T00:00:00")
    _seed(
        connection,
        ("+491111", "2026-06-05T10:00:00", 2),
        ("+492222", "2026-06-06T10:00:00", 2),
    )
    view = _view(qtbot, connection)
    assert view.new_missed_calls_count == 2

    view.set_search_text("0491111")
    view.reload()

    assert view.new_missed_calls_count == 2


# --- Live-Anrufe --------------------------------------------------------------------


def test_live_ring_shows_ringing_row_at_top(qtbot, connection):
    _seed(connection, ("+491111", "2026-06-01T10:00:00", 1))
    view = _view(qtbot, connection)

    view.on_live_ring("1", "030 1234567", "069987654")

    live = _calls(view)[0]
    assert isinstance(live, LiveCall)
    assert live.state is LiveCallState.RINGING
    row = _rows(view)[0]
    assert row.kind == "in"
    assert row.sub == "Klingelt … · nicht im Telefonbuch"
    assert row.duration == "—"
    assert len(_rows(view)) == 2


def test_live_connected_updates_row(qtbot, connection):
    view = _view(qtbot, connection)
    view.on_live_ring("1", "030 1234567", "069987654")

    view.on_live_connected("1")

    assert _calls(view)[0].state is LiveCallState.CONNECTED
    assert _rows(view)[0].sub.startswith("Verbunden")


def test_live_row_of_phonebook_contact_shows_name_and_number(qtbot, connection):
    _phonebook(connection, "Max Mustermann", "+49301234567", "home")
    view = _view(qtbot, connection)

    view.on_live_ring("1", "030 1234567", "069987654")

    row = _rows(view)[0]
    assert row.name == "Max Mustermann"
    assert row.number
    assert row.sub == "Klingelt …"


def test_unknown_connection_ids_are_ignored(qtbot, connection):
    view = _view(qtbot, connection)
    spy = []
    view.live_call_ended.connect(lambda: spy.append(1))

    view.on_live_connected("nope")
    view.on_live_disconnected("nope")

    assert _rows(view) == []
    assert spy == []


def _view_with_clock(qtbot, connection):
    clock = [datetime(2026, 6, 15, 12, 0, 0)]
    view = _view(qtbot, connection, now_provider=lambda: clock[0])
    clock[0] = datetime(2026, 6, 15, 12, 5, 0)  # Anruf beginnt nach "zuletzt gesehen"
    return view


def test_ended_unanswered_live_call_is_shown_missed_and_unseen(qtbot, connection):
    view = _view_with_clock(qtbot, connection)
    badge = []
    view.new_missed_calls_changed.connect(badge.append)
    view.on_live_ring("1", "030 1234567", "069987654")

    with qtbot.waitSignal(view.live_call_ended, timeout=1000):
        view.on_live_disconnected("1")

    [row] = _rows(view)
    assert row.kind == "missed"
    assert row.unseen
    assert all(count == 0 for count in badge)  # Badge zählt erst den echten Eintrag
    assert view.new_missed_calls_count == 0


def test_ended_answered_live_call_is_shown_incoming_and_seen(qtbot, connection):
    view = _view_with_clock(qtbot, connection)
    view.on_live_ring("1", "030 1234567", "069987654")
    view.on_live_connected("1")

    view.on_live_disconnected("1")

    [row] = _rows(view)
    assert row.kind == "in"
    assert not row.unseen


def test_only_unseen_includes_ended_missed_live_call_but_not_running_ones(qtbot, connection):
    view = _view_with_clock(qtbot, connection)
    view.on_live_ring("1", "030 1234567", "069987654")
    view.on_live_ring("2", "030 7654321", "069987654")
    view.on_live_disconnected("1")

    view.filter_bar.unseen_check.setChecked(True)

    assert [c.caller_number for c in _calls(view)] == ["030 1234567"]


def test_kind_switch_applies_to_live_calls(qtbot, connection):
    view = _view(qtbot, connection)
    view.on_live_ring("1", "030 1234567", "069987654")  # läuft: eingehend

    view.filter_bar.kind_seg.set_value("missed")
    assert _rows(view) == []
    view.filter_bar.kind_seg.set_value("in")
    assert len(_rows(view)) == 1


def test_clear_ended_and_clear_all_live_calls(qtbot, connection):
    view = _view(qtbot, connection)
    view.on_live_ring("1", "030 1234567", "069987654")
    view.on_live_ring("2", "030 7654321", "069987654")
    view.on_live_disconnected("1")
    assert len(_rows(view)) == 2

    view.clear_ended_live_calls()
    view.reload()
    assert [c.caller_number for c in _calls(view)] == ["030 7654321"]

    view.clear_live_calls()
    assert _rows(view) == []


def test_live_call_search_matches_same_queries_as_stored_call(qtbot, connection):
    _phonebook(connection, "Erika Muster", "+49176555")
    _seed(connection, ("+49176555", "2026-06-15T09:00:00", 1))
    view = _view(qtbot, connection)
    view.on_live_ring("1", "+49176555", "069987654")

    for query in ("0176", "176", "+49176", "erika", "ERIKA MUSTER"):
        view.set_search_text(query)
        view.reload()
        assert any(isinstance(c, LiveCall) for c in _calls(view)), query
        assert len(_calls(view)) == 2, query

    view.set_search_text("999")
    view.reload()
    assert _calls(view) == []


def test_live_ring_creates_one_caller_only(qtbot, connection):
    view = _view(qtbot, connection)

    view.on_live_ring("1", "0176 999", "069987654")
    view.on_live_ring("2", "0176 999", "069987654")

    assert len(ContactRepository(connection).search("")) == 1


def test_anonymous_live_ring_shows_anonymous_row_and_opens_anonymous_history(qtbot, connection):
    view = _view(qtbot, connection)

    view.on_live_ring("1", "", "069987654")

    row = _rows(view)[0]
    assert row.name == "Anonym / unterdrückt"
    assert row.sub == "Klingelt …"
    [anonymous] = ContactRepository(connection).search("")
    assert anonymous.is_anonymous
    with qtbot.waitSignal(view.person_selected, timeout=1000) as blocker:
        view._list.itemDoubleClicked.emit(view._list.item(0))
    assert blocker.args == ["nanonymous"]


# --- Wiederhergestellt aus #56 (beim Umbau auf Zeilen entfallen) --------------------


def test_search_combines_with_date_range(qtbot, connection):
    _seed(
        connection,
        ("+491111", "2026-06-01T10:00:00", 1),
        ("+491111", "2026-06-12T10:00:00", 1),
        ("+492222", "2026-06-12T11:00:00", 1),
    )
    view = _view(qtbot, connection)

    view.filter_bar.from_edit.setDate(QDate(2026, 6, 10))
    assert len(_calls(view)) == 2
    view.set_search_text("1111")
    view.reload()

    assert [c.call_date for c in _calls(view)] == ["2026-06-12T10:00:00"]


def test_live_call_groups_under_existing_contact(qtbot, connection):
    _phonebook(connection, "Erika Muster", "+49176555")
    _seed(connection, ("+49176555", "2026-06-15T09:00:00", 1))
    view = _view(qtbot, connection)

    view.on_live_ring("1", "+49176555", "069987654")

    assert len(ContactRepository(connection).search("")) == 1
    live_item = next(i for i in _items(view) if isinstance(i.data(ITEM_ROLE), LiveCall))
    with qtbot.waitSignal(view.person_selected, timeout=1000) as blocker:
        view._list.itemDoubleClicked.emit(live_item)
    stored_item = next(i for i in _items(view) if not isinstance(i.data(ITEM_ROLE), LiveCall))
    with qtbot.waitSignal(view.person_selected, timeout=1000) as stored:
        view._list.itemDoubleClicked.emit(stored_item)
    assert blocker.args == stored.args
    assert blocker.args[0].startswith("c")


def test_live_call_hidden_by_date_range_in_the_past(qtbot, connection):
    view = _view(qtbot, connection)
    view.on_live_ring("1", "+49176555", "069987654")
    assert len(_calls(view)) == 1

    view.filter_bar.to_edit.setDate(QDate(2026, 6, 1))

    assert _calls(view) == []


def test_live_call_and_search_with_date_range_combined(qtbot, connection):
    _phonebook(connection, "Erika Muster", "+49176555")
    view = _view(qtbot, connection)
    view.on_live_ring("1", "+49176555", "069987654")

    view.filter_bar.from_edit.setDate(QDate(2026, 6, 15))
    view.set_search_text("erika")
    view.reload()
    assert len(_calls(view)) == 1

    view.set_search_text("nobody")
    view.reload()
    assert _calls(view) == []
