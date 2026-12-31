"""CONTRACT C30: look through the questions, add, change, put aside, take back."""

import json
import uuid

import pytest
from test_rule_upload import _questions, _subject, _text, _upload, without_ai  # noqa: F401

from backend.app import config
from backend.app.cleanup import run_cleanup
from backend.app.database import db_session

FOUR = {"dang": "trac_nghiem", "question": "Thủ đô của Việt Nam?", "options": ["Huế", "Hà Nội", "Đà Nẵng", "Cần Thơ"], "correct_index": 1}


def _add(client, subject, **fields):
    return client.post(f"/api/subjects/{subject}/questions", json={"client_id": str(uuid.uuid4()), **FOUR, **fields})


def _review(client, subject, **params) -> dict:
    response = client.get(f"/api/subjects/{subject}/review", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _changes(question_id) -> list[str]:
    with db_session() as conn:
        rows = conn.execute("SELECT op FROM change_log WHERE entity = 'question' AND entity_id = ? ORDER BY rowid", (str(question_id),))
        return [row["op"] for row in rows]


def _give_to_another(question_id) -> None:
    with db_session(mode="immediate") as conn:
        conn.execute("INSERT INTO users (id, username, password_hash) VALUES ('b', 'b', 'x')")
        conn.execute("UPDATE questions SET user_id = 'b' WHERE id = ?", (question_id,))


def test_every_kind_is_shown_in_pages_that_neither_skip_nor_repeat(client):
    subject = _subject(client)
    document = _upload(client, subject, "mau.txt", _text().encode())["result"]["document_id"]
    rows = _questions(subject)
    first = _review(client, subject, limit=7)
    seen, cursor = first["questions"], first["next_cursor"]
    while cursor:
        page = _review(client, subject, limit=7, cursor=cursor)
        seen, cursor = seen + page["questions"], page["next_cursor"]
    assert [q["id"] for q in seen] == [row["id"] for row in rows] and first["total"] == len(rows)
    assert {q["dang"] for q in seen} == {row["dang"] for row in rows}
    assert {(q["origin"], q["state"]) for q in seen} == {("luat", "moi")} and all(q["source_excerpt"] for q in seen)
    assert _review(client, subject, document_id=document)["total"] == len(rows)
    assert _review(client, subject, phan_ids=f"{rows[0]['phan_id']},99")["total"] == sum(row["phan_id"] == rows[0]["phan_id"] for row in rows)
    assert _review(client, subject, document_id=document + 1) == {"questions": [], "total": 0, "next_cursor": None}
    assert client.get(f"/api/subjects/{subject}/review?limit=51").status_code == 422
    assert client.get("/api/subjects/999/review").status_code == 404


@pytest.mark.parametrize("fields, stored, shown", [
    ({}, FOUR["options"], FOUR["options"]),
    ({"dang": "tu_go", "options": ["  Hà Nội "], "correct_index": 3}, ["Hà Nội"], ["Hà Nội"]),
    ({"dang": "lat_the", "options": ["Hà Nội"], "correct_index": 0}, ["Hà Nội"], ["Hà Nội"]),
    ({"dang": "liet_ke", "options": ["đỏ", "vàng", "xanh"]}, ["đỏ; vàng; xanh"], ["đỏ", "vàng", "xanh"]),
])
def test_a_typed_question_is_stored_and_shown(client, fields, stored, shown):
    subject = _subject(client)
    answer = _add(client, subject, explanation="<b>x</b>", **fields)
    assert answer.status_code == 201, answer.text
    made = answer.json()
    assert (made["options"], made["origin"], made["state"], made["explanation"]) == (shown, "tay", "moi", "<b>x</b>")
    (row,) = _questions(subject)
    assert json.loads(row["options_json"]) == stored
    assert (row["flashcard_front"], row["flashcard_back"]) == (row["question"], stored[row["correct_index"]])
    assert _changes(made["id"]) == ["create"] and _review(client, subject)["questions"] == [made]


def test_the_same_click_twice_makes_one_question(client):
    subject, key = _subject(client), str(uuid.uuid4())
    first, second = _add(client, subject, client_id=key), _add(client, subject, client_id=key)
    assert first.json() == second.json() and len(_questions(subject)) == 1


WRONG = [
    {"question": "   "}, {"question": "x" * 501}, {"options": ["a", "b", "c"]}, {"options": ["a", "b", "c", " A. "]},
    {"options": ["a", "b", "c", " "]}, {"options": ["a", "b", "c", "d" * 201]}, {"correct_index": 4}, {"correct_index": -1},
    {"explanation": "x" * 1001}, {"source_excerpt": "x" * 1001},
]


@pytest.mark.parametrize("fields", [
    *WRONG, {"dang": "tu_go", "options": ["a", "b"]}, {"dang": "lat_the", "options": []}, {"dang": "liet_ke", "options": ["a"]},
    {"dang": "liet_ke", "options": ["a"] * 11}, {"dang": "liet_ke", "options": ["a; b", "c"]}, {"dang": "khac"}, {"client_id": "1"}, {"phan_id": 99},
])
def test_a_wrong_question_is_refused(client, fields):
    subject = _subject(client)
    answer = _add(client, subject, **fields)
    assert answer.status_code == 422 and answer.json()["detail"] and answer.json()["code"]
    assert _questions(subject) == []


@pytest.mark.parametrize("fields", WRONG)
def test_a_wrong_change_is_refused_and_changes_nothing(client, fields):
    subject = _subject(client)
    question = _add(client, subject).json()["id"]
    before = _questions(subject)
    assert client.patch(f"/api/questions/{question}", json=fields).status_code == 422
    assert _questions(subject) == before and _changes(question) == ["create"]


def test_a_change_keeps_the_schedule_the_log_and_the_origin(client):
    subject = _subject(client)
    _upload(client, subject, "mau.txt", _text().encode())
    old = next(row for row in _questions(subject) if row["dang"] == "trac_nghiem")
    client.post(f"/api/questions/{old['id']}/answer", json={"selected_index": old["correct_index"]})
    old = next(row for row in _questions(subject) if row["id"] == old["id"])
    choices = ["một", "hai", "ba", "bốn"]
    shown = client.patch(f"/api/questions/{old['id']}", json={"question": "Mới?", "options": choices, "correct_index": 2}).json()
    new = next(row for row in _questions(subject) if row["id"] == old["id"])
    assert (shown["state"], shown["origin"]) == ("da_hoc", "luat")
    assert (new["question"], json.loads(new["options_json"]), new["correct_index"]) == ("Mới?", choices, 2)
    assert (new["flashcard_front"], new["flashcard_back"]) == ("Mới?", "ba")
    text = {"question", "options_json", "correct_index", "flashcard_front", "flashcard_back"}
    assert {k: v for k, v in new.items() if k not in text} == {k: v for k, v in old.items() if k not in text}
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM review_log WHERE question_id = ?", (old["id"],)).fetchone()[0] == 1


def test_cards_with_a_text_of_their_own_keep_it(client):
    subject = _subject(client)
    question = _add(client, subject).json()["id"]
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE questions SET flashcard_front = 'Trước', flashcard_back = 'Sau' WHERE id = ?", (question,))
    client.patch(f"/api/questions/{question}", json={"explanation": "Vì vậy."})
    (row,) = _questions(subject)
    assert (row["flashcard_front"], row["flashcard_back"], row["explanation"]) == ("Trước", "Sau", "Vì vậy.")
    client.patch(f"/api/questions/{question}", json={"correct_index": 0})
    (row,) = _questions(subject)
    assert (row["flashcard_front"], row["flashcard_back"]) == ("Trước", "Huế")


def test_put_aside_leaves_every_place_and_comes_back_unchanged(client):
    subject = _subject(client)
    ids = [_add(client, subject, question=f"Câu {i}?").json()["id"] for i in range(3)]
    before = _questions(subject)
    assert client.post("/api/questions/drop", json={"ids": ids[:2] + ids[:1]}).json() == {"ok": True, "changed": ids[:2]}
    assert client.post("/api/questions/drop", json={"ids": ids[:2]}).json()["changed"] == []
    run_cleanup()  # Nothing is lost at the nightly clean-up.
    assert [q["state"] for q in _review(client, subject)["questions"]] == ["bo", "bo", "moi"]
    lesson = client.post(f"/api/subjects/{subject}/sessions/start", json={"mood": "hyped"}).json()
    assert [q["id"] for q in lesson["questions"]] == ids[2:]
    assert client.post("/api/questions/restore", json={"ids": ids}).json()["changed"] == ids[:2]
    after = _questions(subject)
    assert [{**row, "session_id": None} for row in after] == [{**row, "session_id": None} for row in before]
    assert _changes(ids[0]) == ["create", "update", "update"]


def test_a_reported_question_is_not_taken_back_and_not_shown(client):
    subject = _subject(client)
    question = _add(client, subject).json()["id"]
    client.post(f"/api/questions/{question}/report", json={"reason": "wrong"})
    assert _review(client, subject)["total"] == 0
    for call in ("restore", "drop"):
        assert client.post(f"/api/questions/{call}", json={"ids": [question]}).json()["changed"] == []
    assert _questions(subject)[0]["report_reason"] == "wrong"


def test_all_or_nothing_and_only_the_owner(client):
    subject = _subject(client)
    mine, other = _add(client, subject).json()["id"], _add(client, subject).json()["id"]
    _give_to_another(other)
    before = _questions(subject)
    for call in ("drop", "restore"):
        assert client.post(f"/api/questions/{call}", json={"ids": [mine, other]}).status_code == 404
        for ids in ([], list(range(201)), ["1"]):
            assert client.post(f"/api/questions/{call}", json={"ids": ids}).status_code == 422
    assert client.patch(f"/api/questions/{other}", json={"question": "x"}).status_code == 404
    assert _questions(subject) == before
    assert [q["id"] for q in _review(client, subject)["questions"]] == [mine]
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE subjects SET user_id = 'b' WHERE id = ?", (subject,))
    assert _add(client, subject).status_code == 404


def test_a_part_gives_the_question_its_chapter_and_the_account_has_a_limit(client, monkeypatch):
    subject = _subject(client)
    _upload(client, subject, "mau.txt", _text().encode())
    row = _questions(subject)[0]
    made = _add(client, subject, phan_id=row["phan_id"], source_excerpt=row["source_excerpt"]).json()
    new = _questions(subject)[-1]
    assert (made["phan_id"], new["chunk_id"]) == (row["phan_id"], row["chunk_id"])
    assert _add(client, _subject(client, "Khác"), phan_id=row["phan_id"]).status_code == 422
    monkeypatch.setattr(config, "MAX_QUESTIONS_PER_USER", len(_questions(subject)))
    assert (_add(client, subject).status_code, _add(client, subject).json()["code"]) == (409, "QUOTA_EXCEEDED")
