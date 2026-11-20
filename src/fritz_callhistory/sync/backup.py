"""Sicherung und Wiederherstellung der lokalen Datenbank (ohne Qt).

Die Sicherung nutzt die Online-Backup-API von SQLite und öffnet eine eigene Verbindung
(sie läuft als Hintergrundaufgabe); die Wiederherstellung kopiert eine geprüfte
Sicherung in die laufende Datenbank und führt danach die Migrationen aus."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from fritz_callhistory.db.connection import connect
from fritz_callhistory.db.schema import latest_version, migrate
from fritz_callhistory.errors import AppError

# Tabellen, die jede Sicherung dieser App seit der ersten Version hat.
_REQUIRED_TABLES = {"contacts", "calls", "sync_state"}


class BackupError(AppError):
    """Sicherung oder Wiederherstellung nicht möglich (deutsche Nutzermeldung)."""


@dataclass(frozen=True)
class BackupInfo:
    calls: int
    voicemails: int
    contacts: int


def default_backup_name(today: date | None = None) -> str:
    return f"anrufverlauf-{(today or date.today()).isoformat()}.sqlite"


def database_path(connection: sqlite3.Connection) -> Path | None:
    """Dateipfad der Hauptdatenbank der Verbindung; None bei einer In-Memory-Datenbank."""
    for _seq, name, file in connection.execute("PRAGMA database_list").fetchall():
        if name == "main":
            return Path(file) if file else None
    return None


def _count(connection: sqlite3.Connection, table: str) -> int:
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    if not exists:
        return 0
    return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def count_contents(connection: sqlite3.Connection) -> BackupInfo:
    """Anzahl Einträge (Anrufe, Nachrichten) und Telefonbuch-Kontakte."""
    return BackupInfo(
        calls=_count(connection, "calls"),
        voicemails=_count(connection, "voicemail_messages"),
        contacts=_count(connection, "phonebook_contacts"),
    )


def create_backup(database: Path, destination: Path) -> BackupInfo:
    """Speichert eine vollständige Kopie der Datenbank `database` in `destination`.

    Öffnet eine eigene Verbindung, darf daher in einem Hintergrund-Thread laufen."""
    destination = Path(destination)
    try:
        if destination.resolve() == Path(database).resolve():
            raise BackupError("Die Sicherung darf nicht die laufende Datenbank überschreiben.")
        source = connect(database)
        try:
            tmp = destination.with_name(destination.name + ".tmp")
            tmp.unlink(missing_ok=True)
            target = sqlite3.connect(tmp)
            try:
                source.backup(target)
                # Als einzelne Datei ablegen (kein -wal daneben).
                target.execute("PRAGMA journal_mode = DELETE")
            finally:
                target.close()
            tmp.replace(destination)
            return count_contents(source)
        finally:
            source.close()
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(f"Sicherung fehlgeschlagen: {exc}") from exc


def check_backup(path: Path) -> int:
    """Prüft eine Sicherungsdatei und gibt deren Schema-Version zurück.

    Sie muss eine SQLite-Datenbank mit den Tabellen dieser App sein und darf nicht von
    einer neueren Version stammen."""
    try:
        conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(f"Die Datei kann nicht geöffnet werden: {exc}") from exc
    try:
        try:
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        except sqlite3.DatabaseError as exc:
            raise BackupError("Die Datei ist keine SQLite-Datenbank.") from exc
    finally:
        conn.close()
    if not _REQUIRED_TABLES <= tables:
        raise BackupError("Die Datei ist keine Sicherung dieser App (Tabellen fehlen).")
    if version > latest_version():
        raise BackupError(
            "Die Sicherung stammt von einer neueren Version der App. "
            "Bitte zuerst die App aktualisieren."
        )
    return version


def restore_backup(connection: sqlite3.Connection, path: Path) -> None:
    """Ersetzt den Inhalt der laufenden Datenbank durch die Sicherung und migriert sie.

    Prüft die Datei zuerst (`check_backup`); bei einem Fehler bleibt die Datenbank unverändert."""
    check_backup(path)
    connection.commit()
    source = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        source.backup(connection)
    except sqlite3.Error as exc:
        raise BackupError(f"Wiederherstellung fehlgeschlagen: {exc}") from exc
    finally:
        source.close()
    migrate(connection)
