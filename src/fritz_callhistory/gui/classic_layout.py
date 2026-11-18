"""Anordnung "Drei Spalten": Navigationsspalte links (Anrufliste, Anrufbeantworter,
Kontakte, Sicherung & Import), die jeweilige Ansicht in der Mitte und rechts der
Detailbereich mit dem Verlauf der gewählten Person."""

from __future__ import annotations

import sqlite3
from typing import Any

from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QSplitter,
    QVBoxLayout,
    QWidget,
    QStackedWidget,
)

from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.backup_panel import BackupPanel
from fritz_callhistory.gui.calls_tab import CallsTab
from fritz_callhistory.gui.detail_pane import DetailPane
from fritz_callhistory.gui.main_layout import MainLayout
from fritz_callhistory.gui.models import focus_search_if_supported
from fritz_callhistory.gui.phonebook_view import PhonebookTab
from fritz_callhistory.gui.side_nav import SideNav
from fritz_callhistory.gui.running_call import RunningCallDisplay
from fritz_callhistory.gui.voicemail_view import VoicemailView
from fritz_callhistory.gui.window_chrome import ChromeBar
from fritz_callhistory.sync.backup import count_contents
from fritz_callhistory.sync.box_gateway import BoxGateway


_SECTIONS = [
    ("list", "Anrufliste"),
    ("vm", "Anrufbeantworter"),
    ("users", "Kontakte"),
    ("archive", "Sicherung & Import"),
]

_BACKUP_SECTION = 3


class ClassicLayout(MainLayout):
    section_count = 4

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

        self._voicemail_view = VoicemailView(connection)
        self._voicemail_view.call_requested.connect(self.call_requested)
        self._voicemail_view.new_voicemail_count_changed.connect(
            self._on_new_voicemail_count_changed
        )

        self._phonebook_tab = PhonebookTab(connection, background_tasks, gateway)
        self._phonebook_tab.contacts_changed.connect(self._calls_tab.reload)
        self._phonebook_tab.call_requested.connect(self.call_requested)
        self._phonebook_tab.import_from_box_availability_changed.connect(
            self.import_from_box_availability_changed
        )
        self._phonebook_tab.import_from_box_availability_changed.connect(
            self._backup_panel_import_availability
        )

        self._backup_panel = BackupPanel(connection)
        self._backup_panel.backup_requested.connect(self.backup_requested)
        self._backup_panel.restore_requested.connect(self.restore_requested)
        self._backup_panel.import_from_box_requested.connect(self.box_import_requested)
        self._backup_panel.import_from_file_requested.connect(self.import_from_file)
        self._backup_panel.export_to_file_requested.connect(self.export_to_file)
        self._backup_panel.set_import_from_box_enabled(self._phonebook_tab.can_import_from_box)

        self._detail = DetailPane(connection, background_tasks, gateway)
        self._detail.call_requested.connect(self.call_requested)
        self._detail.person_seen.connect(self._calls_tab.refresh_seen)
        self._detail.contact_changed.connect(self._on_contact_changed)
        self._detail.messages_marked_read.connect(self._voicemail_view.reload)
        self._calls_tab.all_calls_view.call_selected.connect(self._detail.show_call)
        self._calls_tab.person_selected.connect(self._detail.show_person)
        self._voicemail_view.message_selected.connect(self._detail.show_voicemail)
        self._voicemail_view.message_activated.connect(
            lambda _message: self._detail.voicemail_panel.play()
        )
        self._phonebook_tab.contact_selected.connect(self._detail.edit_contact)
        self._phonebook_tab.new_contact_requested.connect(
            lambda: self._detail.edit_contact(None)
        )

        self._connection = connection
        self._nav = SideNav(_SECTIONS)
        self._stack = QStackedWidget()
        self._stack.addWidget(self._calls_tab)
        self._stack.addWidget(self._voicemail_view)
        self._stack.addWidget(self._phonebook_tab)
        self._stack.addWidget(self._backup_panel)
        self._nav.currentRowChanged.connect(self._stack.setCurrentIndex)
        self._nav.currentRowChanged.connect(self._update_detail_visibility)
        self._nav.currentRowChanged.connect(self._reset_selection)
        self._nav.setCurrentRow(0)
        # AllCallsView.__init__ (innerhalb CallsTab) hat _reload() bereits vor
        # der obigen Signal-Verbindung ausgeführt - die erste
        # new_missed_calls_changed-Emission kam daher ohne Empfänger an.
        # Deshalb hier einmalig den bereits berechneten, gecachten Wert direkt
        # abfragen statt nur aufs Signal zu vertrauen.
        self._update_all_calls_tab_label(self._calls_tab.new_missed_calls_count)
        self._update_voicemail_tab_label(self._voicemail_view.new_voicemail_count)
        self._update_stored_entries()

        splitter = QSplitter()
        splitter.setObjectName("mainSplitter")
        splitter.setHandleWidth(1)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._stack)
        splitter.addWidget(self._detail)
        # Liste : Detail wie im Mockup 1,25 : 1. Ohne Startgrößen richtet sich der Splitter
        # nach den Größenhinweisen, und die breite Filterleiste drückt das Detail zu schmal.
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 4)
        splitter.setSizes([500, 400])
        self._splitter = splitter

        body = QWidget()
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._nav)
        row.addWidget(splitter, 1)
        self._update_detail_visibility(self._nav.currentRow())

        # Grüne Leiste über dem ganzen Fenster, solange ein Anruf läuft.
        self._running_call = RunningCallDisplay(connection)
        self._running_call.person_requested.connect(self.show_person)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.chrome = ChromeBar(header=True)
        layout.addWidget(self.chrome)
        layout.addWidget(self._running_call)
        layout.addWidget(body, 1)

    def _reset_selection(self, _row: int) -> None:
        # Der Detailbereich zeigt nie eine Person aus der vorherigen Ansicht. Auch die
        # Listen verlieren ihre Auswahl: sonst bliebe ein Eintrag markiert, dessen
        # erneutes Anklicken kein currentItemChanged mehr auslöst - bei nur einem
        # Eintrag ließe sich der Detailbereich dann gar nicht mehr füllen.
        for entries in self._stack.findChildren(QListWidget):
            entries.blockSignals(True)
            try:
                entries.setCurrentItem(None)
                entries.clearSelection()
            finally:
                entries.blockSignals(False)
        self._detail.clear()

    def _update_detail_visibility(self, row: int) -> None:
        # "Sicherung & Import" belegt Liste und Detailbereich gemeinsam.
        self._detail.setVisible(row != _BACKUP_SECTION)

    # Zähler/Beschriftungen
    def _update_all_calls_tab_label(self, count: int) -> None:
        self._nav.set_badge(0, count)

    def _update_voicemail_tab_label(self, count: int) -> None:
        self._nav.set_badge(1, count)

    def _update_stored_entries(self) -> None:
        info = count_contents(self._connection)
        self._nav.set_stored_entries(info.calls + info.voicemails)

    def _on_new_missed_calls_changed(self, count: int) -> None:
        self._update_all_calls_tab_label(count)
        self.unseen_counts_changed.emit(count, self._voicemail_view.new_voicemail_count)

    def _on_new_voicemail_count_changed(self, count: int) -> None:
        self._update_voicemail_tab_label(count)
        self.unseen_counts_changed.emit(self._calls_tab.new_missed_calls_count, count)

    def _on_contact_changed(self, person_key: str) -> None:
        self._phonebook_tab.reload()
        if not self._detail.editing_contact:
            self._phonebook_tab.select_contact(None)
        elif person_key.startswith("c") and person_key[1:].isdigit():
            self._phonebook_tab.select_contact(int(person_key[1:]))
        self._calls_tab.reload()
        self._running_call.refresh_names()

    def _backup_panel_import_availability(self, available: bool) -> None:
        self._backup_panel.set_import_from_box_enabled(available)

    def refresh_import_from_box_enabled(self) -> None:
        self._backup_panel.set_import_from_box_enabled(self._phonebook_tab.can_import_from_box)

    # MainLayout
    def reload(self) -> None:
        self._running_call.refresh_names()
        self._calls_tab.reload()
        self._voicemail_view.reload()
        # Kontakte ebenfalls: nach einer Wiederherstellung ist das Telefonbuch ein anderes.
        self._phonebook_tab.reload()
        self._detail.reload()
        self._backup_panel.refresh()
        self._update_stored_entries()

    def refresh_backup_info(self) -> None:
        self._backup_panel.refresh()
        self._update_stored_entries()

    def show_section(self, index: int) -> None:
        if 0 <= index < self._nav.count():
            self._nav.setCurrentRow(index)

    def focus_search(self) -> None:
        focus_search_if_supported(self._stack.currentWidget())

    def dial_selected(self) -> None:
        widget = self._stack.currentWidget()
        if hasattr(widget, "dial_selected"):
            widget.dial_selected()

    def show_person(self, person_key: str) -> None:
        # Kann von jedem Tab aus ausgelöst werden (z.B. dem Popup bei einem
        # eingehenden Anruf) - deshalb explizit zurück auf "Alle Anrufe" wechseln.
        self._nav.setCurrentRow(0)
        # CallsTab meldet die Person über person_selected an den Detailbereich.
        self._calls_tab.show_person(person_key)

    def on_live_ring(self, connection_id: str, caller_number: str, called_number: str) -> None:
        self._calls_tab.on_live_ring(connection_id, caller_number, called_number)
        self._running_call.ring(connection_id, caller_number)

    def on_live_connected(self, connection_id: str) -> None:
        self._calls_tab.on_live_connected(connection_id)
        self._running_call.connected(connection_id)

    def on_live_disconnected(self, connection_id: str) -> None:
        self._running_call.disconnected(connection_id)
        self._calls_tab.on_live_disconnected(connection_id)

    def clear_ended_live_calls(self) -> None:
        self._calls_tab.clear_ended_live_calls()

    def clear_live_calls(self) -> None:
        self._running_call.clear()
        self._calls_tab.clear_live_calls()

    def filter_state(self) -> dict[str, Any]:
        # Schlüssel, die die Anrufliste nicht kennt, reicht sie nur durch, damit ein Wechsel
        # zu "Personen" und zurück den Filter nicht verliert.
        return {**self._passthrough_filter, **self._calls_tab.all_calls_view.filter_state()}

    def set_filter_state(self, state: dict[str, Any]) -> None:
        self._passthrough_filter = dict(state)
        self._calls_tab.all_calls_view.set_filter_state(state)

    @property
    def can_import_from_box(self) -> bool:
        return self._phonebook_tab.can_import_from_box

    def import_from_file(self) -> None:
        self._phonebook_tab.import_from_file()

    def export_to_file(self) -> None:
        self._phonebook_tab.export_to_file()

    def import_from_box(self, phonebook_ids: list[int]) -> None:
        self._phonebook_tab.import_from_box(phonebook_ids)
