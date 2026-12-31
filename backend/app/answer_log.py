"""The one reader of review_log, the source of schedules and session numbers (docs/ARCHITECTURE.md)."""

import json
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from statistics import mean
from typing import Any

from . import srs

_COLUMNS = (
    "SELECT review_log.event_id, review_log.question_id, review_log.answered_at, review_log.local_date, "
    "review_log.quality, review_log.result, review_log.mode, "
    "review_log.prev_repetitions, review_log.prev_interval_days, review_log.prev_ease_factor, "
    "review_log.new_repetitions, review_log.new_interval_days, review_log.new_ease_factor, "
    "ba.cards AS boss_cards FROM review_log "
    "LEFT JOIN boss_answers ba ON ba.user_id = review_log.user_id AND ba.event_id = review_log.event_id "
)
_OF_QUESTION = _COLUMNS + "WHERE review_log.user_id = ? AND review_log.question_id = ? ORDER BY review_log.rowid"
_OF_SESSION = _COLUMNS + "WHERE review_log.user_id = ? AND review_log.session_id = ? ORDER BY review_log.rowid"
_OF_SUBJECT = _COLUMNS + "WHERE review_log.user_id = ? AND review_log.subject_id = ? ORDER BY review_log.question_id, review_log.rowid"
# Remembered (section 4.4 of the outline): right at least three times running, the last review at least 6 days after the one before
# it, and its quality 4 or 5. Answers that moved no schedule (early, or with a hint in a battle) are practice, not reviews: without
# that, practising a remembered question one day later would make it forgotten. One "?": the user. Put it after "q.id IN".
REMEMBERED_IDS = """(
    SELECT question_id FROM (
        SELECT r.question_id, r.quality, ROW_NUMBER() OVER newest AS place,
               julianday(r.local_date) - julianday(LEAD(r.local_date) OVER newest) AS days
        FROM review_log r
        WHERE r.user_id = ? AND NOT (
            r.result = 'correct' AND r.prev_repetitions IS NOT NULL AND r.prev_repetitions IS r.new_repetitions
            AND r.prev_interval_days IS r.new_interval_days AND r.prev_ease_factor IS r.new_ease_factor
        )
        WINDOW newest AS (PARTITION BY r.question_id ORDER BY r.answered_at DESC, r.rowid DESC)
    ) WHERE place = 1 AND days >= 6 AND quality >= 4
)"""
# The last answer to question ``q`` on this day was right, whether or not it moved the schedule: putting a wrong one right on the
# same day does not. One "?": the day.
RIGHT_ON_DAY = """COALESCE((
    SELECT r.result = 'correct' FROM review_log r WHERE r.user_id = q.user_id AND r.question_id = q.id AND r.local_date = ?
    ORDER BY r.answered_at DESC, r.rowid DESC LIMIT 1
), 0)"""
_START = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True)
class LoggedAnswer:
    """A stored answer. ``answered_at`` is UTC, or None when its time, date or quality is unusable."""

    event_id: str
    question_id: int
    answered_at: datetime | None
    local_date: str
    quality: int
    result: str
    before: tuple[int, int, float]
    after: tuple[int, int, float]
    skip_schedule: bool = False

    @property
    def has_no_states(self) -> bool:
        """Stored before DB v11."""
        return self.before == self.after == (None, None, None)

    @property
    def kept_schedule(self) -> bool:
        """A right answer before the due date (grading.is_early): logged, but the schedule stayed as it was."""
        return self.result == "correct" and self.before == self.after and not self.has_no_states


@dataclass(frozen=True)
class SessionScore:
    """What the log says about a session. ``finished_at`` is None until the session is full, or if unreadable."""

    completed: int
    correct: int
    finished_at: datetime | None


def parse_utc(value: object) -> datetime | None:
    """A stored or received time in UTC (no zone means UTC), or None."""
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.strip())
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def _is_date_before(value: object, limit: date) -> bool:
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value and value < limit.isoformat()
    except ValueError:
        return False


def _from_row(row: sqlite3.Row, too_late: datetime) -> LoggedAnswer:
    answered_at = parse_utc(row["answered_at"])
    in_time = answered_at is not None and answered_at < too_late
    readable = in_time and _is_date_before(row["local_date"], too_late.date()) and isinstance(row["quality"], int) and 0 <= row["quality"] <= 5
    skip_schedule = False
    if row["mode"] == "boss" and row["result"] == "correct":
        try:
            cards = json.loads(row["boss_cards"] or "[]")
            if isinstance(cards, list) and "hint" in cards:
                skip_schedule = True
        except (TypeError, ValueError):
            pass
    return LoggedAnswer(
        event_id=row["event_id"],
        question_id=row["question_id"],
        answered_at=answered_at if readable else None,
        local_date=row["local_date"],
        quality=row["quality"],
        result=row["result"],
        before=(row["prev_repetitions"], row["prev_interval_days"], row["prev_ease_factor"]),
        after=(row["new_repetitions"], row["new_interval_days"], row["new_ease_factor"]),
        skip_schedule=skip_schedule,
    )


def _text(raw: bytes) -> str:
    """Empty, not None, for damaged bytes: NULL has a meaning of its own (rows from before DB v11)."""
    try:
        return raw.decode()
    except UnicodeDecodeError:
        return ""


def _read(
    conn: sqlite3.Connection, query: str, args: tuple[Any, ...], too_late: datetime
) -> list[LoggedAnswer]:
    text_factory = conn.text_factory
    # Bytes that are not UTF-8 must make one row unreadable, not the whole query fail.
    conn.text_factory = _text
    try:
        return [_from_row(row, too_late) for row in conn.execute(query, args)]
    finally:
        conn.text_factory = text_factory


def question_answers(
    conn: sqlite3.Connection, user_id: str, question_id: int, too_late: datetime
) -> list[LoggedAnswer]:
    """Every answer to a question, in order of arrival. Times and dates from ``too_late`` on (C18) are unreadable."""
    return _read(conn, _OF_QUESTION, (user_id, question_id), too_late)


def session_answers(
    conn: sqlite3.Connection, user_id: str, session_id: int, too_late: datetime
) -> list[LoggedAnswer]:
    """Every answer given in a session, in order of arrival. Times and dates from ``too_late`` on (C18) are unreadable."""
    return _read(conn, _OF_SESSION, (user_id, session_id), too_late)


def sessions_answered_on(conn: sqlite3.Connection, user_id: str, local_date: str) -> set[int]:
    """The sessions with an answer given on ``local_date``, the day on the answering device."""
    rows = conn.execute(
        "SELECT DISTINCT session_id FROM review_log WHERE user_id = ? AND local_date = ? AND session_id IS NOT NULL",
        (user_id, local_date),
    )
    return {row[0] for row in rows}


def count_first_answers(conn: sqlite3.Connection, user_id: str, session_id: int, local_date: str) -> tuple[int, int]:
    """How many questions of a session were first answered before ``local_date``, and how many on it."""
    before, on_day = conn.execute(
        """
        SELECT COALESCE(SUM(first < ?), 0), COALESCE(SUM(first = ?), 0)
        FROM (SELECT MIN(local_date) AS first FROM review_log WHERE user_id = ? AND session_id = ? GROUP BY question_id)
        """,
        (local_date, local_date, user_id, session_id),
    ).fetchone()
    return before, on_day


def share_right_between(conn: sqlite3.Connection, user_id: str, first: str, last: str) -> float | None:
    """The share of right answers given from ``first`` to ``last`` (days on the answering device), None without one."""
    return conn.execute(
        "SELECT AVG(result = 'correct') FROM review_log WHERE user_id = ? AND local_date BETWEEN ? AND ?",
        (user_id, first, last),
    ).fetchone()[0]


def answers_until_known(conn: sqlite3.Connection, user_id: str, kinds: str) -> float | None:
    """How many answers a question took until it was known for the first time (C29), on average over those known now.

    ``kinds``: the SQL list of the kinds that are asked, question_kinds.ASKED_KINDS."""
    rows = conn.execute(
        """
        SELECT r.question_id, r.quality, julianday(r.local_date) AS day,
               r.result = 'correct' AND r.prev_repetitions IS NOT NULL AND r.prev_repetitions IS r.new_repetitions
                   AND r.prev_interval_days IS r.new_interval_days AND r.prev_ease_factor IS r.new_ease_factor AS practice
        FROM review_log r JOIN questions q ON q.id = r.question_id
        WHERE r.user_id = ? AND q.repetitions >= 3 AND COALESCE(q.is_reported, 0) = 0
            AND q.dang IN """ + kinds + """ AND q.id IN """ + REMEMBERED_IDS + """
        ORDER BY r.question_id, r.answered_at, r.rowid
        """,
        (user_id, user_id),
    )
    answers: dict[int, list[sqlite3.Row]] = {}
    for row in rows:
        answers.setdefault(row["question_id"], []).append(row)
    return round(mean(_first_known(log) for log in answers.values()), 1) if answers else None


def _first_known(log: list[sqlite3.Row]) -> int:
    running, last_day = 0, None
    for count, answer in enumerate(log, start=1):
        if answer["practice"]:
            continue
        quality, day = answer["quality"] or 0, answer["day"]
        running = running + 1 if quality >= 3 else 0
        if running >= 3 and quality >= 4 and last_day is not None and day - last_day >= 6:
            return count
        last_day = day
    return len(log)


def has_whole_session(conn: sqlite3.Connection, session: sqlite3.Row) -> bool:
    """Whether every answer of the session can be in the log: it was begun after the log existed (DB v10)."""
    return conn.execute(
        "SELECT 1 FROM schema_version WHERE version = 10 AND applied_at <= ?", (session["created_at"],)
    ).fetchone() is not None


def arrived_in_order(answers: Iterable[LoggedAnswer]) -> bool:
    """False too when a row cannot be read: its place is unknown."""
    times = [answer.answered_at for answer in answers]
    readable = [time for time in times if time is not None]
    return len(readable) == len(times) and readable == sorted(readable)


def score_session(answers: Iterable[LoggedAnswer], size: int) -> SessionScore:
    """Count each question once, by its first answer in time, up to ``size`` questions.

    Equal times keep their order of arrival; rows without a readable time come first.
    """
    first: dict[int, LoggedAnswer] = {}
    for answer in sorted(answers, key=lambda a: a.answered_at or _START):
        first.setdefault(answer.question_id, answer)
    counted = list(first.values())[:size]
    return SessionScore(
        completed=len(counted),
        correct=sum(answer.result == "correct" for answer in counted),
        finished_at=counted[-1].answered_at if counted and len(counted) == size else None,
    )


def lessons_by_date(conn: sqlite3.Connection, user_id: str, subject_id: int) -> dict[str, int]:
    """The day number of the daily lesson that got the most answers on each date, the later one of two equals."""
    rows = conn.execute(
        """
        SELECT r.local_date, s.day_number
        FROM review_log r JOIN daily_sessions s ON s.id = r.session_id AND s.user_id = r.user_id
        WHERE r.user_id = ? AND r.subject_id = ?
        GROUP BY r.local_date, s.id
        ORDER BY COUNT(*), s.day_number
        """,
        (user_id, subject_id),
    ).fetchall()
    return {row["local_date"]: row["day_number"] for row in rows}


def event_times(
    conn: sqlite3.Connection,
    user_id: str,
    event_ids: Sequence[str],
) -> dict[str, tuple[datetime | None, str]]:
    """Return {event_id: (answered_at_utc, local_date)} from review_log."""
    if not event_ids:
        return {}
    rows = conn.execute(
        """
        SELECT event_id, answered_at, local_date
        FROM review_log
        WHERE user_id = ? AND event_id IN (SELECT value FROM json_each(?))
        """,
        (user_id, json.dumps(list(event_ids))),
    ).fetchall()
    return {str(r["event_id"]): (parse_utc(r["answered_at"]), str(r["local_date"])) for r in rows}


def _is_after_cut(
    answer: LoggedAnswer,
    cut: tuple[datetime | None, str | None] | None,
) -> bool:
    if cut is None:
        return True
    cut_at, cut_date = cut
    if answer.answered_at is not None and cut_at is not None:
        return answer.answered_at > cut_at
    if cut_date and isinstance(answer.local_date, str):
        return answer.local_date > cut_date
    return False


def subject_boss_review_stats(
    conn: sqlite3.Connection,
    user_id: str,
    subject_id: int,
    too_late: datetime,
    main_cut: tuple[datetime | None, str | None] | None,
    chapter_cuts: Sequence[tuple[datetime | None, str | None]],
    last_boss_cut: tuple[datetime | None, str | None] | None,
) -> tuple[list[int], set[int]]:
    """Compute due-right counts per chapter since last main boss and in-chapter question IDs."""
    rows = _read(conn, _OF_SUBJECT, (user_id, subject_id), too_late)
    by_question: dict[int, list[LoggedAnswer]] = {}
    for row in rows:
        by_question.setdefault(row.question_id, []).append(row)

    due_right = [0] * (len(chapter_cuts) + 1)
    in_chapter: set[int] = set()

    for qid, q_rows in by_question.items():
        in_order = arrived_in_order(q_rows)
        ordered = q_rows if in_order else sorted(q_rows, key=lambda r: r.answered_at or _START)
        prev_local_date: str | None = None
        prev_interval: int | None = None
        state: tuple[int, int, float] = (0, 0, 2.5)

        for idx, r in enumerate(ordered):
            if _is_after_cut(r, last_boss_cut):
                in_chapter.add(qid)

            if (
                r.result == "correct"
                and prev_local_date is not None
                and prev_interval is not None
                and isinstance(r.local_date, str)
            ):
                try:
                    due_date = (date.fromisoformat(prev_local_date) + timedelta(days=prev_interval)).isoformat()
                except (TypeError, ValueError, OverflowError):
                    due_date = None
                if due_date is not None and due_date <= r.local_date and _is_after_cut(r, main_cut):
                    bucket = 0
                    for cut in chapter_cuts:
                        if _is_after_cut(r, cut):
                            bucket += 1
                        else:
                            break
                    due_right[bucket] += 1

            if r.kept_schedule and not r.skip_schedule:
                continue
            if r.skip_schedule:
                if isinstance(r.local_date, str) and r.local_date:
                    prev_local_date = r.local_date
            else:
                if (
                    in_order
                    and not r.has_no_states
                    and isinstance(r.after[0], int)
                    and isinstance(r.after[1], int)
                    and isinstance(r.after[2], (int, float))
                ):
                    state = (int(r.after[0]), int(r.after[1]), float(r.after[2]))
                    prev_interval = int(r.after[1])
                else:
                    if idx == 0 and not r.has_no_states and None not in r.before:
                        state = (int(r.before[0]), int(r.before[1]), float(r.before[2]))
                    quality = (
                        r.quality
                        if isinstance(r.quality, int) and 0 <= r.quality <= 5
                        else (4 if r.result == "correct" else 1)
                    )
                    new_reps, new_int, new_ef, _ = srs.sm2_update(
                        quality,
                        *state,
                        today=r.local_date if isinstance(r.local_date, str) and len(r.local_date) == 10 else "2026-01-01",
                    )
                    state = (new_reps, new_int, new_ef)
                    prev_interval = new_int
                if isinstance(r.local_date, str) and r.local_date:
                    prev_local_date = r.local_date

    return due_right, in_chapter
