"""Rules of a boss battle (docs/CONTRACT.md C22); battle vectors are shared with the browser."""

import json
from pathlib import Path

import pytest

from backend.app.logic import boss
from backend.app.logic.exp import load_game_config

VECTORS = json.loads((Path(__file__).resolve().parents[1] / "vectors" / "boss.json").read_text(encoding="utf-8"))
RULES = load_game_config()["boss"]


@pytest.mark.parametrize("case", VECTORS["replay"], ids=lambda case: case["name"])
def test_a_battle_is_worked_out_from_its_answers(case):
    assert boss.replay(RULES, case["battle"], case["answers"]) == case["expected"]


@pytest.mark.parametrize("case", VECTORS["next_question"], ids=lambda case: case["name"])
def test_which_question_comes_next(case):
    assert boss.next_question(case["levels"], case["answered"], case["wrong_before"]) == case["expected"]


def _question(qid, *, wrong=0, last="correct", reps=0, in_chapter=True, reported=0):
    return {
        "id": qid, "wrong_count": wrong, "last_result": last, "repetitions": reps,
        "in_chapter": in_chapter, "is_reported": reported,
    }


WEAK = [_question(i, wrong=i, last="wrong") for i in range(1, 21)]
MEDIUM = [_question(i, reps=1) for i in range(101, 121)]
STRONG = [_question(i, reps=2) for i in range(201, 221)]


def _picked(questions, kind="minor", **more):
    return boss.pick_questions(RULES, kind, questions, **more)


def test_half_weak_then_medium_then_strong():
    minor = _picked(STRONG + MEDIUM + WEAK)
    assert [sum(low <= i < low + 100 for i in minor["questions"]) for low in (1, 101, 201)] == [6, 4, 2]
    assert (minor["hp"], minor["hearts"]) == (80, 5)
    main = _picked(STRONG + MEDIUM + WEAK, "main")
    assert [sum(low <= i < low + 100 for i in main["questions"]) for low in (1, 101, 201)] == [10, 6, 4]
    assert (main["hp"], main["hearts"]) == (140, 8)


def test_the_most_often_wrong_first_and_this_chapter_before_older_ones():
    old = _question(99, wrong=50, last="wrong", in_chapter=False)
    weak = [i for i in _picked([old, *WEAK, *MEDIUM, *STRONG])["questions"] if i < 100]
    assert weak == [20, 19, 18, 17, 16, 15]


def test_an_empty_group_is_filled_from_the_others():
    assert _picked(MEDIUM + STRONG)["questions"][:10] == [q["id"] for q in MEDIUM[:10]]
    assert len(_picked(STRONG)["questions"]) == 12


def test_wrong_once_but_known_now_is_not_weak():
    known = _question(1, wrong=3, reps=2)
    shaky = _question(2, wrong=1, reps=1)
    assert _picked([known, shaky, *MEDIUM])["questions"][0] == 2


def test_few_questions_make_a_smaller_battle_and_too_few_none():
    small = _picked(WEAK[:8])
    assert (len(small["questions"]), small["hp"], small["hearts"]) == (8, 53, 5)
    assert _picked(WEAK[:7]) is None
    unseen = [_question(i, last=None) for i in range(301, 330)]
    reported = [_question(i, reported=1) for i in range(401, 430)]
    assert _picked(WEAK[:7] + unseen + reported) is None


def test_spare_questions_are_not_in_the_battle():
    picked = _picked(WEAK, spares=1)
    assert len(picked["spares"]) == 1 and not set(picked["spares"]) & set(picked["questions"])
    assert _picked(WEAK[:12], spares=1)["spares"] == []


def test_a_rematch_starts_with_what_went_wrong():
    assert _picked(WEAK + MEDIUM + STRONG, first=[210, 105])["questions"][:2] == [210, 105]


def _days(count, answers=5):
    return {f"2026-01-{day:02d}": answers for day in range(1, count + 1)}


def _standing(days, battles=(), today="2026-02-28"):
    return boss.standing(RULES, days, list(battles), today)


def _fought(number, attempt, result, finished_on):
    return {"number": number, "attempt": attempt, "result": result, "stars": 1 if result == "won" else 0,
            "finished_on": finished_on}


def test_a_study_day_has_five_answers():
    now = _standing({**_days(13), "2026-02-01": 4})
    assert (len(now["study_days"]), now["number"], now["kind"], now["days_left"]) == (13, 1, "minor", 1)
    assert (now["available"], now["reason"], now["attempt"]) == (False, "NOT_YET", 1)


def test_day_15_itself_is_the_day_of_the_boss():
    assert _standing(_days(14), today="2026-01-14")["days_left"] == 1  # day 14 is still going on
    for studied in (14, 15):  # before and after five answers on day 15
        now = _standing(_days(studied), today="2026-01-15")
        assert (now["available"], now["days_left"]) == (True, 0)


def test_the_boss_waits_from_day_15_on():
    now = _standing(_days(17))
    assert (now["available"], now["reason"], now["days_left"], now["passed"]) == (True, None, 0, [])


def test_a_win_opens_the_next_chapter_with_the_main_boss():
    now = _standing(_days(17), [_fought(1, 1, "won", "2026-01-16")])
    assert (now["number"], now["kind"], now["days_left"], now["reason"]) == (2, "main", 12, "NOT_YET")
    assert now["passed"] == [{"number": 1, "kind": "minor", "stars": 1, "result": "won"}]


def test_a_rematch_needs_one_more_study_day():
    lost = _fought(1, 1, "lost", "2026-01-17")
    assert _standing(_days(17), [lost])["reason"] == "REMATCH_LATER"
    again = _standing(_days(18), [lost])
    assert (again["available"], again["number"], again["attempt"]) == (True, 1, 2)


def test_losing_twice_goes_on_to_the_next_chapter():
    now = _standing(_days(20), [_fought(1, 1, "lost", "2026-01-16"), _fought(1, 2, "lost", "2026-01-18")])
    assert (now["number"], now["passed"][0]["result"]) == (2, "lost")


@pytest.mark.parametrize(
    ("due_right", "used", "stock", "next_in"),
    [
        ([24], 0, 0, 1),
        ([25], 0, 1, 25),
        ([80], 0, 3, None),  # three cards a chapter at most
        ([75, 50], 0, 4, None),  # the stock is full
        ([75, 30], 1, 3, 20),
        ([25], 1, 0, 25),
    ],
)
def test_cards_come_from_due_reviews(due_right, used, stock, next_in):
    """`due_right`: one number per chapter since the last main boss; `used`: cards taken into battles since then."""
    cards = boss.card_stock(RULES, due_right, used)
    assert (cards["stock"], cards["next_in"]) == (stock, next_in)
