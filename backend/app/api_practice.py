"""Practice API returning a short review set from wrong answers and old material."""

import json
import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BeforeValidator

from .auth import get_current_user
from .database import db_session
from .logic.practice import (
    clamp_practice_size,
    is_reported_question,
    select_practice_questions,
)
from .logic.question_kinds import ASKED_KINDS

router = APIRouter(prefix="/api", tags=["practice"])


def _empty_str_to_none(value: Any) -> Any:
    if isinstance(value, str) and value.strip() == "":
        return None
    return value


OptionalQueryInt = Annotated[int | None, BeforeValidator(_empty_str_to_none)]


def _serialize_practice_question(row: dict[str, Any]) -> dict[str, Any]:
    raw_options = row.get("options_json") or "[]"
    try:
        options = json.loads(raw_options)
    except (TypeError, ValueError):
        options = []

    raw_ef = row.get("ease_factor")
    ease_factor = float(raw_ef) if raw_ef is not None else 2.5

    gen_source = row.get("gen_source") or "offline-fallback"
    raw_source_file = row.get("source_file")
    source_file = (
        raw_source_file.strip()
        if isinstance(raw_source_file, str) and raw_source_file.strip()
        else None
    )
    return {
        "id": row["id"],
        "subject_id": row["subject_id"],
        "session_id": row.get("session_id"),
        "question": row["question"],
        "options": options,
        "correct_index": row["correct_index"],
        "explanation": row["explanation"],
        "flashcard_front": row["flashcard_front"],
        "flashcard_back": row["flashcard_back"],
        "source_excerpt": row.get("source_excerpt") or "",
        "source_file": source_file,
        "next_review_date": row["next_review_date"],
        "repetitions": row["repetitions"],
        "interval_days": int(row.get("interval_days") or 0),
        "ease_factor": ease_factor,
        "wrong_count": row["wrong_count"],
        "last_result": row.get("last_result"),
        "gen_source": gen_source,
        "origin": row["origin"],
        "dang": row["dang"],
        "is_reported": int(row.get("is_reported") or 0),
        "created_at": row.get("created_at"),
        "is_review": False,
    }


def _fetch_user_questions(
    conn: sqlite3.Connection,
    user_id: str,
    subject_id: int | None,
    phan_ids: str | None = None,
) -> list[dict[str, Any]]:
    base_sql = """
        SELECT q.*, d.filename AS source_file,
               EXISTS(
                   SELECT 1 FROM study_logs sl
                   WHERE sl.question_id = q.id AND sl.user_id = q.user_id
               ) AS has_study_log
        FROM questions q
        LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
        LEFT JOIN documents d ON d.id = c.document_id AND d.user_id = q.user_id
        WHERE q.user_id = ? AND q.dang IN """ + ASKED_KINDS + """
    """
    params: list[Any] = [user_id]
    if subject_id is not None:
        base_sql += " AND q.subject_id = ?"
        params.append(subject_id)
    if phan_ids:
        base_sql += " AND q.phan_id IN (SELECT value FROM json_each(?))"
        params.append(json.dumps([int(part) for part in phan_ids.split(",")]))

    rows = conn.execute(base_sql, params).fetchall()
    return [dict(r) for r in rows]


@router.get("/practice")
def get_practice_set(
    current_user: Annotated[dict[str, Any], Depends(get_current_user)],
    subject_id: OptionalQueryInt = None,
    size: OptionalQueryInt = None,
    phan_ids: Annotated[str | None, Query(pattern=r"^\d+(,\d+)*$", max_length=5000)] = None,
):
    """Return a prioritized practice question set without calling AI."""
    user_id = current_user["id"]
    effective_size = clamp_practice_size(size)

    with db_session() as conn:
        candidates = _fetch_user_questions(conn, user_id, subject_id, phan_ids)

    selected = select_practice_questions(candidates, size=effective_size)
    serialized = [_serialize_practice_question(row) for row in selected]
    wrong_priority_count = sum(1 for row in selected if int(row.get("wrong_count") or 0) > 0)

    empty_reason: str | None = None
    if not serialized:
        unreported_count = sum(1 for row in candidates if not is_reported_question(row))
        if unreported_count == 0:
            empty_reason = (
                "Chưa có câu hỏi nào trong ngân hàng để luyện tập lại. "
                "Hãy bắt đầu một phiên học Day trước nhé!"
            )
        else:
            empty_reason = (
                "Chưa có câu nào đã trả lời để luyện tập lại "
                "(các câu chưa làm và câu bị báo cáo được bỏ qua). "
                "Hãy làm bài trong phiên học ngày trước nhé!"
            )

    return {
        "questions": serialized,
        "total": len(serialized),
        "wrong_priority_count": wrong_priority_count,
        "subject_id": subject_id,
        "size": effective_size,
        "empty_reason": empty_reason,
    }
