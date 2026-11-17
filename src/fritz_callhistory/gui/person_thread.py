"""Verlauf einer Person als Chat-Faden: eingehende Anrufe links, ausgehende rechts,
verpasste/abgelehnte als zentrierte Hinweise, Nachrichten als Blasen mit Player."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QTimer, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.db.repository import VoicemailMessageRecord, VoicemailRepository
from fritz_callhistory.fritz import call_types
from fritz_callhistory.fritz.exceptions import FritzBoxError
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog
from fritz_callhistory.gui.models import _format_duration, port_device_display
from fritz_callhistory.sync.box_gateway import BoxGateway
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.sync.history import (
    HistoryEntry,
    HistoryFilter,
    entries,
    mark_person_seen,
    person_header,
)
from fritz_callhistory.sync.normalize import format_number_display
from fritz_callhistory.sync.telefonbuch import Telefonbuch

_AUDIO_KEY = "voicemail-audio"
_ACTION_KEY = "voicemail-action"
_MARK_READ_KEY = "voicemail-mark-read"
# Ungesehene Einträge: Umrandung (Blase) bzw. umrandeter, fetter Hinweis
_UNSEEN_STYLE = "border: 1px solid #d08000; border-radius: 6px; padding: 2px 6px; font-weight: bold;"
_UNSEEN_BUBBLE_STYLE = "_VoicemailBubble { border: 2px solid #d08000; border-radius: 6px; }"

_NUMBER_TYPE_LABELS = {
    "home": "Privat",
    "mobile": "Mobil",
    "work": "Geschäftlich",
    "fax_work": "Fax",
    "other": "Sonstige",
}


def _format_ms(milliseconds: int) -> str:
    minutes, seconds = divmod(milliseconds // 1000, 60)
    return f"{minutes}:{seconds:02d}"


def _parse(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def day_label(day: date, today: date | None = None) -> str:
    today = today or date.today()
    if day == today:
        return "Heute"
    if day == today - timedelta(days=1):
        return "Gestern"
    return day.strftime("%d.%m.%Y")


class _VoicemailBubble(QFrame):
    """Nachrichten-Blase; Wiedergabe-Steuerung wird vom Faden angesteuert."""

    play_clicked = Signal(object)
    delete_clicked = Signal(object)
    seek_requested = Signal(int)

    def __init__(self, message: VoicemailMessageRecord, when: str) -> None:
        super().__init__()
        self.message = message
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.play_button = QPushButton("▶")
        self.play_button.clicked.connect(lambda: self.play_clicked.emit(message))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setEnabled(False)
        self.slider.sliderMoved.connect(self.seek_requested)
        self.position_label = QLabel("0:00 / 0:00")
        self.delete_button = QPushButton("Löschen")
        self.delete_button.clicked.connect(lambda: self.delete_clicked.emit(message))
        title = QLabel(f"Anrufbeantworter · {when}" + (" · neu" if message.is_new else ""))
        if message.is_new:
            font = title.font()
            font.setBold(True)
            title.setFont(font)
        row = QHBoxLayout()
        row.addWidget(self.play_button)
        row.addWidget(self.slider, 1)
        row.addWidget(self.position_label)
        row.addWidget(self.delete_button)
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addLayout(row)


class PersonThread(QWidget):
    call_requested = Signal(str)
    reset_filter_requested = Signal()
    # Die Person wurde geöffnet und als gesehen markiert (Zähler in den Anordnungen aktualisieren).
    person_seen = Signal()
    # Neue Nachrichten der Person sind auf der Box (und lokal) als gelesen markiert.
    messages_marked_read = Signal()
    # Ein Telefonbuch-Kontakt wurde angelegt, geändert oder gelöscht (Namen sind aktualisiert).
    # Der Schlüssel ist die Person, die danach angezeigt wird.
    contact_changed = Signal(str)

    def __init__(
        self,
        connection: sqlite3.Connection,
        background_tasks: BackgroundTasks,
        gateway: BoxGateway,
    ) -> None:
        super().__init__()
        self._conn = connection
        self._voicemail_repo = VoicemailRepository(connection)
        self._background_tasks = background_tasks
        self._gateway = gateway
        self._person_key: str | None = None
        self._header = None
        self._playing_id: int | None = None
        self._bubbles: dict[int, _VoicemailBubble] = {}
        self._audio_bytes: QByteArray | None = None
        self._audio_buffer: QBuffer | None = None

        self._player = QMediaPlayer(self)
        self._audio_output = QAudioOutput(self)
        self._player.setAudioOutput(self._audio_output)
        self._player.positionChanged.connect(self._on_position_changed)
        self._player.durationChanged.connect(self._on_duration_changed)
        self._player.playbackStateChanged.connect(self._on_state_changed)

        self._title = QLabel()
        font = self._title.font()
        font.setBold(True)
        font.setPointSize(font.pointSize() + 3)
        self._title.setFont(font)
        self._notes = QLabel()
        self._notes.setWordWrap(True)
        self._numbers = QLabel()
        self._call_row = QHBoxLayout()
        self._call_buttons: list[QPushButton] = []
        self.edit_button = QPushButton("Bearbeiten")
        self.edit_button.clicked.connect(self._on_edit_clicked)
        self.delete_contact_button = QPushButton("Löschen")
        self.delete_contact_button.clicked.connect(self._on_delete_contact_clicked)
        self.save_contact_button = QPushButton("Als Kontakt speichern")
        self.save_contact_button.clicked.connect(self._on_save_contact_clicked)
        self._call_row.addStretch()
        for button in (self.edit_button, self.delete_contact_button, self.save_contact_button):
            self._call_row.addWidget(button)
        self.status_label = QLabel()
        self._filter = HistoryFilter()
        self.filter_note = QLabel()
        self.filter_reset_button = QPushButton("Filter zurücksetzen")
        self.filter_reset_button.clicked.connect(self.reset_filter_requested)
        self._filter_row = QWidget()
        filter_layout = QHBoxLayout(self._filter_row)
        filter_layout.setContentsMargins(0, 0, 0, 0)
        filter_layout.addWidget(self.filter_note)
        filter_layout.addWidget(self.filter_reset_button)
        filter_layout.addStretch()
        self._filter_row.hide()

        self._items = QVBoxLayout()
        self._items.addStretch()
        body = QWidget()
        body.setLayout(self._items)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setWidget(body)

        layout = QVBoxLayout(self)
        layout.addWidget(self._title)
        layout.addWidget(self._numbers)
        layout.addWidget(self._notes)
        layout.addLayout(self._call_row)
        layout.addWidget(self._filter_row)
        layout.addWidget(self._scroll, 1)
        layout.addWidget(self.status_label)

    @property
    def person_key(self) -> str | None:
        return self._person_key

    def show_person(self, person_key: str) -> None:
        if person_key != self._person_key:
            self._player.stop()
            self._playing_id = None
        self._person_key = person_key
        self.reload()
        # Erst nach dem Aufbau markieren: der Verlauf zeigt so noch, was neu war.
        self._mark_person_seen(person_key)

    def _mark_person_seen(self, person_key: str) -> None:
        """Öffnen einer Person: "gesehen bis" jetzt; neue Nachrichten auch auf der Box gelesen."""
        mark_person_seen(self._conn, person_key)
        new_messages = [
            e.voicemail
            for e in entries(self._conn, person_key)
            if e.voicemail is not None and e.voicemail.is_new
        ]
        if new_messages and self._gateway.has_credentials:
            self._background_tasks.start(
                lambda: [self._gateway.voicemail_mark_read(m) for m in new_messages],
                self,
                lambda _result: self._on_marked_read(new_messages),
                lambda error: self.status_label.setText(f"Markieren fehlgeschlagen: {error}"),
                key=_MARK_READ_KEY,
            )
        self.person_seen.emit()

    def _on_marked_read(self, messages: list[VoicemailMessageRecord]) -> None:
        for message in messages:
            self._voicemail_repo.mark_read_locally(message.id)
        self.person_seen.emit()
        self.messages_marked_read.emit()

    def set_filter(self, flt: HistoryFilter) -> None:
        """Datum und Art des Filters begrenzen den Verlauf; der Suchtext gilt nur der Liste."""
        self._filter = flt
        self.reload()

    def _filter_description(self) -> str:
        parts = []
        if self._filter.date_from or self._filter.date_to:
            start = self._filter.date_from.strftime("%d.%m.%Y") if self._filter.date_from else "…"
            end = self._filter.date_to.strftime("%d.%m.%Y") if self._filter.date_to else "…"
            parts.append(f"{start} – {end}")
        kinds = {"new": "Neu", "missed": "Verpasst", "voicemail": "AB"}
        if self._filter.kind in kinds:
            parts.append(kinds[self._filter.kind])
        return " · ".join(parts)

    def reload(self) -> None:
        if self._person_key is None:
            return
        header = person_header(self._conn, self._person_key)
        self._title.setText(header.label)
        self._numbers.setText(
            "   ".join(
                f"{format_number_display(n)}"
                + (f" ({_NUMBER_TYPE_LABELS.get(t, t)})" if t else "")
                for n, t in header.numbers
            )
        )
        self._notes.setText(header.notes or "")
        self._notes.setVisible(bool(header.notes))
        self._rebuild_call_buttons(header.numbers)
        self._header = header
        is_contact = header.key.startswith("c") and header.key[1:].isdigit()
        self.edit_button.setVisible(is_contact)
        self.delete_contact_button.setVisible(is_contact)
        self.save_contact_button.setVisible(not is_contact and bool(header.numbers))
        description = self._filter_description()
        self.filter_note.setText(f"Gefiltert: {description} ·" if description else "")
        self._filter_row.setVisible(bool(description))
        self._rebuild_items(entries(self._conn, self._person_key, self._filter))
        QTimer.singleShot(0, self._scroll_to_end)

    def _rebuild_call_buttons(self, numbers: list[tuple[str, str | None]]) -> None:
        for button in self._call_buttons:
            self._call_row.removeWidget(button)
            button.deleteLater()
        self._call_buttons = []
        for number, number_type in numbers:
            if len(numbers) > 1 and number_type:
                text = f"{_NUMBER_TYPE_LABELS.get(number_type, number_type)} anrufen"
            else:
                text = "Anrufen"
            button = QPushButton(text)
            button.setToolTip(format_number_display(number))
            button.clicked.connect(lambda _=False, n=number: self.call_requested.emit(n))
            self._call_row.insertWidget(len(self._call_buttons), button)
            self._call_buttons.append(button)

    # Telefonbuch-Kontakte: jeder Schreibzugriff läuft über Telefonbuch
    def _contact_id(self) -> int | None:
        key = self._person_key or ""
        return int(key[1:]) if key.startswith("c") and key[1:].isdigit() else None

    def _finish_contact_change(self, person_key: str) -> None:
        CallerDirectory.for_connection(self._conn).refresh_names()
        self._person_key = person_key or None
        if self._person_key is None:
            self._title.setText("")
            self._clear_items()
        else:
            self.reload()
        self.contact_changed.emit(person_key)

    def _on_edit_clicked(self) -> None:
        contact_id = self._contact_id()
        telefonbuch = Telefonbuch(self._conn)
        existing = telefonbuch.get(contact_id) if contact_id is not None else None
        if existing is None:
            return
        dialog = ContactEditDialog(existing=existing, parent=self)
        if dialog.exec() != ContactEditDialog.DialogCode.Accepted:
            return
        telefonbuch.update(contact_id, dialog.contact_draft())
        self._finish_contact_change(f"c{contact_id}")

    def _on_save_contact_clicked(self) -> None:
        if not self._header.numbers:
            return
        number = self._header.numbers[0][0]
        dialog = ContactEditDialog(prefill_number=number, parent=self)
        if dialog.exec() != ContactEditDialog.DialogCode.Accepted:
            return
        telefonbuch = Telefonbuch(self._conn)
        new_id = telefonbuch.create(dialog.contact_draft())
        owner = telefonbuch.find_by_number(number)
        self._finish_contact_change(f"c{owner.id if owner else new_id}")

    def _on_delete_contact_clicked(self) -> None:
        contact_id = self._contact_id()
        telefonbuch = Telefonbuch(self._conn)
        contact = telefonbuch.get(contact_id) if contact_id is not None else None
        if contact is None:
            return
        answer = QMessageBox.question(
            self,
            "Kontakt löschen",
            f"'{contact.display_name}' wirklich löschen?\n"
            "Der Verlauf bleibt erhalten und wird danach nach Nummer angezeigt.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        numbers = [n.number_normalized for n in contact.numbers]
        telefonbuch.delete(contact_id)
        self._finish_contact_change(f"n{numbers[0]}" if numbers else "")

    def _clear_items(self) -> None:
        while self._items.count() > 1:
            item = self._items.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._bubbles = {}

    def _rebuild_items(self, history: list[HistoryEntry]) -> None:
        self._clear_items()
        last_day: date | None = None
        position = 0
        for entry in history:
            when = _parse(entry.date)
            if when is not None and when.date() != last_day:
                last_day = when.date()
                separator = QLabel(day_label(last_day))
                separator.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self._items.insertWidget(position, separator)
                position += 1
            self._items.insertWidget(position, self._entry_widget(entry, when))
            position += 1
        bubble = self._bubbles.get(self._playing_id) if self._playing_id is not None else None
        if bubble is not None:
            self._bind_player_to(bubble)

    def _entry_widget(self, entry: HistoryEntry, when: datetime | None) -> QWidget:
        clock = when.strftime("%H:%M") if when else entry.date
        if entry.voicemail is not None:
            bubble = _VoicemailBubble(entry.voicemail, clock)
            if entry.unseen:
                bubble.setStyleSheet(_UNSEEN_BUBBLE_STYLE)
            bubble.play_clicked.connect(self._on_play_clicked)
            bubble.delete_clicked.connect(self._on_delete_clicked)
            bubble.seek_requested.connect(self._player.setPosition)
            self._bubbles[entry.voicemail.id] = bubble
            return bubble
        call_type = entry.call_type or 0
        kind = call_types.display(call_type)
        if call_types.is_outgoing(call_type) or call_type == call_types.CallType.INCOMING:
            text = f"{kind} · {_format_duration(entry.duration_seconds)} · {clock}"
            device = port_device_display(entry.device, None)
            if device != "-":
                text += f" · {device}"
            label = QLabel(text)
            if entry.unseen:
                label.setStyleSheet(_UNSEEN_STYLE)
            row = QWidget()
            box = QHBoxLayout(row)
            if call_types.is_outgoing(call_type):
                box.addStretch()
                box.addWidget(label)
            else:
                box.addWidget(label)
                box.addStretch()
            return row
        note = QLabel(f"{kind} · {clock}")
        if entry.unseen:
            note.setStyleSheet(_UNSEEN_STYLE)
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return note

    def _scroll_to_end(self) -> None:
        bar = self._scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    # Anrufbeantworter: Abspielen (markiert auf der Box als gelesen, löscht nie)
    def _on_play_clicked(self, message: VoicemailMessageRecord) -> None:
        if message.id == self._playing_id and self._player.source().isValid():
            if self._player.isPlaying():
                self._player.pause()
            else:
                self._player.play()
            return
        if not self._gateway.has_credentials or self._background_tasks.is_running(_AUDIO_KEY):
            return
        started = self._background_tasks.start(
            lambda: self._gateway.voicemail_audio(message),
            self,
            lambda data: self._on_audio_ready(message, data),
            lambda error: self.status_label.setText(f"Abspielen fehlgeschlagen: {error}"),
            key=_AUDIO_KEY,
        )
        if started:
            self.status_label.setText("Lade Nachricht …")

    def _on_audio_ready(self, message: VoicemailMessageRecord, data: bytes) -> None:
        self.status_label.setText("")
        # Die Box hat die Nachricht beim Abspielen als gelesen markiert - lokal sofort nachziehen.
        self._voicemail_repo.mark_read_locally(message.id)
        self._playing_id = message.id
        self._audio_bytes = QByteArray(data)
        self._audio_buffer = QBuffer(self)
        self._audio_buffer.setData(self._audio_bytes)
        self._audio_buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self._player.setSourceDevice(self._audio_buffer)
        self.reload()
        self._player.play()

    def _bind_player_to(self, bubble: _VoicemailBubble) -> None:
        bubble.slider.setRange(0, self._player.duration())
        bubble.slider.setValue(self._player.position())
        bubble.slider.setEnabled(True)
        self._update_position_label(bubble)
        playing = self._player.isPlaying()
        bubble.play_button.setText("⏸" if playing else "▶")

    def _current_bubble(self) -> _VoicemailBubble | None:
        return self._bubbles.get(self._playing_id) if self._playing_id is not None else None

    def _update_position_label(self, bubble: _VoicemailBubble) -> None:
        bubble.position_label.setText(
            f"{_format_ms(self._player.position())} / {_format_ms(self._player.duration())}"
        )

    def _on_position_changed(self, position: int) -> None:
        bubble = self._current_bubble()
        if bubble is not None:
            bubble.slider.setValue(position)
            self._update_position_label(bubble)

    def _on_duration_changed(self, duration: int) -> None:
        bubble = self._current_bubble()
        if bubble is not None:
            bubble.slider.setRange(0, duration)
            self._update_position_label(bubble)

    def _on_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        bubble = self._current_bubble()
        if bubble is not None:
            playing = state == QMediaPlayer.PlaybackState.PlayingState
            bubble.play_button.setText("⏸" if playing else "▶")

    # Anrufbeantworter: Löschen nur über die Schaltfläche, nach Bestätigung
    def _on_delete_clicked(self, message: VoicemailMessageRecord) -> None:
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
        if message.id == self._playing_id:
            self._player.stop()
            self._playing_id = None
        self._voicemail_repo.delete(message.id)
        self.reload()

    def _on_delete_failed(self, error: FritzBoxError) -> None:
        self.status_label.setText(f"Löschen fehlgeschlagen: {error}")
