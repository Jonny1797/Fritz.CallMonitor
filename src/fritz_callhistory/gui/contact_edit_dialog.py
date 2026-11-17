"""Dialog zum Anlegen/Bearbeiten eines lokalen Telefonbuch-Kontakts.

Unterstützt eine dynamische Anzahl Rufnummern pro Kontakt (Fritz!Fon/Box-
Telefonbücher erlauben das ebenfalls). Persistiert nicht selbst - der
Aufrufer (gui/phonebook_view.py) entscheidet über create() vs. update().
Liefert einen ContactDraft; Normalisierung und Dedupe passieren im Telefonbuch.
"""

from __future__ import annotations

from functools import partial

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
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
from fritz_callhistory.sync.normalize import normalize_number
from fritz_callhistory.sync.telefonbuch import ContactDraft, NumberDraft

_NUMBER_TYPES = ["home", "mobile", "work", "fax_work", "other"]
# Werte bleiben die internen Speicher-/Interop-Schlüssel (DB, vCard/XML-Export
# in sync/phonebook_io.py) - nur die angezeigten Labels sind deutsch.
_NUMBER_TYPE_LABELS = {
    "home": "Privat",
    "mobile": "Mobil",
    "work": "Geschäftlich",
    "fax_work": "Fax (geschäftlich)",
    "other": "Sonstige",
}


class ContactEditDialog(QDialog):
    def __init__(
        self,
        existing: LocalPhonebookContact | None = None,
        prefill_number: str | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Kontakt bearbeiten" if existing else "Neuer Kontakt")
        self._existing = existing

        self._name_edit = QLineEdit(existing.display_name if existing else "")
        self._notes_edit = QTextEdit(existing.notes if existing and existing.notes else "")
        self._notes_edit.setFixedHeight(60)

        self._numbers_layout = QVBoxLayout()
        self._number_rows: list[tuple[QWidget, QLineEdit, QComboBox, QRadioButton]] = []
        self._default_group = QButtonGroup(self)
        for number in (existing.numbers if existing else []):
            self._add_number_row(number.number_raw, number.number_type, number.is_default)
        if not self._number_rows:
            # prefill_number: Einstiegspunkt "Nummer aus Kontakte/Alle Anrufe
            # per Doppelklick zum Telefonbuch hinzufügen" (gui/phonebook_view.py's
            # add_or_edit_number) - nur relevant, wenn noch kein bestehender
            # Kontakt geladen wurde (sonst kommen die Nummern schon von existing).
            self._add_number_row(prefill_number or "")
        self._update_default_radio_visibility()

        add_number_button = QPushButton("+ Nummer hinzufügen")
        add_number_button.setProperty("variant", "ghost")
        add_number_button.clicked.connect(lambda: self._add_number_row())

        form = QFormLayout()
        form.addRow("Name", self._name_edit)
        form.addRow("Nummern", self._numbers_layout)
        form.addRow("", add_number_button)
        form.addRow("Notizen", self._notes_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept_clicked)
        buttons.rejected.connect(self.reject)
        theme.style_button_box(buttons)

        note = QLabel(
            "Änderungen bleiben in der App und ändern nicht das Telefonbuch der Fritz!Box."
        )
        note.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def _add_number_row(
        self, number_raw: str = "", number_type: str = "home", is_default: bool = False
    ) -> None:
        container = QWidget()
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)

        number_edit = QLineEdit(number_raw)
        type_combo = QComboBox()
        for value in _NUMBER_TYPES:
            type_combo.addItem(_NUMBER_TYPE_LABELS[value], value)
        if number_type in _NUMBER_TYPES:
            type_combo.setCurrentIndex(type_combo.findData(number_type))
        default_radio = QRadioButton("Standard")
        default_radio.setChecked(is_default)
        self._default_group.addButton(default_radio)
        remove_button = QPushButton("✕")
        remove_button.setProperty("variant", "ghost")
        remove_button.setFixedWidth(32)
        remove_button.clicked.connect(partial(self._remove_number_row, container))

        row.addWidget(number_edit)
        row.addWidget(type_combo)
        row.addWidget(default_radio)
        row.addWidget(remove_button)

        self._numbers_layout.addWidget(container)
        self._number_rows.append((container, number_edit, type_combo, default_radio))
        self._update_default_radio_visibility()

    def _remove_number_row(self, container: QWidget) -> None:
        # Ueber das Container-Widget selbst statt eines Zeilenindex entfernen,
        # da Indizes sich beim Entfernen anderer Zeilen zuvor verschieben
        # könnten (jede Zeile bindet ihren eigenen partial() auf sich selbst).
        removed = next((row for row in self._number_rows if row[0] is container), None)
        self._number_rows = [row for row in self._number_rows if row[0] is not container]
        if removed is not None:
            self._default_group.removeButton(removed[3])
        self._numbers_layout.removeWidget(container)
        container.deleteLater()
        self._update_default_radio_visibility()

    def _update_default_radio_visibility(self) -> None:
        """Standard-Auswahl ist nur bei 2+ Nummern sinnvoll (siehe Feature-Plan) -
        bei genau einer verbleibenden Zeile wird deren Radio versteckt und
        zwangsweise deaktiviert, statt implizit is_default=True zu suggerieren."""
        only_row = self._number_rows[0] if len(self._number_rows) == 1 else None
        for _container, _number_edit, _type_combo, radio in self._number_rows:
            if only_row is not None:
                radio.setChecked(False)
                radio.setVisible(False)
            else:
                radio.setVisible(True)

    def _on_accept_clicked(self) -> None:
        if not self._name_edit.text().strip():
            QMessageBox.warning(self, "Name fehlt", "Bitte einen Namen eingeben.")
            return
        if not any(not normalize_number(n.raw)[1] for n in self.contact_draft().numbers):
            answer = QMessageBox.question(
                self,
                "Keine Nummer",
                "Dieser Kontakt hat keine Rufnummer. Trotzdem speichern?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.accept()

    def contact_draft(self) -> ContactDraft:
        """Eingaben als ContactDraft (leere Nummernzeilen entfallen; Normalisierung,
        Dedupe und die Standardnummer-Regel übernimmt das Telefonbuch)."""
        numbers = [
            NumberDraft(raw, type_combo.currentData(), radio.isChecked())
            for _container, number_edit, type_combo, radio in self._number_rows
            if (raw := number_edit.text().strip())
        ]
        return ContactDraft(
            display_name=self._name_edit.text().strip(),
            notes=self._notes_edit.toPlainText().strip() or None,
            numbers=numbers,
        )
