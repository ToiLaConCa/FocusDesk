"""An answer older than the newest review of its question: rebuild the schedule from review_log, or leave it alone."""

import itertools
import random
import sqlite3
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from conftest import _get_or_create_default_token
from fastapi.testclient import TestClient
from test_answering import _create_subject, _insert_question, _insert_session
from test_srs_compare import (  # noqa: F401 (fixtures)
    ANSWERS,
    SCENARIOS,
    clock,
    due,
    event,
    isolated_db,
    push,
    question,
    reference,
    same,
    simulator,
    stored,
)

from backend.app import answering, database
from backend.app.database import db_session
from backend.app.main import app


def sql(statement, *args):
    with db_session(mode="immediate") as conn:
        return [tuple(row) for row in conn.execute(statement, args)]


def on_top(state, answer, day):
    """The old way: schedule one answer on top of a stored (repetitions, interval, EF, due) state."""
    from backend.app import srs
    if ANSWERS[answer][1] >= 3 and due(day) < state[3]:
        return state  # right before the due date: practice
    return srs.sm2_update(ANSWERS[answer][1], *state[:3], today=due(day))


@pytest.mark.parametrize("size", [1, 4, 15])
def test_any_arrival_order_gives_the_chronological_schedule(client, clock, question, size):  # noqa: F811
    """20 random histories, shuffled, pushed in requests of `size` events; several answers may share a day."""
    rng = random.Random(size)
    clock.day = 5000
    for _ in range(20):
        steps, day = [], 0
        for _ in range(15):
            steps.append((day, rng.choice([*ANSWERS, "right+sure", "right"])))
            day += rng.choice([0, 1, 6, 15])
        events = [event(question, *step) for step in steps]
        for minute, ev in enumerate(events):
            ev["client_ts"] = ev["client_ts"].replace("05:00", f"05:{minute:02}")
        rng.shuffle(events)
        sql("DELETE FROM review_log")
        sql("UPDATE questions SET repetitions = 0, interval_days = 0, ease_factor = 2.5, wrong_count = 0")
        for i in range(0, len(events), size):
            push(client, *events[i:i + size])
        assert same(stored(question), simulator(steps)[-1]) and same(stored(question), reference(steps)[-1]), steps


@pytest.mark.parametrize("damage", [
    "DELETE FROM review_log WHERE local_date = '2026-01-02'",
    "UPDATE review_log SET answered_at = NULL, source = 'backfill' WHERE local_date = '2026-01-01'",
    "UPDATE review_log SET quality = NULL WHERE local_date = '2026-01-01'",
    "UPDATE review_log SET answered_at = 'not a time' WHERE local_date = '2026-01-01'",
    "UPDATE review_log SET answered_at = '2027-06-01T00:00:00+00:00' WHERE local_date = '2026-01-08'",
    "UPDATE review_log SET local_date = '9999-12-31' WHERE local_date = '2026-01-01'",
    "UPDATE questions SET interval_days = 4, next_review_date = '2026-01-12'",
    "UPDATE questions SET ease_factor = 2.36",
    "UPDATE questions SET next_review_date = '2026-01-20'",
], ids=["missing-row", "backfilled-row", "no-quality", "bad-time", "future-row", "date-overflow",
        "old-interval-rule", "imported-ef", "imported-due-date"])
def test_schedule_the_log_cannot_reproduce_is_not_rebuilt(client, clock, question, damage):  # noqa: F811
    clock.day = 30
    push(client, *[event(question, *step) for step in [(0, "right"), (1, "right+sure"), (7, "right")]])
    sql(damage)
    before = stored(question)
    push(client, event(question, 3, "wrong"))
    assert stored(question) == on_top(before, "wrong", 3)


# What migrations v10 and v11 make of an answer given before them, and of one given between them.
BEFORE_V10 = "answered_at = NULL, source = 'backfill', "
BEFORE_V11 = ", ".join(f"{side}_{name} = NULL" for side in ("prev", "new")
                       for name in ("repetitions", "interval_days", "ease_factor"))


@pytest.mark.parametrize("upgrade", [BEFORE_V10 + BEFORE_V11, BEFORE_V11, BEFORE_V10 + "quality = NULL, " + BEFORE_V11],
                         ids=["backfilled", "between-v10-and-v11", "backfilled-without-quality"])
@pytest.mark.parametrize("old", [[(0, "right")], [(0, "wrong"), (1, "right"), (2, "right+sure")]], ids=["one", "three"])
def test_answers_after_an_upgrade_give_one_schedule_in_every_order(client, clock, question, upgrade, old):  # noqa: F811
    """The old rows keep no time or state of their own, but the first new row says what they led to."""
    clock.day = 30
    new = [(9, "wrong"), (10, "right"), (12, "right+sure")]
    ends = set()
    for order in itertools.permutations(new):
        sql("DELETE FROM review_log")
        sql("UPDATE questions SET repetitions = 0, interval_days = 0, ease_factor = 2.5, wrong_count = 0")
        push(client, *[event(question, *step) for step in old])
        sql(f"UPDATE review_log SET {upgrade}")
        for step in order:
            push(client, event(question, *step))
        ends.add(stored(question))
    assert len(ends) == 1 and same(ends.pop(), simulator(old + new)[-1])


def test_an_answer_older_than_the_upgraded_ones_is_scheduled_on_top(client, clock, question):  # noqa: F811
    clock.day = 30
    push(client, event(question, 5, "right"))
    sql(f"UPDATE review_log SET {BEFORE_V10 + BEFORE_V11}")
    push(client, event(question, 9, "right"))
    before = stored(question)
    push(client, event(question, 3, "wrong"))
    assert stored(question) == on_top(before, "wrong", 3)


@pytest.mark.parametrize(("history", "missing", "late"), [
    # The rows left give the current schedule too, but not the one the late answer leads to.
    ([(0, "right"), (4, "wrong"), (5, "right")], 0, (2, "right+guess")),
    ([(0, "wrong"), (4, "wrong"), (5, "right")], 4, (2, "right")),
    ([(0, "wrong"), (4, "dont_know"), (5, "wrong")], 0, (2, "right")),
], ids=["right-before-lapse", "second-wrong", "first-wrong"])
def test_missing_row_is_noticed_when_the_schedule_still_fits(client, clock, question, history, missing, late):  # noqa: F811
    clock.day = 30
    push(client, *[event(question, *step) for step in history])
    before = stored(question)
    assert same(before, simulator([step for step in history if step[0] != missing])[-1])
    sql("DELETE FROM review_log WHERE local_date = ?", due(missing))
    push(client, event(question, *late))
    assert stored(question) == on_top(before, late[1], late[0])


def test_a_gap_stays_noticed_after_a_later_answer_was_rebuilt(client, clock, question):  # noqa: F811
    clock.day = 30
    push(client, *[event(question, *step) for step in [(2, "right"), (7, "wrong"), (0, "right")]])
    before = stored(question)
    sql("DELETE FROM review_log WHERE local_date = ?", due(2))
    push(client, event(question, 4, "right"))
    assert stored(question) == on_top(before, "right", 4)


@pytest.mark.parametrize("value", [b"2026-01-01", 7, 1.5, "text", None, float("inf")], ids=repr)
@pytest.mark.parametrize("column", ["local_date", "answered_at", "quality", "prev_repetitions",
                                    "prev_interval_days", "prev_ease_factor"])
def test_a_damaged_row_never_rejects_a_late_answer(client, clock, question, column, value):  # noqa: F811
    clock.day = 30
    push(client, *[event(question, *step) for step in [(0, "right"), (1, "right+sure"), (7, "right")]])
    before = stored(question)
    try:
        sql(f"UPDATE review_log SET {column} = ? WHERE local_date = ?", value, due(1))
    except sqlite3.IntegrityError:
        pytest.skip("the table refuses this value")
    push(client, event(question, 3, "wrong"))
    assert stored(question) == on_top(before, "wrong", 3)


def test_history_already_applied_in_the_wrong_order_is_repaired(client, clock, question):  # noqa: F811
    """Rows written before this fix: the state equals the log replayed in arrival order."""
    clock.day = 30
    arrived = [(7, "wrong"), (1, "right")]
    push(client, *[event(question, *step) for step in arrived])
    before, (reps, interval, ef, next_date) = simulator(arrived)
    sql("UPDATE review_log SET prev_repetitions = ?, prev_interval_days = ?, prev_ease_factor = ?, "
        "new_repetitions = ?, new_interval_days = ?, new_ease_factor = ? WHERE local_date = ?",
        *before[:3], reps, interval, ef, due(1))
    sql("UPDATE questions SET repetitions = ?, interval_days = ?, ease_factor = ?, next_review_date = ?",
        reps, interval, ef, next_date)
    push(client, event(question, 0, "right"))
    assert same(stored(question), simulator([(0, "right"), (1, "right"), (7, "wrong")])[-1])


def test_late_answers_with_equal_times_keep_their_order_of_arrival(client, clock, question):  # noqa: F811
    clock.day = 30
    for step in [(7, "right"), (0, "wrong"), (0, "right+sure")]:
        push(client, event(question, *step))
    assert same(stored(question), simulator([(0, "wrong"), (0, "right+sure"), (7, "right")])[-1])


def test_late_answer_leaves_old_log_rows_alone_and_a_resend_changes_nothing(client, clock, question):  # noqa: F811
    clock.day = 30
    first, newest = event(question, 0, "right"), event(question, 7, "wrong+sure")
    push(client, first, newest)
    rows = sql("SELECT * FROM review_log ORDER BY rowid")
    late = event(question, 1, "right+sure")
    push(client, late)
    after = sql("SELECT * FROM review_log ORDER BY rowid")
    assert after[:2] == rows and len(after) == 3

    tables = ("questions", "review_log", "activity_log", "study_logs", "change_log", "sync_events")
    snapshot = [sql(f"SELECT * FROM {table}") for table in tables]
    for ev in (late, newest, first):
        replay = push(client, ev)
        assert replay["duplicate"] == [ev["event_id"]]
        # The device saves this as the question's schedule, so it must be the current one.
        r = replay["results"][ev["event_id"]]
        assert (r["repetitions"], r["interval_days"], r["ease_factor"], r["next_review_date"]) == stored(question)
    assert [sql(f"SELECT * FROM {table}") for table in tables] == snapshot


def test_exp_streak_accuracy_and_session_do_not_depend_on_arrival(tmp_path, monkeypatch):
    today = datetime.now().astimezone().date()
    answers = ["right+sure", "wrong", "right"]

    def play(name, order):
        monkeypatch.setattr(database, "DB_PATH", tmp_path / f"{name}.db")
        with TestClient(app, headers={"Authorization": f"Bearer {_get_or_create_default_token()}"}) as c:
            subject = _create_subject(c)
            session = _insert_session(subject)
            qid = _insert_question(subject, session_id=session)
            events = []
            for i, answer in enumerate(answers):
                day = (today - timedelta(days=2 - i)).isoformat()
                events.append({"event_id": f"00000000-0000-4000-8000-00000000000{i}", "type": "answer",
                               "client_ts": f"{day}T00:00:00Z",
                               "payload": {"question_id": qid, "local_date": day, "local_hour": 1, **ANSWERS[answer][0]}})
            for i in order:
                push(c, events[i])
            result = (
                c.get("/api/game").json(), c.get("/api/progress").json(), stored(qid),
                sql("SELECT completed_questions, correct_count, status FROM daily_sessions"),
                sorted(sql("SELECT event_id, is_correct, local_date, local_hour FROM activity_log")),
                sorted(sql("SELECT is_correct, quality, study_date FROM study_logs")),
            )
            push(c, *events)
            assert (c.get("/api/game").json(), c.get("/api/progress").json(), stored(qid)) == result[:3]
            return result

    in_order, late = play("in_order", [0, 1, 2]), play("late", [0, 2, 1])
    assert late == in_order
    assert in_order[0]["streak"] == 3 and in_order[0]["exp"] > 0


@pytest.mark.parametrize("client_ts", ["2031-01-01T00:00:00Z", "9999-12-31T23:59:59Z"])
def test_clock_far_ahead_does_not_make_later_answers_late(client, clock, question, client_ts):  # noqa: F811
    """client_ts beyond tomorrow (server time) is replaced by the time of receipt, like the date in C9.1."""
    clock.day = 7
    wrong_clock = event(question, 7, "right")
    wrong_clock["client_ts"] = client_ts
    push(client, event(question, 0, "right"), wrong_clock)
    assert sql("SELECT local_date, answered_at FROM review_log ORDER BY rowid")[1] == (
        due(7), datetime(2026, 1, 8, 12).astimezone(UTC).isoformat())
    clock.day = 13
    push(client, event(question, 13, "wrong"))
    assert same(stored(question), simulator([(0, "right"), (7, "right"), (13, "wrong")])[-1])


@pytest.mark.parametrize("hours", [7, -7])
@pytest.mark.parametrize("client_ts", ["9999-12-31T23:59:59Z", "0001-01-01T00:00:00Z"])
def test_extreme_client_time_without_a_local_date_is_not_rejected(client, question, client_ts, hours):  # noqa: F811
    with db_session(mode="immediate") as conn:
        answer = answering.record_answer(
            conn, "user-0", question, selected_index=0, client_ts=client_ts,
            now=datetime(2026, 1, 8, 12, tzinfo=timezone(timedelta(hours=hours))),
        )
    assert answer.recorded and answer.local_date in ("2026-01-08", "0001-01-01")


def test_answers_in_order_never_replay_the_log(client, clock, question, monkeypatch):  # noqa: F811
    """On time, same time or no usable time: one sm2_update per answer that moves the schedule."""
    from backend.app import srs

    calls, original = [], srs.sm2_update
    monkeypatch.setattr(srs, "sm2_update", lambda *a, **k: calls.append(1) or original(*a, **k))
    steps = SCENARIOS["same_day"] + SCENARIOS["on_time"][1:]
    for day, answer in steps:
        clock.day = day
        push(client, event(question, day, answer))
    states = simulator(steps)
    assert len(calls) == 1 + sum(old != new for old, new in itertools.pairwise(states)) == len(steps) - 3
    assert date.fromisoformat(stored(question)[3]) > date(2026, 1, 1)
