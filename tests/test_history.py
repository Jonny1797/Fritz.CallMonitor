from fritz_callhistory.db.repository import (
    CallRepository,
    ContactRepository,
    LocalPhonebookRepository,
    VoicemailRepository,
)
from fritz_callhistory.sync.history import people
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
