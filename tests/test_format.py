"""Gemeinsame, Qt-freie Textformate (gui/format.py)."""

import pytest

from fritz_callhistory.fritz.call_types import CallType
from fritz_callhistory.gui import format as fmt


@pytest.mark.parametrize(
    "seconds,expected",
    [(None, "—"), (0, "0:00"), (65, "1:05"), (-5, "0:00"), (3725, "1:02:05")],
)
def test_format_duration(seconds, expected):
    assert fmt.format_duration(seconds) == expected


def test_format_ms_uses_the_same_duration_format():
    assert fmt.format_ms(65_000) == "1:05"
    assert fmt.format_ms(-1) == "0:00"
    assert fmt.format_ms(3_725_000) == "1:02:05"


@pytest.mark.parametrize(
    "call_type,expected",
    [
        (CallType.INCOMING, "3:04"),
        (CallType.OUTGOING, "3:04"),
        (None, "3:04"),  # Anrufbeantworter
        (CallType.MISSED, "—"),
        (CallType.REJECTED, "—"),
    ],
)
def test_duration_text_only_for_answered_outgoing_and_messages(call_type, expected):
    assert fmt.duration_text(call_type, 184) == expected


def test_detail_text_follows_the_same_duration_rule():
    assert fmt.detail_text(CallType.INCOMING, 184) == "Eingehend · 3:04"
    assert fmt.detail_text(CallType.MISSED, 184) == "Verpasst"
    assert fmt.detail_text(CallType.INCOMING, None) == "Eingehend"
