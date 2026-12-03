"""Panel zur gewählten Nachricht im Detailbereich (.panel im Mockup): Titel, Player,
Hinweis und "Auf der Fritz!Box löschen".

Das Panel besitzt Wiedergabe (QMediaPlayer) und Löschen: Abspielen markiert die Nachricht auf
der Box als gelesen, löscht aber nie; Löschen fragt nach und löscht auch auf der Box."""

from __future__ import annotations

import sqlite3

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from fritz_callhistory.db.repository import VoicemailMessageRecord, VoicemailRepository
from fritz_callhistory.errors import AppError
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.format import format_ms, format_when
from fritz_callhistory.gui.thread_items import ProgressTrack
from fritz_callhistory.gui.voicemail_player import VoicemailPlayer
from fritz_callhistory.gui.widgets import StatusLabel, section_title
from fritz_callhistory.sync.box_gateway import BoxGateway

_ACTION_KEY = "voicemail-action"

NOTE_TEXT = (
    "Abspielen markiert die Nachricht auch auf der Fritz!Box als gelesen. "
    "Sie bleibt gespeichert, bis du sie löschst."
)


class VoicemailPanel(QFrame):
    # Die Nachricht wurde abgespielt (lokal als gelesen markiert): Listen neu laden.
    read_changed = Signal()
    status_label: StatusLabel  # vor der Zuweisung schon in einem Lambda benutzt
    # Die Nachricht ist auf der Box und lokal gelöscht.
    deleted = Signal(object)

    def __init__(
        self,
        connection: sqlite3.Connection,
        background_tasks: BackgroundTasks,
        gateway: BoxGateway,
    ) -> None:
        super().__init__()
        self.setObjectName("panel")
        self._repo = VoicemailRepository(connection)
        self._background_tasks = background_tasks
        self._gateway = gateway
        self.message: VoicemailMessageRecord | None = None
        self._playing = False

        self._voicemail_player = VoicemailPlayer(self._repo, background_tasks, gateway, self)
        self._voicemail_player.position_changed.connect(self._on_position_changed)
        self._voicemail_player.duration_changed.connect(self._on_duration_changed)
        self._voicemail_player.playing_changed.connect(self._set_playing)
        self._voicemail_player.loaded.connect(self._on_loaded)
        self._voicemail_player.status_changed.connect(lambda text: self.status_label.setText(text))

        self.title_label = section_title("")
        self.play_button = QPushButton()
        self.play_button.setObjectName("playButton")
        self.play_button.setFixedSize(30, 30)
        self.play_button.setIconSize(QSize(14, 14))
        self.play_button.clicked.connect(self._on_play_clicked)
        self.track = ProgressTrack()
        self.track.seek_requested.connect(self._voicemail_player.seek)
        self.position_label = QLabel("0:00 / 0:00")
        self.position_label.setFont(theme.mono_font(11))
        theme.set_role(self.position_label, "small")
        self.note_label = QLabel(NOTE_TEXT)
        self.note_label.setWordWrap(True)
        theme.set_role(self.note_label, "small")
        self.status_label = StatusLabel()
        self.delete_button = QPushButton("Auf der Fritz!Box löschen")
        self.delete_button.setProperty("variant", "danger")
        self.delete_button.clicked.connect(self._on_delete_clicked)
        self._apply_icons()
        theme.signals.changed.connect(self._apply_icons)

        player = QHBoxLayout()
        player.setSpacing(8)
        player.addWidget(self.play_button)
        player.addWidget(self.track, 1)
        player.addWidget(self.position_label)
        actions = QHBoxLayout()
        actions.addWidget(self.delete_button)
        actions.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(self.title_label)
        layout.addLayout(player)
        layout.addWidget(self.note_label)
        layout.addWidget(self.status_label)
        layout.addLayout(actions)

    @property
    def playing_id(self) -> int | None:
        return self._voicemail_player.playing_id

    def set_message(self, message: VoicemailMessageRecord | None) -> None:
        """Zeigt eine Nachricht; bei einer anderen als der laufenden stoppt die Wiedergabe."""
        if message is None or message.id != self.playing_id:
            self._voicemail_player.stop()
            self.track.setRange(0, 0)
            self.track.setValue(0)
            self.track.setEnabled(False)
        self.message = message
        self.status_label.setText("")
        if message is None:
            return
        self.title_label.setText(f"Nachricht vom {format_when(message.message_date)}")
        if message.id != self.playing_id:
            total = format_ms((message.duration_seconds or 0) * 1000)
            self.position_label.setText(f"0:00 / {total}")
            self._set_playing(False)

    def play(self) -> None:
        """Startet bzw. setzt die Wiedergabe der gezeigten Nachricht fort."""
        self._on_play_clicked()

    def stop(self) -> None:
        self._voicemail_player.stop()
        self._set_playing(False)

    def _apply_icons(self) -> None:
        self.play_button.setIcon(theme.icon("pause" if self._playing else "play", "surface", 14))
        self.delete_button.setIcon(theme.icon("trash", "missed", 14))

    def _set_playing(self, playing: bool) -> None:
        self._playing = playing
        self._apply_icons()
        self.play_button.setToolTip("Pause" if playing else "Abspielen")

    def _on_play_clicked(self) -> None:
        message = self.message
        if message is None:
            return
        self._voicemail_player.toggle(
            message, lambda loaded: self.message is not None and self.message.id == loaded.id
        )

    def _on_loaded(self, _message) -> None:
        self.track.setEnabled(True)
        self.track.setRange(0, self._voicemail_player.duration())
        self.read_changed.emit()

    def _update_position_label(self) -> None:
        self.position_label.setText(
            f"{format_ms(self._voicemail_player.position())} / "
            f"{format_ms(self._voicemail_player.duration())}"
        )

    def _on_position_changed(self, position: int) -> None:
        self.track.setValue(position)
        self._update_position_label()

    def _on_duration_changed(self, duration: int) -> None:
        self.track.setRange(0, duration)
        self._update_position_label()

    def _on_delete_clicked(self) -> None:
        message = self.message
        if message is None:
            return
        confirmed = QMessageBox.question(
            self,
            "Nachricht löschen",
            "Nachricht wirklich löschen?\n"
            "Dies löscht sie auch auf der Fritz!Box und kann nicht rückgängig "
            "gemacht werden.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirmed != QMessageBox.StandardButton.Yes:
            return
        if not self._gateway.has_credentials or self._background_tasks.is_running(_ACTION_KEY):
            return
        self._background_tasks.start(
            lambda: self._gateway.voicemail_delete(message),
            self,
            lambda _result: self._on_delete_succeeded(message),
            self._on_delete_failed,
            key=_ACTION_KEY,
        )

    def _on_delete_succeeded(self, message: VoicemailMessageRecord) -> None:
        if message.id == self.playing_id:
            self.stop()
        self._repo.delete(message.id)
        self.deleted.emit(message)

    def _on_delete_failed(self, error: AppError) -> None:
        self.status_label.setText(f"Löschen fehlgeschlagen: {error}")
