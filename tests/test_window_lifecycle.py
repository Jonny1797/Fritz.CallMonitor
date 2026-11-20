"""Ein vergessenes Fenster darf nach dem Test nicht auf eine geschlossene DB zugreifen.

Ursache der früheren Flakes: Tests, die ein MainWindow ohne qtbot.addWidget bauen, liessen
das Fenster samt singleShot(0, _trigger_sync) leben. Der Sync lief dann in einem späteren
Test an, dessen Ereignisschleife drehte, und rief reload() auf der längst geschlossenen
Verbindung des Vortests auf ("Cannot operate on a closed database")."""

import sqlite3

from fritz_callhistory.config import Config
from fritz_callhistory.db.schema import migrate
from fritz_callhistory.gui.main_window import MainWindow
from tests.conftest import close_main_windows
from tests.fakes import FakeGateway


def _bare_people_window(connection):
    config = Config(layout="people")
    return MainWindow(connection, config, FakeGateway(config, has_credentials=True))


def _fresh_connection():
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    migrate(conn)
    return conn


def test_forgotten_window_is_closed_before_its_connection(qtbot):
    conn = _fresh_connection()
    window = _bare_people_window(conn)  # bewusst ohne qtbot.addWidget

    close_main_windows()
    conn.close()
    qtbot.wait(150)  # Ereignisschleife drehen: der Start-Sync darf nichts mehr auslösen

    assert not window.isVisible()


def test_pending_search_debounce_does_not_fire_after_teardown(qtbot):
    conn = _fresh_connection()
    window = _bare_people_window(conn)
    window._layout.search_edit.setText("abc")  # startet den 250-ms-Timer

    close_main_windows()
    conn.close()
    qtbot.wait(400)

    assert not window.isVisible()
