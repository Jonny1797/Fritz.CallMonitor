from PySide6.QtWidgets import QDialog

from fritz_callhistory.config import Config
from fritz_callhistory.db.repository import ContactRepository, LocalPhonebookRepository
from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog
from fritz_callhistory.gui.main_window import MainWindow
from fritz_callhistory.fritz.exceptions import FritzBoxError
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.phonebook_view import PhonebookTab
from tests.fakes import FakeGateway


def _make_tab(connection, import_from_box=None, gateway=None):
    """import_from_box ersetzt die gleichnamige Gateway-Operation; None = keine Zugangsdaten."""
    if gateway is None:
        handlers = {"import_from_box": import_from_box} if import_from_box else {}
        gateway = FakeGateway(handlers=handlers, has_credentials=import_from_box is not None)
    tasks = BackgroundTasks()
    tab = PhonebookTab(connection, tasks, gateway)
    tasks.setParent(tab)
    return tab


def test_phonebook_tab_shows_seeded_contacts(qtbot, connection):
    repo = LocalPhonebookRepository(connection)
    repo.create(display_name="Max Mustermann", notes=None, numbers=[])

    tab = _make_tab(connection)
    qtbot.addWidget(tab)

    assert tab.contact_names() == ["Max Mustermann"]


def test_phonebook_tab_search_filters_by_name(qtbot, connection):
    repo = LocalPhonebookRepository(connection)
    repo.create(display_name="Max Mustermann", notes=None, numbers=[])
    repo.create(display_name="Erika Musterfrau", notes=None, numbers=[])

    tab = _make_tab(connection)
    qtbot.addWidget(tab)

    tab._search_edit.setText("Mustermann")

    assert tab.contact_names() == ["Max Mustermann"]


def test_focus_search_focuses_search_edit(qtbot, connection):
    tab = _make_tab(connection)
    qtbot.addWidget(tab)
    tab.show()
    qtbot.waitExposed(tab)
    tab.activateWindow()
    tab.raise_()

    tab.focus_search()

    # Fenster-Aktivierung läuft auf der offscreen-QPA-Plattform asynchron -
    # waitUntil() statt einer festen Wartezeit, da die Latenz unter Last
    # (z.B. voller Testsuite) schwankt.
    qtbot.waitUntil(tab._search_edit.hasFocus, timeout=2000)


def test_dial_selected_emits_call_requested_for_single_number_contact(qtbot, connection):
    repo = LocalPhonebookRepository(connection)
    repo.create(
        display_name="Max Mustermann",
        notes=None,
        numbers=[("0151 1234567", "+491511234567", "mobile", False)],
    )

    tab = _make_tab(connection)
    qtbot.addWidget(tab)
    tab.contact_list.setCurrentRow(0)

    with qtbot.waitSignal(tab.call_requested, timeout=1000) as blocker:
        tab.dial_selected()

    assert blocker.args == ["+491511234567"]


def test_dial_selected_prefers_default_number_over_first(qtbot, connection):
    repo = LocalPhonebookRepository(connection)
    repo.create(
        display_name="Max Mustermann",
        notes=None,
        numbers=[
            ("0151 1111111", "+491511111111", "mobile", False),
            ("069 222222", "+49692222222", "home", True),
        ],
    )

    tab = _make_tab(connection)
    qtbot.addWidget(tab)
    tab.contact_list.setCurrentRow(0)

    with qtbot.waitSignal(tab.call_requested, timeout=1000) as blocker:
        tab.dial_selected()

    assert blocker.args == ["+49692222222"]


def test_dial_selected_does_nothing_without_selection(qtbot, connection):
    repo = LocalPhonebookRepository(connection)
    repo.create(
        display_name="Max Mustermann",
        notes=None,
        numbers=[("0151 1234567", "+491511234567", "mobile", False)],
    )

    tab = _make_tab(connection)
    qtbot.addWidget(tab)
    signal_spy = []
    tab.call_requested.connect(signal_spy.append)

    tab.dial_selected()

    assert signal_spy == []


def test_dial_selected_does_nothing_for_contact_without_numbers(qtbot, connection):
    repo = LocalPhonebookRepository(connection)
    repo.create(display_name="Max Mustermann", notes=None, numbers=[])

    tab = _make_tab(connection)
    qtbot.addWidget(tab)
    tab.contact_list.setCurrentRow(0)
    signal_spy = []
    tab.call_requested.connect(signal_spy.append)

    tab.dial_selected()

    assert signal_spy == []


def test_import_from_box_disabled_without_fn(qtbot, connection):
    tab = _make_tab(connection, import_from_box=None)
    qtbot.addWidget(tab)
    assert tab.can_import_from_box is False


def test_import_from_box_enabled_with_fn(qtbot, connection):
    tab = _make_tab(connection, import_from_box=lambda phonebook_ids: 0)
    qtbot.addWidget(tab)
    assert tab.can_import_from_box is True


def test_add_or_edit_number_creates_new_contact_with_prefilled_number(qtbot, connection, mocker):
    tab = _make_tab(connection)
    qtbot.addWidget(tab)

    captured_prefill = {}

    def fake_exec(self):
        captured_prefill["value"] = self._number_rows[0][1].text()
        self._name_edit.setText("Max Mustermann")
        return QDialog.DialogCode.Accepted

    mocker.patch.object(ContactEditDialog, "exec", fake_exec)

    tab.add_or_edit_number("0171 2345678")

    assert captured_prefill["value"] == "0171 2345678"
    assert tab.contact_names() == ["Max Mustermann"]


def test_add_or_edit_number_edits_existing_contact_for_matching_number(qtbot, connection, mocker):
    repo = LocalPhonebookRepository(connection)
    contact_id = repo.create(
        display_name="Max Mustermann",
        notes=None,
        numbers=[("0171 2345678", "+491712345678", "mobile", False)],
    )

    tab = _make_tab(connection)
    qtbot.addWidget(tab)

    def fake_exec(self):
        assert self._existing is not None and self._existing.id == contact_id
        self._name_edit.setText("Max M. Aktualisiert")
        return QDialog.DialogCode.Accepted

    mocker.patch.object(ContactEditDialog, "exec", fake_exec)

    tab.add_or_edit_number("0171 2345678")

    assert repo.get(contact_id).display_name == "Max M. Aktualisiert"
    assert tab.contact_list.count() == 1


def test_add_or_edit_number_ignores_anonymous_number(qtbot, connection, mocker):
    tab = _make_tab(connection)
    qtbot.addWidget(tab)
    exec_spy = mocker.patch.object(ContactEditDialog, "exec")

    tab.add_or_edit_number("")

    exec_spy.assert_not_called()
    assert tab.contact_list.count() == 0


def test_adding_local_contact_renames_matching_call_history_contact(qtbot, connection):
    contacts_repo = ContactRepository(connection)
    contact_id = contacts_repo.upsert("+491234567")

    window = MainWindow(connection, Config(address=""), FakeGateway(has_credentials=False))
    qtbot.addWidget(window)

    LocalPhonebookRepository(connection).create(
        display_name="Neu Erkannt",
        notes=None,
        numbers=[("0171 2345678", "+491234567", "mobile", False)],
    )
    window._layout._phonebook_tab._after_local_change()

    assert contacts_repo.get(contact_id).display_name == "Neu Erkannt"


def test_box_import_does_not_start_once_quitting_has_begun(qtbot, connection):
    calls = []
    tab = _make_tab(connection, import_from_box=lambda ids: calls.append(ids) or 0)
    qtbot.addWidget(tab)
    signal_spy = []
    tab.import_from_box_availability_changed.connect(signal_spy.append)
    tab._background_tasks.begin_quit()

    tab.import_from_box([0])
    qtbot.wait(100)

    assert calls == []
    assert signal_spy == []


def test_box_import_error_after_quit_shows_no_message_box(qtbot, connection, mocker):
    import threading

    release = threading.Event()

    def slow_import(ids):
        release.wait(5)
        raise FritzBoxError("weg")

    critical = mocker.patch("fritz_callhistory.gui.phonebook_view.QMessageBox.critical")
    tab = _make_tab(connection, import_from_box=slow_import)
    qtbot.addWidget(tab)
    tab.import_from_box([0])
    assert tab._background_tasks.is_running("box-import")
    tab._background_tasks.begin_quit()
    with qtbot.waitSignal(tab._background_tasks.all_finished, timeout=3000):
        release.set()

    critical.assert_not_called()
