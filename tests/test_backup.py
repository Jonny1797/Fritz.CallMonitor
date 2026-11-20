import sqlite3

import pytest

from fritz_callhistory.db.connection import connect
from fritz_callhistory.db.repository import (
    CallRepository,
    ContactRepository,
    VoicemailRepository,
)
from fritz_callhistory.sync.backup import (
    BackupError,
    BackupInfo,
    check_backup,
    create_backup,
    database_path,
    default_backup_name,
    restore_backup,
)
from fritz_callhistory.sync.telefonbuch import ContactDraft, NumberDraft, Telefonbuch
from datetime import date


def _fill(conn):
    contact_id = ContactRepository(conn).upsert("+491711111111")
    CallRepository(conn).insert(
        contact_id=contact_id,
        call_type=1,
        caller_number="+491711111111",
        called_number=None,
        port=None,
        device="Telefon",
        call_date="2026-06-01T10:00:00",
        duration_seconds=60,
        raw_name=None,
    )
    VoicemailRepository(conn).insert_or_update(
        tam_index=0,
        box_path="/p",
        caller_number="+491711111111",
        called_number=None,
        message_date="2026-06-01T11:00:00",
        duration_seconds=4,
        raw_name=None,
        is_new=True,
    )
    Telefonbuch(conn).create(
        ContactDraft("Anna", "Notiz", [NumberDraft("+491711111111", "mobile", True)])
    )


def _counts(conn):
    return tuple(
        conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("calls", "voicemail_messages", "phonebook_contacts")
    )


def test_default_backup_name():
    assert default_backup_name(date(2026, 11, 17)) == "anrufverlauf-2026-11-17.sqlite"


def test_backup_restore_round_trip(tmp_path):
    live = tmp_path / "live.sqlite3"
    conn = connect(live)
    _fill(conn)
    target = tmp_path / "backup.sqlite"

    info = create_backup(live, target)

    assert info == BackupInfo(calls=1, voicemails=1, contacts=1)
    other = connect(tmp_path / "other.sqlite3")
    assert _counts(other) == (0, 0, 0)
    restore_backup(other, target)
    assert _counts(other) == (1, 1, 1)
    row = other.execute("SELECT display_name FROM phonebook_contacts").fetchone()
    assert row[0] == "Anna"


def test_restore_replaces_existing_data(tmp_path):
    live = tmp_path / "live.sqlite3"
    conn = connect(live)
    _fill(conn)
    target = tmp_path / "backup.sqlite"
    create_backup(live, target)
    Telefonbuch(conn).create(ContactDraft("Bob", None, [NumberDraft("+49301234567", "home")]))

    restore_backup(conn, target)

    assert _counts(conn) == (1, 1, 1)


def test_restore_refuses_non_sqlite_file(tmp_path):
    bad = tmp_path / "x.sqlite"
    bad.write_bytes(b"this is not a database" * 100)
    conn = connect(tmp_path / "live.sqlite3")
    with pytest.raises(BackupError, match="keine SQLite"):
        restore_backup(conn, bad)


def test_restore_refuses_sqlite_without_app_tables(tmp_path):
    other = tmp_path / "other.sqlite"
    c = sqlite3.connect(other)
    c.execute("CREATE TABLE foo (a)")
    c.commit()
    c.close()
    conn = connect(tmp_path / "live.sqlite3")
    with pytest.raises(BackupError, match="keine Sicherung"):
        restore_backup(conn, other)


def test_restore_refuses_missing_file(tmp_path):
    conn = connect(tmp_path / "live.sqlite3")
    with pytest.raises(BackupError):
        restore_backup(conn, tmp_path / "gibt-es-nicht.sqlite")


def test_restore_refuses_newer_schema_and_keeps_data(tmp_path):
    live = tmp_path / "live.sqlite3"
    conn = connect(live)
    _fill(conn)
    newer = tmp_path / "newer.sqlite"
    create_backup(live, newer)
    c = sqlite3.connect(newer)
    c.execute("PRAGMA user_version = 999")
    c.commit()
    c.close()

    with pytest.raises(BackupError, match="neueren Version"):
        restore_backup(conn, newer)
    assert _counts(conn) == (1, 1, 1)


def test_restore_migrates_older_schema(tmp_path):
    live = tmp_path / "live.sqlite3"
    conn = connect(live)
    _fill(conn)
    old = tmp_path / "old.sqlite"
    create_backup(live, old)
    c = sqlite3.connect(old)
    c.execute("DROP TABLE person_seen")
    c.execute("PRAGMA user_version = 7")
    c.commit()
    c.close()
    assert check_backup(old) == 7

    restore_backup(conn, old)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
    assert conn.execute("SELECT COUNT(*) FROM person_seen").fetchone()[0] == 0
    assert _counts(conn) == (1, 1, 1)


def test_database_path(tmp_path, connection):
    path = tmp_path / "live.sqlite3"
    conn = connect(path)
    assert database_path(conn) == path
    assert database_path(connection) is None


def test_backup_to_unwritable_destination_fails(tmp_path):
    live = tmp_path / "live.sqlite3"
    connect(live).close()
    with pytest.raises(BackupError, match="Sicherung fehlgeschlagen"):
        create_backup(live, tmp_path / "missing-dir" / "b.sqlite")
