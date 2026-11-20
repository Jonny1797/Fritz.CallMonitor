"""Kleine, selbst gezeichnete Bausteine im Stil des UI-Mockups: Segment-Schalter mit
Zähler-Badge, umbrechende Zeile (für Chips) und ein Datumsfeld, das leer sein darf."""

from __future__ import annotations

from datetime import date
from typing import Any, cast

from PySide6.QtCore import QDate, QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QKeyEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QDateEdit,
    QDateTimeEdit,
    QLabel,
    QLayout,
    QLineEdit,
    QSizePolicy,
    QWidget,
    QWidgetItem,
)

from fritz_callhistory.gui import theme

_SEG_PAD_X = 10
_SEG_HEIGHT = 30
_BADGE_HEIGHT = 20


def paint_badge(painter: QPainter, rect: QRectF, text: str, token: str = "accent") -> None:
    """Runde Zähler-Plakette wie .badge im Mockup (20px hoch, Text fett 11px)."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(theme.color(token))
    painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    painter.setPen(theme.color("accent-fg") if token == "accent" else Qt.GlobalColor.white)
    painter.setFont(theme.sans_font(11, QFont.Weight.Bold))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
    painter.restore()


def badge_width(text: str) -> float:
    metrics = QFontMetrics(theme.sans_font(11, QFont.Weight.Bold))
    return max(_BADGE_HEIGHT, metrics.horizontalAdvance(text) + 12)


class SegmentedControl(QWidget):
    """Gruppe gegenseitig ausschließender Schaltflächen (.seg im Mockup)."""

    value_changed = Signal(object)

    def __init__(self, options: list[tuple[str, Any]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._options = options
        self._index = 0
        self._hover = -1
        self._badges: dict[int, int] = {}
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    # API
    def value(self) -> Any:
        return self._options[self._index][1]

    def set_value(self, value: Any) -> None:
        for i, (_label, v) in enumerate(self._options):
            if v == value:
                self._select(i)
                return

    def set_badge(self, value: Any, count: int) -> None:
        for i, (_label, v) in enumerate(self._options):
            if v == value:
                self._badges[i] = count
        self.updateGeometry()
        self.update()

    def labels(self) -> list[str]:
        return [label for label, _v in self._options]

    def _select(self, index: int) -> None:
        if index == self._index:
            return
        self._index = index
        self.update()
        self.value_changed.emit(self.value())

    # Geometrie
    def _segment_widths(self) -> list[float]:
        metrics = QFontMetrics(theme.sans_font(14, QFont.Weight.DemiBold))
        widths = []
        for i, (label, _v) in enumerate(self._options):
            width: float = metrics.horizontalAdvance(label) + 2 * _SEG_PAD_X
            if self._badges.get(i):
                width += 5 + badge_width(str(self._badges[i]))
            widths.append(width)
        return widths

    def _segment_rects(self) -> list[QRectF]:
        rects, x = [], 0.0
        for width in self._segment_widths():
            rects.append(QRectF(x, 0, width, self.height()))
            x += width
        return rects

    def sizeHint(self) -> QSize:
        return QSize(round(sum(self._segment_widths())) + 2, _SEG_HEIGHT)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    # Zeichnen
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(outer, 6, 6)
        painter.fillPath(clip, theme.color("surface"))
        painter.save()
        painter.setClipPath(clip)
        rects = self._segment_rects()
        for i, rect in enumerate(rects):
            label = self._options[i][0]
            on = i == self._index
            if on:
                painter.fillRect(rect, theme.color("accent-soft"))
            elif i == self._hover:
                painter.fillRect(rect, theme.color("surface-2"))
            font = theme.sans_font(14, QFont.Weight.DemiBold if on else QFont.Weight.Normal)
            painter.setFont(font)
            painter.setPen(theme.color("accent" if on else "fg"))
            text_rect = rect.adjusted(_SEG_PAD_X, 0, -_SEG_PAD_X, 0)
            count = self._badges.get(i)
            if count:
                bw = badge_width(str(count))
                text_rect.setRight(text_rect.right() - bw - 5)
                badge = QRectF(
                    text_rect.right() + 5, rect.center().y() - _BADGE_HEIGHT / 2, bw, _BADGE_HEIGHT
                )
                paint_badge(painter, badge, str(count))
                painter.setFont(font)
                painter.setPen(theme.color("accent" if on else "fg"))
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, label)
            if i < len(rects) - 1:
                painter.setPen(QPen(theme.color("line"), 1))
                x = round(rect.right()) + 0.5
                painter.drawLine(QPoint(round(x), 0), QPoint(round(x), self.height()))
        painter.restore()
        border = theme.color("accent") if self.hasFocus() else theme.color("line")
        painter.setPen(QPen(border, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(outer, 6, 6)

    # Eingabe
    def _index_at(self, x: float) -> int:
        for i, rect in enumerate(self._segment_rects()):
            if rect.left() <= x < rect.right():
                return i
        return -1

    def mousePressEvent(self, event) -> None:
        index = self._index_at(event.position().x())
        if index >= 0:
            self._select(index)

    def mouseMoveEvent(self, event) -> None:
        index = self._index_at(event.position().x())
        if index != self._hover:
            self._hover = index
            self.update()

    def leaveEvent(self, _event) -> None:
        self._hover = -1
        self.update()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Left:
            self._select(max(0, self._index - 1))
        elif event.key() == Qt.Key.Key_Right:
            self._select(min(len(self._options) - 1, self._index + 1))
        else:
            super().keyPressEvent(event)


class FlowLayout(QLayout):
    """Ordnet Widgets zeilenweise an und bricht um, wenn der Platz nicht reicht."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: list = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:
        self._items.append(item)

    def addWidget(self, widget: QWidget) -> None:
        self.addChildWidget(widget)
        self.addItem(QWidgetItem(widget))

    def insertWidget(self, index: int, widget: QWidget) -> None:
        self.addChildWidget(widget)
        self._items.insert(index, QWidgetItem(widget))
        self.invalidate()

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        margins = self.contentsMargins()
        inner = QRect(0, 0, width - margins.left() - margins.right(), 0)
        return self._arrange(inner, apply=False) + margins.top() + margins.bottom()

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(self.contentsRect(), apply=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            if item.isEmpty():
                continue  # verborgene Widgets beanspruchen keinen Platz
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size.grownBy(margins) if not size.isEmpty() else size

    def _lines(self, width: int) -> list[list]:
        """Teilt die sichtbaren Elemente in Zeilen auf, die in die Breite passen."""
        lines: list[list] = []
        x = 0
        for item in self._items:
            if item.isEmpty():
                continue  # verborgene Widgets beanspruchen keinen Platz
            hint = item.sizeHint()
            if not lines or (x + hint.width() > width and x > 0):
                lines.append([])
                x = 0
            lines[-1].append(item)
            x += hint.width() + self._spacing
        return lines

    def _arrange(self, rect: QRect, apply: bool) -> int:
        """Ordnet die Zeilen an; Elemente einer Zeile stehen vertikal mittig zueinander
        (sonst stünden niedrige Elemente wie Beschriftungen oben und es entstünde eine
        Treppe). Gibt die belegte Höhe zurück."""
        y = rect.y()
        for line in self._lines(rect.width()):
            line_height = max(item.sizeHint().height() for item in line)
            if apply:
                x = rect.x()
                for item in line:
                    hint = item.sizeHint()
                    top = y + (line_height - hint.height()) // 2
                    item.setGeometry(QRect(QPoint(x, top), hint))
                    x += hint.width() + self._spacing
            y += line_height + self._spacing
        return max(0, y - self._spacing - rect.y())


# Datumsfeld, das "leer" sein darf: das kleinste erlaubte Datum steht für "kein Datum"
# und wird als Platzhaltertext angezeigt (wie <input type="date"> im Mockup).
_EMPTY_DATE = QDate(2000, 1, 1)


class _OpenOnToday(QObject):
    """Ein leeres Datumsfeld öffnet den Kalender auf dem aktuellen Monat statt im Jahr 2000.
    Nur die angezeigte Seite wechselt - ein Datum wird erst durch Anklicken gewählt."""

    def __init__(self, edit: QDateEdit) -> None:
        super().__init__(edit)
        self._edit = edit

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and self._edit.date() == _EMPTY_DATE:
            today = QDate.currentDate()
            self._edit.calendarWidget().setCurrentPage(today.year(), today.month())
        return False


class OptionalDateEdit(QDateEdit):
    """Datumsfeld mit Kalender-Popup (Kalendersymbol rechts), das leer sein darf.

    Aus dem leeren Zustand heraus beginnt jede Eingabe beim heutigen Tag statt beim
    01.01.2000: Pfeiltasten/Mausrad springen auf heute, getippte Ziffern überschreiben
    den Tag von heute. Ein Punkt direkt nach einem vollständig getippten Abschnitt wird
    geschluckt (Qt springt dann schon selbst weiter), damit "15.03.2025" funktioniert."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._auto_advanced = False
        self.setCalendarPopup(True)
        self.setDisplayFormat("dd.MM.yyyy")
        self.setMinimumDate(_EMPTY_DATE)
        self.setSpecialValueText("tt.mm.jjjj")
        self.setDate(_EMPTY_DATE)
        # So hoch wie ein Textfeld (z. B. die Suche daneben); QDateEdit wäre sonst höher.
        self.setFixedHeight(QLineEdit().sizeHint().height())
        # Der Kalender liegt in einem eigenen Popup-Fenster; dessen Anzeigen wird beobachtet.
        self.calendarWidget().window().installEventFilter(_OpenOnToday(self))

    def _is_empty(self) -> bool:
        return self.date() == _EMPTY_DATE

    def _start_today(self) -> None:
        self.setDate(QDate.currentDate())
        self.setSelectedSection(QDateTimeEdit.Section.DaySection)

    def stepBy(self, steps: int) -> None:  # noqa: N802 (Qt-Name)
        if self._is_empty():
            self._start_today()
            return
        super().stepBy(steps)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt-Name)
        text = event.text()
        if text.isdigit():
            if self._is_empty():
                self._start_today()
            section = self.currentSection()
            super().keyPressEvent(event)
            self._auto_advanced = self.currentSection() != section
            return
        if text == "." and self._auto_advanced:
            self._auto_advanced = False
            return
        self._auto_advanced = False
        super().keyPressEvent(event)


def optional_date_edit() -> QDateEdit:
    return OptionalDateEdit()


def date_value(edit: QDateEdit) -> date | None:
    return None if edit.date() == _EMPTY_DATE else cast(date, edit.date().toPython())


def set_date_value(edit: QDateEdit, value: date | None) -> None:
    edit.setDate(_EMPTY_DATE if value is None else QDate(value.year, value.month, value.day))


def section_title(text: str) -> QLabel:
    """Abschnittsüberschrift (.sec-title im Mockup): 12px, Großbuchstaben, gesperrt, gedämpft."""
    label = QLabel(text)
    font = theme.sans_font(12, QFont.Weight.DemiBold)
    font.setCapitalization(QFont.Capitalization.AllUppercase)
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 105)
    label.setFont(font)
    theme.set_role(label, "muted")
    return label


class StatusLabel(QLabel):
    """Kleine Statuszeile, die ohne Text nicht sichtbar ist (und keinen Abstand belegt)."""

    def __init__(self) -> None:
        super().__init__()
        self.setWordWrap(True)
        theme.set_role(self, "small")
        self.hide()

    def setText(self, text: str) -> None:  # noqa: N802 (Qt-Name)
        super().setText(text)
        self.setVisible(bool(text))
