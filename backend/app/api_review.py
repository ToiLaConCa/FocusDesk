"""The review screen: look through the questions of a document, add, change, put aside and take back (CONTRACT C30)."""

import json
import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from . import clock, config
from .auth import get_current_user
from .database import db_session
from .logic import rule_questions
from .logic.question_edit import InvalidQuestionError, checked, shown_options
from .logic.question_kinds import BY_HAND, DROPPED
from .models import QuestionCreate, QuestionIds, QuestionUpdate

router = APIRouter(prefix="/api", tags=["review"])
User = Annotated[dict[str, Any], Depends(get_current_user)]
PAGE = 50


def _not_found(what: str, code: str) -> HTTPException:
    return HTTPException(status_code=404, detail={"detail": f"Không tìm thấy {what}.", "code": code})


def _changed(conn: sqlite3.Connection, user_id: str, question_id: int, op: str = "update") -> None:
    conn.execute(
        "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'question', ?, ?)", (user_id, str(question_id), op)
    )


def _shown(row: sqlite3.Row) -> dict[str, Any]:
    dropped = bool(row["is_reported"])
    return {
        "id": row["id"], "subject_id": row["subject_id"], "phan_id": row["phan_id"], "dang": row["dang"], "origin": row["origin"],
        "question": row["question"], "options": shown_options(row["dang"], row["options_json"]), "correct_index": row["correct_index"],
        "explanation": row["explanation"], "source_excerpt": row["source_excerpt"] or "",
        "state": "bo" if dropped else "moi" if row["last_result"] is None else "da_hoc",
    }


def _question(conn: sqlite3.Connection, user_id: str, question_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM questions WHERE id = ? AND user_id = ?", (question_id, user_id)).fetchone()
    if row is None:
        raise _not_found("câu hỏi", "QUESTION_NOT_FOUND")
    return row


def _columns(dang: str, **texts: Any) -> dict[str, Any]:
    try:
        return checked(dang, **texts)
    except InvalidQuestionError as error:
        raise HTTPException(status_code=422, detail={"detail": str(error), "code": "INVALID_QUESTION"}) from error


@router.get("/subjects/{subject_id}/review")
def review_questions(
    subject_id: int,
    user: User,
    document_id: int | None = None,
    phan_ids: Annotated[str | None, Query(pattern=r"^\d+(,\d+)*$", max_length=5000)] = None,
    cursor: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=PAGE)] = PAGE,
) -> dict[str, Any]:
    """Questions of every kind in the order they were made, the ones put aside too. `cursor`: the last id already shown."""
    where = """
        FROM questions q LEFT JOIN phan p ON p.id = q.phan_id LEFT JOIN chunks c ON c.id = q.chunk_id
        WHERE q.user_id = ? AND q.subject_id = ? AND (COALESCE(q.is_reported, 0) = 0 OR q.report_reason = ?)
            AND (? IS NULL OR q.phan_id IN (SELECT value FROM json_each(?))) AND (? IS NULL OR COALESCE(p.document_id, c.document_id) = ?)
    """
    chosen = json.dumps([int(part) for part in phan_ids.split(",")]) if phan_ids else None
    values = (user["id"], subject_id, DROPPED, chosen, chosen, document_id, document_id)
    with db_session() as conn:
        if conn.execute("SELECT 1 FROM subjects WHERE id = ? AND user_id = ?", (subject_id, user["id"])).fetchone() is None:
            raise _not_found("môn học", "NOT_FOUND")
        total = conn.execute("SELECT COUNT(*)" + where, values).fetchone()[0]
        rows = conn.execute("SELECT q.*" + where + " AND q.id > ? ORDER BY q.id LIMIT ?", (*values, cursor, limit + 1)).fetchall()
    shown = [_shown(row) for row in rows[:limit]]
    return {"questions": shown, "total": total, "next_cursor": shown[-1]["id"] if len(rows) > limit else None}


def _chunk_of(conn: sqlite3.Connection, user_id: str, subject_id: int, phan_id: int, text: str) -> int | None:
    """The chunk of the part's document that is most like the text: it gives the question its chapter."""
    document = conn.execute(
        "SELECT p.document_id FROM phan p JOIN documents d ON d.id = p.document_id WHERE p.id = ? AND p.user_id = ? AND d.subject_id = ?",
        (phan_id, user_id, subject_id),
    ).fetchone()
    if document is None:
        raise HTTPException(status_code=422, detail={"detail": "Phần này không thuộc môn học.", "code": "INVALID_PARTS"})
    chunks = conn.execute("SELECT id, content FROM chunks WHERE document_id = ? ORDER BY chunk_index", (document["document_id"],))
    found = rule_questions.places((row["id"], row["content"]) for row in chunks)
    return rule_questions.nearest(text, found) if found else None


@router.post("/subjects/{subject_id}/questions", status_code=201)
def add_question(subject_id: int, payload: QuestionCreate, user: User) -> dict[str, Any]:
    """The same client_id again gives the question it made the first time."""
    columns = _columns(payload.dang, **payload.model_dump(include={"question", "options", "correct_index", "explanation", "source_excerpt"}))
    user_id, client_id = user["id"], str(payload.client_id)
    with db_session(mode="immediate") as conn:
        if conn.execute("SELECT 1 FROM subjects WHERE id = ? AND user_id = ?", (subject_id, user_id)).fetchone() is None:
            raise _not_found("môn học", "NOT_FOUND")
        made = conn.execute("SELECT * FROM questions WHERE user_id = ? AND client_id = ?", (user_id, client_id)).fetchone()
        if made is None:
            if conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = ?", (user_id,)).fetchone()[0] >= config.MAX_QUESTIONS_PER_USER:
                raise HTTPException(status_code=409, detail={
                    "detail": f"Đã đạt giới hạn tối đa {config.MAX_QUESTIONS_PER_USER} câu hỏi cho mỗi tài khoản.", "code": "QUOTA_EXCEEDED"})
            chunk_id = None
            if payload.phan_id is not None:
                chunk_id = _chunk_of(conn, user_id, subject_id, payload.phan_id, columns["source_excerpt"] or columns["question"])
            question_id = conn.execute(
                """
                INSERT INTO questions (
                    next_review_date, user_id, subject_id, chunk_id, phan_id, client_id, dang, origin, gen_source, question, options_json, correct_index,
                    explanation, source_excerpt, flashcard_front, flashcard_back
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (clock.today_str(), user_id, subject_id, chunk_id, payload.phan_id, client_id, payload.dang, BY_HAND, rule_questions.GEN_SOURCE, *columns.values()),
            ).lastrowid
            _changed(conn, user_id, question_id, "create")
            made = _question(conn, user_id, question_id)
        return _shown(made)


@router.patch("/questions/{question_id}")
def change_question(question_id: int, payload: QuestionUpdate, user: User) -> dict[str, Any]:
    """Only the texts. The schedule, the review log and the origin stay."""
    with db_session(mode="immediate") as conn:
        old = _question(conn, user["id"], question_id)
        before = {
            "question": old["question"], "options": shown_options(old["dang"], old["options_json"]), "correct_index": old["correct_index"],
            "explanation": old["explanation"], "source_excerpt": old["source_excerpt"] or "",
        }
        columns = _columns(old["dang"], **{**before, **payload.model_dump(exclude_none=True)})
        # An older question can have cards with a text of their own: a side changes only with what it asks or answers.
        if columns["question"] == old["question"]:
            columns["flashcard_front"] = old["flashcard_front"]
        if columns["flashcard_back"] == (before["options"][old["correct_index"]] if old["dang"] != "liet_ke" and before["options"] else None):
            columns["flashcard_back"] = old["flashcard_back"]
        conn.execute(
            """
            UPDATE questions SET question = ?, options_json = ?, correct_index = ?, explanation = ?, source_excerpt = ?,
                flashcard_front = ?, flashcard_back = ? WHERE id = ?
            """,
            (*columns.values(), question_id),
        )
        _changed(conn, user["id"], question_id)
        return _shown(_question(conn, user["id"], question_id))


def _set_dropped(user_id: str, ids: list[int], *, drop: bool) -> dict[str, Any]:
    wanted = json.dumps(sorted(set(ids)))
    with db_session(mode="immediate") as conn:
        found = conn.execute("SELECT id, is_reported, report_reason FROM questions WHERE user_id = ? AND id IN (SELECT value FROM json_each(?))",
                             (user_id, wanted)).fetchall()
        if len(found) != len(set(ids)):
            raise _not_found("câu hỏi", "QUESTION_NOT_FOUND")
        # Put aside: only what is not reported. Taken back: only what was put aside, never a reported question.
        turned = [row["id"] for row in found if (not row["is_reported"] if drop else row["is_reported"] and row["report_reason"] == DROPPED)]
        for question_id in turned:
            conn.execute("UPDATE questions SET is_reported = ?, report_reason = ? WHERE id = ?", (int(drop), DROPPED if drop else None, question_id))
            _changed(conn, user_id, question_id)
    return {"ok": True, "changed": turned}


@router.post("/questions/drop")
def drop_questions(payload: QuestionIds, user: User) -> dict[str, Any]:
    """Out of lessons, practice, boss, counts and the offline copy. Nothing is deleted."""
    return _set_dropped(user["id"], payload.ids, drop=True)


@router.post("/questions/restore")
def restore_questions(payload: QuestionIds, user: User) -> dict[str, Any]:
    return _set_dropped(user["id"], payload.ids, drop=False)
