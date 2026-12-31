"""Game progress API (EXP, level, streak) computed from activity_log."""

import sqlite3
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from .auth import get_current_user
from .database import db_session
from .logic.exp import (
    compute_exp_from_counts,
    compute_half_exp_from_counts,
    compute_level,
    load_game_config,
)
from .logic.streak import compute_streak, summarize_activity

router = APIRouter(prefix="/api", tags=["game"])


def _fetch_activity_date_counts(conn: sqlite3.Connection, user_id: str) -> dict[str, int]:
    rows = conn.execute(
        """
        SELECT local_date, COUNT(*) AS cnt
        FROM activity_log
        WHERE user_id = ? AND kind != 'boss_bonus'
        GROUP BY local_date
        """,
        (user_id,),
    ).fetchall()
    return {r["local_date"]: int(r["cnt"]) for r in rows if r["local_date"]}


def subject_days(conn: sqlite3.Connection, user_id: str, subject_id: int) -> list[sqlite3.Row]:
    """How many answers of this subject each date has, and how many were right."""
    return conn.execute(
        """
        SELECT local_date, COUNT(*) AS answers, COALESCE(SUM(is_correct = 1), 0) AS correct
        FROM activity_log
        WHERE user_id = ? AND subject_id = ? AND kind != 'boss_bonus' AND local_date IS NOT NULL
        GROUP BY local_date
        ORDER BY local_date
        """,
        (user_id, subject_id),
    ).fetchall()


def study_days_by_subject(conn: sqlite3.Connection, user_id: str) -> dict[int, tuple[int, str]]:
    """How many study days (docs/CONTRACT.md C22) each subject has, and the last one. A subject without any is left out."""
    rows = conn.execute(
        """
        SELECT subject_id, COUNT(*) AS days, MAX(local_date) AS last
        FROM (
            SELECT subject_id, local_date
            FROM activity_log
            WHERE user_id = ? AND kind != 'boss_bonus' AND local_date IS NOT NULL
            GROUP BY subject_id, local_date
            HAVING COUNT(*) >= ?
        )
        GROUP BY subject_id
        """,
        (user_id, load_game_config()["boss"]["min_answers_per_day"]),
    ).fetchall()
    return {row["subject_id"]: (row["days"], row["last"]) for row in rows}


def get_user_streak(
    conn: sqlite3.Connection,
    user_id: str,
    today: date | None = None,
) -> int:
    """Shared streak calculation from activity_log for /game, /bootstrap, and /progress."""
    counts_by_date = _fetch_activity_date_counts(conn, user_id)
    return compute_streak(counts_by_date, today=today)


def get_user_game_state(
    conn: sqlite3.Connection,
    user_id: str,
    today: date | None = None,
) -> dict[str, Any]:
    """Compute full EXP, level, streak, and 365-day activity summary from activity_log."""
    exp_row = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN kind = 'answer' AND is_correct = 1 THEN 1 ELSE 0 END), 0) AS correct_count,
            COALESCE(SUM(CASE WHEN kind = 'answer' AND is_correct = 0 THEN 1 ELSE 0 END), 0) AS wrong_count,
            COALESCE(SUM(CASE WHEN kind = 'answer_half' AND is_correct = 1 THEN 1 ELSE 0 END), 0) AS half_correct,
            COALESCE(SUM(CASE WHEN kind = 'answer_half' AND is_correct = 0 THEN 1 ELSE 0 END), 0) AS half_wrong,
            COALESCE(SUM(CASE WHEN kind = 'boss_bonus' THEN COALESCE(amount, 0) ELSE 0 END), 0) AS preserved_bonus
        FROM activity_log
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()

    correct_count = int(exp_row["correct_count"]) if exp_row else 0
    wrong_count = int(exp_row["wrong_count"]) if exp_row else 0
    half_correct = int(exp_row["half_correct"]) if exp_row else 0
    half_wrong = int(exp_row["half_wrong"]) if exp_row else 0
    preserved_bonus = int(exp_row["preserved_bonus"]) if exp_row else 0

    battle_bonus_row = conn.execute(
        "SELECT COALESCE(SUM(COALESCE(bonus_exp, 0)), 0) AS bonus FROM boss_battles WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    battle_bonus = int(battle_bonus_row["bonus"]) if battle_bonus_row else 0

    cfg = load_game_config()
    total_exp = (
        compute_exp_from_counts(correct_count, wrong_count, cfg)
        + compute_half_exp_from_counts(half_correct, half_wrong, cfg)
        + preserved_bonus
        + battle_bonus
    )
    level_info = compute_level(total_exp, cfg)

    counts_by_date = _fetch_activity_date_counts(conn, user_id)
    streak_info = summarize_activity(counts_by_date, today=today, window_days=365)

    return {
        "exp": level_info["exp"],
        "level": level_info["level"],
        "exp_into_level": level_info["exp_into_level"],
        "exp_for_next": level_info["exp_for_next"],
        "streak": streak_info["streak"],
        "longest_streak": streak_info["longest_streak"],
        "at_risk": streak_info["at_risk"],
        "days": streak_info["days"],
    }


@router.get("/game")
def get_game(current_user: Annotated[dict[str, Any], Depends(get_current_user)]):
    user_id = current_user["id"]
    with db_session() as conn:
        return get_user_game_state(conn, user_id)
