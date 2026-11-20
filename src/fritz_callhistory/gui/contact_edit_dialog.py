"""Dialog zum Anlegen/Bearbeiten eines lokalen Telefonbuch-Kontakts (in "Personen").

Das Formular selbst ist ``ContactForm`` (gui/contact_form.py), dasselbe Widget wie im
Detailbereich von "Drei Spalten". Der Dialog persistiert nicht selbst - der Aufrufer
entscheidet über create() vs. update() und bekommt einen ContactDraft."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout

from fritz_callhistory.db.repository import LocalPhonebookContact
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.contact_form import ContactForm, hint_label
from fritz_callhistory.sync.telefonbuch import ContactDraft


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
        self.form = ContactForm(existing, prefill_number)
        # Kurznamen für Tests und Aufrufer
        self._name_edit = self.form.name_edit
        self._notes_edit = self.form.notes_edit

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept_clicked)
        buttons.rejected.connect(self.reject)
        theme.style_button_box(buttons)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)
        layout.addWidget(self.form)
        layout.addWidget(hint_label())
        layout.addWidget(buttons)

    @property
    def _number_rows(self):
        return self.form.number_rows

    def _add_number_row(self, *args) -> None:
        self.form.add_number_row(*args)

    def _remove_number_row(self, container) -> None:
        self.form._remove_number_row(container)

    def _on_accept_clicked(self) -> None:
        if self.form.confirm_valid():
            self.accept()

    def contact_draft(self) -> ContactDraft:
        return self.form.contact_draft()
