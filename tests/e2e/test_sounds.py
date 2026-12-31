"""CONTRACT C36 in the browser: what is heard, when, and that its controls hold."""

import re

import pytest
from playwright.sync_api import expect
from test_desktop_app import _a_subject_with_questions, _dont_know_or_forgot, _open_a_lesson, _say_the_name, _start
from test_no_ai import _app

LISTEN = "() => { window.heard = []; const play = AM.phat; AM.phat = (name, n) => { heard.push(name === 'dung' ? `${name}${n}` : name); play(name, n); }; }"


def _heard(page, wanted):
    page.wait_for_function("(wanted) => JSON.stringify(heard) === JSON.stringify(wanted)", arg=wanted, timeout=8000)


def test_a_lesson_is_heard(tmp_path):
    with _start(tmp_path / "du-lieu") as (page, _):
        _say_the_name(page)
        _a_subject_with_questions(page)
        page.evaluate(LISTEN)
        page.evaluate("async () => { await refreshAll(); await launchDaySession(state.subjects[0].id, undefined, 'flashcard'); }")
        page.get_by_role("button", name="Thẻ 1").press("Enter")  # the fan of cards the lesson begins with
        card = page.locator("#flashcardEl")
        wanted = []
        for key, sounds in (("ArrowRight", ["lat", "dung0"]), ("ArrowRight", ["lat", "dung1"]), ("ArrowLeft", ["lat", "sai"]), ("ArrowRight", ["lat", "dung0"])):
            before = page.evaluate("() => StudySession.currentEntry(state.arena).key")
            expect(card).to_be_visible()
            page.keyboard.press("Enter")
            page.keyboard.press(key)
            wanted += sounds
            _heard(page, wanted)
            page.wait_for_function("(key) => StudySession.currentEntry(state.arena)?.key !== key", arg=before)


def test_a_quiz_is_heard_and_its_end_once(tmp_path):
    with _start(tmp_path / "du-lieu") as (page, _):
        _say_the_name(page)
        _a_subject_with_questions(page)
        _open_a_lesson(page)
        page.evaluate(LISTEN)
        page.evaluate("() => { state.arena.entries.splice(1); }")
        wanted = ["lat", "sai"] if page.locator("#quizRevealBtn").count() else ["sai"]
        _dont_know_or_forgot(page)
        _heard(page, wanted)
        page.evaluate("() => { state.arena.entries.splice(1); }")  # without the second try of the question
        page.locator("#arenaNextBtn").click()
        expect(page.locator("#lessonDoneXp")).to_be_visible()
        page.evaluate("() => renderArenaCard()")
        _heard(page, [*wanted, "xong"])


def test_the_radio_holds_at_the_next_start(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home, reduced_motion="reduce") as (page, _):
        _say_the_name(page)
        assert page.evaluate("() => [AM.tat, AM.muc, AM.tatNhac, AM.mucNhac]") == [False, 0.6, False, 0.5]
        page.evaluate("() => switchTab('profile')")
        page.locator("[data-to=amthanh]").click()
        with page.expect_response(re.compile("/api/settings")):
            page.locator("#tonhac").fill("20")
            page.locator("#tonhac").dispatch_event("change")
        with page.expect_response(re.compile("/api/settings")):
            page.locator("#dai").click()
        assert page.evaluate("() => [AM.tat, AM.muc, AM.tatNhac, AM.mucNhac]") == [True, 0.6, False, 0.2]
    with _start(home) as (page, _):
        page.wait_for_function("() => state.bootstrap")
        assert page.evaluate("() => [AM.tat, AM.mucNhac]") == [True, 0.2]


@pytest.mark.parametrize("size", [(954, 655), (390, 844)])
def test_the_two_controls_of_the_browser_version(size):
    with _app(size) as (page, *_):
        page.evaluate("() => { document.querySelectorAll('.modal-backdrop').forEach((el) => el.classList.add('hidden')); openSettingsModal(); }")
        box = page.locator("#soundControls")
        box.scroll_into_view_if_needed()
        assert page.evaluate("() => { const c = document.querySelector('#settingsModal .modal-card'); return c.scrollWidth <= c.clientWidth; }")
        expect(page.locator("#soundVolume")).to_have_value("60")
        with page.expect_response(re.compile("/api/settings")):
            page.get_by_label("Bật âm thanh").uncheck()
        assert page.evaluate("() => [AM.tat, AM.muc, AM.tatNhac, AM.mucNhac]") == [True, 0.6, False, 0.5]
        expect(page.locator("#soundVolume")).to_be_disabled()
        page.route("**/api/settings", lambda route: route.fulfill(status=500, json={"detail": "hỏng", "code": "X"}))
        page.get_by_label("Bật âm thanh").click()
        expect(page.get_by_label("Bật âm thanh")).not_to_be_checked()
        assert page.evaluate("() => AM.tat") is True, "what is not stored is not kept"
        page.unroute("**/api/settings")
