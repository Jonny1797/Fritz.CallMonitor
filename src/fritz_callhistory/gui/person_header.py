"""Kopf einer Person (.c-head im Mockup): Avatar mit Initialen, Name, Nummern mit Typ,
Notizen, Anruf-Schaltflächen und Kontakt-Aktionen.

Das Widget kennt weder Datenbank noch Dialoge: es zeigt eine ``PersonHeader``-Beschreibung
und meldet Klicks als Signale. "Personen" und "Drei Spalten" verwenden dasselbe Widget."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.gui import theme
from fritz_callhistory.gui.format import number_type_label
from fritz_callhistory.gui.person_list import initials
from fritz_callhistory.gui.widgets import FlowLayout
from fritz_callhistory.sync.history import PersonHeader as PersonHeaderData
from fritz_callhistory.sync.normalize import format_number_display

_AVATAR = 56


def is_contact_key(key: str) -> bool:
    return key.startswith("c") and key[1:].isdigit()


class PersonHeader(QWidget):
    call_requested = Signal(str)
    edit_requested = Signal()
    delete_requested = Signal()
    save_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("personHeader")
        # Ohne das zeichnet ein QWidget-Unterklasse keinen Stylesheet-Rand
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.call_buttons: list[QPushButton] = []

        self.avatar_label = QLabel("?")
        self.avatar_label.setObjectName("avatarLarge")
        self.avatar_label.setFixedSize(_AVATAR, _AVATAR)
        self.avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.title_label = QLabel()
        self.title_label.setFont(theme.sans_font(18, QFont.Weight.DemiBold))
        self.title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.numbers_label = QLabel()
        self.numbers_label.setTextFormat(Qt.TextFormat.RichText)
        theme.set_role(self.numbers_label, "small")
        self.tag_label = QLabel("Telefonbuch")
        self.tag_label.setObjectName("tag")
        self.notes_label = QLabel()
        self.notes_label.setWordWrap(True)
        theme.set_role(self.notes_label, "small")

        numbers_row = QHBoxLayout()
        numbers_row.setSpacing(8)
        numbers_row.addWidget(self.numbers_label)
        numbers_row.addWidget(self.tag_label)
        numbers_row.addStretch()

        self.edit_button = QPushButton("Bearbeiten")
        self.edit_button.clicked.connect(self.edit_requested)
        self.delete_contact_button = QPushButton()
        self.delete_contact_button.setObjectName("trashButton")
        self.delete_contact_button.setIconSize(QSize(16, 16))
        self.delete_contact_button.setToolTip("Löschen")
        self.delete_contact_button.setAccessibleName("Löschen")
        self.delete_contact_button.setFixedSize(32, 32)
        self.delete_contact_button.clicked.connect(self.delete_requested)
        self.save_contact_button = QPushButton("Als Kontakt speichern")
        self._apply_icons()
        theme.signals.changed.connect(self._apply_icons)
        self.save_contact_button.clicked.connect(self.save_requested)

        self._actions = FlowLayout(spacing=8)
        self._actions.setContentsMargins(0, 0, 0, 0)
        for button in (self.edit_button, self.delete_contact_button, self.save_contact_button):
            self._actions.addWidget(button)

        block = QVBoxLayout()
        block.setSpacing(4)
        block.addWidget(self.title_label)
        block.addLayout(numbers_row)
        block.addWidget(self.notes_label)
        block.addSpacing(4)
        block.addLayout(self._actions)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setSpacing(14)
        layout.addWidget(self.avatar_label, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(block, 1)

    def clear(self) -> None:
        self.title_label.setText("")
        self._set_call_buttons([])

    def set_person(self, header: PersonHeaderData) -> None:
        is_contact = is_contact_key(header.key)
        self.avatar_label.setText(initials(header.label))
        self.title_label.setText(header.label)
        self.numbers_label.setText(self._numbers_html(header))
        self.numbers_label.setVisible(bool(header.numbers))
        self.tag_label.setVisible(is_contact)
        self.notes_label.setText(header.notes or "")
        self.notes_label.setVisible(bool(header.notes))
        self._set_call_buttons(header.numbers)
        self.edit_button.setVisible(is_contact)
        self.delete_contact_button.setVisible(is_contact)
        self.save_contact_button.setVisible(not is_contact and bool(header.numbers))

    @staticmethod
    def _numbers_html(header: PersonHeaderData) -> str:
        mono = escape(theme.FONT_MONO)
        parts = []
        for number, number_type in header.numbers:
            label = number_type_label(number_type)
            prefix = f"{escape(label)} " if label else ""
            parts.append(
                f"{prefix}<span style=\"font-family: '{mono}'\">"
                f"{escape(format_number_display(number))}</span>"
            )
        return " · ".join(parts)

    def _apply_icons(self) -> None:
        """Icons setzen; läuft beim Aufbau und bei jedem Designwechsel."""
        self.edit_button.setIcon(theme.icon("edit", "fg"))
        self.delete_contact_button.setIcon(theme.icon("trash", "muted"))
        self.save_contact_button.setIcon(theme.icon("plus", "fg"))
        for button in self.call_buttons:
            button.setIcon(theme.icon("phone", "accent-fg"))

    def _set_call_buttons(self, numbers: list[tuple[str, str | None]]) -> None:
        for button in self.call_buttons:
            self._actions.removeWidget(button)
            button.deleteLater()
        self.call_buttons = []
        for index, (number, number_type) in enumerate(numbers):
            if len(numbers) > 1 and number_type:
                text = f"{number_type_label(number_type)} anrufen"
            else:
                text = "Anrufen"
            button = QPushButton(text)
            button.setProperty("variant", "primary")
            button.setIcon(theme.icon("phone", "accent-fg"))
            button.setToolTip(format_number_display(number))
            button.clicked.connect(lambda _=False, n=number: self.call_requested.emit(n))
            self._actions.insertWidget(index, button)
            self.call_buttons.append(button)
