"""Schedule snapshots preserve v10 history and use the verified migration path."""

import sqlite3

import pytest
import test_migration_v10

from backend.app import database

isolated_env = test_migration_v10.isolated_env

COLUMNS = {
    "prev_repetitions": "INTEGER",
    "prev_interval_days": "INTEGER",
    "prev_ease_factor": "REAL",
    "new_repetitions": "INTEGER",
    "new_interval_days": "INTEGER",
    "new_ease_factor": "REAL",
}


def _snapshot():
    with database.db_session() as conn:
        return (
            conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0],
            [tuple(row) for row in conn.execute("PRAGMA table_info(review_log)")],
            [tuple(row) for row in conn.execute("SELECT * FROM review_log ORDER BY event_id")],
        )


@pytest.fixture
def v10(isolated_env):
    path, _ = isolated_env
    test_migration_v10._build_sample_db(path, 10)
    with database.db_session() as conn:
        conn.executemany(
            """INSERT INTO review_log (event_id, user_id, subject_id, question_id,
                   result, mode, format, local_date, source)
               VALUES (?, 'user-0', 1, 1, ?, 'daily', 'quiz', '2026-12-01', ?)""",
            [("a", "correct", "live"), ("b", "wrong", "backfill")],
        )
    return _snapshot()


def test_fresh_database(isolated_env):
    database.init_db()
    version, columns, _ = _snapshot()
    assert version == max(ver for ver, _, _ in database.MIGRATIONS)
    assert {c[1]: c[2] for c in columns if c[1] in COLUMNS and not c[3]} == COLUMNS


def test_upgrade_preserves_rows_and_repeated_runs_are_noops(v10, isolated_env, monkeypatch):
    database.init_db()
    upgraded = _snapshot()
    assert upgraded[0] == max(ver for ver, _, _ in database.MIGRATIONS)
    assert upgraded[2] == [row + (None,) * 6 for row in v10[2]]
    backup, = isolated_env[1].glob("moodlearn_backup_v10_*.db")
    with sqlite3.connect(backup) as conn:
        assert conn.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        assert conn.execute("SELECT * FROM review_log ORDER BY event_id").fetchall() == v10[2]
    monkeypatch.setattr(database, "backup_database", lambda *_: pytest.fail("extra backup"))
    database.init_db()
    migrate = next(fn for ver, _, fn in database.MIGRATIONS if ver == 11)
    with database.db_session() as conn:
        migrate(conn)
    assert _snapshot() == upgraded


def test_failure_during_alter_rolls_back(v10, monkeypatch):
    original = database.get_connection
    changes = []

    def authorize(action, *args):
        if action == sqlite3.SQLITE_ALTER_TABLE:
            changes.append(action)
            if len(changes) == 3:
                return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def connection(path=None):
        conn = original()
        conn.set_authorizer(authorize)
        return conn

    with monkeypatch.context() as patch:
        patch.setattr(database, "get_connection", connection)
        with pytest.raises(sqlite3.DatabaseError, match="authorized"):
            database.init_db()
    assert len(changes) == 3
    assert _snapshot() == v10


def test_bad_backup_stops_upgrade(v10, monkeypatch):
    original = database.backup_database

    def corrupt_backup(conn, version):
        path = original(conn, version)
        with sqlite3.connect(path) as backup:
            backup.execute("PRAGMA ignore_check_constraints = ON")
            backup.execute("UPDATE review_log SET result = ?", ("invalid",))
        return path

    monkeypatch.setattr(database, "backup_database", corrupt_backup)
    with pytest.raises(RuntimeError, match="quick_check"):
        database.init_db()
    assert _snapshot() == v10
