"""Verlaufs-Abfragen: Personen und ihre Aktivität (Anrufe und Anrufbeantworter).

Rein (kein Qt). Identität kommt ausschliesslich aus dem Caller directory; eine
Person ist ein Telefonbuch-Kontakt mit allen seinen Nummern, sonst ein einzelner
Caller; alle anonymen Caller zusammen sind eine Person.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from fritz_callhistory.db.repository import (
    LocalPhonebookRepository,
    VoicemailMessageRecord,
    VoicemailRepository,
)
from fritz_callhistory.fritz.call_types import CallType
from fritz_callhistory.sync.caller_directory import CallerDirectory, CallerIdentity


@dataclass
class PersonSummary:
    # "c<Telefonbuch-Kontakt-ID>" oder "n<normalisierte Nummer>" (anonym: "nanonymous")
    key: str
    label: str
    numbers: list[str] = field(default_factory=list)
    last_activity: str = ""
    # Anruftyp der letzten Aktivität; None, wenn es ein Anrufbeantworter war.
    last_call_type: int | None = None


def person_key_of(identity: CallerIdentity) -> str:
    if identity.telefonbuch_contact_id is not None:
        return f"c{identity.telefonbuch_contact_id}"
    return f"n{identity.number}"


def people(connection: sqlite3.Connection) -> list[PersonSummary]:
    """Alle Personen mit Aktivität, nach letzter Aktivität absteigend."""
    rows = connection.execute(
        """
        SELECT contacts.primary_number AS number, calls.call_date AS date,
               calls.call_type AS call_type
        FROM calls JOIN contacts ON contacts.id = calls.contact_id
        WHERE calls.call_type NOT IN (?, ?)
        UNION ALL
        SELECT caller_number, message_date, NULL FROM voicemail_messages
        """,
        (CallType.ACTIVE_INCOMING, CallType.ACTIVE_OUTGOING),
    ).fetchall()
    directory = CallerDirectory.for_connection(connection)
    identities = directory.identify_many(list({row["number"] for row in rows}))

    persons: dict[str, PersonSummary] = {}
    for row in rows:
        identity = identities[row["number"]]
        person = persons.get(person_key_of(identity))
        if person is None:
            person = persons[person_key_of(identity)] = PersonSummary(
                key=person_key_of(identity), label=identity.label()
            )
        if identity.number not in person.numbers:
            person.numbers.append(identity.number)
        if row["date"] > person.last_activity:
            person.last_activity = row["date"]
            person.last_call_type = row["call_type"]
    return sorted(persons.values(), key=lambda p: p.last_activity, reverse=True)


@dataclass
class HistoryEntry:
    """Ein gespeicherter Eintrag im Verlauf: Anruf oder Anrufbeantworter-Nachricht."""

    person_key: str
    date: str
    number: str
    # Box-Anruftyp; None bei einer Anrufbeantworter-Nachricht.
    call_type: int | None = None
    duration_seconds: int | None = None
    device: str | None = None
    voicemail: VoicemailMessageRecord | None = None


def entries(connection: sqlite3.Connection, person_key: str | None = None) -> list[HistoryEntry]:
    """Anrufe und Anrufbeantworter-Nachrichten (aller Nummern der Person) nach Zeit aufsteigend.

    Ohne person_key alle Personen. ACTIVE_INCOMING/ACTIVE_OUTGOING erscheinen nie."""
    call_rows = connection.execute(
        """
        SELECT contacts.primary_number AS number, calls.call_date AS date,
               calls.call_type AS call_type, calls.duration_seconds AS duration,
               calls.device AS device
        FROM calls JOIN contacts ON contacts.id = calls.contact_id
        WHERE calls.call_type NOT IN (?, ?)
        """,
        (CallType.ACTIVE_INCOMING, CallType.ACTIVE_OUTGOING),
    ).fetchall()
    messages = VoicemailRepository(connection).list_messages()
    directory = CallerDirectory.for_connection(connection)
    raw_numbers = list({r["number"] for r in call_rows} | {m.caller_number for m in messages})
    identities = directory.identify_many(raw_numbers)

    result: list[HistoryEntry] = []
    for row in call_rows:
        identity = identities[row["number"]]
        result.append(
            HistoryEntry(
                person_key=person_key_of(identity),
                date=row["date"],
                number=identity.number,
                call_type=row["call_type"],
                duration_seconds=row["duration"],
                device=row["device"],
            )
        )
    for message in messages:
        identity = identities[message.caller_number]
        result.append(
            HistoryEntry(
                person_key=person_key_of(identity),
                date=message.message_date,
                number=identity.number,
                duration_seconds=message.duration_seconds,
                voicemail=message,
            )
        )
    if person_key is not None:
        result = [e for e in result if e.person_key == person_key]
    result.sort(key=lambda e: e.date)
    return result


@dataclass
class PersonHeader:
    key: str
    label: str
    notes: str | None = None
    is_anonymous: bool = False
    # (Nummer, Nummerntyp des Telefonbuch-Kontakts oder None); Default number zuerst
    numbers: list[tuple[str, str | None]] = field(default_factory=list)


def person_header(connection: sqlite3.Connection, key: str) -> PersonHeader:
    """Kopfdaten einer Person für die Verlaufsansicht (Schlüssel wie in PersonSummary)."""
    if key.startswith("c") and key[1:].isdigit():
        contact = LocalPhonebookRepository(connection).get(int(key[1:]))
        if contact is not None:
            ordered = sorted(contact.numbers, key=lambda n: not n.is_default)
            return PersonHeader(
                key=key,
                label=contact.display_name,
                notes=contact.notes,
                numbers=[(n.number_normalized, n.number_type) for n in ordered],
            )
    identity = CallerDirectory.for_connection(connection).identify(key[1:])
    return PersonHeader(
        key=key,
        label=identity.label(),
        notes=identity.notes,
        is_anonymous=identity.is_anonymous,
        numbers=[] if identity.is_anonymous else [(identity.number, None)],
    )
