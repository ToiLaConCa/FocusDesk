"""The statistics screen: what the learner did (CONTRACT C32) and the three schedulers compared in a simulation (C33)."""

import sqlite3
from datetime import date, timedelta
from functools import lru_cache
from statistics import mean, stdev
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from backend.sim.run import DEFAULT_CASES, EXTRA_CASES
from backend.sim.runner import simulate
from backend.sim.schedulers import ExpandingFixedScheduler, LeitnerScheduler, Scheduler, SM2Scheduler

from . import clock, progress_page
from .answer_log import REMEMBERED_IDS, answers_until_known
from .auth import get_current_user
from .database import db_session
from .logic.question_kinds import ASKED_KINDS

router = APIRouter(prefix="/api", tags=["stats"])
User = Annotated[dict[str, Any], Depends(get_current_user)]

SHOWN_DAYS, DUE_DAYS, OFTEN_WRONG = 30, 14, 10
ITEMS, DAYS, SEEDS = 100, 60, 10
ALGORITHMS: dict[str, type[Scheduler]] = {"sm2": SM2Scheduler, "leitner": LeitnerScheduler, "fixed": ExpandingFixedScheduler}


def _days(conn: sqlite3.Connection, user_id: str, today: date) -> list[dict[str, Any]]:
    days = [(today - timedelta(days=back)).isoformat() for back in range(SHOWN_DAYS - 1, -1, -1)]
    rows = conn.execute(
        """
        SELECT local_date, COUNT(*), SUM(is_correct) FROM activity_log
        WHERE user_id = ? AND kind != 'boss_bonus' AND local_date BETWEEN ? AND ? GROUP BY local_date
        """,
        (user_id, days[0], days[-1]),
    )
    found = {day: (answered, right) for day, answered, right in rows}
    return [{"date": day, "answered": found.get(day, (0, 0))[0], "right": found.get(day, (0, 0))[1]} for day in days]


def _subjects(conn: sqlite3.Connection, user_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT s.id, s.name, COALESCE(a.answered, 0) AS answered, COALESCE(a.right, 0) AS right,
               COALESCE(q.known, 0) AS known, COALESCE(q.total, 0) AS total
        FROM subjects s
        LEFT JOIN (SELECT subject_id, COUNT(*) AS answered, SUM(is_correct) AS right FROM activity_log
                   WHERE user_id = ? AND kind != 'boss_bonus' GROUP BY subject_id) a ON a.subject_id = s.id
        LEFT JOIN (SELECT subject_id, COUNT(*) AS total, SUM(repetitions >= 3 AND id IN """ + REMEMBERED_IDS + """) AS known
                   FROM questions WHERE user_id = ? AND COALESCE(is_reported, 0) = 0 AND dang IN """ + ASKED_KINDS + """
                   GROUP BY subject_id) q ON q.subject_id = s.id
        WHERE s.user_id = ? ORDER BY s.created_at, s.id
        """,
        (user_id, user_id, user_id, user_id),
    )
    return [dict(row) for row in rows]


@router.get("/stats")
def get_stats(current_user: User) -> dict[str, Any]:
    user_id, today = current_user["id"], clock.today()
    with db_session() as conn:
        total, reported = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(COALESCE(is_reported, 0) != 0), 0) FROM questions WHERE user_id = ? AND origin = 'luat'", (user_id,)
        ).fetchone()
        return {
            "days": _days(conn, user_id, today),
            "subjects": _subjects(conn, user_id),
            "reviews_to_known": answers_until_known(conn, user_id, ASKED_KINDS),
            "due": progress_page.due_next_days(conn, user_id, today, DUE_DAYS),
            "often_wrong": progress_page.often_wrong(conn, user_id, OFTEN_WRONG),
            "rule_questions": {"total": total, "reported": reported},
        }


@lru_cache(maxsize=1)
def compare_schedulers() -> dict[str, Any]:
    """Always the same numbers, so they are computed once. Each algorithm gets the same questions, learner and seeds."""
    cases = []
    for case in (*DEFAULT_CASES, *EXTRA_CASES):
        algorithms = []
        for name, scheduler in ALGORITHMS.items():
            runs = [simulate(scheduler(), case.params, ITEMS, DAYS, seed) for seed in range(1, SEEDS + 1)]
            retention, reviews = mean(r.mean_retention for r in runs), mean(r.total_reviews for r in runs)
            algorithms.append({
                "id": name,
                "before": round(mean(r.mean_before for r in runs), 6),
                "before_sd": round(stdev(r.mean_before for r in runs), 6),
                "retention": round(retention, 6),
                "retention_sd": round(stdev(r.mean_retention for r in runs), 6),
                "reviews": round(reviews, 1),
                "per_review": round(retention / reviews * 100, 6),
                "daily": [round(mean(day), 6) for day in zip(*(r.daily_before for r in runs), strict=True)],
            })
        cases.append({"id": case.label, "s0": case.params.s0, "growth": case.params.growth, "added_later": case in EXTRA_CASES, "algorithms": algorithms})
    return {"items": ITEMS, "days": DAYS, "seeds": SEEDS, "cases": cases}


@router.get("/compare")
def get_compare(current_user: User) -> dict[str, Any]:
    return compare_schedulers()
