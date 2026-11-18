"""Kontakte in "Drei Spalten": Zeilen, Suche und Bearbeiten im Detailbereich."""

from PySide6.QtWidgets import QMessageBox

from fritz_callhistory.db.repository import ContactRepository, LocalPhonebookRepository
from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog
from fritz_callhistory.gui.contact_form import ContactForm
from fritz_callhistory.gui.contact_rows import ContactRow, contact_row
from fritz_callhistory.gui.person_list import ROW_ROLE
from tests.test_main_window import _classic_window


def _add(connection, name, *numbers):
    return LocalPhonebookRepository(connection).create(
        display_name=name,
        notes=None,
        numbers=[(n, n.replace(" ", ""), "mobile", False) for n in numbers],
    )


def _section(qtbot, connection):
    window, _gateway = _classic_window(qtbot, connection)
    window._layout.show_section(2)
    layout = window._layout
    return window, layout._phonebook_tab, layout._detail


def test_rows_are_sorted_by_name_with_first_number_and_extra_count(qtbot, connection):
    _add(connection, "Zora", "+49301111111")
    _add(connection, "anna", "+491761111111", "+49302222222", "+49303333333")
    _window, tab, _detail = _section(qtbot, connection)

    assert tab.contact_names() == ["anna", "Zora"]
    row = tab.contact_list.item(0).data(ROW_ROLE)
    assert isinstance(row, ContactRow)
    assert row.extra == 2
    assert row.number == "+49 176 1111111"


def test_contact_row_without_numbers():
    from fritz_callhistory.db.repository import LocalPhonebookContact

    row = contact_row(LocalPhonebookContact(1, "Max", None, None, []))

    assert (row.number, row.extra) == ("", 0)


def test_search_filters_by_name_and_number(qtbot, connection):
    _add(connection, "Anna", "+491761111111")
    _add(connection, "Bernd", "+49302222222")
    _window, tab, _detail = _section(qtbot, connection)

    tab._search_edit.setText("bern")
    assert tab.contact_names() == ["Bernd"]
    tab._search_edit.setText("1761111")
    assert tab.contact_names() == ["Anna"]
    tab._search_edit.setText("")
    assert tab.contact_names() == ["Anna", "Bernd"]


def test_selecting_row_opens_form_in_detail_pane(qtbot, connection):
    contact_id = _add(connection, "Anna", "+491761111111")
    _window, tab, detail = _section(qtbot, connection)

    tab.contact_list.setCurrentRow(0)

    assert detail.editing_contact
    editor = detail.contact_editor
    assert editor.title_label.text() == "Kontakt bearbeiten"
    assert editor.contact_id == contact_id
    assert editor.form.name_edit.text() == "Anna"
    assert editor.delete_button.isVisibleTo(editor)


def test_new_contact_button_opens_empty_form(qtbot, connection):
    _window, tab, detail = _section(qtbot, connection)

    tab.new_button.click()

    editor = detail.contact_editor
    assert detail.editing_contact
    assert editor.title_label.text() == "Neuer Kontakt"
    assert editor.form.name_edit.text() == ""
    assert not editor.delete_button.isVisibleTo(editor)


def test_creating_contact_in_pane_saves_and_updates_list_and_names(qtbot, connection):
    callers = ContactRepository(connection)
    callers.upsert("+491761111111")
    _window, tab, detail = _section(qtbot, connection)
    tab.new_button.click()
    editor = detail.contact_editor
    editor.form.name_edit.setText("Neu Erkannt")
    editor.form.number_rows[0][1].setText("+491761111111")

    editor.save_button.click()

    assert tab.contact_names() == ["Neu Erkannt"]
    assert LocalPhonebookRepository(connection).list_all()[0].display_name == "Neu Erkannt"
    assert callers.search("")[0].display_name == "Neu Erkannt"
    assert editor.title_label.text() == "Kontakt bearbeiten"
    assert tab._selected_contact_id() == editor.contact_id


def test_editing_contact_in_pane_updates_list(qtbot, connection):
    contact_id = _add(connection, "Anna", "+491761111111")
    _window, tab, detail = _section(qtbot, connection)
    tab.contact_list.setCurrentRow(0)

    detail.contact_editor.form.name_edit.setText("Bea")
    detail.contact_editor.save_button.click()

    assert LocalPhonebookRepository(connection).get(contact_id).display_name == "Bea"
    assert tab.contact_names() == ["Bea"]


def test_other_views_pick_up_new_name(qtbot, connection):
    from tests.test_main_window import _store_call

    _store_call(connection, "+491761111111", "2026-06-01T10:00:00")
    contact_id = _add(connection, "Anna", "+491761111111")
    window, tab, detail = _section(qtbot, connection)
    tab.contact_list.setCurrentRow(0)
    detail.contact_editor.form.name_edit.setText("Bea")
    detail.contact_editor.save_button.click()

    window._layout.show_section(0)
    names = [
        window._layout._calls_tab.all_calls_view._list.item(i).text()
        for i in range(window._layout._calls_tab.all_calls_view._list.count())
    ]
    assert contact_id
    assert any("Bea" in n for n in names)


def test_delete_asks_for_confirmation_then_removes(qtbot, connection, mocker):
    contact_id = _add(connection, "Anna", "+491761111111")
    _window, tab, detail = _section(qtbot, connection)
    tab.contact_list.setCurrentRow(0)
    question = mocker.patch(
        "fritz_callhistory.gui.contact_editor.QMessageBox.question",
        return_value=QMessageBox.StandardButton.No,
    )

    detail.contact_editor.delete_button.click()
    assert LocalPhonebookRepository(connection).get(contact_id) is not None
    assert detail.editing_contact

    question.return_value = QMessageBox.StandardButton.Yes
    detail.contact_editor.delete_button.click()

    assert LocalPhonebookRepository(connection).get(contact_id) is None
    assert tab.contact_names() == []
    assert not detail.editing_contact


def test_cancel_closes_form_without_saving(qtbot, connection):
    contact_id = _add(connection, "Anna", "+491761111111")
    _window, tab, detail = _section(qtbot, connection)
    tab.contact_list.setCurrentRow(0)
    detail.contact_editor.form.name_edit.setText("Geändert")

    detail.contact_editor.cancel_button.click()

    assert not detail.editing_contact
    assert LocalPhonebookRepository(connection).get(contact_id).display_name == "Anna"


def test_leaving_section_closes_form(qtbot, connection):
    _add(connection, "Anna", "+491761111111")
    window, tab, detail = _section(qtbot, connection)
    tab.contact_list.setCurrentRow(0)

    window._layout.show_section(0)

    assert not detail.editing_contact


def test_personen_dialog_uses_the_same_form_widget(qtbot):
    dialog = ContactEditDialog()
    qtbot.addWidget(dialog)

    assert isinstance(dialog.form, ContactForm)


def test_number_field_shows_a_long_number_at_narrow_pane_width(qtbot):
    # Rechte Spalte ca. 295 px breit, abzüglich Rand des Editors.
    form = ContactForm()
    qtbot.addWidget(form)
    form.add_number_row("+49 176 11111111", "mobile", False)
    form.add_number_row("+49 30 1234567", "home", True)
    form.setFixedWidth(263)
    form.show()
    qtbot.waitExposed(form)

    for _container, number_edit, _combo, _radio in form.number_rows:
        needed = number_edit.fontMetrics().horizontalAdvance("+49 176 11111111") + 20
        assert number_edit.width() >= needed, number_edit.width()
