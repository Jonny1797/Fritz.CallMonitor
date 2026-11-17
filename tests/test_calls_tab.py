from fritz_callhistory.db.repository import CallRepository, ContactRepository
from fritz_callhistory.gui.calls_tab import CallsTab


def _insert_call(
    calls, *, contact_id, call_date="2026-06-01T10:00:00", call_type=1, number="+491234567"
):
    calls.insert(
        contact_id=contact_id,
        call_type=call_type,
        caller_number=number,
        called_number=None,
        port="1",
        device="Fritz!Fon",
        call_date=call_date,
        duration_seconds=30,
        raw_name=None,
    )


def test_starts_ungrouped_showing_all_calls_view(qtbot, connection):
    tab = CallsTab(connection)
    qtbot.addWidget(tab)

    assert tab._stack.currentWidget() is tab.all_calls_view
    assert not tab._grouped


def test_group_checkbox_switches_views_and_filter_bar_stays_visible(qtbot, connection):
    tab = CallsTab(connection)
    qtbot.addWidget(tab)
    tab.show()

    tab._filter_bar.group_check.setChecked(True)

    assert tab._grouped
    assert tab._stack.currentWidget() is tab.grouped_view
    assert tab._filter_bar.isVisible()

    tab._filter_bar.group_check.setChecked(False)

    assert not tab._grouped
    assert tab._stack.currentWidget() is tab.all_calls_view


def test_toggling_gruppieren_loads_the_grouped_rows(qtbot, connection):
    contact_id = ContactRepository(connection).upsert("+491234567")
    tab = CallsTab(connection)
    qtbot.addWidget(tab)
    _insert_call(CallRepository(connection), contact_id=contact_id)
    assert tab.grouped_view._list.count() == 0

    tab._set_grouped(True)

    assert tab.grouped_view._list.count() == 1


def test_show_person_switches_to_grouped_mode_and_selects_the_person(qtbot, connection):
    contact_id = ContactRepository(connection).upsert("+491234567")
    _insert_call(CallRepository(connection), contact_id=contact_id)
    tab = CallsTab(connection)
    qtbot.addWidget(tab)
    received = []
    tab.person_selected.connect(received.append)

    tab.show_person("n+491234567")

    assert tab._grouped
    assert tab._filter_bar.group_check.isChecked()
    assert tab.grouped_view.selected_key() == "n+491234567"
    assert received == ["n+491234567"]


def test_double_clicking_all_calls_row_opens_that_person_grouped(qtbot, connection):
    contact_id = ContactRepository(connection).upsert("+491234567")
    _insert_call(CallRepository(connection), contact_id=contact_id)
    tab = CallsTab(connection)
    qtbot.addWidget(tab)
    tab.all_calls_view.reload()

    tab.all_calls_view._list.itemDoubleClicked.emit(tab.all_calls_view._list.item(0))

    assert tab._grouped
    assert tab.grouped_view.selected_key() == "n+491234567"


def test_focus_search_uses_the_one_filter_bar_in_both_modes(qtbot, connection):
    tab = CallsTab(connection)
    qtbot.addWidget(tab)
    tab.show()
    qtbot.waitExposed(tab)
    tab.activateWindow()
    tab.raise_()

    tab.focus_search()
    qtbot.waitUntil(tab.all_calls_view.filter_bar.search_edit.hasFocus, timeout=2000)

    tab._set_grouped(True)
    tab.all_calls_view.filter_bar.search_edit.clearFocus()
    tab.focus_search()
    qtbot.waitUntil(tab.all_calls_view.filter_bar.search_edit.hasFocus, timeout=2000)


def test_dial_selected_delegates_to_currently_visible_page(qtbot, connection):
    contact_id = ContactRepository(connection).upsert("+491234567")
    _insert_call(CallRepository(connection), contact_id=contact_id)
    tab = CallsTab(connection)
    qtbot.addWidget(tab)
    tab.all_calls_view.reload()
    tab.all_calls_view._list.setCurrentRow(0)
    received = []
    tab.call_requested.connect(received.append)

    tab.dial_selected()
    assert received == ["+491234567"]

    tab._set_grouped(True)
    tab.grouped_view.select_person("n+491234567")
    tab.dial_selected()
    assert received == ["+491234567", "+491234567"]


def test_typing_search_while_grouped_reloads_grouped_view(qtbot, connection):
    contacts = ContactRepository(connection)
    id_a = contacts.upsert("+491111111")
    contacts.set_display_name(id_a, "Bertha")
    id_b = contacts.upsert("+492222222")
    _insert_call(CallRepository(connection), contact_id=id_a, number="+491111111")
    _insert_call(CallRepository(connection), contact_id=id_b, number="+492222222")
    tab = CallsTab(connection)
    qtbot.addWidget(tab)
    tab._set_grouped(True)
    assert tab.grouped_view._list.count() == 2

    tab.all_calls_view.filter_bar.search_edit.setText("2222")

    qtbot.waitUntil(lambda: tab.grouped_view._list.count() == 1, timeout=2000)
