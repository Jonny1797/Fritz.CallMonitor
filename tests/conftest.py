import os
import sqlite3
import time

# Immer headless, auch wenn die Desktop-Sitzung QT_QPA_PLATFORM setzt (z. B. "wayland;xcb"):
# sonst öffnen die Tests echte Fenster, und ein kachelnder Fenstermanager ignoriert resize().
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest

from fritz_callhistory.db.schema import migrate


def close_main_windows() -> None:
    """Schliesst alle noch lebenden MainWindows, bevor ihre DB-Verbindung geschlossen wird.

    Tests, die ein Fenster ohne qtbot.addWidget bauen, würden es sonst samt ausstehendem
    Start-Sync in spätere Tests tragen (dort reload() auf geschlossener Verbindung); dasselbe
    gilt für Timer noch lebender Widgets."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from fritz_callhistory.gui.main_window import MainWindow

    if QApplication.instance() is None:
        return
    # Ausstehende Entprellungs-Timer (Suche: 250 ms) überleben sonst den Test und feuern
    # in einem späteren auf der dann geschlossenen Verbindung.
    for widget in QApplication.topLevelWidgets():
        for timer in widget.findChildren(QTimer):
            timer.stop()
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, MainWindow):
            # begin_quit verwirft ausstehende Callbacks; der Sync-Thread läuft nur aus.
            widget.background_tasks.begin_quit()
            widget.close()
    for _ in range(200):
        QApplication.processEvents()
        if all(
            w.background_tasks.is_idle()
            for w in QApplication.topLevelWidgets()
            if isinstance(w, MainWindow)
        ):
            break
        time.sleep(0.005)
    QApplication.processEvents()


@pytest.fixture
def connection():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    yield conn
    close_main_windows()
    conn.close()


@pytest.fixture(autouse=True)
def _no_real_call_monitor(mocker):
    """MainWindow startet den CallMonitor, sobald die Config eine Adresse hat - in Tests
    darf dabei keine echte Verbindung aufgebaut werden (Tests können erneut patchen)."""
    mocker.patch("fritz_callhistory.gui.main_window.CallMonitorThread")


@pytest.fixture(autouse=True)
def _no_desktop_portal(mocker):
    """Kein echter D-Bus in Tests: die Farbwahl des Entwickler-Desktops darf nicht
    durchschlagen (Tests können erneut patchen)."""
    mocker.patch("fritz_callhistory.gui.desktop_scheme._session_bus", return_value=None)


@pytest.fixture(autouse=True)
def _no_blocking_dialogs(monkeypatch):
    """Ein echter modaler Dialog blockiert den headless Testlauf, bis pytest-timeout ihn
    abbricht. Stattdessen schlägt der Test sofort mit dem Namen des Dialogs fehl. Tests
    patchen den Dialog, den sie erwarten (z. B. mocker.patch.object(SettingsDialog, "exec"))."""
    from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

    def blocked(name):
        def fail(*_args, **_kwargs):
            raise AssertionError(
                f"{name} würde den Test blockieren - im Test patchen "
                "(mocker.patch ...) statt den echten Dialog zu öffnen"
            )

        return fail

    monkeypatch.setattr(QDialog, "exec", blocked("QDialog.exec()"))
    monkeypatch.setattr(QMessageBox, "exec", blocked("QMessageBox.exec()"))
    for name in ("information", "warning", "critical", "question", "about"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(blocked(f"QMessageBox.{name}()")))
    for name in ("getOpenFileName", "getSaveFileName", "getExistingDirectory"):
        monkeypatch.setattr(QFileDialog, name, staticmethod(blocked(f"QFileDialog.{name}()")))


def has_window_focus(widget) -> bool:
    """True, wenn *widget* in seinem Fenster das Fokus-Widget ist.

    Anders als QWidget.hasFocus() hängt das nicht davon ab, dass die offscreen-Plattform
    das Fenster (asynchron) aktiviert hat - setFocus() merkt sich das Ziel sofort."""
    return widget.window().focusWidget() is widget


@pytest.fixture(autouse=True)
def _fake_media_player(mocker):
    """Kein echtes FFmpeg-Backend in Tests (sporadischer Absturz im Decoder-Thread)."""
    from tests.fakes import FakeMediaPlayer

    mocker.patch("fritz_callhistory.gui.voicemail_player.make_media_player", FakeMediaPlayer)
