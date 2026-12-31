"""Tests for C20 document delete subject_id check and SRS 36500-day interval cap."""

import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.database import db_session
from backend.app.srs import sm2_update

_created: list[int] = []


@pytest.fixture(autouse=True)
def _delete_subjects(client: TestClient):
    """The whole suite shares one account: 30 subjects at most, and other tests expect a change log of one page."""
    with db_session() as conn:
        last = conn.execute("SELECT COALESCE(MAX(seq), 0) FROM change_log").fetchone()[0]
    yield
    while _created:
        client.delete(f"/api/subjects/{_created.pop()}")
    with db_session() as conn:
        conn.execute("DELETE FROM change_log WHERE seq > ?", (last,))


def _create_subject(client: TestClient, name: str) -> int:
    res = client.post("/api/subjects", json={"name": name, "color": "#2F6B46", "icon": "📘"})
    assert res.status_code == 200, res.text
    _created.append(int(res.json()["id"]))
    return _created[-1]


def _upload_doc(client: TestClient, subject_id: int, filename: str = "notes.md") -> int:
    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": (filename, b"# Title\n\nContent for testing subject scope.", "text/markdown")},
    )
    assert res.status_code == 200, res.text
    return int(res.json()["id"])


def test_delete_document_requires_subject_id(client: TestClient) -> None:
    subj_a = _create_subject(client, "Môn A")
    doc_id = _upload_doc(client, subj_a, "a.md")

    with db_session() as conn:
        row = conn.execute("SELECT stored_path FROM documents WHERE id = ?", (doc_id,)).fetchone()
        assert row is not None
        stored_path = row["stored_path"]

    res = client.delete(f"/api/documents/{doc_id}")
    assert res.status_code == 422

    with db_session() as conn:
        still_there = conn.execute("SELECT id FROM documents WHERE id = ?", (doc_id,)).fetchone()
        assert still_there is not None
    assert Path(stored_path).exists()


def test_delete_document_mismatch_subject_returns_404_and_keeps_row_and_file(client: TestClient) -> None:
    subj_a = _create_subject(client, "Môn A")
    subj_b = _create_subject(client, "Môn B")
    doc_id = _upload_doc(client, subj_a, "a.md")

    with db_session() as conn:
        row = conn.execute("SELECT stored_path FROM documents WHERE id = ?", (doc_id,)).fetchone()
        assert row is not None
        stored_path = row["stored_path"]

    mismatch_res = client.delete(f"/api/documents/{doc_id}", params={"subject_id": subj_b})
    assert mismatch_res.status_code == 404

    with db_session() as conn:
        still_there = conn.execute("SELECT id FROM documents WHERE id = ?", (doc_id,)).fetchone()
        assert still_there is not None
    assert Path(stored_path).exists()

    ok_res = client.delete(f"/api/documents/{doc_id}", params={"subject_id": subj_a})
    assert ok_res.status_code == 200
    assert ok_res.json() == {"ok": True}

    with db_session() as conn:
        gone = conn.execute("SELECT id FROM documents WHERE id = ?", (doc_id,)).fetchone()
        assert gone is None
    assert not Path(stored_path).exists()


def test_srs_caps_interval_at_36500_days() -> None:
    reps, interval, ef, next_date = sm2_update(5, 30, 30000, 2.5, "2026-12-23")
    assert reps == 31
    assert interval == 36500
    assert ef > 2.5
    assert next_date == (date(2026, 12, 23) + timedelta(days=36500)).isoformat()

    reps2, interval2, _, next_date2 = sm2_update(5, 40, 36500, 3.0, "2026-12-23")
    assert reps2 == 41
    assert interval2 == 36500
    assert next_date2 == (date(2026, 12, 23) + timedelta(days=36500)).isoformat()

    lapse = sm2_update(1, 40, 36500, 2.6, "2026-12-23")
    assert lapse == (0, 1, 2.6, "2026-12-24")


def test_sync_push_60_correct_answers_in_a_row_all_accepted(client: TestClient) -> None:
    subj_id = _create_subject(client, "Interval Cap")
    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            INSERT INTO questions (
                user_id, subject_id, question, options_json, correct_index,
                explanation, flashcard_front, flashcard_back,
                repetitions, interval_days, ease_factor, gen_source, next_review_date
            )
            VALUES ('user-0', ?, 'Q?', '["A", "B"]', 0, 'Exp', 'F', 'B', 40, 36000, 2.5, 'offline', '2020-01-01')
            """,
            (subj_id,),
        )
        q_id = int(cur.lastrowid)

    local_now = datetime.now().astimezone()
    today_str = local_now.date().isoformat()
    base_utc = datetime.now(UTC) - timedelta(seconds=120)

    events = []
    event_ids = []
    for i in range(60):
        eid = f"cap60-{i}-{uuid.uuid4()}"
        event_ids.append(eid)
        events.append(
            {
                "event_id": eid,
                "type": "answer",
                "payload": {
                    "question_id": q_id,
                    "mode": "quiz",
                    "selected_index": 0,
                    "confidence": "sure",
                    "local_date": today_str,
                    "local_hour": local_now.hour,
                },
                "client_ts": (base_utc + timedelta(seconds=i)).isoformat().replace("+00:00", "Z"),
            }
        )

    res = client.post(
        "/api/sync/push",
        json={"device_id": "cap-test-device", "events": events},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["rejected"] == []
    assert body["accepted"] == event_ids

    results = body["results"]
    assert all(results[eid]["interval_days"] <= 36500 for eid in event_ids)
    assert results[event_ids[-1]]["interval_days"] == 36500
    expected_next = (date.fromisoformat(today_str) + timedelta(days=36500)).isoformat()
    assert results[event_ids[-1]]["next_review_date"] == expected_next

    with db_session() as conn:
        row = conn.execute(
            "SELECT repetitions, interval_days, next_review_date FROM questions WHERE id = ?",
            (q_id,),
        ).fetchone()
        assert row is not None
        assert row["repetitions"] == 41  # the other 59 came before the due date: practice
        assert row["interval_days"] == 36500
        assert row["next_review_date"] == expected_next
