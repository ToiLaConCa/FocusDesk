"""docs/UI_DATA.md says which field each number on screen comes from: every field named there is really in the reply."""

import re
from pathlib import Path

import pytest

from tests.backend.test_progress_page import (  # noqa: F401
    ACCOUNT,
    TODAY,
    _activity,
    _chunk,
    _question,
    _subject,
    client,
)

DOC = Path(__file__).parents[2] / "docs" / "UI_DATA.md"
CALL = re.compile(r"`GET (/[\w{}/]+)` → ((?:`[\w.\[\]]+`(?:, )?)+)")


def _named_fields() -> list[tuple[str, str]]:
    screens = [part for part in DOC.read_text(encoding="utf-8").split("\n## ") if "chưa vào bản chính, nhánh" not in part.split("\n")[0]]
    calls = [call for screen in screens for call in CALL.findall(screen)]
    return sorted({(path, field) for path, fields in calls for field in re.findall(r"`([^`]+)`", fields)})


def _look_up(reply, field: str):
    for step in filter(None, re.split(r"\.|(\[\])", field)):
        reply = reply[0] if step == "[]" else reply[step]
    return reply


def test_the_document_names_fields_of_every_screen():
    assert {path for path, _ in _named_fields()} >= {"/bootstrap", "/game", "/progress", "/subjects", "/subjects/{id}/flashcards"}


@pytest.fixture
def replies(client):  # noqa: F811
    from backend.app.database import db_session

    with db_session() as conn:
        subject = _subject(conn)
        for i in range(5):
            _question(conn, subject, f"Câu {i}?", chunk_id=_chunk(conn, subject, "Cây"), wrong_count=1, last_result=0)
        _activity(conn, subject, TODAY.isoformat(), right=3, wrong=2)
        conn.execute(
            "INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions) VALUES (?, ?, 0, date('now'), 5)",
            (ACCOUNT["id"], subject),
        )

    def get(path: str):
        url = "/api" + path.replace("{id}", str(subject)) + (f"?subject_id={subject}" if path == "/boss" else "")
        reply = client.get(url)
        assert reply.status_code == 200, (url, reply.text)
        return reply.json()

    return get


def test_every_field_named_is_in_the_reply(replies):
    missing = []
    for path, field in _named_fields():
        try:
            _look_up(replies(path), field)
        except (KeyError, IndexError, TypeError) as err:
            missing.append(f"GET {path} {field}: {err!r}")
    assert missing == []
