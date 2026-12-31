"""Parts of a document: list them, make questions for some of them (CONTRACT C28)."""

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from . import clock
from .auth import get_current_user
from .database import db_session
from .jobs import get_job_by_id, store_parts, worker
from .logic import rule_questions
from .logic.question_kinds import ASKED_KINDS
from .models import GeneratePartsRequest
from .parser import ParserError

router = APIRouter(prefix="/api/documents", tags=["documents"])
User = Annotated[dict[str, Any], Depends(get_current_user)]


def _document(conn: sqlite3.Connection, doc_id: int, user_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM documents WHERE id = ? AND user_id = ?", (doc_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail={"detail": "Không tìm thấy tài liệu.", "code": "DOCUMENT_NOT_FOUND"})
    return row


def _parts(conn: sqlite3.Connection, doc_id: int, today: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT p.id, p.thu_tu, p.tieu_de, p.trang_dau, p.trang_cuoi, p.so_tu, p.trang_thai, p.loi_nhan,
               COUNT(q.id) AS questions,
               COUNT(q.id) FILTER (WHERE q.last_result IS NULL) AS unseen,
               COUNT(q.id) FILTER (WHERE q.last_result IS NOT NULL AND q.next_review_date <= ?) AS due
        FROM phan p
        LEFT JOIN questions q ON q.phan_id = p.id AND COALESCE(q.is_reported, 0) = 0
            AND q.dang IN """ + ASKED_KINDS + """
        WHERE p.document_id = ? GROUP BY p.id ORDER BY p.thu_tu
        """,
        (today, doc_id),
    )
    return [dict(row) for row in rows]


@router.get("/{doc_id}/parts")
def list_parts(doc_id: int, user: User) -> dict[str, Any]:
    with db_session() as conn:
        document = _document(conn, doc_id, user["id"])
        job = conn.execute(
            """
            SELECT id FROM jobs WHERE user_id = ? AND type = 'phan' AND status NOT IN ('ready', 'failed')
                AND json_extract(result_json, '$.document_id') = ? ORDER BY rowid DESC LIMIT 1
            """,
            (user["id"], doc_id),
        ).fetchone()
        return {
            "document_id": doc_id, "subject_id": document["subject_id"], "filename": document["filename"],
            "parts": _parts(conn, doc_id, clock.today_str()), "job_id": job["id"] if job else None,
        }


@router.post("/{doc_id}/parts")
def divide_document(doc_id: int, user: User) -> dict[str, Any]:
    """For a document from before the parts existed. One that has parts keeps them."""
    with db_session() as conn:
        document = dict(_document(conn, doc_id, user["id"]))
        divided = _parts(conn, doc_id, clock.today_str())
    if not divided:
        path = Path(document["stored_path"])
        try:
            parts = rule_questions.read_document(path, path.read_bytes(), path.suffix.lower().lstrip(".")).parts(document["filename"])
        except FileNotFoundError as error:
            raise HTTPException(status_code=409, detail={
                "detail": "Không còn file gốc của tài liệu này. Hãy thêm lại file.", "code": "SOURCE_MISSING"}) from error
        except ParserError as error:
            raise HTTPException(status_code=422, detail={"detail": error.detail, "code": error.code}) from error
        except rule_questions.UnreadableDocument as error:
            raise HTTPException(status_code=422, detail={"detail": str(error), "code": "PARSE_FAILED"}) from error
        with db_session(mode="immediate") as conn:
            _document(conn, doc_id, user["id"])
            store_parts(conn, user["id"], doc_id, parts)
    return list_parts(doc_id, user)


@router.post("/{doc_id}/generate", status_code=202)
def generate_for_parts(doc_id: int, payload: GeneratePartsRequest, user: User) -> dict[str, Any]:
    """One background job for the chosen parts. The same choice again while it runs gives the same job."""
    wanted = sorted(set(payload.phan_ids))
    with db_session(mode="immediate") as conn:
        document = _document(conn, doc_id, user["id"])
        known = {row["id"] for row in conn.execute("SELECT id FROM phan WHERE document_id = ?", (doc_id,))}
        if not known.issuperset(wanted):
            raise HTTPException(status_code=422, detail={"detail": "Có phần không thuộc tài liệu này.", "code": "INVALID_PARTS"})
        asked = json.dumps({"document_id": doc_id, "phan_ids": wanted})
        running = conn.execute(
            "SELECT id FROM jobs WHERE user_id = ? AND type = 'phan' AND status NOT IN ('ready', 'failed')"
            " AND json_extract(result_json, '$.phan_ids') = json(?)",
            (user["id"], json.dumps(wanted)),
        ).fetchone()
        job_id = running["id"] if running else str(uuid.uuid4())
        if not running:
            conn.execute(
                "INSERT INTO jobs (id, user_id, subject_id, type, filename, stored_path, result_json) VALUES (?, ?, ?, 'phan', ?, ?, ?)",
                (job_id, user["id"], document["subject_id"], document["filename"], document["stored_path"], asked),
            )
            conn.execute("INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'job', ?, 'create')", (user["id"], job_id))
    worker.wake()
    job = get_job_by_id(job_id, user["id"])
    return {"job_id": job_id, "status": job["status"] if job else "received"}
