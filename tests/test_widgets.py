from datetime import date

from pathlib import Path

import pytest
from PySide6.QtCore import QDate
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from fritz_callhistory.gui import theme
from fritz_callhistory.gui.call_filter_bar import CallFilterBar

from fritz_callhistory.gui.widgets import (
    SegmentedControl,
    date_value,
    optional_date_edit,
    set_date_value,
)


def test_optional_date_edit_starts_empty_and_round_trips(qtbot):
    edit = optional_date_edit()
    qtbot.addWidget(edit)

    assert date_value(edit) is None
    assert edit.text() == "tt.mm.jjjj"

    set_date_value(edit, date(2026, 11, 8))
    assert date_value(edit) == date(2026, 11, 8)
    set_date_value(edit, None)
    assert date_value(edit) is None


def test_empty_date_edit_opens_calendar_on_current_month_without_choosing_a_date(qtbot):
    edit = optional_date_edit()
    qtbot.addWidget(edit)
    calendar = edit.calendarWidget()

    calendar.window().show()

    today = QDate.currentDate()
    assert (calendar.yearShown(), calendar.monthShown()) == (today.year(), today.month())
    assert date_value(edit) is None


def test_empty_date_edit_steps_to_today_not_2000(qtbot):
    edit = optional_date_edit()
    qtbot.addWidget(edit)

    edit.stepBy(1)

    assert date_value(edit) == date.today()


@pytest.mark.parametrize(
    "typed, expected",
    [
        ("15032025", date(2025, 3, 15)),
        ("15.03.2025", date(2025, 3, 15)),
        ("5.3.2025", date(2025, 3, 5)),
    ],
)
def test_typing_into_empty_date_edit(qtbot, typed, expected):
    edit = optional_date_edit()
    qtbot.addWidget(edit)
    edit.show()
    edit.setFocus()

    QTest.keyClicks(edit, typed)

    assert date_value(edit) == expected


def test_date_edit_is_as_tall_as_a_line_edit(qtbot):
    edit = optional_date_edit()
    qtbot.addWidget(edit)

    assert edit.height() == QLineEdit().sizeHint().height()


def test_date_edit_drop_down_shows_calendar_icon():
    sheet = theme.stylesheet()
    arrow = sheet[sheet.index("QDateEdit::down-arrow") :]
    path = arrow[arrow.index("url(") + 4 : arrow.index(")")]

    assert "calendar" in path
    assert Path(path).is_file()


def test_flow_layout_centres_items_of_a_line_vertically(qtbot):
    bar = CallFilterBar()
    qtbot.addWidget(bar)
    bar.resize(1400, 80)
    bar.show()
    qtbot.waitExposed(bar)

    centre = bar.search_edit.geometry().center().y()
    for widget in (bar.from_edit, bar.to_edit, bar.kind_seg, bar.group_check, bar.unseen_check):
        assert abs(widget.geometry().center().y() - centre) <= 1, widget
    assert bar.from_edit.height() == bar.search_edit.height()
    assert bar.search_edit.x() == 10  # Innenabstand der Leiste wird beachtet


def test_segmented_control_emits_only_on_change(qtbot):
    control = SegmentedControl([("Alle", "all"), ("Verpasst", "missed")])
    qtbot.addWidget(control)
    values = []
    control.value_changed.connect(values.append)

    control.set_value("missed")
    control.set_value("missed")

    assert control.value() == "missed"
    assert values == ["missed"]


def test_segmented_control_badge_widens_the_control(qtbot):
    control = SegmentedControl([("Alle", "all"), ("Neu", "new")])
    qtbot.addWidget(control)
    before = control.sizeHint().width()

    control.set_badge("new", 5)

    assert control.sizeHint().width() > before
