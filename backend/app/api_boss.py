"""Boss battle status and creation API (docs/CONTRACT.md C22)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi import Path as PathParam

from . import clock
from .answer_log import event_times, subject_boss_review_stats
from .answering import clock_limit
from .api_game import subject_days
from .api_practice import _serialize_practice_question
from .auth import get_current_user
from .boss_battles import battle_total, finish_battles
from .database import db_session
from .logic import boss as boss_logic
from .logic.exp import load_game_config
from .logic.organize import resolve_chapter
from .logic.question_kinds import CHOICE_KINDS
from .logic.signals import normalize_bloom_level
from .models import BossBattleCreate

router = APIRouter(prefix="/api", tags=["boss"])


def _ensure_subject(conn: sqlite3.Connection, user_id: str, subject_id: int) -> None:
    row = conn.execute(
        "SELECT id FROM subjects WHERE id = ? AND user_id = ?",
        (subject_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Không tìm thấy môn học.", "code": "NOT_FOUND"},
        )


def _battle_end_times(
    conn: sqlite3.Connection,
    user_id: str,
    battles: list[dict[str, Any]],
) -> dict[int, tuple[datetime | None, str | None]]:
    finished_ids = [int(b["id"]) for b in battles if b.get("result") is not None]
    if not finished_ids:
        return {}

    ans_rows = conn.execute(
        """
        SELECT battle_id, event_id
        FROM boss_answers
        WHERE user_id = ? AND battle_id IN (SELECT CAST(value AS INTEGER) FROM json_each(?))
        """,
        (user_id, json.dumps(finished_ids)),
    ).fetchall()

    by_battle: dict[int, list[str]] = {}
    all_event_ids: list[str] = []
    for r in ans_rows:
        bid = int(r["battle_id"])
        eid = str(r["event_id"])
        by_battle.setdefault(bid, []).append(eid)
        all_event_ids.append(eid)

    times = event_times(conn, user_id, all_event_ids)
    cuts: dict[int, tuple[datetime | None, str | None]] = {}
    for b in battles:
        if b.get("result") is None:
            continue
        bid = int(b["id"])
        ans_times = [at for at, _ in (times[eid] for eid in by_battle.get(bid, ()) if eid in times) if at is not None]
        end_at = max(ans_times) if ans_times else None
        cuts[bid] = (end_at, b.get("finished_on"))
    return cuts


def _load_subject_boss_context(
    conn: sqlite3.Connection,
    user_id: str,
    subject_id: int,
    rules: dict[str, Any],
) -> dict[str, Any]:
    study_days_map = {row["local_date"]: row["answers"] for row in subject_days(conn, user_id, subject_id)}

    battle_rows = conn.execute(
        """
        SELECT *
        FROM boss_battles
        WHERE user_id = ? AND subject_id = ?
        ORDER BY number ASC, attempt ASC
        """,
        (user_id, subject_id),
    ).fetchall()
    all_battles = [dict(r) for r in battle_rows]
    finished_battles = [b for b in all_battles if b.get("result") is not None]
    active_battle = next((b for b in reversed(all_battles) if b.get("result") is None), None)

    today_str = clock.today_str()
    stand = boss_logic.standing(rules, study_days_map, finished_battles, today_str)

    end_cuts = _battle_end_times(conn, user_id, finished_battles)
    passed_rows: list[tuple[int, str, tuple[datetime | None, str | None] | None]] = []
    for p in stand["passed"]:
        num = int(p["number"])
        rows = [b for b in finished_battles if int(b["number"]) == num]
        winner = next((b for b in rows if b.get("result") == "won"), None)
        chosen = winner or next((b for b in rows if int(b.get("attempt", 1)) >= 2 and b.get("result") == "lost"), None)
        cut = end_cuts.get(int(chosen["id"])) if chosen is not None else None
        passed_rows.append((num, str(p["kind"]), cut))

    last_main_idx = max((i for i, (_, k, _) in enumerate(passed_rows) if k == "main"), default=-1)
    last_main_num = passed_rows[last_main_idx][0] if last_main_idx >= 0 else 0
    main_cut = passed_rows[last_main_idx][2] if last_main_idx >= 0 else None
    chapter_cuts = [cut for _, _, cut in passed_rows[last_main_idx + 1 :] if cut is not None]
    last_boss_cut = passed_rows[-1][2] if passed_rows else None

    due_right_counts, in_chapter_qids = subject_boss_review_stats(
        conn,
        user_id,
        subject_id,
        clock_limit(),
        main_cut=main_cut,
        chapter_cuts=chapter_cuts,
        last_boss_cut=last_boss_cut,
    )

    used_cards = 0
    for b in all_battles:
        if int(b["number"]) > last_main_num:
            used_cards += len(json.loads(b.get("cards") or "[]"))

    cards_info = boss_logic.card_stock(rules, due_right_counts, used_cards)

    return {
        "standing": stand,
        "all_battles": all_battles,
        "active_battle": active_battle,
        "cards": cards_info,
        "in_chapter_qids": in_chapter_qids,
    }


def _fetch_candidate_questions(
    conn: sqlite3.Connection,
    user_id: str,
    subject_id: int,
    in_chapter_qids: set[int],
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT q.*,
               EXISTS(
                   SELECT 1 FROM study_logs sl
                   WHERE sl.question_id = q.id AND sl.user_id = q.user_id
               ) AS has_study_log
        FROM questions q
        WHERE q.user_id = ? AND q.subject_id = ? AND q.dang IN """ + CHOICE_KINDS + """
        ORDER BY q.id ASC
        """,
        (user_id, subject_id),
    ).fetchall()
    result: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["in_chapter"] = int(item["id"]) in in_chapter_qids
        result.append(item)
    return result


def _serialize_battle_questions(
    conn: sqlite3.Connection,
    user_id: str,
    q_ids: list[int],
) -> dict[int, dict[str, Any]]:
    if not q_ids:
        return {}
    rows = conn.execute(
        """
        SELECT q.*, c.chapter AS chunk_chapter, d.filename AS source_file
        FROM questions q
        LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
        LEFT JOIN documents d ON d.id = c.document_id AND d.user_id = q.user_id
        WHERE q.user_id = ?
          AND (q.is_reported = 0 OR q.is_reported IS NULL)
          AND q.id IN (SELECT CAST(value AS INTEGER) FROM json_each(?))
        """,
        (user_id, json.dumps(q_ids)),
    ).fetchall()
    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        row_dict = dict(r)
        item = _serialize_practice_question(row_dict)
        item["chapter"] = resolve_chapter(row_dict.get("chunk_chapter"))
        item["bloom_level"] = normalize_bloom_level(row_dict.get("bloom"))
        out[int(row_dict["id"])] = item
    return out


def _serialize_battle(
    conn: sqlite3.Connection,
    user_id: str,
    battle_row: dict[str, Any],
) -> dict[str, Any]:
    q_ids = [int(x) for x in json.loads(battle_row["questions"])]
    spare_ids = [int(x) for x in json.loads(battle_row.get("spares") or "[]")]
    by_id = _serialize_battle_questions(conn, user_id, q_ids + spare_ids)

    questions = [by_id[qid] for qid in q_ids if qid in by_id]
    spares = [by_id[qid] for qid in spare_ids if qid in by_id]

    ans_rows = conn.execute(
        """
        SELECT turn, question_id, correct, cards, swapped_id
        FROM boss_answers
        WHERE battle_id = ? AND user_id = ?
        ORDER BY turn ASC
        """,
        (int(battle_row["id"]), user_id),
    ).fetchall()
    answers = [
        {
            "turn": int(r["turn"]),
            "question_id": int(r["question_id"]),
            "correct": bool(r["correct"]),
            "cards": json.loads(r["cards"] or "[]"),
            "swapped": r["swapped_id"],
        }
        for r in ans_rows
    ]

    return {
        "id": int(battle_row["id"]),
        "number": int(battle_row["number"]),
        "kind": battle_row["kind"],
        "attempt": int(battle_row["attempt"]),
        "hp": int(battle_row["hp"]),
        "hearts": int(battle_row["hearts"]),
        "cards": json.loads(battle_row.get("cards") or "[]"),
        "total": battle_total(conn, battle_row),
        "questions": questions,
        "spares": spares,
        "answers": answers,
    }


@router.get("/boss")
def get_boss_status(
    subject_id: int,
    current_user: Annotated[dict[str, Any], Depends(get_current_user)],
) -> dict[str, Any]:
    """Return boss availability, card stock, past results, and any active battle."""
    with db_session() as conn:
        _ensure_subject(conn, current_user["id"], subject_id)
        return _boss_status(conn, current_user["id"], subject_id)


SHELF_PLACES = 4


@router.get("/boss/shelf")
def get_boss_shelf(current_user: Annotated[dict[str, Any], Depends(get_current_user)]) -> dict[str, Any]:
    """The trophies and the bosses that come next, over all subjects: two of each, more of one when there are fewer of the other."""
    user_id = current_user["id"]
    rules = load_game_config()["boss"]
    today = clock.today_str()
    won: list[dict[str, Any]] = []
    ahead: list[dict[str, Any]] = []
    with db_session() as conn:
        battles: dict[int, list[dict[str, Any]]] = {}
        for row in conn.execute(
            "SELECT id, subject_id, number, attempt, kind, result, stars, finished_on FROM boss_battles WHERE user_id = ? AND result IS NOT NULL",
            (user_id,),
        ):
            battles.setdefault(row["subject_id"], []).append(dict(row))
        for subject in conn.execute("SELECT id, name FROM subjects WHERE user_id = ? ORDER BY id", (user_id,)).fetchall():
            fought = battles.get(subject["id"], [])
            study_days = {row["local_date"]: row["answers"] for row in subject_days(conn, user_id, subject["id"])}
            stand = boss_logic.standing(rules, study_days, fought, today)
            place = {"subject_id": subject["id"], "subject": subject["name"]}
            won += [
                {**place, "day": rules["days_per_boss"] * b["number"], "kind": b["kind"], "stars": b["stars"], "date": b["finished_on"], "id": b["id"]}
                for b in fought if b["result"] == "won"
            ]
            ahead.append({**place, "day": rules["days_per_boss"] * stand["number"], "kind": stand["kind"], "days_left": stand["days_left"]})
    won.sort(key=lambda b: (b["date"], b.pop("id")), reverse=True)
    ahead.sort(key=lambda b: b["days_left"])
    half = SHELF_PLACES // 2
    shown = won[: max(half, SHELF_PLACES - len(ahead))]
    return {"won": len(won), "items": shown + ahead[: SHELF_PLACES - len(shown)]}


def _boss_status(conn: sqlite3.Connection, user_id: str, subject_id: int) -> dict[str, Any]:
    rules = load_game_config()["boss"]
    ctx = _load_subject_boss_context(conn, user_id, subject_id, rules)
    stand = ctx["standing"]
    active = ctx["active_battle"]

    if active is not None:
        available = True
        reason: str | None = None
        battle_out = _serialize_battle(conn, user_id, active)
    else:
        battle_out = None
        if stand["available"]:
            candidates = _fetch_candidate_questions(conn, user_id, subject_id, ctx["in_chapter_qids"])
            if boss_logic.pick_questions(rules, stand["kind"], candidates) is None:
                available = False
                reason = "NOT_ENOUGH_QUESTIONS"
            else:
                available = True
                reason = None
        else:
            available = False
            reason = stand["reason"]

    return {
        "rules": rules,
        "study_days": stand["study_days"],
        "number": stand["number"],
        "kind": stand["kind"],
        "passed": stand["passed"],
        "days_left": stand["days_left"],
        "available": available,
        "reason": reason,
        "cards": ctx["cards"],
        "battle": battle_out,
    }


@router.post("/boss/battles/{battle_id}/settle")
def settle_boss_battle(
    battle_id: Annotated[int, PathParam(ge=1, lt=2**63)],
    current_user: Annotated[dict[str, Any], Depends(get_current_user)],
) -> dict[str, Any]:
    """The device has sent all its answers: write the result if they decide the battle. Returns what GET /boss returns."""
    user_id = current_user["id"]
    with db_session(mode="immediate") as conn:
        battle = conn.execute(
            "SELECT subject_id FROM boss_battles WHERE id = ? AND user_id = ?", (battle_id, user_id)
        ).fetchone()
        if battle is None:
            raise HTTPException(status_code=404, detail={"detail": "Không tìm thấy trận boss.", "code": "NOT_FOUND"})
        finish_battles(conn, user_id, [battle_id], settled=True)
        return _boss_status(conn, user_id, int(battle["subject_id"]))


@router.post("/boss/battles")
def create_or_resume_boss_battle(
    payload: BossBattleCreate,
    current_user: Annotated[dict[str, Any], Depends(get_current_user)],
) -> dict[str, Any]:
    """Create a new boss battle for the current unlocked chapter or return the active one."""
    user_id = current_user["id"]
    rules = load_game_config()["boss"]

    with db_session(mode="immediate") as conn:  # On its own: a refusal below must not undo this.
        _ensure_subject(conn, user_id, payload.subject_id)
        unfinished = conn.execute(
            "SELECT id FROM boss_battles WHERE user_id = ? AND subject_id = ? AND result IS NULL",
            (user_id, payload.subject_id),
        ).fetchall()
        finish_battles(conn, user_id, [row["id"] for row in unfinished])

    with db_session(mode="immediate") as conn:
        _ensure_subject(conn, user_id, payload.subject_id)
        ctx = _load_subject_boss_context(conn, user_id, payload.subject_id, rules)
        active = ctx["active_battle"]
        if active is not None:
            return _serialize_battle(conn, user_id, active)

        stand = ctx["standing"]
        if not stand["available"]:
            raise HTTPException(
                status_code=409,
                detail={"detail": "Chưa mở khóa trận boss.", "code": stand["reason"]},
            )

        raw_cards = payload.cards
        max_cards = int(rules[stand["kind"]]["cards"])
        if (
            not isinstance(raw_cards, list)
            or any(not isinstance(c, str) or c not in boss_logic.VALID_CARDS for c in raw_cards)
            or len(raw_cards) > max_cards
            or len(raw_cards) > int(ctx["cards"]["stock"])
        ):
            raise HTTPException(
                status_code=422,
                detail={"detail": "Danh sách thẻ buff không hợp lệ.", "code": "INVALID_CARDS"},
            )

        first_ids: list[int] = []
        if int(stand["attempt"]) == 2:
            prev_row = next(
                (
                    b
                    for b in ctx["all_battles"]
                    if int(b["number"]) == int(stand["number"]) and int(b["attempt"]) == 1
                ),
                None,
            )
            if prev_row is not None:
                wrong_rows = conn.execute(
                    """
                    SELECT question_id
                    FROM boss_answers
                    WHERE battle_id = ? AND user_id = ? AND correct = 0
                    ORDER BY turn ASC
                    """,
                    (int(prev_row["id"]), user_id),
                ).fetchall()
                first_ids = [int(r["question_id"]) for r in wrong_rows]

        candidates = _fetch_candidate_questions(conn, user_id, payload.subject_id, ctx["in_chapter_qids"])
        spares_needed = raw_cards.count("swap")
        picked = boss_logic.pick_questions(
            rules,
            stand["kind"],
            candidates,
            spares=spares_needed,
            first=first_ids,
        )
        if picked is None:
            raise HTTPException(
                status_code=409,
                detail={"detail": "Chưa đủ câu hỏi đã làm để mở trận boss.", "code": "NOT_ENOUGH_QUESTIONS"},
            )

        started_on = clock.today_str()
        cur = conn.execute(
            """
            INSERT INTO boss_battles (
                user_id, subject_id, number, attempt, kind,
                questions, spares, hp, hearts, cards, started_on
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                payload.subject_id,
                int(stand["number"]),
                int(stand["attempt"]),
                stand["kind"],
                json.dumps(picked["questions"]),
                json.dumps(picked["spares"]),
                int(picked["hp"]),
                int(picked["hearts"]),
                json.dumps(raw_cards),
                started_on,
            ),
        )
        new_row = conn.execute(
            "SELECT * FROM boss_battles WHERE id = ? AND user_id = ?",
            (cur.lastrowid, user_id),
        ).fetchone()
        return _serialize_battle(conn, user_id, dict(new_row))
