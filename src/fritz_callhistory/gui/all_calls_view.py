"""Chronologische Anrufliste über alle Kontakte hinweg ("Drei Spalten"): kompakte Zeilen
(call_list.py) mit der einen Filterleiste (call_filter_bar.py)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.db.repository import (
    CallRepository,
    CallWithContact,
    LocalPhonebookRepository,
    PersonSeenRepository,
    SyncStateRepository,
)
from fritz_callhistory.fritz.call_types import CallType, counterparty_number
from fritz_callhistory.gui.call_filter_bar import CallFilterBar
from fritz_callhistory.gui.call_list import (
    ITEM_ROLE,
    ROW_ROLE,
    CallRowDelegate,
    call_row,
    live_call_row,
    plain_text,
)
from fritz_callhistory.gui.live_calls import LiveCall, LiveCallState
from fritz_callhistory.gui.models import (
    call_number,
    focus_search_edit,
    set_search_text_silently,
)
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.sync.history import GLOBAL_SEEN_KEY, is_unseen_call, person_key_of
from fritz_callhistory.sync.normalize import format_number_display

_ISO_DAY_START = "T00:00:00"
_ISO_DAY_END = "T23:59:59"
_EMPTY_TEXT = "Keine Einträge für diese Suche oder diesen Zeitraum."

# Anrufart der Filterleiste -> Box-Codes
_KIND_TYPES = {
    "in": (CallType.INCOMING, CallType.ACTIVE_INCOMING),
    "out": (CallType.OUTGOING, CallType.ACTIVE_OUTGOING),
    "missed": (CallType.MISSED,),
}
_KEY_ROLE = ITEM_ROLE + 1
_LIST_PAGE = 0
_EMPTY_PAGE = 1


class AllCallsView(QWidget):
    # Doppelklick auf eine Zeile: Schlüssel der Person ("c<id>" / "n<Nummer>")
    person_selected = Signal(str)
    new_missed_calls_changed = Signal(int)
    live_call_ended = Signal()
    call_requested = Signal(str)
    search_changed = Signal(str)
    # Ausgewählter Eintrag (CallWithContact oder LiveCall)
    call_selected = Signal(object)

    def __init__(
        self,
        connection: sqlite3.Connection,
        today_provider: Callable[[], date] = date.today,
        now_provider: Callable[[], datetime] = datetime.now,
    ) -> None:
        super().__init__()
        self._conn = connection
        self._calls_repo = CallRepository(connection)
        self._caller_directory = CallerDirectory.for_connection(connection)
        self._sync_state = SyncStateRepository(connection)
        self._person_seen_repo = PersonSeenRepository(connection)
        self._person_seen_by_number: dict[str, str] = {}
        self._today_provider = today_provider
        self._now_provider = now_provider
        self._new_missed_count = 0
        self._last_seen_at = self._load_or_init_last_seen_at()
        self._live_calls: dict[str, LiveCall] = {}
        # Geladene Einträge (Schlüssel, CallWithContact | LiveCall), vor "Nur ungesehene"
        self._entries: list[tuple[tuple, CallWithContact | LiveCall]] = []
        self._number_types: dict[str, str] = {}

        # Die Leiste gehört dem Container (CallsTab legt sie über die Liste, damit sie auch
        # in der gruppierten Ansicht sichtbar bleibt); die Liste legt sie selbst nicht ab.
        self.filter_bar = CallFilterBar()
        self.filter_bar.filter_changed.connect(self._reload)
        self.filter_bar.mark_seen_clicked.connect(self._on_mark_seen_clicked)
        self.filter_bar.search_changed.connect(self.search_changed.emit)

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
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._on_context_menu)

        self.empty_label = QLabel(_EMPTY_TEXT)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setProperty("role", "muted")

        self._pages = QStackedWidget()
        self._pages.addWidget(self._list)
        self._pages.addWidget(self.empty_label)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._pages)

        self._reload()

    @property
    def new_missed_calls_count(self) -> int:
        return self._new_missed_count

    def _load_or_init_last_seen_at(self) -> str:
        value = self._sync_state.get(GLOBAL_SEEN_KEY)
        if value is None:
            # Erstlauf (keine bestehende Installation oder Update mit bereits
            # vorhandener Historie): nichts rückwirkend als "neu" markieren.
            value = self._now_provider().isoformat()
            self._sync_state.set(GLOBAL_SEEN_KEY, value)
        return value

    def _on_mark_seen_clicked(self) -> None:
        self._last_seen_at = self._now_provider().isoformat()
        self._sync_state.set(GLOBAL_SEEN_KEY, self._last_seen_at)
        self._reload()

    def reload(self) -> None:
        """Lädt die Liste unter Beibehaltung des aktuellen Filters neu (z.B. nach einem Sync)."""
        # Frisch lesen: nach einem Wiederherstellen gilt der Zeitpunkt der Sicherung, und
        # "Personen" kann ihn zwischendurch verschoben haben.
        self._last_seen_at = self._load_or_init_last_seen_at()
        self._reload()

    def refresh_seen(self) -> None:
        """Zieht Hervorhebung und Zähler nach (z.B. wenn eine Person geöffnet wurde), ohne
        neu zu laden - die Auswahl bleibt erhalten."""
        self._person_seen_by_number = {}
        self._load_person_seen([call for _key, call in self._entries])
        self._present()
        self._refresh_new_missed_count()

    def search_text(self) -> str:
        return self.filter_bar.search_text()

    def set_search_text(self, text: str) -> None:
        set_search_text_silently(self.filter_bar.search_edit, self.filter_bar.search_timer, text)

    # Filterzustand (Schlüssel wie bei "Personen", siehe MainLayout.filter_state) ----------

    def filter_state(self) -> dict[str, Any]:
        bar = self.filter_bar
        kind, only_unseen = bar.kind(), bar.only_unseen()
        return {
            "search": bar.search_text(),
            "date_from": bar.date_from(),
            "date_to": bar.date_to(),
            # "Personen" kennt "Neu" (= nur ungesehene) statt der zwei Schalter
            "kind": "new" if only_unseen and kind == "all" else kind,
            "only_unseen": only_unseen,
        }

    def set_filter_state(self, state: dict[str, Any]) -> None:
        kind = state.get("kind") or "all"
        only_unseen = bool(state.get("only_unseen")) or kind == "new"
        if kind not in ("all", "in", "out", "missed"):
            kind = "all"
        self.filter_bar.set_state(
            search=state.get("search", ""),
            date_from=state.get("date_from"),
            date_to=state.get("date_to"),
            kind=kind,
            only_unseen=only_unseen,
        )
        self._reload()

    # Laden ---------------------------------------------------------------------------

    def _reload(self) -> None:
        bar = self.filter_bar
        search = bar.search_text()
        kind = bar.kind()
        date_from, date_to = bar.date_from(), bar.date_to()
        calls = self._calls_repo.all_calls(
            date_from=date_from.isoformat() + _ISO_DAY_START if date_from else None,
            date_to=date_to.isoformat() + _ISO_DAY_END if date_to else None,
            call_types=list(_KIND_TYPES[kind]) if kind in _KIND_TYPES else None,
            search=search,
        )
        live = self._matching_live_calls(search, kind, date_from, date_to)
        self._entries = [(("l", cid), call) for cid, call in live] + [
            (("c", call.id), call) for call in calls
        ]
        self._number_types = {
            n.number_normalized: n.number_type
            for contact in LocalPhonebookRepository(self._conn).list_all()
            for n in contact.numbers
        }
        self._person_seen_by_number = {}
        self._load_person_seen([call for _key, call in self._entries])
        self._present()
        self._refresh_new_missed_count()

    def _matching_live_calls(
        self, search: str, kind: str, date_from: date | None, date_to: date | None
    ) -> list[tuple[str, LiveCall]]:
        live_calls = sorted(
            self._live_calls.items(), key=lambda item: item[1].started_at, reverse=True
        )
        result = []
        for connection_id, call in live_calls:
            # Dieselbe Trefferlogik wie bei gespeicherten Anrufen (Caller directory)
            if search and not CallerDirectory.matches(search, call.identity):
                continue
            live_type = (
                call.ended_call_type if call.state is LiveCallState.ENDED else CallType.INCOMING
            )
            if kind in _KIND_TYPES and live_type not in _KIND_TYPES[kind]:
                continue
            day = call.started_at[:10]
            if date_from and day < date_from.isoformat():
                continue
            if date_to and day > date_to.isoformat():
                continue
            result.append((connection_id, call))
        return result

    def _present(self) -> None:
        """Baut die Zeilen aus den geladenen Einträgen auf (mit "Nur ungesehene"); die
        Auswahl bleibt erhalten."""
        only_unseen = self.filter_bar.only_unseen()
        today = self._today_provider()
        current = self._list.currentItem()
        current_key = current.data(_KEY_ROLE) if current is not None else None
        self._list.blockSignals(True)
        self._list.clear()
        selected_item = None
        for key, call in self._entries:
            unseen = self._is_unseen(call)
            if only_unseen and not unseen:
                continue
            if isinstance(call, LiveCall):
                row = live_call_row(
                    call, unseen=unseen, number_types=self._number_types, today=today
                )
            else:
                row = call_row(call, unseen=unseen, number_types=self._number_types, today=today)
            item = QListWidgetItem(plain_text(row))
            item.setData(ROW_ROLE, row)
            item.setData(ITEM_ROLE, call)
            item.setData(_KEY_ROLE, key)
            self._list.addItem(item)
            if key == current_key:
                selected_item = item
        if selected_item is not None:
            self._list.setCurrentItem(selected_item)
        self._list.blockSignals(False)
        self._pages.setCurrentIndex(_LIST_PAGE if self._list.count() else _EMPTY_PAGE)

    # Live-Anrufe ---------------------------------------------------------------------

    def on_live_ring(
        self,
        connection_id: str,
        caller_number: str,
        called_number: str,
        at: datetime | None = None,
    ) -> None:
        identity = self._caller_directory.register(caller_number)
        self._live_calls[connection_id] = LiveCall(
            caller_number=caller_number,
            called_number=called_number,
            identity=identity,
            started_at=(at or self._now_provider()).isoformat(),
        )
        self._reload()

    def on_live_connected(self, connection_id: str) -> None:
        live = self._live_calls.get(connection_id)
        if live is not None:
            live.state = LiveCallState.CONNECTED
            live.answered = True
            self._reload()

    def on_live_disconnected(self, connection_id: str) -> None:
        # Der Eintrag wird nicht sofort entfernt, sondern nur als beendet
        # markiert (siehe _matching_live_calls) - so bleibt die
        # Zeile sichtbar, bis der dadurch ausgelöste Sync (live_call_ended
        # -> MainWindow._trigger_sync) den echten Eintrag gebracht hat, statt
        # kurz zu verschwinden und dann wieder aufzutauchen.
        live = self._live_calls.get(connection_id)
        if live is not None:
            live.state = LiveCallState.ENDED
            self._reload()
            self.live_call_ended.emit()

    def clear_ended_live_calls(self) -> None:
        """Entfernt beendete Live-Anrufe, nachdem der dadurch ausgelöste Sync
        abgeschlossen ist (siehe MainWindow._on_sync_finished) - der echte,
        jetzt synchronisierte Eintrag ersetzt die Platzhalterzeile dann nahtlos."""
        ended_ids = [
            cid for cid, live in self._live_calls.items() if live.state is LiveCallState.ENDED
        ]
        for connection_id in ended_ids:
            del self._live_calls[connection_id]

    def clear_live_calls(self) -> None:
        """Verwirft alle laufend verfolgten Anrufe, z.B. wenn die CallMonitor-
        Verbindung abbricht und ihr Zustand nicht mehr vertrauenswürdig ist."""
        if self._live_calls:
            self._live_calls.clear()
            self._reload()

    # Gesehen -------------------------------------------------------------------------

    @staticmethod
    def _row_number(call) -> str | None:
        if isinstance(call, LiveCall):
            return call.caller_number
        return counterparty_number(call.call_type, call.caller_number, call.called_number)

    def _load_person_seen(self, rows: list) -> None:
        """Merkt sich je Nummer das "gesehen bis" ihrer Person (nur Personen mit Eintrag)."""
        seen = self._person_seen_repo.all()
        if not seen:
            return
        numbers = list({self._row_number(r) for r in rows})
        for raw, identity in self._caller_directory.identify_many(numbers).items():
            until = seen.get(person_key_of(identity))
            if until is not None and raw is not None:
                self._person_seen_by_number[raw] = until

    def _person_seen_until(self, call) -> str | None:
        number = self._row_number(call)
        return self._person_seen_by_number.get(number) if number is not None else None

    def _is_unseen(self, call: CallWithContact | LiveCall) -> bool:
        """Ungesehen: verpasst und nach dem globalen und dem Personen-Zeitpunkt."""
        person_seen = self._person_seen_until(call)
        if isinstance(call, LiveCall):
            return call.is_new_missed(max(self._last_seen_at, person_seen or ""))
        return is_unseen_call(call.call_type, call.call_date, self._last_seen_at, person_seen)

    def _refresh_new_missed_count(self) -> None:
        """Zahl der ungesehenen verpassten Anrufe - unabhängig von Suche und Filter."""
        missed = self._calls_repo.all_calls(
            date_from=self._last_seen_at, call_types=[CallType.MISSED]
        )
        self._load_person_seen(missed)
        count = sum(1 for c in missed if self._is_unseen(c))
        self._new_missed_count = count
        self.filter_bar.set_unseen_available(count > 0)
        self.new_missed_calls_changed.emit(count)

    # Auswahl und Aktionen ------------------------------------------------------------

    def _selected_call(self) -> CallWithContact | LiveCall | None:
        item = self._list.currentItem()
        return item.data(ITEM_ROLE) if item is not None else None

    def _on_current_item_changed(self, current: QListWidgetItem | None, _previous) -> None:
        if current is not None:
            self.call_selected.emit(current.data(ITEM_ROLE))

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        number = self._row_number(item.data(ITEM_ROLE))
        self.person_selected.emit(person_key_of(self._caller_directory.identify(number)))

    @staticmethod
    def _number_for(call: CallWithContact | LiveCall) -> str | None:
        if isinstance(call, LiveCall) or call.contact_is_anonymous:
            return None
        return call_number(call)

    def _on_context_menu(self, pos: QPoint) -> None:
        item = self._list.itemAt(pos)
        if item is None:
            return
        number = self._number_for(item.data(ITEM_ROLE))
        if not number:
            return
        menu = QMenu(self._list)
        menu.addAction(f"Anrufen: {format_number_display(number)}").triggered.connect(
            lambda: self.call_requested.emit(number)
        )
        menu.exec(self._list.viewport().mapToGlobal(pos))

    def focus_search(self) -> None:
        focus_search_edit(self.filter_bar.search_edit)

    def dial_selected(self) -> None:
        call = self._selected_call()
        if call is None:
            return
        number = self._number_for(call)
        if number is not None:
            self.call_requested.emit(number)
