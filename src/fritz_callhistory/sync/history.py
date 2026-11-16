"""Verlaufs-Abfragen: Personen und ihre Aktivität (Anrufe und Anrufbeantworter).

Rein (kein Qt). Identität kommt ausschliesslich aus dem Caller directory; eine
Person ist ein Telefonbuch-Kontakt mit allen seinen Nummern, sonst ein einzelner
Caller; alle anonymen Caller zusammen sind eine Person.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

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


def person_key(identity: CallerIdentity) -> str:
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
        person = persons.get(person_key(identity))
        if person is None:
            person = persons[person_key(identity)] = PersonSummary(
                key=person_key(identity), label=identity.label()
            )
        if identity.number not in person.numbers:
            person.numbers.append(identity.number)
        if row["date"] > person.last_activity:
            person.last_activity = row["date"]
            person.last_call_type = row["call_type"]
    return sorted(persons.values(), key=lambda p: p.last_activity, reverse=True)
