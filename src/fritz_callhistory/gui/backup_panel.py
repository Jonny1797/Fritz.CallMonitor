"""Bereich "Sicherung & Import": Datenbank sichern/wiederherstellen und Telefonbuch-Importe.

In "Drei Spalten" ein Abschnitt, in "Personen" der Inhalt eines Dialogs. Das Panel löst
nur Signale aus; MainWindow führt Sicherung und Wiederherstellung aus."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGroupBox, QLabel, QPushButton, QVBoxLayout, QWidget

from fritz_callhistory.db.repository import SyncStateRepository

LAST_BACKUP_AT = "last_backup_at"
LAST_BACKUP_CALLS = "last_backup_calls"
LAST_BACKUP_VOICEMAILS = "last_backup_voicemails"
LAST_BACKUP_CONTACTS = "last_backup_contacts"


class BackupPanel(QWidget):
    backup_requested = Signal()
    restore_requested = Signal()
    import_from_box_requested = Signal()
    import_from_file_requested = Signal()
    export_to_file_requested = Signal()

    def __init__(self, connection: sqlite3.Connection) -> None:
        super().__init__()
        self._state = SyncStateRepository(connection)

        self.backup_button = QPushButton("Jetzt sichern …")
        self.backup_button.clicked.connect(self.backup_requested)
        self.restore_button = QPushButton("Wiederherstellen …")
        self.restore_button.clicked.connect(self.restore_requested)
        self.last_backup_label = QLabel()
        self.last_backup_label.setWordWrap(True)

        backup_box = QGroupBox("Sicherung der lokalen Datenbank")
        box_layout = QVBoxLayout(backup_box)
        box_layout.addWidget(
            QLabel(
                "Anrufe, Nachrichten und Telefonbuch werden in eine Datei gesichert, "
                "die du auswählst."
            )
        )
        box_layout.addWidget(self.last_backup_label)
        box_layout.addWidget(self.backup_button)
        box_layout.addWidget(self.restore_button)

        self.import_from_box_button = QPushButton("Von Box importieren …")
        self.import_from_box_button.clicked.connect(self.import_from_box_requested)
        self.import_from_file_button = QPushButton("Telefonbuch importieren …")
        self.import_from_file_button.clicked.connect(self.import_from_file_requested)
        self.export_to_file_button = QPushButton("Telefonbuch exportieren …")
        self.export_to_file_button.clicked.connect(self.export_to_file_requested)

        import_box = QGroupBox("Telefonbuch")
        import_layout = QVBoxLayout(import_box)
        import_layout.addWidget(self.import_from_box_button)
        import_layout.addWidget(self.import_from_file_button)
        import_layout.addWidget(self.export_to_file_button)

        layout = QVBoxLayout(self)
        layout.addWidget(backup_box)
        layout.addWidget(import_box)
        layout.addStretch(1)
        self.refresh()

    def set_import_from_box_enabled(self, enabled: bool) -> None:
        self.import_from_box_button.setEnabled(enabled)

    def refresh(self) -> None:
        """Zeigt Zeitpunkt und Umfang der letzten Sicherung (aus sync_state)."""
        at = self._state.get(LAST_BACKUP_AT)
        if not at:
            self.last_backup_label.setText("Letzte Sicherung: noch keine")
            return
        try:
            when = datetime.fromisoformat(at).strftime("%d.%m.%Y %H:%M")
        except ValueError:
            when = at
        calls = self._state.get(LAST_BACKUP_CALLS, "0")
        voicemails = self._state.get(LAST_BACKUP_VOICEMAILS, "0")
        contacts = self._state.get(LAST_BACKUP_CONTACTS, "0")
        self.last_backup_label.setText(
            f"Letzte Sicherung: {when} – {calls} Anrufe, {voicemails} Nachrichten, "
            f"{contacts} Kontakte"
        )
