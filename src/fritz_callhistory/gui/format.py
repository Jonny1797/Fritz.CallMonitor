"""Qt-freie Textformate für Verlauf und Personenkopf."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from fritz_callhistory.fritz import call_types

NUMBER_TYPE_LABELS = {
    "home": "Privat",
    "mobile": "Mobil",
    "work": "Geschäftlich",
    "fax_work": "Fax",
    "other": "Sonstige",
}

_WEEKDAYS = ("Mo.", "Di.", "Mi.", "Do.", "Fr.", "Sa.", "So.")
_MONTHS = (
    "Jan.",
    "Feb.",
    "März",
    "Apr.",
    "Mai",
    "Juni",
    "Juli",
    "Aug.",
    "Sept.",
    "Okt.",
    "Nov.",
    "Dez.",
)


def number_type_label(number_type: str | None) -> str:
    return NUMBER_TYPE_LABELS.get(number_type, number_type) if number_type else ""


def day_label(day: date, today: date | None = None) -> str:
    """ "Heute", "Gestern", sonst "Sa., 7. Nov."."""
    today = today or date.today()
    if day == today:
        return "Heute"
    if day == today - timedelta(days=1):
        return "Gestern"
    return f"{_WEEKDAYS[day.weekday()]}, {day.day}. {_MONTHS[day.month - 1]}"


NOT_IN_PHONEBOOK = "nicht im Telefonbuch"


def format_duration(seconds: int | None) -> str:
    """ "3:04" bzw. "1:02:05"; "—" ohne Dauer. Negative Werte zählen als 0."""
    if seconds is None:
        return "—"
    hours, rest = divmod(max(seconds, 0), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_ms(milliseconds: int) -> str:
    return format_duration(max(milliseconds, 0) // 1000)


def kind_of(call_type: int | None) -> str:
    """ "in", "out", "missed", "rejected" oder "vm" (None = Anrufbeantworter)."""
    if call_type is None:
        return "vm"
    if call_types.is_missed(call_type):
        return "missed"
    if call_types.is_outgoing(call_type):
        return "out"
    if call_type == call_types.CallType.REJECTED:
        return "rejected"
    return "in"


def kind_label(call_type: int | None) -> str:
    return "Anrufbeantworter" if call_type is None else call_types.label(call_type)


def duration_text(call_type: int | None, seconds: int | None) -> str:
    """Dauer nur bei angenommenen, ausgehenden Anrufen und Nachrichten; sonst "—"."""
    return format_duration(seconds if kind_of(call_type) in ("in", "out", "vm") else None)


def detail_text(call_type: int | None, duration: int | None) -> str:
    """ "Verpasst", "Eingehend · 3:04", "Anrufbeantworter · 0:52" (Dauer nur, wenn sinnvoll)."""
    text = kind_label(call_type)
    if duration is not None and duration_text(call_type, duration) != "—":
        text += f" · {format_duration(duration)}"
    return text


def format_when(value: str, today: date | None = None) -> str:
    """Heute nur die Uhrzeit, gestern "Gestern HH:MM", sonst "TT.MM. HH:MM"."""
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        return value
    today = today or date.today()
    clock = when.strftime("%H:%M")
    if when.date() == today:
        return clock
    if when.date() == today - timedelta(days=1):
        return f"Gestern {clock}"
    return f"{when.strftime('%d.%m.')} {clock}"


def initials(name: str) -> str:
    if re.match(r"^[+\d]", name):
        return "#"
    words = [w for w in name.split() if w[:1].isalpha()]
    return "".join(w[0] for w in words[:2]).upper() or "?"


def entry_count_text(count: int) -> str:
    return "1 Eintrag" if count == 1 else f"{count} Einträge"
