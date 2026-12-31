"""Tests for encrypted PDFs: password-required PDFs get PDF_PASSWORD; permissions-only RC4/AES PDFs are read."""

import asyncio
import hashlib
import io
import json
import subprocess
import uuid
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from backend.app import config, database, jobs
from backend.app.database import db_session
from backend.app.parser import PDF_PASSWORD_DETAIL, ParserError, parse_pdf

EXPECTED_DETAIL = (
    "PDF này cần mật khẩu để mở. Hãy mở bằng mật khẩu, lưu hoặc in ra một bản PDF không có mật khẩu rồi nạp lại."
)


@pytest.fixture(autouse=True)
def offline_isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AI_ENABLED", False)
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "encrypted.db")
    monkeypatch.setattr(jobs.worker, "start", lambda: None)


def _sample_pdf(lines: list[str]) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(600, 800)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    stream = DecodedStreamObject()
    body = " ".join(f"({ln}) Tj T*" for ln in lines)
    stream.set_data(f"BT /F1 9 Tf 20 780 Td 11 TL {body} ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _encrypt_pdf(raw: bytes, *, user_password: str, owner_password: str, algorithm: str) -> bytes:
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(raw)))
    writer.encrypt(
        user_password=user_password,
        owner_password=owner_password,
        permissions_flag=0,
        algorithm=algorithm,
    )
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _subject(client) -> int:
    res = client.post("/api/subjects", json={"name": "PDF Ma Hoa", "icon": "🔐", "color": "#2563eb"})
    assert res.status_code == 200
    return res.json()["id"]


@pytest.mark.parametrize("algorithm", ["RC4-40", "RC4-128", "AES-128", "AES-256"])
def test_permissions_only_encrypted_pdf_is_read(algorithm):
    lines = [
        "Osmosis is the movement of water across a membrane from low to high solute concentration.",
        "Diffusion is the movement of particles from high to low concentration.",
        "Mitosis is the division of a cell into two identical cells.",
    ]
    pdf_bytes = _encrypt_pdf(_sample_pdf(lines), user_password="", owner_password="owner", algorithm=algorithm)
    text, warnings = parse_pdf(pdf_bytes)
    assert "Osmosis" in text and "Mitosis" in text
    assert warnings == []


@pytest.mark.parametrize("algorithm", ["RC4-40", "RC4-128", "AES-128", "AES-256"])
def test_password_protected_pdf_raises_pdf_password(algorithm):
    pdf_bytes = _encrypt_pdf(
        _sample_pdf(["Osmosis is the movement of water across a membrane."]),
        user_password="secret",
        owner_password="owner",
        algorithm=algorithm,
    )
    with pytest.raises(ParserError) as err:
        parse_pdf(pdf_bytes)
    assert err.value.code == "PDF_PASSWORD"
    assert err.value.status_code == 400
    assert err.value.detail == EXPECTED_DETAIL
    assert PDF_PASSWORD_DETAIL == EXPECTED_DETAIL


def test_password_pdf_document_endpoint_returns_400_and_stores_nothing(client):
    subject_id = _subject(client)
    pdf_bytes = _encrypt_pdf(
        _sample_pdf(["Osmosis is the movement of water across a membrane."]),
        user_password="secret",
        owner_password="owner",
        algorithm="AES-256",
    )
    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("locked.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 400
    assert res.json() == {"code": "PDF_PASSWORD", "detail": EXPECTED_DETAIL}
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0


def test_aes256_permissions_only_pdf_upload_generates_questions(client):
    subject_id = _subject(client)
    lines = [
        "Osmosis is the movement of water across a membrane from low to high solute concentration.",
        "Diffusion is the movement of particles from high to low concentration.",
        "The three types of muscle are skeletal muscle, cardiac muscle, and smooth muscle.",
        "Meiosis was first described in 1876 by Oscar Hertwig.",
        "Mitosis is the division of a cell into two identical cells.",
    ]
    pdf_bytes = _encrypt_pdf(_sample_pdf(lines), user_password="", owner_password="owner", algorithm="AES-256")
    res = client.post(
        "/api/uploads",
        data={
            "subject_id": str(subject_id),
            "upload_id": str(uuid.uuid4()),
            "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
        },
        files={"file": ("aes_perms.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 202, res.text
    job_id = res.json()["job_id"]
    asyncio.run(jobs.execute_job(job_id))
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "ready"
    assert job["result"]["questions_count"] > 0


@pytest.mark.parametrize("algorithm", ["RC4-128", "AES-128", "AES-256"])
def test_password_pdf_upload_without_ai_says_so(client, algorithm):
    """The way the installed app takes: the rule generator reads the file, not parse_pdf."""
    subject_id = _subject(client)
    pdf_bytes = _encrypt_pdf(_sample_pdf(["Osmosis is the movement of water."]), user_password="secret", owner_password="owner", algorithm=algorithm)
    res = client.post(
        "/api/uploads",
        data={"subject_id": str(subject_id), "upload_id": str(uuid.uuid4()), "sha256": hashlib.sha256(pdf_bytes).hexdigest()},
        files={"file": ("locked.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 202, res.text
    asyncio.run(jobs.execute_job(res.json()["job_id"]))
    job = client.get(f"/api/jobs/{res.json()['job_id']}").json()
    assert (job["status"], job["error"]) == ("failed", {"code": "PDF_PASSWORD", "detail": EXPECTED_DETAIL})
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0


def test_frontend_shows_server_pdf_password_sentence():
    root = Path(__file__).resolve().parents[2]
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
    json: async () => ({{ code: "PDF_PASSWORD", detail: {json.dumps(EXPECTED_DETAIL)} }}),
  }}),
}};
vm.runInNewContext(snippet + "; globalThis.__out = {{ jobErrorText, api, ERROR_CODE_MAP }};", ctx);
(async () => {{
  const {{ jobErrorText, api, ERROR_CODE_MAP }} = ctx.__out;
  let apiMsg = "";
  try {{
    await api("/api/subjects/1/documents", {{ method: "POST" }});
  }} catch (e) {{
    apiMsg = e.message;
  }}
  const jobMsg = jobErrorText({{ code: "PDF_PASSWORD", detail: {json.dumps(EXPECTED_DETAIL)} }});
  console.log(JSON.stringify({{
    mapText: ERROR_CODE_MAP.PDF_PASSWORD,
    apiMsg,
    jobMsg,
  }}));
}})();
"""
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    res = json.loads(proc.stdout)
    assert res["mapText"] == EXPECTED_DETAIL
    assert res["apiMsg"] == EXPECTED_DETAIL
    assert res["jobMsg"] == EXPECTED_DETAIL
