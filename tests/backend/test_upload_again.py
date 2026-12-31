"""CONTRACT C10: what counts as the same upload, and what the files are called."""
import asyncio
import hashlib
import uuid
from pathlib import Path

import pytest
from material import material

from backend.app import config, database, jobs
from backend.app.database import db_session
from backend.app.parser import stored_name

NAME = "kiến thức lập trình hướng đối tượng oop.txt"


@pytest.fixture(autouse=True)
def without_ai(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AI_ENABLED", False)
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "again.db")
    monkeypatch.setattr(jobs.worker, "start", lambda: None)  # The tests run each job themselves.


@pytest.fixture
def subject(client):
    return client.post("/api/subjects", json={"name": "Thêm lại"}).json()["id"]


def _send(client, subject, content, name=NAME, upload_id=None):
    res = client.post("/api/uploads", files={"file": (name, content, "text/plain")},
                      data={"subject_id": subject, "upload_id": upload_id or str(uuid.uuid4()), "sha256": hashlib.sha256(content).hexdigest()})
    assert res.status_code == 202, res.text
    return res.json()


def _run(client, sent):
    asyncio.run(jobs.execute_job(sent["job_id"]))
    return client.get(f"/api/jobs/{sent['job_id']}").json()


def _questions(subject):
    with db_session() as conn:
        return [dict(r) for r in conn.execute("SELECT id, question, chunk_id, phan_id FROM questions WHERE subject_id = ? ORDER BY id", (subject,))]


def test_a_failed_file_is_read_again(client, subject):
    first = _send(client, subject, b"  \n ")
    assert _run(client, first)["status"] == "failed"
    again = _send(client, subject, b"  \n ")
    assert again["job_id"] != first["job_id"] and again["status"] == "received"
    now = _run(client, again)
    assert now["status"] == "failed" and now["error"]["code"] == "EMPTY_CONTENT" and now["error"]["detail"]


def test_the_same_request_twice_is_one_job_even_when_it_failed(client, subject):
    upload = str(uuid.uuid4())
    first = _send(client, subject, b"  \n ", upload_id=upload)
    _run(client, first)
    assert _send(client, subject, b"  \n ", upload_id=upload) == {"job_id": first["job_id"], "status": "failed"}


def test_a_document_that_is_there_is_not_read_twice(client, subject):
    content = material().read_bytes()
    first = _send(client, subject, content)
    assert _send(client, subject, content)["job_id"] == first["job_id"]  # still waiting
    assert _run(client, first)["status"] == "ready"
    assert _send(client, subject, content) == {"job_id": first["job_id"], "status": "ready"}
    assert len(client.get(f"/api/subjects/{subject}/documents").json()) == 1


def test_a_deleted_document_comes_back_and_its_questions_are_not_doubled(client, subject):
    content = material().read_bytes()
    first = _send(client, subject, content)
    _run(client, first)
    before = _questions(subject)
    assert before
    document = client.get(f"/api/subjects/{subject}/documents").json()[0]["id"]
    assert client.delete(f"/api/documents/{document}?subject_id={subject}").status_code == 200
    assert all(q["chunk_id"] is None and q["phan_id"] is None for q in _questions(subject))

    again = _send(client, subject, content)
    assert again["job_id"] != first["job_id"]
    assert _run(client, again)["status"] == "ready"
    after = _questions(subject)
    assert [(q["id"], q["question"]) for q in after] == [(q["id"], q["question"]) for q in before]
    assert all(q["chunk_id"] and q["phan_id"] for q in after)
    assert len(client.get(f"/api/subjects/{subject}/documents").json()) == 1


def _delete_and_add_again(client, subject, content):
    document = client.get(f"/api/subjects/{subject}/documents").json()[0]["id"]
    assert client.delete(f"/api/documents/{document}?subject_id={subject}").status_code == 200
    assert _run(client, _send(client, subject, content))["status"] == "ready"


def test_a_question_the_student_changed_altogether_is_taken_back_too(client, subject):
    content = material().read_bytes()
    _run(client, _send(client, subject, content))
    before = [q["id"] for q in _questions(subject)]
    with db_session() as conn:
        conn.execute("UPDATE questions SET question = 'Đã sửa', source_excerpt = 'Đã sửa', ease_factor = 1.7 WHERE id = ?", (before[3],))
    _delete_and_add_again(client, subject, content)
    after = _questions(subject)
    assert [q["id"] for q in after] == before and all(q["phan_id"] for q in after)
    with db_session() as conn:
        assert tuple(conn.execute("SELECT question, ease_factor FROM questions WHERE id = ?", (before[3],)).fetchone()) == ("Đã sửa", 1.7)


def test_a_question_that_was_not_there_is_added(client, subject):
    content = material().read_bytes()
    _run(client, _send(client, subject, content))
    before = _questions(subject)
    with db_session() as conn:
        conn.execute("DELETE FROM questions WHERE id = ?", (before[0]["id"],))
    _delete_and_add_again(client, subject, content)
    after = _questions(subject)
    assert sorted(q["question"] for q in after) == sorted(q["question"] for q in before)
    assert {q["id"] for q in before[1:]} < {q["id"] for q in after}


def test_two_files_nearly_the_same_each_take_back_their_own(client, subject):
    one = material().read_bytes()
    two = one + b"\n\nRevised in December for the second group of students.\n"
    _run(client, _send(client, subject, one, "a.txt"))
    of_one = {q["id"] for q in _questions(subject)}
    _run(client, _send(client, subject, two, "b.txt"))
    of_two = {q["id"] for q in _questions(subject)} - of_one
    with db_session() as conn:
        conn.execute("UPDATE questions SET question = 'Đã sửa' WHERE id = ?", (min(of_two),))
    for document in client.get(f"/api/subjects/{subject}/documents").json():
        client.delete(f"/api/documents/{document['id']}?subject_id={subject}")
    _run(client, _send(client, subject, two, "b.txt"))
    assert {q["id"] for q in _questions(subject) if q["phan_id"]} == of_two
    _run(client, _send(client, subject, one, "a.txt"))
    assert {q["id"] for q in _questions(subject) if q["phan_id"]} == of_one | of_two == {q["id"] for q in _questions(subject)}


def test_a_full_account_takes_its_own_questions_back(client, subject, monkeypatch):
    content = material().read_bytes()
    _run(client, _send(client, subject, content))
    before = [q["id"] for q in _questions(subject)]
    monkeypatch.setattr(jobs, "MAX_QUESTIONS_PER_USER", len(before))
    _delete_and_add_again(client, subject, content)
    after = _questions(subject)
    assert [q["id"] for q in after] == before and all(q["phan_id"] for q in after)


def test_a_job_that_failed_after_its_document_was_stored_goes_on_with_it(client, subject):
    content = material().read_bytes()
    first = _send(client, subject, content)
    _run(client, first)
    with db_session() as conn:
        conn.execute("UPDATE jobs SET status = 'failed', error_code = 'X' WHERE id = ?", (first["job_id"],))
    assert _send(client, subject, content) == {"job_id": first["job_id"], "status": "received"}
    assert _run(client, first)["status"] == "ready"
    assert len(client.get(f"/api/subjects/{subject}/documents").json()) == 1


def test_a_vietnamese_name_is_shown_as_it_is_and_plain_on_the_disk(client, subject):
    _run(client, _send(client, subject, material().read_bytes()))
    document = client.get(f"/api/subjects/{subject}/documents").json()[0]
    assert document["filename"] == NAME
    with db_session() as conn:
        path = conn.execute("SELECT stored_path FROM documents WHERE id = ?", (document["id"],)).fetchone()[0]
    assert Path(path).name.split("_", 1)[1] == "kien_thuc_lap_trinh_huong_doi_tuong_oop.txt" and Path(path).exists()


@pytest.mark.parametrize("given, end", [
    ("Đề cương Ôn tập (1).PDF", "_De_cuong_On_tap_1.pdf"), ("数学.docx", "_tai_lieu.docx"),
    ("../../a b.md", "_a_b.md"), ("x" * 300 + ".txt", "_" + "x" * 60 + ".txt"),
])
def test_names_on_the_disk(given, end):
    assert stored_name(given).endswith(end) and stored_name(given).isascii() and stored_name(given) != stored_name(given)
