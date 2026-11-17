"""Qt-freie Textformate für Verlauf und Personenkopf."""

from __future__ import annotations

from datetime import date, timedelta

NUMBER_TYPE_LABELS = {
    "home": "Privat",
    "mobile": "Mobil",
    "work": "Geschäftlich",
    "fax_work": "Fax",
    "other": "Sonstige",
}

_WEEKDAYS = ("Mo.", "Di.", "Mi.", "Do.", "Fr.", "Sa.", "So.")
_MONTHS = (
    "Jan.", "Feb.", "März", "Apr.", "Mai", "Juni",
    "Juli", "Aug.", "Sept.", "Okt.", "Nov.", "Dez.",
)


def number_type_label(number_type: str | None) -> str:
    return NUMBER_TYPE_LABELS.get(number_type, number_type) if number_type else ""


def day_label(day: date, today: date | None = None) -> str:
    """"Heute", "Gestern", sonst "Sa., 7. Nov."."""
    today = today or date.today()
    if day == today:
        return "Heute"
    if day == today - timedelta(days=1):
        return "Gestern"
    return f"{_WEEKDAYS[day.weekday()]}, {day.day}. {_MONTHS[day.month - 1]}"


def format_ms(milliseconds: int) -> str:
    minutes, seconds = divmod(max(milliseconds, 0) // 1000, 60)
    return f"{minutes}:{seconds:02d}"


def entry_count_text(count: int) -> str:
    return "1 Eintrag" if count == 1 else f"{count} Einträge"
