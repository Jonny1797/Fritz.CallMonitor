"""Detailbereich rechts in "Drei Spalten" (.a-detail im Mockup).

Von oben nach unten: der gemeinsame Personenkopf, das Panel zum gewählten Eintrag
("Ausgewählter Anruf" oder die Nachricht mit Player) und der kompakte Verlauf der Person.

API für Listen und spätere Erweiterungen:
- ``show_call(call)`` / ``show_voicemail(message)``: Eintrag wählen, die Person öffnen
- ``show_person(key)``: nur die Person ("c<id>" / "n<Nummer>") ohne gewählten Eintrag
- ``clear()``: leert den Bereich (Hinweistext, keine Person); ``reload()`` aktualisiert
- ``person_key`` (aktuelle Person oder None), ``selected_voicemail`` (Nachricht im Panel)
- Signale: ``call_requested(number)``, ``person_seen``, ``messages_marked_read``,
  ``contact_changed(person_key)``."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from fritz_callhistory.db.repository import (
    CallWithContact,
    VoicemailMessageRecord,
    VoicemailRepository,
)
from fritz_callhistory.fritz import call_types
from fritz_callhistory.gui import theme
from fritz_callhistory.gui.background_tasks import BackgroundTasks
from fritz_callhistory.gui.contact_actions import ContactActions
from fritz_callhistory.gui.contact_editor import ContactEditor
from fritz_callhistory.gui.live_calls import LiveCall, LiveCallState
from fritz_callhistory.gui.models import port_device_display
from fritz_callhistory.gui.person_header import PersonHeader
from fritz_callhistory.gui.person_list import format_duration, format_when, kind_label, kind_of
from fritz_callhistory.gui.thread_items import icon_label, mono_html
from fritz_callhistory.gui.voicemail_panel import VoicemailPanel
from fritz_callhistory.gui.widgets import StatusLabel, section_title
from fritz_callhistory.sync.box_gateway import BoxGateway
from fritz_callhistory.sync.caller_directory import CallerDirectory
from fritz_callhistory.sync.history import (
    HistoryEntry,
    PersonHeader as PersonHeaderData,
    entries,
    mark_person_seen,
    person_header,
    person_key_of,
)
from fritz_callhistory.sync.normalize import format_number_display

EMPTY_TEXT = "Eintrag links auswählen, um Details und den Verlauf der Person zu sehen."
_MARK_READ_KEY = "voicemail-mark-read"
_LIVE_LABELS = {LiveCallState.RINGING: "Klingelt …", LiveCallState.CONNECTED: "Verbunden …"}


def _when(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return value


def _duration_text(call_type: int | None, seconds: int | None) -> str:
    """Dauer nur bei angenommenen, ausgehenden Anrufen und Nachrichten; sonst "—"."""
    return format_duration(seconds if kind_of(call_type) in ("in", "out", "vm") else None)


class CallPanel(QFrame):
    """Panel "Ausgewählter Anruf": Typ-Icon, Anrufart fett, Zeit, Dauer; darunter Gerät,
    Leitung und Nummer."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("panel")
        self.title_label = section_title("Ausgewählter Anruf")
        self.summary_label = QLabel()
        self.summary_label.setTextFormat(Qt.TextFormat.RichText)
        self.meta_label = QLabel()
        self.meta_label.setTextFormat(Qt.TextFormat.RichText)
        theme.set_role(self.meta_label, "small")
        self._icon_slot = QHBoxLayout()
        self._icon_slot.setSpacing(10)
        self._icon_slot.setContentsMargins(0, 0, 0, 0)
        self._icon: QLabel | None = None
        self._icon_slot.addWidget(self.summary_label, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(self.title_label)
        layout.addLayout(self._icon_slot)
        layout.addWidget(self.meta_label)

    def set_call(self, call: CallWithContact | LiveCall) -> None:
        if isinstance(call, LiveCall):
            if call.state is LiveCallState.ENDED:
                kind, label = kind_of(call.ended_call_type), call_types.label(call.ended_call_type)
            else:
                kind, label = "in", _LIVE_LABELS[call.state]
            number = call.caller_number
            duration = None
        else:
            kind, label = kind_of(call.call_type), kind_label(call.call_type)
            number = call_types.counterparty_number(
                call.call_type, call.caller_number, call.called_number
            )
            duration = call.duration_seconds
        if self._icon is not None:
            self._icon_slot.removeWidget(self._icon)
            self._icon.hide()
            self._icon.setParent(None)
            self._icon.deleteLater()
        self._icon = icon_label(kind)
        self._icon_slot.insertWidget(0, self._icon)
        summary = f"<b>{escape(label)}</b> · {escape(_when(call.call_date))}"
        if not isinstance(call, LiveCall):
            summary += f" · Dauer {mono_html(_duration_text(call.call_type, duration))}"
        self.summary_label.setText(summary)
        device = port_device_display(call.device, None)
        parts = [escape(device)] if device != "-" else []
        if call.port:
            parts.append(f"Leitung {escape(str(call.port))}")
        if number:
            parts.append(mono_html(format_number_display(number)))
        self.meta_label.setText(" · ".join(parts))
        self.meta_label.setVisible(bool(parts))


class HistoryRow(QWidget):
    """Eine Zeile des kompakten Verlaufs: Icon, Anrufart (bei Nachrichten "anhören"), Zeit."""

    listen_clicked = Signal(object)

    def __init__(self, entry: HistoryEntry, last: bool) -> None:
        super().__init__()
        self.entry = entry
        self.setObjectName("historyRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("unseen", entry.unseen)
        self.setProperty("last", last)
        self.type_label = QLabel(kind_label(entry.call_type))
        self.when_label = QLabel(
            f"{format_when(entry.date)} · {_duration_text(entry.call_type, entry.duration_seconds)}"
        )
        self.when_label.setFont(theme.mono_font(12))
        if entry.unseen:
            # Fett per Schrift (nicht per Stylesheet), damit die Zeile gleich beim Aufbau
            # die richtige Breite bekommt.
            bold = self.type_label.font()
            bold.setBold(True)
            self.type_label.setFont(bold)
        self.listen_button: QPushButton | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(10)
        layout.addWidget(icon_label(kind_of(entry.call_type)))
        layout.addWidget(self.type_label)
        if entry.voicemail is not None:
            self.listen_button = QPushButton("anhören")
            self.listen_button.setProperty("variant", "ghost")
            self.listen_button.setProperty("size", "small")
            self._apply_icons()
            theme.signals.changed.connect(self._apply_icons)
            message = entry.voicemail
            self.listen_button.clicked.connect(lambda: self.listen_clicked.emit(message))
            layout.addWidget(self.listen_button)
        layout.addStretch()
        layout.addWidget(self.when_label)

    def _apply_icons(self) -> None:
        if self.listen_button is not None:
            self.listen_button.setIcon(theme.icon("play", "fg", 12))


class DetailPane(QWidget):
    call_requested = Signal(str)
    # Die Person wurde geöffnet und als gesehen markiert (Zähler in der Liste aktualisieren).
    person_seen = Signal()
    # Nachrichten wurden gelesen, abgespielt oder gelöscht (Anrufbeantworter-Liste neu laden).
    messages_marked_read = Signal()
    # Ein Telefonbuch-Kontakt wurde angelegt, geändert oder gelöscht.
    contact_changed = Signal(str)

    def __init__(
        self,
        connection: sqlite3.Connection,
        background_tasks: BackgroundTasks,
        gateway: BoxGateway,
    ) -> None:
        super().__init__()
        self._conn = connection
        self._directory = CallerDirectory.for_connection(connection)
        self._background_tasks = background_tasks
        self._gateway = gateway
        self._voicemail_repo = VoicemailRepository(connection)
        self._contact_actions = ContactActions(connection, self)
        self._person_key: str | None = None
        self._header_data: PersonHeaderData | None = None
        # Gewählter Eintrag: ("call", CallWithContact | LiveCall) oder ("vm", Nachricht)
        self._selected: tuple[str, object] | None = None

        self.empty_label = QLabel(EMPTY_TEXT)
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme.set_role(self.empty_label, "muted")
        self.empty_label.setContentsMargins(18, 32, 18, 32)

        self.header = PersonHeader()
        self.header.call_requested.connect(self.call_requested)
        self.header.edit_requested.connect(self._on_edit_clicked)
        self.header.delete_requested.connect(self._on_delete_contact_clicked)
        self.header.save_requested.connect(self._on_save_contact_clicked)
        # Kurznamen für Tests und Aufrufer
        self._title = self.header.title_label
        self._notes = self.header.notes_label
        self.edit_button = self.header.edit_button
        self.delete_contact_button = self.header.delete_contact_button
        self.save_contact_button = self.header.save_contact_button

        self.call_panel = CallPanel()
        self.voicemail_panel = VoicemailPanel(connection, background_tasks, gateway)
        self.voicemail_panel.read_changed.connect(self._on_voicemail_read)
        self.voicemail_panel.deleted.connect(self._on_voicemail_deleted)
        self.history_title = section_title("")
        self.history_frame = QFrame()
        self.history_frame.setObjectName("historyFrame")
        self._history_layout = QVBoxLayout(self.history_frame)
        self._history_layout.setContentsMargins(0, 0, 0, 0)
        self._history_layout.setSpacing(0)
        self.history_rows: list[HistoryRow] = []
        self.status_label = StatusLabel()

        history_box = QVBoxLayout()
        history_box.setSpacing(8)
        history_box.addWidget(self.history_title)
        history_box.addWidget(self.history_frame)
        self._history_box = QWidget()
        self._history_box.setLayout(history_box)
        history_box.setContentsMargins(0, 0, 0, 0)

        body = QWidget()
        body.setObjectName("detailBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 18, 18, 18)
        body_layout.setSpacing(18)
        body_layout.addWidget(self.empty_label)
        body_layout.addWidget(self.voicemail_panel)
        body_layout.addWidget(self.call_panel)
        body_layout.addWidget(self._history_box)
        body_layout.addWidget(self.status_label)
        body_layout.addStretch()
        scroll = QScrollArea()
        scroll.setObjectName("detailScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(body)

        view = QWidget()
        view_layout = QVBoxLayout(view)
        view_layout.setContentsMargins(0, 0, 0, 0)
        view_layout.setSpacing(0)
        view_layout.addWidget(self.header)
        view_layout.addWidget(scroll, 1)

        # Zweite Seite: Formular zum Anlegen/Bearbeiten eines Kontakts
        self.contact_editor = ContactEditor(connection)
        self.contact_editor.saved.connect(self._on_contact_saved)
        self.contact_editor.deleted.connect(self._on_contact_deleted)
        self.contact_editor.cancelled.connect(self.clear)
        self._pages = QStackedLayout(self)
        self._pages.setContentsMargins(0, 0, 0, 0)
        self._pages.addWidget(view)
        self._pages.addWidget(self.contact_editor)
        self.clear()

    @property
    def person_key(self) -> str | None:
        return self._person_key

    @property
    def selected_voicemail(self) -> VoicemailMessageRecord | None:
        if self._selected is not None and self._selected[0] == "vm":
            return self._selected[1]  # type: ignore[return-value]
        return None

    @property
    def _call_buttons(self) -> list[QPushButton]:
        return self.header.call_buttons

    # Öffentliche API
    def clear(self) -> None:
        """Leert den Bereich: keine Person, kein Eintrag, nur der Hinweistext."""
        self._pages.setCurrentIndex(0)
        self._person_key = None
        self._header_data = None
        self._selected = None
        self.voicemail_panel.set_message(None)
        self.header.clear()
        self._set_history([])
        self.status_label.setText("")
        self._update_visibility()

    @property
    def editing_contact(self) -> bool:
        return self._pages.currentIndex() == 1

    def edit_contact(self, contact_id: int | None, prefill_number: str | None = None) -> None:
        """Zeigt das Kontaktformular: ``None`` = neuer Kontakt (optional mit Nummer)."""
        self.voicemail_panel.stop()
        if self.contact_editor.edit(contact_id, prefill_number):
            self._pages.setCurrentIndex(1)
        else:
            self.clear()

    def show_person(self, person_key: str) -> None:
        self._pages.setCurrentIndex(0)
        self._selected = None
        self._open(person_key)

    def show_call(self, call: CallWithContact | LiveCall) -> None:
        self._pages.setCurrentIndex(0)
        if isinstance(call, LiveCall):
            number = call.caller_number
        else:
            number = call_types.counterparty_number(
                call.call_type, call.caller_number, call.called_number
            )
        self._selected = ("call", call)
        self._open(person_key_of(self._directory.identify(number)))

    def show_voicemail(self, message: VoicemailMessageRecord) -> None:
        self._pages.setCurrentIndex(0)
        self._selected = ("vm", message)
        self._open(person_key_of(self._directory.identify(message.caller_number)))

    def reload(self) -> None:
        if self.editing_contact or self._person_key is None:
            return
        header = person_header(self._conn, self._person_key)
        self._header_data = header
        self.header.set_person(header)
        history = entries(self._conn, self._person_key)
        self._set_history(history, header.label)
        self._refresh_selection(history)
        self._update_visibility()

    # Intern
    def _open(self, person_key: str) -> None:
        self._person_key = person_key
        self.status_label.setText("")
        self.reload()
        # Erst nach dem Aufbau markieren: der Verlauf zeigt so noch, was neu war.
        self._mark_person_seen(person_key)

    def _refresh_selection(self, history: list[HistoryEntry]) -> None:
        """Panels aus dem gewählten Eintrag füllen; Nachrichten frisch aus dem Verlauf."""
        selected = self._selected
        if selected is not None and selected[0] == "vm":
            wanted = selected[1].id  # type: ignore[attr-defined]
            fresh = next(
                (e.voicemail for e in history if e.voicemail and e.voicemail.id == wanted), None
            )
            self._selected = ("vm", fresh) if fresh is not None else None
        selected = self._selected
        if selected is None:
            self.voicemail_panel.set_message(None)
        elif selected[0] == "vm":
            self.voicemail_panel.set_message(selected[1])  # type: ignore[arg-type]
        else:
            self.voicemail_panel.set_message(None)
            self.call_panel.set_call(selected[1])  # type: ignore[arg-type]

    def _set_history(self, history: list[HistoryEntry], name: str = "") -> None:
        for row in self.history_rows:
            self._history_layout.removeWidget(row)
            row.hide()
            row.setParent(None)
            row.deleteLater()
        self.history_rows = []
        self.history_title.setText(f"Verlauf mit {name} ({len(history)})")
        newest_first = list(reversed(history))
        for index, entry in enumerate(newest_first):
            row = HistoryRow(entry, last=index == len(newest_first) - 1)
            row.listen_clicked.connect(self._on_listen_clicked)
            self._history_layout.addWidget(row)
            self.history_rows.append(row)
        self.history_frame.setVisible(bool(history) and self._person_key is not None)

    def _update_visibility(self) -> None:
        has_person = self._person_key is not None
        selected = self._selected[0] if self._selected else None
        self.empty_label.setVisible(not has_person)
        self.header.setVisible(has_person)
        self._history_box.setVisible(has_person)
        self.call_panel.setVisible(has_person and selected == "call")
        self.voicemail_panel.setVisible(has_person and selected == "vm")
        self.history_frame.setVisible(has_person and bool(self.history_rows))

    def _on_listen_clicked(self, message: VoicemailMessageRecord) -> None:
        self._selected = ("vm", message)
        self.voicemail_panel.set_message(message)
        self._update_visibility()
        self.voicemail_panel.play()

    def _on_voicemail_read(self) -> None:
        self.reload()
        self.messages_marked_read.emit()

    def _on_voicemail_deleted(self, _message: VoicemailMessageRecord) -> None:
        self._selected = None
        self.reload()
        self.messages_marked_read.emit()

    def _mark_person_seen(self, person_key: str) -> None:
        """Öffnen einer Person: "gesehen bis" jetzt; neue Nachrichten auch auf der Box gelesen."""
        mark_person_seen(self._conn, person_key)
        new_messages = [
            e.voicemail
            for e in entries(self._conn, person_key)
            if e.voicemail is not None and e.voicemail.is_new
        ]
        if new_messages and self._gateway.has_credentials:
            self._background_tasks.start(
                lambda: [self._gateway.voicemail_mark_read(m) for m in new_messages],
                self,
                lambda _result: self._on_marked_read(new_messages),
                lambda error: self.status_label.setText(f"Markieren fehlgeschlagen: {error}"),
                key=_MARK_READ_KEY,
            )
        self.person_seen.emit()

    def _on_marked_read(self, messages: list[VoicemailMessageRecord]) -> None:
        for message in messages:
            self._voicemail_repo.mark_read_locally(message.id)
        self.person_seen.emit()
        self.messages_marked_read.emit()

    # Telefonbuch-Kontakte: jeder Schreibzugriff läuft über ContactActions
    def _finish_contact_change(self, person_key: str) -> None:
        if not person_key:
            self.clear()
        else:
            self._person_key = person_key
            self.reload()
        self.contact_changed.emit(person_key)

    def _on_edit_clicked(self) -> None:
        key = self._contact_actions.edit(self._person_key)
        if key is not None:
            self._finish_contact_change(key)

    def _on_save_contact_clicked(self) -> None:
        if self._header_data is None or not self._header_data.numbers:
            return
        key = self._contact_actions.save_unknown(self._header_data.numbers[0][0])
        if key is not None:
            self._finish_contact_change(key)

    def _on_delete_contact_clicked(self) -> None:
        key = self._contact_actions.delete(self._person_key)
        if key is not None:
            self._finish_contact_change(key)

    def _on_contact_saved(self, contact_id: int) -> None:
        self.contact_changed.emit(f"c{contact_id}")

    def _on_contact_deleted(self, person_key: str) -> None:
        self.clear()
        self.contact_changed.emit(person_key)
