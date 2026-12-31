"""docs/ARCHITECTURE.md rule 1: schedules and session numbers follow from the answers, not from their order of arrival."""

import itertools
import re
import sqlite3
import time
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_answering import _create_subject, _insert_question, _insert_session
from test_late_answers import on_top, sql
from test_srs_compare import (  # noqa: F401 (fixtures)
    ANSWERS,
    clock,
    due,
    event,
    isolated_db,
    push,
    question,
    same,
    simulator,
    stored,
)

from backend.app import answer_log
from backend.app.answering import record_answer
from backend.app.database import db_session

YESTERDAY, TODAY = 10, 11


def session_row(session):
    return sql("SELECT completed_questions, correct_count, status, completed_at FROM daily_sessions WHERE id = ?",
               session)[0]


def at(day, hour, minute=0):
    """The stored form of a moment given in UTC: server local time without a zone, like the rest of the table."""
    moment = datetime.fromisoformat(f"{due(day)}T{hour:02}:{minute:02}:00+00:00")
    return moment.astimezone().replace(tzinfo=None).isoformat()


def answer(question, day, kind, hour=5, session=None):  # noqa: F811
    ev = event(question, day, kind)
    ev["client_ts"] = f"{due(day)}T{hour:02}:00:00Z"
    if session is not None:
        ev["payload"]["session_id"] = session
    return ev


@pytest.fixture
def day(client):
    """A day of three questions."""
    subject = _create_subject(client)
    session = _insert_session(subject, total_questions=3)
    return session, [_insert_question(subject, session_id=session) for _ in range(3)]


def reset(session):
    for table in ("review_log", "activity_log", "study_logs", "sync_events", "change_log"):
        sql(f"DELETE FROM {table}")
    sql("UPDATE questions SET repetitions = 0, interval_days = 0, ease_factor = 2.5, wrong_count = 0, last_result = NULL")
    sql("UPDATE daily_sessions SET completed_questions = 0, correct_count = 0, status = 'active', completed_at = NULL")


def everything(client, session, questions):
    boot = client.get("/api/bootstrap").json()
    boot.pop("server_time", None)
    return (
        [stored(q) for q in questions], session_row(session), boot,
        sql("SELECT id, wrong_count, last_result FROM questions ORDER BY id"),
        client.get("/api/game").json(), client.get("/api/progress").json(),
    )


@pytest.mark.parametrize("batch", [1, 3])
@pytest.mark.parametrize("plan", [
    # (index of the question, day, kind, hour)
    [(0, YESTERDAY, "right", 5), (1, YESTERDAY, "wrong", 6), (2, TODAY, "right+sure", 5)],
    [(0, YESTERDAY, "right", 5), (1, TODAY, "wrong", 4), (2, TODAY, "right+sure", 5)],
], ids=["finished-by-the-last", "two-today"])
def test_three_questions_in_every_order(client, clock, day, plan, batch):  # noqa: F811
    session, questions = day
    clock.day = TODAY
    outcomes = []
    for order in itertools.permutations(plan):
        reset(session)
        events = [answer(questions[i], d, kind, hour) for i, d, kind, hour in order]
        for i in range(0, 3, batch):
            push(client, *events[i:i + batch])
        outcomes.append(everything(client, session, questions))
    assert all(outcome == outcomes[0] for outcome in outcomes)
    assert outcomes[0][1] == (3, 2, "completed", at(TODAY, 5))


def test_repeated_questions_in_every_order(client, clock, day):  # noqa: F811
    """The first answer by time counts, wherever it arrives; a repeat later on moves nothing."""
    session, (one, two, three) = day
    clock.day = TODAY
    plan = [(one, YESTERDAY, "wrong", 5), (two, YESTERDAY, "right", 6), (one, YESTERDAY, "right", 7),
            (three, YESTERDAY, "right", 8), (two, TODAY, "wrong", 5)]
    outcomes = []
    for order in itertools.permutations(plan):
        reset(session)
        for step in order:
            push(client, answer(*step))
        outcomes.append(everything(client, session, (one, two, three)))
    assert all(outcome == outcomes[0] for outcome in outcomes)
    assert outcomes[0][1] == (3, 2, "completed", at(YESTERDAY, 8))


def test_more_questions_than_the_day_asks_for_in_every_order(client, clock, day):  # noqa: F811
    """The day is over at its third question; which three count does not depend on arrival."""
    session, questions = day
    subject = sql("SELECT subject_id FROM daily_sessions")[0][0]
    questions = [*questions, _insert_question(subject)]
    clock.day = TODAY
    plan = [(q, YESTERDAY, kind, 5 + i, session)
            for i, (q, kind) in enumerate(zip(questions, ["right", "wrong", "right", "right"], strict=True))]
    rows = set()
    for order in itertools.permutations(plan):
        reset(session)
        for step in order:
            push(client, answer(*step))
        rows.add(session_row(session))
    assert rows == {(3, 2, "completed", at(YESTERDAY, 7))}


def test_todays_answer_before_yesterdays_offline_one(client, clock, day):  # noqa: F811
    session, (one, two, three) = day
    clock.day = TODAY
    push(client, answer(one, TODAY, "right"))
    for q in (two, three):
        push(client, answer(q, YESTERDAY, "right"))
    assert session_row(session) == (3, 3, "completed", at(TODAY, 5))


def test_answers_received_later_than_given(client, clock, day):  # noqa: F811
    """Finished offline yesterday, sent today: the day was finished yesterday."""
    session, questions = day
    clock.day = TODAY
    push(client, *[answer(q, YESTERDAY, "right", 5 + i) for i, q in enumerate(questions)])
    assert session_row(session) == (3, 3, "completed", at(YESTERDAY, 7))


def test_a_repeat_after_the_day_is_done_changes_nothing(client, clock, day):  # noqa: F811
    session, questions = day
    clock.day = TODAY
    push(client, *[answer(q, YESTERDAY, "right") for q in questions])
    before = session_row(session)
    seq = sql("SELECT MAX(seq) FROM change_log")[0][0]
    push(client, answer(questions[0], TODAY, "wrong"))
    assert session_row(session) == before
    assert not sql("SELECT 1 FROM change_log WHERE seq > ? AND entity = 'session'", seq)


def test_an_earlier_first_answer_after_the_day_is_done_reaches_the_devices(client, clock, day):  # noqa: F811
    session, questions = day
    clock.day = TODAY
    push(client, *[answer(q, TODAY, "right") for q in questions])
    seq = sql("SELECT MAX(seq) FROM change_log")[0][0]
    push(client, answer(questions[0], YESTERDAY, "wrong"))
    assert session_row(session) == (3, 2, "completed", at(TODAY, 5))
    assert sql("SELECT 1 FROM change_log WHERE seq > ? AND entity = 'session'", seq)


def test_two_devices_one_clock_an_hour_ahead(client, clock, day):  # noqa: F811
    session, questions = day
    clock.day = TODAY
    ahead = answer(questions[0], TODAY, "wrong")
    now = datetime(2026, 1, 1, 12).astimezone(UTC) + timedelta(days=TODAY)
    ahead["client_ts"] = (now + timedelta(hours=1)).isoformat()
    same_question = answer(questions[0], TODAY, "right")
    same_question["client_ts"] = (now - timedelta(minutes=5)).isoformat()
    others = [answer(q, YESTERDAY, "right") for q in questions[1:]]
    outcomes = []
    for order in itertools.permutations([ahead, same_question, *others]):
        reset(session)
        push(client, *order)
        outcomes.append(everything(client, session, questions))
    assert all(outcome == outcomes[0] for outcome in outcomes)
    row = session_row(session)
    assert row[:3] == (3, 3, "completed")


@pytest.mark.parametrize("hours", [7, -7])
def test_a_clock_at_year_one_does_not_cost_the_last_answer(client, day, hours):
    session, questions = day
    now = datetime(2026, 1, 8, 12, tzinfo=timezone(timedelta(hours=hours)))
    with db_session(mode="immediate") as conn:
        for q in questions:
            assert record_answer(conn, "user-0", q, selected_index=0, client_ts="0001-01-01T00:00:00Z", now=now).recorded
    assert session_row(session)[:3] == (3, 3, "completed")


def test_counts_from_before_the_log_are_kept(client, clock, day):  # noqa: F811
    """A day half done before review_log existed: 1 of 3 answered, no row says which."""
    session, questions = day
    sql("UPDATE daily_sessions SET completed_questions = 1, correct_count = 1")
    clock.day = TODAY
    push(client, answer(questions[1], TODAY, "right", 4))
    assert session_row(session) == (2, 2, "active", None)
    push(client, answer(questions[2], YESTERDAY, "wrong"))
    assert session_row(session) == (3, 2, "completed", at(TODAY, 4))


@pytest.mark.parametrize("numbers", [(1, 1), (2, 1), (3, 3)], ids=str)
def test_a_day_finished_before_the_log_is_frozen(client, clock, day, numbers):  # noqa: F811
    """Replays of a finished day the log knows nothing about, in any order of time (review r1)."""
    session, questions = day
    done, correct = numbers
    old = (done, correct, "completed", "2026-01-05T09:00:00")
    sql("UPDATE daily_sessions SET total_questions = ?, completed_questions = ?, correct_count = ?, status = ?, "
        "completed_at = ?", done, *old)
    clock.day = TODAY
    for d, kind in [(TODAY, "right"), (YESTERDAY, "wrong"), (YESTERDAY - 1, "right")]:
        for q in questions:
            push(client, answer(q, d, kind))
            assert session_row(session) == old


def test_a_half_done_day_from_before_the_log_never_loses_a_count(client, clock, day):  # noqa: F811
    session, questions = day
    sql("UPDATE daily_sessions SET total_questions = 5, completed_questions = 2, correct_count = 2")
    clock.day = TODAY
    push(client, answer(questions[2], TODAY, "right"))
    push(client, answer(questions[2], YESTERDAY, "wrong"))
    assert session_row(session) == (3, 3, "active", None)


def test_finishing_time_uses_the_offset_of_that_moment(client, day, monkeypatch):
    """Received in July, answered in January: New York was at -05:00 then, not -04:00 (review r1)."""
    session, questions = day
    try:
        with monkeypatch.context() as patch:
            patch.setenv("TZ", "America/New_York")
            time.tzset()
            with db_session(mode="immediate") as conn:
                for q in questions:
                    record_answer(conn, "user-0", q, selected_index=0, client_ts="2026-01-01T04:30:00Z",
                                  now=datetime(2026, 7, 1, 12))
    finally:
        time.tzset()
    assert session_row(session) == (3, 3, "completed", "2025-12-31T23:30:00")


def test_a_day_closed_when_reopened_keeps_its_numbers(client, clock, day):  # noqa: F811
    """sessions/start closes a day that has nothing left to ask; a repeat must not rewrite when."""
    session, questions = day
    clock.day = TODAY
    push(client, answer(questions[0], YESTERDAY, "right"))
    sql("UPDATE daily_sessions SET total_questions = 1, status = 'completed', completed_at = '2026-01-12T09:00:00'")
    push(client, answer(questions[0], TODAY, "wrong"))
    assert session_row(session) == (1, 1, "completed", "2026-01-12T09:00:00")


DAMAGED_TIMES = {
    "bad-separator": b"2026-01-02\x8005:00:00+00:00",
    "null": None, "empty": "", "not-utf8": b"\x80", "text": "not a time", "year-9999": "9999-12-31T23:59:59+00:00",
}


def damage(column, value, local_date):
    """Store the value as text, also when its bytes are not UTF-8."""
    with db_session(mode="immediate") as conn:
        conn.execute(f"UPDATE review_log SET {column} = CAST(? AS TEXT) WHERE local_date = ?", (value, local_date))


@pytest.mark.parametrize("late", [True, False], ids=["late", "on-time"])
@pytest.mark.parametrize("value", DAMAGED_TIMES.values(), ids=DAMAGED_TIMES)
@pytest.mark.parametrize("column", ["answered_at", "local_date", "quality"])
def test_a_damaged_row_costs_no_answer(client, clock, day, column, value, late):  # noqa: F811
    """The answer is accepted and the device gets the schedule the server keeps."""
    session, (one, *_) = day
    clock.day = 30
    events = [answer(one, d, kind) for d, kind in [(0, "right"), (1, "right+sure"), (7, "right")]]
    push(client, *events)
    try:
        damage(column, value, due(1))
    except sqlite3.IntegrityError:
        pytest.skip("the table refuses this value")
    before, when = stored(one), 3 if late else 20
    new = answer(one, when, "wrong")
    reply = push(client, new)
    assert reply["accepted"] == [new["event_id"]]
    assert stored(one) == on_top(before, "wrong", when)
    again = push(client, new, *events)
    for ev in (new, *events):
        for r in (reply["results"].get(ev["event_id"]), again["results"][ev["event_id"]]):
            if r is not None:
                assert (r["repetitions"], r["interval_days"], r["ease_factor"], r["next_review_date"]) == stored(one)
    assert session_row(session)[:3] == (1, 1, "active")


def schedules(reply):
    return {
        event_id: (r["repetitions"], r["interval_days"], r["ease_factor"], r["next_review_date"])
        for event_id, r in reply["results"].items()
    }


@pytest.mark.parametrize("value", DAMAGED_TIMES.values(), ids=DAMAGED_TIMES)
@pytest.mark.parametrize("damaged_day", [0, 1, 7])
def test_a_resend_gets_the_stored_schedule_whichever_row_is_damaged(client, clock, question, value, damaged_day):  # noqa: F811
    """The last row too: a time beyond the clock limit sorts last and looks in order (review r3)."""
    clock.day = 30
    events = [answer(question, d, kind) for d, kind in [(0, "right"), (1, "right+sure"), (7, "right")]]
    push(client, *events)
    damage("answered_at", value, due(damaged_day))
    assert schedules(push(client, *events)) == {ev["event_id"]: stored(question) for ev in events}


@pytest.mark.parametrize("damaged_day", [0, 1, 7])
def test_a_stored_date_beyond_the_clock_limit_is_unreadable(client, clock, question, damaged_day):  # noqa: F811
    """A calendar date, but one no answer can carry (review r4)."""
    clock.day = 30
    events = [answer(question, d, kind) for d, kind in [(0, "right"), (1, "right+sure"), (7, "right")]]
    push(client, *events)
    damage("local_date", "2099-01-01", due(damaged_day))
    before = stored(question)
    assert schedules(push(client, *events)) == {ev["event_id"]: before for ev in events}
    push(client, answer(question, 3, "wrong"))
    assert stored(question) == on_top(before, "wrong", 3)


@pytest.mark.parametrize("days", [(0, 1, 7), (7, 0, 1)], ids=["in-order", "out-of-order"])
def test_a_resend_after_the_question_was_deleted_still_gets_results(client, clock, question, days):  # noqa: F811
    clock.day = 30
    events = [answer(question, d, "right") for d in days]
    push(client, *events)
    sql("DELETE FROM questions WHERE id = ?", question)
    steps = {row[0]: row[1:] for row in sql(
        "SELECT event_id, new_repetitions, new_interval_days, new_ease_factor, "
        "date(local_date, new_interval_days || ' days') FROM review_log")}
    assert schedules(push(client, *events)) == steps and len(steps) == 3


@pytest.mark.parametrize("column", ["new_repetitions", "new_interval_days", "new_ease_factor"])
def test_a_damaged_step_is_replaced_by_the_stored_schedule(client, clock, question, column):  # noqa: F811
    clock.day = 30
    events = [answer(question, d, "right") for d in (0, 1, 7)]
    push(client, *events)
    damage(column, b"\x80", due(1))
    assert schedules(push(client, events[1])) == {events[1]["event_id"]: stored(question)}


@pytest.mark.parametrize("shift", ["+07:00", "-05:00"])
def test_a_row_in_another_zone_is_compared_in_utc(client, clock, question, shift):  # noqa: F811
    """00:00-05:00 is after 04:00Z though its text sorts first: replay and reply must agree."""
    clock.day = 30
    push(client, answer(question, 5, "right"))
    zone = datetime.fromisoformat(f"2026-01-01T00:00:00{shift}").tzinfo
    moment = datetime.fromisoformat(f"{due(5)}T05:00:00+00:00")
    damage("answered_at", moment.astimezone(zone).isoformat(), due(5))
    late = answer(question, 5, "wrong", hour=4)
    reply = push(client, late)
    assert same(stored(question), simulator([(5, "wrong"), (5, "right")])[-1])
    r = reply["results"][late["event_id"]]
    assert (r["repetitions"], r["interval_days"], r["ease_factor"], r["next_review_date"]) == stored(question)


def test_a_time_without_a_zone_is_utc(client, clock, question):  # noqa: F811
    clock.day = 30
    push(client, answer(question, 5, "right"))
    damage("answered_at", f"{due(5)}T05:00:00", due(5))
    push(client, answer(question, 5, "wrong", hour=4))
    assert same(stored(question), simulator([(5, "wrong"), (5, "right")])[-1])


def test_another_account_is_never_read(client, clock, day):  # noqa: F811
    session, questions = day
    clock.day = TODAY
    push(client, answer(questions[0], TODAY, "right"))
    sql("UPDATE review_log SET user_id = 'someone-else'")
    push(client, answer(questions[1], TODAY, "right"))
    assert session_row(session)[:2] == (2, 2)
    assert date.fromisoformat(stored(questions[1])[3]) == date.fromisoformat(due(TODAY + 1))
    assert ANSWERS["right"][1] == 4


@pytest.mark.parametrize(("pattern", "allowed"), [
    # The history has one reader, answers have one writer (database.py: migrations).
    (r"(?s)SELECT\b(?:(?!SELECT).)*?answered_at(?:(?!SELECT).)*?FROM review_log", {"answer_log.py", "database.py"}),
    # answering.py: was this event stored already; sync.py: which questions an answered push is about.
    (r"FROM review_log", {"answer_log.py", "answering.py", "database.py", "sync.py"}),
    (r"INTO review_log", {"answering.py", "database.py"}),
    (r"SET\s+repetitions", {"answering.py"}),
    (r"SET\s+completed_questions|correct_count = \?", {"answering.py"}),
], ids=["history-reader", "any-reader", "answer-writer", "schedule-writer", "session-numbers-writer"])
def test_each_fact_has_one_owner(pattern, allowed):
    app = Path(answer_log.__file__).parent
    # Only the string literals, so that comments and code do not match.
    literal = re.compile(r'"""(.*?)"""|"((?:[^"\\\n]|\\.)*)"', re.DOTALL)
    owners = {
        path.name for path in app.rglob("*.py")
        if re.search(pattern, " ".join(a or b for a, b in literal.findall(path.read_text())))
    }
    assert owners and owners <= allowed
