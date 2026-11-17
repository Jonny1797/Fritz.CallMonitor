"""Verlaufs-Abfragen: Personen und ihre Aktivität (Anrufe und Anrufbeantworter).

Rein (kein Qt). Identität kommt ausschliesslich aus dem Caller directory; eine
Person ist ein Telefonbuch-Kontakt mit allen seinen Nummern, sonst ein einzelner
Caller; alle anonymen Caller zusammen sind eine Person.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime

from fritz_callhistory.db.repository import (
    LocalPhonebookRepository,
    PersonSeenRepository,
    SyncStateRepository,
    VoicemailMessageRecord,
    VoicemailRepository,
)
from fritz_callhistory.fritz.call_types import CallType, is_missed
from fritz_callhistory.sync.caller_directory import CallerDirectory, CallerIdentity


GLOBAL_SEEN_KEY = "missed_calls_last_seen_at"


def global_seen_at(connection: sqlite3.Connection) -> str:
    """Globaler Zeitpunkt für "Alle als gesehen markieren". Beim ersten Mal wird "jetzt"
    gesetzt, damit vorhandene Historie nicht rückwirkend als neu gilt."""
    state = SyncStateRepository(connection)
    value = state.get(GLOBAL_SEEN_KEY)
    if value is None:
        value = datetime.now().isoformat()
        state.set(GLOBAL_SEEN_KEY, value)
    return value


def is_unseen_call(call_type: int, when: str, global_seen: str, person_seen: str | None) -> bool:
    """Ungesehen: ein Missed call (nur Verpasst) nach dem globalen und dem Personen-Zeitpunkt."""
    return is_missed(call_type) and when > max(global_seen, person_seen or "")


def mark_person_seen(
    connection: sqlite3.Connection, person_key: str, when: str | None = None
) -> None:
    """Setzt "gesehen bis" der Person (Standard: jetzt)."""
    PersonSeenRepository(connection).set(person_key, when or datetime.now().isoformat())


@dataclass
class HistoryFilter:
    """Filter für people() und entries(); leere Felder filtern nichts.

    kind: "all", "new" (nur Unseen-Einträge), "in" (Eingehend), "out" (Ausgehend),
    "missed" (nur Verpasst, nicht Abgelehnt) oder "voicemail".
    only_unseen: zusätzlich zu kind nur Unseen-Einträge (wie kind="new", aber kombinierbar)."""

    search: str = ""
    date_from: date | None = None  # inklusive
    date_to: date | None = None  # inklusive
    kind: str = "all"
    only_unseen: bool = False

    @property
    def is_active(self) -> bool:
        return bool(
            self.search or self.date_from or self.date_to or self.kind != "all" or self.only_unseen
        )


def _passes(
    flt: HistoryFilter | None,
    when: str,
    call_type: int | None,
    identity: CallerIdentity | None,
    *,
    use_search: bool = True,
    unseen: bool = False,
) -> bool:
    if flt is None:
        return True
    day = when[:10]
    if flt.date_from is not None and day < flt.date_from.isoformat():
        return False
    if flt.date_to is not None and day > flt.date_to.isoformat():
        return False
    if flt.kind == "missed" and (call_type is None or not is_missed(call_type)):
        return False
    if flt.kind == "in" and call_type != CallType.INCOMING:
        return False
    if flt.kind == "out" and call_type != CallType.OUTGOING:
        return False
    if flt.kind == "voicemail" and call_type is not None:
        return False
    if (flt.kind == "new" or flt.only_unseen) and not unseen:
        return False
    if use_search and flt.search and identity is not None:
        return CallerDirectory.matches(flt.search, identity)
    return True


@dataclass
class PersonSummary:
    # "c<Telefonbuch-Kontakt-ID>" oder "n<normalisierte Nummer>" (anonym: "nanonymous")
    key: str
    label: str
    numbers: list[str] = field(default_factory=list)
    last_activity: str = ""
    # Anruftyp der letzten Aktivität; None, wenn es ein Anrufbeantworter war.
    last_call_type: int | None = None
    # Dauer der letzten Aktivität in Sekunden (Anruf oder Nachricht); None, wenn unbekannt.
    last_duration_seconds: int | None = None
    unseen_count: int = 0
    # Anzahl der (gefilterten) Einträge und Aufteilung nach Box-Anruftyp (None = Anrufbeantworter)
    entry_count: int = 0
    type_counts: dict[int | None, int] = field(default_factory=dict)


def person_key_of(identity: CallerIdentity) -> str:
    if identity.telefonbuch_contact_id is not None:
        return f"c{identity.telefonbuch_contact_id}"
    return f"n{identity.number}"


def people(
    connection: sqlite3.Connection, filter: HistoryFilter | None = None
) -> list[PersonSummary]:
    """Alle Personen mit (gefilterter) Aktivität, nach letzter Aktivität absteigend."""
    rows = connection.execute(
        """
        SELECT contacts.primary_number AS number, calls.call_date AS date,
               calls.call_type AS call_type, calls.duration_seconds AS duration, 0 AS is_new
        FROM calls JOIN contacts ON contacts.id = calls.contact_id
        WHERE calls.call_type NOT IN (?, ?)
        UNION ALL
        SELECT caller_number, message_date, NULL, duration_seconds, is_new
        FROM voicemail_messages
        """,
        (CallType.ACTIVE_INCOMING, CallType.ACTIVE_OUTGOING),
    ).fetchall()
    directory = CallerDirectory.for_connection(connection)
    identities = directory.identify_many(list({row["number"] for row in rows}))

    global_seen = global_seen_at(connection)
    seen_until = PersonSeenRepository(connection).all()
    persons: dict[str, PersonSummary] = {}
    for row in rows:
        identity = identities[row["number"]]
        key = person_key_of(identity)
        unseen = (
            bool(row["is_new"])
            if row["call_type"] is None
            else is_unseen_call(row["call_type"], row["date"], global_seen, seen_until.get(key))
        )
        if not _passes(filter, row["date"], row["call_type"], identity, unseen=unseen):
            continue
        person = persons.get(person_key_of(identity))
        if person is None:
            person = persons[person_key_of(identity)] = PersonSummary(
                key=person_key_of(identity), label=identity.label()
            )
        if identity.number not in person.numbers:
            person.numbers.append(identity.number)
        person.unseen_count += unseen
        person.entry_count += 1
        person.type_counts[row["call_type"]] = person.type_counts.get(row["call_type"], 0) + 1
        if row["date"] > person.last_activity:
            person.last_activity = row["date"]
            person.last_call_type = row["call_type"]
            person.last_duration_seconds = row["duration"]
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
    unseen: bool = False


def entries(
    connection: sqlite3.Connection,
    person_key: str | None = None,
    filter: HistoryFilter | None = None,
) -> list[HistoryEntry]:
    """Anrufe und Anrufbeantworter-Nachrichten (aller Nummern der Person) nach Zeit aufsteigend.

    Ohne person_key alle Personen. ACTIVE_INCOMING/ACTIVE_OUTGOING erscheinen nie.
    Der Suchtext gilt nur ohne person_key (Chronik); in einem Verlauf zählen Datum und Art."""
    use_search = person_key is None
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

    global_seen = global_seen_at(connection)
    seen_until = PersonSeenRepository(connection).all()
    result: list[HistoryEntry] = []
    for row in call_rows:
        identity = identities[row["number"]]
        unseen = is_unseen_call(
            row["call_type"], row["date"], global_seen, seen_until.get(person_key_of(identity))
        )
        if not _passes(
            filter, row["date"], row["call_type"], identity, use_search=use_search, unseen=unseen
        ):
            continue
        result.append(
            HistoryEntry(
                person_key=person_key_of(identity),
                date=row["date"],
                number=identity.number,
                call_type=row["call_type"],
                duration_seconds=row["duration"],
                device=row["device"],
                unseen=unseen,
            )
        )
    for message in messages:
        identity = identities[message.caller_number]
        unseen = message.is_new
        if not _passes(
            filter, message.message_date, None, identity, use_search=use_search, unseen=unseen
        ):
            continue
        result.append(
            HistoryEntry(
                person_key=person_key_of(identity),
                date=message.message_date,
                number=identity.number,
                duration_seconds=message.duration_seconds,
                voicemail=message,
                unseen=unseen,
            )
        )
    if person_key is not None:
        result = [e for e in result if e.person_key == person_key]
    result.sort(key=lambda e: e.date)
    return result


def unseen_totals(connection: sqlite3.Connection) -> tuple[int, int]:
    """(ungesehene verpasste Anrufe, neue Anrufbeantworter-Nachrichten) über alle Personen."""
    all_entries = entries(connection)
    missed = sum(1 for e in all_entries if e.unseen and e.voicemail is None)
    return missed, sum(1 for e in all_entries if e.unseen and e.voicemail is not None)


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
