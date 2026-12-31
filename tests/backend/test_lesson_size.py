"""CONTRACT C38: how many questions a lesson has."""

import sqlite3

import pytest
from desktop_app import data_of, server
from test_migration_v15 import ALL_MIGRATIONS, _rows, _version, v14  # noqa: F401
from test_migration_v16 import v15  # noqa: F401

from backend.app import database
from backend.app.logic.daily import lesson_sizes, select_daily_questions


def test_the_moods_keep_their_proportions():
    assert lesson_sizes() == {"tired": 8, "normal": 12, "hyped": 16}
    assert lesson_sizes(3) == {"tired": 2, "normal": 3, "hyped": 4} and lesson_sizes(30) == {"tired": 20, "normal": 30, "hyped": 40}
    for normal in range(3, 31):
        sizes = lesson_sizes(normal)
        assert sizes["normal"] == normal and 0 < sizes["tired"] < normal < sizes["hyped"]


@pytest.mark.parametrize("due", [0, 50])
def test_a_lesson_has_that_many(due):
    bank = [{"id": i, "question": f"q{i}", "next_review_date": "2026-01-01", "repetitions": 1, "last_result": 1, "has_study_log": i <= due} for i in range(1, 101)]
    for mood, size in lesson_sizes(5).items():
        assert len(select_daily_questions(bank, mood=mood, today="2026-02-01", normal_size=5).questions) == size


def test_it_is_kept_and_told_in_both_places(tmp_path):
    home = tmp_path / "du-lieu"
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        assert call("GET", "/api/bootstrap")[1]["lesson_sizes"] == {"tired": 8, "normal": 12, "hyped": 16}
        assert call("PUT", "/api/settings", {"lesson_size": 6})[0] == 200
        assert call("PUT", "/api/settings", {"sound_on": False})[0] == 200
        assert [call("PUT", "/api/settings", {"lesson_size": bad})[0] for bad in (2, 31, "x")] == [422] * 3
    with server(home) as call:
        boot = call("GET", "/api/bootstrap")[1]
        assert boot["lesson_size"] == 6 and boot["lesson_sizes"] == {"tired": 4, "normal": 6, "hyped": 8}


def test_a_lesson_that_is_opened_has_the_size_that_was_planned(tmp_path):
    home = tmp_path / "du-lieu"
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        subject = call("POST", "/api/subjects", {"name": "Cỡ bài"})[1]["id"]
        with sqlite3.connect(data_of(home) / "moodlearn.db") as conn:
            document = conn.execute("INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type) VALUES ('user-0', ?, 'a.txt', 'a.txt', 'txt')", (subject,)).lastrowid
            conn.execute("INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, content) VALUES ('user-0', ?, ?, 0, 'x')", (subject, document))
            for i in range(40):
                conn.execute(
                    """
                    INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, dang)
                    VALUES ('user-0', ?, ?, '["a","b","c","d"]', 0, 'x', 'x', 'x', 'trac_nghiem')
                    """,
                    (subject, f"Câu số {i}?"))
        assert call("PUT", "/api/settings", {"lesson_size": 5})[0] == 200
        assert call("GET", "/api/bootstrap")[1]["daily_plan"]["by_subject"][str(subject)] == {"tired": 3, "normal": 5, "hyped": 7}
        status, started = call("POST", f"/api/subjects/{subject}/sessions/start", {"mood": "hyped"})
        assert status == 200, started
        assert len(started["questions"]) == 7


def test_every_row_stays_and_a_failure_in_the_middle_leaves_v19(v15, monkeypatch):  # noqa: F811
    path = v15[0]
    monkeypatch.setattr(database, "MIGRATIONS", ALL_MIGRATIONS[:19])
    database.init_db()
    before = _rows(path)

    def broken(conn):
        database._migration_v20_lesson_size(conn)
        raise RuntimeError("power cut")
    monkeypatch.setattr(database, "MIGRATIONS", [*ALL_MIGRATIONS[:19], (20, "broken", broken)])
    with pytest.raises(RuntimeError):
        database.init_db()
    assert _version(path) == 19 and _rows(path) == before
    monkeypatch.setattr(database, "MIGRATIONS", ALL_MIGRATIONS[:20])
    for _ in range(2):
        database.init_db()
        assert _version(path) == 20 and _rows(path, without=("lesson_size",)) == before
    assert {row["lesson_size"] for row in _rows(path)["user_settings"]} == {12}
