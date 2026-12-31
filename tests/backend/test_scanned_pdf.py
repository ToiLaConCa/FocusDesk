"""CONTRACT C39: scanned PDFs are refused early with SCANNED_PDF."""

import asyncio
import hashlib
import io
import time
import uuid

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from backend.app import config, database, jobs, parser
from backend.app.database import db_session
from backend.app.logic import rule_questions
from backend.app.parser import ParserError, parse_pdf

EXPECTED_DETAIL = (
    "Tệp này là PDF dạng ảnh scan, không có lớp chữ. FocusDesk chạy offline nên "
    "chưa đọc được chữ trong ảnh. Hãy dùng bản PDF bôi đen được chữ, hoặc gõ lại "
    "ý chính thành ghi chú rồi nạp."
)


LITTLE_DETAIL = (
    "PDF này có quá ít chữ để tạo câu hỏi (hoặc tệp là ảnh chụp/scan chưa đọc được ở chế độ offline). "
    "Hãy bổ sung nội dung có chữ rồi nạp lại."
)


@pytest.fixture(autouse=True)
def offline_isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AI_ENABLED", False)
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "scanned.db")
    monkeypatch.setattr(jobs.worker, "start", lambda: None)


def _subject(client, name="Kiểm thử PDF") -> int:
    res = client.post("/api/subjects", json={"name": name, "icon": "📘", "color": "#2F6B46"})
    assert res.status_code == 200
    return res.json()["id"]


def _make_image_obj() -> DecodedStreamObject:
    img = DecodedStreamObject()
    img[NameObject("/Type")] = NameObject("/XObject")
    img[NameObject("/Subtype")] = NameObject("/Image")
    img[NameObject("/Width")] = NumberObject(1)
    img[NameObject("/Height")] = NumberObject(1)
    img[NameObject("/ColorSpace")] = NameObject("/DeviceGray")
    img[NameObject("/BitsPerComponent")] = NumberObject(8)
    img.set_data(b"\x00")
    return img


def _make_form_with_image(writer: PdfWriter, depth: int = 1) -> DecodedStreamObject:
    inner = writer._add_object(_make_image_obj())
    for _ in range(depth):
        form = DecodedStreamObject()
        form[NameObject("/Type")] = NameObject("/XObject")
        form[NameObject("/Subtype")] = NameObject("/Form")
        form[NameObject("/BBox")] = ArrayObject([NumberObject(0), NumberObject(0), NumberObject(10), NumberObject(10)])
        form[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/XObject"): DictionaryObject({NameObject("/X1"): inner})}
        )
        form.set_data(b"")
        inner = writer._add_object(form)
    return inner.get_object()


def _build_pdf(pages_spec: list[dict]) -> bytes:
    """Build a PDF from a list of {'text': str, 'image': bool, 'form_depth': int, 'broken_resources': bool}."""
    writer = PdfWriter()
    for spec in pages_spec:
        page = writer.add_blank_page(600, 800)
        if spec.get("broken_resources") and not spec.get("text"):
            page[NameObject("/Resources")] = NumberObject(42)
            continue

        resources = DictionaryObject()
        text = spec.get("text", "")
        if text:
            font = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
            resources[NameObject("/Font")] = DictionaryObject({NameObject("/F1"): writer._add_object(font)})
            lines = [
                ln.encode("latin-1", "replace")
                .decode("latin-1")
                .replace("\\", "")
                .replace("(", "\\(")
                .replace(")", "\\)")
                for ln in text.splitlines()
                if ln.strip()
            ]
            stream = DecodedStreamObject()
            stream.set_data(
                ("BT /F1 9 Tf 20 780 Td 11 TL " + " ".join(f"({ln}) Tj T*" for ln in lines) + " ET").encode("latin-1")
            )
            page[NameObject("/Contents")] = writer._add_object(stream)

        if spec.get("broken_resources"):
            resources[NameObject("/XObject")] = NumberObject(42)
        elif spec.get("form_depth"):
            form_ref = writer._add_object(_make_form_with_image(writer, depth=spec["form_depth"]))
            resources[NameObject("/XObject")] = DictionaryObject({NameObject("/Fm1"): form_ref})
        elif spec.get("image"):
            img_ref = writer._add_object(_make_image_obj())
            resources[NameObject("/XObject")] = DictionaryObject({NameObject("/Im1"): img_ref})

        if resources:
            page[NameObject("/Resources")] = resources

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _upload_job(client, subject_id: int, filename: str, content: bytes) -> dict:
    res = client.post(
        "/api/uploads",
        data={
            "subject_id": subject_id,
            "upload_id": str(uuid.uuid4()),
            "sha256": hashlib.sha256(content).hexdigest(),
        },
        files={"file": (filename, content, "application/pdf")},
    )
    assert res.status_code == 202, res.text
    job_id = res.json()["job_id"]
    asyncio.run(jobs.execute_job(job_id))
    return client.get(f"/api/jobs/{job_id}").json()


def _files() -> set:
    """The folder is shared by all tests of a run: only what is new counts."""
    return {path for path in config.UPLOAD_DIR.rglob("*") if path.is_file()}


def _assert_nothing_stored(before: set) -> None:
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM phan").fetchone()[0] == 0
    assert _files() - before == set()


@pytest.mark.parametrize(
    "pages_spec",
    [
        [{"text": "", "image": True}],
        [{"text": "Scanned by CamScanner", "image": True} for _ in range(5)],
        [
            {"text": "Scanned by CamScanner - Evaluation Copy Header Line\nPage 1", "image": True}
            for _ in range(5)
        ],
        [{"text": "", "form_depth": 2}],
    ],
)
def test_scanned_pdf_is_refused_in_both_readers(tmp_path, pages_spec):
    pdf_bytes = _build_pdf(pages_spec)

    with pytest.raises(ParserError) as err_parse:
        parse_pdf(pdf_bytes)
    assert (err_parse.value.code, err_parse.value.status_code, err_parse.value.detail) == (
        "SCANNED_PDF",
        400,
        EXPECTED_DETAIL,
    )

    with pytest.raises(ParserError) as err_rule:
        rule_questions.read_document(tmp_path / "scan.pdf", pdf_bytes, "pdf")
    assert (err_rule.value.code, err_rule.value.status_code, err_rule.value.detail) == (
        "SCANNED_PDF",
        400,
        EXPECTED_DETAIL,
    )


def test_scanned_pdf_job_fails_and_leaves_no_document_question_or_file(client):
    before = _files()
    subject_id = _subject(client)
    pdf_bytes = _build_pdf([{"text": "Scanned by CamScanner", "image": True} for _ in range(5)])
    job = _upload_job(client, subject_id, "scan_5_pages.pdf", pdf_bytes)

    assert job["status"] == "failed"
    assert job["error"]["code"] == "SCANNED_PDF"
    assert job["error"]["detail"] == EXPECTED_DETAIL
    _assert_nothing_stored(before)


def test_scanned_pdf_sync_endpoint_refuses_and_leaves_nothing(client):
    before = _files()
    subject_id = _subject(client)
    pdf_bytes = _build_pdf([{"text": "", "image": True}])

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("pure_scan.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 400
    data = res.json()
    assert data["code"] == "SCANNED_PDF"
    assert data["detail"] == EXPECTED_DETAIL
    _assert_nothing_stored(before)


def test_short_text_pdf_without_images_is_not_refused(client, tmp_path):
    pdf_bytes = _build_pdf([{"text": "Ghi chu.\nDong thu hai.", "image": False}])
    text, _ = parse_pdf(pdf_bytes)
    assert "Ghi chu." in text
    doc = rule_questions.read_document(tmp_path / "short.pdf", pdf_bytes, "pdf")
    assert "Ghi chu." in doc.text

    subject_id = _subject(client)
    job = _upload_job(client, subject_id, "short.pdf", pdf_bytes)
    assert job["status"] == "ready"
    assert job["result"]["questions_count"] == 0


def test_pdf_with_scanned_pages_and_one_real_text_page_is_not_refused(client, tmp_path):
    real_page = (
        "Photosynthesis is the biological process by which green plants convert light energy "
        "into chemical energy stored in glucose molecules inside chloroplasts."
    )
    pdf_bytes = _build_pdf(
        [
            {"text": "", "image": True},
            {"text": "Scanned by CamScanner", "image": True},
            {"text": real_page, "image": False},
            {"text": "", "image": True},
        ]
    )
    text, _ = parse_pdf(pdf_bytes)
    assert "Photosynthesis" in text
    doc = rule_questions.read_document(tmp_path / "mixed.pdf", pdf_bytes, "pdf")
    assert "Photosynthesis" in doc.text

    subject_id = _subject(client)
    job = _upload_job(client, subject_id, "mixed.pdf", pdf_bytes)
    assert job["status"] == "ready"


def test_slides_with_pictures_and_text_are_not_refused(client, tmp_path):
    slides = [
        "Binary Search\nBinary search is an algorithm that finds an item in a sorted array in logarithmic time.",
        "Merge Sort\nMerge sort is a divide and conquer sorting algorithm with guaranteed linearithmic complexity.",
        "Hash Table\nA hash table is a data structure that maps keys to values using a hash function.",
    ]
    pdf_bytes = _build_pdf([{"text": slide, "image": True} for slide in slides])
    text, _ = parse_pdf(pdf_bytes)
    assert "Binary Search" in text
    doc = rule_questions.read_document(tmp_path / "slides.pdf", pdf_bytes, "pdf")
    assert "Binary Search" in doc.text

    subject_id = _subject(client)
    job = _upload_job(client, subject_id, "slides.pdf", pdf_bytes)
    assert job["status"] == "ready"
    assert job["result"]["questions_count"] > 0


def test_slides_with_pictures_and_a_few_words_each_keep_their_questions(client):
    """Each page is short, all of them together are enough for the generator (review of 31/12, round 1)."""
    slides = [
        "Stack\nA stack is a last in first out list.",
        "Queue\nA queue is a first in first out list.",
        "Tree\nA tree is a graph without any cycle.",
        "Graph\nA graph is a set of nodes and edges.",
        "Node\nA node is one element of a tree.",
        "Leaf\nA leaf is a node without children.",
        "Root\nA root is the top node of a tree.",
    ]
    assert all(sum(ch.isalpha() for ch in slide) < 40 for slide in slides)
    pdf_bytes = _build_pdf([{"text": slide, "image": True} for slide in slides])
    parse_pdf(pdf_bytes)
    job = _upload_job(client, _subject(client), "slides.pdf", pdf_bytes)
    assert job["status"] == "ready"
    assert job["result"]["questions_count"] > 0


def test_slides_just_under_the_limit_are_read_when_their_headings_reach_it(client, tmp_path):
    """The generator counts the heading marks it adds as words (review of 31/12, round 2)."""
    lines = [
        "A stack is a last in first out list",
        "A queue is a first in first out list.",
        "A tree is a graph with no cycles.",
        "A graph has nodes and edges.",
        "A leaf is a node without children.",
    ]
    assert sum(len(slide.split()) for slide in lines) == 39
    pdf_bytes = _build_pdf([{"text": slide, "image": True} for slide in lines])
    parse_pdf(pdf_bytes)
    assert rule_questions.sinh_tai_lieu(rule_questions.read_document(tmp_path / "a.pdf", pdf_bytes, "pdf").text)[0]

    # The whole way: a page of a single line has no body for chunk_text (in 1.2.0 too), so one page has a title.
    slides = [
        "A root is the top node",
        "Tree\nA tree is a graph with no cycle.",
        "A heap is a tree in order",
        "A queue is a first in first out list.",
        "A leaf is a node without children",
    ]
    assert sum(len(slide.split()) for slide in slides) < parser.MIN_PDF_WORDS
    job = _upload_job(client, _subject(client), "slides.pdf", _build_pdf([{"text": slide, "image": True} for slide in slides]))
    assert job["status"] == "ready"
    assert job["result"]["questions_count"] > 0


def test_a_mark_stuck_to_the_first_word_does_not_hide_the_questions(client):
    """The generator takes "§A" apart, so a count of words made here was too low (review of 31/12, round 3)."""
    slides = [
        "§A root is the top node",
        "Tree\nA tree is a graph with no cycle.",
        "§A heap is a tree in order",
        "§A queue is a first in first out list.",
        "§A leaf is a node without children",
    ]
    job = _upload_job(client, _subject(client), "slides.pdf", _build_pdf([{"text": slide, "image": True} for slide in slides]))
    assert job["status"] == "ready"
    assert job["result"]["questions_count"] > 0


@pytest.mark.parametrize(
    "slides",
    [
        [  # 35 words of real text, no question in them
            "Stack\nA stack is a last in first out list.",
            "Queue\nA queue is a first in first out list.",
            "Tree\nA tree is a graph with no cycle.",
            "Leaf\nA leaf has no children.",
        ],
        ["Scanned by CamScanner"],  # too few pages to know a line that repeats
        ["Scanned by CamScanner"] * 2,
    ],
)
def test_real_but_little_text_is_not_called_a_scan(client, slides):
    pdf_bytes = _build_pdf([{"text": slide, "image": True} for slide in slides])
    with pytest.raises(ParserError) as error:
        parse_pdf(pdf_bytes)
    assert (error.value.code, error.value.status_code, error.value.detail) == ("PDF_TOO_LITTLE_TEXT", 400, LITTLE_DETAIL)

    before = _files()
    job = _upload_job(client, _subject(client), "ngan.pdf", pdf_bytes)
    assert job["status"] == "failed"
    assert job["error"] == {"code": "PDF_TOO_LITTLE_TEXT", "detail": LITTLE_DETAIL}
    _assert_nothing_stored(before)


def test_a_large_file_never_waits_for_the_generator(monkeypatch):
    """Only a file under 40 words is shown to it, and only the text that was read already."""
    asked = []
    monkeypatch.setattr(parser, "sinh_tai_lieu", lambda text: asked.append(text) or ([], ""))
    parser.reject_if_scanned_pdf([f"Slide {'abcdefgh'[n % 8] * 9} number" for n in range(400)], b"not read")
    assert asked == []
    with pytest.raises(ParserError):
        parse_pdf(_build_pdf([{"text": "Only a few words", "image": True}]))
    assert len(asked) == 1 and "Only a few words" in asked[0]


def test_what_is_refused_never_had_questions():
    """The limit is the generator's own: under it no document ever gave a question."""
    words = "Deadlock là trạng thái các tiến trình chờ tài nguyên của nhau mãi mãi.".split()
    text = " ".join((words * 4)[: parser.MIN_PDF_WORDS - 1])
    assert rule_questions.sinh_tai_lieu(text)[0] == []


def test_forms_that_hold_each_other_end(tmp_path):
    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    forms = []
    for _ in range(12):
        form = DecodedStreamObject()
        form[NameObject("/Type")] = NameObject("/XObject")
        form[NameObject("/Subtype")] = NameObject("/Form")
        form.set_data(b"")
        forms.append(writer._add_object(form))
    everything = DictionaryObject({NameObject(f"/F{n}"): form for n, form in enumerate(forms)})
    for form in forms:
        form.get_object()[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): everything})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): everything})
    out = io.BytesIO()
    writer.write(out)
    started = time.monotonic()
    with pytest.raises(ParserError) as error:
        parse_pdf(out.getvalue())
    assert error.value.code == "EMPTY_CONTENT"
    assert time.monotonic() - started < 5


def test_broken_page_resource_counts_as_no_image_and_never_raises(tmp_path):
    pdf_bytes = _build_pdf(
        [
            {"text": "Ngan", "broken_resources": True},
            {"text": "Ngan", "broken_resources": True},
        ]
    )
    text, _ = parse_pdf(pdf_bytes)
    assert "Ngan" in text
    doc = rule_questions.read_document(tmp_path / "broken_res.pdf", pdf_bytes, "pdf")
    assert "Ngan" in doc.text


def test_deep_form_xobject_respects_depth_limit(tmp_path):
    pdf_bytes = _build_pdf([{"text": "Ngan", "form_depth": 15}])
    text, _ = parse_pdf(pdf_bytes)
    assert "Ngan" in text
    doc = rule_questions.read_document(tmp_path / "deep_form.pdf", pdf_bytes, "pdf")
    assert "Ngan" in doc.text


def test_fewer_than_half_image_pages_not_refused(tmp_path):
    pdf_bytes = _build_pdf(
        [
            {"text": "Ngan", "image": True},
            {"text": "Ngan", "image": False},
            {"text": "Ngan", "image": False},
        ]
    )
    text, _ = parse_pdf(pdf_bytes)
    assert "Ngan" in text
    doc = rule_questions.read_document(tmp_path / "few_img.pdf", pdf_bytes, "pdf")
    assert "Ngan" in doc.text


def test_frontend_and_jobs_error_texts_follow_c39():
    import json
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    app_js = (root / "frontend/js/app.js").read_text(encoding="utf-8")
    jobs_py = (root / "backend/app/jobs.py").read_text(encoding="utf-8")

    for snippet_owner, text in (("app.js", app_js), ("jobs.py", jobs_py)):
        for line in text.splitlines():
            if "EMPTY_CONTENT" in line and ("error_detail" in line or "EMPTY_CONTENT:" in line):
                assert "scan" not in line.lower() and "ocr" not in line.lower(), (snippet_owner, line)

    script = f"""
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync({json.dumps(str(root / "frontend/js/app.js"))}, "utf8");
const start = src.indexOf("const ERROR_CODE_MAP =");
const end = src.indexOf("function showToast(");
const snippet = src.slice(start, end);
const ctx = {{
  localStorage: {{ getItem: () => "tok" }},
  FocusDeskSession: {{
    snapshot: () => ({{ token: "tok" }}),
    requestSignal: () => undefined,
    waitedFor: () => {{}},
    commitIfCurrent: () => {{}},
  }},
  FocusDeskDesktop: {{ on: false }},
  fetch: async () => ({{
    ok: false,
    status: 400,
    headers: {{ get: () => "application/json" }},
    json: async () => ({{ code: "SCANNED_PDF", detail: {json.dumps(EXPECTED_DETAIL)} }}),
  }}),
}};
vm.runInNewContext(snippet + "; globalThis.__out = {{ OLD_AI_ERRORS, jobErrorText, api, ERROR_CODE_MAP }};", ctx);
(async () => {{
  const {{ OLD_AI_ERRORS, jobErrorText, api, ERROR_CODE_MAP }} = ctx.__out;
  let apiMsg = "";
  try {{
    await api("/api/subjects/1/documents", {{ method: "POST" }});
  }} catch (e) {{
    apiMsg = e.message;
  }}
  const jobMsg = jobErrorText({{ code: "SCANNED_PDF", detail: {json.dumps(EXPECTED_DETAIL)} }});
  console.log(JSON.stringify({{
    inOld: OLD_AI_ERRORS.includes("SCANNED_PDF"),
    apiMsg,
    jobMsg,
    emptyText: ERROR_CODE_MAP.EMPTY_CONTENT,
  }}));
}})();
"""
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    res = json.loads(proc.stdout)
    assert res["inOld"] is False
    assert res["apiMsg"] == EXPECTED_DETAIL
    assert res["jobMsg"] == EXPECTED_DETAIL
    assert "scan" not in res["emptyText"].lower() and "ocr" not in res["emptyText"].lower()


def test_scanned_pdf_encrypted_with_empty_password_still_refused_as_scanned():
    writer = PdfWriter()
    writer.append(io.BytesIO(_build_pdf([{"text": "", "image": True}])))
    writer.encrypt(user_password="", owner_password="owner", permissions_flag=0, algorithm="AES-256")
    out = io.BytesIO()
    writer.write(out)
    with pytest.raises(ParserError) as err:
        parse_pdf(out.getvalue())
    assert err.value.code == "SCANNED_PDF"
    assert err.value.detail == EXPECTED_DETAIL
