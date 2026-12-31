"""Same answers through the real app and through backend/sim: interval, EF, repetitions, due date.

backend/app/srs.py calls the simulator's sm2_update, so app == simulator alone proves little about
the formula. `reference` below recomputes SM-2 with exact fractions and shares no code with either.
Tables of every step: pytest tests/backend/test_srs_compare.py -q -s   (docs/review/srs-compare/REPORT.md)
"""

import random
from datetime import date, datetime, timedelta
from fractions import Fraction
from uuid import uuid4

import pytest
from test_answering import _create_subject, _insert_question

from backend.app import answering, database
from backend.app.database import db_session
from backend.app.srs import MAX_INTERVAL_DAYS
from backend.sim.learner import ItemState
from backend.sim.schedulers import SM2Scheduler

START = date(2026, 1, 1)
# answer: (payload, quality from the syllabus table in docs/SM2_INTEGRATION.md section 2)
ANSWERS = {
    "right+sure": ({"selected_index": 0, "confidence": "sure"}, 5),
    "right": ({"selected_index": 0}, 4),
    "right+guess": ({"selected_index": 0, "confidence": "guess"}, 3),
    "wrong+sure": ({"selected_index": 1, "confidence": "sure"}, 1),
    "wrong+guess": ({"selected_index": 1, "confidence": "guess"}, 1),
    "wrong": ({"selected_index": 1}, 1),
    "dont_know": ({"dont_know": True}, 0),
    "card_easy": ({"mode": "flashcard", "quality": 5}, 5),
    "card_good": ({"mode": "flashcard", "quality": 4}, 4),
    "card_hard": ({"mode": "flashcard", "quality": 3}, 3),
    "card_forgot": ({"mode": "flashcard", "quality": 1}, 1),
}
# (day of the review, answer); test_scenarios_are_what_their_names_say checks days against due dates
SCENARIOS = {
    "on_time": [(0, "right+sure"), (1, "right+sure"), (7, "right"), (23, "right+guess"),
                (66, "wrong+sure"), (67, "right+guess"), (68, "right"), (74, "right+sure")],
    "every_answer_kind": [(0, "right+guess"), (1, "wrong+guess"), (2, "right+sure"), (3, "dont_know"),
                          (4, "right"), (5, "wrong"), (6, "card_easy"), (7, "card_good"),
                          (13, "card_hard"), (28, "card_forgot"), (29, "right+sure")],
    "early": [(0, "right"), (1, "right"), (3, "right"), (5, "right+sure"), (6, "right+guess")],
    "late": [(0, "right"), (5, "right"), (40, "right+sure"), (200, "right+guess"), (400, "wrong")],
    "same_day": [(0, "right"), (0, "right"), (0, "right"), (0, "wrong"), (0, "right+sure")],
    # Always on the due day: 0, 1, 7, then the wrong answer of day 7 starts again on day 8.
    "ef_floor": [(8 * week + day, answer) for week in range(5) for day, answer in ((0, "right+guess"), (1, "right+guess"), (7, "wrong"))]
                + [(40, "right+sure")],
}


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "compare.db")


@pytest.fixture
def clock(monkeypatch):
    """Move the clock that dates an answer; the rest of the app keeps real time."""
    class Clock:
        day = 0

        @classmethod
        def now(cls):
            return datetime.combine(START + timedelta(days=cls.day), datetime.min.time()).replace(hour=12)

    monkeypatch.setattr(answering, "clock", Clock)
    return Clock


def due(day):
    return (START + timedelta(days=day)).isoformat()


def simulator(steps):
    """(repetitions, interval, EF, due date) after each step, from the simulator's scheduler.

    A right answer before the due date is practice (CONTRACT C29): it leaves the schedule as it is.
    """
    item, out = ItemState(item_id=0, stability=1.0), []
    for day, answer in steps:
        q = ANSWERS[answer][1]
        if out and q >= 3 and day < item.due_day:
            out.append(out[-1])
            continue
        scheduler = SM2Scheduler(pass_quality=q, fail_quality=q, graded=False)
        item.due_day = scheduler.next_due(item, q >= 3, day)
        out.append((item.repetitions, item.interval, item.ef, due(item.due_day)))
    return out


def reference(steps):
    """Same as `simulator`, from the published SM-2 rules in exact arithmetic."""
    reps, interval, ef, out = 0, 0, Fraction(5, 2), []
    for day, answer in steps:
        q = ANSWERS[answer][1]
        if out and q >= 3 and due(day) < out[-1][3]:
            out.append(out[-1])
            continue
        if q < 3:
            reps, interval = 0, 1
        else:
            reps += 1
            interval = {1: 1, 2: 6}.get(reps) or round(interval * ef)
            ef = max(Fraction(13, 10), ef + {5: Fraction(1, 10), 4: 0, 3: Fraction(-7, 50)}[q])
        out.append((reps, interval, float(ef), due(day + interval)))
    return out


def test_scenarios_are_what_their_names_say():
    delays = {
        name: [(START + timedelta(days=day) - date.fromisoformat(before[3])).days
               for (day, _), before in zip(steps[1:], simulator(steps), strict=False)]
        for name, steps in SCENARIOS.items()
    }
    assert set(delays["on_time"]) == set(delays["every_answer_kind"]) == {0}
    assert min(delays["late"]) > 0
    assert delays["early"][0] == 0 and max(delays["early"][1:]) < 0
    assert {day for day, _ in SCENARIOS["same_day"]} == {0}
    assert {answer for _, answer in SCENARIOS["every_answer_kind"]} | {"wrong+sure"} == set(ANSWERS)


def event(question, day, answer, event_id=None):
    return {"event_id": event_id or str(uuid4()), "type": "answer", "client_ts": f"{due(day)}T05:00:00Z",
            "payload": {"question_id": question, "local_date": due(day), "local_hour": 12, **ANSWERS[answer][0]}}


def push(client, *events):
    response = client.post("/api/sync/push", json={"device_id": "compare", "events": events})
    assert response.status_code == 200
    assert response.json()["rejected"] == []
    return response.json()


def stored(question):
    with db_session() as conn:
        return tuple(conn.execute(
            "SELECT repetitions, interval_days, ease_factor, next_review_date FROM questions WHERE id = ?",
            (question,),
        ).fetchone())


def logged(question):
    """Quality and schedule before/after each review, in the order the server applied them."""
    with db_session() as conn:
        return [tuple(row) for row in conn.execute(
            """SELECT quality, local_date, prev_repetitions, prev_interval_days, prev_ease_factor,
                      new_repetitions, new_interval_days, new_ease_factor
               FROM review_log WHERE question_id = ? ORDER BY rowid""", (question,),
        )]


def capped(state):
    """The simulator has no limit; the app plans at most MAX_INTERVAL_DAYS ahead (CONTRACT C20)."""
    over = max(0, state[1] - MAX_INTERVAL_DAYS)
    return state[0], state[1] - over, state[2], *(str(date.fromisoformat(d) - timedelta(days=over)) for d in state[3:])


def same(actual, expected):
    expected = capped(expected)
    return tuple(actual) == (*expected[:2], pytest.approx(expected[2], rel=1e-9), *expected[3:])


@pytest.fixture
def question(client):
    return _insert_question(_create_subject(client))


@pytest.mark.parametrize("path", ["rest", "sync"])
@pytest.mark.parametrize("name", SCENARIOS)
def test_app_matches_simulator_after_every_answer(client, clock, question, name, path):
    steps = SCENARIOS[name]
    sim, ref = simulator(steps), reference(steps)
    print(f"\n{name} ({path})")
    for i, (day, answer) in enumerate(steps):
        clock.day = day
        if path == "rest":
            response = client.post(f"/api/questions/{question}/answer", json=ANSWERS[answer][0])
            assert response.status_code == 200
            result = response.json()
        else:
            ev = event(question, day, answer)
            result = push(client, ev)["results"][ev["event_id"]]
        app = stored(question)
        print(f"| {i + 1} | {day} | {answer} | {result['quality']} | {app} | {sim[i]} |")
        assert result["quality"] == ANSWERS[answer][1]
        assert (result["interval_days"], result["next_review_date"]) == (app[1], app[3])
        assert same(app, sim[i]), f"step {i + 1}: app {app}, simulator {sim[i]}"
        assert same(app, ref[i]), f"step {i + 1}: app {app}, reference {ref[i]}"

    # review_log holds the same chain: each step starts from the state the step before left.
    before = (0, 0, 2.5)
    for row, (day, answer), after in zip(logged(question), steps, sim, strict=True):
        assert row[:2] == (ANSWERS[answer][1], due(day))
        assert same(row[2:5], before) and same(row[5:], after[:3])
        before = after[:3]


def test_random_histories_match(client, clock, question):
    """40 random histories of 15 answers in one offline batch each: early, late and same-day reviews mixed."""
    rng = random.Random(20261223)
    clock.day = 5000
    for _ in range(40):
        steps, day = [], 0
        for _ in range(15):
            steps.append((day, rng.choice([*ANSWERS, "right+sure", "right", "card_good"])))
            day += rng.choice([0, 1, 1, 2, 6, 15, 40])
        with db_session(mode="immediate") as conn:
            conn.execute("DELETE FROM review_log")
            conn.execute("UPDATE questions SET repetitions = 0, interval_days = 0, ease_factor = 2.5, wrong_count = 0")
        events = [event(question, *step) for step in steps]
        results = push(client, *events)["results"]
        for ev, sim, ref in zip(events, simulator(steps), reference(steps), strict=True):
            r = results[ev["event_id"]]
            app = (r["repetitions"], r["interval_days"], r["ease_factor"], r["next_review_date"])
            assert same(app, sim) and same(app, ref), f"{steps}: app {app}, simulator {sim}, reference {ref}"


def test_duplicate_events_do_not_move_the_schedule(client, clock, question):
    clock.day = 7
    steps = [(0, "right"), (1, "right+sure"), (7, "right+guess")]
    events = [event(question, *step) for step in steps]
    sim = simulator(steps)

    assert push(client, events[0], events[0])["duplicate"] == [events[0]["event_id"]]
    assert same(stored(question), sim[0])
    push(client, *events[1:])
    assert same(stored(question), sim[2])

    # A late resend, even with another answer inside, returns the schedule of its own step.
    altered = event(question, 7, "wrong", events[0]["event_id"])
    replay = push(client, altered, events[1])
    assert len(replay["duplicate"]) == 2 and replay["accepted"] == []
    for ev, expected in zip(events[:2], sim[:2], strict=True):
        r = replay["results"][ev["event_id"]]
        assert same((r["repetitions"], r["interval_days"], r["ease_factor"], r["next_review_date"]), expected)
    assert same(stored(question), sim[2])
    assert len(logged(question)) == 3


# Two devices: the phone was offline and its answers reach the server after the laptop's.
# (chronological history, order of arrival)
OUT_OF_ORDER = {
    "old_right_after_new_wrong": ([(0, "right"), (1, "right"), (7, "wrong")], [2, 0, 1]),
    "old_wrong_after_new_right": ([(0, "wrong"), (1, "right"), (2, "right"), (8, "right")], [1, 2, 3, 0]),
    "middle_answer_last": ([(0, "right+sure"), (1, "right+guess"), (7, "right+sure")], [0, 2, 1]),
}


def push_out_of_order(client, clock, question, name):
    """Push one answer at a time; return the arrival order and the stored schedule after each."""
    history, arrival = OUT_OF_ORDER[name]
    clock.day = 30
    arrived, states = [history[i] for i in arrival], []
    for step in arrived:
        ev = event(question, *step)
        r = push(client, ev)["results"][ev["event_id"]]
        states.append(stored(question))
        assert same((r["repetitions"], r["interval_days"], r["ease_factor"], r["next_review_date"]), states[-1])
    return arrived, states


def by_time(steps):
    return sorted(steps, key=lambda step: step[0])


@pytest.mark.parametrize("name", OUT_OF_ORDER)
def test_out_of_order_answers_match_the_chronological_history(client, clock, question, name):
    """After every push the schedule is the one of the answers known so far, sorted by the day they were given."""
    arrived, states = push_out_of_order(client, clock, question, name)
    print(f"\n{name}")
    for i, app in enumerate(states):
        sim, ref = simulator(by_time(arrived[:i + 1]))[-1], reference(by_time(arrived[:i + 1]))[-1]
        print(f"> {i + 1} | {arrived[i][0]} | {arrived[i][1]} | {app} | {sim} | {simulator(arrived)[i]}")
        assert same(app, sim) and same(app, ref), f"answer {i + 1}: app {app}, simulator {sim}"
    with db_session() as conn:
        last = conn.execute("SELECT last_result, wrong_count FROM questions WHERE id = ?", (question,)).fetchone()
    answers = [ANSWERS[answer][1] >= 3 for _, answer in by_time(arrived)]
    assert tuple(last) == ("correct" if answers[-1] else "wrong", answers.count(False))


def test_repeated_rest_answer_counts_twice(client, clock, question):
    """What the app does today (srs-compare D2): POST /answer has no event id, so a retry is a new review."""
    for expected in simulator([(0, "right"), (0, "right")]):
        assert client.post(f"/api/questions/{question}/answer", json=ANSWERS["right"][0]).status_code == 200
        assert same(stored(question), expected)


def test_new_question_is_due_today_but_a_day_later_in_the_simulator(question):
    """srs-compare D3: the first due date differs; every later one is counted from the review day."""
    with db_session() as conn:
        today = conn.execute("SELECT date('now', 'localtime')").fetchone()[0]
    assert stored(question)[3] == today
    assert SM2Scheduler().initial_due(0) == 1
