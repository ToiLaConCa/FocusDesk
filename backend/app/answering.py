"""Grade and record single quiz/flashcard answers (CONTRACT C9.1)."""

import itertools
import json
import re
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any

from . import clock, srs
from .answer_log import (
    LoggedAnswer,
    has_whole_session,
    parse_utc,
    question_answers,
    score_session,
    session_answers,
)
from .boss_battles import check_turn, record_turn
from .logic import grading
from .logic.signals import normalize_bloom_level

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class QuestionNotFoundError(LookupError):
    """Raised when the target question does not exist for the user."""


class SessionNotFoundError(LookupError):
    """Raised in strict session mode when the requested session is invalid."""


@dataclass(frozen=True)
class AnswerResult:
    """Outcome of recording an answer event."""

    event_id: str
    recorded: bool
    duplicate: bool
    is_correct: bool | None = None
    quality: int | None = None
    correct_index: int | None = None
    explanation: str | None = None
    next_review_date: str | None = None
    interval_days: int | None = None
    local_date: str | None = None
    local_hour: int | None = None
    session_updated: bool = False
    battle_id: int | None = None
    result: str | None = None


def _resolve_server_now(
    now: datetime | None,
    tz: tzinfo | None,
) -> tuple[datetime, tzinfo | None]:
    effective_tz: tzinfo | None
    if tz is not None:
        effective_tz = tz
    elif now is not None and now.tzinfo is not None:
        effective_tz = now.tzinfo
    else:
        effective_tz = None

    if now is None:
        current_local = clock.now().astimezone(effective_tz)
    elif now.tzinfo is None:
        current_local = (
            now.replace(tzinfo=effective_tz) if effective_tz is not None else now.astimezone()
        )
    else:
        current_local = now.astimezone(effective_tz)

    return current_local, effective_tz


def clock_limit(now: datetime | None = None, tz: tzinfo | None = None) -> datetime:
    """The first moment no answer can have been given at (C18): the end of tomorrow, as for dates in C9.1."""
    server_now, effective_tz = _resolve_server_now(now, tz)
    after_tomorrow = datetime.combine(server_now.date() + timedelta(days=2), time.min)
    return after_tomorrow.replace(tzinfo=effective_tz) if effective_tz else after_tomorrow.astimezone()


def _parse_valid_local_pair(
    local_date: object,
    local_hour: object,
    max_allowed_date: date,
) -> tuple[str, int] | None:
    if not isinstance(local_date, str) or _ISO_DATE_RE.fullmatch(local_date) is None:
        return None
    if not isinstance(local_hour, int) or isinstance(local_hour, bool):
        return None
    if not (0 <= local_hour <= 23):
        return None

    try:
        parsed_date = date.fromisoformat(local_date)
    except ValueError:
        return None

    if parsed_date > max_allowed_date:
        return None
    return local_date, local_hour


def _parse_client_ts(
    client_ts: object,
    effective_tz: tzinfo | None,
    max_allowed_date: date,
) -> tuple[str, int] | None:
    dt = parse_utc(client_ts)
    if dt is None:
        return None
    try:
        local_dt = dt.astimezone(effective_tz)
    except OverflowError:
        return None
    if local_dt.date() > max_allowed_date:
        return None
    return local_dt.date().isoformat(), local_dt.hour


def resolve_activity_time(
    local_date: object = None,
    local_hour: object = None,
    client_ts: object = None,
    *,
    now: datetime | None = None,
    tz: tzinfo | None = None,
) -> tuple[str, int]:
    """Resolve (local_date, local_hour) per CONTRACT C9.1 without rejecting."""
    current_local, effective_tz = _resolve_server_now(now, tz)
    max_allowed_date = current_local.date() + timedelta(days=1)

    pair = _parse_valid_local_pair(local_date, local_hour, max_allowed_date)
    if pair is not None:
        return pair

    from_client_ts = _parse_client_ts(client_ts, effective_tz, max_allowed_date)
    if from_client_ts is not None:
        return from_client_ts

    return current_local.date().isoformat(), current_local.hour


# (repetitions, interval_days, ease_factor, next_review_date)
_Schedule = tuple[int, int, float, str]
_NEW_QUESTION: _Schedule = (0, 0, 2.5, "")
# (answered_at, local_date, quality, skip_schedule, moved_early). moved_early: a right answer from before the rule of
# grading.is_early, which moved the schedule although it was early. It is replayed as it was.
_Review = tuple[datetime, str, int, bool, bool]


@dataclass(frozen=True)
class _LateSchedule:
    """A question's schedule rebuilt around an answer older than its newest review."""

    before: tuple[int, int, float]
    after: tuple[int, int, float]
    final: _Schedule
    last_quality: int


def _counts(state: _Schedule, review: _Review) -> bool:
    """Whether this review moves a schedule that is in this state."""
    _, local_date, quality, skip_schedule, moved_early = review
    return not skip_schedule and (moved_early or not grading.is_early(quality, state[3], local_date))


def _step(state: _Schedule, review: _Review) -> _Schedule:
    return srs.sm2_update(review[2], *state[:3], today=review[1]) if _counts(state, review) else state


def _replay(reviews: list[_Review], base: _Schedule) -> _Schedule:
    """Schedule of a question in state ``base`` after these reviews, in this order."""
    state = base
    for review in reviews:
        state = _step(state, review)
    return state


def _last_counted(reviews: list[_Review], base: _Schedule) -> int:
    """Quality of the last review that moved the schedule, else of the last one."""
    state, last = base, reviews[-1][2]
    for review in reviews:
        if _counts(state, review):
            state, last = _step(state, review), review[2]
    return last


def _place(history: list[_Review], review: _Review) -> int:
    """Where ``review`` belongs in a history sorted by time: after the ones given at the same moment."""
    return sum(old[0] <= review[0] for old in history)


def _log_history(rows: list[LoggedAnswer], base: _Schedule, q: sqlite3.Row) -> list[_Review] | None:
    """The reviews since ``base`` sorted by time, or None unless they lead to the current schedule.

    Follows the state each row was scheduled from, in order of arrival, so a missing row is noticed even
    when the end result still fits.
    """
    history: list[_Review] = []
    states = {base}
    for row in rows:
        if row.answered_at is None:
            return None
        review: _Review = (row.answered_at, row.local_date, row.quality, row.skip_schedule, False)
        position = _place(history, review)
        # A late row was either scheduled on top of the state it found or made the server replay.
        found = {state for state in states if row.before == state[:3]}
        in_place = _replay(history[:position], base)
        rebuilt = position < len(history) and row.before == in_place[:3]
        if row.result == "correct" and not row.skip_schedule:
            moved = row.after != row.before
            fits = {state for state in (found | {in_place} if rebuilt else found) if _counts(state, review) == moved}
            if fits or not moved:
                found, rebuilt = found & fits, rebuilt and in_place in fits
            else:
                review = (*review[:4], True)
        history.insert(position, review)
        states = {_step(state, review) for state in found}
        if rebuilt:
            states.add(_replay(history, base))
        if not states:  # A gap. A later rebuilt row must not hide it.
            return None
    current = (q["repetitions"], q["interval_days"], q["ease_factor"], q["next_review_date"])
    return history if current in states else None


def _schedule_late_answer(
    conn: sqlite3.Connection, q: sqlite3.Row, review: _Review, too_late: datetime
) -> _LateSchedule | None:
    """Rebuild the schedule in order of answer time when ``review`` is older than a stored one.

    None means: schedule on top of the current state. That covers answers in order, and questions
    whose current schedule review_log does not explain (missing, imported or misdated rows).
    """
    rows = question_answers(conn, q["user_id"], q["id"], too_late)
    if not any(row.answered_at is not None and row.answered_at > review[0] for row in rows):
        return None
    # Answers from before the log kept states: the first row that has one says what they led to.
    old = list(itertools.takewhile(lambda row: row.has_no_states, rows))
    new = rows[len(old):]
    wrong = sum(row.result != "correct" for row in rows)
    try:
        # A wrong answer on top of another one leaves the state as it was: only wrong_count shows that it is missing.
        # Old answers may have been summed up by day and left out of the log.
        if not new or q["wrong_count"] < wrong or (not old and q["wrong_count"] != wrong):
            return None
        if any(row.local_date > review[1] or (row.answered_at or review[0]) > review[0] for row in old):
            return None
        base = (*new[0].before, "") if old else _NEW_QUESTION
        history = _log_history(new, base, q)
        if history is None:
            return None
        position = _place(history, review)
        history.insert(position, review)
        return _LateSchedule(
            before=_replay(history[:position], base)[:3],
            after=_replay(history[: position + 1], base)[:3],
            final=_replay(history, base),
            last_quality=_last_counted(history, base),
        )
    except (TypeError, ValueError, OverflowError):  # A stored value that cannot be scheduled from.
        return None


def _update_session(
    conn: sqlite3.Connection,
    sess: sqlite3.Row,
    event_id: str,
    now: datetime,
    tz: tzinfo | None,
    too_late: datetime,
) -> bool:
    """Bring the session's numbers in line with the log after ``event_id`` was added; True if they changed.

    Numbers the log does not explain (a day begun before review_log existed, or closed by sessions/start)
    are not recomputed: a finished day stays as it is, an open one counts a question new to the log.
    """

    def local(moment: datetime | None) -> str:
        """Local time as the rest of the table stores it, with the offset of that moment."""
        moment = moment or now
        try:
            moment = moment.astimezone(tz)
        except OverflowError:  # A clock at year 1: local time would be before it, so keep UTC.
            pass
        return moment.replace(tzinfo=None).isoformat()

    answers = session_answers(conn, sess["user_id"], sess["id"], too_late)
    earlier = [answer for answer in answers if answer.event_id != event_id]
    total = max(0, int(sess["total_questions"]))
    is_completed = sess["status"] == "completed"
    old, new = score_session(earlier, total), score_session(answers, total)
    explained = (
        has_whole_session(conn, sess)
        and (sess["completed_questions"], sess["correct_count"]) == (old.completed, old.correct)
        and (
            old.finished_at is not None and sess["completed_at"] == local(old.finished_at)
            if is_completed else old.finished_at is None
        )
    )
    if explained:
        completed, correct, finished_at = new.completed, new.correct, new.finished_at
    else:
        added = next(answer for answer in answers if answer.event_id == event_id)
        if is_completed or any(answer.question_id == added.question_id for answer in earlier):
            return False
        completed = min(total, int(sess["completed_questions"]) + 1)
        correct = min(completed, int(sess["correct_count"]) + (added.result == "correct"))
        # The latest first answer the log knows of.
        finished_at = score_session(answers, len({answer.question_id for answer in answers})).finished_at

    is_completed = completed >= total
    numbers = (
        completed, correct, "completed" if is_completed else "active",
        local(finished_at) if is_completed else sess["completed_at"],
    )
    if numbers == (sess["completed_questions"], sess["correct_count"], sess["status"], sess["completed_at"]):
        return False
    conn.execute(
        """
        UPDATE daily_sessions
        SET completed_questions = ?, correct_count = ?, status = ?, completed_at = ?
        WHERE id = ? AND user_id = ?
        """,
        (*numbers, sess["id"], sess["user_id"]),
    )
    return True


def _options(q: sqlite3.Row) -> list[str]:
    try:
        options = json.loads(q["options_json"])
    except (TypeError, ValueError):
        return []
    return [str(option) for option in options] if isinstance(options, list) else []


def _grade_typed(conn: sqlite3.Connection, q: sqlite3.Row, answer_text: str, used_hint: bool) -> int:
    options = _options(q)
    if not 0 <= q["correct_index"] < len(options):
        return grading.WRONG
    others = (
        str(row[0]) for row in conn.execute(
            """
            SELECT json_extract(options_json, '$[' || correct_index || ']') FROM questions
            WHERE user_id = ? AND subject_id = ? AND id != ? AND json_valid(options_json) AND correct_index >= 0
            """,
            (q["user_id"], q["subject_id"], q["id"]),
        )
        if row[0] is not None
    )
    answer = options[q["correct_index"]]
    same = grading.same_text(answer)
    return grading.grade_typed(answer_text, answer, (other for other in others if grading.same_text(other) != same), used_hint)


def record_answer(
    conn: sqlite3.Connection,
    user_id: str,
    question_id: int,
    *,
    event_id: str | None = None,
    mode: str = "quiz",
    selected_index: int | None = None,
    quality: int | None = None,
    confidence: str | None = None,
    dont_know: bool = False,
    response_ms: int | None = None,
    answer_text: str | None = None,
    used_hint: bool = False,
    session_id: int | None = None,
    local_date: object = None,
    local_hour: object = None,
    client_ts: object = None,
    strict_session: bool = False,
    now: datetime | None = None,
    tz: tzinfo | None = None,
    battle: Any = None,
) -> AnswerResult:
    """Grade an answer and record its schedule and activity in the caller's transaction."""
    effective_event_id = event_id or str(uuid.uuid4())

    existing = conn.execute(
        "SELECT 1 FROM activity_log WHERE user_id = ? AND event_id = ? "
        "UNION ALL SELECT 1 FROM review_log WHERE user_id = ? AND event_id = ? LIMIT 1",
        (user_id, effective_event_id, user_id, effective_event_id),
    ).fetchone()
    if existing is not None:
        return AnswerResult(
            event_id=effective_event_id,
            recorded=False,
            duplicate=True,
        )

    if confidence not in (None, "sure", "guess"):
        raise ValueError("Invalid confidence")
    if dont_know is not True and dont_know is not False:
        raise ValueError("Invalid dont_know")
    if response_ms is not None and (
        not isinstance(response_ms, int)
        or isinstance(response_ms, bool)
        or not 0 <= response_ms <= 3_600_000
    ):
        raise ValueError("Invalid response_ms")
    eff_mode = mode or "quiz"
    if eff_mode not in ("quiz", "flashcard"):
        raise ValueError("Invalid mode")

    if isinstance(question_id, (dict, list, bool)):
        raise QuestionNotFoundError(f"Invalid question id: {question_id!r}")

    q = conn.execute(
        "SELECT * FROM questions WHERE id = ? AND user_id = ?",
        (question_id, user_id),
    ).fetchone()
    if q is None:
        raise QuestionNotFoundError(f"Question {question_id} not found for user {user_id}")

    target_session_id = session_id if session_id else q["session_id"]
    sess = None
    if isinstance(target_session_id, int) and not isinstance(target_session_id, bool):
        sess = conn.execute(
            "SELECT * FROM daily_sessions WHERE id = ? AND user_id = ? AND subject_id = ?",
            (target_session_id, user_id, q["subject_id"]),
        ).fetchone()

    if strict_session and session_id and sess is None:
        raise SessionNotFoundError("Không tìm thấy phiên học hợp lệ hoặc phiên học không thuộc môn này.")

    if dont_know:
        confidence = None
        eff_quality = grading.DONT_KNOW
    elif eff_mode == "quiz" and answer_text is not None:
        confidence = None
        eff_quality = _grade_typed(conn, q, answer_text, used_hint)
    elif eff_mode == "quiz":
        if confidence is not None:
            settings = conn.execute(
                "SELECT ask_confidence FROM user_settings WHERE user_id = ?", (user_id,)
            ).fetchone()
            if settings is not None and not settings["ask_confidence"]:
                confidence = None
        eff_quality = grading.grade_choice(
            selected_index == q["correct_index"], confidence, response_ms,
            grading.least_reading_ms([q["question"], *_options(q)]),
        )
    else:
        confidence = None
        eff_quality = grading.grade_card(quality)
    is_correct = int(grading.is_right(eff_quality))
    last_result = "correct" if is_correct else "wrong"
    result = "dont_know" if dont_know else last_result

    boss_turn = check_turn(conn, user_id, q["subject_id"], question_id, battle) if sess is None else None
    skip_schedule = boss_turn is not None and bool(is_correct) and "hint" in boss_turn.cards
    # Only a quiz earns EXP (C12). A card is study activity like an answer: streak and heatmap count both.
    activity_kind = "answer" if eff_mode == "quiz" else "card"
    if boss_turn is not None and boss_turn.battle["attempt"] == 2:
        activity_kind = "answer_half"
    review_mode = "boss" if boss_turn is not None else ("daily" if sess is not None else "practice")

    server_now, effective_tz = _resolve_server_now(now, tz)
    too_late = clock_limit(now, tz)
    answered_at = parse_utc(client_ts)
    if answered_at is None or answered_at >= too_late:
        answered_at = server_now.astimezone(UTC)
    resolved_date, resolved_hour = resolve_activity_time(
        local_date=local_date,
        local_hour=local_hour,
        client_ts=client_ts,
        now=now,
        tz=tz,
    )

    late = _schedule_late_answer(conn, q, (answered_at, resolved_date, eff_quality, skip_schedule, False), too_late)
    # A question never answered has no due date yet, only the day it was made.
    answered_before = q["repetitions"] + q["wrong_count"] > 0
    is_early = late is None and answered_before and grading.is_early(eff_quality, q["next_review_date"], resolved_date)
    if skip_schedule or is_early:
        if late is not None:
            logged_schedule = (*late.before, *late.after)
            new_interval = late.final[1]
            next_date = late.final[3]
        else:
            logged_schedule = (
                q["repetitions"],
                q["interval_days"],
                q["ease_factor"],
                q["repetitions"],
                q["interval_days"],
                q["ease_factor"],
            )
            new_interval = q["interval_days"]
            next_date = q["next_review_date"]
    else:
        if late is not None:
            new_reps, new_interval, new_ef, next_date = late.final
            last_result = "correct" if grading.is_right(late.last_quality) else "wrong"
            logged_schedule = (*late.before, *late.after)
        else:
            new_reps, new_interval, new_ef, next_date = srs.sm2_update(
                quality=eff_quality,
                repetitions=q["repetitions"],
                interval_days=q["interval_days"],
                ease_factor=q["ease_factor"],
                today=resolved_date,
            )
            logged_schedule = (
                q["repetitions"], q["interval_days"], q["ease_factor"], new_reps, new_interval, new_ef,
            )
        new_wrong = q["wrong_count"] + (0 if is_correct else 1)

        conn.execute(
            """
            UPDATE questions
            SET repetitions = ?, interval_days = ?, ease_factor = ?,
                next_review_date = ?, wrong_count = ?, last_result = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                new_reps,
                new_interval,
                new_ef,
                next_date,
                new_wrong,
                last_result,
                question_id,
                user_id,
            ),
        )

    conn.execute(
        """
        INSERT INTO study_logs (user_id, subject_id, question_id, mode, is_correct, quality, study_date)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, q["subject_id"], question_id, eff_mode, is_correct, eff_quality, resolved_date),
    )

    conn.execute(
        """
        INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (effective_event_id, user_id, q["subject_id"], activity_kind, is_correct, resolved_date, resolved_hour),
    )

    question_columns = q.keys()
    conn.execute(
        """
        INSERT INTO review_log (
            event_id, user_id, subject_id, question_id, concept_id, bloom_level,
            shown_at, answered_at, response_ms, hidden_ms, result, confidence,
            speed_flag, session_id, mode, format, quality, local_date, source,
            prev_repetitions, prev_interval_days, prev_ease_factor,
            new_repetitions, new_interval_days, new_ease_factor
        ) VALUES (
            ?, ?, ?, ?, ?, ?, NULL, ?, ?, NULL, ?, ?, NULL, ?, ?, ?, ?, ?, 'live',
            ?, ?, ?, ?, ?, ?
        )
        """,
        (
            effective_event_id, user_id, q["subject_id"], question_id,
            q["concept_id"] if "concept_id" in question_columns else None,
            normalize_bloom_level(q["bloom"]), answered_at.isoformat(), response_ms,
            result, confidence, sess["id"] if sess is not None else None,
            review_mode, eff_mode, eff_quality, resolved_date,
            *logged_schedule,
        ),
    )

    if boss_turn is not None:
        record_turn(conn, user_id, boss_turn, question_id, effective_event_id, bool(is_correct))

    session_updated = sess is not None and _update_session(
        conn, sess, effective_event_id, server_now, effective_tz, too_late
    )

    conn.execute(
        """
        INSERT INTO change_log (user_id, entity, entity_id, op)
        VALUES (?, 'question', ?, 'update')
        """,
        (user_id, str(question_id)),
    )

    return AnswerResult(
        event_id=effective_event_id,
        recorded=True,
        duplicate=False,
        is_correct=bool(is_correct),
        quality=eff_quality,
        correct_index=int(q["correct_index"]),
        explanation=q["explanation"],
        next_review_date=next_date,
        interval_days=new_interval,
        local_date=resolved_date,
        local_hour=resolved_hour,
        session_updated=session_updated,
        battle_id=boss_turn.battle["id"] if boss_turn is not None else None,
        result=result,
    )
