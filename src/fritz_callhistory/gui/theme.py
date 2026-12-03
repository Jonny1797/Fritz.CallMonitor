"""Gestaltung der App an einer Stelle: Farb-Tokens (hell/dunkel) aus dem UI-Mockup,
IBM-Plex-Schriften, Fusion-Stil mit passender QPalette, das app-weite Stylesheet und
die Strich-Icons des Mockups (per Farbe eingefärbt).

Widgets wählen ihr Aussehen über Eigenschaften statt eigener Stylesheets, z.B.
``button.setProperty("variant", "primary")`` oder ``setObjectName("sidebar")``.
Selbst gezeichnete Teile (Delegates, Segment-Schalter) lesen die Farben über ``color()``.
"""

from __future__ import annotations

from functools import lru_cache
from importlib import resources
from pathlib import Path
import tempfile

from PySide6.QtCore import QByteArray, QObject, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QIcon,
    QPainter,
    QPalette,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QWidget

from fritz_callhistory.gui import desktop_scheme

FONT_SANS = "IBM Plex Sans"
FONT_MONO = "IBM Plex Mono"

# Werte 1:1 aus prototypes/ui-mockup.prototype.html (:root bzw. Dunkel-Variante).
_LIGHT = {
    "bg": "#eef1f5",
    "surface": "#ffffff",
    "surface-2": "#f4f6f9",
    "line": "#d8dee7",
    "fg": "#19212e",
    "muted": "#5d6879",
    "accent": "#0f6e8c",
    "accent-fg": "#ffffff",
    "accent-soft": "#e2f0f5",
    "in": "#1d8657",
    "out": "#4659a8",
    "missed": "#c4362c",
    "vm": "#a86f12",
    "rej": "#6b7280",
    "live": "#16a34a",
    "live-soft": "#e3f6ea",
}
_DARK = {
    "bg": "#0f1319",
    "surface": "#171c24",
    "surface-2": "#1d232d",
    "line": "#2c3542",
    "fg": "#e5e9ef",
    "muted": "#96a1b2",
    "accent": "#4fb3d1",
    "accent-fg": "#06222b",
    "accent-soft": "#16313b",
    "in": "#4cc08a",
    "out": "#8e9de3",
    "missed": "#f06a5e",
    "vm": "#e2a74a",
    "rej": "#9aa3b0",
    "live": "#4ade80",
    "live-soft": "#123222",
}

_tokens: dict[str, str] = dict(_LIGHT)
_fonts_loaded = False


class _ThemeSignals(QObject):
    # Nach jedem apply_theme(): Widgets mit Icons/Pixmaps setzen diese neu
    # (``theme.signals.changed.connect(self._apply_icons)``), Farben kommen aus color().
    changed = Signal()


signals = _ThemeSignals()


def color(name: str) -> QColor:
    return QColor(_tokens[name])


def mix(a: str, b: str, amount_a: float) -> QColor:
    """Wie CSS color-mix(in srgb, a amount_a, b): Mischung zweier Tokens."""
    ca, cb = color(a), color(b)
    t = amount_a
    return QColor(
        round(ca.red() * t + cb.red() * (1 - t)),
        round(ca.green() * t + cb.green() * (1 - t)),
        round(ca.blue() * t + cb.blue() * (1 - t)),
    )


def is_dark() -> bool:
    return _tokens["bg"] == _DARK["bg"]


# Strich-Icons aus dem Mockup (viewBox 24x24); "currentColor" wird beim Rendern ersetzt.
_ICONS = {
    "in": '<path d="M17 7 7 17M7 9v8h8"/>',
    "out": '<path d="M7 17 17 7M9 7h8v8"/>',
    "missed": '<path d="M15 9 5 19M5 11v8h8"/><path d="M15 4l5 5M20 4l-5 5"/>',
    "rejected": '<circle cx="12" cy="12" r="8"/><path d="M6.5 6.5l11 11"/>',
    "vm": '<circle cx="7" cy="13" r="3.5"/><circle cx="17" cy="13" r="3.5"/><path d="M7 16.5h10"/>',
    "phone": '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 '
    '6a2 2 0 0 1 2-2"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14.5-4.5M4 4v4h4M4 13a8 8 0 0 0 14.5 4.5M20 20v-4h-4"/>',
    "play": '<path fill="currentColor" stroke="none" d="M8 5v14l11-7z"/>',
    "pause": '<path fill="currentColor" stroke="none" d="M7 5h4v14H7zM13 5h4v14h-4z"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "archive": '<path d="M3 5h18v4H3zM5 9v10h14V9M10 13h4"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 '
    '0 0 1 0 7M18 14a6.5 6.5 0 0 1 3.5 6"/>',
    "list": '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
    "calendar": '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "check": '<path d="M5 12l5 5 9-10"/>',
    "download": '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    "upload": '<path d="M12 20V9M7 14l5-5 5 5M5 4h14"/>',
}


@lru_cache(maxsize=256)
def _icon_pixmap(name: str, hex_color: str, size: int, ratio: float) -> QPixmap:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{hex_color}" stroke-width="1.8" stroke-linecap="round" '
        f'stroke-linejoin="round">{_ICONS[name].replace("currentColor", hex_color)}</svg>'
    )
    pixels = round(size * ratio)
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, pixels, pixels))
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def icon_pixmap(name: str, token: str = "fg", size: int = 16) -> QPixmap:
    app = QGuiApplication.instance()
    ratio = app.devicePixelRatio() if isinstance(app, QGuiApplication) else 1.0
    return _icon_pixmap(name, color(token).name(), size, max(ratio, 2.0))


def icon(name: str, token: str = "fg", size: int = 16) -> QIcon:
    return QIcon(icon_pixmap(name, token, size))


def _icon_file(name: str, token: str, size: int) -> str:
    """Pfad einer PNG des Icons in der Token-Farbe (QSS braucht für image: eine Datei)."""
    folder = Path(tempfile.gettempdir()) / "fritz_callhistory_theme"
    folder.mkdir(exist_ok=True)
    hex_color = color(token).name()
    path = folder / f"{name}_{hex_color.lstrip('#')}_{size}.png"
    if not path.exists():
        _icon_pixmap(name, hex_color, size, 2.0).save(str(path))
    return path.as_posix()


def _check_image() -> str:
    """Weisser Haken für QCheckBox::indicator:checked."""
    return _icon_file("check", "accent-fg", 14)


def style_button_box(box: QDialogButtonBox) -> None:
    """Theme-Varianten für Standardknöpfe: Bestätigen = primary, Abbrechen = ghost."""
    primary = (
        QDialogButtonBox.StandardButton.Ok,
        QDialogButtonBox.StandardButton.Save,
        QDialogButtonBox.StandardButton.Yes,
    )
    ghost = (QDialogButtonBox.StandardButton.Cancel, QDialogButtonBox.StandardButton.Close)
    for kinds, variant in ((primary, "primary"), (ghost, "ghost")):
        for kind in kinds:
            button = box.button(kind)
            if button is not None:
                button.setProperty("variant", variant)
    # Die App hat keine Qt-Übersetzungen geladen: deutsche Beschriftung für die Standardknöpfe.
    for kind, text in (
        (QDialogButtonBox.StandardButton.Cancel, "Abbrechen"),
        (QDialogButtonBox.StandardButton.Close, "Schließen"),
    ):
        button = box.button(kind)
        if button is not None:
            button.setText(text)


def set_role(widget: QWidget, role: str | None) -> None:
    """Setzt die Stylesheet-Rolle (z.B. "error") und lässt das Widget sie sofort anwenden."""
    widget.setProperty("role", role)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def mono_font(pixel_size: int = 12, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(FONT_MONO)
    font.setPixelSize(pixel_size)
    font.setWeight(weight)
    return font


def sans_font(pixel_size: int = 14, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(FONT_SANS)
    font.setPixelSize(pixel_size)
    font.setWeight(weight)
    return font


def _load_fonts() -> None:
    fonts = resources.files("fritz_callhistory") / "assets" / "fonts"
    for entry in fonts.iterdir():
        if entry.name.endswith(".ttf"):
            QFontDatabase.addApplicationFontFromData(QByteArray(entry.read_bytes()))


def _palette() -> QPalette:
    p = QPalette()
    roles = QPalette.ColorRole
    for role, token in (
        (roles.Window, "surface"),
        (roles.WindowText, "fg"),
        (roles.Base, "surface"),
        (roles.AlternateBase, "surface-2"),
        (roles.Text, "fg"),
        (roles.Button, "surface"),
        (roles.ButtonText, "fg"),
        (roles.Highlight, "accent"),
        (roles.HighlightedText, "accent-fg"),
        (roles.ToolTipBase, "fg"),
        (roles.ToolTipText, "bg"),
        (roles.PlaceholderText, "muted"),
        (roles.Mid, "line"),
        (roles.Midlight, "line"),
        (roles.Dark, "line"),
        (roles.Light, "surface"),
        (roles.Link, "accent"),
    ):
        p.setColor(role, color(token))
    for role in (roles.Text, roles.WindowText, roles.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, color("muted"))
    return p


def stylesheet() -> str:
    t = _tokens
    accent_hover = mix("accent", "fg", 0.85).name()
    missed_soft = mix("missed", "surface", 0.10).name()
    live_line = mix("live", "line", 0.5).name()
    vm_line = mix("vm", "line", 0.45).name()
    missed_line = mix("missed", "surface", 0.30).name()
    return f"""
QWidget {{ color: {t["fg"]}; }}
QMainWindow, QDialog {{ background: {t["surface"]}; }}
QToolTip {{ background: {t["fg"]}; color: {t["bg"]}; border: 0; padding: 4px 8px; }}

QPushButton {{
    background: {t["surface"]}; border: 1px solid {t["line"]}; border-radius: 6px;
    padding: 6px 12px; min-height: 18px;
}}
QPushButton:hover {{ background: {t["surface-2"]}; }}
QPushButton:pressed {{ background: {t["line"]}; }}
QPushButton:disabled {{ color: {t["muted"]}; }}
QPushButton:focus {{ outline: none; }}
QPushButton[variant="primary"] {{
    background: {t["accent"]}; border-color: {t["accent"]}; color: {t["accent-fg"]};
}}
QPushButton[variant="primary"]:hover {{ background: {accent_hover}; border-color: {accent_hover}; }}
QPushButton[variant="ghost"] {{ background: transparent; border-color: transparent; }}
QPushButton[variant="ghost"]:hover {{ background: {t["surface-2"]}; }}
QPushButton[variant="danger"] {{ color: {t["missed"]}; }}
QPushButton[variant="danger"]:hover {{ background: {missed_soft}; }}
QPushButton[variant="danger-ghost"] {{
    color: {t["missed"]}; background: transparent; border-color: transparent;
}}
QPushButton[variant="danger-ghost"]:hover {{ background: {missed_soft}; }}
QPushButton[size="small"] {{ font-size: 12px; padding: 3px 8px; min-height: 14px; }}
QPushButton[chip="true"] {{
    border-radius: 12px; padding: 3px 10px; font-size: 12px; min-height: 16px;
    background: {t["surface"]};
}}
QPushButton[chip="true"]:checked {{
    background: {t["accent"]}; border-color: {t["accent"]}; color: {t["accent-fg"]};
}}

QLineEdit, QDateEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{
    background: {t["surface"]}; border: 1px solid {t["line"]}; border-radius: 6px;
    padding: 6px 8px; selection-background-color: {t["accent"]};
    selection-color: {t["accent-fg"]};
}}
QLineEdit:focus, QDateEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-color: {t["accent"]};
}}
QDateEdit::drop-down {{ border: 0; width: 28px; }}
QDateEdit::down-arrow {{
    image: url({_icon_file("calendar", "muted", 16)}); width: 16px; height: 16px;
}}

QScrollArea {{ border: 0; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{
    background: {t["line"]}; border-radius: 4px; min-height: 32px; margin: 2px;
}}
QScrollBar::handle:vertical:hover {{ background: {t["muted"]}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{
    background: {t["line"]}; border-radius: 4px; min-width: 32px; margin: 2px;
}}

QLabel[role="muted"] {{ color: {t["muted"]}; }}
QLabel[role="small"] {{ color: {t["muted"]}; font-size: 12px; }}
QLabel[role="brand"] {{ font-weight: 700; }}
QLabel[role="error"] {{ color: {t["missed"]}; }}
QLabel[role="heading"] {{ font-size: 15px; font-weight: 600; }}

/* Karten in "Sicherung & Import" */
#backupCard {{
    background: {t["surface"]}; border: 1px solid {t["line"]}; border-radius: 8px;
}}

/* Detailbereich in "Drei Spalten": Panels und kompakter Verlauf */
#panel, #historyFrame {{
    background: {t["surface"]}; border: 1px solid {t["line"]}; border-radius: 8px;
}}
#detailScroll, #detailBody {{ background: transparent; border: 0; }}
#historyRow {{ border: 0; border-bottom: 1px solid {t["line"]}; background: transparent; }}
#historyRow[last="true"] {{ border-bottom: 0; }}
#historyRow QLabel {{ border: 0; background: transparent; font-size: 13px; }}
#panel QLabel {{ border: 0; background: transparent; }}

/* Personenkopf, Streifen und Verlauf in "Personen" */
#personHeader {{ background: {t["surface"]}; border-bottom: 1px solid {t["line"]}; }}
#avatarLarge {{
    background: {t["surface-2"]}; border: 1px solid {t["line"]}; border-radius: 28px;
    color: {t["muted"]}; font-size: 18px; font-weight: 600;
}}
#tag {{
    border: 1px solid {t["line"]}; border-radius: 9px; padding: 1px 8px;
    color: {t["muted"]}; font-size: 11px;
}}
#trashButton {{ background: transparent; border-color: transparent; padding: 0; }}
#trashButton:hover {{ background: {missed_soft}; }}
#threadStrip {{ background: {t["surface"]}; border-bottom: 1px solid {t["line"]}; }}
#threadStrip QLabel {{ color: {t["muted"]}; font-size: 12px; }}
#threadScroll, #threadBody {{ background: {t["bg"]}; }}
#daySeparator {{
    background: {t["surface"]}; border: 1px solid {t["line"]}; border-radius: 10px;
    padding: 2px 10px; color: {t["muted"]}; font-size: 11px;
}}
#callBubble, #voicemailBubble {{
    background: {t["surface"]}; border: 1px solid {t["line"]}; border-radius: 14px;
    padding: 9px 11px;
}}
#callBubble[direction="in"] {{ border-bottom-left-radius: 4px; }}
#callBubble[direction="out"] {{
    background: {t["accent-soft"]}; border-bottom-right-radius: 4px;
}}
#voicemailBubble {{ border-color: {vm_line}; border-bottom-left-radius: 4px; }}
#callBubble[unseen="true"], #voicemailBubble[unseen="true"] {{
    border: 2px solid {t["accent"]}; padding: 8px 10px;
}}
#callBubble QLabel, #voicemailBubble QLabel, #callPill QLabel {{
    border: 0; background: transparent;
}}
#bubbleTitle {{ font-weight: 700; }}
#bubbleMeta {{ color: {t["muted"]}; font-size: 11px; }}
#callPill {{ border-radius: 13px; padding: 4px 12px; border: 1px solid {t["line"]}; }}
#callPill QLabel {{ font-size: 12px; }}
#callPill[kind="missed"] {{ background: {missed_soft}; border-color: {missed_line}; }}
#callPill[kind="missed"] QLabel {{ color: {t["missed"]}; }}
#callPill[kind="rejected"] {{ background: {t["surface"]}; }}
#callPill[kind="rejected"] QLabel {{ color: {t["rej"]}; }}
#callPill[unseen="true"] {{ border: 2px solid {t["accent"]}; padding: 3px 11px; }}
#callPill[unseen="true"] QLabel {{ font-weight: 700; }}
#playButton {{
    background: {t["vm"]}; border: 1px solid {t["vm"]}; border-radius: 15px; padding: 0;
    min-height: 28px; min-width: 28px;
}}
#playButton:hover {{ background: {t["vm"]}; border-color: {t["vm"]}; }}

/* Laufender Anruf: Leiste ("Drei Spalten") bzw. schwebende Karte ("Personen") */
#runningCall {{ background: {t["live-soft"]}; border-bottom: 1px solid {t["line"]}; }}
#runningCall[floating="true"] {{
    background: {t["surface"]}; border: 1px solid {live_line}; border-radius: 14px;
}}
#runningCall QLabel {{ color: {t["fg"]}; border: 0; }}
#runningCall #liveDot {{ background: {t["live"]}; border-radius: 4px; }}
#runningCall #liveHeadline {{ font-weight: 700; }}
#runningCall #liveTimer {{ font-family: "{FONT_MONO}"; }}
#runningCall[floating="true"] #liveHeadline {{
    color: {t["muted"]}; font-size: 12px; font-weight: 400;
}}
#runningCall[floating="true"] #liveName {{ font-weight: 700; }}
#runningCall[floating="true"] #liveState {{ color: {t["muted"]}; font-size: 12px; }}
#runningCall[floating="true"] #liveTimer {{ font-size: 18px; }}

/* Klingel-Popup (eingehender Anruf) */
#ringCard {{ background: {t["surface"]}; border: 1px solid {t["line"]}; }}
#ringCard QLabel {{ border: 0; }}
#ringIcon {{ background: {t["live-soft"]}; border-radius: 20px; }}
#ringName {{ font-size: 16px; font-weight: 700; }}
#ringNumber {{ font-family: "{FONT_MONO}"; color: {t["muted"]}; font-size: 12px; }}

/* Dialoge und Meldungsfenster */
QDialog QLabel, QMessageBox QLabel {{ border: 0; }}
QMessageBox {{ background: {t["surface"]}; }}
QMessageBox QLabel {{ color: {t["fg"]}; }}
QDialogButtonBox QPushButton, QMessageBox QPushButton {{ min-width: 72px; }}
QGroupBox {{
    border: 1px solid {t["line"]}; border-radius: 8px; margin-top: 10px; padding: 12px 10px 8px;
    background: {t["surface"]};
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {t["muted"]};
}}
QDialogButtonBox, QMessageBox {{ dialogbuttonbox-buttons-have-icons: 0; }}
QCheckBox, QRadioButton {{ spacing: 8px; color: {t["fg"]}; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px; height: 16px; background: {t["surface"]}; border: 1px solid {t["muted"]};
}}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:checked {{
    background: {t["accent"]}; border-color: {t["accent"]}; image: url({_check_image()});
}}
QRadioButton::indicator:checked {{
    background: {t["accent"]}; border: 4px solid {t["surface"]};
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: {t["line"]}; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {t["muted"]}; }}
QProgressBar {{
    background: {t["surface-2"]}; border: 1px solid {t["line"]}; border-radius: 6px;
    text-align: center; color: {t["fg"]}; min-height: 16px;
}}
QProgressBar::chunk {{ background: {t["accent"]}; border-radius: 5px; }}
QMenu {{
    background: {t["surface"]}; border: 1px solid {t["line"]}; padding: 4px;
}}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {t["accent-soft"]}; color: {t["accent"]}; }}
QMenu::item:disabled {{ color: {t["muted"]}; }}
QMenu::separator {{ height: 1px; background: {t["line"]}; margin: 4px 6px; }}

/* "Drei Spalten": Navigation und Trennlinien */
#sideNav {{ background: {t["surface-2"]}; border-right: 1px solid {t["line"]}; }}
#sideNav QLabel {{ border: 0; }}
QSplitter#mainSplitter::handle {{ background: {t["line"]}; }}

/* Anordnung "Personen" */
#sidebar {{ background: {t["surface-2"]}; border-right: 1px solid {t["line"]}; }}
#sidebarTop {{ border-bottom: 1px solid {t["line"]}; }}
#peopleList {{ background: {t["surface-2"]}; border: 0; outline: none; }}
#callFilterBar {{ border-bottom: 1px solid {t["line"]}; }}
#callList {{ background: {t["surface"]}; border: 0; outline: none; }}
#statusStrip {{ background: {t["surface-2"]}; border-top: 1px solid {t["line"]}; }}
#statusStrip QLabel {{ color: {t["muted"]}; font-size: 12px; }}

/* Kopfleiste ("Drei Spalten") und Statusleiste ("Personen"): Verbindung, Stand, Menü */
#headerBar {{ background: {t["surface-2"]}; border-bottom: 1px solid {t["line"]}; }}
#headerBar QLabel {{ color: {t["muted"]}; font-size: 12px; }}
#headerBar QLabel[role="brand"] {{ color: {t["fg"]}; font-size: 14px; }}
#connectionDot {{ background: {t["muted"]}; border-radius: 4px; }}
#connectionDot[state="ok"] {{ background: {t["live"]}; }}
#connectionDot[state="error"] {{ background: {t["missed"]}; }}
#chromeMenuButton {{ border: 1px solid transparent; border-radius: 6px; padding: 4px; }}
#chromeMenuButton:hover {{ background: {t["surface"]}; border-color: {t["line"]}; }}
#chromeMenuButton::menu-indicator {{ image: none; }}
"""


def apply_theme(app: QApplication, dark: bool | None = None) -> None:
    """Einmal beim Start: Schriften laden, Fusion-Stil, Palette und Stylesheet setzen.
    Ohne Angabe folgt hell/dunkel der Systemeinstellung."""
    global _tokens, _fonts_loaded
    if dark is None:
        dark = desktop_scheme.prefers_dark(app)
    _tokens = dict(_DARK if dark else _LIGHT)
    _icon_pixmap.cache_clear()
    if not _fonts_loaded:
        _load_fonts()
        _fonts_loaded = True
    if app.style().objectName().lower() != "fusion":
        app.setStyle("Fusion")
    app.setPalette(_palette())
    # In Punkt statt Pixel (10.5pt = 14px bei 96 dpi): vorhandener Code rechnet mit
    # font.pointSize() + n, das bei Pixelgrößen -1 liefern würde.
    base = QFont(FONT_SANS)
    base.setPointSizeF(10.5)
    app.setFont(base)
    app.setStyleSheet(stylesheet())
    # Selbst gezeichnete Teile (Delegates, Segment-Schalter, Abzeichen) lesen die Farben erst
    # beim Zeichnen: alle offenen Widgets neu zeichnen lassen, dann die Icon-Besitzer melden.
    for widget in app.allWidgets():
        widget.update()
    signals.changed.emit()


def resolve_dark(appearance: str, app: QApplication) -> bool:
    """Ob das Design dunkel ist: "dark"/"light" fest, sonst ("system") wie der Desktop."""
    if appearance == "dark":
        return True
    if appearance == "light":
        return False
    return desktop_scheme.prefers_dark(app)
