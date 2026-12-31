"""The numbers of the progress page that GET /api/progress adds (docs/CONTRACT.md C21)."""

import sqlite3
from collections import Counter
from datetime import date, timedelta

from .answer_log import REMEMBERED_IDS, share_right_between
from .logic.organize import DEFAULT_CHAPTER, resolve_chapter
from .logic.question_kinds import ASKED_KINDS


def known_percent(known: int, total: int) -> int:
    """Whole percent, a half goes up: the same rule as frontend/js/logic/known-percent.js."""
    return (200 * known + total) // (2 * total) if total else 0


def chapters_by_subject(conn: sqlite3.Connection, user_id: str) -> dict[int, list[dict]]:
    """Per subject, the chapters that have questions, in the order of the material: how many exist, are known, are being learnt."""
    found: dict[int, dict[str, dict]] = {}
    for row in conn.execute(
        """
        SELECT q.subject_id, c.chapter, q.repetitions, q.repetitions >= 3 AND q.id IN """ + REMEMBERED_IDS + """ AS known
        FROM questions q LEFT JOIN chunks c ON c.id = q.chunk_id
        WHERE q.user_id = ? AND COALESCE(q.is_reported, 0) = 0 AND q.dang IN """ + ASKED_KINDS + """
        ORDER BY c.document_id, c.chunk_index, c.id
        """,
        (user_id, user_id),
    ):
        name = resolve_chapter(row["chapter"])
        chapter = found.setdefault(row["subject_id"], {}).setdefault(
            name, {"name": name, "known": 0, "learning": 0, "total": 0}
        )
        chapter["known"] += row["known"]
        chapter["learning"] += row["repetitions"] > 0 and not row["known"]
        chapter["total"] += 1
    return {
        subject_id: sorted(chapters.values(), key=lambda chapter: chapter["name"] == DEFAULT_CHAPTER)
        for subject_id, chapters in found.items()
    }


def due_next_days(conn: sqlite3.Connection, user_id: str, today: date, days: int = 7) -> list[dict]:
    """Questions answered before whose review falls on each of the next days. Late ones count for today."""
    due: Counter[str] = Counter()
    for row in conn.execute(
        """
        SELECT MAX(q.next_review_date, ?) AS day, COUNT(*) AS n FROM questions q
        WHERE q.user_id = ? AND q.last_result IS NOT NULL AND COALESCE(q.is_reported, 0) = 0
            AND q.dang IN """ + ASKED_KINDS + """ GROUP BY day
        """,
        (today.isoformat(), user_id),
    ):
        due[row["day"]] = row["n"]
    return [{"date": day, "count": due[day]} for day in ((today + timedelta(days=i)).isoformat() for i in range(days))]


def often_wrong(conn: sqlite3.Connection, user_id: str, limit: int = 3) -> list[dict]:
    """The questions answered wrong most often that are not known yet."""
    rows = conn.execute(
        """
        SELECT q.id AS question_id, q.subject_id, q.question, q.wrong_count FROM questions q
        WHERE q.user_id = ? AND q.wrong_count > 0
            AND NOT (q.repetitions >= 3 AND q.id IN """ + REMEMBERED_IDS + """) AND COALESCE(q.is_reported, 0) = 0
            AND q.dang IN """ + ASKED_KINDS + """
        ORDER BY q.wrong_count DESC, q.id LIMIT ?
        """,
        (user_id, user_id, limit),
    )
    return [dict(row) for row in rows]


def accuracy_7_days(conn: sqlite3.Connection, user_id: str, today: date) -> int | None:
    """Percent of right answers of the last 7 days, None without an answer."""
    share = share_right_between(conn, user_id, (today - timedelta(days=6)).isoformat(), today.isoformat())
    return None if share is None else round(share * 100)
