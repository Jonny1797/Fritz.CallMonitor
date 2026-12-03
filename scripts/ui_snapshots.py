"""Rendert die beiden Anordnungen mit festen Beispieldaten (wie im UI-Mockup) als PNG.

Aufruf:  uv run python scripts/ui_snapshots.py <ausgabeordner> [breite] [höhe]

Dient dem Bildvergleich mit prototypes/ui-mockup.prototype.html; läuft headless.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from fritz_callhistory.config import Config  # noqa: E402
from fritz_callhistory.db.repository import (  # noqa: E402
    CallRepository,
    ContactRepository,
    LocalPhonebookRepository,
    SyncStateRepository,
    VoicemailRepository,
)
from fritz_callhistory.db.schema import migrate  # noqa: E402
from fritz_callhistory.sync.caller_directory import CallerDirectory  # noqa: E402

NOW = datetime.now().replace(second=0, microsecond=0)

# (Name, [(Nummer, Typ, Standard)], Notiz)
CONTACTS = [
    (
        "Anna Becker",
        [("+491712345678", "mobile", True), ("+49304412093", "home", False)],
        "Schwester",
    ),
    ("Praxis Dr. Yilmaz", [("+49308829110", "work", True)], None),
    ("Mama", [("+496221334455", "home", True), ("+4915222334455", "mobile", False)], None),
    ("Thomas Krüger", [("+491609876543", "mobile", True)], None),
    ("Autowerkstatt Brandt", [("+49307781234", "work", True)], None),
    ("Hausverwaltung Stern", [("+49305550120", "work", True)], None),
    ("Lena Hoffmann", [("+491764455667", "mobile", True)], None),
]

# (Minuten vor jetzt, Nummer, Typ, Dauer s, Gerät)
CALLS = [
    (10, "+491712345678", 2, 0, "Mobilteil Wohnzimmer"),
    (48, "+498912345678", 2, 0, None),
    (91, "+49308829110", 1, 184, "Telefon Büro"),
    (176, "+496221334455", 3, 1260, "Mobilteil Wohnzimmer"),
    (236, "anonymous", 2, 0, None),
    (297, "+498001234567", 10, 0, None),
    (20 * 60 + 56, "+491609876543", 3, 312, "Mobilteil Wohnzimmer"),
    (21 * 60 + 56, "+491609876543", 1, 95, "Mobilteil Wohnzimmer"),
    (24 * 60 - 2 * 60 + 58, "+49307781234", 2, 0, None),
    (24 * 60 + 2 * 60 - 4, "+491712345678", 1, 2210, "Mobilteil Wohnzimmer"),
    (24 * 60 + 6 * 60, "+49305550120", 3, 240, "Telefon Büro"),
    (24 * 60 + 20 * 60, "+4915222334455", 1, 610, "Mobilteil Wohnzimmer"),
    (2 * 24 * 60, "+491764455667", 2, 0, None),
    (5 * 24 * 60, "+491712345678", 1, 540, "Telefon Büro"),
    (5 * 24 * 60 + 300, "+491712345678", 3, 32, "Mobilteil Wohnzimmer"),
    (10 * 24 * 60 + 1200, "+491712345678", 1, 1440, "Mobilteil Wohnzimmer"),
]

# (Minuten vor jetzt, Nummer, Dauer s, neu)
VOICEMAILS = [(12, "+491712345678", 38, True), (24 * 60 + 60, "+49307781234", 52, True)]


def seed(conn: sqlite3.Connection) -> None:
    phonebook = LocalPhonebookRepository(conn)
    for name, numbers, notes in CONTACTS:
        phonebook.create(
            display_name=name,
            notes=notes,
            numbers=[(n, n, t, d) for n, t, d in numbers],
        )
    contacts = ContactRepository(conn)
    calls = CallRepository(conn)
    for minutes, number, call_type, duration, device in CALLS:
        anonymous = number == "anonymous"
        calls.insert(
            contact_id=contacts.upsert(number, is_anonymous=anonymous),
            call_type=call_type,
            caller_number=None if anonymous else number,
            called_number=None,
            port=None,
            device=device,
            call_date=(NOW - timedelta(minutes=minutes)).isoformat(),
            duration_seconds=duration,
            raw_name=None,
        )
    voicemails = VoicemailRepository(conn)
    for i, (minutes, number, duration, new) in enumerate(VOICEMAILS):
        voicemails.insert_or_update(
            tam_index=0,
            box_path=f"/vm/{i}",
            caller_number=number,
            called_number=None,
            message_date=(NOW - timedelta(minutes=minutes)).isoformat(),
            duration_seconds=duration,
            raw_name=None,
            is_new=new,
        )
    # Alles älter als 6 Stunden gilt als gesehen.
    SyncStateRepository(conn).set(
        "missed_calls_last_seen_at", (NOW - timedelta(hours=6)).isoformat()
    )
    CallerDirectory.for_connection(conn).refresh_names()


def snapshot(out: Path, layout: str, size: tuple[int, int], suffix: str = "") -> None:
    from fritz_callhistory.gui.main_window import MainWindow
    from tests.fakes import FakeGateway

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    seed(conn)
    config = Config(layout=layout)
    window = MainWindow(conn, config, FakeGateway(config, has_credentials=True))
    window._tray_icon.hide()
    window.resize(*size)
    window.show()
    QApplication.processEvents()
    anna = conn.execute(
        "SELECT id FROM phonebook_contacts WHERE display_name = 'Anna Becker'"
    ).fetchone()
    if layout == "classic":
        # Wie im Mockup: in der Anrufliste die oberste Zeile (Anna Becker) gewählt.
        window._layout._calls_tab.all_calls_view._list.setCurrentRow(0)
    else:
        window._layout.show_person(f"c{anna[0]}")
    if "--switch" in sys.argv:
        # Live-Wechsel prüfen: Fenster stand im Gegenteil des Ziels und wird jetzt umgeschaltet.
        target = "dark" if "--dark" in sys.argv else "light"
        window._apply_settings_change(Config(layout=layout, appearance=target))
    # Hintergrund-Sync (FakeGateway) auslaufen lassen, dann zeichnen.
    deadline = datetime.now() + timedelta(seconds=1)
    while datetime.now() < deadline:
        QApplication.processEvents()
    window.grab().save(str(out / f"app_{layout}{suffix}.png"))
    if layout == "classic":
        # Gruppierte Anrufliste (Ticket #57): Person Anna Becker gewählt.
        calls_tab = window._layout._calls_tab
        calls_tab._filter_bar.group_check.setChecked(True)
        calls_tab.show_person(f"c{anna[0]}")
        QApplication.processEvents()
        window.grab().save(str(out / f"app_classic_grouped{suffix}.png"))
        calls_tab._filter_bar.group_check.setChecked(False)
        for index, name in ((1, "vm"), (2, "contacts"), (3, "backup")):
            window._layout.show_section(index)
            if name == "contacts":
                # Kontakt wählen: der Detailbereich zeigt das Formular.
                window._layout._phonebook_tab.contact_list.setCurrentRow(0)
            if name == "vm":
                # Nachricht wählen: der Detailbereich zeigt Player und Verlauf.
                window._layout._voicemail_view._list.setCurrentRow(0)
            QApplication.processEvents()
            window.grab().save(str(out / f"app_{layout}_{name}{suffix}.png"))
    window.close()


def dialog_snapshots(out: Path, suffix: str = "") -> None:
    """Popup, laufender Anruf (Karte) und Dialoge einzeln rendern (Ticket #62)."""
    from PySide6.QtWidgets import QMessageBox

    from fritz_callhistory.gui.background_tasks import BackgroundTasks
    from fritz_callhistory.gui.contact_edit_dialog import ContactEditDialog
    from fritz_callhistory.gui.credentials_dialog import CredentialsDialog
    from fritz_callhistory.gui.incoming_call_popup import IncomingCallPopup
    from fritz_callhistory.gui.phonebook_picker_dialog import PhonebookPickerDialog
    from fritz_callhistory.gui.running_call import RunningCallDisplay
    from fritz_callhistory.gui.settings_dialog import SettingsDialog
    from tests.fakes import FakeGateway

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    seed(conn)
    config = Config()

    def save(widget, name: str) -> None:
        widget.show()
        QApplication.processEvents()
        widget.grab().save(str(out / f"dialog_{name}{suffix}.png"))
        widget.close()

    save(
        IncomingCallPopup("0", "Anna Becker", "+49 171 2345678", "Schwester", 1),
        "popup",
    )
    card = RunningCallDisplay(conn, floating=True)
    card.ring("1", "+491712345678")
    card.connected("1")
    save(card, "running_call_card")
    save(SettingsDialog(config), "settings")
    save(CredentialsDialog(config, BackgroundTasks(), FakeGateway(config)), "credentials")
    save(ContactEditDialog(), "contact_edit")
    picker = PhonebookPickerDialog()
    picker.set_phonebooks([(0, "Telefonbuch"), (1, "Geschäftlich")])
    save(picker, "phonebook_picker")
    box = QMessageBox(
        QMessageBox.Icon.Question,
        "Nachricht löschen?",
        "Diese Nachricht wirklich löschen?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    save(box, "message_box")


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    numbers = [int(a) for a in sys.argv[2:] if a.isdigit()]
    size = (numbers[0], numbers[1]) if len(numbers) > 1 else (1400, 900)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if "--plain" not in sys.argv:
        from fritz_callhistory.gui.theme import apply_theme

        # Mit --switch startet die App im Gegenteil und wird erst im Fenster live umgeschaltet.
        apply_theme(app, dark=("--dark" in sys.argv) != ("--switch" in sys.argv))
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    suffix = "_dark" if "--dark" in sys.argv else ""
    for layout in ("classic", "people"):
        snapshot(out, layout, size, suffix)
    dialog_snapshots(out, suffix)
    app.quit()


if __name__ == "__main__":
    main()
