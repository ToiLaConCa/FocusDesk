"""Tests for migration v10 (learning engine schema, backup check, backfill, rollback)."""

import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Any

import pytest

from backend.app import cleanup as cleanup_mod
from backend.app import config, database
from backend.app.logic.backfill import BACKFILL_NAMESPACE


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    db_path = tmp_path / "focusdesk.db"
    backup_dir = tmp_path / "backups"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(config, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(cleanup_mod, "UPLOAD_DIR", upload_dir)
    return db_path, backup_dir


def _build_sample_db(db_path: Path, target_version: int) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        for ver, _desc, fn in database.MIGRATIONS:
            if ver <= target_version:
                fn(conn)
                conn.execute(
                    "INSERT INTO schema_version (version, applied_at) VALUES (?, datetime('now'))",
                    (ver,),
                )

        conn.execute(
            "INSERT INTO users (id, username, password_hash) VALUES ('user-0', 'alice', 'h0'), ('user-1', 'bob', 'h1')"
        )
        conn.execute(
            "INSERT INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES ('user-1', 20, 12)"
        )
        conn.execute(
            "INSERT INTO subjects (id, user_id, name) VALUES (1, 'user-0', 'Math'), (2, 'user-0', 'History'), (3, 'user-1', 'Physics')"
        )
        conn.execute(
            """
            INSERT INTO documents (id, user_id, subject_id, filename, stored_path, file_type)
            VALUES (1, 'user-0', 1, 'ch1.pdf', '/tmp/ch1.pdf', 'pdf'),
                   (2, 'user-0', 2, 'ch2.md', '/tmp/ch2.md', 'md')
            """
        )
        conn.execute(
            """
            INSERT INTO chunks (id, user_id, subject_id, document_id, chunk_index, heading, content)
            VALUES (10, 'user-0', 1, 1, 0, '# Chapter 1', 'Derivatives'),
                   (11, 'user-0', 1, 1, 1, '# Chapter 1', 'Integrals'),
                   (12, 'user-0', 1, 1, 2, '# Chapter 2', 'Limits'),
                   (13, 'user-0', 2, 2, 0, '# World War', 'Timeline')
            """
        )
        conn.execute(
            """
            INSERT INTO daily_sessions (id, user_id, subject_id, day_number, session_date, total_questions, completed_questions, correct_count, status, created_at)
            VALUES (1, 'user-0', 1, 0, '2026-12-07', 2, 2, 1, 'completed', '2026-12-04 07:00:00'),
                   (2, 'user-0', 1, 1, '2026-12-10', 2, 0, 0, 'active', '2026-12-10 07:00:00')
            """
        )
        conn.execute(
            """
            INSERT INTO questions (
                id, user_id, subject_id, chunk_id, session_id,
                question, options_json, correct_index, explanation,
                flashcard_front, flashcard_back,
                ease_factor, interval_days, repetitions, next_review_date,
                wrong_count, last_result, bloom
            )
            VALUES
                (1, 'user-0', 1, 10, 1, 'Q1', '["a","b","c","d"]', 0, 'e1', 'f1', 'b1', 2.6, 6, 2, '2026-12-10', 0, 'correct', 'understand'),
                (2, 'user-0', 1, 10, 1, 'Q2', '["a","b","c","d"]', 1, 'e2', 'f2', 'b2', 2.1, 1, 1, '2026-12-08', 1, 'wrong', 'evaluate'),
                (3, 'user-0', 1, 10, 2, 'Q3', '["a","b","c","d"]', 2, 'e3', 'f3', 'b3', 2.5, 0, 0, '2026-12-01', 0, NULL, NULL),
                (4, 'user-0', 1, 11, 2, 'Q4', '["a","b","c","d"]', 0, 'e4', 'f4', 'b4', 2.5, 0, 0, '2026-12-13', 0, NULL, 'remember'),
                (5, 'user-0', 1, 12, NULL, 'Q5', '["a","b","c","d"]', 0, 'e5', 'f5', 'b5', 2.3, 3, 0, '2026-12-12', 0, NULL, NULL),
                (6, 'user-0', 1, NULL, NULL, 'Q6', '["a","b","c","d"]', 0, 'e6', 'f6', 'b6', 2.0, 1, 1, '2026-12-09', 1, 'wrong', 'remember'),
                (7, 'user-0', 2, 13, NULL, 'Q7', '["a","b","c","d"]', 0, 'e7', 'f7', 'b7', 2.4, 4, 2, '2026-12-20', 0, 'correct', 'apply')
            """
        )
        conn.execute(
            """
            INSERT INTO study_logs (id, user_id, subject_id, question_id, mode, is_correct, quality, study_date, created_at)
            VALUES
                (101, 'user-0', 1, 1, 'quiz', 1, 4, '2026-12-04', '2026-12-04 08:00:00'),
                (102, 'user-0', 1, 2, 'flashcard', 0, 1, '2026-12-07', '2026-12-07 09:30:00'),
                (103, 'user-0', 1, 5, 'quiz', 1, 4, '2026-12-09', '2026-12-09 10:00:00'),
                (104, 'user-0', 2, 7, 'quiz', 1, 4, '2025-01-01', datetime('now', '-200 days'))
            """
        )
        conn.commit()
    finally:
        conn.close()


def _table_names(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


_OLD_TABLE_QUERIES: dict[str, str] = {
    "users": "SELECT * FROM users ORDER BY id",
    "user_settings": "SELECT user_id, daily_gen_limit, questions_per_session, ai_provider, created_at FROM user_settings ORDER BY user_id",
    "subjects": "SELECT * FROM subjects ORDER BY id",
    "documents": "SELECT * FROM documents ORDER BY id",
    "chunks": "SELECT * FROM chunks ORDER BY id",
    "daily_sessions": "SELECT * FROM daily_sessions ORDER BY id",
    "questions": "SELECT * FROM questions ORDER BY id",
    "study_logs": "SELECT * FROM study_logs ORDER BY id",
}


def _snapshot_old_tables(conn: sqlite3.Connection) -> dict[str, list[tuple[Any, ...]]]:
    return {
        tbl: [tuple(r) for r in conn.execute(sql).fetchall()]
        for tbl, sql in _OLD_TABLE_QUERIES.items()
    }


def _count_old_tables(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        tbl: len(conn.execute(sql).fetchall())
        for tbl, sql in _OLD_TABLE_QUERIES.items()
    }


@pytest.mark.parametrize("start_version", [7, 8, 9])
def test_migrate_from_v7_v8_v9_to_v10_on_copy(
    isolated_env: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    start_version: int,
) -> None:
    db_path, backup_dir = isolated_env
    src_db = tmp_path / f"sample_v{start_version}.db"
    _build_sample_db(src_db, start_version)

    # Copy the sample DB before migrating, leaving the original untouched
    shutil.copy2(src_db, db_path)

    with sqlite3.connect(str(src_db)) as orig_conn:
        orig_counts = _count_old_tables(orig_conn)
        orig_q_sm2 = orig_conn.execute(
            "SELECT id, ease_factor, interval_days, repetitions, next_review_date FROM questions ORDER BY id"
        ).fetchall()
        orig_sessions = orig_conn.execute(
            "SELECT id, user_id, subject_id, day_number, session_date, total_questions, completed_questions, correct_count, status FROM daily_sessions ORDER BY id"
        ).fetchall()

    database.init_db()

    # Backup exists, opens, passes quick_check, and holds old schema_version
    backups = list(backup_dir.glob(f"moodlearn_backup_v{start_version}_*.db"))
    assert len(backups) == 1
    with sqlite3.connect(str(backups[0])) as b_conn:
        assert b_conn.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        b_versions = [r[0] for r in b_conn.execute("SELECT version FROM schema_version ORDER BY version").fetchall()]
        assert b_versions == list(range(1, start_version + 1))
        assert "review_log" not in _table_names(b_conn)

    with database.db_session() as conn:
        versions = [r[0] for r in conn.execute("SELECT version FROM schema_version ORDER BY version").fetchall()]
        assert versions[:10] == list(range(1, 11))

        # Old row counts unchanged
        assert _count_old_tables(conn) == orig_counts

        # Old question SM-2 columns and due questions unchanged
        migrated_q_sm2 = [
            tuple(r)
            for r in conn.execute(
                "SELECT id, ease_factor, interval_days, repetitions, next_review_date FROM questions ORDER BY id"
            ).fetchall()
        ]
        assert migrated_q_sm2 == orig_q_sm2
        due_ids = [
            r[0]
            for r in conn.execute(
                "SELECT id FROM questions WHERE next_review_date <= '2026-12-13' ORDER BY id"
            ).fetchall()
        ]
        assert due_ids == [1, 2, 3, 4, 5, 6]

        # daily_sessions unchanged
        migrated_sessions = [
            tuple(r)
            for r in conn.execute(
                "SELECT id, user_id, subject_id, day_number, session_date, total_questions, completed_questions, correct_count, status FROM daily_sessions ORDER BY id"
            ).fetchall()
        ]
        assert migrated_sessions == orig_sessions

        # user_settings.ask_confidence defaults to 1 (NOT NULL)
        us_cols = {r["name"]: r for r in conn.execute("PRAGMA table_info(user_settings)").fetchall()}
        assert "ask_confidence" in us_cols
        assert us_cols["ask_confidence"]["notnull"] == 1
        assert us_cols["ask_confidence"]["dflt_value"] == "1"
        assert conn.execute("SELECT ask_confidence FROM user_settings WHERE user_id = 'user-0'").fetchone()[0] == 1

        # review_log schema & backfill
        assert conn.execute("PRAGMA foreign_key_list(review_log)").fetchall() == []
        rl_rows = conn.execute("SELECT * FROM review_log ORDER BY question_id").fetchall()
        assert len(rl_rows) == 4
        rl_by_q = {r["question_id"]: dict(r) for r in rl_rows}
        assert rl_by_q[1]["event_id"] == str(uuid.uuid5(BACKFILL_NAMESPACE, "log:101"))
        assert rl_by_q[1]["concept_id"] == 10
        assert rl_by_q[1]["bloom_level"] == 2
        assert rl_by_q[1]["result"] == "correct"
        assert rl_by_q[1]["format"] == "quiz"
        assert rl_by_q[1]["mode"] == "daily"
        assert rl_by_q[1]["source"] == "backfill"
        assert rl_by_q[1]["shown_at"] is None
        assert rl_by_q[1]["answered_at"] is None
        assert rl_by_q[1]["response_ms"] is None
        assert rl_by_q[1]["hidden_ms"] is None
        assert rl_by_q[1]["confidence"] is None
        assert rl_by_q[1]["speed_flag"] is None
        assert rl_by_q[2]["bloom_level"] == 4
        assert rl_by_q[2]["result"] == "wrong"
        assert rl_by_q[2]["format"] == "flashcard"
        assert rl_by_q[5]["bloom_level"] == 1
        assert rl_by_q[7]["bloom_level"] == 3

        # concept_state seeded from answered questions only
        cs_rows = conn.execute("SELECT * FROM concept_state ORDER BY concept_id").fetchall()
        cs_by_id = {r["concept_id"]: dict(r) for r in cs_rows}
        assert set(cs_by_id.keys()) == {10, 12, 13}  # chunk 11 unanswered, Q6 has no chunk
        c10 = cs_by_id[10]
        assert c10["user_id"] == "user-0"
        assert c10["subject_id"] == 1
        assert c10["level"] == 1
        assert c10["level_streak"] == 0
        assert c10["last_correct_dates"] == "[]"
        assert c10["lapses"] == 0
        assert c10["is_leech"] == 0
        assert c10["due_date"] == "2026-12-08"
        assert c10["sm2_ef"] == pytest.approx(2.1)
        assert c10["sm2_interval"] == 1
        assert c10["sm2_repetitions"] == 1
        assert c10["seed_ef"] == pytest.approx(2.1)
        assert c10["seed_interval"] == 1
        assert c10["seed_repetitions"] == 1
        assert c10["seed_due_date"] == "2026-12-08"
        assert c10["seeded_at"]
        assert cs_by_id[12]["sm2_repetitions"] == 0
        assert cs_by_id[12]["due_date"] == "2026-12-12"

        # session_items rebuilt from questions.session_id
        si_rows = conn.execute(
            "SELECT session_id, user_id, question_id, position, kind, answered_at FROM session_items ORDER BY session_id, position"
        ).fetchall()
        assert [tuple(r) for r in si_rows] == [
            (1, "user-0", 1, 0, "new", "2026-12-04 08:00:00"),
            (1, "user-0", 2, 1, "new", "2026-12-07 09:30:00"),
            (2, "user-0", 3, 0, "new", None),
            (2, "user-0", 4, 1, "new", None),
        ]

        # ai_usage columns
        ai_cols = [r["name"] for r in conn.execute("PRAGMA table_info(ai_usage)").fetchall()]
        assert ai_cols == [
            "id",
            "user_id",
            "usage_date",
            "job_id",
            "document_id",
            "provider",
            "model",
            "input_tokens",
            "output_tokens",
            "estimated",
            "created_at",
            "task_type",
        ]

    # Second run is a no-op (no new backup, identical state)
    with sqlite3.connect(str(db_path)) as c_before:
        before_rl = c_before.execute("SELECT * FROM review_log ORDER BY event_id").fetchall()
    database.init_db()
    assert len(list(backup_dir.glob("moodlearn_backup_*.db"))) == 1
    with sqlite3.connect(str(db_path)) as c_after:
        after_rl = c_after.execute("SELECT * FROM review_log ORDER BY event_id").fetchall()
    assert after_rl == before_rl

    # Cleanup & subject deletion never remove review_log rows, while concept_state/session_items cascade
    cleanup_stats = cleanup_mod.run_cleanup()
    assert cleanup_stats["deleted_old_study_logs"] == 1
    with database.db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0] == 4
        conn.execute("DELETE FROM subjects WHERE id = 1")
        assert conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0] == 4
        assert [r[0] for r in conn.execute("SELECT concept_id FROM concept_state").fetchall()] == [13]
        assert conn.execute("SELECT COUNT(*) FROM session_items").fetchone()[0] == 0


def test_v10_constraints_and_idempotent_direct_call(isolated_env: tuple[Path, Path]) -> None:
    database.init_db()
    migrate_v10 = next(fn for ver, _desc, fn in database.MIGRATIONS if ver == 10)

    with database.db_session() as conn:
        # Running migration fn directly again does not duplicate rows or fail
        migrate_v10(conn)

        conn.execute(
            """
            INSERT INTO review_log (
                event_id, user_id, subject_id, question_id, bloom_level,
                result, confidence, speed_flag, mode, format, local_date, source
            ) VALUES ('ev-1', 'user-0', 1, 1, 1, 'dont_know', NULL, 'normal', 'exam', 'quiz', '2026-12-13', 'live')
            """
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO review_log (
                    event_id, user_id, subject_id, question_id, bloom_level,
                    result, mode, format, local_date, source
                ) VALUES ('ev-1', 'user-0', 1, 1, 1, 'correct', 'boss', 'flashcard', '2026-12-13', 'live')
                """
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO review_log (
                    event_id, user_id, subject_id, question_id, bloom_level,
                    result, mode, format, local_date, source
                ) VALUES ('ev-2', 'user-0', 1, 1, 1, 'invalid_res', 'daily', 'quiz', '2026-12-13', 'live')
                """
            )


def test_v10_failure_mid_migration_rolls_back_all_ddl_and_dml(
    isolated_env: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path, _ = isolated_env
    src_db = tmp_path / "v9.db"
    _build_sample_db(src_db, 9)
    shutil.copy2(src_db, db_path)

    with sqlite3.connect(str(db_path)) as before_conn:
        before_snap = _snapshot_old_tables(before_conn)

    def _boom(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        raise RuntimeError("injected mid-v10 failure")

    # Fails AFTER creating v10 tables, altering user_settings, and backfilling review_log
    monkeypatch.setattr(database, "build_session_item_rows", _boom)

    with pytest.raises(RuntimeError, match="injected mid-v10 failure"):
        database.init_db()

    with sqlite3.connect(str(db_path)) as after_conn:
        versions = [r[0] for r in after_conn.execute("SELECT version FROM schema_version ORDER BY version").fetchall()]
        assert versions == list(range(1, 10))
        tables = _table_names(after_conn)
        assert "review_log" not in tables
        assert "concept_state" not in tables
        assert "session_items" not in tables
        assert "ai_usage" not in tables
        us_cols = {r[1] for r in after_conn.execute("PRAGMA table_info(user_settings)").fetchall()}
        assert "ask_confidence" not in us_cols
        assert _snapshot_old_tables(after_conn) == before_snap


@pytest.mark.parametrize("mode", ["corrupt", "wrong_version"])
def test_v10_aborts_before_migration_if_backup_invalid(
    isolated_env: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    db_path, backup_dir = isolated_env
    src_db = tmp_path / "v9.db"
    _build_sample_db(src_db, 9)
    shutil.copy2(src_db, db_path)

    def _bad_backup(_conn: sqlite3.Connection, current_version: int) -> Path:
        backup_dir.mkdir(parents=True, exist_ok=True)
        bad_file = backup_dir / f"bad_backup_v{current_version}.db"
        if mode == "corrupt":
            bad_file.write_bytes(b"not a valid sqlite database file at all")
        else:
            b_conn = sqlite3.connect(str(bad_file))
            b_conn.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT)")
            b_conn.execute("INSERT INTO schema_version (version, applied_at) VALUES (8, datetime('now'))")
            b_conn.commit()
            b_conn.close()
        return bad_file

    monkeypatch.setattr(database, "backup_database", _bad_backup)

    with pytest.raises(RuntimeError):
        database.init_db()

    with sqlite3.connect(str(db_path)) as after_conn:
        versions = [r[0] for r in after_conn.execute("SELECT version FROM schema_version ORDER BY version").fetchall()]
        assert versions == list(range(1, 10))
        assert "review_log" not in _table_names(after_conn)
