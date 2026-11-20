"""Telefonbuch-Kontakte aus einer Personenansicht heraus anlegen, ändern und löschen.

Gemeinsam für den Verlauf in "Personen" (``PersonThread``) und den Detailbereich in
"Drei Spalten" (``DetailPane``). Jede Aktion fragt per Dialog nach und liefert den
Schlüssel der Person, die danach angezeigt wird ("" = keine), oder ``None`` bei Abbruch."""

from __future__ import annotations

import sqlite3

from PySide6.QtWidgets import QMessageBox, QWidget

from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.sync.telefonbuch import Telefonbuch


def contact_id_of(person_key: str | None) -> int | None:
    key = person_key or ""
    return int(key[1:]) if key.startswith("c") and key[1:].isdigit() else None


class ContactActions:
    def __init__(self, connection: sqlite3.Connection, parent: QWidget) -> None:
        self._conn = connection
        self._parent = parent

    def _finish(self) -> None:
        CallerDirectory.for_connection(self._conn).refresh_names()

    def edit(self, person_key: str | None) -> str | None:
        contact_id = contact_id_of(person_key)
        if contact_id is None:
            return None
        telefonbuch = Telefonbuch(self._conn)
        existing = telefonbuch.get(contact_id)
        if existing is None:
            return None
        dialog = ContactEditDialog(existing=existing, parent=self._parent)
        if dialog.exec() != ContactEditDialog.DialogCode.Accepted:
            return None
        telefonbuch.update(contact_id, dialog.contact_draft())
        self._finish()
        return f"c{contact_id}"

    def save_unknown(self, number: str) -> str | None:
        dialog = ContactEditDialog(prefill_number=number, parent=self._parent)
        if dialog.exec() != ContactEditDialog.DialogCode.Accepted:
            return None
        telefonbuch = Telefonbuch(self._conn)
        new_id = telefonbuch.create(dialog.contact_draft())
        owner = telefonbuch.find_by_number(number)
        self._finish()
        return f"c{owner.id if owner else new_id}"

    def delete(self, person_key: str | None) -> str | None:
        contact_id = contact_id_of(person_key)
        if contact_id is None:
            return None
        telefonbuch = Telefonbuch(self._conn)
        contact = telefonbuch.get(contact_id)
        if contact is None:
            return None
        answer = QMessageBox.question(
            self._parent,
            "Kontakt löschen",
            f"'{contact.display_name}' wirklich löschen?\n"
            "Der Verlauf bleibt erhalten und wird danach nach Nummer angezeigt.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return None
        numbers = [n.number_normalized for n in contact.numbers]
        telefonbuch.delete(contact_id)
        self._finish()
        return f"n{numbers[0]}" if numbers else ""
