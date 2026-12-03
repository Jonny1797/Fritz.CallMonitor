"""Anrufbeantworter-Panel (Detailbereich): Abspielen, Löschen, Fehler."""

import threading

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

from fritz_callhistory.db.repository import VoicemailRepository
from fritz_callhistory.fritz.exceptions import FritzBoxConnectionError, FritzBoxError
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.voicemail_panel import VoicemailPanel
from tests.fakes import FakeGateway


def _insert(connection, **overrides):
    defaults = dict(
        tam_index=0,
        box_path="/p",
        caller_number="+491712345678",
        called_number="+4969123456",
        message_date="2026-06-01T10:00:00",
        duration_seconds=4,
        raw_name="Georg",
        is_new=True,
    )
    defaults.update(overrides)
    VoicemailRepository(connection).insert_or_update(**defaults)
    return VoicemailRepository(connection).list_messages()[0]


def _panel(qtbot, connection, **handlers):
    """Ein Handler None steht für "keine Zugangsdaten"."""
    gateway = FakeGateway(
        handlers={k: v for k, v in handlers.items() if v is not None},
        has_credentials=all(v is not None for v in handlers.values()),
    )
    tasks = BackgroundTasks()
    panel = VoicemailPanel(connection, tasks, gateway)
    tasks.setParent(panel)
    qtbot.addWidget(panel)
    panel.set_message(_insert(connection))
    return panel, tasks


def _idle(tasks, key):
    return lambda: not tasks.is_running(key)


def _yes(mocker):
    mocker.patch(
        "fritz_callhistory.gui.voicemail_panel.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Yes,
    )


def test_play_fetches_audio_and_marks_read_locally(qtbot, connection):
    panel, tasks = _panel(qtbot, connection, voicemail_audio=lambda m: b"RIFF...")

    with qtbot.waitSignal(panel.read_changed, timeout=2000):
        panel.play()
    qtbot.waitUntil(_idle(tasks, "voicemail-audio"), timeout=2000)

    assert panel._voicemail_player.player.sourceDevice() is not None
    assert VoicemailRepository(connection).list_messages()[0].is_new is False


def test_play_starts_the_player_with_the_loaded_audio(qtbot, connection):
    panel, tasks = _panel(qtbot, connection, voicemail_audio=lambda m: b"RIFF...")

    panel.play()
    qtbot.waitUntil(lambda: panel.playing_id is not None, timeout=2000)

    assert panel._voicemail_player.player.play_calls == 1
    assert panel._voicemail_player.is_playing()
    assert panel.track.isEnabled()


def test_second_play_toggles_instead_of_fetching_the_audio_again(qtbot, connection):
    fetched = []
    panel, tasks = _panel(
        qtbot, connection, voicemail_audio=lambda m: fetched.append(m.id) or b"RIFF..."
    )
    panel.play()
    qtbot.waitUntil(lambda: panel.playing_id is not None, timeout=2000)
    qtbot.waitUntil(_idle(tasks, "voicemail-audio"), timeout=2000)

    panel.play()
    qtbot.wait(100)

    assert fetched == [panel.message.id]
    assert not tasks.is_running("voicemail-audio")


def test_play_does_nothing_without_credentials(qtbot, connection):
    panel, tasks = _panel(qtbot, connection, voicemail_audio=None)

    panel.play()

    assert not tasks.is_running("voicemail-audio")


def test_hung_audio_fetch_does_not_block_gui_thread(qtbot, connection):
    release = threading.Event()

    def hanging(message):
        release.wait(timeout=5)
        return b"RIFF..."

    panel, tasks = _panel(qtbot, connection, voicemail_audio=hanging)
    panel.play()
    ticked = []
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(lambda: ticked.append(True))
    timer.start(50)
    qtbot.waitUntil(lambda: bool(ticked), timeout=1000)

    assert tasks.is_running("voicemail-audio")
    panel.play()  # No-op, solange ein Abruf läuft
    release.set()
    qtbot.waitUntil(_idle(tasks, "voicemail-audio"), timeout=2000)


def test_play_shows_error_on_fetch_failure(qtbot, connection):
    def failing(message):
        raise FritzBoxConnectionError("Box nicht erreichbar")

    panel, tasks = _panel(qtbot, connection, voicemail_audio=failing)
    panel.play()
    qtbot.waitUntil(_idle(tasks, "voicemail-audio"), timeout=2000)

    assert "Box nicht erreichbar" in panel.status_label.text()
    assert VoicemailRepository(connection).list_messages()[0].is_new is True


def test_delete_asks_for_confirmation(qtbot, connection, mocker):
    mocker.patch(
        "fritz_callhistory.gui.voicemail_panel.QMessageBox.question",
        return_value=QMessageBox.StandardButton.No,
    )
    calls = []
    panel, tasks = _panel(qtbot, connection, voicemail_delete=lambda m: calls.append(m.id))

    panel.delete_button.click()
    qtbot.wait(50)

    assert calls == []
    assert len(VoicemailRepository(connection).list_messages()) == 1


def test_confirmed_delete_removes_locally_and_signals(qtbot, connection, mocker):
    _yes(mocker)
    panel, tasks = _panel(qtbot, connection, voicemail_delete=lambda m: None)

    with qtbot.waitSignal(panel.deleted, timeout=2000):
        panel.delete_button.click()

    assert VoicemailRepository(connection).list_messages() == []


def test_failed_delete_keeps_message_and_shows_error(qtbot, connection, mocker):
    _yes(mocker)

    def failing(message):
        raise FritzBoxError("kaputt")

    panel, tasks = _panel(qtbot, connection, voicemail_delete=failing)
    panel.delete_button.click()
    qtbot.waitUntil(lambda: "kaputt" in panel.status_label.text(), timeout=2000)

    assert len(VoicemailRepository(connection).list_messages()) == 1


def test_actions_do_not_start_once_quitting_has_begun(qtbot, connection, mocker):
    _yes(mocker)
    calls = []
    panel, tasks = _panel(
        qtbot,
        connection,
        voicemail_audio=lambda m: calls.append("audio") or b"x",
        voicemail_delete=lambda m: calls.append("delete"),
    )
    tasks.begin_quit()

    panel.play()
    panel.delete_button.click()
    qtbot.wait(100)

    assert calls == []
