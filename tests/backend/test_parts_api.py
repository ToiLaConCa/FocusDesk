"""CONTRACT C28 through the API: parts of a document, questions for some of them, lessons on them."""

import asyncio
import io

import pytest
from conftest import _get_or_create_default_token  # noqa: F401
from test_doc_parts import _check
from material import materials
from test_rule_upload import _questions, _send, _subject, _text, _upload, without_ai  # noqa: F401

from backend.app import jobs
from backend.app.database import db_session
from backend.app.logic import rule_questions
from backend.app.logic.question_kinds import BY_RULES
from backend.app.parser import ParserError
from backend.qgen import sinh_cau_hoi

CHAPTERS = ("en_bio_components_of_the_blood", "en_bio_meiosis", "en_bio_homeostasis_and_osmoregulation")


def _book() -> str:
    return "\n\n".join(f"# Chapter {i}: {name[7:]}\n\n{_text(name)}\n\n## End {i}\n\nThe end of this chapter." for i, name in enumerate(CHAPTERS, 1))


def _parts(client, document) -> list[dict]:
    response = client.get(f"/api/documents/{document}/parts")
    assert response.status_code == 200, response.text
    return response.json()["parts"]


def _run(client, job_id) -> dict:
    asyncio.run(jobs.execute_job(job_id))
    return client.get(f"/api/jobs/{job_id}").json()


def test_an_upload_divides_the_document_and_every_question_belongs_to_its_part(client):
    subject = _subject(client)
    job = _upload(client, subject, "book.md", _book().encode())
    document = job["result"]["document_id"]
    parts = _parts(client, document)
    assert [p["tieu_de"].split(":")[0] for p in parts] == ["Chapter 1", "Chapter 2", "Chapter 3"]
    assert {p["trang_thai"] for p in parts} == {"da_tao"}

    text = _book()
    with db_session() as conn:
        places = {r["id"]: text[r["vi_tri_dau"]:r["vi_tri_cuoi"]] for r in conn.execute("SELECT * FROM phan")}
    rows = _questions(subject)
    assert len(rows) == job["result"]["questions_count"] > 20
    assert all(" ".join(row["source_excerpt"].split()[:8]) in places[row["phan_id"]].replace("\n", " ") for row in rows)
    assert sum(p["questions"] for p in parts) == sum(p["unseen"] for p in parts) == len(rows)
    assert {p["due"] for p in parts} == {0}
    assert job["result"]["message"].startswith(f"Tạo được {len(rows)} câu từ ")


def _old_document(client, subject, name="cu.md", text=None) -> int:
    """As the version before the parts stored one: read, without parts or questions."""
    response = client.post(f"/api/subjects/{subject}/documents", files={"file": (name, (text or _book()).encode())})
    assert response.status_code == 200, response.text
    with db_session() as conn:
        return conn.execute("SELECT MAX(id) FROM documents").fetchone()[0]


def test_an_old_document_is_divided_when_asked_and_gives_questions_for_the_chosen_parts_only(client):
    subject = _subject(client)
    document = _old_document(client, subject)
    assert _parts(client, document) == []
    divided = client.post(f"/api/documents/{document}/parts").json()["parts"]
    assert len(divided) == 3 and client.post(f"/api/documents/{document}/parts").json()["parts"] == divided

    chosen = divided[1]["id"]
    asked = client.post(f"/api/documents/{document}/generate", json={"phan_ids": [chosen, chosen]})
    again = client.post(f"/api/documents/{document}/generate", json={"phan_ids": [chosen]})
    assert asked.status_code == again.status_code == 202 and asked.json()["job_id"] == again.json()["job_id"]
    job = _run(client, asked.json()["job_id"])
    rows = _questions(subject)
    assert job["status"] == "ready" and job["result"]["questions_count"] == len(rows) > 5
    assert {(row["phan_id"], row["origin"]) for row in rows} == {(chosen, BY_RULES)}
    assert [p["trang_thai"] for p in _parts(client, document)] == ["chua_tao", "da_tao", "chua_tao"]

    # Asked again when it is done: nothing twice, and the others are still made.
    job = _run(client, client.post(f"/api/documents/{document}/generate", json={"phan_ids": [chosen]}).json()["job_id"])
    assert (job["status"], job["result"]["questions_count"], _questions(subject)) == ("ready", 0, rows)
    assert job["result"]["message"] == "Các phần đã chọn đều được tạo câu từ trước."
    _run(client, client.post(f"/api/documents/{document}/generate", json={"phan_ids": [p["id"] for p in divided]}).json()["job_id"])
    after = _questions(subject)
    assert after[:len(rows)] == rows and {row["phan_id"] for row in after} == {p["id"] for p in divided}


def test_wrong_choices_are_refused(client):
    subject = _subject(client)
    first, second = _old_document(client, subject), _old_document(client, subject, "khac.md", _text("en_bio_the_soil"))
    mine = client.post(f"/api/documents/{first}/parts").json()["parts"][0]["id"]
    other = client.post(f"/api/documents/{second}/parts").json()["parts"][0]["id"]
    for body in ({"phan_ids": []}, {"phan_ids": [mine, other]}, {"phan_ids": [mine, 9999]}, {"phan_ids": ["1"]}, {}, {"phan_ids": list(range(501))}):
        assert client.post(f"/api/documents/{first}/generate", json=body).status_code == 422, body
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM jobs WHERE type = 'phan'").fetchone()[0] == 0
        conn.execute("INSERT INTO users (id, username, password_hash) VALUES ('b', 'b', 'x')")
        conn.execute("UPDATE documents SET user_id = 'b' WHERE id = ?", (second,))
    assert client.get(f"/api/documents/{second}/parts").status_code == 404
    assert client.post(f"/api/documents/{second}/parts").status_code == 404
    assert client.post(f"/api/documents/{second}/generate", json={"phan_ids": [other]}).status_code == 404


def test_a_part_without_questions_says_so(client):
    subject = _subject(client)
    plain = "\n\n".join("Hôm nay chúng ta cùng nhau đi dạo và nói chuyện rất vui vẻ bên bờ hồ." for _ in range(60))
    job = _upload(client, subject, "vui.md", f"# Chương 1: Đi chơi\n\n{plain}\n\n# Chương 2: Máu\n\n{_text()}".encode())
    parts = _parts(client, job["result"]["document_id"])
    assert [p["trang_thai"] for p in parts] == ["khong_co_cau", "da_tao"]
    assert parts[0]["loi_nhan"] and parts[1]["loi_nhan"] is None


@pytest.mark.parametrize("damage", ["changed", "gone"])
def test_a_file_that_changed_or_is_gone_makes_no_wrong_questions(client, damage):
    subject = _subject(client)
    document = _old_document(client, subject)
    part = client.post(f"/api/documents/{document}/parts").json()["parts"][0]["id"]
    with db_session() as conn:
        from pathlib import Path
        path = Path(conn.execute("SELECT stored_path FROM documents WHERE id = ?", (document,)).fetchone()[0])
    path.unlink() if damage == "gone" else path.write_text("Một file khác.", encoding="utf-8")
    job = _run(client, client.post(f"/api/documents/{document}/generate", json={"phan_ids": [part]}).json()["job_id"])
    assert (job["status"], job["error"]["code"]) == ("failed", "FILE_NOT_FOUND" if damage == "gone" else "PARTS_CHANGED")
    assert _questions(subject) == []


def test_a_server_that_stops_goes_on_with_the_parts_that_are_left(client, monkeypatch):
    subject = _subject(client)
    text = "\n\n".join(f"# Chapter {i}\n\n{file.read_text(encoding='utf-8')}" for i, file in enumerate(materials("en_bio_*.txt")[:4], 1))
    job_id = _send(client, subject, "book.md", text.encode())
    original, seen = rule_questions.make_questions, []

    def stop_at_the_second(*args):
        seen.append(1)
        if len(seen) == 2:
            raise asyncio.CancelledError
        return original(*args)

    with monkeypatch.context() as patch:
        patch.setattr(rule_questions, "make_questions", stop_at_the_second)
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(jobs.execute_job(job_id))
    half = _questions(subject)
    assert half
    jobs.recover_unfinished_jobs()
    job = _run(client, job_id)
    rows = _questions(subject)
    assert job["status"] == "ready" and rows[:len(half)] == half and job["result"]["questions_count"] == len(rows) > len(half)
    # The same questions as without a stop.
    whole = _subject(client, "Không dừng")
    _upload(client, whole, "book.md", text.encode())
    assert [(row["question"], row["options_json"]) for row in rows] == [(row["question"], row["options_json"]) for row in _questions(whole)]
    assert {p["trang_thai"] for p in _parts(client, job["result"]["document_id"])} == {"da_tao"}


def test_lessons_and_practice_on_chosen_parts(client):
    subject = _subject(client)
    document = _upload(client, subject, "book.md", _book().encode())["result"]["document_id"]
    parts = [p for p in _parts(client, document) if p["questions"]]
    chosen = parts[-1]
    lesson = client.post(f"/api/subjects/{subject}/sessions/start", json={"mood": "hyped", "phan_ids": [chosen["id"]]}).json()
    ids = [q["id"] for q in lesson["questions"]]
    of_part = {row["id"] for row in _questions(subject) if row["phan_id"] == chosen["id"]}
    assert len(ids) == min(16, chosen["questions"]) and set(ids) <= of_part

    for question in ids:
        client.post(f"/api/questions/{question}/answer", json={"selected_index": 0})
    assert {q["id"] for q in client.get(f"/api/practice?subject_id={subject}&phan_ids={chosen['id']}").json()["questions"]} <= of_part
    others = ",".join(str(p["id"]) for p in parts[:-1])
    assert client.get(f"/api/practice?subject_id={subject}&phan_ids={others}").json()["questions"] == []
    assert client.get(f"/api/practice?subject_id={subject}&phan_ids=007").status_code == 200
    assert client.get("/api/practice?phan_ids=1;2").status_code == 422
    missing = client.post(f"/api/subjects/{_subject(client, 'Trống')}/sessions/start", json={"phan_ids": [chosen["id"]]})
    assert missing.status_code == 400


def _pdf(pages: list[str], contents: list[tuple[str, int]] = ()) -> bytes:
    """A small PDF with real text, written by hand: no library of the project can make one."""
    import pypdf
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = pypdf.PdfWriter()
    for text in pages:
        page = writer.add_blank_page(600, 800)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
        words, lines = text.split(), []
        for i in range(0, len(words), 10):
            lines.append(" ".join(words[i:i + 10]).encode("latin-1", "replace").decode("latin-1").replace("\\", "").replace("(", "\\(").replace(")", "\\)"))
        stream = DecodedStreamObject()
        stream.set_data(("BT /F1 9 Tf 20 780 Td 11 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET").encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    for title, page in contents:
        writer.add_outline_item(title, page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("with_contents", [True, False])
def test_a_pdf_is_divided_by_its_contents_or_its_pages(client, tmp_path, with_contents):
    pages = ["", *(_text(name) for name in CHAPTERS), _text("en_bio_the_soil")]
    content = _pdf(pages, [("Blood", 1), ("Meiosis", 2), ("Soil", 4)] if with_contents else [])
    read = rule_questions.read_document(tmp_path / "x.pdf", content, "pdf")
    _check(read.text, read.parts("x.pdf"))
    subject = _subject(client)
    job = _upload(client, subject, "sach.pdf", content)
    assert job["status"] == "ready", job
    parts = _parts(client, job["result"]["document_id"])
    found = [(p["tieu_de"], p["trang_dau"], p["trang_cuoi"]) for p in parts]
    if with_contents:
        assert found == [("Blood", 2, 2), ("Meiosis (1/2)", 3, 3), ("Meiosis (2/2)", 4, 4), ("Soil", 5, 5)]  # nothing on page 1
    else:
        assert found[0][1] == 2 and found[-1][2] == 5 and all(title.startswith("Trang ") for title, _, _ in found)
    assert job["result"]["questions_count"] == len(_questions(subject)) > 10


SLIDES = [
    ("Barometer", "An instrument that measures the pressure of the air at one place"),
    ("Thermometer", "An instrument that measures how hot or cold a thing is"),
    ("Hygrometer", "An instrument that measures how much water the air holds"),
    ("Anemometer", "An instrument that measures how fast the wind blows"),
    ("Seismograph", "An instrument that records how strongly the ground shakes"),
]


def _slide_pages(monkeypatch, pages):
    """The text pypdf finds on each page; None is a page it cannot read."""
    class Page:
        def __init__(self, text):
            self.text = text

        def extract_text(self):
            if self.text is None:
                raise ValueError("broken page")
            return self.text

    monkeypatch.setattr(sinh_cau_hoi, "_mo_pdf", lambda content: type("Reader", (), {"pages": [Page(text) for text in pages]})())


def test_slides_saved_as_a_pdf_keep_their_titles_and_lose_what_stands_on_every_page(tmp_path, monkeypatch):
    _slide_pages(monkeypatch, [f"Sample School\n{title}\n{text}\nPage {n}/5" for n, (title, text) in enumerate(SLIDES, 1)])
    read = rule_questions.read_document(tmp_path / "x.pdf", b"%PDF", "pdf")
    assert "Sample School" not in read.text and "Page 3" not in read.text
    assert "# Barometer" in read.text
    asked = {row["answer"].lower() for row in rule_questions.make_questions(read.text, [(1, set())], [(1, set())])[0]}
    assert {"barometer", "hygrometer"} <= asked


def test_one_broken_page_costs_only_itself_and_moves_no_page_number(tmp_path, monkeypatch):
    pages = [_text(name) for name in CHAPTERS]
    _slide_pages(monkeypatch, [pages[0], None, pages[1]])
    read = rule_questions.read_document(tmp_path / "x.pdf", b"%PDF", "pdf")
    _check(read.text, read.parts("x.pdf"))
    assert len(read.pages) == 3 and read.text[read.pages[2]:].strip()
    assert "[Trang 3]" in read.marked and "[Trang 2]" not in read.marked


def test_a_pdf_with_something_after_its_end_is_accepted(client):
    content = _pdf([_text("en_bio_the_soil")], []) + b"\n-----BEGIN PGP SIGNATURE-----\r\n" + b"iQIzBAABCAAd" * 100
    job = _upload(client, _subject(client), "signed.pdf", content)
    assert job["status"] == "ready", job
    assert job["result"]["questions_count"] > 0


def test_a_pdf_without_letters_says_so(tmp_path):
    with pytest.raises(ParserError) as error:
        rule_questions.read_document(tmp_path / "x.pdf", _pdf(["", ""], []), "pdf")
    assert error.value.code == "EMPTY_CONTENT"
