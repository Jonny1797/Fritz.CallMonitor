"""Anzeige eines laufenden Live-Anrufs (Klingelt / Verbunden) mit Name, Nummer, Zustand und
tickender Dauer. Beide Anordnungen nutzen sie: als grüne Leiste ("Drei Spalten") und als
schwebende Karte ("Personen"). Reine Anzeige, es gibt keine Annehmen-Aktion."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from fritz_callhistory.gui.live_calls import LiveCallState
from fritz_callhistory.sync.caller_directory import CallerDirectory, CallerIdentity
from fritz_callhistory.sync.history import person_key_of
from fritz_callhistory.gui.format import format_duration
from fritz_callhistory.sync.normalize import format_number_display

_STATE_TEXT = {LiveCallState.RINGING: "Klingelt", LiveCallState.CONNECTED: "Verbunden"}
# "Gespräch läuft" erst nach dem Annehmen - solange es klingelt, ist es noch keins.
_HEADLINE_TEXT = {
    LiveCallState.RINGING: "Eingehender Anruf",
    LiveCallState.CONNECTED: "Gespräch läuft",
}


@dataclass
class _Running:
    identity: CallerIdentity
    number: str
    started: datetime
    state: LiveCallState = LiveCallState.RINGING


class RunningCallDisplay(QFrame):
    # Schlüssel der Person, deren Anruf angeklickt wurde
    person_requested = Signal(str)

    def __init__(
        self,
        connection: sqlite3.Connection,
        floating: bool = False,
        now_provider: Callable[[], datetime] = datetime.now,
    ) -> None:
        super().__init__()
        self._directory = CallerDirectory.for_connection(connection)
        self._now_provider = now_provider
        self._calls: dict[str, _Running] = {}
        self.setObjectName("runningCall")
        # Aussehen kommt aus dem Theme (#runningCall, Eigenschaft "floating").
        self.setProperty("floating", floating)
        self.live_dot = QLabel()
        self.live_dot.setObjectName("liveDot")
        self.live_dot.setFixedSize(9, 9)
        self.headline_label = QLabel("Gespräch läuft")
        self.headline_label.setObjectName("liveHeadline")
        self.label = QLabel()
        self.state_label = QLabel()
        self.duration_label = QLabel()
        self.duration_label.setObjectName("liveTimer")
        self.open_button = QPushButton("Verlauf öffnen")
        self.open_button.setProperty("size", "small")
        self.open_button.clicked.connect(self._request_person)
        self.label.setObjectName("liveName")
        self.state_label.setObjectName("liveState")
        row = QHBoxLayout(self)
        if floating:
            # Schwebende Karte ("Personen"): Punkt | "Gespräch läuft" über dem Namen | Timer | Öffnen.
            self.open_button.setText("Öffnen")
            row.setContentsMargins(14, 12, 14, 12)
            row.setSpacing(12)
            headline_row = QHBoxLayout()
            headline_row.setSpacing(6)
            headline_row.addWidget(self.headline_label)
            headline_row.addWidget(self.state_label)
            headline_row.addStretch()
            block = QVBoxLayout()
            block.setSpacing(0)
            block.addLayout(headline_row)
            block.addWidget(self.label)
            row.addWidget(self.live_dot)
            row.addLayout(block, 1)
            row.addWidget(self.duration_label)
            row.addWidget(self.open_button)
        else:
            row.setContentsMargins(14, 8, 14, 8)
            row.setSpacing(12)
            row.addWidget(self.live_dot)
            row.addWidget(self.headline_label)
            row.addWidget(self.label, 1)
            row.addWidget(self.state_label)
            row.addWidget(self.duration_label)
            row.addWidget(self.open_button)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._refresh)
        self.hide()

    # Zustand
    def ring(self, connection_id: str, caller_number: str, at: datetime | None = None) -> None:
        self._calls[connection_id] = _Running(
            identity=self._directory.identify(caller_number),
            number=caller_number,
            started=at or self._now_provider(),
        )
        self._update()

    def connected(self, connection_id: str, at: datetime | None = None) -> None:
        call = self._calls.get(connection_id)
        if call is not None:
            call.state = LiveCallState.CONNECTED
            call.started = at or self._now_provider()
            self._update()

    def disconnected(self, connection_id: str) -> None:
        if self._calls.pop(connection_id, None) is not None:
            self._update()

    def clear(self) -> None:
        self._calls.clear()
        self._update()

    def refresh_names(self) -> None:
        for call in self._calls.values():
            call.identity = self._directory.identify(call.number)
        self._refresh()

    # Anzeige
    def _current(self) -> _Running | None:
        # Verbundene Anrufe vor klingelnden, sonst der jüngste.
        if not self._calls:
            return None
        return max(
            self._calls.values(),
            key=lambda c: (c.state is LiveCallState.CONNECTED, c.started),
        )

    def _update(self) -> None:
        if self._current() is None:
            self._timer.stop()
            self.hide()
            return
        self._refresh()
        self._timer.start()
        self.show()

    def _refresh(self) -> None:
        call = self._current()
        if call is None:
            return
        number = format_number_display(call.identity.number) or ""
        text = call.identity.label()
        if call.identity.name and number:
            text = f"{text}  {number}"
        self.label.setText(text)
        self.headline_label.setText(_HEADLINE_TEXT[call.state])
        self.state_label.setText(_STATE_TEXT[call.state])
        elapsed = int((self._now_provider() - call.started).total_seconds())
        self.duration_label.setText(format_duration(elapsed))

    def _request_person(self) -> None:
        call = self._current()
        if call is not None:
            self.person_requested.emit(person_key_of(call.identity))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._request_person()
        super().mousePressEvent(event)
