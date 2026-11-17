"""Vereint AllCallsView (flache, chronologische Liste) und GroupedContactsView
(nach Nummer gruppiert, mit Suche + Detailansicht) hinter einem "Gruppieren"-
Umschalter - beides sind Sichten auf dieselben calls-Zeilen (siehe
contacts_view.py's Docstring), daher genügt ein QStackedWidget statt zweier
getrennter Tabs."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from fritz_callhistory.gui.all_calls_view import AllCallsView
from fritz_callhistory.gui.contacts_view import GroupedContactsView

_FLAT_PAGE = 0
_GROUPED_PAGE = 1


class CallsTab(QWidget):
    call_requested = Signal(str)
    number_double_clicked = Signal(str)
    new_missed_calls_changed = Signal(int)
    live_call_ended = Signal()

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
        self.contacts_view = GroupedContactsView(connection)

        # Die eine Filterleiste liegt über beiden Ansichten, damit "Nach Person gruppieren"
        # auch in der gruppierten Ansicht erreichbar bleibt.
        self._filter_bar = self.all_calls_view.filter_bar
        self._filter_bar.group_toggled.connect(self._set_grouped)
        self._filter_bar.filter_changed.connect(self._on_filter_changed)
        self.contacts_view.set_search_visible(False)
        self._grouped = False

        self._stack = QStackedWidget()
        self._stack.addWidget(self.all_calls_view)
        self._stack.addWidget(self.contacts_view)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._filter_bar)
        layout.addWidget(self._stack)

        self.all_calls_view.contact_selected.connect(self.show_contact)
        self.all_calls_view.call_requested.connect(self.call_requested.emit)
        self.all_calls_view.new_missed_calls_changed.connect(self.new_missed_calls_changed.emit)
        self.all_calls_view.live_call_ended.connect(self.live_call_ended.emit)
        self.contacts_view.call_requested.connect(self.call_requested.emit)
        self.contacts_view.number_double_clicked.connect(self.number_double_clicked.emit)
        # Beide Ansichten teilen sich einen Suchbegriff, obwohl sie eigene
        # QLineEdits haben (siehe deren "eigenständig testbar"-Docstrings) -
        # set_search_text() blockt die eigenen Signale beim Gegenstück, daher
        # keine Endlosschleife zwischen den beiden connect()-Aufrufen hier.
        self.all_calls_view.search_changed.connect(self.contacts_view.set_search_text)
        self.contacts_view.search_changed.connect(self.all_calls_view.set_search_text)

    @property
    def new_missed_calls_count(self) -> int:
        return self.all_calls_view.new_missed_calls_count

    def _on_filter_changed(self) -> None:
        # Die gruppierte Ansicht sucht nur nach Text (set_search_text lädt nicht selbst neu).
        if self._grouped:
            self.contacts_view.reload_contacts()

    def _set_grouped(self, grouped: bool) -> None:
        if self._filter_bar.group_check.isChecked() != grouped:
            self._filter_bar.group_check.setChecked(grouped)  # ruft _set_grouped erneut auf
            return
        self._grouped = grouped
        self._stack.setCurrentIndex(_GROUPED_PAGE if grouped else _FLAT_PAGE)
        # Reload holt einen Suchtext nach, der eintraf, während diese Ansicht
        # verborgen war (set_search_text() selbst reloadet nicht, um bei
        # jedem Tastenanschlag in der jeweils anderen, sichtbaren Ansicht
        # keine ungenutzte Query auf der verborgenen zu feuern).
        if grouped:
            self.contacts_view.reload_contacts()
        else:
            self.all_calls_view.reload()

    def focus_search(self) -> None:
        # Beide Ansichten teilen sich die Suche der Filterleiste.
        self.all_calls_view.focus_search()

    def dial_selected(self) -> None:
        self._stack.currentWidget().dial_selected()

    def show_contact(self, contact_id: int) -> None:
        self._set_grouped(True)
        self.contacts_view.show_contact(contact_id)

    def reload_contacts(self) -> None:
        self.contacts_view.reload_contacts()

    def reload(self) -> None:
        self.all_calls_view.reload()

    def refresh_seen(self) -> None:
        self.all_calls_view.refresh_seen()

    def on_live_ring(self, connection_id: str, caller_number: str, called_number: str) -> None:
        self.all_calls_view.on_live_ring(connection_id, caller_number, called_number)

    def on_live_connected(self, connection_id: str) -> None:
        self.all_calls_view.on_live_connected(connection_id)

    def on_live_disconnected(self, connection_id: str) -> None:
        self.all_calls_view.on_live_disconnected(connection_id)

    def clear_ended_live_calls(self) -> None:
        self.all_calls_view.clear_ended_live_calls()

    def clear_live_calls(self) -> None:
        self.all_calls_view.clear_live_calls()
