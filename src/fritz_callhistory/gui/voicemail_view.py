"""Anrufbeantworter-Liste in "Drei Spalten": dieselben Zeilen und dieselbe Filterleiste wie die
Anrufliste (ohne Anrufart-Umschalter und Gruppierung). Abspielen, Gelesen-Markieren und Löschen
liegen im Detailbereich (``VoicemailPanel``); die Liste wählt nur aus und zeigt Neu-Punkte."""

from __future__ import annotations

import sqlite3
from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.db.repository import (
    LocalPhonebookRepository,
    VoicemailMessageRecord,
    VoicemailRepository,
)
from fritz_callhistory.gui.call_filter_bar import CallFilterBar
from fritz_callhistory.gui.call_list import (
    ITEM_ROLE,
    ROW_ROLE,
    CallRow,
    CallRowDelegate,
    plain_text,
)
from fritz_callhistory.gui.format import number_type_label
from fritz_callhistory.gui.person_list import format_duration, format_when
from fritz_callhistory.sync.caller_directory import CallerDirectory, CallerIdentity
from fritz_callhistory.sync.normalize import format_number_display

_EMPTY_TEXT = "Keine Nachrichten für diese Suche oder diesen Zeitraum."
_NOT_IN_PHONEBOOK = "nicht im Telefonbuch"
_LIST_PAGE = 0
_EMPTY_PAGE = 1


def voicemail_row(
    message: VoicemailMessageRecord,
    identity: CallerIdentity,
    number_types: dict[str, str],
    today: date | None = None,
) -> CallRow:
    """Zeile einer Nachricht. *number_types*: normalisierte Nummer -> Nummerntyp (Telefonbuch).

    Im Telefonbuch: Nummer und Nummerntyp. Sonst "nicht im Telefonbuch" (die Nummer steht dann
    schon als Name da, außer die Box lieferte einen eigenen Namen)."""
    in_phonebook = bool(identity.name) and not identity.is_anonymous
    name = identity.label(fallback_name=message.raw_name)
    shown = format_number_display(identity.number)
    show_number = not identity.is_anonymous and bool(shown) and name != shown
    if in_phonebook:
        sub = number_type_label(number_types.get(identity.number))
    elif identity.is_anonymous:
        sub = ""
    else:
        sub = _NOT_IN_PHONEBOOK
    return CallRow(
        name=name,
        kind="vm",
        number=shown if show_number else "",
        sub=sub,
        when=format_when(message.message_date, today),
        duration=format_duration(message.duration_seconds),
        unseen=message.is_new,
    )


class VoicemailView(QWidget):
    call_requested = Signal(str)
    new_voicemail_count_changed = Signal(int)
    message_selected = Signal(object)
    # Doppelklick auf eine Zeile: Wiedergabe im Detailbereich starten
    message_activated = Signal(object)

    def __init__(self, connection: sqlite3.Connection) -> None:
        super().__init__()
        self._voicemail_repo = VoicemailRepository(connection)
        self._local_phonebook = LocalPhonebookRepository(connection)
        self._caller_directory = CallerDirectory.for_connection(connection)
        self._new_voicemail_count = 0

        self.filter_bar = CallFilterBar()
        # Nachrichten haben keine Anrufart und werden nicht gruppiert.
        self.filter_bar.kind_seg.setVisible(False)
        self.filter_bar.group_check.setVisible(False)
        self.filter_bar.filter_changed.connect(self.reload)

        self._list = QListWidget()
        self._list.setObjectName("callList")
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setMouseTracking(True)
        self._list.setUniformItemSizes(True)
        self._list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setItemDelegate(CallRowDelegate(self._list))
        self._list.currentItemChanged.connect(self._on_current_item_changed)
        self._list.itemDoubleClicked.connect(self._on_item_double_clicked)

        self.empty_label = QLabel(_EMPTY_TEXT)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setProperty("role", "muted")

        self._pages = QStackedWidget()
        self._pages.addWidget(self._list)
        self._pages.addWidget(self.empty_label)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.filter_bar)
        layout.addWidget(self._pages)

        self.reload()

    @property
    def new_voicemail_count(self) -> int:
        return self._new_voicemail_count

    def reload(self) -> None:
        """Lädt die Liste neu (z.B. nach einem Sync oder einer Aktion); die Auswahl bleibt."""
        bar = self.filter_bar
        search = bar.search_text().strip()
        date_from, date_to = bar.date_from(), bar.date_to()
        everything = self._voicemail_repo.list_messages()
        # Eine gebatchte Abfrage für alle Nachrichten (rohe Box-Nummern)
        identities = self._caller_directory.identify_many([m.caller_number for m in everything])
        number_types = {
            n.number_normalized: n.number_type
            for contact in self._local_phonebook.list_all()
            for n in contact.numbers
        }
        # Der Zähler gehört zur Nav-Plakette und ignoriert die Filter.
        new_count = sum(1 for m in everything if m.is_new)

        current = self._list.currentItem()
        current_id = current.data(ITEM_ROLE).id if current is not None else None
        today = date.today()
        self._list.blockSignals(True)
        self._list.clear()
        selected_item = None
        for message in everything:
            identity = identities[message.caller_number]
            day = message.message_date[:10]
            if date_from and day < date_from.isoformat():
                continue
            if date_to and day > date_to.isoformat():
                continue
            if search and not self._matches(search, message, identity):
                continue
            if bar.only_unseen() and not message.is_new:
                continue
            row = voicemail_row(message, identity, number_types, today)
            item = QListWidgetItem(plain_text(row))
            item.setData(ROW_ROLE, row)
            item.setData(ITEM_ROLE, message)
            self._list.addItem(item)
            if message.id == current_id:
                selected_item = item
        if selected_item is not None:
            self._list.setCurrentItem(selected_item)
        self._list.blockSignals(False)
        self._pages.setCurrentIndex(_LIST_PAGE if self._list.count() else _EMPTY_PAGE)

        self._new_voicemail_count = new_count
        self.new_voicemail_count_changed.emit(new_count)

    @staticmethod
    def _matches(search: str, message: VoicemailMessageRecord, identity: CallerIdentity) -> bool:
        if CallerDirectory.matches(search, identity):
            return True
        return bool(message.raw_name) and search.casefold() in message.raw_name.casefold()

    def selected_message(self) -> VoicemailMessageRecord | None:
        item = self._list.currentItem()
        return item.data(ITEM_ROLE) if item is not None else None

    def dial_selected(self) -> None:
        message = self.selected_message()
        if message is not None and message.caller_number:
            self.call_requested.emit(message.caller_number)

    def _on_current_item_changed(self, current: QListWidgetItem | None, _previous) -> None:
        if current is not None:
            self.message_selected.emit(current.data(ITEM_ROLE))

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        self.message_activated.emit(item.data(ITEM_ROLE))
