"""Bereich "Sicherung & Import": Datenbank sichern/wiederherstellen und Telefonbuch-Importe.

In "Drei Spalten" ein Abschnitt, in "Personen" der Inhalt eines Dialogs. Das Panel löst
nur Signale aus; MainWindow führt Sicherung und Wiederherstellung aus."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.gui import theme
from fritz_callhistory.gui.widgets import FlowLayout

from fritz_callhistory.db.repository import SyncStateRepository

_CARD_MIN_WIDTH = 260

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
        self.backup_button.setProperty("variant", "primary")
        self.backup_button.clicked.connect(self.backup_requested)
        self.restore_button = QPushButton("Wiederherstellen …")
        self.restore_button.clicked.connect(self.restore_requested)
        self.last_backup_label = QLabel()
        self.last_backup_label.setWordWrap(True)
        theme.set_role(self.last_backup_label, "small")

        self.import_from_box_button = QPushButton("Von Box importieren …")
        self.import_from_box_button.setProperty("variant", "primary")
        self.import_from_box_button.clicked.connect(self.import_from_box_requested)
        self.import_from_file_button = QPushButton("Telefonbuch importieren …")
        self.import_from_file_button.clicked.connect(self.import_from_file_requested)
        self.export_to_file_button = QPushButton("Telefonbuch exportieren …")
        self.export_to_file_button.clicked.connect(self.export_to_file_requested)

        self._backup_card = self._build_card(
            "archive",
            "Sicherung",
            "Anrufe, Nachrichten und Telefonbuch werden in eine Datei gesichert, "
            "die du auswählst.",
            [self.backup_button, self.restore_button],
            info=self.last_backup_label,
        )
        self._phonebook_card = self._build_card(
            "users",
            "Telefonbuch",
            "Kontakte aus der Fritz!Box übernehmen oder das lokale Telefonbuch "
            "als Datei austauschen.",
            [
                self.import_from_box_button,
                self.import_from_file_button,
                self.export_to_file_button,
            ],
        )
        self._cards = [self._backup_card, self._phonebook_card]

        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(18, 18, 18, 18)
        self._grid.setSpacing(14)
        self._grid.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self._columns = 0
        self._reflow(2)
        theme.signals.changed.connect(self._apply_icons)
        self._apply_icons()
        self.refresh()

    def cards(self) -> list[QFrame]:
        return list(self._cards)

    def _build_card(
        self,
        icon_name: str,
        title: str,
        description: str,
        buttons: list[QPushButton],
        info: QLabel | None = None,
    ) -> QFrame:
        card = QFrame()
        card.setObjectName("backupCard")
        card.setMinimumWidth(_CARD_MIN_WIDTH)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        icon_label = QLabel()
        icon_label.setObjectName("backupCardIcon")
        heading = QLabel(title)
        theme.set_role(heading, "heading")
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(icon_label)
        head.addWidget(heading, 1)
        layout.addLayout(head)

        text = QLabel(description)
        text.setWordWrap(True)
        theme.set_role(text, "muted")
        layout.addWidget(text)
        if info is not None:
            layout.addWidget(info)

        row = FlowLayout(spacing=8)
        for button in buttons:
            button.setParent(card)
            row.addWidget(button)
        layout.addLayout(row)
        layout.addStretch(1)
        card.setProperty("iconName", icon_name)
        self._icon_labels = getattr(self, "_icon_labels", [])
        self._icon_labels.append((icon_label, icon_name))
        return card

    def _apply_icons(self) -> None:
        for label, name in self._icon_labels:
            label.setPixmap(theme.icon_pixmap(name, "accent", 18))
        self.backup_button.setIcon(theme.icon("download", "accent-fg"))
        self.import_from_box_button.setIcon(theme.icon("download", "accent-fg"))
        self.restore_button.setIcon(theme.icon("upload", "fg"))
        self.import_from_file_button.setIcon(theme.icon("upload", "fg"))
        self.export_to_file_button.setIcon(theme.icon("download", "fg"))

    def _reflow(self, columns: int) -> None:
        """Ordnet die Karten in `columns` Spalten an (responsives Raster)."""
        columns = max(1, min(columns, len(self._cards)))
        if columns == self._columns:
            return
        self._columns = columns
        for card in self._cards:
            self._grid.removeWidget(card)
        for index, card in enumerate(self._cards):
            self._grid.addWidget(card, index // columns, index % columns)
        for col in range(len(self._cards)):
            self._grid.setColumnStretch(col, 1 if col < columns else 0)
        for row in range(len(self._cards)):
            self._grid.setRowStretch(row, 0)
        self._grid.setRowStretch(len(self._cards), 1)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # Nur eine Karte breit: Das Raster bricht darunter um, statt das Fenster zu weiten.
        return QSize(_CARD_MIN_WIDTH + 36, 120)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        usable = event.size().width() - 36 + 14
        self._reflow(usable // (_CARD_MIN_WIDTH + 14))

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
