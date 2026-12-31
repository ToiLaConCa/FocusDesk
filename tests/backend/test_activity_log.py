"""Tests for migration v7 (activity_log schema and backfill per CONTRACT C9.1)."""

import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.app import cleanup as cleanup_mod
from backend.app import config, database
from backend.app.logic.backfill import BACKFILL_NAMESPACE


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_path = tmp_path / "test_activity_log.db"
    backup_dir = tmp_path / "backups"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(config, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(cleanup_mod, "UPLOAD_DIR", upload_dir)
    return db_path


def _get_migration_fn(version: int):
    for ver, _desc, fn in database.MIGRATIONS:
        if ver == version:
            return fn
    raise AssertionError(f"Migration v{version} not found in MIGRATIONS")


def test_activity_log_schema_constraints_and_index(isolated_db: Path) -> None:
    database.init_db()

    with database.db_session() as conn:
        cols = conn.execute("PRAGMA table_info(activity_log)").fetchall()
        col_names = [row["name"] for row in cols]
        assert col_names == [
            "event_id",
            "user_id",
            "subject_id",
            "kind",
            "is_correct",
            "local_date",
            "local_hour",
            "created_at",
            "amount",
        ]

        col_by_name = {row["name"]: row for row in cols}
        assert col_by_name["local_hour"]["notnull"] == 0
        assert col_by_name["amount"]["notnull"] == 0

        # No foreign keys allowed on activity_log
        fks = conn.execute("PRAGMA foreign_key_list(activity_log)").fetchall()
        assert fks == []

        # Index on (user_id, local_date)
        indexes = conn.execute("PRAGMA index_list(activity_log)").fetchall()
        indexed_cols = [
            [info["name"] for info in conn.execute(f"PRAGMA index_info('{idx['name']}')").fetchall()]
            for idx in indexes
        ]
        assert ["user_id", "local_date"] in indexed_cols

        # UNIQUE(user_id, event_id): duplicate for same user fails; same event_id for another user succeeds
        conn.execute(
            """
            INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour, created_at)
            VALUES (?, ?, ?, 'answer', 1, '2026-12-01', NULL, '2026-12-01 10:00:00')
            """,
            ("evt-shared", "user-0", 999),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour, created_at)
                VALUES (?, ?, ?, 'answer', 0, '2026-12-01', 12, '2026-12-01 10:00:00')
                """,
                ("evt-shared", "user-0", 999),
            )
        conn.execute(
            """
            INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour, created_at)
            VALUES (?, ?, ?, 'answer', 0, '2026-12-01', 12, '2026-12-01 10:00:00')
            """,
            ("evt-shared", "user-1", 999),
        )


def test_migration_v7_backfill_and_idempotency() -> None:
    migrate_v7 = _get_migration_fn(7)

    conn = sqlite3.connect(":memory:")
    try:
        conn.execute(
            """
            CREATE TABLE study_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                subject_id INTEGER NOT NULL,
                question_id INTEGER NOT NULL,
                mode TEXT NOT NULL,
                is_correct INTEGER NOT NULL,
                quality INTEGER NOT NULL,
                study_date TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE daily_study_stats (
                user_id TEXT NOT NULL,
                subject_id INTEGER NOT NULL,
                study_date TEXT NOT NULL,
                total_attempts INTEGER NOT NULL,
                correct_attempts INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, subject_id, study_date)
            )
            """
        )
        conn.execute(
            """
            INSERT INTO study_logs (id, user_id, subject_id, question_id, mode, is_correct, quality, study_date, created_at)
            VALUES (7, 'user-0', 2, 10, 'quiz', 1, 5, '2026-12-10', '2026-12-10 15:30:00')
            """
        )
        conn.execute(
            """
            INSERT INTO daily_study_stats (user_id, subject_id, study_date, total_attempts, correct_attempts, created_at)
            VALUES ('user-0', 2, '2026-05-01', 3, 2, '2026-11-01 00:00:00')
            """
        )

        migrate_v7(conn)
        first_rows = conn.execute(
            """
            SELECT event_id, user_id, subject_id, kind, is_correct, local_date, local_hour, created_at
            FROM activity_log
            ORDER BY event_id
            """
        ).fetchall()

        assert len(first_rows) == 4
        expected_log_id = str(uuid.uuid5(BACKFILL_NAMESPACE, "log:7"))
        expected_stat_ids = [
            str(uuid.uuid5(BACKFILL_NAMESPACE, f"stat:user-0:2:2026-05-01:{n}"))
            for n in (1, 2, 3)
        ]
        assert {r[0] for r in first_rows} == {expected_log_id, *expected_stat_ids}

        expected_local_hour = (
            datetime(2026, 12, 10, 15, 30, 0, tzinfo=UTC).astimezone(None).hour
        )
        by_id = {r[0]: r for r in first_rows}
        assert by_id[expected_log_id] == (
            expected_log_id,
            "user-0",
            2,
            "answer",
            1,
            "2026-12-10",
            expected_local_hour,
            "2026-12-10 15:30:00",
        )
        assert [by_id[eid][4] for eid in expected_stat_ids] == [1, 1, 0]
        assert all(by_id[eid][6] is None for eid in expected_stat_ids)

        # Running migration function twice leaves the exact same rows and event_ids
        migrate_v7(conn)
        second_rows = conn.execute(
            """
            SELECT event_id, user_id, subject_id, kind, is_correct, local_date, local_hour, created_at
            FROM activity_log
            ORDER BY event_id
            """
        ).fetchall()
        assert second_rows == first_rows
    finally:
        conn.close()


@pytest.mark.parametrize(
    ("create_logs", "create_stats", "expected_count"),
    [
        (True, False, 1),
        (False, True, 2),
        (False, False, 0),
    ],
)
def test_migration_v7_handles_missing_source_tables(
    create_logs: bool,
    create_stats: bool,
    expected_count: int,
) -> None:
    migrate_v7 = _get_migration_fn(7)

    conn = sqlite3.connect(":memory:")
    try:
        if create_logs:
            conn.execute(
                """
                CREATE TABLE study_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    subject_id INTEGER NOT NULL,
                    is_correct INTEGER NOT NULL,
                    study_date TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                INSERT INTO study_logs (id, user_id, subject_id, is_correct, study_date, created_at)
                VALUES (1, 'user-0', 5, 1, '2026-12-01', '2026-12-01 08:00:00')
                """
            )
        if create_stats:
            conn.execute(
                """
                CREATE TABLE daily_study_stats (
                    user_id TEXT NOT NULL,
                    subject_id INTEGER NOT NULL,
                    study_date TEXT NOT NULL,
                    total_attempts INTEGER NOT NULL,
                    correct_attempts INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                INSERT INTO daily_study_stats (user_id, subject_id, study_date, total_attempts, correct_attempts, created_at)
                VALUES ('user-0', 5, '2026-04-01', 2, 1, '2026-10-01 00:00:00')
                """
            )

        migrate_v7(conn)
        rows = conn.execute("SELECT event_id FROM activity_log").fetchall()
        assert len(rows) == expected_count
    finally:
        conn.close()


def test_v6_upgrade_subject_delete_and_cleanup_preserve_activity_log(isolated_db: Path) -> None:
    # Build a DB at schema version 6 with study_logs and daily_study_stats data
    with database.db_session() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        for ver, _desc, fn in database.MIGRATIONS:
            if ver <= 6:
                fn(conn)
                conn.execute(
                    "INSERT INTO schema_version (version, applied_at) VALUES (?, datetime('now'))",
                    (ver,),
                )

        conn.execute(
            "INSERT INTO users (id, username, password_hash) VALUES ('user-0', 'tester', 'hash')"
        )
        conn.execute(
            "INSERT INTO subjects (id, user_id, name) VALUES (1, 'user-0', 'Subject Delete Target')"
        )
        conn.execute(
            "INSERT INTO subjects (id, user_id, name) VALUES (2, 'user-0', 'Subject Cleanup Target')"
        )
        conn.execute(
            """
            INSERT INTO questions (id, user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back)
            VALUES (1, 'user-0', 1, 'Q1', '["a","b"]', 0, 'exp', 'f', 'b'),
                   (2, 'user-0', 2, 'Q2', '["a","b"]', 0, 'exp', 'f', 'b')
            """
        )
        conn.execute(
            """
            INSERT INTO study_logs (id, user_id, subject_id, question_id, mode, is_correct, quality, study_date, created_at)
            VALUES (10, 'user-0', 1, 1, 'quiz', 1, 5, '2026-12-01', '2026-12-01 09:00:00'),
                   (11, 'user-0', 2, 2, 'quiz', 0, 1, '2025-01-01', datetime('now', '-200 days'))
            """
        )
        conn.execute(
            """
            INSERT INTO daily_study_stats (user_id, subject_id, study_date, total_attempts, correct_attempts, created_at)
            VALUES ('user-0', 1, '2026-03-01', 2, 1, '2026-09-01 00:00:00')
            """
        )

    # Upgrade from v6 -> v7 through init_db()
    database.init_db()

    with database.db_session() as conn:
        versions = {r["version"] for r in conn.execute("SELECT version FROM schema_version").fetchall()}
        assert 7 in versions

        before_rows = conn.execute(
            "SELECT event_id, subject_id, is_correct, local_date FROM activity_log ORDER BY event_id"
        ).fetchall()
        assert len(before_rows) == 4  # 2 study_logs + 2 from daily_study_stats

        # Delete subject 1 afterwards; cascade deletes its study_logs/questions, NOT activity_log
        conn.execute("DELETE FROM subjects WHERE id = 1")
        after_delete_rows = conn.execute(
            "SELECT event_id, subject_id, is_correct, local_date FROM activity_log ORDER BY event_id"
        ).fetchall()
        assert [tuple(r) for r in after_delete_rows] == [tuple(r) for r in before_rows]

    # run_cleanup() aggregates old study_logs on subject 2 and must not touch activity_log
    stats = cleanup_mod.run_cleanup()
    assert stats["deleted_old_study_logs"] == 1

    with database.db_session() as conn:
        after_cleanup_rows = conn.execute(
            "SELECT event_id, subject_id, is_correct, local_date FROM activity_log ORDER BY event_id"
        ).fetchall()
        assert [tuple(r) for r in after_cleanup_rows] == [tuple(r) for r in before_rows]
