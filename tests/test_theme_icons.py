"""Jedes Widget, das Theme-Icons außerhalb von paintEvent setzt, zieht sie bei einem
Designwechsel neu nach (Audit aus dem Review zu #50)."""

import pytest
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QLineEdit

from fritz_callhistory.config import Config
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.incoming_call_popup import IncomingCallPopup
from fritz_callhistory.gui.main_window import MainWindow
from tests.fakes import FakeGateway

LAYOUTS = ["classic", "people"]


def _images(root):
    """Sichtbarer Icon-Stand aller Schaltflächen, Labels mit Pixmap und Such-Aktionen."""
    found = {}
    for index, widget in enumerate(root.findChildren(QAbstractButton)):
        # Eigene Qt-Teile (Löschen-Knopf im Suchfeld, Kalender-Pfeile) gehören nicht uns.
        if isinstance(widget.parent(), QLineEdit) or widget.objectName().startswith("qt_calendar"):
            continue
        icon = widget.icon()
        if not icon.isNull():
            found[("button", index, widget.objectName(), widget.text())] = (
                icon.pixmap(16, 16).toImage()
            )
    for index, widget in enumerate(root.findChildren(QLabel)):
        pixmap = widget.pixmap()
        if pixmap is not None and not pixmap.isNull():
            found[("label", index, widget.objectName())] = pixmap.toImage()
    for index, edit in enumerate(root.findChildren(QLineEdit)):
        for action in edit.actions():
            icon = action.icon()
            if isinstance(icon, QIcon) and not icon.isNull():
                found[("action", index, edit.placeholderText())] = icon.pixmap(16, 16).toImage()
    return found


def _unchanged_after_switch(root):
    app = QApplication.instance()
    before = _images(root)
    assert before, "keine Icons gefunden - der Test prüft nichts"
    theme.apply_theme(app, dark=not theme.is_dark())
    after = _images(root)
    return [key for key, image in before.items() if after.get(key) == image]


@pytest.fixture(autouse=True)
def _restore_theme():
    app = QApplication.instance()
    start_dark = theme.is_dark()
    yield
    theme.apply_theme(app, dark=start_dark)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_main_window_icons_follow_the_theme(qtbot, connection, layout):
    config = Config(layout=layout, appearance="light")
    window = MainWindow(connection, config, FakeGateway(config, has_credentials=True))
    qtbot.addWidget(window)
    window.show()
    theme.apply_theme(QApplication.instance(), dark=False)

    unchanged = _unchanged_after_switch(window)

    assert unchanged == []


def test_incoming_call_popup_icon_follows_the_theme(qtbot):
    popup = IncomingCallPopup("0", "Max", "+49301234567", None, "c1")
    qtbot.addWidget(popup)
    theme.apply_theme(QApplication.instance(), dark=False)

    assert _unchanged_after_switch(popup) == []


def test_contact_form_icons_follow_the_theme(qtbot, connection):
    from fritz_callhistory.gui.contact_form import ContactForm

    form = ContactForm()
    qtbot.addWidget(form)
    form.add_number_row()
    theme.apply_theme(QApplication.instance(), dark=False)

    assert _unchanged_after_switch(form) == []


def test_person_thread_with_voicemail_and_contact_icons_follow_the_theme(qtbot, connection):
    from tests.test_main_window import _people_window, _store_call, _store_voicemail

    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    _store_voicemail(connection, "+49301234567", "2026-06-02T10:00:00")
    window, _gateway = _people_window(qtbot, connection)
    window.show()
    window._layout.show_person("n+49301234567")
    theme.apply_theme(QApplication.instance(), dark=False)

    assert _unchanged_after_switch(window._layout._thread) == []
