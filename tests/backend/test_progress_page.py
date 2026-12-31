"""GET /api/progress: the numbers of the progress page (docs/CONTRACT.md C21)."""

import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.app.auth import generate_token, get_token_expiration, hash_token
from backend.app.database import db_session, init_db
from backend.app.main import app

TODAY = date.today()
ACCOUNT = {"id": ""}


def _account(conn) -> str:
    user_id = f"progress-{uuid.uuid4().hex}"
    conn.execute("INSERT INTO users (id, username, password_hash) VALUES (?, ?, 'x')", (user_id, user_id))
    return user_id


@pytest.fixture
def client(monkeypatch):
    """Signed in as an account of its own: the other tests share user-0, its numbers and its limit of subjects."""
    token = generate_token()
    init_db()
    with db_session() as conn:
        monkeypatch.setitem(ACCOUNT, "id", _account(conn))
        conn.execute(
            "INSERT INTO auth_tokens (id, user_id, token_hash, device_name, expires_at) VALUES (?, ?, ?, 'test', ?)",
            (str(uuid.uuid4()), ACCOUNT["id"], hash_token(token), get_token_expiration()),
        )
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as signed_in:
        yield signed_in


def _day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def _subject(conn, user_id: str | None = None, name: str = "DSA") -> int:
    return conn.execute("INSERT INTO subjects (user_id, name) VALUES (?, ?)", (user_id or ACCOUNT["id"], name)).lastrowid


def _chunk(conn, subject_id: int, chapter: str, user_id: str | None = None) -> int:
    user_id = user_id or ACCOUNT["id"]
    doc = conn.execute(
        "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type) VALUES (?, ?, 'a.md', 'a.md', 'md')",
        (user_id, subject_id),
    ).lastrowid
    return conn.execute(
        "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, content, chapter) VALUES (?, ?, ?, 0, 'x', ?)",
        (user_id, subject_id, doc, chapter),
    ).lastrowid


def _question(conn, subject_id: int, text: str = "Câu?", user_id: str | None = None, **values) -> int:
    question_id = conn.execute(
        """INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front,
                                  flashcard_back, chunk_id, repetitions, is_reported, next_review_date, last_result, wrong_count)
           VALUES (?, ?, ?, '[]', 0, '', '', '', ?, ?, ?, ?, ?, ?)""",
        (user_id or ACCOUNT["id"], subject_id, text, values.get("chunk_id"), values.get("repetitions", 0), values.get("is_reported", 0),
         values.get("next_review_date", _day(0)), values.get("last_result"), values.get("wrong_count", 0)),
    ).lastrowid
    return question_id


def _answer(conn, subject_id: int, question_id: int, result: str, day: str, user_id: str | None = None, quality: int = 4) -> None:
    conn.execute(
        """INSERT INTO review_log (event_id, user_id, subject_id, question_id, result, mode, format, quality, local_date, answered_at, source)
           VALUES (lower(hex(randomblob(16))), ?, ?, ?, ?, 'daily', 'quiz', ?, ?, ? || 'T05:00:00+00:00', 'live')""",
        (user_id or ACCOUNT["id"], subject_id, question_id, result, quality, day, day),
    )


def _remembered(conn, subject_id: int, text: str = "Câu?", **values) -> int:
    """Right three times running, the last time 6 days after the one before it."""
    question_id = _question(conn, subject_id, text, repetitions=3, **values)
    for offset in (-7, -6, 0):
        _answer(conn, subject_id, question_id, "correct", _day(offset))
    return question_id


def _activity(conn, subject_id: int, day: str, right: int = 0, wrong: int = 0, kind: str = "answer") -> None:
    conn.executemany(
        """INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date)
           VALUES (lower(hex(randomblob(16))), ?, ?, ?, ?, ?)""",
        [(ACCOUNT["id"], subject_id, kind, int(i < right), day) for i in range(right + wrong)],
    )


def test_known_percent_is_rounded_like_on_home(client):
    with db_session() as conn:
        subject = _subject(conn)
        _remembered(conn, subject)
        for _ in range(7):
            _question(conn, subject)
    assert _progress(client)["subjects"][0]["known_pct"] == 13  # 12.5: a half goes up.


def test_questions_without_a_chapter_come_last(client):
    with db_session() as conn:
        subject = _subject(conn)
        for chapter in ("", "Chương 1", "Chương 2"):
            _question(conn, subject, chunk_id=_chunk(conn, subject, chapter))
    assert [c["name"] for c in _progress(client)["subjects"][0]["chapters"]] == ["Chương 1", "Chương 2", "Khác"]


def _progress(client) -> dict:
    res = client.get("/api/progress")
    assert res.status_code == 200, res.text
    return res.json()


def test_known_pct_and_chapters_count_learnt_questions(client):
    with db_session() as conn:
        sid = _subject(conn)
        first, second = _chunk(conn, sid, "Big-O"), _chunk(conn, sid, "Heap")
        _remembered(conn, sid, chunk_id=second)
        _remembered(conn, sid, chunk_id=first)
        _question(conn, sid, chunk_id=first, repetitions=1)
        _remembered(conn, sid, chunk_id=first, is_reported=1)
        _question(conn, sid)
        empty = _subject(conn, name="PPCS")
    subjects = {s["id"]: s for s in _progress(client)["subjects"]}
    assert subjects[sid]["known_pct"] == 50
    assert subjects[sid]["chapters"] == [
        {"name": "Big-O", "known": 1, "learning": 1, "total": 2},
        {"name": "Heap", "known": 1, "learning": 0, "total": 1},
        {"name": "Khác", "known": 0, "learning": 0, "total": 1},
    ]
    assert subjects[empty]["known_pct"] == 0
    assert subjects[empty]["chapters"] == []
    assert subjects[empty]["learning_questions"] == 0


def test_learning_counts_questions_answered_right_once_and_not_known_yet(client):
    with db_session() as conn:
        sid = _subject(conn)
        chunk = _chunk(conn, sid, "Big-O")
        _question(conn, sid, chunk_id=chunk, repetitions=1, last_result="correct")
        _question(conn, sid, repetitions=1, last_result="correct")
        _question(conn, sid, chunk_id=chunk, repetitions=0, last_result="wrong", wrong_count=1)
        _remembered(conn, sid, chunk_id=chunk, last_result="correct")
        _question(conn, sid, chunk_id=chunk, repetitions=1, last_result="correct", is_reported=1)
        _question(conn, sid, chunk_id=chunk)
        stranger = _account(conn)
        other = _subject(conn, user_id=stranger)
        _question(conn, other, user_id=stranger, repetitions=1, last_result="correct")
    (subject,) = _progress(client)["subjects"]
    assert (subject["mastered_questions"], subject["learning_questions"], subject["total_questions"]) == (1, 2, 5)
    assert subject["chapters"] == [
        {"name": "Big-O", "known": 1, "learning": 1, "total": 4},
        {"name": "Khác", "known": 0, "learning": 1, "total": 1},
    ]


@pytest.mark.parametrize(("repetitions", "reviews", "remembered"), [
    (3, [(-7, 4), (-6, 4), (0, 4)], True),
    (3, [(-7, 4), (-6, 4), (0, 5)], True),
    (2, [(-6, 4), (0, 4)], False),  # right twice only
    (3, [(-7, 4), (-5, 4), (0, 4)], False),  # 5 days
    (3, [(-7, 4), (-6, 4), (0, 3)], False),  # right, but a guess
    (0, [(-20, 4), (-14, 4), (-7, 4), (0, 1)], False),  # a wrong answer takes it away at once
    (3, [(0, 4), (-7, 4), (-6, 4)], True),  # arrived in another order
    (3, [(0, 4)], False),
    (3, [], False),
])
def test_what_remembered_means(client, repetitions, reviews, remembered):
    with db_session() as conn:
        sid = _subject(conn)
        qid = _question(conn, sid, repetitions=repetitions, wrong_count=1)
        for offset, quality in reviews:
            _answer(conn, sid, qid, "correct" if quality >= 3 else "wrong", _day(offset), quality=quality)
    (subject,) = _progress(client)["subjects"]
    assert subject["mastered_questions"] == subject["chapters"][0]["known"] == int(remembered)
    assert subject["learning_questions"] == int(repetitions > 0 and not remembered)
    assert next(s for s in client.get("/api/subjects").json() if s["id"] == sid)["mastered_count"] == int(remembered)
    assert len(_progress(client)["often_wrong"]) == int(not remembered)


def test_practice_before_the_due_date_does_not_make_a_question_forgotten(client):
    """The answers of a month through the API: right on days 0, 1, 7 (remembered), practised on day 8, wrong on day 22."""
    with db_session() as conn:
        sid = _subject(conn)
        qid = _question(conn, sid)
        conn.execute("UPDATE questions SET options_json = '[\"a\",\"b\"]' WHERE id = ?", (qid,))

    def answer(offset: int, index: int) -> int:
        day = _day(offset)
        event = {"event_id": str(uuid.uuid4()), "type": "answer", "client_ts": f"{day}T05:00:00Z",
                 "payload": {"question_id": qid, "selected_index": index, "confidence": "sure", "local_date": day, "local_hour": 12}}
        assert client.post("/api/sync/push", json={"device_id": "d", "events": [event]}).json()["rejected"] == []
        return _progress(client)["subjects"][0]["mastered_questions"]

    assert [answer(-30, 0), answer(-29, 0), answer(-23, 0)] == [0, 0, 1]
    assert answer(-22, 0) == 1
    assert answer(-8, 1) == 0


def test_due_7d_counts_studied_questions_and_puts_late_ones_on_today(client):
    with db_session() as conn:
        sid = _subject(conn)
        for offset in (-9, 0, 2, 6, 7):
            _question(conn, sid, next_review_date=_day(offset), last_result="correct")
        _question(conn, sid, next_review_date=_day(0))  # Never answered: nothing to review yet.
        _question(conn, sid, next_review_date=_day(1), last_result="wrong", is_reported=1)
    assert _progress(client)["due_7d"] == [
        {"date": _day(i), "count": count} for i, count in enumerate([2, 0, 1, 0, 0, 0, 1])
    ]


def test_often_wrong_lists_the_three_worst_not_yet_learnt(client):
    with db_session() as conn:
        sid = _subject(conn)
        ids = [_question(conn, sid, f"Q{n}", wrong_count=n) for n in range(5)]
        _remembered(conn, sid, "Đã thuộc", wrong_count=9)
        _question(conn, sid, "Đã báo lỗi", wrong_count=9, is_reported=1)
    assert _progress(client)["often_wrong"] == [
        {"question_id": ids[n], "subject_id": sid, "question": f"Q{n}", "wrong_count": n} for n in (4, 3, 2)
    ]


def test_accuracy_7d_uses_the_last_seven_days(client):
    assert _progress(client)["accuracy_7d"] is None
    with db_session() as conn:
        sid = _subject(conn)
        qid = _question(conn, sid)
        for result, offset in (("correct", 0), ("correct", -6), ("dont_know", -3), ("wrong", -7)):
            _answer(conn, sid, qid, result, _day(offset))
    assert _progress(client)["accuracy_7d"] == 67


def test_nothing_of_another_account_is_counted(client):
    before = _progress(client)
    with db_session() as conn:
        other = _account(conn)
        sid = _subject(conn, other, "Của B")
        chunk = _chunk(conn, sid, "Chương B", other)
        qid = _question(conn, sid, "Câu của B", other, chunk_id=chunk, wrong_count=5, last_result="wrong",
                        next_review_date=_day(0))
        _answer(conn, sid, qid, "wrong", _day(0), other)
    assert _progress(client) == before


def test_accuracy_counts_every_answer_ever_given(client):
    """study_logs loses its rows after 180 days (cleanup.py): the percent must not change that day."""
    with db_session() as conn:
        sid, other = _subject(conn), _subject(conn, name="PPCS")
        _activity(conn, sid, _day(-400), right=1, wrong=2)
        _activity(conn, sid, _day(0), right=5)
        _activity(conn, sid, _day(0), right=1, kind="boss_bonus")  # EXP of a battle, not an answer
        _activity(conn, other, _day(0), wrong=1)
    subjects = {s["id"]: s for s in _progress(client)["subjects"]}
    assert (subjects[sid]["correct_attempts"], subjects[sid]["total_attempts"], subjects[sid]["accuracy_pct"]) == (6, 8, 75.0)
    assert (subjects[other]["total_attempts"], subjects[other]["accuracy_pct"]) == (1, 0)
