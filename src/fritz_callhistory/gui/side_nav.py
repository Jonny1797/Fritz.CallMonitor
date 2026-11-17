"""Navigationsspalte von "Drei Spalten": Symbol, Name und Zähler-Plakette je Bereich,
unten die Zahl der lokal gespeicherten Einträge (.a-nav im Mockup)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.gui import theme
from fritz_callhistory.gui.widgets import badge_width, paint_badge

_PAD_X = 10
_HEIGHT = 36
_ICON = 16


class _NavButton(QAbstractButton):
    def __init__(self, icon_name: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._label = label
        self.badge_text = ""
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def label(self) -> str:
        return self._label

    def sizeHint(self) -> QSize:
        return QSize(160, _HEIGHT)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        if on:
            painter.setBrush(theme.color("accent-soft"))
        elif self.underMouse():
            painter.setBrush(theme.mix("surface", "surface-2", 0.6))
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(self.rect()), 6, 6)
        token = "accent" if on else "fg"
        icon_y = (self.height() - _ICON) // 2
        painter.drawPixmap(_PAD_X, icon_y, theme.icon_pixmap(self._icon_name, token, _ICON))
        weight = QFont.Weight.DemiBold if on else QFont.Weight.Normal
        painter.setFont(theme.sans_font(14, weight))
        painter.setPen(theme.color(token))
        text_left = _PAD_X + _ICON + 10
        painter.drawText(
            QRectF(text_left, 0, self.width() - text_left - _PAD_X, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._label,
        )
        if self.badge_text:
            width = badge_width(self.badge_text)
            rect = QRectF(self.width() - _PAD_X - width, (self.height() - 20) / 2, width, 20)
            paint_badge(painter, rect, self.badge_text)


class SideNav(QWidget):
    currentRowChanged = Signal(int)

    def __init__(self, entries: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        """entries: (Symbolname, Beschriftung) je Bereich."""
        super().__init__(parent)
        self.setObjectName("sideNav")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(210)
        self._buttons = [_NavButton(icon, label) for icon, label in entries]
        self._current = -1
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(2)
        for i, button in enumerate(self._buttons):
            button.clicked.connect(lambda _=False, row=i: self.setCurrentRow(row))
            layout.addWidget(button)
        layout.addStretch(1)
        self._foot = QLabel()
        theme.set_role(self._foot, "small")
        self._foot.setContentsMargins(_PAD_X, 8, _PAD_X, 8)
        self._foot.setWordWrap(True)
        layout.addWidget(self._foot)

    def count(self) -> int:
        return len(self._buttons)

    def label(self, row: int) -> str:
        return self._buttons[row].label()

    def button(self, row: int) -> QAbstractButton:
        return self._buttons[row]

    def currentRow(self) -> int:
        return self._current

    def setCurrentRow(self, row: int) -> None:
        if not 0 <= row < len(self._buttons) or row == self._current:
            if 0 <= row < len(self._buttons):
                self._buttons[row].setChecked(True)
            return
        self._current = row
        for i, button in enumerate(self._buttons):
            button.setChecked(i == row)
        self.currentRowChanged.emit(row)

    def set_badge(self, row: int, count: int) -> None:
        self._buttons[row].badge_text = str(count) if count > 0 else ""
        self._buttons[row].update()

    def badge(self, row: int) -> str:
        return self._buttons[row].badge_text

    def set_stored_entries(self, count: int) -> None:
        self._foot.setText(f"{count} Einträge lokal gespeichert")

    def foot_text(self) -> str:
        return self._foot.text()
