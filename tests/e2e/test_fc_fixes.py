"""Flashcard gesture controls and generation quota during offline HTTPS practice."""

import pytest
import test_m_sm2_c1b as c1b
from playwright.sync_api import expect

https_server = c1b.https_server
offline_page = c1b.offline_page


@pytest.fixture(params=[390, 1280])
def practice(request, offline_page):
    page = offline_page
    width = request.param
    page.set_viewport_size({"width": width, "height": 844 if width == 390 else 800})
    page.evaluate("""async () => {
        closeModal('authModal');
        closeModal('moodModal');
        state.bootstrap = {daily_gen_used: 7, daily_gen_limit: 30, streak: 1};
        renderTopbar();
        const questions = [1, 2, 3, 4, 5].map(id => ({
            id, subject_id: 31, question: 'Câu ' + id, options: ['A', 'B'],
            correct_index: 0, flashcard_front: 'Thẻ ' + id, flashcard_back: 'A'
        }));
        await FocusDeckDB.saveQuestions(questions);
        openPracticeArena(questions, 31, true, 'flashcard');
    }""")
    fan_first = page.locator(".fc-fan-card").first
    expect(fan_first).to_be_visible()
    fan_first.focus()
    fan_first.press("Enter")
    expect(page.locator("#flashcardEl")).to_be_visible()
    return page


def test_swipe_requires_first_flip_and_keeps_revealed_on_flip_back(practice):
    page = practice
    card = page.locator("#flashcardEl")
    assert page.locator(".fc-rate-btn, .fc-rate-grid, .fc-rate-caption, #fcSkipBtn, .fc-skip-btn").count() == 0
    page.screenshot(animations="disabled", path=f".shots/fc-fixes-{page.viewport_size['width']}.png")
    card.click()
    expect(card).to_have_attribute("aria-pressed", "true")
    card.click()
    expect(card).to_have_attribute("aria-pressed", "false")
    card.press("ArrowLeft")
    page.wait_for_function("state.arena.index === 1")
    expect(page.locator("#fcGradePill")).to_be_visible()
    expect(page.locator("#fcGradePill")).to_contain_text("Quên")


def _grade(page, action):
    card = page.locator("#flashcardEl")
    if action.startswith("Arrow"):
        card.press(action)
    else:
        card.scroll_into_view_if_needed()
        box = card.bounding_box()
        x = box["x"] + box["width"] / 2
        y = box["y"] + box["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + (-130 if action == "left" else 130), y, steps=8)
        page.mouse.up()


@pytest.mark.parametrize("action", ["left", "right", "ArrowLeft", "ArrowRight"])
def test_blocked_before_flip(practice, action):
    page = practice
    _grade(page, action)

    assert page.evaluate("StudySession.currentEntry(state.arena).state === 'open'")
    # The spring moves once per frame: on a busy machine the way home takes as many frames, but longer.
    page.wait_for_function("!document.querySelector('#flashcardSwipeWrap').style.transform", timeout=3000)
    assert page.evaluate("FocusDeckDB.getPendingSyncEvents()") == []
    assert page.evaluate("state.arena.index") == 0
    expect(page.locator("#flashcardEl")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#fcMsg")).to_have_text("Lật thẻ xem đáp án trước đã")
    expect(page.locator("#fcHalfLeft")).to_have_css("opacity", "0.12")
    expect(page.locator("#fcHalfRight")).to_have_css("opacity", "0.12")


def test_grading_and_quota(practice):
    page = practice
    quota = page.locator("#settingsNewQuota")
    expect(quota).to_have_text("7/30")
    card = page.locator("#flashcardEl")
    for index, action in enumerate(["left", "right", "ArrowLeft", "ArrowRight"], 1):
        card.press("Enter")
        page.evaluate("() => { StudySession.currentEntry(state.arena).thoughtMs = 5000; }")
        _grade(page, action)
        page.wait_for_function("i => state.arena.index === i", arg=index, timeout=3000)
        expect(quota).to_have_text("7/30")
    events = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
    assert [e["payload"]["quality"] for e in events if e["type"] == "answer"] == [1, 4, 1, 4]


def test_quota_label(practice):
    assert practice.locator(".topbar .quota-pill, #topQuota").count() == 0
    row = practice.locator("#settingsModal .settings-quota-row:has(#settingsNewQuota)")
    expect(row).to_contain_text("Câu mới đã tạo hôm nay")
    expect(practice.locator("#settingsNewQuota")).to_have_text("7/30")
