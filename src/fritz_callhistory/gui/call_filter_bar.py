"""Die eine Filterleiste der Anrufliste ("Drei Spalten", .a-tools im Mockup): Suche, Datum
von-bis, Anrufart, "Nach Person gruppieren", "Nur ungesehene" und "Alle als gesehen
markieren". Die Leiste hält nur Zustand und meldet Änderungen; gefiltert wird in der Liste."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QLabel, QLineEdit, QPushButton, QWidget

from fritz_callhistory.gui import theme
from fritz_callhistory.gui.models import install_debounced_search
from fritz_callhistory.gui.widgets import (
    FlowLayout,
    SegmentedControl,
    date_value,
    optional_date_edit,
    set_date_value,
)

KINDS = [("Alle", "all"), ("Eingehend", "in"), ("Ausgehend", "out"), ("Verpasst", "missed")]


class CallFilterBar(QWidget):
    # Suchtext (sofort, ungedebounced) - für Ansichten, die ihn spiegeln
    search_changed = Signal(str)
    # Suche (nach Debounce), Datum, Anrufart oder "Nur ungesehene" geändert
    filter_changed = Signal()
    group_toggled = Signal(bool)
    mark_seen_clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("callFilterBar")
        # Ohne das zeichnet ein QWidget-Kind den QSS-Rahmen (#callFilterBar) nicht.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Name oder Nummer suchen")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(200)
        self._search_action = self.search_edit.addAction(
            theme.icon("search", "muted"), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search_timer = install_debounced_search(self.search_edit, self.filter_changed.emit)
        self.search_edit.textChanged.connect(self.search_changed.emit)

        self.from_edit = optional_date_edit()
        self.from_edit.setToolTip("Von")
        self.to_edit = optional_date_edit()
        self.to_edit.setToolTip("Bis")
        self.from_edit.dateChanged.connect(lambda _d: self.filter_changed.emit())
        self.to_edit.dateChanged.connect(lambda _d: self.filter_changed.emit())

        self.kind_seg = SegmentedControl(KINDS)
        self.kind_seg.value_changed.connect(lambda _v: self.filter_changed.emit())

        self.group_check = QCheckBox("Nach Person gruppieren")
        self.group_check.toggled.connect(self.group_toggled.emit)
        self.unseen_check = QCheckBox("Nur ungesehene")
        self.unseen_check.toggled.connect(lambda _c: self.filter_changed.emit())

        self.mark_seen_button = QPushButton("Alle als gesehen markieren")
        self.mark_seen_button.setProperty("variant", "ghost")
        self.mark_seen_button.setProperty("size", "small")
        self.mark_seen_button.setToolTip("Alle ungesehenen Anrufe als gesehen markieren")
        self.mark_seen_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mark_seen_button.clicked.connect(self.mark_seen_clicked.emit)
        self.mark_seen_button.setVisible(False)

        flow = FlowLayout(self, spacing=8)
        flow.setContentsMargins(10, 10, 10, 10)
        flow.addWidget(self.search_edit)
        flow.addWidget(self.from_edit)
        flow.addWidget(QLabel("–"))
        flow.addWidget(self.to_edit)
        flow.addWidget(self.kind_seg)
        flow.addWidget(self.group_check)
        flow.addWidget(self.unseen_check)
        flow.addWidget(self.mark_seen_button)

        theme.signals.changed.connect(self._apply_icons)

    def _apply_icons(self) -> None:
        self._search_action.setIcon(theme.icon("search", "muted"))

    # Zustand --------------------------------------------------------------

    def search_text(self) -> str:
        return self.search_edit.text()

    def date_from(self) -> date | None:
        return date_value(self.from_edit)

    def date_to(self) -> date | None:
        return date_value(self.to_edit)

    def kind(self) -> str:
        return self.kind_seg.value()

    def only_unseen(self) -> bool:
        return self.unseen_check.isChecked()

    def set_state(
        self,
        *,
        search: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        kind: str = "all",
        only_unseen: bool = False,
    ) -> None:
        """Übernimmt den Zustand ohne Signale; die Liste lädt danach selbst neu."""
        for widget in (
            self.search_edit,
            self.from_edit,
            self.to_edit,
            self.kind_seg,
            self.unseen_check,
        ):
            widget.blockSignals(True)
        try:
            if search is not None:
                self.search_edit.setText(search)
            set_date_value(self.from_edit, date_from)
            set_date_value(self.to_edit, date_to)
            self.kind_seg.set_value(kind)
            self.unseen_check.setChecked(only_unseen)
        finally:
            for widget in (
                self.search_edit,
                self.from_edit,
                self.to_edit,
                self.kind_seg,
                self.unseen_check,
            ):
                widget.blockSignals(False)
        self.search_timer.stop()

    def set_unseen_available(self, available: bool) -> None:
        """ "Alle als gesehen markieren" nur zeigen, solange es Ungesehene gibt."""
        self.mark_seen_button.setVisible(available)
