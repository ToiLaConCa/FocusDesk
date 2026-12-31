import re
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable
from .config import DB_PATH, DEFAULT_USER_ID, DAILY_GEN_LIMIT, BACKUP_DIR
from .desktop_home import check_not_newer
from .logic.backfill import (
    backfill_review_log_rows,
    backfill_rows,
    build_session_item_rows,
    seed_concept_states,
)
from .logic.textclean import PAGE_MARKER_LINE_RE, derive_chapter_from_filename


def get_connection(path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(mode: str = "deferred"):
    conn = get_connection()
    if mode == "immediate":
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def backup_database(conn: sqlite3.Connection, current_version: int) -> Path:
    """Sao lưu moodlearn.db sang data/backups/ trước khi chạy migration."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = BACKUP_DIR / f"moodlearn_backup_v{current_version}_{timestamp}.db"
    dest = sqlite3.connect(str(backup_file))
    try:
        conn.backup(dest)
    finally:
        dest.close()
    return backup_file


def _verify_backup(
    backup_path: Path,
    expected_versions: set[int],
    expected_max_version: int,
) -> None:
    """Verify pre-migration backup passes quick_check and holds expected schema_version."""
    if not backup_path.is_file():
        raise RuntimeError(f"Pre-migration backup file missing: {backup_path}")
    verify_conn = sqlite3.connect(str(backup_path))
    try:
        try:
            qc_rows = verify_conn.execute("PRAGMA quick_check").fetchall()
        except sqlite3.DatabaseError as exc:
            raise RuntimeError(f"Pre-migration backup unreadable: {exc}") from exc
        if len(qc_rows) != 1 or qc_rows[0][0] != "ok":
            raise RuntimeError(f"Pre-migration backup failed PRAGMA quick_check: {qc_rows!r}")

        has_sv = verify_conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_version'"
        ).fetchone()
        if has_sv is None:
            if expected_max_version != 0:
                raise RuntimeError("Pre-migration backup missing schema_version table")
            backup_versions: set[int] = set()
        else:
            backup_versions = {
                int(row[0])
                for row in verify_conn.execute("SELECT version FROM schema_version").fetchall()
            }

        if backup_versions != expected_versions or max(backup_versions, default=0) != expected_max_version:
            raise RuntimeError(
                f"Pre-migration backup schema_version mismatch: expected {sorted(expected_versions)}, got {sorted(backup_versions)}"
            )
    finally:
        verify_conn.close()


def _migration_v1_base(conn: sqlite3.Connection):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS auth_tokens (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            token_hash TEXT NOT NULL,
            device_name TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            expires_at TEXT NOT NULL,
            revoked INTEGER DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS user_settings (
            user_id TEXT PRIMARY KEY,
            daily_gen_limit INTEGER NOT NULL DEFAULT 25,
            questions_per_session INTEGER NOT NULL DEFAULT 10,
            ai_provider TEXT NOT NULL DEFAULT 'gemini',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL DEFAULT 'user-0',
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            icon TEXT NOT NULL DEFAULT '📘',
            color TEXT NOT NULL DEFAULT '#6366f1',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL DEFAULT 'user-0',
            subject_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            stored_path TEXT NOT NULL,
            file_type TEXT NOT NULL,
            char_count INTEGER NOT NULL DEFAULT 0,
            chunk_count INTEGER NOT NULL DEFAULT 0,
            sha256 TEXT,
            uploaded_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL DEFAULT 'user-0',
            subject_id INTEGER NOT NULL,
            document_id INTEGER NOT NULL,
            chunk_index INTEGER NOT NULL,
            chapter TEXT NOT NULL DEFAULT '',
            heading TEXT DEFAULT '',
            content TEXT NOT NULL,
            times_used INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS daily_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL DEFAULT 'user-0',
            subject_id INTEGER NOT NULL,
            day_number INTEGER NOT NULL,
            session_date TEXT NOT NULL,
            total_questions INTEGER NOT NULL DEFAULT 0,
            completed_questions INTEGER NOT NULL DEFAULT 0,
            correct_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            completed_at TEXT,
            UNIQUE(user_id, subject_id, day_number),
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL DEFAULT 'user-0',
            subject_id INTEGER NOT NULL,
            chunk_id INTEGER,
            session_id INTEGER,
            question TEXT NOT NULL,
            options_json TEXT NOT NULL,
            correct_index INTEGER NOT NULL,
            explanation TEXT NOT NULL,
            flashcard_front TEXT NOT NULL,
            flashcard_back TEXT NOT NULL,
            source_excerpt TEXT DEFAULT '',
            created_date TEXT NOT NULL DEFAULT (date('now', 'localtime')),
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            ease_factor REAL NOT NULL DEFAULT 2.5,
            interval_days INTEGER NOT NULL DEFAULT 0,
            repetitions INTEGER NOT NULL DEFAULT 0,
            next_review_date TEXT NOT NULL DEFAULT (date('now', 'localtime')),
            wrong_count INTEGER NOT NULL DEFAULT 0,
            last_result TEXT DEFAULT NULL,
            gen_source TEXT NOT NULL DEFAULT 'offline-fallback',
            bloom TEXT DEFAULT NULL,
            is_reported INTEGER DEFAULT 0,
            report_reason TEXT DEFAULT NULL,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
            FOREIGN KEY (chunk_id) REFERENCES chunks(id) ON DELETE SET NULL,
            FOREIGN KEY (session_id) REFERENCES daily_sessions(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS mood_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            mood TEXT NOT NULL,
            date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(user_id, date)
        );

        CREATE TABLE IF NOT EXISTS ai_config (
            user_id TEXT PRIMARY KEY,
            provider TEXT NOT NULL DEFAULT 'gemini',
            model TEXT,
            base_url TEXT,
            encrypted_key TEXT,
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS study_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL DEFAULT 'user-0',
            subject_id INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            mode TEXT NOT NULL,
            is_correct INTEGER NOT NULL,
            quality INTEGER NOT NULL,
            study_date TEXT NOT NULL DEFAULT (date('now', 'localtime')),
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
            FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL DEFAULT 'user-0',
            subject_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content_md TEXT NOT NULL,
            source_question_id INTEGER,
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
            FOREIGN KEY (source_question_id) REFERENCES questions(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS generation_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL DEFAULT 'user-0',
            usage_date TEXT NOT NULL,
            generated_count INTEGER NOT NULL DEFAULT 0,
            UNIQUE(user_id, usage_date)
        );
        """
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session)
        VALUES (?, ?, ?)
        """,
        (DEFAULT_USER_ID, DAILY_GEN_LIMIT, 10),
    )


def _migration_v2_questions_columns(conn: sqlite3.Connection):
    has_q = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='questions'").fetchone()
    if not has_q:
        return
    q_cols = {row["name"] for row in conn.execute("PRAGMA table_info(questions)").fetchall()}
    if "gen_source" not in q_cols:
        conn.execute("ALTER TABLE questions ADD COLUMN gen_source TEXT NOT NULL DEFAULT 'offline-fallback'")
    if "is_reported" not in q_cols:
        conn.execute("ALTER TABLE questions ADD COLUMN is_reported INTEGER DEFAULT 0")
    if "report_reason" not in q_cols:
        conn.execute("ALTER TABLE questions ADD COLUMN report_reason TEXT DEFAULT NULL")


def _migration_v3_c11_indexes_and_changelog(conn: sqlite3.Connection):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS change_log (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            entity TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            op TEXT NOT NULL,
            ts TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_change_log_user_seq ON change_log(user_id, seq);")

    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "auth_tokens" in tables:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_auth_tokens_hash ON auth_tokens(token_hash);")
    if "questions" in tables:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_user_subj_id ON questions(user_id, subject_id, id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_user_next_review ON questions(user_id, next_review_date);")
    if "study_logs" in tables:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_study_logs_user_created ON study_logs(user_id, created_at);")
    if "chunks" in tables:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_user_subj ON chunks(user_id, subject_id);")
    if "documents" in tables:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_user_subj ON documents(user_id, subject_id);")
    if "notes" in tables:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_notes_user_subj ON notes(user_id, subject_id);")


def _migration_v4_daily_study_stats(conn: sqlite3.Connection):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_study_stats (
            user_id TEXT NOT NULL,
            subject_id INTEGER NOT NULL,
            study_date TEXT NOT NULL,
            total_attempts INTEGER NOT NULL DEFAULT 0,
            correct_attempts INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (user_id, subject_id, study_date)
        );
        """
    )


def _migration_v5_jobs(conn: sqlite3.Connection):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            subject_id INTEGER NOT NULL,
            type TEXT NOT NULL DEFAULT 'upload',
            status TEXT NOT NULL DEFAULT 'received',
            progress REAL NOT NULL DEFAULT 0.0,
            upload_id TEXT,
            sha256 TEXT,
            filename TEXT,
            stored_path TEXT,
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            next_run_at TEXT,
            error_code TEXT,
            error_detail TEXT,
            result_json TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_user_status_next ON jobs(user_id, status, next_run_at);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_subj_sha256 ON jobs(subject_id, sha256);")

    has_docs = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='documents'").fetchone()
    if has_docs:
        doc_cols = {row["name"] for row in conn.execute("PRAGMA table_info(documents)").fetchall()}
        if "sha256" not in doc_cols:
            conn.execute("ALTER TABLE documents ADD COLUMN sha256 TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_subj_sha256 ON documents(subject_id, sha256);")


def _migration_v6_sync(conn: sqlite3.Connection):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sync_events (
            event_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            device_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'accepted',
            processed_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sync_events_user ON sync_events(user_id, event_id);")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sync_conflicts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            device_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            entity TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            conflict_detail TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sync_conflicts_user ON sync_conflicts(user_id, created_at);")

    has_notes = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='notes'").fetchone()
    if has_notes:
        note_cols = {row["name"] for row in conn.execute("PRAGMA table_info(notes)").fetchall()}
        if "client_id" not in note_cols:
            conn.execute("ALTER TABLE notes ADD COLUMN client_id TEXT")
        if "client_ts" not in note_cols:
            conn.execute("ALTER TABLE notes ADD COLUMN client_ts TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_notes_user_client_id ON notes(user_id, client_id);")


def _migration_v7_activity_log(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS activity_log (
            event_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            subject_id INTEGER NOT NULL,
            kind TEXT NOT NULL DEFAULT 'answer',
            is_correct INTEGER NOT NULL,
            local_date TEXT NOT NULL,
            local_hour INTEGER,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(user_id, event_id)
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_activity_log_user_local_date ON activity_log(user_id, local_date);"
    )

    tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }

    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    log_rows = (
        cur.execute(
            "SELECT id, user_id, subject_id, is_correct, study_date, created_at FROM study_logs"
        ).fetchall()
        if "study_logs" in tables
        else []
    )
    stat_rows = (
        cur.execute(
            "SELECT user_id, subject_id, study_date, total_attempts, correct_attempts, created_at FROM daily_study_stats"
        ).fetchall()
        if "daily_study_stats" in tables
        else []
    )

    rows = backfill_rows(log_rows, stat_rows)
    if rows:
        conn.executemany(
            """
            INSERT OR IGNORE INTO activity_log (
                event_id,
                user_id,
                subject_id,
                kind,
                is_correct,
                local_date,
                local_hour,
                created_at
            )
            VALUES (
                :event_id,
                :user_id,
                :subject_id,
                :kind,
                :is_correct,
                :local_date,
                :local_hour,
                :created_at
            )
            """,
            rows,
        )


def _migration_v8_chunks_chapter(conn: sqlite3.Connection) -> None:
    has_chunks = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chunks'"
    ).fetchone()
    if not has_chunks:
        return

    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    cols = {row["name"] for row in cur.execute("PRAGMA table_info(chunks)").fetchall()}
    if "chapter" not in cols:
        conn.execute("ALTER TABLE chunks ADD COLUMN chapter TEXT NOT NULL DEFAULT ''")

    has_docs = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='documents'"
    ).fetchone()
    if has_docs:
        rows = cur.execute(
            """
            SELECT c.id, c.heading, d.filename
            FROM chunks c
            LEFT JOIN documents d ON d.id = c.document_id
            WHERE c.chapter IS NULL OR TRIM(c.chapter) = ''
            """
        ).fetchall()
    else:
        rows = cur.execute(
            """
            SELECT id, heading, NULL AS filename
            FROM chunks
            WHERE chapter IS NULL OR TRIM(chapter) = ''
            """
        ).fetchall()

    updates: list[tuple[str, int]] = []
    for row in rows:
        raw_heading = (row["heading"] or "").strip()
        cleaned_heading = re.sub(r"^#{1,6}\s+", "", raw_heading).strip()
        if (
            cleaned_heading
            and cleaned_heading != "Nội dung chung"
            and not PAGE_MARKER_LINE_RE.match(cleaned_heading)
        ):
            chapter = cleaned_heading[:120]
        else:
            chapter = derive_chapter_from_filename(row["filename"])[:120]
        updates.append((chapter, int(row["id"])))

    if updates:
        conn.executemany("UPDATE chunks SET chapter = ? WHERE id = ?", updates)


def _migration_v9_questions_bloom(conn: sqlite3.Connection) -> None:
    has_q = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='questions'"
    ).fetchone()
    if not has_q:
        return
    q_cols = {row["name"] for row in conn.execute("PRAGMA table_info(questions)").fetchall()}
    if "bloom" not in q_cols:
        conn.execute("ALTER TABLE questions ADD COLUMN bloom TEXT DEFAULT NULL")


def _migration_v10_learning_engine(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS review_log (
            event_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            subject_id INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            concept_id INTEGER,
            bloom_level INTEGER NOT NULL DEFAULT 1,
            shown_at TEXT,
            answered_at TEXT,
            response_ms INTEGER,
            hidden_ms INTEGER,
            result TEXT NOT NULL CHECK (result IN ('correct', 'wrong', 'dont_know')),
            confidence TEXT CHECK (confidence IN ('sure', 'guess') OR confidence IS NULL),
            speed_flag TEXT CHECK (speed_flag IN ('rushed', 'normal', 'slow') OR speed_flag IS NULL),
            session_id INTEGER,
            mode TEXT NOT NULL CHECK (mode IN ('daily', 'practice', 'exam', 'boss')),
            format TEXT NOT NULL CHECK (format IN ('quiz', 'flashcard')),
            quality INTEGER,
            local_date TEXT NOT NULL,
            source TEXT NOT NULL CHECK (source IN ('live', 'backfill')),
            UNIQUE(user_id, event_id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_review_log_user_date ON review_log(user_id, local_date)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_review_log_user_concept ON review_log(user_id, concept_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_review_log_user_question ON review_log(user_id, question_id)")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS concept_state (
            user_id TEXT NOT NULL,
            concept_id INTEGER NOT NULL,
            subject_id INTEGER NOT NULL,
            level INTEGER NOT NULL DEFAULT 1,
            level_streak INTEGER NOT NULL DEFAULT 0,
            last_correct_dates TEXT NOT NULL DEFAULT '[]',
            lapses INTEGER NOT NULL DEFAULT 0,
            is_leech INTEGER NOT NULL DEFAULT 0,
            sm2_ef REAL NOT NULL DEFAULT 2.5,
            sm2_interval INTEGER NOT NULL DEFAULT 0,
            sm2_repetitions INTEGER NOT NULL DEFAULT 0,
            due_date TEXT NOT NULL,
            seed_ef REAL,
            seed_interval INTEGER,
            seed_repetitions INTEGER,
            seed_due_date TEXT,
            seeded_at TEXT,
            PRIMARY KEY (user_id, concept_id),
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_concept_state_user_subj_due ON concept_state(user_id, subject_id, due_date)"
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS session_items (
            session_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            question_id INTEGER NOT NULL,
            position INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('due', 'wrong', 'new', 'extra')),
            answered_at TEXT,
            UNIQUE(session_id, question_id),
            FOREIGN KEY (session_id) REFERENCES daily_sessions(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_session_items_session_pos ON session_items(session_id, position)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_session_items_user_session ON session_items(user_id, session_id)")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            usage_date TEXT NOT NULL,
            job_id TEXT,
            document_id INTEGER,
            provider TEXT NOT NULL,
            model TEXT,
            input_tokens INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            estimated INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ai_usage_user_date ON ai_usage(user_id, usage_date)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ai_usage_user_doc ON ai_usage(user_id, document_id)")

    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

    if "user_settings" in tables:
        us_cols = {row["name"] for row in cur.execute("PRAGMA table_info(user_settings)").fetchall()}
        if "ask_confidence" not in us_cols:
            conn.execute("ALTER TABLE user_settings ADD COLUMN ask_confidence INTEGER NOT NULL DEFAULT 1")

    has_study_logs = "study_logs" in tables
    has_questions = "questions" in tables
    has_sessions = "daily_sessions" in tables

    if has_study_logs:
        if has_questions:
            raw_logs = cur.execute(
                """
                SELECT sl.id, sl.user_id, sl.subject_id, sl.question_id, sl.mode,
                       sl.is_correct, sl.quality, sl.study_date,
                       q.chunk_id AS chunk_id, q.bloom AS bloom, q.session_id AS session_id
                FROM study_logs sl
                LEFT JOIN questions q ON q.id = sl.question_id AND q.user_id = sl.user_id
                ORDER BY sl.id ASC
                """
            ).fetchall()
        else:
            raw_logs = cur.execute(
                """
                SELECT id, user_id, subject_id, question_id, mode,
                       is_correct, quality, study_date,
                       NULL AS chunk_id, NULL AS bloom, NULL AS session_id
                FROM study_logs
                ORDER BY id ASC
                """
            ).fetchall()
        rl_rows = backfill_review_log_rows([dict(r) for r in raw_logs])
        if rl_rows:
            conn.executemany(
                """
                INSERT OR IGNORE INTO review_log (
                    event_id, user_id, subject_id, question_id, concept_id,
                    bloom_level, shown_at, answered_at, response_ms, hidden_ms,
                    result, confidence, speed_flag, session_id, mode, format,
                    quality, local_date, source
                )
                VALUES (
                    :event_id, :user_id, :subject_id, :question_id, :concept_id,
                    :bloom_level, :shown_at, :answered_at, :response_ms, :hidden_ms,
                    :result, :confidence, :speed_flag, :session_id, :mode, :format,
                    :quality, :local_date, :source
                )
                """,
                rl_rows,
            )

    if has_questions:
        if has_study_logs:
            q_rows = cur.execute(
                """
                SELECT q.id, q.user_id, q.subject_id, q.chunk_id, q.session_id,
                       q.ease_factor, q.interval_days, q.repetitions, q.next_review_date,
                       q.wrong_count, q.last_result,
                       EXISTS(
                           SELECT 1 FROM study_logs sl
                           WHERE sl.question_id = q.id AND sl.user_id = q.user_id
                       ) AS has_study_log
                FROM questions q
                ORDER BY q.id ASC
                """
            ).fetchall()
        else:
            q_rows = cur.execute(
                """
                SELECT id, user_id, subject_id, chunk_id, session_id,
                       ease_factor, interval_days, repetitions, next_review_date,
                       wrong_count, last_result, 0 AS has_study_log
                FROM questions
                ORDER BY id ASC
                """
            ).fetchall()

        q_dicts = [dict(r) for r in q_rows]
        seeded_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        cs_rows = seed_concept_states(q_dicts, seeded_at)
        if cs_rows:
            conn.executemany(
                """
                INSERT OR IGNORE INTO concept_state (
                    user_id, concept_id, subject_id, level, level_streak,
                    last_correct_dates, lapses, is_leech,
                    sm2_ef, sm2_interval, sm2_repetitions, due_date,
                    seed_ef, seed_interval, seed_repetitions, seed_due_date, seeded_at
                )
                VALUES (
                    :user_id, :concept_id, :subject_id, :level, :level_streak,
                    :last_correct_dates, :lapses, :is_leech,
                    :sm2_ef, :sm2_interval, :sm2_repetitions, :due_date,
                    :seed_ef, :seed_interval, :seed_repetitions, :seed_due_date, :seeded_at
                )
                """,
                cs_rows,
            )

        if has_sessions:
            sess_q_rows = cur.execute(
                """
                SELECT q.id, q.user_id, q.session_id
                FROM questions q
                INNER JOIN daily_sessions ds ON ds.id = q.session_id
                WHERE q.session_id IS NOT NULL
                ORDER BY q.session_id ASC, q.id ASC
                """
            ).fetchall()
            first_answered: dict[tuple[str, int], str] = {}
            if has_study_logs:
                for row in cur.execute(
                    """
                    SELECT user_id, question_id, MIN(created_at) AS first_at
                    FROM study_logs
                    GROUP BY user_id, question_id
                    """
                ).fetchall():
                    if row["first_at"] is not None:
                        first_answered[(str(row["user_id"]), int(row["question_id"]))] = str(row["first_at"])
            si_rows = build_session_item_rows([dict(r) for r in sess_q_rows], first_answered)
            if si_rows:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO session_items (
                        session_id, user_id, question_id, position, kind, answered_at
                    )
                    VALUES (
                        :session_id, :user_id, :question_id, :position, :kind, :answered_at
                    )
                    """,
                    si_rows,
                )


def _migration_v11_review_schedule(conn: sqlite3.Connection) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(review_log)")}
    if "prev_repetitions" not in columns:
        conn.execute("ALTER TABLE review_log ADD COLUMN prev_repetitions INTEGER")
    if "prev_interval_days" not in columns:
        conn.execute("ALTER TABLE review_log ADD COLUMN prev_interval_days INTEGER")
    if "prev_ease_factor" not in columns:
        conn.execute("ALTER TABLE review_log ADD COLUMN prev_ease_factor REAL")
    if "new_repetitions" not in columns:
        conn.execute("ALTER TABLE review_log ADD COLUMN new_repetitions INTEGER")
    if "new_interval_days" not in columns:
        conn.execute("ALTER TABLE review_log ADD COLUMN new_interval_days INTEGER")
    if "new_ease_factor" not in columns:
        conn.execute("ALTER TABLE review_log ADD COLUMN new_ease_factor REAL")


def _migration_v12_primary_device(conn: sqlite3.Connection) -> None:
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_settings'"
    ).fetchone():
        return
    columns = {row[1] for row in conn.execute("PRAGMA table_info(user_settings)")}
    if "primary_device_id" not in columns:
        conn.execute("ALTER TABLE user_settings ADD COLUMN primary_device_id TEXT")


def _migration_v13_boss(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS boss_battles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            subject_id INTEGER NOT NULL,
            number INTEGER NOT NULL,
            attempt INTEGER NOT NULL CHECK (attempt IN (1, 2)),
            kind TEXT NOT NULL CHECK (kind IN ('minor', 'main')),
            questions TEXT NOT NULL,
            spares TEXT NOT NULL DEFAULT '[]',
            hp INTEGER NOT NULL,
            hearts INTEGER NOT NULL,
            cards TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            started_on TEXT NOT NULL,
            finished_on TEXT,
            result TEXT CHECK (result IN ('won', 'lost') OR result IS NULL),
            stars INTEGER,
            score INTEGER,
            bonus_exp INTEGER,
            UNIQUE(user_id, subject_id, number, attempt),
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_boss_battles_user_subj ON boss_battles(user_id, subject_id)"
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS boss_answers (
            user_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            battle_id INTEGER NOT NULL,
            turn INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            correct INTEGER NOT NULL CHECK (correct IN (0, 1)),
            cards TEXT NOT NULL DEFAULT '[]',
            swapped_id INTEGER,
            UNIQUE(battle_id, turn),
            UNIQUE(user_id, event_id),
            FOREIGN KEY (battle_id) REFERENCES boss_battles(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_boss_answers_battle ON boss_answers(battle_id)"
    )

    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='activity_log'"
    ).fetchone():
        act_cols = {row[1] for row in conn.execute("PRAGMA table_info(activity_log)")}
        if "amount" not in act_cols:
            conn.execute("ALTER TABLE activity_log ADD COLUMN amount INTEGER")


def _migration_v14_ai_usage_task_type(conn: sqlite3.Connection) -> None:
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ai_usage'"
    ).fetchone():
        return
    columns = {row[1] for row in conn.execute("PRAGMA table_info(ai_usage)")}
    if "task_type" not in columns:
        conn.execute("ALTER TABLE ai_usage ADD COLUMN task_type TEXT")


def _migration_v15_question_origin(conn: sqlite3.Connection) -> None:
    """C26: only adds two columns, then marks what AI made. No other value of any row changes."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(questions)")}
    if not columns:
        return
    if "dang" not in columns:
        conn.execute("ALTER TABLE questions ADD COLUMN dang TEXT NOT NULL DEFAULT 'trac_nghiem'")
    if "origin" not in columns:
        conn.execute("ALTER TABLE questions ADD COLUMN origin TEXT NOT NULL DEFAULT 'luat_cu'")
        conn.execute(
            """
            UPDATE questions SET origin = 'ai_cu'
            WHERE gen_source LIKE 'gemini:%' OR gen_source LIKE 'openai:%' OR gen_source LIKE 'ollama:%'
            """
        )


def _migration_v16_parts(conn: sqlite3.Connection) -> None:
    """C28: parts of a document. Only adds; no part is made for the documents that are already there."""
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not {"documents", "questions"} <= tables:
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS phan (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            document_id INTEGER NOT NULL,
            thu_tu INTEGER NOT NULL,
            tieu_de TEXT NOT NULL,
            trang_dau INTEGER,
            trang_cuoi INTEGER,
            vi_tri_dau INTEGER NOT NULL,
            vi_tri_cuoi INTEGER NOT NULL,
            so_tu INTEGER NOT NULL,
            trang_thai TEXT NOT NULL DEFAULT 'chua_tao' CHECK (trang_thai IN ('chua_tao', 'da_tao', 'khong_co_cau')),
            loi_nhan TEXT,
            UNIQUE(document_id, thu_tu),
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
        """
    )
    if "phan_id" not in {row[1] for row in conn.execute("PRAGMA table_info(questions)")}:
        conn.execute("ALTER TABLE questions ADD COLUMN phan_id INTEGER REFERENCES phan(id) ON DELETE SET NULL")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_phan ON questions(phan_id)")
    if "client_id" not in {row[1] for row in conn.execute("PRAGMA table_info(questions)")}:
        conn.execute("ALTER TABLE questions ADD COLUMN client_id TEXT")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_questions_client ON questions(user_id, client_id) WHERE client_id IS NOT NULL")


def question_origin(gen_source: str | None) -> str:
    """C26: `origin` of a new row. The migration above says the same for the old ones."""
    return "ai_cu" if (gen_source or "").lower().startswith(("gemini:", "openai:", "ollama:")) else "luat_cu"


def _migration_v17_greeted_on(conn: sqlite3.Connection) -> None:
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_settings'").fetchone():
        return
    if "greeted_on" not in {row[1] for row in conn.execute("PRAGMA table_info(user_settings)")}:
        conn.execute("ALTER TABLE user_settings ADD COLUMN greeted_on TEXT")


def _migration_v18_sound(conn: sqlite3.Connection) -> None:
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_settings'").fetchone():
        return
    there = {row[1] for row in conn.execute("PRAGMA table_info(user_settings)")}
    for name, kind in (("sound_on", "INTEGER NOT NULL DEFAULT 1"), ("sound_volume", "REAL NOT NULL DEFAULT 0.6"),
                       ("music_on", "INTEGER NOT NULL DEFAULT 1"), ("music_volume", "REAL NOT NULL DEFAULT 0.5")):
        if name not in there:
            conn.execute(f"ALTER TABLE user_settings ADD COLUMN {name} {kind}")


def _migration_v19_photo(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_photos (
            user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            image BLOB NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )


def _migration_v20_lesson_size(conn: sqlite3.Connection) -> None:
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_settings'").fetchone():
        return
    if "lesson_size" not in {row[1] for row in conn.execute("PRAGMA table_info(user_settings)")}:
        conn.execute("ALTER TABLE user_settings ADD COLUMN lesson_size INTEGER NOT NULL DEFAULT 12")


def _migration_v21_question_source(conn: sqlite3.Connection) -> None:
    """C10: which file a question came from, so that the file added again finds its own (jobs._take_back).

    A question made before has the file alone: its text may have been changed since. One whose document is gone keeps NULL.
    """
    there = {name: {row[1] for row in conn.execute(f"PRAGMA table_info({name})")} for name in ("questions", "documents", "chunks", "phan")}
    if not there["questions"] or "source_key" in there["questions"]:
        return
    conn.execute("ALTER TABLE questions ADD COLUMN source_key TEXT")
    if "sha256" not in there["documents"] or not there["chunks"] or not there["phan"]:
        return
    conn.execute(
        """
        UPDATE questions SET source_key = COALESCE(
            (SELECT d.sha256 FROM phan p JOIN documents d ON d.id = p.document_id WHERE p.id = questions.phan_id),
            (SELECT d.sha256 FROM chunks c JOIN documents d ON d.id = c.document_id WHERE c.id = questions.chunk_id))
        WHERE origin = 'luat'
        """
    )


MIGRATIONS: list[tuple[int, str, Callable[[sqlite3.Connection], None]]] = [
    (1, "Base schema", _migration_v1_base),
    (2, "Questions columns (gen_source, is_reported, report_reason)", _migration_v2_questions_columns),
    (3, "C11 indexes and change_log table", _migration_v3_c11_indexes_and_changelog),
    (4, "Daily study stats table for C11 cleanup aggregation", _migration_v4_daily_study_stats),
    (5, "Jobs table and indexes (C10)", _migration_v5_jobs),
    (6, "Sync events, conflicts and note client_ts (C9)", _migration_v6_sync),
    (7, "Activity log table and backfill (C9.1)", _migration_v7_activity_log),
    (8, "Add chunks.chapter column and backfill", _migration_v8_chunks_chapter),
    (9, "Add questions.bloom column", _migration_v9_questions_bloom),
    (10, "Learning engine schema, backfill, and seeding", _migration_v10_learning_engine),
    (11, "M-SM2: review_log schedule snapshot", _migration_v11_review_schedule),
    (12, "C20: user_settings.primary_device_id", _migration_v12_primary_device),
    (13, "C22: boss_battles, boss_answers, activity_log.amount", _migration_v13_boss),
    (14, "C24: ai_usage.task_type", _migration_v14_ai_usage_task_type),
    (15, "C26: questions.origin, questions.dang", _migration_v15_question_origin),
    (16, "C28, C30: phan, questions.phan_id, questions.client_id", _migration_v16_parts),
    (17, "C34: user_settings.greeted_on", _migration_v17_greeted_on),
    (18, "C36: user_settings sound and music", _migration_v18_sound),
    (19, "C37: user_photos", _migration_v19_photo),
    (20, "C38: user_settings.lesson_size", _migration_v20_lesson_size),
    (21, "C10: questions.source_key", _migration_v21_question_source),
]


def init_db(path: Path | None = None) -> None:
    """Brings the database of the app up to date, or the one at `path`: a copy, for which no backup is made."""
    target = Path(path) if path is not None else Path(DB_PATH)
    check_not_newer(target, max(ver for ver, _, _ in MIGRATIONS))
    conn = get_connection(path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        if conn.in_transaction:
            conn.commit()

        applied_rows = conn.execute("SELECT version FROM schema_version").fetchall()
        applied_versions = {int(r["version"]) for r in applied_rows}
        current_version = max(applied_versions, default=0)

        pending = [m for m in MIGRATIONS if m[0] not in applied_versions]
        if not pending:
            return

        # Kiểm tra xem DB đã có bảng dữ liệu thực sự trước khi chạy migration
        tables_count = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT IN ('schema_version', 'sqlite_sequence')"
        ).fetchone()[0]
        if tables_count > 0 and path is None:
            backup_path = backup_database(conn, current_version)
            _verify_backup(backup_path, applied_versions, current_version)

        for ver, _desc, fn in pending:
            if ver < 10:
                fn(conn)
                conn.execute(
                    "INSERT INTO schema_version (version, applied_at) VALUES (?, datetime('now'))",
                    (ver,),
                )
        if conn.in_transaction:
            conn.commit()

        high_pending = [(ver, desc, fn) for ver, desc, fn in pending if ver >= 10]
        if high_pending:
            prev_isolation = conn.isolation_level
            conn.isolation_level = None
            try:
                for ver, _desc, fn in high_pending:
                    conn.execute("BEGIN IMMEDIATE")
                    try:
                        fn(conn)
                        conn.execute(
                            "INSERT INTO schema_version (version, applied_at) VALUES (?, datetime('now'))",
                            (ver,),
                        )
                        conn.execute("COMMIT")
                    except Exception:
                        if conn.in_transaction:
                            conn.execute("ROLLBACK")
                        raise
            finally:
                conn.isolation_level = prev_isolation
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()
