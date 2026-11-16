"""Anordnung "Drei Spalten" (vorerst die bisherigen Tabs): Alle Anrufe,
Anrufbeantworter, Telefonbuch."""

from __future__ import annotations

import sqlite3
from typing import Any

from PySide6.QtWidgets import QTabWidget, QVBoxLayout

from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.calls_tab import CallsTab
from fritz_callhistory.gui.main_layout import MainLayout
from fritz_callhistory.gui.models import focus_search_if_supported
from fritz_callhistory.gui.phonebook_view import PhonebookTab
from fritz_callhistory.gui.voicemail_view import VoicemailView
from fritz_callhistory.sync.box_gateway import BoxGateway


class ClassicLayout(MainLayout):
    section_count = 3

    def __init__(
        self,
        connection: sqlite3.Connection,
        background_tasks: BackgroundTasks,
        gateway: BoxGateway,
    ) -> None:
        super().__init__()
        self._passthrough_filter: dict[str, Any] = {}
        self._calls_tab = CallsTab(connection)
        self._calls_tab.new_missed_calls_changed.connect(self._on_new_missed_calls_changed)
        self._calls_tab.live_call_ended.connect(self.live_call_ended)
        self._calls_tab.call_requested.connect(self.call_requested)

        self._voicemail_view = VoicemailView(connection, background_tasks, gateway)
        self._voicemail_view.call_requested.connect(self.call_requested)
        self._voicemail_view.new_voicemail_count_changed.connect(
            self._on_new_voicemail_count_changed
        )

        self._phonebook_tab = PhonebookTab(connection, background_tasks, gateway)
        self._phonebook_tab.contacts_changed.connect(self._calls_tab.reload_contacts)
        self._phonebook_tab.call_requested.connect(self.call_requested)
        self._phonebook_tab.import_from_box_availability_changed.connect(
            self.import_from_box_availability_changed
        )
        self._calls_tab.number_double_clicked.connect(self._phonebook_tab.add_or_edit_number)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._calls_tab, "Alle Anrufe")
        self._tabs.addTab(self._voicemail_view, "Anrufbeantworter")
        self._tabs.addTab(self._phonebook_tab, "Telefonbuch")
        # AllCallsView.__init__ (innerhalb CallsTab) hat _reload() bereits vor
        # der obigen Signal-Verbindung ausgeführt - die erste
        # new_missed_calls_changed-Emission kam daher ohne Empfänger an.
        # Deshalb hier einmalig den bereits berechneten, gecachten Wert direkt
        # abfragen statt nur aufs Signal zu vertrauen.
        self._update_all_calls_tab_label(self._calls_tab.new_missed_calls_count)
        self._update_voicemail_tab_label(self._voicemail_view.new_voicemail_count)

        layout = QVBoxLayout(self)
        layout.addWidget(self._tabs)

    # Zähler/Beschriftungen
    def _update_all_calls_tab_label(self, count: int) -> None:
        label = f"Alle Anrufe ({count} neu verpasst)" if count else "Alle Anrufe"
        self._tabs.setTabText(0, label)

    def _update_voicemail_tab_label(self, count: int) -> None:
        label = f"Anrufbeantworter ({count} neu)" if count else "Anrufbeantworter"
        self._tabs.setTabText(1, label)

    def _on_new_missed_calls_changed(self, count: int) -> None:
        self._update_all_calls_tab_label(count)
        self.unseen_counts_changed.emit(count, self._voicemail_view.new_voicemail_count)

    def _on_new_voicemail_count_changed(self, count: int) -> None:
        self._update_voicemail_tab_label(count)
        self.unseen_counts_changed.emit(self._calls_tab.new_missed_calls_count, count)

    # MainLayout
    def reload(self) -> None:
        self._calls_tab.reload_contacts()
        self._calls_tab.reload()
        self._voicemail_view.reload()

    def show_section(self, index: int) -> None:
        if 0 <= index < self._tabs.count():
            self._tabs.setCurrentIndex(index)

    def focus_search(self) -> None:
        focus_search_if_supported(self._tabs.currentWidget())

    def dial_selected(self) -> None:
        self._tabs.currentWidget().dial_selected()

    def show_person(self, person_key: str) -> None:
        # Nur Telefonbuchkontakte ("c<ID>") haben hier eine Ansicht.
        if not person_key.startswith("c") or not person_key[1:].isdigit():
            return
        # Kann von jedem Tab aus ausgelöst werden (z.B. dem Popup bei einem
        # eingehenden Anruf) - deshalb explizit zurück auf "Alle Anrufe" wechseln.
        self._tabs.setCurrentIndex(0)
        self._calls_tab.show_contact(int(person_key[1:]))

    def on_live_ring(self, connection_id: str, caller_number: str, called_number: str) -> None:
        self._calls_tab.on_live_ring(connection_id, caller_number, called_number)

    def on_live_connected(self, connection_id: str) -> None:
        self._calls_tab.on_live_connected(connection_id)

    def on_live_disconnected(self, connection_id: str) -> None:
        self._calls_tab.on_live_disconnected(connection_id)

    def clear_ended_live_calls(self) -> None:
        self._calls_tab.clear_ended_live_calls()

    def clear_live_calls(self) -> None:
        self._calls_tab.clear_live_calls()

    def filter_state(self) -> dict[str, Any]:
        # Datum/Art kennt diese Anordnung nicht; sie reicht sie nur durch, damit ein Wechsel
        # zu "Personen" und zurück den Filter nicht verliert.
        return {**self._passthrough_filter, "search": self._calls_tab.all_calls_view.search_text()}

    def set_filter_state(self, state: dict[str, Any]) -> None:
        self._passthrough_filter = {k: v for k, v in state.items() if k != "search"}
        self._calls_tab.all_calls_view.set_search_text(state.get("search", ""))

    @property
    def can_import_from_box(self) -> bool:
        return self._phonebook_tab.can_import_from_box

    def import_from_file(self) -> None:
        self._phonebook_tab.import_from_file()

    def export_to_file(self) -> None:
        self._phonebook_tab.export_to_file()

    def import_from_box(self, phonebook_ids: list[int]) -> None:
        self._phonebook_tab.import_from_box(phonebook_ids)
