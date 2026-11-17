"""Kontaktformular im Detailbereich von "Drei Spalten" (statt eines eigenen Dialogs).

``edit(contact_id)`` zeigt einen Telefonbuch-Kontakt, ``edit(None)`` einen neuen. Gespeichert
wird über das Telefonbuch; die Kontakte bleiben lokal (kein Zurückschreiben auf die Box)."""

from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.gui import theme
from fritz_callhistory.gui.contact_form import ContactForm, hint_label
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.sync.telefonbuch import Telefonbuch


class ContactEditor(QWidget):
    # Kontakt gespeichert (neu oder geändert): Id des Kontakts.
    saved = Signal(int)
    # Kontakt gelöscht: Schlüssel der Person, die danach (nach Nummer) übrig bleibt, oder "".
    deleted = Signal(str)
    cancelled = Signal()

    def __init__(self, connection: sqlite3.Connection) -> None:
        super().__init__()
        self._conn = connection
        self._telefonbuch = Telefonbuch(connection)
        self._contact_id: int | None = None

        self.title_label = QLabel()
        title_font = theme.sans_font(18, QFont.Weight.DemiBold)
        self.title_label.setFont(title_font)
        self.form = ContactForm()
        self.save_button = QPushButton("Speichern")
        self.save_button.setProperty("variant", "primary")
        self.cancel_button = QPushButton("Abbrechen")
        self.cancel_button.setProperty("variant", "ghost")
        self.delete_button = QPushButton()
        self.delete_button.setToolTip("Löschen")
        self.delete_button.setAccessibleName("Löschen")
        self.delete_button.setProperty("variant", "danger-ghost")
        for button in (self.save_button, self.cancel_button, self.delete_button):
            button.setProperty("size", "small")
        self.save_button.clicked.connect(self._on_save_clicked)
        self.cancel_button.clicked.connect(self._on_cancel_clicked)
        self.delete_button.clicked.connect(self._on_delete_clicked)
        self._apply_icons()
        theme.signals.changed.connect(self._apply_icons)

        buttons = QHBoxLayout()
        buttons.setSpacing(4)
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.cancel_button)
        buttons.addStretch()
        buttons.addWidget(self.delete_button)

        body = QWidget()
        body.setObjectName("detailBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 16, 16, 16)
        body_layout.setSpacing(14)
        body_layout.addWidget(self.title_label)
        body_layout.addWidget(self.form)
        body_layout.addWidget(hint_label())
        body_layout.addLayout(buttons)
        body_layout.addStretch()
        scroll = QScrollArea()
        scroll.setObjectName("detailScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)

    def _apply_icons(self) -> None:
        self.delete_button.setIcon(theme.icon("trash", "missed", 14))

    @property
    def contact_id(self) -> int | None:
        return self._contact_id

    def edit(self, contact_id: int | None, prefill_number: str | None = None) -> bool:
        """Zeigt einen Kontakt (``None`` = neuer). False, wenn der Kontakt nicht mehr existiert."""
        existing = self._telefonbuch.get(contact_id) if contact_id is not None else None
        if contact_id is not None and existing is None:
            return False
        self._contact_id = contact_id
        self.title_label.setText("Kontakt bearbeiten" if existing else "Neuer Kontakt")
        self.form.load(existing, prefill_number)
        self.delete_button.setVisible(existing is not None)
        return True

    def _on_save_clicked(self) -> None:
        if not self.form.confirm_valid():
            return
        draft = self.form.contact_draft()
        if self._contact_id is None:
            self._contact_id = self._telefonbuch.create(draft)
        else:
            self._telefonbuch.update(self._contact_id, draft)
        CallerDirectory.for_connection(self._conn).refresh_names()
        self.edit(self._contact_id)
        self.saved.emit(self._contact_id)

    def _on_cancel_clicked(self) -> None:
        self.cancelled.emit()

    def _on_delete_clicked(self) -> None:
        contact = self._telefonbuch.get(self._contact_id) if self._contact_id else None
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
        self._telefonbuch.delete(contact.id)
        CallerDirectory.for_connection(self._conn).refresh_names()
        self._contact_id = None
        self.deleted.emit(f"n{numbers[0]}" if numbers else "")

