import sqlite3

from fritz_callhistory.db import schema


def test_upgrading_a_version_7_database_only_adds_person_seen(tmp_path, monkeypatch):
    conn = sqlite3.connect(tmp_path / "old.sqlite")
    conn.row_factory = sqlite3.Row
    real = schema._migrations
    monkeypatch.setattr(schema, "_migrations", lambda: [m for m in real() if m[0] <= 7])
    schema.migrate(conn)
    before = {r["name"]: r["sql"] for r in conn.execute("SELECT name, sql FROM sqlite_master")}
    assert "person_seen" not in before
    conn.execute("INSERT INTO sync_state (key, value) VALUES ('missed_calls_last_seen_at', 'x')")

    monkeypatch.setattr(schema, "_migrations", real)
    schema.migrate(conn)

    after = {r["name"]: r["sql"] for r in conn.execute("SELECT name, sql FROM sqlite_master")}
    assert set(after) - set(before) == {"person_seen", "sqlite_autoindex_person_seen_1"}
    assert all(after[name] == sql for name, sql in before.items())  # nichts geändert
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
    assert conn.execute("SELECT value FROM sync_state").fetchone()[0] == "x"
