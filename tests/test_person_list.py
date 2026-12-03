from datetime import date

from fritz_callhistory.gui.format import (
    detail_text,
    format_duration,
    format_when,
    initials,
    kind_of,
)

TODAY = date(2026, 11, 17)


def test_initials_like_mockup():
    assert initials("Anna Becker") == "AB"
    assert initials("Praxis Dr. Yilmaz") == "PD"
    assert initials("Mama") == "M"
    assert initials("+49 89 12345678") == "#"
    assert initials("") == "?"


def test_format_when_today_yesterday_older():
    assert format_when("2026-11-17T21:13:00", TODAY) == "21:13"
    assert format_when("2026-11-16T22:25:00", TODAY) == "Gestern 22:25"
    assert format_when("2026-11-15T09:05:00", TODAY) == "15.11. 09:05"


def test_detail_text_shows_duration_only_where_it_means_something():
    assert detail_text(2, 0) == "Verpasst"
    assert detail_text(10, 0) == "Abgelehnt"
    assert detail_text(1, 184) == "Eingehend · 3:04"
    assert detail_text(None, 52) == "Anrufbeantworter · 0:52"


def test_format_duration_with_hours():
    assert format_duration(3725) == "1:02:05"
    assert format_duration(None) == "—"


def test_kind_of_maps_box_codes():
    assert [kind_of(t) for t in (1, 2, 3, 9, 10, 11, None)] == [
        "in",
        "missed",
        "out",
        "in",
        "rejected",
        "out",
        "vm",
    ]
