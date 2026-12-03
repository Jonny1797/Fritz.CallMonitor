from fritz_callhistory.db.repository import (
    CallRepository,
    ContactRepository,
    LocalPhonebookRepository,
    VoicemailRepository,
)
from datetime import date

from fritz_callhistory.sync.history import HistoryFilter, entries, people, person_header
from fritz_callhistory.sync.normalize import ANONYMOUS_NUMBER


def _call(connection, number, date, call_type=1):
    contact_id = ContactRepository(connection).upsert(
        number, is_anonymous=number == ANONYMOUS_NUMBER
    )
    CallRepository(connection).insert(
        contact_id=contact_id,
        call_type=call_type,
        caller_number=number,
        called_number=None,
        port=None,
        device=None,
        call_date=date,
        duration_seconds=10,
        raw_name=None,
    )


def _voicemail(connection, number, date):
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


def _contact(connection, name, *numbers):
    return LocalPhonebookRepository(connection).create(
        display_name=name, notes=None, numbers=[(n, n, "home", False) for n in numbers]
    )


def test_several_numbers_of_one_telefonbuch_contact_form_one_person(connection):
    contact_id = _contact(connection, "Anna", "+491761111111", "+49301234567")
    _call(connection, "+491761111111", "2026-06-01T10:00:00")
    _call(connection, "+49301234567", "2026-06-02T10:00:00", call_type=3)

    [person] = people(connection)

    assert person.key == f"c{contact_id}"
    assert person.label == "Anna"
    assert sorted(person.numbers) == ["+491761111111", "+49301234567"]
    assert person.last_activity == "2026-06-02T10:00:00"
    assert person.last_call_type == 3


def test_caller_not_in_telefonbuch_is_own_person(connection):
    _call(connection, "+49301234567", "2026-06-01T10:00:00")
    _call(connection, "+49309999999", "2026-06-02T10:00:00")

    keys = [p.key for p in people(connection)]

    assert keys == ["n+49309999999", "n+49301234567"]


def test_all_anonymous_callers_form_one_person(connection):
    _call(connection, ANONYMOUS_NUMBER, "2026-06-01T10:00:00")
    _voicemail(connection, None, "2026-06-03T10:00:00")
    _voicemail(connection, "", "2026-06-02T10:00:00")

    [person] = people(connection)

    assert person.label == "Anonym / unterdrückt"
    assert person.last_activity == "2026-06-03T10:00:00"


def test_ordering_by_last_activity_across_calls_and_voicemails(connection):
    _call(connection, "+49301111111", "2026-06-01T10:00:00")
    _call(connection, "+49302222222", "2026-06-03T10:00:00")
    _voicemail(connection, "+49301111111", "2026-06-05T10:00:00")

    persons = people(connection)

    assert [p.numbers for p in persons] == [["+49301111111"], ["+49302222222"]]
    assert persons[0].last_call_type is None  # letzte Aktivität ist ein Anrufbeantworter


def test_active_calls_are_not_activity(connection):
    _call(connection, "+49301111111", "2026-06-01T10:00:00", call_type=1)
    _call(connection, "+49301111111", "2026-06-09T10:00:00", call_type=9)

    [person] = people(connection)

    assert person.last_activity == "2026-06-01T10:00:00"


def test_entries_merge_calls_and_voicemails_of_all_numbers_in_time_order(connection):
    contact_id = _contact(connection, "Anna", "+491761111111", "+49301234567")
    _call(connection, "+491761111111", "2026-06-01T10:00:00")
    _voicemail(connection, "+49301234567", "2026-06-02T10:00:00")
    _call(connection, "+49301234567", "2026-06-03T10:00:00", call_type=2)
    _call(connection, "+49309999999", "2026-06-02T12:00:00")  # andere Person

    result = entries(connection, f"c{contact_id}")

    assert [e.date for e in result] == [
        "2026-06-01T10:00:00",
        "2026-06-02T10:00:00",
        "2026-06-03T10:00:00",
    ]
    assert [e.call_type for e in result] == [1, None, 2]
    assert result[1].voicemail is not None


def test_entries_never_contain_active_calls(connection):
    _call(connection, "+49301111111", "2026-06-01T10:00:00", call_type=9)
    _call(connection, "+49301111111", "2026-06-02T10:00:00", call_type=11)
    _call(connection, "+49301111111", "2026-06-03T10:00:00", call_type=10)

    assert [e.call_type for e in entries(connection, "n+49301111111")] == [10]
    assert [e.call_type for e in entries(connection)] == [10]


def test_person_header_of_contact_lists_default_number_first(connection):
    repo = LocalPhonebookRepository(connection)
    contact_id = repo.create(
        display_name="Anna",
        notes="Chefin",
        numbers=[
            ("+49301234567", "+49301234567", "home", False),
            ("+491761111111", "+491761111111", "mobile", True),
        ],
    )

    header = person_header(connection, f"c{contact_id}")

    assert header.label == "Anna"
    assert header.notes == "Chefin"
    assert header.numbers == [("+491761111111", "mobile"), ("+49301234567", "home")]


def test_person_header_of_anonymous_has_no_numbers(connection):
    header = person_header(connection, f"n{ANONYMOUS_NUMBER}")

    assert header.is_anonymous
    assert header.numbers == []


def test_search_matches_name_and_national_and_international_number(connection):
    _contact(connection, "Anna Beispiel", "+49171123456")
    _call(connection, "+49171123456", "2026-11-10T10:00:00")
    _call(connection, "+4930999", "2026-11-11T10:00:00")

    by_name = people(connection, HistoryFilter(search="anna"))
    by_national = people(connection, HistoryFilter(search="0171123"))
    by_international = people(connection, HistoryFilter(search="0049171"))

    assert [p.label for p in by_name] == ["Anna Beispiel"]
    assert [p.label for p in by_national] == ["Anna Beispiel"]
    assert [p.label for p in by_international] == ["Anna Beispiel"]


def test_date_range_includes_entries_on_start_and_end_day(connection):
    _call(connection, "+491", "2026-11-09T23:59:59")
    _call(connection, "+492", "2026-11-10T00:00:00")
    _call(connection, "+493", "2026-11-12T23:59:59")
    _call(connection, "+494", "2026-11-13T00:00:00")

    found = people(
        connection, HistoryFilter(date_from=date(2026, 11, 10), date_to=date(2026, 11, 12))
    )

    assert sorted(p.key for p in found) == ["n+492", "n+493"]


def test_person_drops_out_when_date_filter_excludes_all_entries(connection):
    _call(connection, "+491", "2026-10-01T10:00:00")
    _call(connection, "+492", "2026-11-10T10:00:00")

    found = people(connection, HistoryFilter(date_from=date(2026, 11, 1)))

    assert [p.key for p in found] == ["n+492"]


def test_missed_filter_excludes_rejected_calls(connection):
    _call(connection, "+491", "2026-11-10T10:00:00", call_type=2)  # Verpasst
    _call(connection, "+492", "2026-11-10T11:00:00", call_type=10)  # Abgelehnt
    _call(connection, "+493", "2026-11-10T12:00:00", call_type=1)  # Eingehend

    found = people(connection, HistoryFilter(kind="missed"))

    assert [p.key for p in found] == ["n+491"]


def test_voicemail_filter_keeps_only_voicemails(connection):
    _call(connection, "+491", "2026-11-10T10:00:00")
    _voicemail(connection, "+492", "2026-11-10T11:00:00")

    found = entries(connection, filter=HistoryFilter(kind="voicemail"))

    assert [e.number for e in found] == ["+492"]


def test_entries_respect_date_range_and_search_without_person_key(connection):
    _call(connection, "+49171111", "2026-11-09T10:00:00")
    _call(connection, "+49171111", "2026-11-10T10:00:00")
    _call(connection, "+4930222", "2026-11-10T11:00:00")

    found = entries(connection, filter=HistoryFilter(search="0171", date_from=date(2026, 11, 10)))

    assert [(e.number, e.date) for e in found] == [("+49171111", "2026-11-10T10:00:00")]


# --- Unseen (pro Person "gesehen bis", global, Anrufbeantworter is_new) ---

from fritz_callhistory.db.repository import SyncStateRepository  # noqa: E402
from fritz_callhistory.sync.history import mark_person_seen, unseen_totals  # noqa: E402


def _set_global_seen(connection, value):
    SyncStateRepository(connection).set("missed_calls_last_seen_at", value)


def test_missed_call_is_unseen_only_after_global_timestamp(connection):
    _set_global_seen(connection, "2026-06-02T00:00:00")
    _call(connection, "+49301234567", "2026-06-01T10:00:00", call_type=2)
    _call(connection, "+49301234567", "2026-06-03T10:00:00", call_type=2)

    [person] = people(connection)
    flags = [e.unseen for e in entries(connection)]

    assert person.unseen_count == 1
    assert flags == [False, True]


def test_person_timestamp_hides_older_missed_calls_of_that_person_only(connection):
    _set_global_seen(connection, "2026-06-01T00:00:00")
    _call(connection, "+49301234567", "2026-06-02T10:00:00", call_type=2)
    _call(connection, "+49891111111", "2026-06-02T10:00:00", call_type=2)

    mark_person_seen(connection, "n+49301234567", "2026-06-02T12:00:00")

    unseen = {p.key: p.unseen_count for p in people(connection)}
    assert unseen == {"n+49301234567": 0, "n+49891111111": 1}


def test_only_missed_is_unseen_not_rejected_incoming_outgoing(connection):
    _set_global_seen(connection, "2026-06-01T00:00:00")
    for call_type in (1, 3, 10):
        _call(connection, "+49301234567", f"2026-06-02T1{call_type % 10}:00:00", call_type)

    [person] = people(connection)

    assert person.unseen_count == 0
    assert not any(e.unseen for e in entries(connection))


def test_voicemail_is_unseen_while_is_new(connection):
    _set_global_seen(connection, "2026-06-10T00:00:00")  # global zählt für AB nicht
    _voicemail(connection, "+49301234567", "2026-06-01T10:00:00")
    mark_person_seen(connection, "n+49301234567", "2026-06-20T00:00:00")

    [person] = people(connection)
    assert person.unseen_count == 1

    connection.execute("UPDATE voicemail_messages SET is_new = 0")
    [person] = people(connection)
    assert person.unseen_count == 0


def test_kind_new_lists_only_unseen_people_and_entries(connection):
    _set_global_seen(connection, "2026-06-01T00:00:00")
    _call(connection, "+49301234567", "2026-06-02T10:00:00", call_type=2)
    _call(connection, "+49301234567", "2026-06-03T10:00:00", call_type=1)
    _call(connection, "+49891111111", "2026-06-02T10:00:00", call_type=1)

    flt = HistoryFilter(kind="new")

    assert [p.key for p in people(connection, flt)] == ["n+49301234567"]
    assert [e.date for e in entries(connection, filter=flt)] == ["2026-06-02T10:00:00"]


def test_unseen_totals_count_missed_calls_and_new_voicemails(connection):
    _set_global_seen(connection, "2026-06-01T00:00:00")
    _call(connection, "+49301234567", "2026-06-02T10:00:00", call_type=2)
    _call(connection, "+49891111111", "2026-06-02T11:00:00", call_type=2)
    _voicemail(connection, "+49891111111", "2026-06-02T12:00:00")
    mark_person_seen(connection, "n+49891111111", "2026-06-02T11:30:00")

    assert unseen_totals(connection) == (1, 1)


def test_person_counts_entries_per_call_type_with_voicemails_as_none(connection):
    _call(connection, "+49301234567", "2026-06-01T10:00:00", call_type=1)
    _call(connection, "+49301234567", "2026-06-02T10:00:00", call_type=1)
    _call(connection, "+49301234567", "2026-06-03T10:00:00", call_type=3)
    _voicemail(connection, "+49301234567", "2026-06-04T10:00:00")

    [person] = people(connection)

    assert person.entry_count == 4
    assert person.type_counts == {1: 2, 3: 1, None: 1}


def test_in_and_out_kinds_keep_only_matching_calls(connection):
    _call(connection, "+49301234567", "2026-06-01T10:00:00", call_type=1)
    _call(connection, "+49891111111", "2026-06-01T10:00:00", call_type=3)
    _voicemail(connection, "+49221111111", "2026-06-01T10:00:00")

    assert [p.key for p in people(connection, HistoryFilter(kind="in"))] == ["n+49301234567"]
    assert [p.key for p in people(connection, HistoryFilter(kind="out"))] == ["n+49891111111"]


def test_only_unseen_combines_with_kind(connection):
    _set_global_seen(connection, "2026-06-01T00:00:00")
    _call(connection, "+49301234567", "2026-06-02T10:00:00", call_type=2)
    _call(connection, "+49301234567", "2026-06-03T10:00:00", call_type=1)
    _call(connection, "+49891111111", "2026-06-02T10:00:00", call_type=1)

    flt = HistoryFilter(kind="missed", only_unseen=True)

    [person] = people(connection, flt)
    assert person.key == "n+49301234567"
    assert person.entry_count == 1
    assert HistoryFilter(only_unseen=True).is_active
    assert [p.key for p in people(connection, HistoryFilter(kind="in", only_unseen=True))] == []
