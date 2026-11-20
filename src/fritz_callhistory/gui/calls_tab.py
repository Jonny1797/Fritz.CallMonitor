"""Anrufliste in "Drei Spalten": die eine Filterleiste über der flachen, chronologischen
Liste (AllCallsView) oder - mit "Nach Person gruppieren" - der Personenliste
(GroupedPeopleView). Beide sind Sichten auf dieselben Daten und teilen sich die Filterleiste."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from fritz_callhistory.gui.all_calls_view import AllCallsView
from fritz_callhistory.gui.grouped_view import GroupedPeopleView
from fritz_callhistory.sync.history import HistoryFilter

_FLAT_PAGE = 0
_GROUPED_PAGE = 1


class CallsTab(QWidget):
    call_requested = Signal(str)
    new_missed_calls_changed = Signal(int)
    live_call_ended = Signal()
    # Person in der gruppierten Ansicht gewählt (Schlüssel "c<id>" / "n<Nummer>")
    person_selected = Signal(str)

    def __init__(
        self,
        connection: sqlite3.Connection,
        today_provider: Callable[[], date] = date.today,
        now_provider: Callable[[], datetime] = datetime.now,
    ) -> None:
        super().__init__()
        self.all_calls_view = AllCallsView(
            connection, today_provider=today_provider, now_provider=now_provider
        )
        self.grouped_view = GroupedPeopleView(connection, today_provider=today_provider)

        # Die eine Filterleiste liegt über beiden Ansichten, damit "Nach Person gruppieren"
        # auch in der gruppierten Ansicht erreichbar bleibt.
        self._filter_bar = self.all_calls_view.filter_bar
        self._filter_bar.group_toggled.connect(self._set_grouped)
        self._filter_bar.filter_changed.connect(self._on_filter_changed)
        # Nach der Verbindung in AllCallsView, damit dessen globaler "gesehen"-Zeitpunkt schon steht.
        self._filter_bar.mark_seen_clicked.connect(self._on_filter_changed)
        self._grouped = False

        self._stack = QStackedWidget()
        self._stack.addWidget(self.all_calls_view)
        self._stack.addWidget(self.grouped_view)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._filter_bar)
        layout.addWidget(self._stack)

        self.all_calls_view.person_selected.connect(self.show_person)
        self.all_calls_view.call_requested.connect(self.call_requested.emit)
        self.all_calls_view.new_missed_calls_changed.connect(self.new_missed_calls_changed.emit)
        self.all_calls_view.live_call_ended.connect(self.live_call_ended.emit)
        self.grouped_view.person_selected.connect(self.person_selected.emit)
        self.grouped_view.call_requested.connect(self.call_requested.emit)

    @property
    def new_missed_calls_count(self) -> int:
        return self.all_calls_view.new_missed_calls_count

    def _history_filter(self) -> HistoryFilter:
        bar = self._filter_bar
        return HistoryFilter(
            search=bar.search_text(),
            date_from=bar.date_from(),
            date_to=bar.date_to(),
            kind=bar.kind(),
            only_unseen=bar.only_unseen(),
        )

    def _on_filter_changed(self) -> None:
        if self._grouped:
            self.grouped_view.set_filter(self._history_filter())

    def _set_grouped(self, grouped: bool) -> None:
        if self._filter_bar.group_check.isChecked() != grouped:
            self._filter_bar.group_check.setChecked(grouped)  # ruft _set_grouped erneut auf
            return
        self._grouped = grouped
        self._stack.setCurrentIndex(_GROUPED_PAGE if grouped else _FLAT_PAGE)
        # Die verborgene Ansicht lädt bei Filteränderungen nicht mit, daher beim Umschalten nach.
        if grouped:
            self.grouped_view.set_filter(self._history_filter())
        else:
            self.all_calls_view.reload()

    def focus_search(self) -> None:
        # Beide Ansichten teilen sich die Suche der Filterleiste.
        self.all_calls_view.focus_search()

    def dial_selected(self) -> None:
        grouped = self._stack.currentIndex() == _GROUPED_PAGE
        (self.grouped_view if grouped else self.all_calls_view).dial_selected()

    def show_person(self, person_key: str) -> None:
        """Wechselt in die gruppierte Ansicht und wählt die Person dort (ohne Signal)."""
        self._set_grouped(True)
        self.grouped_view.select_person(person_key)
        self.person_selected.emit(person_key)

    def reload_people(self) -> None:
        if self._grouped:
            self.grouped_view.reload()

    def reload(self) -> None:
        self.all_calls_view.reload()
        self.reload_people()

    def refresh_seen(self) -> None:
        self.all_calls_view.refresh_seen()
        self.reload_people()

    def on_live_ring(
        self,
        connection_id: str,
        caller_number: str,
        called_number: str,
        at: datetime | None = None,
    ) -> None:
        self.all_calls_view.on_live_ring(connection_id, caller_number, called_number, at)

    def on_live_connected(self, connection_id: str) -> None:
        self.all_calls_view.on_live_connected(connection_id)

    def on_live_disconnected(self, connection_id: str) -> None:
        self.all_calls_view.on_live_disconnected(connection_id)

    def clear_ended_live_calls(self) -> None:
        self.all_calls_view.clear_ended_live_calls()

    def clear_live_calls(self) -> None:
        self.all_calls_view.clear_live_calls()
