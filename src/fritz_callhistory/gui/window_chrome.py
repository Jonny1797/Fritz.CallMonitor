"""Fensterrahmen ohne Menü- und Statusleiste: Verbindung, Stand, Aktualisieren, Menü.

Eine `ChromeBar` sitzt als Kopfleiste in "Drei Spalten" bzw. als Statusleiste in "Personen".
Die Aktionen gehören dem Hauptfenster; die Leiste platziert nur Schaltflächen dafür."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from fritz_callhistory.gui import theme

# Verbindungszustand der Box: zuletzt gut, zuletzt fehlgeschlagen oder noch unbekannt.
CONNECTION_OK = "ok"
CONNECTION_ERROR = "error"
CONNECTION_UNKNOWN = "unknown"

_CONNECTION_TEXT = {
    CONNECTION_OK: "fritz.box verbunden",
    CONNECTION_ERROR: "fritz.box nicht erreichbar",
    CONNECTION_UNKNOWN: "fritz.box nicht verbunden",
}


class ChromeBar(QFrame):
    message_label: QLabel  # vor der Zuweisung schon in einem Lambda benutzt

    def __init__(self, *, header: bool, parent: QWidget | None = None) -> None:
        """header=True: Kopfleiste mit Marke; sonst die Statusleiste von "Personen"."""
        super().__init__(parent)
        self.setObjectName("headerBar" if header else "statusStrip")
        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(lambda: self.message_label.setText(""))
        self._syncing = False
        self._last_sync: datetime | None = None
        self._brand_icon: QLabel | None = None

        self.connection_dot = QLabel()
        self.connection_dot.setObjectName("connectionDot")
        self.connection_dot.setFixedSize(8, 8)
        self.connection_label = QLabel()
        self.synced_label = QLabel()
        self.message_label = QLabel()
        self.message_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.refresh_button = QPushButton("Aktualisieren")
        self.refresh_button.setProperty("size", "small")
        self.menu_button = QToolButton()
        self.menu_button.setObjectName("chromeMenuButton")
        self.menu_button.setToolTip("Menü")
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._menu = QMenu(self.menu_button)
        self.menu_button.setMenu(self._menu)

        row = QHBoxLayout(self)
        vertical = 8 if header else 4
        row.setContentsMargins(14, vertical, 14, vertical)
        row.setSpacing(14 if header else 10)
        if header:
            self._brand_icon = QLabel()
            brand_icon = self._brand_icon
            brand = QLabel("Anrufverlauf")
            theme.set_role(brand, "brand")
            row.addWidget(brand_icon)
            row.addWidget(brand)
        row.addWidget(self.connection_dot)
        row.addWidget(self.connection_label)
        if header:
            row.addWidget(self.message_label, 1)
            row.addWidget(self.synced_label)
            row.addWidget(self.refresh_button)
        else:
            row.addWidget(self.synced_label)
            row.addWidget(self.refresh_button)
            row.addWidget(self.message_label, 1)
        # Weitere Schaltflächen (z.B. "Sicherung & Import") stehen vor dem Menü.
        self._menu_index = row.count()
        row.addWidget(self.menu_button)
        self._row = row

        self._apply_icons()
        theme.signals.changed.connect(self._apply_icons)
        self.set_connection(CONNECTION_UNKNOWN)
        self._refresh_synced_label()

    def _apply_icons(self) -> None:
        self.refresh_button.setIcon(theme.icon("refresh"))
        self.menu_button.setIcon(theme.icon("menu"))
        if self._brand_icon is not None:
            self._brand_icon.setPixmap(theme.icon_pixmap("phone", "fg", 16))

    def add_trailing_widget(self, widget: QWidget) -> None:
        self._row.insertWidget(self._menu_index, widget)
        self._menu_index += 1

    def bind_actions(self, sync_action: QAction, menu_actions: list[QAction]) -> None:
        """Die Schaltfläche löst `sync_action` aus und spiegelt deren Aktiviertheit."""
        self._sync_action = sync_action
        self.refresh_button.clicked.connect(sync_action.trigger)
        # Gebundene Methode statt Lambda: die Verbindung endet mit dieser Leiste
        # (ein Anordnungswechsel zerstört die alte, die Aktion lebt weiter).
        sync_action.changed.connect(self._on_sync_action_changed)
        self._on_sync_action_changed()
        self._menu.clear()
        for action in menu_actions:
            self._menu.addAction(action)

    def _on_sync_action_changed(self) -> None:
        self.refresh_button.setEnabled(self._sync_action.isEnabled())

    def set_connection(self, state: str) -> None:
        self.connection_label.setText(_CONNECTION_TEXT[state])
        self.connection_dot.setProperty("state", state)
        style = self.connection_dot.style()
        style.unpolish(self.connection_dot)
        style.polish(self.connection_dot)

    def set_last_sync(self, when: datetime | None) -> None:
        self._last_sync = when
        self._refresh_synced_label()

    def set_syncing(self, syncing: bool) -> None:
        self._syncing = syncing
        self._refresh_synced_label()

    def _refresh_synced_label(self) -> None:
        if self._syncing:
            text = "Synchronisiere …"
        elif self._last_sync is not None:
            text = f"Stand {self._last_sync:%H:%M}"
        else:
            text = "Noch nicht synchronisiert"
        self.synced_label.setText(text)

    def show_message(self, text: str, timeout_ms: int = 0) -> None:
        self._message_timer.stop()
        self.message_label.setText(text)
        self.message_label.setToolTip(text)
        if timeout_ms > 0:
            self._message_timer.start(timeout_ms)

    def message(self) -> str:
        return self.message_label.text()
