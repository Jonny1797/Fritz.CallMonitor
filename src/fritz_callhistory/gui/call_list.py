"""Zeilen der Anrufliste in "Drei Spalten" (.a-row im Mockup): farbiges Typ-Icon, Ungesehen-
Punkt, Name mit zweiter Zeile (Nummer in Monospace + Nummerntyp), Uhrzeit und Dauer.

Wiederverwendbar für weitere Listen im selben Stil (gruppierte Personen, Anrufbeantworter):
Eine Liste (``QListWidget``/``QListView``) legt je Eintrag eine ``CallRow`` unter ``ROW_ROLE``
ab und setzt ``CallRowDelegate`` als Item-Delegate; gezeichnet wird nur aus der ``CallRow``.
Der DisplayRole-Text bleibt eine schlichte Beschreibung (``plain_text``) für Barrierefreiheit
und Tests. Die Bausteine, die aus Anrufen Zeilen machen, sind Qt-frei (``call_row``,
``live_call_row``)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from fritz_callhistory.db.repository import CallWithContact
from fritz_callhistory.fritz.call_types import CallType
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.format import (
    NOT_IN_PHONEBOOK,
    format_duration,
    format_when,
    kind_label,
    kind_of,
    number_type_label,
)
from fritz_callhistory.gui.live_calls import LiveCall, LiveCallState
from fritz_callhistory.gui.models import all_calls_name
from fritz_callhistory.gui.person_list import ROW_ROLE
from fritz_callhistory.sync.normalize import format_number_display

__all__ = [
    "CallRow",
    "CallRowDelegate",
    "ITEM_ROLE",
    "ROW_HEIGHT",
    "ROW_ROLE",
    "call_row",
    "live_call_row",
    "plain_text",
]

# Zweite Rolle für die Nutzdaten hinter der Zeile (CallWithContact, LiveCall, ...).
ITEM_ROLE = Qt.ItemDataRole.UserRole + 2

ROW_HEIGHT = 50
_PAD_X = 12
_ICON_COLUMN = 22
_DOT_COLUMN = 10
_GAP = 10
_DURATION_WIDTH = 52

_KIND_TOKENS = {"in": "in", "out": "out", "missed": "missed", "rejected": "rej", "vm": "vm"}
_LIVE_LABELS = {LiveCallState.RINGING: "Klingelt …", LiveCallState.CONNECTED: "Verbunden …"}


@dataclass
class CallRow:
    name: str
    # "in", "out", "missed", "rejected" oder "vm"
    kind: str
    # Nummer (wird in Monospace gezeichnet), leer wenn nicht bekannt/anonym
    number: str = ""
    # Text hinter der Nummer, z.B. "Mobil" oder "Verpasst · nicht im Telefonbuch"
    sub: str = ""
    when: str = ""
    duration: str = ""
    unseen: bool = False


def plain_text(row: CallRow) -> str:
    sub = " · ".join(part for part in (row.number, row.sub) if part)
    return ", ".join(part for part in (row.name, sub, row.when, row.duration) if part)


def _sub_for(
    label: str, in_phonebook: bool, anonymous: bool, number_type: str | None
) -> tuple[bool, str]:
    """(Nummer zeigen?, Text hinter der Nummer)."""
    if in_phonebook:
        return True, number_type_label(number_type)
    return False, label if anonymous else f"{label} · {NOT_IN_PHONEBOOK}"


def call_row(
    call: CallWithContact,
    *,
    unseen: bool,
    number_types: dict[str, str],
    today: date | None = None,
) -> CallRow:
    """Zeile eines gespeicherten Anrufs. *number_types*: normalisierte Nummer -> Nummerntyp
    der Telefonbuch-Kontakte (für "Mobil", "Privat" ...)."""
    in_phonebook = bool(call.contact_display_name) and not call.contact_is_anonymous
    show_number, sub = _sub_for(
        kind_label(call.call_type),
        in_phonebook,
        call.contact_is_anonymous,
        number_types.get(call.contact_primary_number),
    )
    return CallRow(
        name=all_calls_name(call),
        kind=kind_of(call.call_type),
        number=format_number_display(call.contact_primary_number) if show_number else "",
        sub=sub,
        when=format_when(call.call_date, today),
        duration=format_duration(call.duration_seconds or None),
        unseen=unseen,
    )


def live_call_row(
    call: LiveCall,
    *,
    unseen: bool,
    number_types: dict[str, str],
    today: date | None = None,
) -> CallRow:
    """Zeile eines laufenden oder gerade beendeten Live-Anrufs (noch ohne Dauer)."""
    identity = call.identity
    if call.state is LiveCallState.ENDED:
        call_type = call.ended_call_type
        label = kind_label(call_type)
    else:
        call_type = CallType.INCOMING
        label = _LIVE_LABELS[call.state]
    in_phonebook = bool(identity.name) and not identity.is_anonymous
    show_number, sub = _sub_for(
        label, in_phonebook, identity.is_anonymous, number_types.get(identity.number)
    )
    if in_phonebook and call.state is not LiveCallState.ENDED:
        sub = label  # laufend: der Zustand ist wichtiger als der Nummerntyp
    return CallRow(
        name=all_calls_name(call),
        kind=kind_of(call_type),
        number=format_number_display(identity.number) if show_number else "",
        sub=sub,
        when=format_when(call.started_at, today),
        duration=format_duration(None),
        unseen=unseen,
    )


class CallRowDelegate(QStyledItemDelegate):
    def sizeHint(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        return QSize(option.rect.width(), ROW_HEIGHT)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        row = index.data(ROW_ROLE)
        if not isinstance(row, CallRow):
            super().paint(painter, option, index)
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)

        if selected:
            painter.fillRect(rect, theme.color("accent-soft"))
            painter.fillRect(
                QRectF(rect.left(), rect.top(), 3, rect.height()), theme.color("accent")
            )
        elif row.unseen:
            painter.fillRect(rect, theme.mix("accent-soft", "surface", 0.55))
        elif hover:
            painter.fillRect(rect, theme.color("surface-2"))
        painter.setPen(QPen(theme.color("line"), 1))
        y = rect.bottom() + 0.5
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right() + 1, y))

        x = rect.left() + _PAD_X
        icon_size = 18
        pixmap = theme.icon_pixmap(row.kind, _KIND_TOKENS[row.kind], icon_size)
        painter.drawPixmap(
            QPointF(x + (_ICON_COLUMN - icon_size) / 2, rect.center().y() - icon_size / 2), pixmap
        )
        x += _ICON_COLUMN + _GAP
        if row.unseen:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.color("accent"))
            painter.drawEllipse(QRectF(x + 1, rect.center().y() - 4, 8, 8))
        x += _DOT_COLUMN + _GAP

        # Rechts: Dauer (feste Breite) und Uhrzeit, beides Monospace
        mono = theme.mono_font(12)
        mono_metrics = QFontMetrics(mono)
        right = rect.right() - _PAD_X
        painter.setFont(mono)
        painter.setPen(theme.color("muted"))
        painter.drawText(
            QRectF(right - _DURATION_WIDTH, rect.top(), _DURATION_WIDTH, rect.height()),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            row.duration,
        )
        when_width = mono_metrics.horizontalAdvance(row.when)
        when_right = right - _DURATION_WIDTH - _GAP
        painter.drawText(
            QRectF(when_right - when_width, rect.top(), when_width, rect.height()),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            row.when,
        )

        # Mitte: Name, darunter Nummer (Monospace) und Rest
        text_width = max(when_right - when_width - _GAP - x, 0)
        name_font = theme.sans_font(14, QFont.Weight.Bold if row.unseen else QFont.Weight.Normal)
        name_metrics = QFontMetrics(name_font)
        sub_font = theme.sans_font(12)
        sub_metrics = QFontMetrics(sub_font)
        block = name_metrics.height() + 2 + sub_metrics.height()
        top = rect.center().y() - block / 2
        painter.setFont(name_font)
        painter.setPen(theme.color("fg"))
        painter.drawText(
            QRectF(x, top, text_width, name_metrics.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            name_metrics.elidedText(row.name, Qt.TextElideMode.ElideRight, int(text_width)),
        )
        sub_top = top + name_metrics.height() + 2
        cursor = x
        painter.setPen(theme.color("muted"))
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        if row.number:
            number_text = mono_metrics.elidedText(
                row.number, Qt.TextElideMode.ElideRight, int(text_width)
            )
            painter.setFont(mono)
            painter.drawText(
                QRectF(cursor, sub_top, text_width, sub_metrics.height()), align, number_text
            )
            cursor += mono_metrics.horizontalAdvance(number_text)
        if row.sub:
            text = f" · {row.sub}" if row.number else row.sub
            remaining = text_width - (cursor - x)
            if remaining > 0:
                painter.setFont(sub_font)
                painter.drawText(
                    QRectF(cursor, sub_top, remaining, sub_metrics.height()),
                    align,
                    sub_metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(remaining)),
                )
        painter.restore()
