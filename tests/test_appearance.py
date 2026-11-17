"""Darstellung System/Hell/Dunkel: sofortiges Umschalten ohne Neustart."""

import pytest
import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from fritz_callhistory.config import Config
from fritz_callhistory.gui import theme
from tests.test_main_window import _make_window


@pytest.fixture(autouse=True)
def _restore_theme(mocker):
    mocker.patch("fritz_callhistory.gui.main_window.config_module.save")
    app = QApplication.instance()
    theme.apply_theme(app, dark=False)
    yield
    theme.apply_theme(app, dark=False)


def _window_colour() -> str:
    return QApplication.palette().color(QPalette.ColorRole.Window).name()


def test_switching_in_settings_changes_palette_immediately(qtbot, connection):
    window = _make_window(connection, config=Config(appearance="light"))
    qtbot.addWidget(window)
    window._apply_settings_change(Config(appearance="light"))
    light = _window_colour()

    window._apply_settings_change(Config(appearance="dark"))

    assert theme.is_dark()
    assert _window_colour() != light
    window._apply_settings_change(Config(appearance="light"))
    assert not theme.is_dark()
    assert _window_colour() == light


def test_menu_toggle_switches_and_saves(qtbot, connection, mocker):
    save = mocker.patch("fritz_callhistory.gui.main_window.config_module.save")
    window = _make_window(connection, config=Config(appearance="light"))
    qtbot.addWidget(window)
    assert window._toggle_appearance_action.text() == "Dunkles Design"
    assert window._toggle_appearance_action in window._layout.chrome.menu_button.menu().actions()

    window._toggle_appearance_action.trigger()

    assert theme.is_dark()
    assert window._config.appearance == "dark"
    save.assert_called_once()
    assert window._toggle_appearance_action.text() == "Helles Design"
    window._toggle_appearance_action.trigger()
    assert not theme.is_dark()
    assert window._config.appearance == "light"


def test_system_follows_colour_scheme_change(qtbot, connection):
    window = _make_window(connection, config=Config(appearance="system"))
    app = QApplication.instance()

    # Die offscreen-Plattform meldet keinen Wechsel selbst: Signal des Desktops simulieren.
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert theme.is_dark()
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert not theme.is_dark()
    # Fenster wirklich löschen, damit es für spätere Tests nicht mehr auf das Signal hört.
    shiboken6.delete(window)


def test_fixed_appearance_ignores_colour_scheme_change(qtbot, connection):
    window = _make_window(connection, config=Config(appearance="light"))
    qtbot.addWidget(window)

    QApplication.instance().styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)

    assert not theme.is_dark()


def test_theme_change_reapplies_icons(qtbot, connection):
    window = _make_window(connection, config=Config(appearance="light"))
    qtbot.addWidget(window)
    button = window._layout.chrome.refresh_button
    before = button.icon().pixmap(16, 16).toImage()

    window._apply_settings_change(Config(appearance="dark"))

    assert button.icon().pixmap(16, 16).toImage() != before


def test_theme_changed_signal_is_emitted(qtbot):
    app = QApplication.instance()
    with qtbot.waitSignal(theme.signals.changed, timeout=1000):
        theme.apply_theme(app, dark=True)


def test_resolve_dark():
    app = QApplication.instance()
    assert theme.resolve_dark("dark", app) is True
    assert theme.resolve_dark("light", app) is False
