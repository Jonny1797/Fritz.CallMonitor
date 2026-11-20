"""Hell/dunkel des Desktops - auch dort, wo Qt es nicht erkennt.

Qt meldet die Farbwahl des Desktops nur über sein Plattform-Theme. Unter Linux mit
z. B. qt6ct (Hyprland, Sway, …) bleibt ``styleHints().colorScheme()`` dann ``Unknown``,
obwohl der Desktop "dunkel bevorzugt" eingestellt hat. Diese Einstellung steht
desktopübergreifend im XDG-Desktop-Portal (``org.freedesktop.appearance``/``color-scheme``:
0 = keine Vorgabe, 1 = dunkel, 2 = hell); dort wird nachgefragt, wenn Qt nichts weiss.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import SLOT, QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication

_SERVICE = "org.freedesktop.portal.Desktop"
_PATH = "/org/freedesktop/portal/desktop"
_INTERFACE = "org.freedesktop.portal.Settings"
_NAMESPACE = "org.freedesktop.appearance"
_KEY = "color-scheme"
_TIMEOUT_MS = 1000


def _session_bus():
    """Die D-Bus-Sitzung oder None (kein Linux, kein QtDBus, kein Bus)."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        from PySide6.QtDBus import QDBusConnection
    except ImportError:
        return None
    bus = QDBusConnection.sessionBus()
    return bus if bus.isConnected() else None


def _dark_from_portal_value(value) -> bool | None:
    """1 = dunkel, 2 = hell, alles andere = keine Vorgabe."""
    if hasattr(value, "variant"):  # QDBusVariant
        value = value.variant()
    if value == 1:
        return True
    if value == 2:
        return False
    return None


def portal_prefers_dark() -> bool | None:
    """Fragt das Portal; None, wenn es keine Vorgabe gibt oder das Portal fehlt."""
    bus = _session_bus()
    if bus is None:
        return None
    from PySide6.QtDBus import QDBus, QDBusMessage

    message = QDBusMessage.createMethodCall(_SERVICE, _PATH, _INTERFACE, "ReadOne")
    message.setArguments([_NAMESPACE, _KEY])
    reply = bus.call(message, QDBus.CallMode.Block, _TIMEOUT_MS)
    if reply.type() != QDBusMessage.MessageType.ReplyMessage or not reply.arguments():
        return None
    return _dark_from_portal_value(reply.arguments()[0])


def scheme_is_dark(scheme: Qt.ColorScheme) -> bool:
    """Ob ein von Qt gemeldetes Farbschema dunkel ist; bei ``Unknown`` entscheidet das Portal."""
    if scheme != Qt.ColorScheme.Unknown:
        return scheme == Qt.ColorScheme.Dark
    return portal_prefers_dark() is True


def prefers_dark(app: QApplication) -> bool:
    return scheme_is_dark(app.styleHints().colorScheme())


class PortalSchemeWatcher(QObject):
    """Meldet, wenn der Desktop über das Portal zwischen hell und dunkel wechselt."""

    changed = Signal(bool)  # True = dunkel

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.connected = False
        bus = _session_bus()
        if bus is not None:
            # Der Slot nimmt die ganze Nachricht: eine Signatur mit QDBusVariant lässt
            # sich aus PySide heraus nicht verbinden.
            self.connected = bus.connect(
                _SERVICE,
                _PATH,
                _INTERFACE,
                "SettingChanged",
                self,
                SLOT("_on_setting_changed(QDBusMessage)"),
            )

    def handle_setting(self, namespace: str, key: str, value) -> None:
        if namespace == _NAMESPACE and key == _KEY:
            self.changed.emit(_dark_from_portal_value(value) is True)

    @Slot("QDBusMessage")
    def _on_setting_changed(self, message) -> None:
        arguments = message.arguments()
        if len(arguments) == 3:
            self.handle_setting(*arguments)
