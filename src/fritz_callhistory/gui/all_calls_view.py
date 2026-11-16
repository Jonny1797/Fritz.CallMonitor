"""Chronologische Anrufliste über alle Kontakte hinweg, mit Datumsfilter.

Ergänzt die kontaktzentrierte Detailansicht (contact_detail.py) um eine
zeitraumbasierte Sicht, ähnlich der nativen Anrufliste der Fritz!Box.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, QModelIndex, Signal
from PySide6.QtWidgets import (
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.db.repository import (
    CallRepository,
    PersonSeenRepository,
    SyncStateRepository,
)
from fritz_callhistory.fritz.call_types import CallType, counterparty_number
from fritz_callhistory.gui.models import (
    ALL_CALLS_COLUMNS,
    configure_table,
    AllCallsListModel,
    ColumnSortProxy,
    call_number,
    focus_search_edit,
    install_call_context_menu,
    install_debounced_search,
    selected_source_row,
    set_search_text_silently,
)
from fritz_callhistory.gui.live_calls import LiveCall, LiveCallState
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.sync.history import person_key_of

_ISO_DAY_START = "T00:00:00"
_ISO_DAY_END = "T23:59:59"
_LAST_SEEN_KEY = "missed_calls_last_seen_at"


class AllCallsView(QWidget):
    contact_selected = Signal(int)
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
        self._calls_repo = CallRepository(connection)
        self._caller_directory = CallerDirectory.for_connection(connection)
        self._sync_state = SyncStateRepository(connection)
        self._person_seen_repo = PersonSeenRepository(connection)
        self._person_seen_by_number: dict[str, str] = {}
        self._today_provider = today_provider
        self._now_provider = now_provider
        self._filter_enabled = False
        self._new_missed_only = False
        self._new_missed_count = 0
        self._last_seen_at = self._load_or_init_last_seen_at()
        self._live_calls: dict[str, LiveCall] = {}

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Suche nach Name oder Nummer …")
        self._search_timer = install_debounced_search(self._search_edit, self._reload)
        self._search_edit.textChanged.connect(self.search_changed.emit)

        today = QDate(self._today_provider())
        self._from_edit = QDateEdit(today)
        self._from_edit.setCalendarPopup(True)
        self._to_edit = QDateEdit(today)
        self._to_edit.setCalendarPopup(True)
        self._from_edit.dateChanged.connect(self._on_date_edited)
        self._to_edit.dateChanged.connect(self._on_date_edited)

        self._today_button = QPushButton("Heute")
        self._last_7_days_button = QPushButton("Letzte 7 Tage")
        self._this_month_button = QPushButton("Dieser Monat")
        self._all_button = QPushButton("Alle")
        self._new_missed_button = QPushButton("Neu verpasst")
        self._today_button.clicked.connect(self._apply_preset_today)
        self._last_7_days_button.clicked.connect(self._apply_preset_last_7_days)
        self._this_month_button.clicked.connect(self._apply_preset_this_month)
        self._all_button.clicked.connect(self._apply_preset_all)
        self._new_missed_button.clicked.connect(self._apply_preset_new_missed)

        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Von:"))
        filter_row.addWidget(self._from_edit)
        filter_row.addWidget(QLabel("Bis:"))
        filter_row.addWidget(self._to_edit)
        filter_row.addStretch()
        filter_row.addWidget(self._today_button)
        filter_row.addWidget(self._last_7_days_button)
        filter_row.addWidget(self._this_month_button)
        filter_row.addWidget(self._all_button)
        filter_row.addWidget(self._new_missed_button)

        # Eigene Zeile für "Als gesehen markieren": im Unterschied zu den
        # Presets oben (reine Sichtfilter) verändert dieser Button
        # persistenten Zustand (last_seen_at in der DB) - bewusst visuell
        # abgesetzt, um Verwechslung mit einem reinen Filter-Klick zu vermeiden.
        self._new_missed_count_label = QLabel()
        self._mark_seen_button = QPushButton("Alle als gesehen markieren")
        self._mark_seen_button.setToolTip("Alle neu verpassten Anrufe als gesehen markieren")
        self._mark_seen_button.clicked.connect(self._on_mark_seen_clicked)

        action_row = QHBoxLayout()
        action_row.addWidget(self._new_missed_count_label)
        action_row.addStretch()
        action_row.addWidget(self._mark_seen_button)

        self._model = AllCallsListModel()
        self._proxy = ColumnSortProxy(
            row_getter=self._model.call_at,
            columns=ALL_CALLS_COLUMNS,
        )
        self._proxy.setSourceModel(self._model)

        self._table = QTableView()
        configure_table(self._table, self._proxy)
        self._table.doubleClicked.connect(self._on_row_double_clicked)
        self._table.selectionModel().selectionChanged.connect(self._on_selection_changed)
        install_call_context_menu(
            self._table, self._proxy, self._number_for_row, self.call_requested.emit
        )

        layout = QVBoxLayout(self)
        layout.addWidget(self._search_edit)
        layout.addLayout(filter_row)
        layout.addLayout(action_row)
        layout.addWidget(self._table)

        self._reload()

    @property
    def new_missed_calls_count(self) -> int:
        return self._new_missed_count

    def _load_or_init_last_seen_at(self) -> str:
        value = self._sync_state.get(_LAST_SEEN_KEY)
        if value is None:
            # Erstlauf (keine bestehende Installation oder Update mit bereits
            # vorhandener Historie): nichts rückwirkend als "neu" markieren.
            value = self._now_provider().isoformat()
            self._sync_state.set(_LAST_SEEN_KEY, value)
        return value

    def _set_range(self, from_date: date, to_date: date) -> None:
        self._new_missed_only = False
        self._from_edit.blockSignals(True)
        self._to_edit.blockSignals(True)
        self._from_edit.setDate(QDate(from_date))
        self._to_edit.setDate(QDate(to_date))
        self._from_edit.blockSignals(False)
        self._to_edit.blockSignals(False)
        self._filter_enabled = True
        self._reload()

    def _apply_preset_today(self) -> None:
        today = self._today_provider()
        self._set_range(today, today)

    def _apply_preset_last_7_days(self) -> None:
        today = self._today_provider()
        self._set_range(today - timedelta(days=6), today)

    def _apply_preset_this_month(self) -> None:
        today = self._today_provider()
        self._set_range(today.replace(day=1), today)

    def _apply_preset_all(self) -> None:
        self._new_missed_only = False
        self._filter_enabled = False
        self._reload()

    def _apply_preset_new_missed(self) -> None:
        self._filter_enabled = False
        self._new_missed_only = True
        self._reload()

    def _on_date_edited(self, _value: QDate) -> None:
        self._new_missed_only = False
        self._filter_enabled = True
        self._reload()

    def _on_mark_seen_clicked(self) -> None:
        self._last_seen_at = self._now_provider().isoformat()
        self._sync_state.set(_LAST_SEEN_KEY, self._last_seen_at)
        self._reload()

    def reload(self) -> None:
        """Lädt die Liste unter Beibehaltung des aktuellen Filters neu (z.B. nach einem Sync)."""
        self._reload()

    def refresh_seen(self) -> None:
        """Zieht Hervorhebung und Zähler nach (z.B. wenn eine Person geöffnet wurde), ohne
        die Liste neu aufzubauen - die Auswahl bleibt erhalten."""
        self._person_seen_by_number = {}
        self._load_person_seen([self._model.call_at(r) for r in range(self._model.rowCount())])
        self._model.set_last_seen_at(self._last_seen_at)  # löst das Neuzeichnen aus
        self._refresh_new_missed_count()

    def search_text(self) -> str:
        return self._search_edit.text()

    def set_search_text(self, text: str) -> None:
        set_search_text_silently(self._search_edit, self._search_timer, text)

    def _reload(self) -> None:
        search = self._search_edit.text()
        self._person_seen_by_number = {}
        if self._new_missed_only:
            calls = self._calls_repo.all_calls(
                date_from=self._last_seen_at, call_types=[CallType.MISSED], search=search
            )
        elif self._filter_enabled:
            date_from = self._from_edit.date().toPython().isoformat() + _ISO_DAY_START
            date_to = self._to_edit.date().toPython().isoformat() + _ISO_DAY_END
            calls = self._calls_repo.all_calls(date_from=date_from, date_to=date_to, search=search)
        else:
            calls = self._calls_repo.all_calls(search=search)

        self._load_person_seen(calls)
        if self._new_missed_only:
            calls = [c for c in calls if self._is_unseen(c)]
        rows: list = list(calls)
        if not self._new_missed_only:
            # Live-Anrufe (klingelt/verbunden) immer oben zeigen, ausser im
            # "Neu verpasst"-Preset - der ist semantisch nur für bereits
            # abgeschlossene, verpasste Anrufe gedacht.
            rows = self._matching_live_calls(search) + rows

        self._load_person_seen(rows)
        self._model.set_person_seen_until(self._person_seen_until)
        self._model.set_calls(rows)
        self._model.set_last_seen_at(self._last_seen_at)
        # precomputed nur ohne aktive Suche verwenden: die globale "neu
        # verpasst"-Badge (new_missed_calls_changed) und der "als gesehen
        # markieren"-Button sollen sich nicht mit der Trefferzahl der Suche
        # verändern, sondern nur die tatsächliche Anzahl ungesehener Anrufe
        # widerspiegeln - _refresh_new_missed_count() rechnet sonst ohnehin
        # separat (ungefiltert) nach.
        self._refresh_new_missed_count(
            precomputed=calls if (self._new_missed_only and not search) else None
        )

    def _matching_live_calls(self, search: str = "") -> list[LiveCall]:
        live_calls = sorted(self._live_calls.values(), key=lambda c: c.started_at, reverse=True)
        # Dieselbe Trefferlogik wie bei gespeicherten Anrufen (Caller directory)
        return [c for c in live_calls if not search or CallerDirectory.matches(search, c.identity)]

    def on_live_ring(self, connection_id: str, caller_number: str, called_number: str) -> None:
        identity = self._caller_directory.register(caller_number)
        self._live_calls[connection_id] = LiveCall(
            caller_number=caller_number,
            called_number=called_number,
            identity=identity,
            started_at=self._now_provider().isoformat(),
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
        ended_ids = [cid for cid, live in self._live_calls.items() if live.state is LiveCallState.ENDED]
        for connection_id in ended_ids:
            del self._live_calls[connection_id]

    def clear_live_calls(self) -> None:
        """Verwirft alle laufend verfolgten Anrufe, z.B. wenn die CallMonitor-
        Verbindung abbricht und ihr Zustand nicht mehr vertrauenswürdig ist."""
        if self._live_calls:
            self._live_calls.clear()
            self._reload()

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

    def _is_unseen(self, call) -> bool:
        return call.call_date > (self._person_seen_until(call) or "")

    def _refresh_new_missed_count(self, precomputed: list | None = None) -> None:
        if precomputed is not None:
            count = len(precomputed)
        else:
            missed = self._calls_repo.all_calls(
                date_from=self._last_seen_at, call_types=[CallType.MISSED]
            )
            self._load_person_seen(missed)
            count = sum(1 for c in missed if self._is_unseen(c))
        self._new_missed_count = count
        self._new_missed_count_label.setText(f"{count} neu verpasst" if count else "")
        self._mark_seen_button.setEnabled(count > 0)
        self.new_missed_calls_changed.emit(count)

    def _on_selection_changed(self, *_args) -> None:
        row = selected_source_row(self._table, self._proxy)
        if row is not None:
            self.call_selected.emit(self._model.call_at(row))

    def _on_row_double_clicked(self, index: QModelIndex) -> None:
        if self._model.column_id(index.column()) != "name_number":
            return
        source_row = self._proxy.mapToSource(index).row()
        call = self._model.call_at(source_row)
        contact_id = call.identity.caller_id if isinstance(call, LiveCall) else call.contact_id
        if contact_id is None:
            return  # Live-Anruf ohne Caller (sollte nach register() nicht vorkommen)
        self.contact_selected.emit(contact_id)

    def _number_for_row(self, row: int) -> str | None:
        call = self._model.call_at(row)
        if isinstance(call, LiveCall) or call.contact_is_anonymous:
            return None
        return call_number(call)

    def focus_search(self) -> None:
        focus_search_edit(self._search_edit)

    def dial_selected(self) -> None:
        row = selected_source_row(self._table, self._proxy)
        if row is None:
            return
        number = self._number_for_row(row)
        if number is not None:
            self.call_requested.emit(number)
