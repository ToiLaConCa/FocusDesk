"""API endpoint for organizing a subject's questions by chapter and difficulty."""

import json
import sqlite3
from collections.abc import Mapping
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from .auth import get_current_user
from .database import db_session
from .logic.organize import DIFFICULTY_LEVELS, organize_questions
from .logic.question_kinds import ASKED_KINDS

router = APIRouter(prefix="/api", tags=["questions"])


def _serialize_organized_question(row: Mapping[str, Any]) -> dict[str, Any]:
    raw_options = row.get("options_json") or "[]"
    try:
        options = json.loads(raw_options)
        if not isinstance(options, list):
            options = []
    except (TypeError, ValueError):
        options = []

    raw_source_file = row.get("source_file")
    source_file = (
        raw_source_file.strip()
        if isinstance(raw_source_file, str) and raw_source_file.strip()
        else None
    )

    return {
        "id": row["id"],
        "subject_id": row["subject_id"],
        "chunk_id": row.get("chunk_id"),
        "session_id": row.get("session_id"),
        "question": row["question"],
        "options": options,
        "correct_index": row["correct_index"],
        "explanation": row["explanation"],
        "flashcard_front": row["flashcard_front"],
        "flashcard_back": row["flashcard_back"],
        "source_excerpt": row.get("source_excerpt") or "",
        "source_file": source_file,
        "gen_source": row.get("gen_source") or "offline-fallback",
        "origin": row["origin"],
        "dang": row["dang"],
        "bloom": row.get("bloom"),
        "difficulty": row["difficulty"],
        "chapter": row["chapter"],
        "wrong_count": int(row.get("wrong_count") or 0),
        "repetitions": int(row.get("repetitions") or 0),
        "next_review_date": row.get("next_review_date"),
        "created_at": row.get("created_at"),
    }


def _fetch_subject_questions(
    conn: sqlite3.Connection,
    user_id: str,
    subject_id: int,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT q.*, c.chapter AS chunk_chapter, d.filename AS source_file
        FROM questions q
        LEFT JOIN chunks c
            ON c.id = q.chunk_id
           AND c.user_id = q.user_id
        LEFT JOIN documents d
            ON d.id = c.document_id
           AND d.user_id = q.user_id
        WHERE q.subject_id = ?
          AND q.user_id = ?
          AND (q.is_reported = 0 OR q.is_reported IS NULL)
          AND q.dang IN """ + ASKED_KINDS + """
        ORDER BY
            CASE
                WHEN q.chunk_id IS NULL OR c.id IS NULL OR TRIM(COALESCE(c.chapter, '')) = ''
                THEN 1
                ELSE 0
            END ASC,
            c.document_id ASC,
            c.chunk_index ASC,
            q.id ASC
        """,
        (subject_id, user_id),
    ).fetchall()
    return [dict(r) for r in rows]


@router.get("/subjects/{subject_id}/questions")
def get_subject_questions_organized(
    subject_id: int,
    current_user: Annotated[dict[str, Any], Depends(get_current_user)],
    chapter: str | None = None,
) -> dict[str, Any]:
    """Return unreported questions for one subject grouped by chapter > difficulty."""
    user_id = current_user["id"]

    with db_session() as conn:
        subj = conn.execute(
            "SELECT id FROM subjects WHERE id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()
        if not subj:
            raise HTTPException(
                status_code=404,
                detail={"detail": "Không tìm thấy môn học.", "code": "NOT_FOUND"},
            )
        rows = _fetch_subject_questions(conn, user_id, subject_id)

    organized = organize_questions(rows, chapter=chapter)
    for group in organized["groups"]:
        for diff in DIFFICULTY_LEVELS:
            group["by_difficulty"][diff] = [
                _serialize_organized_question(q) for q in group["by_difficulty"][diff]
            ]

    return {
        "subject_id": subject_id,
        **organized,
    }
