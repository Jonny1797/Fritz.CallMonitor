"""Wiedergabe einer Anrufbeantworter-Nachricht, geteilt von Personenverlauf und Panel.

Abspielen holt das Audio im Hintergrund von der Box (das markiert die Nachricht dort als
gelesen), zieht den Gelesen-Stand lokal nach und spielt über QMediaPlayer. Gelöscht wird hier
nie. Die Oberfläche (Blase bzw. Panel) hängt sich nur an die Signale."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from fritz_callhistory.db.repository import VoicemailMessageRecord, VoicemailRepository
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.sync.box_gateway import BoxGateway
from fritz_callhistory.sync.history import entries, mark_person_seen

AUDIO_KEY = "voicemail-audio"
MARK_READ_KEY_PREFIX = "voicemail-mark-read:"

# Als Fabrik, damit Tests einen Ersatz ohne echtes FFmpeg-Backend einsetzen können.
make_media_player = QMediaPlayer


def mark_person_opened(
    connection: sqlite3.Connection,
    person_key: str,
    background_tasks: BackgroundTasks,
    gateway: BoxGateway,
    context: QObject,
    on_marked_read: Callable[[], None],
    on_error: Callable[[str], None],
) -> None:
    """Öffnen einer Person: "gesehen bis" jetzt; ihre neuen Nachrichten auch auf der Box gelesen.

    Eigener Schlüssel je Person: öffnet man eine zweite Person, solange die erste noch
    markiert wird, werden deren Nachrichten trotzdem markiert. *on_marked_read* läuft nach
    dem lokalen Nachziehen (Zähler aktualisieren), *on_error* bekommt den Meldungstext."""
    mark_person_seen(connection, person_key)
    new_messages = [
        e.voicemail
        for e in entries(connection, person_key)
        if e.voicemail is not None and e.voicemail.is_new
    ]
    if not new_messages or not gateway.has_credentials:
        return
    repo = VoicemailRepository(connection)

    def done(_result: object) -> None:
        for message in new_messages:
            repo.mark_read_locally(message.id)
        on_marked_read()

    def mark_all() -> None:
        for message in new_messages:
            gateway.voicemail_mark_read(message)

    background_tasks.start(
        mark_all,
        context,
        done,
        lambda error: on_error(f"Markieren fehlgeschlagen: {error}"),
        key=MARK_READ_KEY_PREFIX + person_key,
    )


class VoicemailPlayer(QObject):
    # Nur solange eine Nachricht geladen ist (playing_id gesetzt).
    position_changed = Signal(int)
    duration_changed = Signal(int)
    # True nur, wenn die geladene Nachricht gerade läuft.
    playing_changed = Signal(bool)
    # Audio geladen und lokal als gelesen markiert; direkt danach startet die Wiedergabe.
    loaded = Signal(object)
    # "Lade Nachricht …", "" (fertig) oder eine Fehlermeldung.
    status_changed = Signal(str)

    def __init__(
        self,
        repo: VoicemailRepository,
        background_tasks: BackgroundTasks,
        gateway: BoxGateway,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._background_tasks = background_tasks
        self._gateway = gateway
        self._playing_id: int | None = None
        self._audio_bytes: QByteArray | None = None
        self._audio_buffer: QBuffer | None = None
        self.player = make_media_player(self)
        self._audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self._audio_output)
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_state_changed)

    @property
    def playing_id(self) -> int | None:
        return self._playing_id

    def position(self) -> int:
        return self.player.position()

    def duration(self) -> int:
        return self.player.duration()

    def is_playing(self) -> bool:
        return self.player.isPlaying()

    def seek(self, position_ms: int) -> None:
        self.player.setPosition(position_ms)

    def stop(self) -> None:
        self.player.stop()
        self._playing_id = None

    def toggle(
        self,
        message: VoicemailMessageRecord,
        still_wanted: Callable[[VoicemailMessageRecord], bool] | None = None,
    ) -> None:
        """Pause/Fortsetzen der geladenen Nachricht, sonst Audio laden und abspielen.

        *still_wanted* entscheidet nach dem Laden, ob die Nachricht noch die gewählte ist."""
        # source() ist bei einem QIODevice-Quellgerät immer leer - daher sourceDevice().
        if message.id == self._playing_id and self.player.sourceDevice() is not None:
            if self.player.isPlaying():
                self.player.pause()
            else:
                self.player.play()
            return
        if not self._gateway.has_credentials or self._background_tasks.is_running(AUDIO_KEY):
            return
        started = self._background_tasks.start(
            lambda: self._gateway.voicemail_audio(message),
            self,
            lambda data: self._on_audio_ready(message, data, still_wanted),
            lambda error: self.status_changed.emit(f"Abspielen fehlgeschlagen: {error}"),
            key=AUDIO_KEY,
        )
        if started:
            self.status_changed.emit("Lade Nachricht …")

    def _on_audio_ready(
        self,
        message: VoicemailMessageRecord,
        data: bytes,
        still_wanted: Callable[[VoicemailMessageRecord], bool] | None,
    ) -> None:
        self.status_changed.emit("")
        if still_wanted is not None and not still_wanted(message):
            return  # inzwischen eine andere Nachricht gewählt
        # Die Box hat die Nachricht beim Abspielen als gelesen markiert - lokal nachziehen.
        self._repo.mark_read_locally(message.id)
        self._playing_id = message.id
        self._audio_bytes = QByteArray(data)
        self._audio_buffer = QBuffer(self)
        self._audio_buffer.setData(self._audio_bytes)
        self._audio_buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self.player.setSourceDevice(self._audio_buffer)
        self.loaded.emit(message)
        self.player.play()

    def _on_position_changed(self, position: int) -> None:
        if self._playing_id is not None:
            self.position_changed.emit(position)

    def _on_duration_changed(self, duration: int) -> None:
        if self._playing_id is not None:
            self.duration_changed.emit(duration)

    def _on_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        self.playing_changed.emit(
            self._playing_id is not None and state == QMediaPlayer.PlaybackState.PlayingState
        )
