"""A daily session counts each question once: the first answer decides accuracy."""

import pytest

from backend.app import database
from tests.backend.test_daylock import _create_user_client, _seed_subject_with_doc


@pytest.fixture(autouse=True)
def tables():
    database.init_db()


def _start(client, subj_id):
    res = client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 2})
    assert res.status_code == 200, res.text
    return res.json()


def _answer(client, question, session_id, correct):
    index = question["correct_index"]
    if not correct:
        index = (index + 1) % len(question["options"])
    res = client.post(
        f"/api/questions/{question['id']}/answer",
        json={"mode": "quiz", "selected_index": index, "session_id": session_id},
    )
    assert res.status_code == 200, res.text


def _session(client, subj_id):
    return client.get(f"/api/subjects/{subj_id}/path").json()["sessions"][0]


def test_retry_in_same_session_does_not_count_again():
    from backend.app.main import app

    client = _create_user_client(app, "u-count-retry", "count_retry")
    subj_id = _seed_subject_with_doc(client, "u-count-retry")
    data = _start(client, subj_id)
    first = data["questions"][0]
    sid = data["session"]["id"]

    _answer(client, first, sid, correct=False)
    _answer(client, first, sid, correct=True)

    sess = _session(client, subj_id)
    assert (sess["completed_questions"], sess["correct_count"]) == (1, 0)
    assert sess["status"] == "active"


def test_replaying_a_finished_day_keeps_its_accuracy():
    from backend.app.main import app

    client = _create_user_client(app, "u-count-replay", "count_replay")
    subj_id = _seed_subject_with_doc(client, "u-count-replay")
    data = _start(client, subj_id)
    sid = data["session"]["id"]
    for i, q in enumerate(data["questions"]):
        _answer(client, q, sid, correct=i != 0)
    total = len(data["questions"])
    assert _session(client, subj_id)["correct_count"] == total - 1

    for q in data["questions"]:
        _answer(client, q, sid, correct=True)

    sess = _session(client, subj_id)
    assert (sess["completed_questions"], sess["correct_count"]) == (total, total - 1)
