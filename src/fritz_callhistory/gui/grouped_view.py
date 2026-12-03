"""Gruppierte Anrufliste ("Nach Person gruppieren", .a-group-row im Mockup): eine Zeile je
Person mit Avatar, Name, "n Einträge · zuletzt …", Anzahl je Anruftyp und Ungesehen-Badge.

Die Gruppierung kommt aus sync/history.py (Person = Telefonbuch-Kontakt mit allen Nummern,
sonst ein einzelner Caller, alle anonymen zusammen). Die Ansicht kennt weder Filterleiste noch
Detailbereich: sie bekommt einen ``HistoryFilter`` und meldet die gewählte Person."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.gui import theme
from fritz_callhistory.gui.format import entry_count_text, format_when, initials, kind_of
from fritz_callhistory.gui.person_list import ROW_ROLE
from fritz_callhistory.gui.widgets import badge_width, paint_badge
from fritz_callhistory.sync.history import (
    HistoryFilter,
    PersonSummary,
    people,
    person_header,
)

_ROW_HEIGHT = 58
_PAD_X = 12
_AVATAR = 36
_GAP = 10
_KEY_ROLE = ROW_ROLE + 10
_LIST_PAGE = 0
_EMPTY_PAGE = 1
_EMPTY_TEXT = "Keine Einträge für diese Suche oder diesen Zeitraum."
# Reihenfolge der Zähler in der Zeile; nur Typen mit Anzahl > 0 erscheinen.
_KIND_ORDER = ("in", "out", "missed", "rejected", "vm")
_KIND_TOKENS = {"in": "in", "out": "out", "missed": "missed", "rejected": "rej", "vm": "vm"}


@dataclass
class GroupRow:
    name: str
    entry_count: int
    when: str  # "zuletzt"-Zeitangabe, bereits formatiert
    # Anzahl je Typ ("in", "out", "missed", "rejected", "vm"), nur Werte > 0
    counts: dict[str, int] = field(default_factory=dict)
    unseen: int = 0

    @property
    def sub(self) -> str:
        return f"{entry_count_text(self.entry_count)} · zuletzt {self.when}"


def group_row(person: PersonSummary, today: date | None = None) -> GroupRow:
    counts: dict[str, int] = {}
    for call_type, count in person.type_counts.items():
        kind = kind_of(call_type)
        counts[kind] = counts.get(kind, 0) + count
    ordered = {kind: counts[kind] for kind in _KIND_ORDER if counts.get(kind)}
    return GroupRow(
        name=person.label,
        entry_count=person.entry_count,
        when=format_when(person.last_activity, today),
        counts=ordered,
        unseen=person.unseen_count,
    )


def plain_text(row: GroupRow) -> str:
    parts = [row.name, row.sub]
    if row.unseen:
        parts.append(f"{row.unseen} ungesehen")
    return " · ".join(parts)


class GroupRowDelegate(QStyledItemDelegate):
    def sizeHint(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        return QSize(option.rect.width(), _ROW_HEIGHT)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        row: GroupRow | None = index.data(ROW_ROLE)
        if row is None:
            super().paint(painter, option, index)
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected:
            painter.fillRect(rect, theme.color("accent-soft"))
        elif hover:
            painter.fillRect(rect, theme.color("surface-2"))
        painter.setPen(QPen(theme.color("line"), 1))
        y = rect.bottom() + 0.5
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right() + 1, y))

        circle = QRectF(
            rect.left() + _PAD_X, rect.center().y() - _AVATAR / 2, _AVATAR, _AVATAR
        ).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setBrush(theme.color("surface-2"))
        painter.drawEllipse(circle)
        painter.setFont(theme.sans_font(13, QFont.Weight.DemiBold))
        painter.setPen(theme.color("muted"))
        painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, initials(row.name))

        right_width = self._paint_right(painter, rect, row)

        text_left = rect.left() + _PAD_X + _AVATAR + _GAP
        text_width = rect.right() - _PAD_X - right_width - _GAP - text_left
        name_font = theme.sans_font(14, QFont.Weight.Bold if row.unseen else QFont.Weight.Normal)
        name_metrics = QFontMetrics(name_font)
        sub_font = theme.sans_font(12)
        sub_metrics = QFontMetrics(sub_font)
        top = rect.center().y() - (name_metrics.height() + 2 + sub_metrics.height()) / 2
        painter.setFont(name_font)
        painter.setPen(theme.color("fg"))
        painter.drawText(
            QRectF(text_left, top, text_width, name_metrics.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            name_metrics.elidedText(row.name, Qt.TextElideMode.ElideRight, int(text_width)),
        )
        painter.setFont(sub_font)
        painter.setPen(theme.color("muted"))
        painter.drawText(
            QRectF(text_left, top + name_metrics.height() + 2, text_width, sub_metrics.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            sub_metrics.elidedText(row.sub, Qt.TextElideMode.ElideRight, int(text_width)),
        )
        painter.restore()

    @staticmethod
    def _paint_right(painter: QPainter, rect: QRectF, row: GroupRow) -> float:
        """Zähler mit Typ-Icons oben, Badge darunter (rechtsbündig); liefert die Breite."""
        count_font = theme.mono_font(12)
        metrics = QFontMetrics(count_font)
        icon_size, icon_gap, item_gap = 12, 2, 8
        widths = [
            icon_size + icon_gap + metrics.horizontalAdvance(str(n)) for n in row.counts.values()
        ]
        counts_width = sum(widths) + item_gap * max(len(widths) - 1, 0)
        badge_text = str(row.unseen) if row.unseen else ""
        badge_w = badge_width(badge_text) if badge_text else 0
        width = max(counts_width, badge_w)
        right = rect.right() - _PAD_X
        block = metrics.height() + (4 + 20 if badge_text else 0)
        top = rect.center().y() - block / 2
        x = right - counts_width
        for (kind, count), item_width in zip(row.counts.items(), widths, strict=True):
            token = _KIND_TOKENS[kind]
            painter.drawPixmap(
                QPointF(x, top + (metrics.height() - icon_size) / 2),
                theme.icon_pixmap(kind, token, icon_size),
            )
            painter.setFont(count_font)
            painter.setPen(theme.color(token))
            painter.drawText(
                QRectF(x + icon_size + icon_gap, top, item_width, metrics.height()),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                str(count),
            )
            x += item_width + item_gap
        if badge_text:
            paint_badge(
                painter,
                QRectF(right - badge_w, top + metrics.height() + 4, badge_w, 20),
                badge_text,
            )
        return width


class GroupedPeopleView(QWidget):
    # Schlüssel der gewählten Person ("c<id>" / "n<Nummer>")
    person_selected = Signal(str)
    call_requested = Signal(str)

    def __init__(
        self,
        connection: sqlite3.Connection,
        today_provider: Callable[[], date] = date.today,
    ) -> None:
        super().__init__()
        self._conn = connection
        self._today_provider = today_provider
        self._filter = HistoryFilter()

        self._list = QListWidget()
        self._list.setObjectName("callList")
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setMouseTracking(True)
        self._list.setUniformItemSizes(True)
        self._list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setItemDelegate(GroupRowDelegate(self._list))
        self._list.currentItemChanged.connect(self._on_current_changed)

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

        self.reload()

    def set_filter(self, history_filter: HistoryFilter) -> None:
        self._filter = history_filter
        self.reload()

    def reload(self) -> None:
        """Baut die Zeilen neu auf; die gewählte Person bleibt gewählt, ohne ein Signal."""
        current = self._list.currentItem()
        current_key = current.data(_KEY_ROLE) if current is not None else None
        today = self._today_provider()
        self._list.blockSignals(True)
        self._list.clear()
        for person in people(self._conn, self._filter):
            row = group_row(person, today)
            item = QListWidgetItem(plain_text(row))
            item.setData(ROW_ROLE, row)
            item.setData(_KEY_ROLE, person.key)
            self._list.addItem(item)
            if person.key == current_key:
                self._list.setCurrentItem(item)
        self._list.blockSignals(False)
        self._pages.setCurrentIndex(_LIST_PAGE if self._list.count() else _EMPTY_PAGE)

    def select_person(self, key: str) -> None:
        """Wählt die Person aus, ohne ``person_selected`` zu senden (Aufrufer zeigt sie selbst)."""
        self._list.blockSignals(True)
        try:
            for row in range(self._list.count()):
                item = self._list.item(row)
                if item.data(_KEY_ROLE) == key:
                    self._list.setCurrentItem(item)
                    self._list.scrollToItem(item)
                    return
        finally:
            self._list.blockSignals(False)

    def selected_key(self) -> str | None:
        item = self._list.currentItem()
        return item.data(_KEY_ROLE) if item is not None else None

    def _on_current_changed(self, current: QListWidgetItem | None, _previous) -> None:
        if current is not None:
            self.person_selected.emit(current.data(_KEY_ROLE))

    def focus_search(self) -> None:
        self._list.setFocus()

    def dial_selected(self) -> None:
        key = self.selected_key()
        if key is None:
            return
        numbers = person_header(self._conn, key).numbers
        if numbers:
            self.call_requested.emit(numbers[0][0])
