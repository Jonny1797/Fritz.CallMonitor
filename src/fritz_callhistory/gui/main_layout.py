"""Schnittstelle des zentralen Bereichs im Hauptfenster.

`MainWindow` spricht den Mittelteil ausschliesslich über diese Basisklasse an;
jede Anordnung (heute: die drei Tabs) ist eine Implementierung davon. Hooks, die
eine Anordnung (noch) nicht unterstützt, dürfen leer bleiben."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget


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
    def on_live_ring(self, connection_id: str, caller_number: str, called_number: str) -> None:
        pass

    def on_live_connected(self, connection_id: str) -> None:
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
