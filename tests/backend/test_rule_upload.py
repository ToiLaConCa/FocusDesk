"""CONTRACT C27: a dropped file gives its questions through the rule generator, in the background."""

import asyncio
import hashlib
import io
import json
import time
import uuid
import zipfile

import docx
import httpx
import pytest
from material import material, materials

from backend.app import config, database, jobs, parser
from backend.app.database import db_session
from backend.app.logic import rule_questions
from backend.app.main import app

SCAN = "Gần như không có chữ để đọc. Nếu là PDF ảnh quét thì cần nhận dạng chữ (OCR) trước."


@pytest.fixture(autouse=True)
def without_ai(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AI_ENABLED", False)
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "rules.db")
    monkeypatch.setattr(jobs.worker, "start", lambda: None)  # The tests run each job themselves.


def _subject(client, name="Sinh học"):
    return client.post("/api/subjects", json={"name": name, "icon": "📘", "color": "#2F6B46"}).json()["id"]


def _send(client, subject, name, content) -> str:
    response = client.post("/api/uploads", data={"subject_id": subject, "upload_id": str(uuid.uuid4()),
                                                        "sha256": hashlib.sha256(content).hexdigest()},
                           files={"file": (name, content)})
    assert response.status_code == 202, response.text
    return response.json()["job_id"]


def _upload(client, subject, name, content) -> dict:
    job_id = _send(client, subject, name, content)
    asyncio.run(jobs.execute_job(job_id))
    return client.get(f"/api/jobs/{job_id}").json()


def _questions(subject) -> list[dict]:
    with db_session() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM questions WHERE subject_id = ? ORDER BY id", (subject,))]


def _text(name="en_bio_components_of_the_blood") -> str:
    return material(name).read_text(encoding="utf-8")


def _long_text(words: int) -> str:
    lines: list[str] = []
    for file in materials("en_*.txt"):
        lines += [*file.read_text(encoding="utf-8").splitlines(), ""]
        if sum(len(line.split()) for line in lines) >= words:
            break
    return "\n".join(lines)


def test_every_question_is_stored_as_the_generator_made_it(client):
    subject = _subject(client)
    text = _text()
    made, message = rule_questions.sinh_tai_lieu(text)
    job = _upload(client, subject, "mau.txt", text.encode())

    assert job["status"] == "ready" and job["error"] is None
    assert job["result"]["message"] == message
    rows = _questions(subject)
    assert len(rows) == job["result"]["questions_count"] == len(made) > 10
    kinds = {"thẻ nhớ": "lat_the", "liệt kê": "liet_ke"}
    with db_session() as conn:
        chunks = {r["id"]: " ".join(r["content"].split()) for r in conn.execute("SELECT id, content FROM chunks WHERE subject_id = ?", (subject,))}
    held = 0
    for row, item in zip(rows, made, strict=True):
        options = json.loads(row["options_json"])
        assert (row["question"], options, options[row["correct_index"]]) == (item["hoi"], item["chon"], item["dap_an"])
        assert row["dang"] == kinds.get(item["dang"], "tu_go" if ", tự gõ" in item["dang"] else "trac_nghiem")
        assert len(options) == (4 if row["dang"] == "trac_nghiem" else 1)
        assert (row["origin"], row["gen_source"], row["source_excerpt"]) == ("luat", "offline-fallback", item["nguon"])
        assert (row["flashcard_front"], row["flashcard_back"]) == (item["hoi"], item["dap_an"])
        assert row["session_id"] is None
        held += item["nguon"] in chunks[row["chunk_id"]]
    assert held >= 0.6 * len(rows), held  # the others were cut by the end of a chunk or put together from two places


def test_a_sentence_belongs_to_the_chunk_that_holds_it():
    places = rule_questions.places([(4, "Máu gồm huyết tương và tế bào máu."), (5, "Tim người có bốn ngăn, hai tâm nhĩ và hai tâm thất."), (6, "Phổi trao đổi khí.")])
    assert rule_questions.nearest("Tim người có bốn ngăn, hai tâm nhĩ và hai tâm thất.", places) == 5
    assert rule_questions.nearest("Vì vậy tim người có bốn ngăn.", places) == 5
    assert rule_questions.nearest("Phổi", places) == 4  # nothing in common that is three words long: the first one


def test_the_limits_of_the_ai_do_not_count_and_the_account_limit_does(client, monkeypatch):
    subject = _subject(client)
    with db_session() as conn:
        conn.execute("UPDATE user_settings SET daily_gen_limit = 0")
    assert _upload(client, subject, "a.txt", _text().encode())["result"]["questions_count"] > 5
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM generation_usage").fetchone()[0] == 0
        used = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]

    monkeypatch.setattr(jobs, "MAX_QUESTIONS_PER_USER", used + 3)
    other = _subject(client, "Khác")
    made = rule_questions.sinh_tai_lieu(_text("en_bio_meiosis"))[0]
    job = _upload(client, other, "b.txt", _text("en_bio_meiosis").encode())
    assert {row["question"] for row in _questions(other)} == {item["hoi"] for item in made[:3]}
    assert job["result"]["warnings"] == [f"Tài khoản đã đủ {used + 3} câu hỏi, nên {len(made) - 3} câu không lưu được."]
    assert job["result"]["message"].startswith("Tạo được 3 câu từ ")


def test_a_document_without_questions_is_a_finished_job_with_its_message(client):
    subject = _subject(client)
    job = _upload(client, subject, "ngan.txt", "Một dòng rất ngắn.".encode())
    assert (job["status"], job["result"]["questions_count"], job["result"]["message"]) == ("ready", 0, SCAN)


def test_a_locked_pdf_fails_with_the_sentence_of_the_generator(client):
    import pypdf

    writer = pypdf.PdfWriter()
    writer.add_blank_page(200, 200)
    writer.encrypt("bi-mat")
    out = io.BytesIO()
    writer.write(out)
    job = _upload(client, _subject(client), "khoa.pdf", out.getvalue())
    assert job["status"] == "failed"
    assert job["error"]["detail"] == "PDF này có mật khẩu. Hãy bỏ mật khẩu rồi thêm lại."
    assert _questions(_subject(client, "Trống")) == []


def test_a_pdf_without_text_fails_and_stores_nothing(client):
    import pypdf

    writer = pypdf.PdfWriter()
    writer.add_blank_page(200, 200)
    out = io.BytesIO()
    writer.write(out)
    job = _upload(client, _subject(client), "anh.pdf", out.getvalue())
    assert job["status"] == "failed" and job["error"]["code"] == "EMPTY_CONTENT"
    assert "OCR" not in job["error"]["detail"]
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0


@pytest.mark.parametrize("name", ["bom.docx", "bom.pptx"])
def test_a_zip_bomb_is_refused_before_anything_unpacks_it(client, monkeypatch, name):
    monkeypatch.setattr(parser, "MAX_ZIP_UNCOMPRESSED_BYTES", 1000)
    monkeypatch.setattr(rule_questions, "doc_file", lambda path: pytest.fail("opened a zip bomb"))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("word/document.xml", b"0" * 100_000)
    job = _upload(client, _subject(client), name, out.getvalue())
    assert job["status"] == "failed" and "Zip bomb" in job["error"]["detail"]


def test_word_utf16_and_markdown_files(client):
    subject = _subject(client)
    document = docx.Document()
    for line in filter(None, _text().splitlines()):
        document.add_paragraph(line)
    out = io.BytesIO()
    document.save(out)
    assert _upload(client, subject, "a.docx", out.getvalue())["result"]["questions_count"] > 5
    text = _text("en_bio_meiosis")
    assert _upload(client, subject, "b.txt", text.encode("utf-16"))["result"]["questions_count"] > 5
    assert _upload(client, subject, "c.markdown", ("# Meiosis\n\n" + text).encode())["result"]["questions_count"] > 5
    with db_session() as conn:
        assert not [1 for row in conn.execute("SELECT content FROM chunks") if "\0" in row["content"]]


def test_the_app_answers_and_the_progress_grows_while_a_long_document_is_read(client):
    subject = _subject(client)
    text = _long_text(10_000)
    assert len(text.split()) >= 10_000
    job_id = _send(client, subject, "dai.txt", text.encode())

    async def watch() -> tuple[list[float], list[float]]:
        waits, seen = [], []
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as web:
            task = asyncio.create_task(jobs.execute_job(job_id))
            while not task.done():
                start = time.monotonic()
                assert (await web.get("/api/health")).status_code == 200
                waits.append(time.monotonic() - start)
                with db_session() as conn:
                    seen.append(conn.execute("SELECT progress FROM jobs WHERE id = ?", (job_id,)).fetchone()[0])
                await asyncio.sleep(0.05)
            await task
        return waits, seen

    waits, seen = asyncio.run(watch())
    assert max(waits) < 1.0, max(waits)
    making = {value for value in seen if 0.5 < value < 1}
    assert len(making) >= 2 and seen == sorted(seen), seen
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "ready"


def test_a_server_that_stops_never_leaves_half_or_double_questions(client, monkeypatch):
    subject = _subject(client)
    job_id = _send(client, subject, "a.txt", _text().encode())

    # Stopped while the questions are being made.
    async def stop_early():
        task = asyncio.create_task(jobs.execute_job(job_id))
        while client.get(f"/api/jobs/{job_id}").json()["status"] != "generating":
            await asyncio.sleep(0.005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(stop_early())
    assert _questions(subject) == []

    # Stopped in the middle of the last transaction.
    jobs.recover_unfinished_jobs()
    with monkeypatch.context() as patch:
        original = jobs._store_part_questions

        def store_then_stop(*args):
            original(*args)
            raise asyncio.CancelledError

        patch.setattr(jobs, "_store_part_questions", store_then_stop)
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(jobs.execute_job(job_id))
    assert _questions(subject) == []

    jobs.recover_unfinished_jobs()
    asyncio.run(jobs.execute_job(job_id))
    stored = _questions(subject)
    assert len(stored) == client.get(f"/api/jobs/{job_id}").json()["result"]["questions_count"] > 10

    # The same job once more, as after a restart of an old copy of the database.
    with db_session() as conn:
        conn.execute("UPDATE jobs SET status = 'received' WHERE id = ?", (job_id,))
    asyncio.run(jobs.execute_job(job_id))
    assert _questions(subject) == stored
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1


def test_a_document_deleted_meanwhile_leaves_no_questions(client, monkeypatch):
    subject = _subject(client)
    job_id = _send(client, subject, "a.txt", _text().encode())
    original = rule_questions.make_questions

    def delete_meanwhile(*args):
        rows = original(*args)
        with db_session() as conn:
            document = conn.execute("SELECT id FROM documents").fetchone()[0]
        assert client.delete(f"/api/documents/{document}?subject_id={subject}").status_code == 200
        return rows

    monkeypatch.setattr(rule_questions, "make_questions", delete_meanwhile)
    asyncio.run(jobs.execute_job(job_id))
    assert _questions(subject) == []


def test_lessons_counts_and_the_offline_copy_speak_of_the_same_questions(client):
    subject = _subject(client)
    _upload(client, subject, "a.txt", _long_text(3000).encode())
    rows = _questions(subject)
    asked = {row["id"] for row in rows}
    assert {row["dang"] for row in rows} >= {"trac_nghiem", "tu_go", "lat_the"}

    pulled = client.get("/api/sync/pull?since=0").json()
    assert {q["id"] for q in pulled["changes"]["questions"]} == asked
    listed = client.get(f"/api/subjects/{subject}/questions").json()
    assert listed["total"] == len(asked)
    progress = next(s for s in client.get("/api/progress").json()["subjects"] if s["id"] == subject)
    assert progress["total_questions"] == sum(c["total"] for c in progress["chapters"]) == len(asked)
    assert next(s for s in client.get("/api/subjects").json() if s["id"] == subject)["question_count"] == len(asked)
    assert client.get(f"/api/subjects/{subject}/path").json()["total_questions"] == len(asked)
    assert {q["id"] for q in client.get(f"/api/subjects/{subject}/flashcards").json()} == asked

    plan = client.get("/api/bootstrap").json()["daily_plan"]["by_subject"][str(subject)]
    lesson = client.post(f"/api/subjects/{subject}/sessions/start", json={"mood": "hyped"}).json()
    ids = {q["id"] for q in lesson["questions"]}
    assert ids <= asked and len(ids) == min(16, len(asked)) == plan["hyped"]
    assert (lesson["newly_generated"], len(_questions(subject))) == (0, len(rows))  # the older generator stays out


def test_a_lesson_takes_the_questions_of_the_rules_before_older_ones(client):
    subject = _subject(client)
    _upload(client, subject, "a.txt", _long_text(3000).encode())
    with db_session() as conn:
        chunk = conn.execute("SELECT MIN(id) FROM chunks").fetchone()[0]
        conn.executemany(
            """INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back)
               VALUES ('user-0', ?, ?, ?, '["a","b","c","d"]', 0, '', '', '')""",
            [(subject, chunk, f"Câu cũ {i}?") for i in range(20)],
        )
        made = [r["id"] for r in conn.execute("SELECT id FROM questions WHERE origin = 'luat' ORDER BY id")]
        conn.execute("UPDATE questions SET is_reported = 1 WHERE origin = 'luat' AND id > ?", (made[9],))
    lesson = client.post(f"/api/subjects/{subject}/sessions/start", json={"mood": "hyped"}).json()["questions"]
    assert [q["origin"] for q in lesson] == ["luat"] * 10 + ["luat_cu"] * 6


def test_a_subject_without_rule_questions_still_uses_the_older_generator(client):
    subject = _subject(client)
    text = "Trí tuệ nhân tạo là một ngành của khoa học máy tính. Học máy là một nhánh của trí tuệ nhân tạo."
    response = client.post(f"/api/subjects/{subject}/documents", files={"file": ("ai.txt", text.encode())})
    assert response.status_code == 200 and _questions(subject) == []
    lesson = client.post(f"/api/subjects/{subject}/sessions/start", json={}).json()
    assert lesson["newly_generated"] > 0 and {q["origin"] for q in lesson["questions"]} == {"luat_cu"}


def test_the_older_generator_never_fills_in_for_the_rules(client):
    """Pressed too early, or for a document the rules find nothing in: say so, and make no poorer questions."""
    subject = _subject(client)
    text = "Trí tuệ nhân tạo là một ngành của khoa học máy tính. Học máy là một nhánh của trí tuệ nhân tạo."

    def start():
        response = client.post(f"/api/subjects/{subject}/sessions/start", json={})
        return response.status_code, response.json().get("code"), response.json().get("detail", "")

    assert start()[:2] == (400, "NO_DOCUMENTS")
    job = _send(client, subject, "a.txt", text.encode())
    status, code, detail = start()
    assert (status, code) == (400, "NO_QUESTIONS") and "Đang tạo câu hỏi" in detail
    asyncio.run(jobs.execute_job(job))
    with db_session(mode="immediate") as conn:
        conn.execute("DELETE FROM questions")  # as if the rules had found nothing
    status, code, detail = start()
    assert (status, code) == (400, "NO_QUESTIONS") and "chưa có câu hỏi" in detail
    assert _questions(subject) == []
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM daily_sessions").fetchone()[0] == 0
