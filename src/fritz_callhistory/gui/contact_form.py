"""Formular für einen lokalen Telefonbuch-Kontakt (Name, Rufnummern, Notizen).

Ein Widget für beide Orte: im Detailbereich von "Drei Spalten" (``ContactEditor``) und im
Dialog von "Personen" (``ContactEditDialog``). Das Formular speichert nichts selbst, es
liefert einen ``ContactDraft``; Normalisierung und Dedupe passieren im Telefonbuch."""

from __future__ import annotations

from functools import partial

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.db.repository import LocalPhonebookContact
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.widgets import section_title
from fritz_callhistory.sync.normalize import normalize_number
from fritz_callhistory.sync.telefonbuch import ContactDraft, NumberDraft

# Werte bleiben die internen Speicher-/Interop-Schlüssel (DB, vCard/XML-Export).
NUMBER_TYPES = ["home", "mobile", "work", "fax_work", "other"]
NUMBER_TYPE_LABELS = {
    "home": "Privat",
    "mobile": "Mobil",
    "work": "Geschäftlich",
    "fax_work": "Fax (geschäftlich)",
    "other": "Sonstige",
}
HINT_TEXT = "Änderungen bleiben in der App und ändern nicht das Telefonbuch der Fritz!Box."


class ContactForm(QWidget):
    def __init__(
        self,
        existing: LocalPhonebookContact | None = None,
        prefill_number: str | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.name_edit = QLineEdit()
        self.notes_edit = QTextEdit()
        self.notes_edit.setAcceptRichText(False)
        self.notes_edit.setFixedHeight(60)
        self.number_rows: list[tuple[QWidget, QLineEdit, QComboBox, QRadioButton]] = []
        self._numbers_layout = QVBoxLayout()
        self._numbers_layout.setSpacing(6)
        self._default_group = QButtonGroup(self)
        self.add_number_button = QPushButton("Nummer hinzufügen")
        self.add_number_button.setProperty("variant", "ghost")
        self.add_number_button.clicked.connect(lambda: self.add_number_row())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(section_title("Name"))
        layout.addWidget(self.name_edit)
        layout.addSpacing(8)
        layout.addWidget(section_title("Nummern"))
        layout.addLayout(self._numbers_layout)
        add_row = QHBoxLayout()
        add_row.addWidget(self.add_number_button)
        add_row.addStretch()
        layout.addLayout(add_row)
        layout.addSpacing(8)
        layout.addWidget(section_title("Notizen"))
        layout.addWidget(self.notes_edit)
        self.load(existing, prefill_number)
        self._apply_icons()
        theme.signals.changed.connect(self._apply_icons)

    def _apply_icons(self) -> None:
        self.add_number_button.setIcon(theme.icon("plus", "accent", 14))
        for container, *_rest in self.number_rows:
            button = container.findChild(QPushButton, "removeNumberButton")
            if button is not None:
                button.setIcon(theme.icon("x", "muted", 14))

    def load(
        self, existing: LocalPhonebookContact | None, prefill_number: str | None = None
    ) -> None:
        """Füllt das Formular neu (``None`` = leerer neuer Kontakt)."""
        for container, *_rest in list(self.number_rows):
            self._remove_number_row(container)
        self.name_edit.setText(existing.display_name if existing else "")
        self.notes_edit.setPlainText(existing.notes if existing and existing.notes else "")
        for number in existing.numbers if existing else []:
            self.add_number_row(number.number_raw, number.number_type, number.is_default)
        if not self.number_rows:
            # prefill_number: Nummer aus der Anrufliste zum Telefonbuch hinzufügen.
            self.add_number_row(prefill_number or "")
        self._update_default_radio_visibility()

    def add_number_row(
        self, number_raw: str = "", number_type: str = "home", is_default: bool = False
    ) -> None:
        container = QWidget()
        # Zwei Zeilen: Die Nummer bekommt in der schmalen rechten Spalte (~295 px) die volle
        # Breite; Typ und Standard-Auswahl stehen darunter.
        rows = QVBoxLayout(container)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(6)
        detail_row = QHBoxLayout()
        detail_row.setSpacing(6)
        number_edit = QLineEdit(number_raw)
        number_edit.setFont(theme.mono_font(13))
        number_edit.setPlaceholderText("Rufnummer")
        number_edit.setMinimumWidth(60)
        type_combo = QComboBox()
        type_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        type_combo.setMinimumContentsLength(5)
        for value in NUMBER_TYPES:
            type_combo.addItem(NUMBER_TYPE_LABELS[value], value)
        if number_type in NUMBER_TYPES:
            type_combo.setCurrentIndex(type_combo.findData(number_type))
        default_radio = QRadioButton()
        default_radio.setToolTip("Standardnummer")
        default_radio.setChecked(is_default)
        self._default_group.addButton(default_radio)
        remove_button = QPushButton()
        remove_button.setObjectName("removeNumberButton")
        remove_button.setProperty("variant", "ghost")
        remove_button.setToolTip("Nummer entfernen")
        remove_button.setFixedWidth(28)
        remove_button.setIcon(theme.icon("x", "muted", 14))
        remove_button.clicked.connect(partial(self._remove_number_row, container))
        row.addWidget(number_edit, 1)
        row.addWidget(remove_button)
        detail_row.addWidget(type_combo)
        detail_row.addWidget(default_radio)
        detail_row.addStretch()
        rows.addLayout(row)
        rows.addLayout(detail_row)
        self._numbers_layout.addWidget(container)
        self.number_rows.append((container, number_edit, type_combo, default_radio))
        self._update_default_radio_visibility()

    def _remove_number_row(self, container: QWidget) -> None:
        # Über das Container-Widget statt eines Index entfernen: Indizes verschieben sich.
        removed = next((row for row in self.number_rows if row[0] is container), None)
        self.number_rows = [row for row in self.number_rows if row[0] is not container]
        if removed is not None:
            self._default_group.removeButton(removed[3])
        self._numbers_layout.removeWidget(container)
        container.hide()
        container.deleteLater()
        self._update_default_radio_visibility()

    def _update_default_radio_visibility(self) -> None:
        """Standard-Auswahl ist nur bei 2+ Nummern sinnvoll."""
        only_row = self.number_rows[0] if len(self.number_rows) == 1 else None
        for _container, _number_edit, _type_combo, radio in self.number_rows:
            if only_row is not None:
                radio.setChecked(False)
                radio.setVisible(False)
            else:
                radio.setVisible(True)

    def contact_draft(self) -> ContactDraft:
        """Eingaben als ContactDraft (leere Nummernzeilen entfallen)."""
        numbers = [
            NumberDraft(raw, type_combo.currentData(), radio.isChecked())
            for _container, number_edit, type_combo, radio in self.number_rows
            if (raw := number_edit.text().strip())
        ]
        return ContactDraft(
            display_name=self.name_edit.text().strip(),
            notes=self.notes_edit.toPlainText().strip() or None,
            numbers=numbers,
        )

    def confirm_valid(self) -> bool:
        """Prüft die Eingaben; fragt bei fehlender Nummer nach. False = nicht speichern."""
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Name fehlt", "Bitte einen Namen eingeben.")
            return False
        if not any(not normalize_number(n.raw)[1] for n in self.contact_draft().numbers):
            answer = QMessageBox.question(
                self, "Keine Nummer", "Dieser Kontakt hat keine Rufnummer. Trotzdem speichern?"
            )
            if answer != QMessageBox.StandardButton.Yes:
                return False
        return True


def hint_label() -> QLabel:
    label = QLabel(HINT_TEXT)
    label.setWordWrap(True)
    theme.set_role(label, "small")
    return label
