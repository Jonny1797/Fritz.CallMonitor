"""Anordnung "Personen": links eine Seitenleiste mit Personen nach letzter Aktivität,
rechts der Verlauf der gewählten Person als Chat-Faden."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QStackedWidget

from fritz_callhistory.fritz import call_types
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.main_layout import MainLayout
from fritz_callhistory.gui.person_thread import PersonThread
from fritz_callhistory.sync.box_gateway import BoxGateway
from fritz_callhistory.sync.history import PersonSummary, people, person_header

_KEY_ROLE = Qt.ItemDataRole.UserRole


class PeopleLayout(MainLayout):
    section_count = 0

    def __init__(
        self,
        connection: sqlite3.Connection,
        background_tasks: BackgroundTasks,
        gateway: BoxGateway,
    ) -> None:
        super().__init__()
        self._conn = connection
        self._people_list = QListWidget()
        self._people_list.setMinimumWidth(260)
        self._people_list.setMaximumWidth(380)
        self._placeholder = QLabel("Person links auswählen.")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._thread = PersonThread(connection, background_tasks, gateway)
        self._thread.call_requested.connect(self.call_requested)
        self._right = QStackedWidget()
        self._right.addWidget(self._placeholder)
        self._right.addWidget(self._thread)
        self._people_list.currentItemChanged.connect(self._on_current_changed)

        layout = QHBoxLayout(self)
        layout.addWidget(self._people_list)
        layout.addWidget(self._right, 1)
        self.reload()

    @staticmethod
    def _describe(person: PersonSummary) -> str:
        what = (
            "Anrufbeantworter"
            if person.last_call_type is None
            else call_types.label(person.last_call_type)
        )
        try:
            when = datetime.fromisoformat(person.last_activity).strftime("%d.%m.%Y %H:%M")
        except ValueError:
            when = person.last_activity
        return f"{person.label}\n{what} · {when}"

    def _on_current_changed(self, current: QListWidgetItem | None, _previous) -> None:
        if current is None:
            self._right.setCurrentWidget(self._placeholder)
            return
        self._thread.show_person(current.data(_KEY_ROLE))
        self._right.setCurrentWidget(self._thread)

    def reload(self) -> None:
        selected = self._selected_key()
        # Signale pausieren: das Neuaufbauen der Liste soll den Faden nicht zurücksetzen.
        self._people_list.blockSignals(True)
        self._people_list.clear()
        for person in people(self._conn):
            item = QListWidgetItem(self._describe(person))
            item.setData(_KEY_ROLE, person.key)
            self._people_list.addItem(item)
            if person.key == selected:
                self._people_list.setCurrentItem(item)
        self._people_list.blockSignals(False)
        if selected is not None and self._selected_key() == selected:
            self._thread.reload()
        elif selected is not None:
            self._right.setCurrentWidget(self._placeholder)

    def _selected_key(self) -> str | None:
        item = self._people_list.currentItem()
        return item.data(_KEY_ROLE) if item else None

    def focus_search(self) -> None:
        pass

    def dial_selected(self) -> None:
        key = self._selected_key()
        if key is None:
            return
        header = person_header(self._conn, key)
        if header.numbers:
            self.call_requested.emit(header.numbers[0][0])

    def show_person(self, person_key: str) -> None:
        for row in range(self._people_list.count()):
            item = self._people_list.item(row)
            if item.data(_KEY_ROLE) == person_key:
                self._people_list.setCurrentItem(item)
                return

    # Telefonbuch-Menüs: in dieser Anordnung noch ohne Wirkung.
    def import_from_file(self) -> None:
        pass

    def export_to_file(self) -> None:
        pass

    def import_from_box(self, phonebook_ids: list[int]) -> None:
        pass
