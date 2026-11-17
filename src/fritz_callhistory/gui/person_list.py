"""Zeilen der Seitenleiste in "Personen" (.c-person im Mockup): Avatar mit Initialen,
Name, letzte Aktivität mit farbigem Typ-Icon, rechts Uhrzeit und Zähler-Badge.

Der DisplayRole-Text bleibt als schlichte Beschreibung erhalten (Barrierefreiheit,
Tests); gezeichnet wird ausschließlich aus der ``PersonRow`` in ``ROW_ROLE``."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from PySide6.QtCore import QModelIndex, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from fritz_callhistory.fritz import call_types
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.widgets import badge_width, paint_badge

ROW_ROLE = Qt.ItemDataRole.UserRole + 1

_ROW_HEIGHT = 58
_PAD_X = 12
_AVATAR = 36
_GAP = 10


@dataclass
class PersonRow:
    name: str
    # "in", "out", "missed", "rejected", "vm" oder None (keine Aktivität)
    kind: str | None
    detail: str
    when: str
    badge: int = 0
    unseen: bool = False
    # Chronik: Avatar zeigt das Typ-Icon statt Initialen, rechts ein Punkt statt Zähler.
    chronicle: bool = False


_KIND_TOKENS = {"in": "in", "out": "out", "missed": "missed", "rejected": "rej", "vm": "vm"}


def kind_of(call_type: int | None) -> str:
    if call_type is None:
        return "vm"
    if call_types.is_missed(call_type):
        return "missed"
    if call_types.is_outgoing(call_type):
        return "out"
    if call_type == call_types.CallType.REJECTED:
        return "rejected"
    return "in"


def kind_label(call_type: int | None) -> str:
    return "Anrufbeantworter" if call_type is None else call_types.label(call_type)


def format_duration(seconds: int | None) -> str:
    if seconds is None:
        return "—"
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def detail_text(call_type: int | None, duration: int | None) -> str:
    """"Verpasst", "Eingehend · 3:04", "Anrufbeantworter · 0:52" (Dauer nur, wenn sinnvoll)."""
    text = kind_label(call_type)
    if kind_of(call_type) in ("in", "out", "vm") and duration is not None:
        text += f" · {format_duration(duration)}"
    return text


def format_when(value: str, today: date | None = None) -> str:
    """Heute nur die Uhrzeit, gestern "Gestern HH:MM", sonst "TT.MM. HH:MM"."""
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        return value
    today = today or date.today()
    clock = when.strftime("%H:%M")
    if when.date() == today:
        return clock
    if when.date() == today - timedelta(days=1):
        return f"Gestern {clock}"
    return f"{when.strftime('%d.%m.')} {clock}"


def initials(name: str) -> str:
    if re.match(r"^[+\d]", name):
        return "#"
    words = [w for w in name.split() if w[:1].isalpha()]
    return "".join(w[0] for w in words[:2]).upper() or "?"


class PersonRowDelegate(QStyledItemDelegate):
    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(option.rect.width(), _ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        row: PersonRow | None = index.data(ROW_ROLE)
        if row is None:
            super().paint(painter, option, index)
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)

        if selected or hover:
            painter.fillRect(rect, theme.color("surface"))
        if selected:
            painter.fillRect(QRectF(rect.left(), rect.top(), 3, rect.height()), theme.color("accent"))
        painter.setPen(QPen(theme.color("line"), 1))
        y = rect.bottom() + 0.5
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right() + 1, y))

        self._paint_avatar(painter, rect, row)

        # Rechte Spalte: Zeit oben, Badge bzw. Punkt darunter
        time_font = theme.mono_font(11)
        time_metrics = QFontMetrics(time_font)
        badge_text = str(row.badge) if row.badge else ""
        right_width = max(
            time_metrics.horizontalAdvance(row.when), badge_width(badge_text) if badge_text else 0
        )
        right = rect.right() - _PAD_X
        has_second = bool(badge_text) or (row.chronicle and row.unseen)
        block = time_metrics.height() + (4 + 20 if has_second else 0)
        top = rect.center().y() - block / 2
        painter.setFont(time_font)
        painter.setPen(theme.color("muted"))
        painter.drawText(
            QRectF(right - right_width, top, right_width, time_metrics.height()),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            row.when,
        )
        second_top = top + time_metrics.height() + 4
        if badge_text:
            bw = badge_width(badge_text)
            paint_badge(painter, QRectF(right - bw, second_top, bw, 20), badge_text)
        elif row.chronicle and row.unseen:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.color("accent"))
            painter.drawEllipse(QRectF(right - 8, second_top + 6, 8, 8))

        # Mittlere Spalte: Name und letzte Aktivität
        text_left = rect.left() + _PAD_X + _AVATAR + _GAP
        text_width = right - right_width - _GAP - text_left
        name_font = theme.sans_font(14, QFont.Weight.Bold if row.unseen else QFont.Weight.Normal)
        name_metrics = QFontMetrics(name_font)
        detail_font = theme.sans_font(12)
        detail_metrics = QFontMetrics(detail_font)
        block = name_metrics.height() + 2 + detail_metrics.height()
        top = rect.center().y() - block / 2
        painter.setFont(name_font)
        painter.setPen(theme.color("fg"))
        painter.drawText(
            QRectF(text_left, top, text_width, name_metrics.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            name_metrics.elidedText(row.name, Qt.TextElideMode.ElideRight, int(text_width)),
        )
        detail_top = top + name_metrics.height() + 2
        x = text_left
        if row.kind and not row.chronicle:
            size = 12
            pixmap = theme.icon_pixmap(row.kind, _KIND_TOKENS[row.kind], size)
            painter.drawPixmap(
                QPointF(x, detail_top + (detail_metrics.height() - size) / 2), pixmap
            )
            x += size + 4
        painter.setFont(detail_font)
        painter.setPen(theme.color("muted"))
        painter.drawText(
            QRectF(x, detail_top, text_left + text_width - x, detail_metrics.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            detail_metrics.elidedText(row.detail, Qt.TextElideMode.ElideRight, int(text_width)),
        )
        painter.restore()

    @staticmethod
    def _paint_avatar(painter: QPainter, rect: QRectF, row: PersonRow) -> None:
        circle = QRectF(
            rect.left() + _PAD_X, rect.center().y() - _AVATAR / 2, _AVATAR, _AVATAR
        ).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(theme.color("line"), 1))
        painter.setBrush(theme.color("surface-2"))
        painter.drawEllipse(circle)
        if row.chronicle and row.kind:
            size = 18
            pixmap = theme.icon_pixmap(row.kind, _KIND_TOKENS[row.kind], size)
            painter.drawPixmap(
                QPointF(circle.center().x() - size / 2, circle.center().y() - size / 2), pixmap
            )
            return
        painter.setFont(theme.sans_font(13, QFont.Weight.DemiBold))
        painter.setPen(theme.color("muted"))
        painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, initials(row.name))
