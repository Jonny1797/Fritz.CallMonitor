from datetime import date

from fritz_callhistory.gui.format import day_label, entry_count_text, format_ms


def test_day_label_uses_heute_gestern_and_short_weekday_date():
    today = date(2026, 11, 9)
    assert day_label(date(2026, 11, 9), today) == "Heute"
    assert day_label(date(2026, 11, 8), today) == "Gestern"
    assert day_label(date(2026, 11, 7), today) == "Sa., 7. Nov."


def test_format_ms_and_entry_count():
    assert format_ms(38_000) == "0:38"
    assert entry_count_text(1) == "1 Eintrag"
    assert entry_count_text(3) == "3 Einträge"
