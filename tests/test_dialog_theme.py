"""Dialoge, Popup und schwebende Laufender-Anruf-Karte im Theme (Ticket #62)."""

import re
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel, QPushButton

from fritz_callhistory.config import Config
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog
from fritz_callhistory.gui.credentials_dialog import CredentialsDialog
from fritz_callhistory.gui.incoming_call_popup import IncomingCallPopup
from fritz_callhistory.gui.running_call import RunningCallDisplay
from fritz_callhistory.gui.settings_dialog import SettingsDialog
from tests.fakes import FakeGateway

GUI = Path(__file__).resolve().parent.parent / "src" / "fritz_callhistory" / "gui"


@pytest.fixture(autouse=True)
def _light_theme_afterwards(qapp):
    yield
    theme.apply_theme(qapp, dark=False)


def _by_name(widget, cls, name):
    return [w for w in widget.findChildren(cls) if w.objectName() == name]


def test_no_hardcoded_colours_outside_theme():
    pattern = re.compile(r"#[0-9a-fA-F]{6}\b|\brgba?\(|QColor\(|setStyleSheet")
    offenders = [
        f"{path.name}:{number}"
        for path in GUI.glob("*.py")
        if path.name != "theme.py"
        for number, line in enumerate(path.read_text().splitlines(), 1)
        if pattern.search(line)
    ]
    assert offenders == []


def test_popup_is_a_ringing_card(qtbot, connection):
    popup = IncomingCallPopup("0", "Max Mustermann", "+49 30 1234567", None, 1)
    qtbot.addWidget(popup)

    texts = [label.text() for label in popup.findChildren(QLabel)]
    assert "Eingehender Anruf" in texts
    assert "Max Mustermann" in texts
    assert "+49 30 1234567" in texts
    (icon,) = _by_name(popup, QLabel, "ringIcon")
    assert not icon.pixmap().isNull()
    show, close = sorted(popup.findChildren(QPushButton), key=lambda b: b.text())
    assert (show.text(), show.property("variant")) == ("Kontakt anzeigen", "primary")
    assert (close.text(), close.property("variant")) == ("Schließen", "ghost")


def test_popup_has_no_answer_button(qtbot, connection):
    popup = IncomingCallPopup("0", "Max", "+49301234567", None, 1)
    qtbot.addWidget(popup)

    assert {b.text() for b in popup.findChildren(QPushButton)} == {"Kontakt anzeigen", "Schließen"}


def test_floating_running_call_card_shows_dot_headline_timer_and_open(qtbot, connection):
    display = RunningCallDisplay(connection, floating=True)
    qtbot.addWidget(display)
    display.show()
    display.ring("1", "+49301234567")

    assert display.live_dot.isVisibleTo(display)
    assert display.headline_label.isVisibleTo(display)
    assert display.headline_label.text() == "Eingehender Anruf"
    assert display.open_button.text() == "Öffnen"
    assert display.open_button.isVisibleTo(display)
    assert display.duration_label.isVisibleTo(display)


def test_floating_open_button_requests_person(qtbot, connection):
    display = RunningCallDisplay(connection, floating=True)
    qtbot.addWidget(display)
    display.ring("1", "+49301234567")

    with qtbot.waitSignal(display.person_requested):
        display.open_button.click()


def test_dialog_ok_buttons_are_primary(qtbot, connection):
    dialogs = [
        SettingsDialog(Config()),
        CredentialsDialog(Config(), BackgroundTasks(), FakeGateway()),
        ContactEditDialog(),
    ]
    for dialog in dialogs:
        qtbot.addWidget(dialog)
        (box,) = dialog.findChildren(QDialogButtonBox)
        ok = box.button(QDialogButtonBox.StandardButton.Ok)
        cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
        assert ok.property("variant") == "primary", type(dialog).__name__
        assert cancel.property("variant") == "ghost", type(dialog).__name__


@pytest.mark.parametrize("dark", [False, True])
def test_stylesheet_covers_dialog_widgets(dark):
    theme.apply_theme(QApplication.instance(), dark=dark)
    sheet = theme.stylesheet()
    for selector in ("QMessageBox", "QProgressBar", "QGroupBox", "QCheckBox", "#ringCard"):
        assert selector in sheet
    assert theme.color("surface").name() in sheet
