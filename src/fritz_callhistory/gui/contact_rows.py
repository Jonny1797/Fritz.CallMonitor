"""Zeilen der Kontaktliste in "Drei Spalten": Avatar mit Initialen, Name, erste Nummer in
Monospace (plus "+n" bei weiteren) und die Marke "Telefonbuch"."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from fritz_callhistory.db.repository import LocalPhonebookContact
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.models import default_or_first_number
from fritz_callhistory.gui.format import initials
from fritz_callhistory.gui.person_list import ROW_ROLE
from fritz_callhistory.sync.normalize import format_number_display

ITEM_ROLE = Qt.ItemDataRole.UserRole + 2
ROW_HEIGHT = 54
TAG_TEXT = "Telefonbuch"
_PAD_X = 12
_AVATAR = 34
_GAP = 12


@dataclass(frozen=True)
class ContactRow:
    name: str
    number: str  # erste (bzw. Standard-)Nummer, schon formatiert
    extra: int  # Anzahl weiterer Nummern


def contact_row(contact: LocalPhonebookContact) -> ContactRow:
    number = default_or_first_number(contact)
    return ContactRow(
        name=contact.display_name,
        number=format_number_display(number) if number else "",
        extra=max(len(contact.numbers) - 1, 0),
    )


def plain_text(row: ContactRow) -> str:
    number = f"{row.number} +{row.extra}" if row.extra else row.number
    return f"{row.name} · {number}" if number else row.name


class ContactRowDelegate(QStyledItemDelegate):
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
        if not isinstance(row, ContactRow):
            super().paint(painter, option, index)
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(rect, theme.color("accent-soft"))
            painter.fillRect(
                QRectF(rect.left(), rect.top(), 3, rect.height()), theme.color("accent")
            )
        elif option.state & QStyle.StateFlag.State_MouseOver:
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

        # Rechts: Marke "Telefonbuch"
        tag_font = theme.sans_font(11)
        tag_metrics = QFontMetrics(tag_font)
        tag_width = tag_metrics.horizontalAdvance(TAG_TEXT) + 16
        tag_rect = QRectF(rect.right() - _PAD_X - tag_width, rect.center().y() - 9, tag_width, 18)
        painter.setPen(QPen(theme.color("line"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(tag_rect.adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)
        painter.setFont(tag_font)
        painter.setPen(theme.color("muted"))
        painter.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, TAG_TEXT)

        x = rect.left() + _PAD_X + _AVATAR + _GAP
        text_width = max(tag_rect.left() - _GAP - x, 0)
        name_font = theme.sans_font(14)
        name_metrics = QFontMetrics(name_font)
        mono = theme.mono_font(12)
        mono_metrics = QFontMetrics(mono)
        block = name_metrics.height() + 2 + mono_metrics.height()
        top = rect.center().y() - block / 2
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.setFont(name_font)
        painter.setPen(theme.color("fg"))
        painter.drawText(
            QRectF(x, top, text_width, name_metrics.height()),
            align,
            name_metrics.elidedText(row.name, Qt.TextElideMode.ElideRight, int(text_width)),
        )
        sub_top = top + name_metrics.height() + 2
        painter.setPen(theme.color("muted"))
        number_text = row.number + (f" +{row.extra}" if row.extra else "")
        painter.setFont(mono)
        painter.drawText(
            QRectF(x, sub_top, text_width, mono_metrics.height()),
            align,
            mono_metrics.elidedText(number_text, Qt.TextElideMode.ElideRight, int(text_width)),
        )
        painter.restore()
