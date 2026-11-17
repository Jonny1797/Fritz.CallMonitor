"""Detailbereich rechts in "Drei Spalten": Angaben zum gewählten Eintrag und darunter
der gesamte Verlauf der Person (Kopf mit "Anrufen" je Nummer inklusive)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from fritz_callhistory.db.repository import CallWithContact, VoicemailMessageRecord
from fritz_callhistory.fritz import call_types
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.live_calls import LiveCall
from fritz_callhistory.gui.person_thread import PersonThread
from fritz_callhistory.sync.box_gateway import BoxGateway
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.sync.history import person_key_of


def _when(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return value


def _duration(seconds: int | None) -> str:
    if seconds is None:
        return "–"
    minutes, secs = divmod(seconds, 60)
    return f"{minutes}:{secs:02d} min"


class DetailPane(QWidget):
    call_requested = Signal(str)

    def __init__(
        self,
        connection: sqlite3.Connection,
        background_tasks: BackgroundTasks,
        gateway: BoxGateway,
    ) -> None:
        super().__init__()
        self._directory = CallerDirectory.for_connection(connection)
        self.details_label = QLabel("Eintrag links auswählen.")
        self.details_label.setWordWrap(True)
        self.thread = PersonThread(connection, background_tasks, gateway)
        self.thread.call_requested.connect(self.call_requested)
        self.thread.hide()
        self.details_label.setContentsMargins(14, 12, 14, 0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.details_label)
        layout.addWidget(self.thread, 1)

    def _open_number(self, number: str | None) -> None:
        identity = self._directory.identify(number)
        self.thread.show()
        self.thread.show_person(person_key_of(identity))

    def show_person(self, person_key: str) -> None:
        self.details_label.setText("")
        self.details_label.hide()
        self.thread.show()
        self.thread.show_person(person_key)

    def show_call(self, call: CallWithContact | LiveCall) -> None:
        if isinstance(call, LiveCall):
            number = call.caller_number
            text = f"{call.display()}  ·  {_when(call.call_date)}"
        else:
            number = call_types.counterparty_number(
                call.call_type, call.caller_number, call.called_number
            )
            lines = [
                f"{call_types.display(call.call_type)}  ·  {_when(call.call_date)}",
                f"Dauer: {_duration(call.duration_seconds)}",
            ]
            if call.device:
                lines.append(f"Gerät: {call.device}")
            if call.port:
                lines.append(f"Anschluss: {call.port}")
            text = "\n".join(lines)
        self.details_label.setText(text)
        self.details_label.show()
        self._open_number(number)

    def show_voicemail(self, message: VoicemailMessageRecord) -> None:
        self.details_label.setText(
            f"Nachricht auf dem Anrufbeantworter  ·  {_when(message.message_date)}\n"
            f"Dauer: {_duration(message.duration_seconds)}"
        )
        self.details_label.show()
        self._open_number(message.caller_number)

    def reload(self) -> None:
        self.thread.reload()
