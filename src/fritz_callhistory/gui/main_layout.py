"""Schnittstelle des zentralen Bereichs im Hauptfenster.

`MainWindow` spricht den Mittelteil ausschliesslich über diese Basisklasse an;
jede Anordnung (heute: die drei Tabs) ist eine Implementierung davon. Hooks, die
eine Anordnung (noch) nicht unterstützt, dürfen leer bleiben."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QWidget

from fritz_callhistory.gui.backup_panel import BackupPanel
from fritz_callhistory.gui.window_chrome import ChromeBar

if TYPE_CHECKING:
    from fritz_callhistory.gui.phonebook_view import PhonebookTab


class MainLayout(QWidget):
    # Nummer, die gewählt werden soll (MainWindow startet die Hintergrundaufgabe "dial").
    call_requested = Signal(str)
    # (neu verpasste Anrufe, neue Anrufbeantworter-Nachrichten)
    unseen_counts_changed = Signal(int, int)
    live_call_ended = Signal()
    backup_requested = Signal()
    restore_requested = Signal()
    # "Von Box importieren …" aus dem Bereich Sicherung & Import (MainWindow fragt die Telefonbücher ab).
    box_import_requested = Signal()
    # Ob "Von Box importieren" möglich ist (Telefonbuch hat Zugangsdaten/Gateway).
    import_from_box_availability_changed = Signal(bool)

    # Anzahl Bereiche für Ctrl+1…n
    section_count = 0

    # Kopf- bzw. Statusleiste (Verbindung, Stand, Aktualisieren, Menü); setzt die Anordnung.
    chrome: ChromeBar | None = None

    def _make_backup_panel(
        self, connection: sqlite3.Connection, phonebook_tab: PhonebookTab
    ) -> BackupPanel:
        """ "Sicherung & Import" samt Verdrahtung - gleich in beiden Anordnungen; die
        Telefonbuch-Aktionen laufen über *phonebook_tab*."""
        panel = BackupPanel(connection)
        panel.backup_requested.connect(self.backup_requested)
        panel.restore_requested.connect(self.restore_requested)
        panel.import_from_box_requested.connect(self.box_import_requested)
        panel.import_from_file_requested.connect(self.import_from_file)
        panel.export_to_file_requested.connect(self.export_to_file)
        panel.set_import_from_box_enabled(phonebook_tab.can_import_from_box)
        phonebook_tab.import_from_box_availability_changed.connect(
            self.import_from_box_availability_changed
        )
        phonebook_tab.import_from_box_availability_changed.connect(
            panel.set_import_from_box_enabled
        )
        return panel

    def bind_window_actions(self, sync_action: QAction, menu_actions: list[QAction]) -> None:
        """Platziert Schaltflächen für Aktionen, die dem Hauptfenster gehören."""
        if self.chrome is not None:
            self.chrome.bind_actions(sync_action, menu_actions)

    def set_connection_state(self, state: str) -> None:
        if self.chrome is not None:
            self.chrome.set_connection(state)

    def set_last_sync(self, when: datetime | None) -> None:
        if self.chrome is not None:
            self.chrome.set_last_sync(when)

    def set_syncing(self, syncing: bool) -> None:
        if self.chrome is not None:
            self.chrome.set_syncing(syncing)

    def show_message(self, text: str, timeout_ms: int = 0) -> None:
        """Kurze Meldung in Kopf- bzw. Statusleiste (0 = bleibt bis zur nächsten Meldung)."""
        if self.chrome is not None:
            self.chrome.show_message(text, timeout_ms)

    def message(self) -> str:
        return self.chrome.message() if self.chrome is not None else ""

    def refresh_import_from_box_enabled(self) -> None:
        """Gleicht "Von Box importieren" mit Zugangsdaten und Telefonbuch-IDs ab."""

    def show_section(self, index: int) -> None:
        pass

    def reload(self) -> None:
        """Lädt alle Ansichten unter Beibehaltung der Filter neu (z.B. nach einem Sync)."""
        raise NotImplementedError

    def focus_search(self) -> None:
        raise NotImplementedError

    def dial_selected(self) -> None:
        raise NotImplementedError

    def show_person(self, person_key: str) -> None:
        """Öffnet eine Person; Schlüssel: "c<Kontakt-ID>" oder "n<Nummer>"."""
        raise NotImplementedError

    # Live calls
    # at: Zeitpunkt des Ereignisses; nur beim Nachspielen nach einem Wechsel der Anordnung
    # gesetzt, damit Dauer und Startzeit weiterlaufen statt neu zu beginnen.
    def on_live_ring(
        self,
        connection_id: str,
        caller_number: str,
        called_number: str,
        at: datetime | None = None,
    ) -> None:
        pass

    def on_live_connected(self, connection_id: str, at: datetime | None = None) -> None:
        pass

    def on_live_disconnected(self, connection_id: str) -> None:
        pass

    def clear_ended_live_calls(self) -> None:
        pass

    def clear_live_calls(self) -> None:
        pass

    def refresh_backup_info(self) -> None:
        """Zeigt Zeitpunkt und Umfang der letzten Sicherung neu an."""

    # Filter (Suchtext, später Datum/Typ), damit sie beim Wechsel der Anordnung bleiben
    def filter_state(self) -> dict[str, Any]:
        return {}

    def set_filter_state(self, state: dict[str, Any]) -> None:
        pass

    # Telefonbuch: Datei-/Box-Import und Export aus den Menüs
    @property
    def can_import_from_box(self) -> bool:
        return False

    def import_from_file(self) -> None:
        raise NotImplementedError

    def export_to_file(self) -> None:
        raise NotImplementedError

    def import_from_box(self, phonebook_ids: list[int]) -> None:
        raise NotImplementedError
