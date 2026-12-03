"""Bausteine des Verlaufs in "Personen" (.c-msgs im Mockup): Tagestrenner, Anruf-Blasen,
Pillen für verpasste/abgelehnte Anrufe und die Blase einer Nachricht mit Player.

Die Widgets tragen nur Anzeige; Wiedergabe und Löschen steuert ``PersonThread`` über Signale.
Aussehen (Farben, Rahmen, Ring bei ungesehen) kommt aus dem Theme über Objektnamen und
Eigenschaften (``direction``, ``kind``, ``unseen``)."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QMouseEvent, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.db.repository import VoicemailMessageRecord
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.format import format_ms

_ICON = 16
_KIND_TOKENS = {"in": "in", "out": "out", "missed": "missed", "rejected": "rej", "vm": "vm"}


class _IconLabel(QLabel):
    """Kleines Anrufart-Icon; färbt sich bei einem Designwechsel neu ein."""

    def __init__(self, kind: str) -> None:
        super().__init__()
        self._kind = kind
        self.setFixedSize(_ICON, _ICON)
        self._apply_icon()
        theme.signals.changed.connect(self._apply_icon)

    def _apply_icon(self) -> None:
        self.setPixmap(theme.icon_pixmap(self._kind, _KIND_TOKENS[self._kind], _ICON))


def icon_label(kind: str) -> QLabel:
    """Farbiges Anrufart-Icon ("in", "out", "missed", "rejected", "vm")."""
    return _IconLabel(kind)


def _meta_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("bubbleMeta")
    label.setTextFormat(Qt.TextFormat.RichText)
    return label


def aligned_row(widget: QWidget, side: str) -> QWidget:
    """Packt ein Widget links ("left"), rechts ("right") oder mittig ("center") in eine Zeile."""
    row = QWidget()
    box = QHBoxLayout(row)
    box.setContentsMargins(0, 0, 0, 0)
    if side != "left":
        box.addStretch()
    box.addWidget(widget)
    if side != "right":
        box.addStretch()
    return row


def day_separator(text: str) -> QWidget:
    label = QLabel(text)
    label.setObjectName("daySeparator")
    return aligned_row(label, "center")


def mono_html(text: str) -> str:
    return f"<span style=\"font-family: '{escape(theme.FONT_MONO)}'\">{escape(text)}</span>"


class CallBubble(QFrame):
    """Eingehender (links) oder ausgehender (rechts) Anruf."""

    def __init__(
        self, direction: str, title: str, duration: str, details: list[str], unseen: bool
    ) -> None:
        super().__init__()
        self.setObjectName("callBubble")
        self.setProperty("direction", direction)
        self.setProperty("unseen", unseen)
        self.setMaximumWidth(420)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        title_label = QLabel(title)
        title_label.setObjectName("bubbleTitle")
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(icon_label(direction))
        head.addWidget(title_label)
        head.addStretch()
        meta = " · ".join([mono_html(duration), *[escape(d) for d in details]])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(head)
        layout.addWidget(_meta_label(meta))


class CallPill(QFrame):
    """Verpasster (rot) oder abgelehnter (grau) Anruf als zentrierte Pille."""

    def __init__(self, kind: str, text: str, unseen: bool) -> None:
        super().__init__()
        self.setObjectName("callPill")
        self.setProperty("kind", kind)
        self.setProperty("unseen", unseen)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(icon_label(kind))
        layout.addWidget(QLabel(text))


class ProgressTrack(QWidget):
    """Schlichte Fortschrittsleiste mit Suchen per Klick/Ziehen (statt Schieberegler)."""

    seek_requested = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(24)
        self.setMinimumWidth(60)
        self._maximum = 0
        self._value = 0
        self.setEnabled(False)

    def setRange(self, minimum: int, maximum: int) -> None:
        self._maximum = max(maximum, 0)
        self.update()

    def setValue(self, value: int) -> None:
        self._value = value
        self.update()

    def value(self) -> int:
        return self._value

    def sizeHint(self) -> QSize:
        return QSize(160, 24)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.mix("vm", "surface", 0.30))
        painter.drawRoundedRect(rect, 6, 6)
        fraction = min(self._value / self._maximum, 1.0) if self._maximum else 0.0
        if fraction > 0:
            filled = QRectF(rect.left(), rect.top(), rect.width() * fraction, rect.height())
            painter.setBrush(theme.mix("vm", "surface", 0.22))
            painter.drawRoundedRect(filled, 6, 6)
            painter.setBrush(theme.color("vm"))
            painter.drawRect(QRectF(filled.right() - 2, rect.top(), 2, rect.height()))

    def _seek_to(self, x: float) -> None:
        if self._maximum and self.isEnabled() and self.width():
            self.seek_requested.emit(int(self._maximum * min(max(x / self.width(), 0), 1)))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._seek_to(event.position().x())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._seek_to(event.position().x())


class VoicemailBubble(QFrame):
    """Nachrichten-Blase mit rundem Play-Knopf, Fortschritt und "Löschen"."""

    play_clicked = Signal(object)
    delete_clicked = Signal(object)
    seek_requested = Signal(int)

    def __init__(self, message: VoicemailMessageRecord, when: str, unseen: bool) -> None:
        super().__init__()
        self.message = message
        self.setObjectName("voicemailBubble")
        self.setProperty("unseen", unseen)
        self.setMinimumWidth(320)
        self.setMaximumWidth(460)
        self.play_button = QPushButton()
        self.play_button.setObjectName("playButton")
        self.play_button.setFixedSize(30, 30)
        self.play_button.setIconSize(QSize(14, 14))
        self.play_button.setToolTip("Abspielen")
        self.play_button.clicked.connect(lambda: self.play_clicked.emit(message))
        self._playing = False
        self.set_playing(False)
        self.slider = ProgressTrack()
        self.slider.seek_requested.connect(self.seek_requested)
        self.position_label = QLabel(f"0:00 / {format_ms((message.duration_seconds or 0) * 1000)}")
        self.position_label.setFont(theme.mono_font(11))
        theme.set_role(self.position_label, "small")
        self.delete_button = QPushButton("Löschen")
        self.delete_button.setProperty("variant", "danger-ghost")
        self.delete_button.setProperty("size", "small")
        self.delete_button.clicked.connect(lambda: self.delete_clicked.emit(message))
        self._apply_icons()
        theme.signals.changed.connect(self._apply_icons)

        title = QLabel("Anrufbeantworter")
        title.setObjectName("bubbleTitle")
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(icon_label("vm"))
        head.addWidget(title)
        head.addStretch()
        player = QHBoxLayout()
        player.setSpacing(8)
        player.addWidget(self.play_button)
        player.addWidget(self.slider, 1)
        player.addWidget(self.position_label)
        foot = QHBoxLayout()
        foot.addWidget(_meta_label(escape(when + (" · neu" if message.is_new else ""))))
        foot.addStretch()
        foot.addWidget(self.delete_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(head)
        layout.addLayout(player)
        layout.addLayout(foot)

    def _apply_icons(self) -> None:
        self.delete_button.setIcon(theme.icon("trash", "missed", 14))
        self.play_button.setIcon(theme.icon("pause" if self._playing else "play", "surface", 14))

    def set_playing(self, playing: bool) -> None:
        self._playing = playing
        self.play_button.setIcon(theme.icon("pause" if playing else "play", "surface", 14))
        self.play_button.setToolTip("Pause" if playing else "Abspielen")
