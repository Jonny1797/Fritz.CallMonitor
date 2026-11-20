"""Hauptfenster: Kontaktliste (Name/Nummer/letzter Kontakt/Anzahl Anrufe),
Suche, Detailansicht und Sync-Aktion im Menü (im Hintergrund-Thread)."""

from __future__ import annotations

import os
import sqlite3
import subprocess
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory import config as config_module
from fritz_callhistory.config import Config
from fritz_callhistory.db.repository import ContactRepository, SyncStateRepository
from fritz_callhistory.fritz.exceptions import FritzBoxAuthError
from fritz_callhistory.app_update import (
    AppUpdater,
    ReleaseAvailable,
    RestartPending,
    UpdateCancelled,
    UpToDate,
)
from fritz_callhistory.errors import AppError
from fritz_callhistory.gui import desktop_scheme, theme, update_dialogs
from fritz_callhistory.gui.about_dialog import show_about_dialog
from fritz_callhistory.gui.background_tasks import BackgroundTasks, CancelHandle
from fritz_callhistory.gui.classic_layout import ClassicLayout
from fritz_callhistory.gui import backup_panel
from fritz_callhistory.gui.callmonitor_worker import CallMonitorThread
from fritz_callhistory.gui.credentials_dialog import CredentialsDialog
from fritz_callhistory.gui.icon import app_icon
from fritz_callhistory.gui.main_layout import MainLayout
from fritz_callhistory.gui.people_layout import PeopleLayout
from fritz_callhistory.gui.incoming_call_popup import IncomingCallPopup
from fritz_callhistory.gui.phonebook_picker_dialog import PhonebookPickerDialog
from fritz_callhistory.gui.settings_dialog import SettingsDialog
from fritz_callhistory.gui.window_chrome import CONNECTION_ERROR, CONNECTION_OK, CONNECTION_UNKNOWN
from fritz_callhistory.sync import backup
from fritz_callhistory.sync.box_gateway import BoxGateway
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.sync.history import person_key_of
from fritz_callhistory.sync.normalize import format_number_display
from fritz_callhistory.version import APP_NAME

# Letzte Absicherung für closeEvent(): Sync und Box-Import haben
# in fritz/client.py zwar ein Netzwerk-Timeout, das deckt aber z.B. keinen
# hängenden DNS-Lookup ab (socket.getaddrinfo() kennt kein Timeout). Damit
# das Beenden trotzdem nie unbegrenzt hängen bleibt, wird nach dieser Frist
# hart abgebrochen, falls dann immer noch eine Hintergrundaufgabe läuft.
_SHUTDOWN_FAILSAFE_MS = 30_000


# Ctrl+1…n schalten Bereiche um; die Anordnung ignoriert Indizes ausserhalb ihrer Bereiche.
_MAX_SECTIONS = 4


@dataclass
class _ActiveCall:
    """Ein laufender Live-Anruf, wie das Fenster ihn sich merkt, um ihn nach einem Wechsel
    der Anordnung in der neuen nachzuspielen (die alte samt ihrem Zustand wird verworfen)."""

    caller_number: str
    called_number: str
    rang_at: datetime
    connected_at: datetime | None = None


def _qapp() -> QApplication:
    """Die laufende QApplication (das Hauptfenster existiert nie ohne sie)."""
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    return app


class MainWindow(QMainWindow):
    def __init__(
        self,
        connection: sqlite3.Connection,
        config: Config,
        gateway: BoxGateway,
        app_updater: AppUpdater | None = None,
    ) -> None:
        super().__init__()
        self._app_updater = app_updater
        self.setWindowTitle(APP_NAME)
        self.resize(900, 600)

        # Besitzer aller einmaligen Hintergrundaufgaben (Sync, Wählen, Beenden-Ablauf).
        self.background_tasks = BackgroundTasks(
            self, failsafe_timeout_s=_SHUTDOWN_FAILSAFE_MS / 1000
        )
        self._gateway = gateway
        self._config = config
        self._quit_requested = False
        self._restart_command: list[str] | None = None
        # Laufende Update-Installation (Abbruch-Griff, Fortschrittsdialog); Beenden bricht ab.
        self._update_install: tuple[CancelHandle, QProgressDialog] | None = None
        self._sync_auth_declined = False
        self._last_sync_user_initiated = False

        self._contacts_repo = ContactRepository(connection)
        self._caller_directory = CallerDirectory.for_connection(connection)
        self._show_incoming_call_popup = config.show_incoming_call_popup
        self._incoming_call_popups: dict[str, IncomingCallPopup] = {}
        self._active_calls: dict[str, _ActiveCall] = {}
        # Vorab auf None: _refresh_credentials_state() legt den Timer erst an,
        # sobald Zugangsdaten vorhanden sind und ein Intervall konfiguriert ist.
        self._auto_sync_timer: QTimer | None = None

        self._connection = connection
        self._layout = self._build_layout(config.layout)
        self._central_box = QVBoxLayout()
        self._central_box.setContentsMargins(0, 0, 0, 0)
        central = QWidget()
        central.setLayout(self._central_box)
        self._central_box.addWidget(self._layout)
        self.setCentralWidget(central)

        # Zustand von Kopf-/Statusleiste; wird bei einem Wechsel der Anordnung neu gesetzt.
        self._connection_state = CONNECTION_UNKNOWN
        self._last_sync: datetime | None = None

        # Als self._xxx gehalten statt als lokale Variable: ohne eine
        # bleibende Python-Referenz hat sich das QAction-Objekt in der Praxis
        # als vorzeitig von shiboken zerstört erwiesen (RuntimeError
        # "Internal C++ object already deleted").
        self._sync_action = QAction("Aktualisieren", self)
        self._sync_action.setShortcut(QKeySequence("F5"))
        self._sync_action.triggered.connect(lambda: self._trigger_sync(user_initiated=True))
        self._sync_action.setEnabled(gateway.has_credentials)

        self._settings_action = QAction("Einstellungen…", self)
        self._settings_action.triggered.connect(self._open_settings_dialog)
        self._credentials_action = QAction("Zugangsdaten ändern…", self)
        self._credentials_action.triggered.connect(self._open_credentials_dialog)
        # Ohne Menüleiste muss das Fenster das F5-Kürzel selbst halten.
        self.addAction(self._sync_action)

        self._about_action = QAction("Über…", self)
        self._about_action.triggered.connect(lambda: show_about_dialog(self))
        self._check_update_action = QAction("Nach Updates suchen…", self)
        self._check_update_action.setEnabled(app_updater is not None)
        self._check_update_action.triggered.connect(self._check_for_updates)
        # Schnelles Umschalten hell/dunkel; der Text nennt das Ziel (siehe _update_appearance_action)
        self._toggle_appearance_action = QAction(self)
        self._toggle_appearance_action.triggered.connect(self._toggle_appearance)
        self._update_appearance_action()
        theme.signals.changed.connect(self._update_appearance_action)
        QApplication.styleHints().colorSchemeChanged.connect(self._on_color_scheme_changed)
        # Wo Qt die Farbwahl des Desktops nicht kennt (z. B. qt6ct), meldet sie das Portal.
        self._portal_scheme = desktop_scheme.PortalSchemeWatcher(self)
        self._portal_scheme.changed.connect(self._on_portal_scheme_changed)
        self._menu_actions = [
            self._toggle_appearance_action,
            self._settings_action,
            self._credentials_action,
            self._check_update_action,
            self._about_action,
        ]
        self._attach_chrome(self._layout)

        # Zwei Shortcuts für dieselbe Aktion: "/" ist die vertraute Konvention
        # (GitHub, Slack, ...), landet aber auf einer deutschen Tastatur auf
        # einer Shift-Ebene (QWERTZ) - Ctrl+F als layoutunabhängiger
        # Zweitweg. Als self._xxx gehalten aus demselben Grund wie
        # self._sync_action oben (siehe dortiger Kommentar).
        self._focus_search_shortcut = QShortcut(QKeySequence("/"), self)
        self._focus_search_shortcut.activated.connect(self._focus_search)
        self._focus_search_shortcut_ctrl_f = QShortcut(QKeySequence("Ctrl+F"), self)
        self._focus_search_shortcut_ctrl_f.activated.connect(self._focus_search)

        self._dial_selected_shortcut = QShortcut(QKeySequence("Ctrl+D"), self)
        self._dial_selected_shortcut.activated.connect(self._dial_selected)

        self._section_shortcuts = [
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self) for i in range(_MAX_SECTIONS)
        ]
        for i, shortcut in enumerate(self._section_shortcuts):
            shortcut.activated.connect(lambda index=i: self._layout.show_section(index))

        self._refresh_credentials_state()

        # Verzögert per singleShot(0, ...) statt direktem Aufruf: so kehrt
        # __init__ zuerst zurück und das Fenster wird sichtbar, bevor der
        # Sync-Thread im Hintergrund lostippt.
        QTimer.singleShot(0, self._trigger_sync)

        self._tray_icon = QSystemTrayIcon(app_icon(), self)
        self._tray_icon.setToolTip(APP_NAME)

        self._tray_menu = QMenu(self)
        self._tray_show_action = QAction("Anzeigen", self)
        self._tray_show_action.triggered.connect(self._restore_from_tray)
        self._tray_menu.addAction(self._tray_show_action)
        self._tray_menu.addSeparator()
        self._tray_quit_action = QAction("Beenden", self)
        self._tray_quit_action.triggered.connect(self._request_quit)
        self._tray_menu.addAction(self._tray_quit_action)
        self._tray_icon.setContextMenu(self._tray_menu)

        # Trigger deckt Links-/Doppelklick ab, ist aber auf manchen Linux-
        # Desktops (v.a. StatusNotifierItem/Wayland) für Linksklick nicht
        # zuverlässig - "Anzeigen" im Kontextmenü ist deshalb der eigentlich
        # verlässliche Weg, hier nur ein Komfort-Zusatz.
        self._tray_icon.activated.connect(self._on_tray_icon_activated)
        self._tray_icon.show()

        self._call_monitor: CallMonitorThread | None = None
        self._call_monitor_connection_lost_shown = False
        if config.address:
            self._call_monitor = CallMonitorThread(config.address, parent=self)
            self._call_monitor.ring.connect(self._on_ring)
            self._call_monitor.ring.connect(self._on_live_ring)
            self._call_monitor.connected.connect(self._on_live_connected)
            self._call_monitor.disconnected.connect(self._on_live_disconnected)
            self._call_monitor.connected.connect(self._close_incoming_call_popup)
            self._call_monitor.disconnected.connect(self._close_incoming_call_popup)
            self._call_monitor.connection_lost.connect(self._on_call_monitor_connection_lost)
            self._call_monitor.connection_lost.connect(lambda *_: self._clear_live_calls())
            self._call_monitor.start()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._config.minimize_to_tray_on_close and not self._quit_requested:
            event.ignore()
            self.hide()
            return

        if not self.background_tasks.is_quitting:
            if self._call_monitor is not None:
                self._call_monitor.stop()
            # Laufenden Update-Download abbrechen, statt auf den Failsafe zu warten.
            if self._update_install is not None:
                handle, progress = self._update_install
                handle.cancel()
                progress.close()
            # Ab jetzt starten keine Hintergrundaufgaben mehr, ihre Callbacks entfallen.
            self.background_tasks.begin_quit()

        # Läuft noch eine Hintergrundaufgabe, wird das Fenster nur versteckt (wirkt für
        # den Nutzer bereits geschlossen); sobald die letzte fertig ist, löst
        # all_finished close() erneut aus. Der Failsafe liegt in BackgroundTasks.
        if not self.background_tasks.is_idle():
            self.hide()
            event.ignore()
            self.background_tasks.all_finished.connect(
                self.close, Qt.ConnectionType.UniqueConnection
            )
            return

        if self._call_monitor is not None:
            self._call_monitor.wait(2000)
        super().closeEvent(event)
        self._launch_restart()

        # quitOnLastWindowClosed (Qt's impliziter "letztes Fenster zu ->
        # beenden"-Mechanismus) hat sich in der Praxis als nicht zuverlässig
        # herausgestellt, um app.exec() tatsächlich zurückkehren zu lassen -
        # vermutlich abhängig von Plattform/Compositor und dem hier immer
        # sichtbaren QSystemTrayIcon. Explizit quit() aufzurufen macht das
        # unabhängig davon; main() in app.py sorgt zusätzlich dafür, dass
        # der Prozess unmittelbar endet, sobald app.exec() zurückkehrt (statt
        # sich auf Pythons normale, langsamere Aufräum-Reihenfolge zu
        # verlassen).
        app_instance = QApplication.instance()
        if app_instance is not None:
            app_instance.quit()

    def _on_tray_icon_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_from_tray()

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _request_quit(self) -> None:
        """Einziger Weg, die App wirklich zu beenden, wenn Minimize-to-Tray aktiv
        ist - setzt das sticky Flag, damit closeEvent() nicht wieder nur
        minimiert, und stösst dann denselben close()-Ablauf an wie ein
        normaler Fensterschluss bei deaktiviertem Minimize-to-Tray (inkl.
        Busy-Thread-Drain/Failsafe)."""
        self._quit_requested = True
        self.close()

    # Live-Anrufe: merken und an die aktuelle Anordnung weiterreichen
    def _on_live_ring(self, connection_id: str, caller_number: str, called_number: str) -> None:
        self._active_calls[connection_id] = _ActiveCall(
            caller_number, called_number, rang_at=datetime.now()
        )
        self._layout.on_live_ring(connection_id, caller_number, called_number)

    def _on_live_connected(self, connection_id: str) -> None:
        call = self._active_calls.get(connection_id)
        if call is not None:
            call.connected_at = datetime.now()
        self._layout.on_live_connected(connection_id)

    def _on_live_disconnected(self, connection_id: str) -> None:
        self._active_calls.pop(connection_id, None)
        self._layout.on_live_disconnected(connection_id)

    def _clear_live_calls(self) -> None:
        self._active_calls.clear()
        self._layout.clear_live_calls()

    def _replay_live_calls(self, layout: MainLayout) -> None:
        for connection_id, call in self._active_calls.items():
            layout.on_live_ring(connection_id, call.caller_number, call.called_number, call.rang_at)
            if call.connected_at is not None:
                layout.on_live_connected(connection_id, call.connected_at)

    def _on_ring(self, connection_id: str, caller_number: str, called_number: str) -> None:
        identity = self._caller_directory.identify(caller_number)
        # Nur bekannte Anrufer (mit Verlauf) bekommen "Kontakt anzeigen"; geöffnet wird
        # über den Personenschlüssel (Telefonbuch-Kontakt oder Nummer), nicht die Anrufer-id.
        person_key = person_key_of(identity) if identity.caller_id is not None else None
        notes = identity.notes
        if identity.is_anonymous:
            message = "Unbekannte / unterdrückte Nummer"
        else:
            message = identity.label()
        self._tray_icon.showMessage(
            "Eingehender Anruf", message, QSystemTrayIcon.MessageIcon.Information, 8000
        )
        if self._show_incoming_call_popup:
            self._show_incoming_call_window(
                connection_id,
                message,
                "" if identity.is_anonymous else format_number_display(identity.number),
                notes,
                person_key,
            )

    def _show_incoming_call_window(
        self,
        connection_id: str,
        title: str,
        subtitle: str,
        notes: str | None,
        person_key: str | None,
    ) -> None:
        popup = IncomingCallPopup(connection_id, title, subtitle, notes, person_key, parent=None)
        popup.open_contact_requested.connect(self._layout.show_person)
        popup.destroyed.connect(lambda: self._incoming_call_popups.pop(connection_id, None))
        stack_index = len(self._incoming_call_popups)
        self._incoming_call_popups[connection_id] = popup

        screen = QApplication.primaryScreen()
        margin = 16
        popup.adjustSize()
        if screen is not None:
            geometry = screen.availableGeometry()
            x = geometry.right() - popup.width() - margin
            y = (
                geometry.bottom()
                - popup.height()
                - margin
                - stack_index * (popup.height() + margin)
            )
            popup.move(x, y)
        popup.show()

    def _close_incoming_call_popup(self, connection_id: str) -> None:
        popup = self._incoming_call_popups.get(connection_id)
        if popup is not None:
            popup.close()

    def _show_status(self, text: str, timeout_ms: int = 0) -> None:
        """Kurze Meldung in Kopf- bzw. Statusleiste der aktuellen Anordnung."""
        self._layout.show_message(text, timeout_ms)

    def _attach_chrome(self, layout: MainLayout) -> None:
        """Bindet Aktionen an die Leiste der Anordnung und setzt ihren Zustand."""
        layout.bind_window_actions(self._sync_action, self._menu_actions)
        layout.set_connection_state(self._connection_state)
        layout.set_last_sync(self._last_sync)
        layout.set_syncing(self.background_tasks.is_running("sync"))

    def _set_connection_state(self, state: str) -> None:
        self._connection_state = state
        self._layout.set_connection_state(state)

    def _on_call_monitor_connection_lost(self, message: str) -> None:
        self._set_connection_state(CONNECTION_ERROR)
        if self._call_monitor_connection_lost_shown:
            return
        self._call_monitor_connection_lost_shown = True
        self._show_status(
            "CallMonitor nicht erreichbar - ist der Wählcode #96*5* auf der Box aktiviert? "
            "(Verbindung wird automatisch weiter versucht.)",
            10000,
        )

    def _focus_search(self) -> None:
        self._layout.focus_search()

    def _dial_selected(self) -> None:
        self._layout.dial_selected()

    def _dial_number(self, number: str) -> None:
        # is_quitting-Check: ohne ihn könnte ein Rechtsklick kurz vor dem Schliessen noch einen
        # Anruf-Versuch starten, den closeEvent() (das den Schliessvorgang schon
        # eingeleitet hat) nicht mehr erwartet.
        if self.background_tasks.is_quitting or not self._gateway.has_credentials:
            if not self.background_tasks.is_quitting:
                self._show_status("Anrufen nicht verfügbar (keine Zugangsdaten hinterlegt)", 5000)
            return
        if self.background_tasks.is_running("dial"):
            self._show_status("Es läuft bereits ein Anruf-Versuch …", 5000)
            return
        started = self.background_tasks.start(
            lambda: self._gateway.dial(number),
            self,
            lambda _result: self._on_dial_succeeded(number),
            lambda exc: self._on_dial_failed(str(exc)),
            key="dial",
        )
        if started:
            self._show_status(f"Rufe {format_number_display(number)} an …")

    def _refresh_credentials_state(self) -> None:
        """Gleicht den eigenen Zustand mit dem Gateway ab (nach Zugangsdaten- oder
        Einstellungsänderung): Sync-Aktion, Box-Import-Aktion und Auto-Sync-Timer."""
        has_credentials = self._gateway.has_credentials
        self._sync_action.setEnabled(
            has_credentials and not self.background_tasks.is_running("sync")
        )
        self._layout.refresh_import_from_box_enabled()
        interval = self._config.sync_interval_minutes
        if has_credentials and interval:
            if self._auto_sync_timer is None:
                self._auto_sync_timer = QTimer(self)
                self._auto_sync_timer.timeout.connect(self._trigger_sync)
            # Nur bei Änderung neu starten: sonst würde jeder fertige Sync (F5,
            # nach Anrufende) den Countdown bis zum nächsten Auto-Sync zurücksetzen.
            # .start(msec) statt setInterval(): auf einem bereits laufenden
            # QTimer startet das den Countdown zuverlässig neu.
            interval_ms = interval * 60 * 1000
            timer = self._auto_sync_timer
            if not timer.isActive() or timer.interval() != interval_ms:
                timer.start(interval_ms)
        elif self._auto_sync_timer is not None:
            self._auto_sync_timer.stop()

    def _build_layout(self, name: str) -> MainLayout:
        if name == "people":
            layout: MainLayout = PeopleLayout(
                self._connection, self.background_tasks, self._gateway
            )
        else:
            layout = ClassicLayout(self._connection, self.background_tasks, self._gateway)
        layout.call_requested.connect(self._dial_number)
        layout.live_call_ended.connect(self._trigger_sync)
        layout.backup_requested.connect(self._start_backup)
        layout.restore_requested.connect(self._start_restore)
        layout.box_import_requested.connect(self._open_phonebook_import_dialog)
        return layout

    def _switch_layout(self, name: str) -> None:
        """Tauscht die Anordnung sofort; Hintergrundaufgaben gehören dem Fenster und laufen weiter."""
        old = self._layout
        message = old.message()
        new = self._build_layout(name)
        new.set_filter_state(old.filter_state())
        self._central_box.replaceWidget(old, new)
        self._layout = new
        old.hide()
        old.deleteLater()
        self._attach_chrome(new)
        self._replay_live_calls(new)
        if message:
            new.show_message(message, 5000)

    def _apply_settings_change(self, new_config: Config) -> None:
        """Wendet eine gerade im Einstellungsdialog gespeicherte Config sofort an:
        das Gateway nutzt sie ab der nächsten Operation (z.B. neue Telefonbuch-IDs)."""
        if new_config.layout != self._config.layout:
            self._switch_layout(new_config.layout)
        appearance_changed = new_config.appearance != self._config.appearance
        self._config = new_config
        if appearance_changed:
            self._apply_appearance()
        self._show_incoming_call_popup = new_config.show_incoming_call_popup
        self._gateway.apply_config(new_config)
        self._refresh_credentials_state()

    def _apply_appearance(self) -> None:
        """Wendet die Darstellung (System/Hell/Dunkel) der Config sofort an."""
        app = _qapp()
        theme.apply_theme(app, dark=theme.resolve_dark(self._config.appearance, app))

    def _on_color_scheme_changed(self, scheme: Qt.ColorScheme) -> None:
        """Der Desktop wechselt hell/dunkel: nur bei "System" mitziehen."""
        if self._config.appearance == "system":
            theme.apply_theme(_qapp(), dark=desktop_scheme.scheme_is_dark(scheme))

    def _on_portal_scheme_changed(self, dark: bool) -> None:
        """Wechsel laut Portal: zählt nur, solange Qt selbst kein Farbschema kennt."""
        app = _qapp()
        if (
            self._config.appearance == "system"
            and app.styleHints().colorScheme() == Qt.ColorScheme.Unknown
        ):
            theme.apply_theme(app, dark=dark)

    def _update_appearance_action(self) -> None:
        self._toggle_appearance_action.setText(
            "Helles Design" if theme.is_dark() else "Dunkles Design"
        )

    def _toggle_appearance(self) -> None:
        """Menü-Umschalter: wechselt fest zu hell bzw. dunkel und merkt sich die Wahl."""
        new_config = replace(self._config, appearance="light" if theme.is_dark() else "dark")
        config_module.save(new_config)
        self._apply_settings_change(new_config)

    def _show_credentials_dialog(self) -> bool:
        """Zeigt den Zugangsdaten-Dialog; bei Annahme wird gespeichert, ans Gateway
        übergeben und der Fensterzustand aktualisiert. Gibt zurück, ob angenommen wurde."""
        dialog = CredentialsDialog(
            config_module.load(), self.background_tasks, self._gateway, parent=self
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        new_config = dialog.save(config_module.load())
        self._config = new_config
        self._gateway.apply_config(new_config)
        self._refresh_credentials_state()
        return True

    def _open_settings_dialog(self) -> None:
        dialog = SettingsDialog(self._config, parent=self)
        if not self._gateway.has_credentials:
            dialog.set_phonebooks_unavailable("Keine Zugangsdaten hinterlegt")
        else:
            self._load_phonebook_list(dialog, "phonebook-list-settings")

        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self._apply_settings_change(dialog.save(self._config))
                self._show_status("Einstellungen gespeichert.", 5000)
        finally:
            # Löschen statt nur verstecken: sonst sammelt sich je Öffnen ein Dialog an,
            # und ein spätes Telefonbuchlisten-Ergebnis erreicht den geschlossenen Dialog.
            dialog.deleteLater()

    def _load_phonebook_list(self, dialog, key: str) -> None:
        """Lädt die Telefonbuchliste über BackgroundTasks. Eigener Schlüssel je Dialog,
        damit beide unabhängig voneinander laden; der Dialog ist Kontext - er wird nach
        exec() gelöscht, ein spätes Ergebnis wird daher verworfen."""
        started = self.background_tasks.start(
            self._gateway.list_phonebooks,
            dialog,
            dialog.set_phonebooks,
            lambda exc: dialog.set_phonebooks_unavailable(str(exc)),
            key=key,
        )
        if not started and not self.background_tasks.is_running(key):
            dialog.set_phonebooks_unavailable("Die App wird beendet")

    def _open_phonebook_import_dialog(self) -> None:
        dialog = PhonebookPickerDialog(parent=self)
        if not self._gateway.has_credentials:
            dialog.set_phonebooks_unavailable("Keine Zugangsdaten hinterlegt")
        else:
            self._load_phonebook_list(dialog, "phonebook-list-import")

        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self._layout.import_from_box(dialog.selected_phonebook_ids())
        finally:
            dialog.deleteLater()  # siehe _open_settings_dialog()

    def _on_dial_succeeded(self, number: str) -> None:
        self._show_status(f"Anruf ausgelöst: {format_number_display(number)}", 5000)

    def _on_dial_failed(self, message: str) -> None:
        self._show_status(f"Anruf fehlgeschlagen: {message}", 8000)

    def _trigger_sync(self, user_initiated: bool = False) -> None:
        # Beim Beenden lehnt BackgroundTasks den Start ab (z.B. der per singleShot(0, ...)
        # verzögerte Start-Sync nach einem sehr frühen Schliessen).
        if not self._gateway.has_credentials or self.background_tasks.is_running("sync"):
            return
        self._last_sync_user_initiated = user_initiated
        started = self.background_tasks.start(
            self._gateway.sync,
            self,
            lambda result: self._on_sync_finished(*result),
            self._on_sync_error,
            key="sync",
        )
        if started:
            self._sync_action.setEnabled(False)
            self._layout.set_syncing(True)
            self._show_status("Synchronisiere mit der Fritz!Box …")

    def _on_sync_error(self, exc: AppError) -> None:
        # Login-Fehler separat, damit gezielt zur erneuten Eingabe aufgefordert wird.
        if isinstance(exc, FritzBoxAuthError):
            self._on_sync_auth_failed(str(exc))
        else:
            self._on_sync_failed(str(exc))

    def _on_sync_finished(self, inserted: int, updated: int) -> None:
        self._layout.set_syncing(False)
        self._last_sync = datetime.now()
        self._layout.set_last_sync(self._last_sync)
        self._set_connection_state(CONNECTION_OK)
        self._refresh_credentials_state()
        self._sync_auth_declined = False
        self._show_status(
            f"Sync abgeschlossen: {inserted} neue Anrufe, {updated} Kontakte aktualisiert", 5000
        )
        self._layout.clear_ended_live_calls()
        self._layout.reload()

    def _on_sync_failed(self, message: str) -> None:
        self._layout.set_syncing(False)
        self._set_connection_state(CONNECTION_ERROR)
        self._refresh_credentials_state()
        self._show_status(f"Sync fehlgeschlagen: {message}", 8000)

    def _on_sync_auth_failed(self, message: str) -> None:
        # Nur bei einem manuell ausgelösten Sync (F5) oder wenn der Nutzer den
        # Dialog beim letzten automatischen Fehlschlag noch nicht abgelehnt
        # hat, wird der Dialog erneut gezeigt - sonst würde der Auto-Sync-Timer
        # (alle sync_interval_minutes) den Dialog endlos erneut aufpoppen,
        # solange die Zugangsdaten falsch bleiben.
        self._layout.set_syncing(False)
        self._set_connection_state(CONNECTION_ERROR)
        self._refresh_credentials_state()
        if not self._last_sync_user_initiated and self._sync_auth_declined:
            self._show_status(f"Sync fehlgeschlagen: Zugangsdaten prüfen ({message})", 8000)
            return

        QMessageBox.warning(
            self,
            "Anmeldung fehlgeschlagen",
            "Benutzername oder Passwort für die Fritz!Box sind falsch. Bitte Zugangsdaten prüfen.",
        )
        if self._show_credentials_dialog():
            self._sync_auth_declined = False
            self._trigger_sync(user_initiated=True)
        else:
            self._sync_auth_declined = True
            self._show_status("Sync fehlgeschlagen: Zugangsdaten nicht geändert", 8000)

    def _open_credentials_dialog(self) -> None:
        if self._show_credentials_dialog():
            self._sync_auth_declined = False
            self._show_status("Zugangsdaten gespeichert.", 5000)

    def _check_for_updates(self) -> None:
        """Menü → Nach Updates suchen…: einzige Stelle, die eine Anfrage an GitHub auslöst."""
        if self._app_updater is None:
            return
        self.background_tasks.start(
            self._app_updater.check,
            self,
            self._on_update_checked,
            self._on_update_check_failed,
            key="app-update-check",
        )

    def _on_update_checked(self, result: object) -> None:
        if isinstance(result, UpToDate):
            update_dialogs.show_up_to_date(self, result.version)
        elif isinstance(result, RestartPending):
            if update_dialogs.ask_restart_pending(self, result.version):
                self._restart_into_new_version()
        elif isinstance(result, ReleaseAvailable):
            if result.can_self_update:
                if update_dialogs.ask_update_now(self, result):
                    self._install_update(result)
            elif update_dialogs.ask_open_release_page(self, result):
                QDesktopServices.openUrl(QUrl(result.page_url))

    def _install_update(self, release: ReleaseAvailable) -> None:
        """Lädt und installiert das Release als Background task mit Fortschrittsdialog."""
        if self._app_updater is None:
            return
        updater = self._app_updater
        handle = CancelHandle()
        dialog = update_dialogs.make_progress_dialog(self, release.version)
        dialog.canceled.connect(handle.cancel)

        def finish() -> None:
            self._update_install = None
            self._check_update_action.setEnabled(True)
            dialog.canceled.disconnect(handle.cancel)  # close() würde sonst „abbrechen“ melden
            dialog.close()

        def on_success(_result: object) -> None:
            finish()
            if update_dialogs.ask_restart_after_install(self, release.version):
                self._restart_into_new_version()

        def on_error(error: AppError) -> None:
            finish()
            if isinstance(error, UpdateCancelled):
                self._show_status("Update abgebrochen.", 5000)
            else:
                update_dialogs.show_error(self, error.user_message)

        started = self.background_tasks.start(
            lambda control: updater.install(
                release, control.report_progress, lambda: control.is_cancelled
            ),
            self,
            on_success,
            on_error,
            key="app-update-install",
            on_progress=lambda value: dialog.setValue(int(value)),
            cancel=handle,
        )
        if started:
            self._update_install = (handle, dialog)
            # Der Dialog ist nicht modal: währenddessen keine zweite Update-Suche anbieten.
            self._check_update_action.setEnabled(False)
            dialog.show()
        else:
            dialog.deleteLater()

    def _restart_into_new_version(self) -> None:
        """Beendet über den normalen Quit-Pfad und startet danach die neue Datei."""
        if self._app_updater is None:
            return
        self._restart_command = self._app_updater.restart_command()
        self._request_quit()

    def _launch_restart(self) -> None:
        if self._restart_command is None:
            return
        command, self._restart_command = self._restart_command, None
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")  # onefile: frisch entpacken
        try:
            subprocess.Popen(command, env=env, start_new_session=True, close_fds=True)
        except OSError:
            pass  # Neustart ist nur Komfort; der Nutzer kann die App von Hand starten

    def _on_update_check_failed(self, error: AppError) -> None:
        update_dialogs.show_error(self, error.user_message)

    # Sicherung & Import
    def _start_backup(self) -> None:
        if self.background_tasks.is_quitting:
            return
        if self.background_tasks.is_running("app-update-install"):
            self._show_status("Sicherung nicht möglich, solange ein Update installiert wird.", 5000)
            return
        if self.background_tasks.is_running("backup"):
            self._show_status("Es läuft bereits eine Sicherung …", 5000)
            return
        database = backup.database_path(self._connection)
        if database is None:
            self._show_status("Sicherung nicht möglich (keine Datenbankdatei).", 5000)
            return
        path_str, _filter = QFileDialog.getSaveFileName(
            self,
            "Sicherung speichern",
            str(Path.home() / backup.default_backup_name()),
            "SQLite-Datenbank (*.sqlite *.sqlite3);;Alle Dateien (*)",
        )
        if not path_str:
            return
        destination = Path(path_str)
        started = self.background_tasks.start(
            lambda: backup.create_backup(database, destination),
            self,
            self._on_backup_finished,
            lambda exc: self._show_status(str(exc), 8000),
            key="backup",
        )
        if started:
            self._show_status("Sicherung läuft …")

    def _on_backup_finished(self, info: backup.BackupInfo) -> None:
        state = SyncStateRepository(self._connection)
        state.set(backup_panel.LAST_BACKUP_AT, datetime.now().isoformat(timespec="seconds"))
        state.set(backup_panel.LAST_BACKUP_CALLS, str(info.calls))
        state.set(backup_panel.LAST_BACKUP_VOICEMAILS, str(info.voicemails))
        state.set(backup_panel.LAST_BACKUP_CONTACTS, str(info.contacts))
        self._layout.refresh_backup_info()
        self._show_status(
            f"Sicherung gespeichert: {info.calls} Anrufe, {info.voicemails} Nachrichten, "
            f"{info.contacts} Kontakte",
            8000,
        )

    def _start_restore(self) -> None:
        if self.background_tasks.is_quitting:
            return
        # Nicht nur Sync und Sicherung: auch Nachrichten-Aktionen, Markieren als gelesen und
        # der Box-Import schreiben nach ihrem Ende in die Datenbank - und träfen dann schon
        # die wiederhergestellten Daten.
        if not self.background_tasks.is_idle():
            self._show_status(
                "Wiederherstellen nicht möglich, solange noch eine Hintergrundaufgabe läuft.",
                5000,
            )
            return
        path_str, _filter = QFileDialog.getOpenFileName(
            self,
            "Sicherung auswählen",
            str(Path.home()),
            "SQLite-Datenbank (*.sqlite *.sqlite3);;Alle Dateien (*)",
        )
        if not path_str:
            return
        path = Path(path_str)
        try:
            backup.check_backup(path)
        except AppError as exc:
            QMessageBox.warning(self, "Wiederherstellen nicht möglich", exc.user_message)
            return
        answer = QMessageBox.question(
            self,
            "Wiederherstellen",
            "Die aktuellen Anrufe, Nachrichten und Kontakte werden durch den Inhalt der "
            "Sicherung ersetzt. Das lässt sich nicht rückgängig machen. Fortfahren?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            backup.restore_backup(self._connection, path)
        except AppError as exc:
            QMessageBox.warning(self, "Wiederherstellen fehlgeschlagen", exc.user_message)
            return
        self._caller_directory.refresh_names()
        self._layout.reload()
        self._show_status("Sicherung wiederhergestellt.", 8000)
