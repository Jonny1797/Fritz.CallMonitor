"""Kleine Hilfen der Anzeige: Nummern-/Namens-Texte der Anrufliste und gemeinsames
Verhalten der Suchfelder (kein Zugriff auf fritz/ oder Netzwerk)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLineEdit, QWidget

from fritz_callhistory.db.repository import CallRecord, CallWithContact, LocalPhonebookContact
from fritz_callhistory.fritz.call_types import counterparty_number
from fritz_callhistory.gui.live_calls import LiveCall
from fritz_callhistory.sync.normalize import format_number_display


def call_number(call: CallRecord) -> str | None:
    """Die für den Nutzer relevante Nummer: bei ausgehenden Anrufen die
    angerufene, sonst die anrufende - geteilt zwischen der Tabellenanzeige
    (Anrufliste) und den Doppelklick-Handlern der Anrufansichten."""
    return counterparty_number(call.call_type, call.caller_number, call.called_number)


def port_device_display(device: str | None, port: str | None) -> str:
    """ "-1" ist der Box-interne Platzhalter für "kein Gerät" (z.B. abgelehnte
    Anrufe) - defensiv auch hier herausfiltern, falls er je durchrutscht."""
    parts = [value for value in (device, port) if value and value != "-1"]
    return " / ".join(parts) or "-"


def contact_display_label(
    is_anonymous: bool, display_name: str | None, fallback: str = "Unbekannt"
) -> str:
    """Anzeigename eines Anrufers. *fallback* greift, wenn kein Anzeigename bekannt
    ist (in der Anrufliste die Rufnummer statt "Unbekannt", da dort immer eine
    Nummer vorliegt)."""
    if is_anonymous:
        return "Anonym / unterdrückt"
    return display_name or fallback


AllCallsRow = CallWithContact | LiveCall


def all_calls_name(row: AllCallsRow) -> str:
    if isinstance(row, LiveCall):
        identity = row.identity
        return contact_display_label(
            identity.is_anonymous, identity.name, format_number_display(identity.number)
        )
    return contact_display_label(
        row.contact_is_anonymous,
        row.contact_display_name,
        format_number_display(row.contact_primary_number),
    )


def focus_search_if_supported(widget: QWidget) -> None:
    """Fokussiert das Suchfeld von *widget*, falls es eines hat (focus_search());
    Tabs ohne Suche (Anrufbeantworter) tun nichts."""
    focus = getattr(widget, "focus_search", None)
    if focus is not None:
        focus()


def install_debounced_search(
    line_edit: QLineEdit,
    callback: Callable[[], None],
    interval_ms: int = 250,
) -> QTimer:
    """Verzögert callback() um interval_ms nach der letzten Texteingabe in
    line_edit (verhindert einen DB-Query pro Tastenanschlag). Gibt den Timer
    zurück, damit Tests ihn direkt triggern können (timer.timeout.emit())."""
    timer = QTimer(line_edit)
    timer.setSingleShot(True)
    timer.setInterval(interval_ms)
    timer.timeout.connect(callback)
    line_edit.textChanged.connect(lambda _: timer.start())
    return timer


def focus_search_edit(search_edit: QLineEdit) -> None:
    """Fokussiert und markiert den Inhalt eines Suchfelds - gemeinsame focus_search()-
    Implementierung von AllCallsView/PhonebookView."""
    search_edit.setFocus()
    search_edit.selectAll()


def set_search_text_silently(search_edit: QLineEdit, search_timer: QTimer, text: str) -> None:
    """Übernimmt Suchtext von der jeweils anderen Ansicht, ohne textChanged auszulösen -
    sonst würden sich die Ansichten endlos gegenseitig zurückpropagieren (siehe
    CallsTab). Gemeinsame set_search_text()-Implementierung der Anrufansichten. Kein
    sofortiges Reload: solange die Zielansicht nicht sichtbar ist, holt CallsTab das beim
    Umschalten nach, statt bei jedem Tastenanschlag der anderen Ansicht eine ungenutzte
    Query zu feuern."""
    if search_edit.text() == text:
        return
    search_edit.blockSignals(True)
    search_edit.setText(text)
    search_edit.blockSignals(False)
    search_timer.stop()


def default_or_first_number(contact: LocalPhonebookContact) -> str | None:
    """Nummer, die eine "Anrufen"-Aktion ohne weitere Auswahl verwenden soll:
    die als Standard markierte, sonst die erste - dieselbe Priorität wie das
    Kontextmenü der Telefonbuch-Kontakte."""
    numbers = contact.numbers
    if not numbers:
        return None
    default = next((n for n in numbers if n.is_default), None)
    return (default or numbers[0]).number_normalized
