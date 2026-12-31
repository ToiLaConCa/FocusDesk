"""Which stages the practice rail shows (docs/CONTRACT.md C23)."""

from datetime import date, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
START = date(2026, 1, 1)


@pytest.fixture(scope="module")
def chapter():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.add_script_tag(path=str(ROOT / "frontend/js/logic/rail.js"))

        def run(boss_number: int | None, study_days: int, today: int):
            """The chapter after this many study days in a row from 1 January, seen on the `today`-th of January."""
            days = [
                {"date": (START + timedelta(i)).isoformat(), "stars": i % 3 + 1, "lesson_day": i} for i in range(study_days)
            ]
            return page.evaluate(
                "input => FocusDeskRail.chapter(input)",
                {"number": boss_number, "days": days, "today": (START + timedelta(today - 1)).isoformat(), "daysPerBoss": 15},
            )

        run.page = page
        yield run
        browser.close()


def _states(result) -> str:
    return "".join(stage["state"][0] for stage in result["stages"])  # d = done, n = now, l = lock


@pytest.mark.parametrize(
    ("number", "study_days", "today", "states", "cart", "days_left", "todays_number", "today_done"),
    [
        (1, 0, 1, "n" + "l" * 13, 0, 14, 1, False),
        (1, 11, 12, "d" * 11 + "nll", 11, 3, 12, False),  # the approved mockup
        (1, 12, 12, "d" * 11 + "nll", 11, 3, 12, True),  # five answers later
        (1, 11, 20, "d" * 11 + "nll", 11, 3, 12, False),  # a break does not move anything
        (1, 14, 15, "d" * 14, 14, 0, 15, False),
        (1, 20, 21, "d" * 14, 14, 0, 21, False),  # the boss waits, the learner went on
        (2, 15, 16, "n" + "l" * 13, 0, 14, 16, False),
        (2, 15, 15, "n" + "l" * 13, 0, 15, 15, True),  # beaten today: stage 16 is tomorrow's
        (2, 20, 21, "d" * 5 + "n" + "l" * 8, 5, 9, 21, False),
    ],
)
def test_stages(chapter, number, study_days, today, states, cart, days_left, todays_number, today_done):
    got = chapter(number, study_days, today)
    assert _states(got) == states
    assert (got["cart"], got["daysLeft"], got["today"], got["todayDone"]) == (cart, days_left, todays_number, today_done)
    assert (got["first"], got["bossDay"], got["kind"]) == (15 * number - 14, 15 * number, "minor" if number % 2 else "main")
    assert [stage["day"] for stage in got["stages"]] == list(range(15 * number - 14, 15 * number))


def test_a_stage_has_the_numbers_of_its_own_day(chapter):
    got = chapter(2, 20, 21)
    assert got["stages"][0] == {"day": 16, "state": "done", "tomorrow": False, "date": "2026-01-16", "stars": 1, "lessonDay": 15}
    assert got["stages"][5] == {"day": 21, "state": "now", "tomorrow": False, "date": None, "stars": 0, "lessonDay": None}
    assert chapter(1, 12, 12)["stages"][11]["stars"] == 3  # done today, still today's stage
    assert chapter(2, 15, 15)["stages"][0] == {
        "day": 16, "state": "now", "tomorrow": True, "date": None, "stars": 0, "lessonDay": None,
    }


@pytest.mark.parametrize(
    ("study_days", "today", "number"),
    [(0, 1, 1), (14, 15, 1), (15, 15, 1), (15, 16, 2), (30, 30, 2), (30, 31, 3)],  # (15, 15): day 15 is finished today
)
def test_without_boss_data_the_chapter_is_the_one_of_today(chapter, study_days, today, number):
    assert chapter(None, study_days, today)["number"] == number


@pytest.mark.parametrize(("study_days", "today"), [(0, 1), (4, 4), (4, 5), (14, 15), (15, 15), (20, 40)])
def test_the_day_of_every_other_screen_is_the_day_of_the_rail(chapter, study_days, today):
    last = (START + timedelta(study_days - 1)).isoformat() if study_days else None
    number = chapter.page.evaluate(
        "([subject, today]) => FocusDeskRail.studyDay(subject, today)",
        [{"study_days": study_days, "last_study_day": last}, (START + timedelta(today - 1)).isoformat()],
    )
    assert number == chapter(None, study_days, today)["today"]


def test_a_subject_without_numbers_is_on_its_first_day(chapter):
    assert chapter.page.evaluate("() => [FocusDeskRail.studyDay({}, '2026-01-01'), FocusDeskRail.studyDay(undefined, '2026-01-01')]") == [1, 1]
