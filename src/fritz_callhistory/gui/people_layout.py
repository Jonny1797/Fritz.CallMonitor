"""Anordnung "Personen": links eine Seitenleiste mit Personen nach letzter Aktivität,
rechts der Verlauf der gewählten Person als Chat-Faden."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.db.repository import SyncStateRepository
from fritz_callhistory.fritz import call_types
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.backup_panel import BackupPanel
from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog
from fritz_callhistory.gui.main_layout import MainLayout
from fritz_callhistory.gui.window_chrome import ChromeBar
from fritz_callhistory.gui.models import install_debounced_search
from fritz_callhistory.gui.format import detail_text, format_when, kind_of
from fritz_callhistory.gui.person_list import ROW_ROLE, PersonRow, PersonRowDelegate
from fritz_callhistory.gui.person_thread import PersonThread
from fritz_callhistory.gui.running_call import RunningCallDisplay
from fritz_callhistory.gui.widgets import (
    FlowLayout,
    SegmentedControl,
    date_value,
    optional_date_edit,
    set_date_value,
)
from fritz_callhistory.gui.phonebook_view import PhonebookTab
from fritz_callhistory.sync.box_gateway import BoxGateway
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.sync.history import (
    HistoryFilter,
    PersonSummary,
    entries,
    people,
    person_header,
    unseen_totals,
)
from fritz_callhistory.sync.telefonbuch import Telefonbuch

_KEY_ROLE = Qt.ItemDataRole.UserRole

_KINDS = [("Alle", "all"), ("Neu", "new"), ("Verpasst", "missed"), ("AB", "voicemail")]
_MODES = [("Personen", "people"), ("Chronik", "chronicle")]
_SIDEBAR_WIDTH = 330
# (Beschriftung, Tage zurück ab heute; None = unbegrenzt, 0 = nur heute, "yesterday" = gestern)
_QUICK_RANGES = [
    ("Alles", None),
    ("Heute", 0),
    ("Gestern", "yesterday"),
    ("7 Tage", 6),
    ("30 Tage", 29),
]


class PeopleLayout(MainLayout):
    section_count = 0

    def __init__(
        self,
        connection: sqlite3.Connection,
        background_tasks: BackgroundTasks,
        gateway: BoxGateway,
    ) -> None:
        super().__init__()
        self._conn = connection
        self._people_list = QListWidget()
        self._people_list.setObjectName("peopleList")
        self._people_list.setItemDelegate(PersonRowDelegate(self._people_list))
        self._people_list.setFrameShape(QFrame.Shape.NoFrame)
        self._people_list.setMouseTracking(True)
        self._people_list.setUniformItemSizes(True)
        self._people_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._people_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._chronicle_mode = False
        self._building_filters = False
        self._filter = HistoryFilter()

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Name oder Nummer")
        self.search_edit.setClearButtonEnabled(True)
        self._search_action = self.search_edit.addAction(
            theme.icon("search", "muted"), QLineEdit.ActionPosition.LeadingPosition
        )
        self._search_timer = install_debounced_search(self.search_edit, self._on_filter_changed)
        self.mode_seg = SegmentedControl(_MODES)
        self.mode_seg.value_changed.connect(
            lambda value: self._on_mode_toggled(value == "chronicle")
        )
        self.kind_seg = SegmentedControl(_KINDS)
        self.kind_seg.value_changed.connect(lambda _value: self._on_filter_changed())
        self._quick_group = QButtonGroup(self)
        self._quick_buttons: list[tuple[QPushButton, object]] = []
        quick_row = QWidget()
        quick_flow = FlowLayout(quick_row, spacing=6)
        for label, value in _QUICK_RANGES:
            chip = QPushButton(label)
            chip.setCheckable(True)
            chip.setProperty("chip", True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, v=value: self._on_quick_chosen(v))
            self._quick_group.addButton(chip)
            self._quick_buttons.append((chip, value))
            quick_flow.addWidget(chip)
        self._quick_buttons[0][0].setChecked(True)
        self.from_edit = optional_date_edit()
        self.from_edit.setToolTip("Von")
        self.to_edit = optional_date_edit()
        self.to_edit.setToolTip("Bis")
        for edit in (self.from_edit, self.to_edit):
            edit.dateChanged.connect(lambda _: self._on_dates_edited())
        self.filter_hint = QLabel("Filter aktiv")
        self.filter_hint.setProperty("role", "small")
        self.reset_button = QPushButton("Alle Filter zurücksetzen")
        self.reset_button.setProperty("variant", "ghost")
        self.reset_button.setProperty("size", "small")
        self.reset_button.clicked.connect(self.reset_filters)
        self.mark_all_seen_button = QPushButton("Alle als gesehen markieren")
        self.mark_all_seen_button.setProperty("variant", "ghost")
        self.mark_all_seen_button.setProperty("size", "small")
        self.mark_all_seen_button.clicked.connect(self.mark_all_seen)
        self.new_contact_button = QPushButton("Kontakt")
        self.new_contact_button.setProperty("variant", "primary")
        self.new_contact_button.clicked.connect(self._on_new_contact_clicked)

        self._brand_icon = brand_icon = QLabel()
        brand = QLabel("Anrufverlauf")
        brand.setProperty("role", "brand")
        brand_row = QHBoxLayout()
        brand_row.setSpacing(8)
        brand_row.addWidget(brand_icon)
        brand_row.addWidget(brand, 1)
        brand_row.addWidget(self.new_contact_button)

        dates = QHBoxLayout()
        dates.setSpacing(6)
        dash = QLabel("–")
        dash.setProperty("role", "muted")
        dates.addWidget(self.from_edit, 1)
        dates.addWidget(dash)
        dates.addWidget(self.to_edit, 1)

        self._filter_row = QWidget()
        hint = QHBoxLayout(self._filter_row)
        hint.setContentsMargins(0, 0, 0, 0)
        hint.addWidget(self.filter_hint)
        hint.addStretch(1)
        hint.addWidget(self.reset_button)
        self._seen_row = QWidget()
        seen = QHBoxLayout(self._seen_row)
        seen.setContentsMargins(0, 0, 0, 0)
        seen.addStretch(1)
        seen.addWidget(self.mark_all_seen_button)

        top = QWidget()
        top.setObjectName("sidebarTop")
        top_box = QVBoxLayout(top)
        top_box.setContentsMargins(12, 12, 12, 12)
        top_box.setSpacing(10)
        top_box.addLayout(brand_row)
        top_box.addWidget(self.search_edit)
        top_box.addWidget(self.mode_seg)
        top_box.addWidget(self.kind_seg)
        range_box = QVBoxLayout()
        range_box.setSpacing(6)
        range_box.addWidget(quick_row)
        range_box.addLayout(dates)
        top_box.addLayout(range_box)
        top_box.addWidget(self._filter_row)
        top_box.addWidget(self._seen_row)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(_SIDEBAR_WIDTH)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(0, 0, 1, 0)
        side.setSpacing(0)
        side.addWidget(top)
        side.addWidget(self._people_list, 1)
        self._placeholder = QLabel("Person links auswählen.")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._thread = PersonThread(connection, background_tasks, gateway)
        self._thread.call_requested.connect(self.call_requested)
        self._thread.reset_filter_requested.connect(self.reset_filters)
        self._thread.contact_changed.connect(self._on_contact_changed)
        self._thread.person_seen.connect(lambda: self._refresh_sidebar())
        self._thread.messages_marked_read.connect(lambda: self._refresh_sidebar())
        self._right = QStackedWidget()
        self._right.addWidget(self._placeholder)
        self._right.addWidget(self._thread)
        self._people_list.currentItemChanged.connect(self._on_current_changed)

        # Telefonbuch-Importe/-Export laufen über dieselbe Logik wie in "Drei Spalten"
        # (die Ansicht selbst wird hier nicht angezeigt).
        self._phonebook_tab = PhonebookTab(connection, background_tasks, gateway)
        self._phonebook_tab.setParent(self)
        self._phonebook_tab.hide()
        self._phonebook_tab.contacts_changed.connect(self.reload)
        self._phonebook_tab.import_from_box_availability_changed.connect(
            self.import_from_box_availability_changed
        )
        self._backup_panel = BackupPanel(connection)
        self._backup_panel.backup_requested.connect(self.backup_requested)
        self._backup_panel.restore_requested.connect(self.restore_requested)
        self._backup_panel.import_from_box_requested.connect(self.box_import_requested)
        self._backup_panel.import_from_file_requested.connect(self.import_from_file)
        self._backup_panel.export_to_file_requested.connect(self.export_to_file)
        self._backup_panel.set_import_from_box_enabled(self._phonebook_tab.can_import_from_box)
        self._backup_dialog = QDialog(self)
        self._backup_dialog.setWindowTitle("Sicherung & Import")
        self._backup_dialog.resize(640, 380)
        QVBoxLayout(self._backup_dialog).addWidget(self._backup_panel)
        self.backup_button = QPushButton("Sicherung && Import")
        self._apply_icons()
        theme.signals.changed.connect(self._apply_icons)
        self.backup_button.setProperty("variant", "ghost")
        self.backup_button.setProperty("size", "small")
        self.backup_button.clicked.connect(self._backup_dialog.show)
        self.chrome = ChromeBar(header=False)
        self.chrome.add_trailing_widget(self.backup_button)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(sidebar)
        body.addWidget(self._right, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(body, 1)
        layout.addWidget(self.chrome)

        # Schwebende Karte unten rechts, solange ein Anruf läuft.
        self._running_call = RunningCallDisplay(connection, floating=True)
        self._running_call.setParent(self)
        self._running_call.person_requested.connect(self.show_person)
        # Verbindungs-IDs der per "Klingelt" gemeldeten Live calls (wie "Alle Anrufe").
        self._live_ids: set[str] = set()
        self._sync_filter_widgets()
        self.reload()

    # Filter
    def _current_filter(self) -> HistoryFilter:
        return HistoryFilter(
            search=self.search_edit.text().strip(),
            date_from=date_value(self.from_edit),
            date_to=date_value(self.to_edit),
            kind=self.kind_seg.value(),
        )

    def _sync_filter_widgets(self) -> None:
        self._filter = self._current_filter()
        self._filter_row.setVisible(self._filter.is_active)
        self._thread.set_filter(self._filter)

    def _on_filter_changed(self) -> None:
        if self._building_filters:
            return
        self._sync_filter_widgets()
        self.reload()

    def _on_dates_edited(self) -> None:
        if self._building_filters:
            return
        self._check_quick(None if self._has_dates() else "all")
        self._on_filter_changed()

    def _has_dates(self) -> bool:
        return date_value(self.from_edit) is not None or date_value(self.to_edit) is not None

    def _check_quick(self, value: object) -> None:
        """Markiert den Chip zum Zeitraum; "all" = "Alles", None = keiner (eigener Zeitraum)."""
        self._quick_group.setExclusive(False)
        for chip, chip_value in self._quick_buttons:
            chip.setChecked(chip_value == value if value != "all" else chip_value is None)
        self._quick_group.setExclusive(True)

    def _on_quick_chosen(self, value: object) -> None:
        today = date.today()
        self._building_filters = True
        try:
            if value is None:
                set_date_value(self.from_edit, None)
                set_date_value(self.to_edit, None)
            else:
                start = today - timedelta(days=1 if value == "yesterday" else value)
                end = start if value == "yesterday" or value == 0 else today
                set_date_value(self.from_edit, start)
                set_date_value(self.to_edit, end)
        finally:
            self._building_filters = False
        self._check_quick(value if value is not None else "all")
        self._on_filter_changed()

    def reset_filters(self) -> None:
        self.set_filter_state({})

    def _on_mode_toggled(self, chronicle: bool) -> None:
        self._chronicle_mode = chronicle
        self.reload()

    def filter_state(self) -> dict[str, Any]:
        f = self._current_filter()
        return {"search": f.search, "date_from": f.date_from, "date_to": f.date_to, "kind": f.kind}

    def set_filter_state(self, state: dict[str, Any]) -> None:
        self._building_filters = True
        try:
            self.search_edit.setText(state.get("search", ""))
            self.kind_seg.set_value(state.get("kind") or "all")
            set_date_value(self.from_edit, state.get("date_from"))
            set_date_value(self.to_edit, state.get("date_to"))
            self._check_quick(None if self._has_dates() else "all")
        finally:
            self._building_filters = False
        self._search_timer.stop()
        self._on_filter_changed()

    def _on_contact_changed(self, person_key: str) -> None:
        self._running_call.refresh_names()
        self._refresh_sidebar()
        if person_key:
            self.show_person(person_key)
        else:
            self._right.setCurrentWidget(self._placeholder)

    def _on_new_contact_clicked(self) -> None:
        dialog = ContactEditDialog(parent=self)
        if dialog.exec() != ContactEditDialog.DialogCode.Accepted:
            return
        contact_id = Telefonbuch(self._conn).create(dialog.contact_draft())
        CallerDirectory.for_connection(self._conn).refresh_names()
        self.reload()
        # Der neue Kontakt hat evtl. noch keine Einträge und steht dann nicht in der Liste.
        self._thread.show_person(f"c{contact_id}")
        self._right.setCurrentWidget(self._thread)

    def mark_all_seen(self) -> None:
        """"Alle als gesehen markieren": verschiebt den globalen Zeitpunkt auf jetzt."""
        SyncStateRepository(self._conn).set("missed_calls_last_seen_at", datetime.now().isoformat())
        self.reload()

    @staticmethod
    def _describe(person: PersonSummary) -> str:
        """Schlichter Text der Zeile (Barrierefreiheit/Tests); gezeichnet wird PersonRow."""
        what = (
            "Anrufbeantworter"
            if person.last_call_type is None
            else call_types.label(person.last_call_type)
        )
        try:
            when = datetime.fromisoformat(person.last_activity).strftime("%d.%m.%Y %H:%M")
        except ValueError:
            when = person.last_activity
        badge = f"  ({person.unseen_count} neu)" if person.unseen_count else ""
        return f"{person.label}{badge}\n{what} · {when}"

    @staticmethod
    def _person_row(person: PersonSummary) -> PersonRow:
        return PersonRow(
            name=person.label,
            kind=kind_of(person.last_call_type),
            detail=detail_text(person.last_call_type, person.last_duration_seconds),
            when=format_when(person.last_activity),
            badge=person.unseen_count,
            unseen=person.unseen_count > 0,
        )

    def _on_current_changed(self, current: QListWidgetItem | None, _previous) -> None:
        if current is None:
            self._right.setCurrentWidget(self._placeholder)
            return
        self._thread.show_person(current.data(_KEY_ROLE))
        self._right.setCurrentWidget(self._thread)

    def _apply_icons(self) -> None:
        """Icons setzen; läuft beim Aufbau und bei jedem Designwechsel."""
        self._search_action.setIcon(theme.icon("search", "muted"))
        self.new_contact_button.setIcon(theme.icon("plus", "accent-fg"))
        self._brand_icon.setPixmap(theme.icon_pixmap("phone", "fg", 16))
        self.backup_button.setIcon(theme.icon("archive", "muted"))

    def reload(self) -> None:
        self._backup_panel.refresh()
        selected = self._refresh_sidebar()
        if selected is not None and self._selected_key() == selected:
            self._thread.reload()
        elif selected is not None:
            self._right.setCurrentWidget(self._placeholder)

    def _refresh_sidebar(self) -> str | None:
        """Baut die Liste neu auf (Filter, Zähler); gibt den zuvor gewählten Schlüssel zurück."""
        selected = self._selected_key()
        # Signale pausieren: das Neuaufbauen der Liste soll den Faden nicht zurücksetzen.
        self._people_list.blockSignals(True)
        self._people_list.clear()
        if self._chronicle_mode:
            self._fill_chronicle(selected)
        else:
            for person in people(self._conn, self._filter):
                item = QListWidgetItem(self._describe(person))
                item.setData(_KEY_ROLE, person.key)
                item.setData(ROW_ROLE, self._person_row(person))
                self._people_list.addItem(item)
                if person.key == selected:
                    self._people_list.setCurrentItem(item)
        self._people_list.blockSignals(False)
        self._update_unseen_counts()
        return selected

    def _update_unseen_counts(self) -> None:
        missed, voicemails = unseen_totals(self._conn)
        self.kind_seg.set_badge("new", missed + voicemails)
        self.mark_all_seen_button.setEnabled(missed > 0)
        self._seen_row.setVisible(missed > 0)
        self.unseen_counts_changed.emit(missed, voicemails)

    def _fill_chronicle(self, selected: str | None) -> None:
        labels = {p.key: p.label for p in people(self._conn)}
        for entry in reversed(entries(self._conn, filter=self._filter)):
            what = (
                "Anrufbeantworter"
                if entry.call_type is None
                else call_types.label(entry.call_type)
            )
            try:
                when = datetime.fromisoformat(entry.date).strftime("%d.%m.%Y %H:%M")
            except ValueError:
                when = entry.date
            label = labels.get(entry.person_key, entry.number)
            item = QListWidgetItem(f"{label}\n{what} · {when}")
            item.setData(_KEY_ROLE, entry.person_key)
            item.setData(
                ROW_ROLE,
                PersonRow(
                    name=label,
                    kind=kind_of(entry.call_type),
                    detail=detail_text(entry.call_type, entry.duration_seconds),
                    when=format_when(entry.date),
                    unseen=entry.unseen,
                    chronicle=True,
                ),
            )
            self._people_list.addItem(item)
            if entry.person_key == selected and self._people_list.currentItem() is None:
                self._people_list.setCurrentItem(item)

    def _selected_key(self) -> str | None:
        item = self._people_list.currentItem()
        return item.data(_KEY_ROLE) if item else None

    def focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def dial_selected(self) -> None:
        key = self._selected_key()
        if key is None:
            return
        header = person_header(self._conn, key)
        if header.numbers:
            self.call_requested.emit(header.numbers[0][0])

    def show_person(self, person_key: str) -> None:
        for row in range(self._people_list.count()):
            item = self._people_list.item(row)
            if item.data(_KEY_ROLE) == person_key:
                self._people_list.setCurrentItem(item)
                return
        # Nicht in der Liste (noch ohne Einträge oder weggefiltert): Verlauf trotzdem öffnen.
        self._people_list.blockSignals(True)
        self._people_list.setCurrentItem(None)
        self._people_list.blockSignals(False)
        self._thread.show_person(person_key)
        self._right.setCurrentWidget(self._thread)

    # Live calls: nur die laufende Anzeige (die Chronik zeigt gespeicherte Einträge)
    def on_live_ring(self, connection_id: str, caller_number: str, called_number: str) -> None:
        self._live_ids.add(connection_id)
        self._running_call.ring(connection_id, caller_number)
        self._place_running_call()

    def on_live_connected(self, connection_id: str) -> None:
        self._running_call.connected(connection_id)
        self._place_running_call()

    def on_live_disconnected(self, connection_id: str) -> None:
        self._running_call.disconnected(connection_id)
        # Nur Live calls lösen den Sync aus, nicht z.B. das Ende eines ausgehenden Anrufs.
        if connection_id in self._live_ids:
            self._live_ids.discard(connection_id)
            self.live_call_ended.emit()

    def clear_live_calls(self) -> None:
        self._live_ids.clear()
        self._running_call.clear()

    def _place_running_call(self) -> None:
        card = self._running_call
        card.adjustSize()
        card.resize(max(card.sizeHint().width(), 320), card.sizeHint().height())
        card.move(self.width() - card.width() - 16, self.height() - card.height() - 16)
        card.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._running_call.isVisible():
            self._place_running_call()

    def refresh_backup_info(self) -> None:
        self._backup_panel.refresh()

    # Telefonbuch-Menüs und Sicherung & Import
    @property
    def can_import_from_box(self) -> bool:
        return self._phonebook_tab.can_import_from_box

    def refresh_import_from_box_enabled(self) -> None:
        self._backup_panel.set_import_from_box_enabled(self._phonebook_tab.can_import_from_box)

    def import_from_file(self) -> None:
        self._phonebook_tab.import_from_file()

    def export_to_file(self) -> None:
        self._phonebook_tab.export_to_file()

    def import_from_box(self, phonebook_ids: list[int]) -> None:
        self._phonebook_tab.import_from_box(phonebook_ids)
