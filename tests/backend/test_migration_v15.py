"""C26: v15 adds questions.origin and questions.dang and changes nothing else."""

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from conftest import _get_or_create_default_token
from fastapi.testclient import TestClient

from backend.app import cleanup, config, database
from backend.app.main import app

ALL_MIGRATIONS = database.MIGRATIONS
SOURCES = {
    1: ("gemini:gemini-2.5-flash", "ai_cu"), 2: ("openai:gpt", "ai_cu"), 3: ("ollama:llama", "ai_cu"),
    4: ("offline-fallback", "luat_cu"), 5: ("offline", "luat_cu"), 6: ("something else", "luat_cu"), 7: ("my gemini:x", "luat_cu"),
}


@pytest.fixture
def v14(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, dict[str, str]]:
    """A database made by the real migrations up to 14, with rows in every table."""
    db_path, backups, uploads = tmp_path / "focusdesk.db", tmp_path / "backups", tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(database, "MIGRATIONS", [m for m in database.MIGRATIONS if m[0] <= 15])
    for module, name, value in ((config, "DB_PATH", db_path), (database, "DB_PATH", db_path), (config, "BACKUP_DIR", backups),
                                (database, "BACKUP_DIR", backups), (config, "UPLOAD_DIR", uploads), (cleanup, "UPLOAD_DIR", uploads)):
        monkeypatch.setattr(module, name, value)
    with monkeypatch.context() as older:
        older.setattr(database, "MIGRATIONS", [m for m in database.MIGRATIONS if m[0] <= 14])
        token = _get_or_create_default_token()
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("INSERT INTO subjects (id, user_id, name) VALUES (1, 'user-0', 'DSA')")
        conn.execute("INSERT INTO documents (id, user_id, subject_id, filename, stored_path, file_type) VALUES (1, 'user-0', 1, 'a.md', '/x/a.md', 'md')")
        conn.execute("INSERT INTO chunks (id, user_id, subject_id, document_id, chunk_index, content, chapter) VALUES (1, 'user-0', 1, 1, 0, 'c', 'Chương 1')")
        conn.execute("INSERT INTO daily_sessions (id, user_id, subject_id, day_number, session_date, total_questions) VALUES (1, 'user-0', 1, 0, date('now', 'localtime'), 2)")
        conn.executemany(
            """INSERT INTO questions (id, user_id, subject_id, chunk_id, session_id, question, options_json, correct_index, explanation,
                   flashcard_front, flashcard_back, gen_source, is_reported, report_reason, next_review_date, ease_factor)
               VALUES (?, 'user-0', 1, 1, ?, ?, '["a","b","c","d"]', 1, 'e', 'f', 'b', ?, ?, ?, '2026-01-01', 2.3)""",
            [(i, 1 if i in (1, 4) else None, f"Câu {i}?", source, int(i == 5), "wrong" if i == 5 else None) for i, (source, _) in SOURCES.items()],
        )
        conn.executemany("INSERT INTO change_log (user_id, entity, entity_id, op) VALUES ('user-0', 'question', ?, 'create')", [(str(i),) for i in SOURCES])
        conn.executemany("INSERT INTO study_logs (user_id, subject_id, question_id, mode, is_correct, quality, study_date) VALUES ('user-0', 1, ?, 'quiz', 1, 4, '2026-01-01')", [(i,) for i in SOURCES])
        _fill_the_empty_tables(conn)
    return db_path, backups, {"Authorization": f"Bearer {token}"}


def _fill_the_empty_tables(conn: sqlite3.Connection) -> None:
    """One row of another user in every table that has none: the test must see a table that loses its rows."""
    conn.execute("PRAGMA foreign_keys = OFF")
    for table in _tables(conn):
        if conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]:
            continue
        made_by = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
        allowed = dict(re.findall(r"(\w+) IN \('([^']*)'", made_by))  # the first value a CHECK accepts
        values = {
            name: allowed[name] if name in allowed else "user-x" if name == "user_id" else (1 if kind.upper() in ("INTEGER", "REAL") else "[]" if "json" in name or name == "cards" else "x")
            for _, name, kind, *_ in conn.execute(f'PRAGMA table_info("{table}")')
        }
        conn.execute(f'INSERT INTO "{table}" ({", ".join(values)}) VALUES ({", ".join("?" * len(values))})', list(values.values()))


def _tables(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name != 'schema_version' ORDER BY name")]


def _rows(path: Path, without: tuple[str, ...] = ()) -> dict[str, list[dict]]:
    with closing(sqlite3.connect(path)) as conn:
        conn.row_factory = sqlite3.Row
        return {t: [{k: v for k, v in dict(r).items() if k not in without} for r in conn.execute(f'SELECT * FROM "{t}" ORDER BY rowid')] for t in _tables(conn)}


def _version(path: Path) -> int:
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]


def test_every_row_and_every_old_value_stays(v14) -> None:
    path, backups, _ = v14
    before = _rows(path)
    assert {"review_log", "sync_events", "boss_battles", "boss_answers", "notes", "jobs", "daily_sessions", "ai_config", "ai_usage"} <= before.keys()
    assert all(before.values()), "a table without rows proves nothing"
    assert _version(path) == 14 and "origin" not in before["questions"][0]

    database.init_db()
    assert _version(path) == 15
    assert _rows(path, without=("origin", "dang")) == before
    assert {q["id"]: (q["origin"], q["dang"]) for q in _rows(path)["questions"]} == {i: (origin, "trac_nghiem") for i, (_, origin) in SOURCES.items()}

    saved = [p for p in backups.glob("*.db") if _version(p) == 14]
    assert len(saved) == 1
    assert _rows(saved[0]) == before


def test_a_second_run_changes_nothing(v14) -> None:
    path = v14[0]
    database.init_db()
    with database.db_session(mode="immediate") as conn:
        conn.execute("UPDATE questions SET origin = 'tay', dang = 'tu_go' WHERE id = 1")
    after = _rows(path)
    database.init_db()
    with database.db_session(mode="immediate") as conn:
        database._migration_v15_question_origin(conn)
    assert _rows(path) == after


def test_no_questions_table_is_no_error() -> None:
    with closing(sqlite3.connect(":memory:")) as conn:
        database._migration_v15_question_origin(conn)
        assert conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] == 0


def test_a_failure_in_the_middle_leaves_v14_and_the_next_start_works(v14, monkeypatch: pytest.MonkeyPatch) -> None:
    path = v14[0]
    before = _rows(path)

    def broken(conn: sqlite3.Connection) -> None:
        database._migration_v15_question_origin(conn)
        raise sqlite3.OperationalError("disk I/O error")

    with monkeypatch.context() as failing:
        failing.setattr(database, "MIGRATIONS", [*(m for m in database.MIGRATIONS if m[0] <= 14), (15, "broken", broken)])
        with pytest.raises(sqlite3.OperationalError):
            database.init_db()
    assert _version(path) == 14
    assert _rows(path) == before
    database.init_db()
    assert _version(path) == 15
    assert _rows(path, without=("origin", "dang")) == before


def test_old_questions_are_still_studied_and_the_api_says_where_they_come_from(v14, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(database, "MIGRATIONS", ALL_MIGRATIONS)  # the app of today
    path, _, headers = v14
    database.init_db()
    with TestClient(app, headers=headers) as client:
        def kinds(questions: list[dict]) -> dict[int, tuple[str, str]]:
            assert all("gen_source" in q for q in questions)
            return {q["id"]: (q["origin"], q["dang"]) for q in questions}

        def expected(ids: set[int]) -> dict[int, tuple[str, str]]:
            return {i: (SOURCES[i][1], "trac_nghiem") for i in ids}

        usable = set(SOURCES) - {5}  # 5 was reported
        assert kinds(client.get("/api/practice?subject_id=1&size=50").json()["questions"]) == expected(usable)
        groups = client.get("/api/subjects/1/questions").json()["groups"]
        assert kinds([q for group in groups for level in group["by_difficulty"].values() for q in level]) == expected(usable)
        assert kinds(client.get("/api/subjects/1/flashcards").json()) == expected(usable)
        pulled = client.get("/api/sync/pull?cursor=0").json()["changes"]["questions"]
        assert kinds([q for q in pulled if q["id"] != 5]) == expected(usable)  # the daily clean-up may delete 5 first

        lesson = client.post("/api/subjects/1/sessions/start", json={"count": 2, "mood": "normal", "day_number": 0}).json()
        assert "questions" in lesson, lesson
        assert kinds(lesson["questions"]) == expected({q["id"] for q in lesson["questions"]}) and lesson["questions"]
        first = lesson["questions"][0]["id"]
        reply = client.post(f"/api/questions/{first}/answer", json={"selected_index": 1, "mode": "quiz"})
        assert reply.status_code == 200, reply.text
        assert reply.json()["next_review_date"] > "2026-01-01"
    stored = next(q for q in _rows(path)["questions"] if q["id"] == first)
    assert stored["repetitions"] == 1 and (stored["origin"], stored["dang"]) == (SOURCES[first][1], "trac_nghiem")


@pytest.mark.parametrize("gen_source, origin", [*SOURCES.values(), ("Gemini:x", "ai_cu"), ("", "luat_cu"), (None, "luat_cu")])
def test_the_helper_and_the_migration_agree(gen_source: str | None, origin: str) -> None:
    assert database.question_origin(gen_source) == origin
    if gen_source is None:
        return
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute("CREATE TABLE questions (gen_source TEXT)")
        conn.execute("INSERT INTO questions VALUES (?)", (gen_source,))
        database._migration_v15_question_origin(conn)
        assert conn.execute("SELECT origin FROM questions").fetchone()[0] == origin


def test_a_new_lesson_stores_both_columns(client: TestClient) -> None:
    subject = client.post("/api/subjects", json={"name": "C26", "icon": "📘", "color": "#2F6B46"}).json()["id"]
    with database.db_session(mode="immediate") as conn:
        doc = conn.execute("INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type) VALUES ('user-0', ?, 'c26.md', '/x', 'md')", (subject,)).lastrowid
        conn.execute(
            "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, content) VALUES ('user-0', ?, ?, 0, ?)",
            (subject, doc, "Ribosome là nơi tổng hợp protein từ mRNA theo mã di truyền bộ ba. Ti thể là bào quan tạo năng lượng ATP thông qua hô hấp tế bào."),
        )
    lesson = client.post(f"/api/subjects/{subject}/sessions/start", json={"count": 2, "mood": "normal"}).json()
    assert lesson["questions"]
    with database.db_session() as conn:
        rows = [tuple(r) for r in conn.execute("SELECT gen_source, origin, dang FROM questions WHERE subject_id = ?", (subject,))]
    assert rows and set(rows) == {("offline-fallback", "luat_cu", "trac_nghiem")}, json.dumps(rows)
