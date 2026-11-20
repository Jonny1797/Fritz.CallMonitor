from datetime import date

from PySide6.QtCore import QDate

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
