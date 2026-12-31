"""Module xử lý đồng bộ hai chiều theo CONTRACT C9 (Milestone M7):
- GET /sync/pull: Kéo thay đổi nội dung từ server về máy theo cursor (seq change_log)
- POST /sync/push: Đẩy sự kiện học/note từ máy lên server (idempotent theo event_id, LWW cho note)
"""
import json
import logging
import sqlite3
from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from uuid import uuid4

from . import clock
from .answer_log import LoggedAnswer, arrived_in_order, question_answers
from .answering import QuestionNotFoundError, clock_limit, record_answer, resolve_activity_time
from .boss_battles import finish_battles
from .jobs import _format_job_dict
from .logic.daylock import check_session_id_unlocked
from .logic.organize import resolve_chapter
from .logic.question_kinds import ASKED_KINDS
from .models import AnswerGrading

logger = logging.getLogger(__name__)


# A device numbers a note written offline with the time in ms. The server's own ids never get that high.
TEMPORARY_NOTE_ID = 10**12


def _find_note(conn: sqlite3.Connection, user_id: str, client_id: str | None, note_id: Any) -> sqlite3.Row | None:
    """The note an event is about. client_id counts only without a server id: older versions left several notes with one."""
    if str(note_id).isdecimal() and int(note_id) < TEMPORARY_NOTE_ID:
        return conn.execute("SELECT * FROM notes WHERE id = ? AND user_id = ?", (int(note_id), user_id)).fetchone()
    return conn.execute(
        "SELECT * FROM notes WHERE client_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1", (client_id, user_id)
    ).fetchone()


def record_change(conn: sqlite3.Connection, user_id: str, entity: str, entity_id: Any, op: str) -> int:
    """Ghi nhận thay đổi thực thể vào bảng change_log."""
    cur = conn.execute(
        """
        INSERT INTO change_log (user_id, entity, entity_id, op)
        VALUES (?, ?, ?, ?)
        """,
        (user_id, entity, str(entity_id), op),
    )
    return cur.lastrowid


def backfill_change_log_if_empty(conn: sqlite3.Connection, user_id: str) -> None:
    """Nạp các thực thể hiện hữu vào change_log theo từng loại nếu chưa từng được ghi nhận, đảm bảo idempotent và không tạo bản ghi trùng."""
    entity_tables = [
        ("subject", "subjects"),
        ("document", "documents"),
        ("session", "daily_sessions"),
        ("question", "questions"),
        ("note", "notes"),
        ("job", "jobs"),
    ]
    for entity, tbl in entity_tables:
        conn.execute(
            f"""
            INSERT INTO change_log (user_id, entity, entity_id, op)
            SELECT user_id, '{entity}', CAST(id AS TEXT), 'create'
            FROM {tbl} t
            WHERE t.user_id = ?
              AND NOT EXISTS (
                  SELECT 1 FROM change_log c
                  WHERE c.user_id = t.user_id
                    AND c.entity = '{entity}'
                    AND c.entity_id = CAST(t.id AS TEXT)
              )
            """,
            (user_id,),
        )


def pull_changes(conn: sqlite3.Connection, user_id: str, cursor: int = 0, limit: int = 500) -> Dict[str, Any]:
    """Kéo dữ liệu thay đổi từ cursor chỉ định theo CONTRACT C9."""
    limit = max(1, min(limit, 1000))
    if cursor == 0:
        backfill_change_log_if_empty(conn, user_id)

    # Đọc dư 1 bản ghi để xác định has_more
    raw_changes = conn.execute(
        """
        SELECT seq, entity, entity_id, op, ts
        FROM change_log
        WHERE user_id = ? AND seq > ?
        ORDER BY seq ASC
        LIMIT ?
        """,
        (user_id, cursor, limit + 1),
    ).fetchall()

    has_more = len(raw_changes) > limit
    changes_rows = raw_changes[:limit]

    new_cursor = changes_rows[-1]["seq"] if changes_rows else cursor

    deleted_items: List[Dict[str, Any]] = []
    entity_ids: Dict[str, List[str]] = {
        "subject": [],
        "document": [],
        "session": [],
        "question": [],
        "note": [],
        "job": [],
    }

    for row in changes_rows:
        entity = row["entity"]
        ent_id = row["entity_id"]
        op = row["op"]

        if op == "delete":
            deleted_items.append({"entity": entity, "id": str(ent_id)})
        else:
            if entity in entity_ids:
                entity_ids[entity].append(ent_id)

    # Truy vấn nội dung chi tiết theo từng loại thực thể
    subjects: List[Dict[str, Any]] = []
    if entity_ids["subject"]:
        subj_ids = list(dict.fromkeys(entity_ids["subject"]))
        ph = ",".join("?" for _ in subj_ids)
        rows = conn.execute(
            f"SELECT id, name, description, icon, color, created_at FROM subjects WHERE user_id = ? AND id IN ({ph})",
            [user_id, *subj_ids],
        ).fetchall()
        subjects = [dict(r) for r in rows]

    documents: List[Dict[str, Any]] = []
    if entity_ids["document"]:
        doc_ids = list(dict.fromkeys(entity_ids["document"]))
        ph = ",".join("?" for _ in doc_ids)
        rows = conn.execute(
            f"SELECT id, subject_id, filename, file_type, char_count, chunk_count, sha256, uploaded_at FROM documents WHERE user_id = ? AND id IN ({ph})",
            [user_id, *doc_ids],
        ).fetchall()
        documents = [dict(r) for r in rows]

    questions: List[Dict[str, Any]] = []
    if entity_ids["question"]:
        q_ids = list(dict.fromkeys(entity_ids["question"]))
        rows = conn.execute(
            """
            SELECT q.id, q.subject_id, q.session_id, q.chunk_id, q.phan_id, q.question, q.options_json, q.correct_index,
                   q.explanation, q.flashcard_front, q.flashcard_back, q.source_excerpt,
                   q.repetitions, q.interval_days, q.ease_factor, q.next_review_date,
                   q.wrong_count, q.last_result, q.gen_source, q.origin, q.dang, q.is_reported, q.report_reason, q.created_at,
                   c.chapter AS chunk_chapter, d.filename AS source_file
            FROM questions q
            LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
            LEFT JOIN documents d ON d.id = c.document_id AND d.user_id = q.user_id
            WHERE q.user_id = ? AND q.id IN (SELECT CAST(value AS INTEGER) FROM json_each(?)) AND q.dang IN """ + ASKED_KINDS + """
            """,
            (user_id, json.dumps(q_ids)),
        ).fetchall()
        for r in rows:
            qd = dict(r)
            qd["chapter"] = resolve_chapter(qd.pop("chunk_chapter", None))
            raw_sf = qd.get("source_file")
            qd["source_file"] = raw_sf.strip() if isinstance(raw_sf, str) and raw_sf.strip() else None
            if qd.get("options_json"):
                try:
                    qd["options"] = json.loads(qd["options_json"])
                except Exception:
                    qd["options"] = []
            questions.append(qd)

    notes: List[Dict[str, Any]] = []
    if entity_ids["note"]:
        n_ids = list(dict.fromkeys(entity_ids["note"]))
        ph = ",".join("?" for _ in n_ids)
        rows = conn.execute(
            f"""
            SELECT id, subject_id, source_question_id, title, content_md, client_id, client_ts, created_at, updated_at
            FROM notes
            WHERE user_id = ? AND id IN ({ph})
            """,
            [user_id, *n_ids],
        ).fetchall()
        notes = [dict(r) for r in rows]

    sessions: list[dict[str, Any]] = []
    if entity_ids["session"]:
        sess_ids = list(dict.fromkeys(entity_ids["session"]))
        rows = conn.execute(
            """
            SELECT id, subject_id, day_number, session_date, total_questions,
                   completed_questions, correct_count, status, created_at, completed_at
            FROM daily_sessions
            WHERE user_id = ? AND id IN (SELECT CAST(value AS INTEGER) FROM json_each(?))
            """,
            (user_id, json.dumps(sess_ids)),
        ).fetchall()
        sessions = [dict(r) for r in rows]

    jobs: List[Dict[str, Any]] = []
    if entity_ids["job"]:
        j_ids = list(dict.fromkeys(entity_ids["job"]))
        ph = ",".join("?" for _ in j_ids)
        rows = conn.execute(
            f"SELECT * FROM jobs WHERE user_id = ? AND id IN ({ph})",
            [user_id, *j_ids],
        ).fetchall()
        jobs = [_format_job_dict(dict(r)) for r in rows]

    return {
        "cursor": new_cursor,
        "has_more": has_more,
        "changes": {
            "subjects": subjects,
            "documents": documents,
            "sessions": sessions,
            "questions": questions,
            "notes": notes,
            "jobs": jobs,
        },
        "deleted": deleted_items,
    }


def _extract_event_fields(ev: Any) -> tuple[str | None, str | None, dict[str, Any], str | None]:
    if isinstance(ev, Mapping):
        ev_id = ev.get("event_id")
        ev_type = ev.get("type")
        raw_payload = ev.get("payload")
        raw_client_ts = ev.get("client_ts")
    else:
        ev_id = getattr(ev, "event_id", None)
        ev_type = getattr(ev, "type", None)
        raw_payload = getattr(ev, "payload", None)
        raw_client_ts = getattr(ev, "client_ts", None)
    payload = raw_payload if isinstance(raw_payload, dict) else {}
    return ev_id, ev_type, payload, raw_client_ts


def _schedule_after(answer: LoggedAnswer) -> dict[str, Any] | None:
    """The schedule this answer led to when it arrived, or None if the row cannot give it."""
    repetitions, interval_days, ease_factor = answer.after
    if not isinstance(repetitions, int) or not isinstance(ease_factor, (int, float)):
        return None
    try:
        due = date.fromisoformat(answer.local_date) + timedelta(days=interval_days)
    except (TypeError, ValueError, OverflowError):
        return None
    return {
        "next_review_date": due.isoformat(), "interval_days": interval_days,
        "repetitions": repetitions, "ease_factor": ease_factor,
    }


def _answer_results(
    conn: sqlite3.Connection, user_id: str, event_ids: list[str],
) -> dict[str, dict[str, Any]]:
    if not event_ids:
        return {}
    # Replays must use the schedule after this event, even after later reviews. Once answers of a question
    # arrived out of order, or a row is unreadable, its steps are not its schedule: send the current one.
    wanted = set(event_ids)
    questions = conn.execute(
        """
        SELECT DISTINCT r.question_id, q.id, q.next_review_date, q.interval_days, q.repetitions, q.ease_factor
        FROM review_log r LEFT JOIN questions q ON q.id = r.question_id AND q.user_id = r.user_id
        WHERE r.user_id = ? AND r.event_id IN (SELECT value FROM json_each(?))
        """,
        (user_id, json.dumps(event_ids)),
    ).fetchall()
    too_late = clock_limit()
    results: dict[str, dict[str, Any]] = {}
    for q in questions:
        answers = question_answers(conn, user_id, q["question_id"], too_late)
        # Without its question (deleted since) there is no current schedule, only the steps.
        use_steps = q["id"] is None or arrived_in_order(answers)
        current = {name: q[name] for name in ("next_review_date", "interval_days", "repetitions", "ease_factor")}
        counted = None  # The schedule after the last review that moved it.
        for answer in answers:
            if not answer.skip_schedule and not answer.kept_schedule:
                counted = _schedule_after(answer)
            if answer.event_id not in wanted or None in answer.after:  # From before DB v11.
                continue
            step = counted if use_steps and not answer.skip_schedule else None
            if step is None and q["id"] is None:
                continue
            quality = answer.quality if isinstance(answer.quality, int) else None
            results[answer.event_id] = {"quality": quality, "result": answer.result, **(step or current)}
    return results


def push_events(
    conn: sqlite3.Connection,
    user_id: str,
    device_id: str,
    events: List[Any],
) -> Dict[str, Any]:
    """Xử lý đẩy sự kiện đồng bộ từ client lên server theo CONTRACT C9."""
    accepted: List[str] = []
    duplicate: List[str] = []
    rejected: List[Dict[str, Any]] = []

    answer_ids: list[str] = []
    touched_battles: set[int] = set()
    for ev in events:
        ev_id, ev_type, payload, raw_client_ts = _extract_event_fields(ev)
        client_ts = raw_client_ts or clock.now().isoformat()

        if not ev_id or not ev_type:
            continue

        # RELEASE must never commit the request, even with a deferred db_session.
        if not conn.in_transaction:
            conn.execute("BEGIN")
        # SQLite identifiers cannot be bound. Only a locally generated hex suffix is used.
        savepoint = "sync_event_" + uuid4().hex
        conn.execute("SAVEPOINT " + savepoint)
        applied = False
        try:
            existing_event = conn.execute(
                "SELECT event_id FROM sync_events WHERE user_id = ? AND event_id = ?",
                (user_id, ev_id),
            ).fetchone()
            if existing_event:
                if ev_type == "answer":
                    answer_ids.append(ev_id)
                duplicate.append(ev_id)
                continue

            if ev_type == "answer":
                try:
                    grading = AnswerGrading.model_validate(payload)
                except ValueError:
                    rejected.append({"event_id": ev_id, "code": "INVALID_PAYLOAD"})
                    continue

                q_id = payload.get("question_id")
                if not q_id:
                    rejected.append({"event_id": ev_id, "code": "MISSING_QUESTION_ID"})
                    continue

                if isinstance(q_id, (dict, list, bool)):
                    rejected.append({"event_id": ev_id, "code": "QUESTION_NOT_FOUND"})
                    continue

                q_row = conn.execute(
                    "SELECT id, subject_id, session_id FROM questions WHERE id = ? AND user_id = ?",
                    (q_id, user_id),
                ).fetchone()
                if q_row is None:
                    rejected.append({"event_id": ev_id, "code": "QUESTION_NOT_FOUND"})
                    continue

                raw_sess_id = payload.get("session_id")
                target_sess_id = (
                    raw_sess_id
                    if isinstance(raw_sess_id, int) and not isinstance(raw_sess_id, bool) and raw_sess_id > 0
                    else (q_row["session_id"] if raw_sess_id is None else None)
                )
                if isinstance(target_sess_id, int) and not isinstance(target_sess_id, bool) and target_sess_id > 0:
                    subj_sessions = [
                        dict(r)
                        for r in conn.execute(
                            "SELECT id, day_number, status FROM daily_sessions WHERE subject_id = ? AND user_id = ?",
                            (q_row["subject_id"], user_id),
                        ).fetchall()
                    ]
                    sess_lock = check_session_id_unlocked(subj_sessions, target_sess_id)
                    if not sess_lock.allowed:
                        rejected.append({"event_id": ev_id, "code": "DAY_LOCKED"})
                        continue

                try:
                    result = record_answer(
                        conn,
                        user_id=user_id,
                        question_id=q_id,
                        event_id=ev_id,
                        mode=grading.mode,
                        selected_index=payload.get("selected_index"),
                        quality=grading.quality,
                        confidence=grading.confidence,
                        dont_know=grading.dont_know,
                        response_ms=grading.response_ms,
                        answer_text=grading.answer_text,
                        used_hint=grading.used_hint,
                        session_id=raw_sess_id,
                        local_date=payload.get("local_date"),
                        local_hour=payload.get("local_hour"),
                        client_ts=raw_client_ts,
                        battle=payload.get("battle"),
                    )
                except ValueError:
                    rejected.append({"event_id": ev_id, "code": "INVALID_PAYLOAD"})
                    continue
                except QuestionNotFoundError:
                    rejected.append({"event_id": ev_id, "code": "QUESTION_NOT_FOUND"})
                    continue

                if result.duplicate:
                    answer_ids.append(ev_id)
                    duplicate.append(ev_id)
                    continue

                if result.battle_id is not None:
                    touched_battles.add(result.battle_id)

                if result.session_updated and isinstance(target_sess_id, int) and target_sess_id > 0:
                    record_change(conn, user_id, "session", target_sess_id, "update")

            elif ev_type == "mood":
                # Ghi nhận mood hôm nay
                mood_val = payload.get("mood")
                if mood_val not in ("tired", "normal", "hyped"):
                    rejected.append({"event_id": ev_id, "code": "INVALID_MOOD"})
                    continue
                date_str = payload.get("date") or resolve_activity_time(client_ts=client_ts)[0]
                conn.execute(
                    """
                    INSERT INTO mood_logs (user_id, mood, date, created_at)
                    VALUES (?, ?, ?, datetime('now'))
                    ON CONFLICT(user_id, date) DO UPDATE SET mood = excluded.mood, created_at = excluded.created_at
                    """,
                    (user_id, mood_val, date_str),
                )

            elif ev_type == "note_upsert":
                # Thao tác Note với giải quyết xung đột Last-Write-Wins (LWW)
                note_id = payload.get("id")
                client_id = payload.get("client_id") or (str(note_id) if note_id and not str(note_id).isdigit() else None)
                subject_id = payload.get("subject_id")
                title = (payload.get("title") or "Ghi chú").strip()
                content_md = payload.get("content_md") or ""
                source_q_id = payload.get("source_question_id")

                existing_note = _find_note(conn, user_id, client_id, note_id)

                if existing_note:
                    # So sánh client_ts theo Last-Write-Wins
                    existing_ts = existing_note["client_ts"] or existing_note["updated_at"]
                    if existing_ts and str(client_ts) < str(existing_ts):
                        # Sự kiện bị thua do client_ts cũ hơn -> ghi nhận log xung đột, không ghi đè
                        conn.execute(
                            """
                            INSERT INTO sync_conflicts (user_id, device_id, event_id, entity, entity_id, conflict_detail)
                            VALUES (?, ?, ?, 'note', ?, ?)
                            """,
                            (
                                user_id,
                                device_id,
                                ev_id,
                                str(existing_note["id"]),
                                f"LWW conflict: incoming client_ts {client_ts} < existing ts {existing_ts}. Note unchanged.",
                            ),
                        )
                        logger.info("Sync LWW note conflict: event %s lost to existing note %s", ev_id, existing_note["id"])
                    else:
                        # Sự kiện thắng hoặc bằng -> cập nhật note
                        conn.execute(
                            """
                            UPDATE notes
                            SET title = ?, content_md = ?, client_ts = ?, updated_at = datetime('now')
                            WHERE id = ?
                            """,
                            (title, content_md, str(client_ts), existing_note["id"]),
                        )
                        record_change(conn, user_id, "note", existing_note["id"], "update")
                else:
                    # Tạo mới note
                    cur = conn.execute(
                        """
                        INSERT INTO notes (user_id, subject_id, title, content_md, source_question_id, client_id, client_ts)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (user_id, subject_id, title, content_md, source_q_id, client_id, str(client_ts)),
                    )
                    new_id = cur.lastrowid
                    record_change(conn, user_id, "note", new_id, "create")

            elif ev_type == "note_delete":
                note_row = _find_note(conn, user_id, payload.get("client_id"), payload.get("id"))
                if note_row:
                    conn.execute("DELETE FROM notes WHERE id = ? AND user_id = ?", (note_row["id"], user_id))
                    record_change(conn, user_id, "note", str(note_row["id"]), "delete")

            else:
                rejected.append({"event_id": ev_id, "code": "UNSUPPORTED_EVENT_TYPE"})
                continue

            # 3. Ghi nhận sự kiện thành công vào sync_events để đảm bảo idempotent
            conn.execute(
                """
                INSERT INTO sync_events (event_id, user_id, device_id, event_type, status)
                VALUES (?, ?, ?, ?, 'accepted')
                """,
                (ev_id, user_id, device_id, ev_type),
            )
            applied = True
            accepted.append(ev_id)
            if ev_type == "answer":
                answer_ids.append(ev_id)

        except Exception as exc:
            logger.exception("Lỗi khi xử lý sync event %s: %s", ev_id, exc)
            rejected.append({"event_id": ev_id, "code": "INTERNAL_ERROR"})
        finally:
            # Also runs on validation and duplicate early exits.
            if not applied:
                conn.execute("ROLLBACK TO " + savepoint)
            conn.execute("RELEASE " + savepoint)

    finish_battles(conn, user_id, touched_battles)

    return {
        "accepted": accepted,
        "duplicate": duplicate,
        "rejected": rejected,
        "results": _answer_results(conn, user_id, answer_ids),
    }
