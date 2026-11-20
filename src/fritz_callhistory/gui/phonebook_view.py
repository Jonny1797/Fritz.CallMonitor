"""Lokales, editierbares Telefonbuch (Abschnitt "Kontakte").

Kontakte erscheinen als Zeilen; bearbeitet wird im Detailbereich (``contact_selected``,
``new_contact_requested``). Dies hier ist die vom Nutzer gepflegte Quelle der
Wahrheit mit Mehrfachnummern pro Kontakt, Datei-Import/-Export und optionalem
einmaligen Import aus dem Box-Telefonbuch (siehe fritz/client.py's
phonebook_contacts_detailed() - ein automatischer Push zur Box ist über
TR-064 nicht möglich, siehe CLAUDE.md/Planungsnotizen).
"""

from __future__ import annotations

import sqlite3
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.db.repository import LocalPhonebookContact
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog
from fritz_callhistory.gui.contact_rows import (
    ITEM_ROLE,
    ContactRowDelegate,
    contact_row,
    plain_text,
)
from fritz_callhistory.gui.models import default_or_first_number, focus_search_edit
from fritz_callhistory.gui.person_list import ROW_ROLE
from fritz_callhistory.fritz.exceptions import FritzBoxError
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.sync.box_gateway import BoxGateway
from fritz_callhistory.sync.phonebook_io import (
    PhonebookImportError,
    parse_csv,
    parse_vcard,
    parse_xml,
    write_csv,
    write_vcard,
    write_xml,
)
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.sync.normalize import normalize_number
from fritz_callhistory.sync.telefonbuch import Telefonbuch

_IMPORT_FILTER = "Fritz!Box-Telefonbuch (*.xml);;CSV (*.csv);;vCard (*.vcf)"
_EXPORT_FILTER = "Fritz!Box-Telefonbuch (*.xml);;CSV (*.csv);;vCard (*.vcf)"
_PARSERS = {".xml": parse_xml, ".csv": parse_csv, ".vcf": parse_vcard}
_WRITERS = {".xml": write_xml, ".csv": write_csv, ".vcf": write_vcard}


_IMPORT_KEY = "box-import"


class PhonebookTab(QWidget):
    contacts_changed = Signal()
    call_requested = Signal(str)
    contact_selected = Signal(int)
    new_contact_requested = Signal()
    import_from_box_availability_changed = Signal(bool)

    def __init__(
        self,
        connection: sqlite3.Connection,
        background_tasks: BackgroundTasks,
        gateway: BoxGateway,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._connection = connection
        self._telefonbuch = Telefonbuch(connection)
        self._gateway = gateway
        self._background_tasks = background_tasks

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Kontakte durchsuchen")
        self._search_edit.setClearButtonEnabled(True)
        self._search_action = self._search_edit.addAction(
            theme.icon("search", "muted"), QLineEdit.ActionPosition.LeadingPosition
        )
        self._search_edit.textChanged.connect(self._reload)

        self.new_button = QPushButton("Neuer Kontakt")
        self.new_button.setProperty("variant", "primary")
        self.new_button.clicked.connect(self.new_contact_requested)
        self._apply_icons()
        theme.signals.changed.connect(self._apply_icons)

        tools = QWidget()
        tools.setObjectName("callFilterBar")
        tools_row = QHBoxLayout(tools)
        tools_row.setContentsMargins(12, 10, 12, 10)
        tools_row.setSpacing(8)
        tools_row.addWidget(self._search_edit, 1)
        tools_row.addWidget(self.new_button)

        self.contact_list = QListWidget()
        self.contact_list.setObjectName("callList")
        self.contact_list.setItemDelegate(ContactRowDelegate(self.contact_list))
        self.contact_list.setMouseTracking(True)
        self.contact_list.setFrameShape(QFrame.Shape.NoFrame)
        self.contact_list.currentItemChanged.connect(self._emit_contact_selected)
        self.contact_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.contact_list.customContextMenuRequested.connect(self._show_call_menu)

        self.empty_label = QLabel("Keine Kontakte gefunden.")
        theme.set_role(self.empty_label, "muted")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(tools)
        layout.addWidget(self.contact_list, 1)
        layout.addWidget(self.empty_label, 1)

        self._reload()

    def _apply_icons(self) -> None:
        self.new_button.setIcon(theme.icon("plus", "accent-fg", 14))
        self._search_action.setIcon(theme.icon("search", "muted"))

    @property
    def can_import_from_box(self) -> bool:
        return self._gateway.has_credentials and not self._background_tasks.is_running(_IMPORT_KEY)

    def _reload(self, *_args) -> None:
        """Liste neu aufbauen (nach Name sortiert); die Auswahl bleibt, ohne Signale."""
        selected = self._selected_contact_id()
        contacts = self._telefonbuch.list(self._search_edit.text().strip())
        self.contact_list.blockSignals(True)
        try:
            self.contact_list.clear()
            for contact in contacts:
                row = contact_row(contact)
                item = QListWidgetItem(plain_text(row))
                item.setData(ROW_ROLE, row)
                item.setData(ITEM_ROLE, contact)
                self.contact_list.addItem(item)
                if contact.id == selected:
                    self.contact_list.setCurrentItem(item)
        finally:
            self.contact_list.blockSignals(False)
        self.empty_label.setVisible(not contacts)
        self.contact_list.setVisible(bool(contacts))

    def _selected_contact(self) -> LocalPhonebookContact | None:
        item = self.contact_list.currentItem()
        return item.data(ITEM_ROLE) if item is not None else None

    def _selected_contact_id(self) -> int | None:
        contact = self._selected_contact()
        return contact.id if contact is not None else None

    def select_contact(self, contact_id: int | None) -> None:
        """Wählt einen Kontakt in der Liste, ohne ``contact_selected`` auszulösen."""
        self.contact_list.blockSignals(True)
        try:
            self.contact_list.setCurrentItem(None)
            for index in range(self.contact_list.count()):
                item = self.contact_list.item(index)
                if item.data(ITEM_ROLE).id == contact_id:
                    self.contact_list.setCurrentItem(item)
        finally:
            self.contact_list.blockSignals(False)

    def contact_names(self) -> list[str]:
        return [
            self.contact_list.item(i).data(ITEM_ROLE).display_name
            for i in range(self.contact_list.count())
        ]

    def _emit_contact_selected(self, *_args) -> None:
        contact_id = self._selected_contact_id()
        if contact_id is not None:
            self.contact_selected.emit(contact_id)

    def _show_call_menu(self, position) -> None:
        item = self.contact_list.itemAt(position)
        if item is None:
            return
        contact = item.data(ITEM_ROLE)
        menu = QMenu(self.contact_list)
        for number in contact.numbers:
            action = menu.addAction(f"{number.number_raw} anrufen")
            action.triggered.connect(partial(self.call_requested.emit, number.number_normalized))
        if menu.actions():
            menu.exec(self.contact_list.viewport().mapToGlobal(position))

    def focus_search(self) -> None:
        focus_search_edit(self._search_edit)

    def dial_selected(self) -> None:
        contact = self._selected_contact()
        number = default_or_first_number(contact) if contact is not None else None
        if number is not None:
            self.call_requested.emit(number)

    def reload(self) -> None:
        """Liste neu laden (z.B. nach einer Änderung aus der Personenansicht)."""
        self._reload()

    def _after_local_change(self) -> None:
        self._reload()
        directory = CallerDirectory.for_connection(self._connection)
        updated = directory.refresh_names()
        if updated:
            self.contacts_changed.emit()

    def add_or_edit_number(self, number_raw: str) -> None:
        """Einstiegspunkt für Doppelklick auf eine Rufnummer in der Kontakte-
        oder Alle-Anrufe-Ansicht (main_window.py): öffnet den Bearbeiten-Dialog
        für den Kontakt, dem diese Nummer bereits gehört, oder sonst den
        Neu-Dialog mit vorausgefüllter Nummer."""
        if normalize_number(number_raw)[1]:
            return
        existing = self._telefonbuch.find_by_number(number_raw)
        dialog = ContactEditDialog(
            existing=existing,
            prefill_number=None if existing else number_raw,
            parent=self,
        )
        if dialog.exec() != ContactEditDialog.DialogCode.Accepted:
            return
        if existing:
            self._telefonbuch.update(existing.id, dialog.contact_draft())
        else:
            self._telefonbuch.create(dialog.contact_draft())
        self._after_local_change()

    def import_from_file(self) -> None:
        path_str, _selected_filter = QFileDialog.getOpenFileName(
            self, "Telefonbuch importieren", "", _IMPORT_FILTER
        )
        if not path_str:
            return
        path = Path(path_str)
        parser = _PARSERS.get(path.suffix.lower())
        if parser is None:
            QMessageBox.critical(self, "Import fehlgeschlagen", "Unbekanntes Dateiformat.")
            return
        try:
            result = parser(path)
        except PhonebookImportError as exc:
            QMessageBox.critical(self, "Import fehlgeschlagen", str(exc))
            return

        summary = self._telefonbuch.import_file(result)
        message = (
            f"{summary.created} Kontakt(e) importiert, "
            f"{summary.skipped_duplicate} bereits vorhanden übersprungen."
        )
        if summary.warnings:
            message += "\n\nHinweise:\n" + "\n".join(summary.warnings)
        QMessageBox.information(self, "Import abgeschlossen", message)
        self._after_local_change()

    def export_to_file(self) -> None:
        path_str, selected_filter = QFileDialog.getSaveFileName(
            self, "Telefonbuch exportieren", "", _EXPORT_FILTER
        )
        if not path_str:
            return
        path = Path(path_str)
        if path.suffix.lower() not in _WRITERS:
            # Endung aus dem gewählten Filter ableiten, falls der Nutzer keine angegeben hat.
            suffix = next((s for s in _WRITERS if s.lstrip(".") in selected_filter), ".xml")
            path = path.with_suffix(suffix)
        writer = _WRITERS[path.suffix.lower()]

        contacts = self._telefonbuch.all_contacts()
        writer(path, contacts)
        QMessageBox.information(
            self, "Export abgeschlossen", f"{len(contacts)} Kontakt(e) exportiert."
        )

    def import_from_box(self, phonebook_ids: list[int]) -> None:
        """*phonebook_ids* kommt aus MainWindow._open_phonebook_import_dialog()'s
        PhonebookPickerDialog - die Auswahl dort dient bereits als Bestätigung,
        daher kein zusätzlicher QMessageBox.question() mehr hier."""
        if not self._gateway.has_credentials or self._background_tasks.is_running(_IMPORT_KEY):
            return

        started = self._background_tasks.start(
            lambda: self._gateway.import_from_box(phonebook_ids),
            self,
            self._on_import_from_box_finished,
            self._on_import_from_box_failed,
            key=_IMPORT_KEY,
        )
        if started:
            self.import_from_box_availability_changed.emit(False)

    def _on_import_from_box_finished(self, imported: object) -> None:
        self.import_from_box_availability_changed.emit(self.can_import_from_box)
        QMessageBox.information(
            self,
            "Import abgeschlossen",
            f"{imported} Kontakt(e) von der Box importiert/aktualisiert.",
        )
        self._after_local_change()

    def _on_import_from_box_failed(self, error: FritzBoxError) -> None:
        self.import_from_box_availability_changed.emit(self.can_import_from_box)
        QMessageBox.critical(self, "Import fehlgeschlagen", str(error))
