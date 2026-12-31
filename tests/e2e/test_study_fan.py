"""E2E tests for UI2 flashcard fan & shuffle: plain backs, spring spread/lift, 6 MIX styles, done stack, keyboard & reduced motion."""

import re

import pytest
import test_m_sm2_c1b as c1b
from playwright.sync_api import expect, sync_playwright

https_server = c1b.https_server
offline_page = c1b.offline_page

MIX_NAMES = {
    "Trộn hai nửa",
    "Vòng tròn",
    "Tung bài",
    "Rút và cắm lại",
    "Lượn sóng",
    "Xoáy lốc",
}


def _make_cards(count=6):
    cards = []
    for i in range(1, count + 1):
        front = f"Nội dung thẻ {i} <img src=x onerror=window.__xss=1>" if i == 1 else f"Nội dung thẻ {i}"
        cards.append(
            {
                "id": 200 + i,
                "subject_id": 31,
                "question": f"Câu hỏi bí mật {i}",
                "options": ["A", "B"],
                "correct_index": 0,
                "flashcard_front": front,
                "flashcard_back": f"Đáp án {i}",
            }
        )
    return cards


def _seed_fan(page, width: int, count: int = 6):
    page.set_viewport_size({"width": width, "height": 844 if width == 390 else 800})
    cards = _make_cards(count)
    page.evaluate(
        """async (questions) => {
            window.__xss = undefined;
            closeModal('authModal');
            closeModal('moodModal');
            state.bootstrap = { daily_gen_used: 2, daily_gen_limit: 30, streak: 1 };
            renderTopbar();
            await FocusDeckDB.saveQuestions(questions);
            openPracticeArena(questions, 31, true, 'flashcard');
        }""",
        cards,
    )
    expect(page.locator(".fc-fan-deck")).to_be_visible()
    page.wait_for_function(
        "() => document.querySelector('#studyModal .modal-card').getAnimations().every(a => a.playState === 'finished')"
    )
    page.wait_for_timeout(450)


def _rotation_deg(el_locator) -> float:
    return el_locator.evaluate(
        """el => {
            const tf = getComputedStyle(el).transform;
            if (!tf || tf === 'none') return 0;
            const m = new DOMMatrixReadOnly(tf);
            return Math.round(Math.atan2(m.b, m.a) * (180 / Math.PI) * 10) / 10;
        }"""
    )


def _translate_y(el_locator) -> float:
    return el_locator.evaluate(
        """el => {
            const tf = getComputedStyle(el).transform;
            if (!tf || tf === 'none') return 0;
            return new DOMMatrixReadOnly(tf).m42;
        }"""
    )


def _visible_strip_width(card_locator) -> float:
    return card_locator.evaluate(
        """el => {
            const rect = el.getBoundingClientRect();
            const y = rect.top + rect.height * 0.5;
            let hitWidth = 0;
            for (let dx = 2; dx < rect.width; dx += 4) {
                const topEl = document.elementFromPoint(rect.left + dx, y);
                if (topEl && (topEl === el || el.contains(topEl))) {
                    hitWidth += 4;
                }
            }
            return hitWidth;
        }"""
    )


def _click_visible_strip(page, card_locator):
    point = card_locator.evaluate(
        """el => {
            const rect = el.getBoundingClientRect();
            const ys = [0.25, 0.5, 0.75].map(p => rect.top + rect.height * p);
            for (const y of ys) {
                for (let dx = 8; dx < rect.width - 4; dx += 4) {
                    const x = rect.left + dx;
                    if (x < 2 || x > window.innerWidth - 2) continue;
                    const hit = document.elementFromPoint(x, y);
                    if (hit && (hit === el || el.contains(hit))) {
                        return { x, y };
                    }
                }
            }
            return null;
        }"""
    )
    assert point is not None, "No unobstructed clickable point found on fan card"
    page.mouse.click(point["x"], point["y"])


@pytest.mark.parametrize("width", [390, 1280])
def test_fan_layout_cap_aria_plain_backs_and_shuffle_btn(offline_page, width):
    page = offline_page
    _seed_fan(page, width, count=6)

    fan_cards = page.locator(".fc-fan-card")
    expect(fan_cards).to_have_count(5)
    expect(page.locator("#flashcardEl")).to_have_count(0)
    expect(page.locator("#fcMsg")).to_have_text("Chọn một lá bất kỳ để bắt đầu")

    prev_right = None
    has_overlap = False
    for i in range(5):
        card = fan_cards.nth(i)
        box = card.bounding_box()
        assert box is not None
        dims = card.evaluate("el => ({ w: el.offsetWidth, h: el.offsetHeight })")
        expected_w = min(dims["h"] * 0.72, width - 32)
        assert abs(dims["w"] - expected_w) <= 2, f"Expected card width ~{expected_w}, got {dims}"
        assert dims["w"] <= width - 31

        if prev_right is not None and box["x"] < prev_right:
            has_overlap = True
        prev_right = box["x"] + box["width"]

        deg = _rotation_deg(card)
        assert -16.5 <= deg <= 16.5, f"Fan card {i} rotation out of range: {deg}"

        pos = card.evaluate("el => ({ left: getComputedStyle(el).left, top: getComputedStyle(el).top })")
        if i == 0:
            base_pos = pos
        else:
            assert pos == base_pos, f"Expected transform-only fan layout, got {pos} vs {base_pos}"

        strip_w = _visible_strip_width(card)
        assert strip_w >= (20 if width == 390 else 44), f"Fan card {i} visible strip too narrow: {strip_w}px"
        assert box["height"] >= 44

        aria = card.get_attribute("aria-label") or ""
        assert aria == f"Thẻ {i + 1}", f"Expected aria-label 'Thẻ {i + 1}', got {aria!r}"
        assert card.get_attribute("title") is None, "Fan card must not have title attribute"
        assert card.inner_text().strip() == "", f"Fan card must have no text/number, got {card.inner_text()!r}"
        assert card.locator(".fc-fan-num, .fc-fan-text, .fc-fan-icon, .fc-fan-pill").count() == 0

    shuf_btn = page.locator("#fcShuffleBtn")
    expect(shuf_btn).to_be_visible()
    expect(shuf_btn).to_have_text("Xáo bài")
    shuf_box = shuf_btn.bounding_box()
    assert shuf_box is not None and shuf_box["height"] >= 44

    deck_html = page.locator(".fc-fan-deck").inner_html()
    for i in range(1, 7):
        assert f"Nội dung thẻ {i}" not in deck_html
        assert f"Câu hỏi bí mật {i}" not in deck_html
    assert "onerror" not in deck_html

    assert has_overlap, "Expected fan cards to overlap"
    assert page.evaluate("() => window.__xss === undefined")
    assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
    assert page.locator("#studyModal .taunt, #studyModal .particles, #studyModal canvas").count() == 0


def test_natural_order_rightmost_card_in_front(offline_page):
    """Mockup fan: plain orange cards in natural order with the rightmost card on top."""
    page = offline_page
    _seed_fan(page, 1280, 6)
    front_card = page.locator(".fc-fan-card").nth(4)
    hit_last = front_card.evaluate("""el => {
        const r = el.getBoundingClientRect();
        const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
        return hit === el;
    }""")
    assert hit_last is True


def test_fan_tap_pick_animation_order_and_no_second_fan(offline_page):
    page = offline_page
    _seed_fan(page, 1280, count=6)

    fan_cards = page.locator(".fc-fan-card")
    target = fan_cards.nth(2)
    other = fan_cards.nth(0)

    _click_visible_strip(page, target)

    expect(target).to_have_class(re.compile(r"\bis-picked\b"))
    expect(other).to_have_class(re.compile(r"\bis-dismissed\b"))
    expect(page.locator("#fcShuffleBtn")).to_be_hidden()

    # Session starts at picked card (Thẻ 3, ID 203) with NO review event created
    expect(page.locator("#flashcardEl")).to_be_visible()
    expect(page.locator(".fc-fan-deck")).to_have_count(0)
    expect(page.locator("#flashcardEl .flashcard-face.front .fc-text")).to_have_text("Nội dung thẻ 3")
    assert page.evaluate("() => state.arena.questions[state.arena.index].id") == 203
    assert page.evaluate("() => FocusDeckDB.getPendingSyncEvents()") == []

    # Complete all 6 cards one by one via flip + ArrowRight: NO second fan, every card visited once
    seen_ids = []
    for step in range(6):
        expect(page.locator(".fc-fan-deck")).to_have_count(0)
        qid = page.evaluate("() => state.arena.questions[state.arena.index].id")
        seen_ids.append(qid)
        page.locator("#flashcardEl").click()
        page.locator("#flashcardEl").press("ArrowRight")
        if step < 5:
            page.wait_for_function("idx => state.arena.index === idx", arg=step + 1)

    expect(page.locator("#arenaBody")).to_contain_text("Đọc xong 6 thẻ", timeout=3000)
    expect(page.locator("#arenaBody")).to_contain_text("Nhớ hết, không thẻ nào bị quên.")
    assert seen_ids[0] == 203
    assert sorted(seen_ids) == [201, 202, 203, 204, 205, 206]
    events = page.evaluate("() => FocusDeckDB.getPendingSyncEvents()")
    assert len(events) == 6
    assert sorted(e["payload"]["question_id"] for e in events) == [201, 202, 203, 204, 205, 206]


@pytest.mark.parametrize("pick_key", ["Enter", "Space"])
def test_fan_hover_focus_lift_and_keyboard_pick(offline_page, pick_key):
    page = offline_page
    _seed_fan(page, 1280, count=4)

    card0 = page.locator(".fc-fan-card").nth(0)
    card1 = page.locator(".fc-fan-card").nth(1)

    y_rest = _translate_y(card1)
    box1 = card1.bounding_box()
    page.mouse.move(box1["x"] + box1["width"] * 0.2, box1["y"] + box1["height"] * 0.5)
    page.wait_for_timeout(250)
    assert _translate_y(card1) < y_rest - 15, "Expected hover lift on fan card"
    page.mouse.move(10, 10)
    page.wait_for_timeout(250)

    card0.focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowLeft")
    expect(card1).to_be_focused()
    page.wait_for_timeout(250)
    assert _translate_y(card1) < y_rest - 15, "Expected focus lift on fan card"

    page.keyboard.press(pick_key)
    expect(page.locator("#flashcardEl")).to_be_visible()
    expect(page.locator("#flashcardEl .flashcard-face.front .fc-text")).to_have_text("Nội dung thẻ 2")
    assert page.evaluate("() => FocusDeckDB.getPendingSyncEvents()") == []


def test_shuffle_button_mix_styles_never_repeat(offline_page):
    page = offline_page
    _seed_fan(page, 1280, count=6)

    seen_styles = []
    seen_orders = set()
    seen_orders.add(tuple(page.evaluate("() => state.arena.entries.map(e => e.question.id)")))

    for round_idx in range(4):
        shuf_btn = page.locator("#fcShuffleBtn")
        expect(shuf_btn).to_be_visible()
        expect(shuf_btn).to_be_enabled()
        shuf_btn.click()

        style = page.locator(".fc-fan-deck").get_attribute("data-mix-style")
        assert style in MIX_NAMES, f"Expected one of 6 MIX styles, got {style!r}"
        expect(page.locator("#fcMsg")).to_have_text(f"{style}...")
        expect(shuf_btn).to_be_disabled()
        if seen_styles:
            assert style != seen_styles[-1], f"Repeated MIX style {style!r} consecutively"
        seen_styles.append(style)

        # Wait for shuffle to finish and fan to open again
        expect(page.locator("#fcMsg")).to_have_text("Chọn một lá bất kỳ để bắt đầu", timeout=4000)
        expect(page.locator("#fcShuffleBtn")).to_be_enabled()
        page.wait_for_timeout(450)
        seen_orders.add(tuple(page.evaluate("() => state.arena.entries.map(e => e.question.id)")))

    assert len(seen_orders) >= 2, "Expected StudySession.shuffleFan to reorder cards"

    # Next lesson: first shuffle must STILL never repeat the last MIX style used in the previous lesson
    page.evaluate(
        """() => {
            const qs = state.arena.questions;
            openPracticeArena(qs, 31, true, 'flashcard');
        }"""
    )
    expect(page.locator(".fc-fan-deck")).to_be_visible()
    page.wait_for_timeout(450)
    page.locator("#fcShuffleBtn").click()
    next_lesson_style = page.locator(".fc-fan-deck").get_attribute("data-mix-style")
    assert next_lesson_style in MIX_NAMES
    assert next_lesson_style != seen_styles[-1], "Repeated MIX style across lessons"
    expect(page.locator("#fcMsg")).to_have_text("Chọn một lá bất kỳ để bắt đầu", timeout=4000)


def test_a_card_tapped_while_shuffling_is_picked_from_the_shuffled_deck(offline_page):
    page = offline_page
    _seed_fan(page, 1280, count=6)
    before = page.evaluate("() => state.arena.entries.map(e => e.question.id)")
    page.evaluate("() => { Math.random = () => 0; }")  # This shuffle turns the deck round by one.

    page.locator("#fcShuffleBtn").click()
    page.wait_for_timeout(300)  # In the middle of the movement.
    page.locator(".fc-fan-card").nth(2).evaluate("el => el.click()")

    expect(page.locator("#flashcardEl")).to_be_visible()
    after = page.evaluate("() => state.arena.entries.map(e => e.question.id)")
    assert sorted(after) == sorted(before)
    shuffled = before[1:] + before[:1]
    assert after[0] == shuffled[2], (before, after)
    page.wait_for_timeout(1500)  # The end of the shuffle must not take the card away.
    expect(page.locator("#flashcardEl")).to_be_visible()


@pytest.mark.parametrize("width", [390, 1280])
def test_done_stack_top_left_counts_answered(offline_page, width):
    page = offline_page
    _seed_fan(page, width, count=4)

    _click_visible_strip(page, page.locator(".fc-fan-card").nth(0))
    expect(page.locator("#flashcardEl")).to_be_visible()
    assert page.locator(".fc-done-stack:visible").count() == 0

    page.locator("#flashcardEl").click()
    page.locator("#flashcardEl").press("ArrowRight")
    page.wait_for_function("() => state.arena.index === 1")

    stack = page.locator(".fc-done-stack")
    expect(stack).to_be_visible()
    expect(stack.locator(".fc-done-count")).to_have_text("1")
    stack_box = stack.bounding_box()
    card_box = page.locator("#flashcardEl").bounding_box()
    scene_box = page.locator(".flashcard-scene").bounding_box()
    assert stack_box is not None and card_box is not None and scene_box is not None
    if width == 1280:
        assert stack_box["x"] < card_box["x"], f"Expected done stack left of card: {stack_box} vs {card_box}"
    else:
        assert stack_box["x"] <= scene_box["x"] + 20, f"Expected done stack at top-left: {stack_box} vs {scene_box}"
    assert stack_box["y"] <= scene_box["y"] + 24
    assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")

    page.locator("#flashcardEl").click()
    page.locator("#flashcardEl").press("ArrowLeft")
    page.wait_for_function("() => state.arena.index === 2")
    expect(page.locator(".fc-done-stack .fc-done-count")).to_have_text("2")
    assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")


def test_fan_reduced_motion_instant_and_shuffle_no_movement(https_server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 390, "height": 844},
            has_touch=True,
            reduced_motion="reduce",
            ignore_https_errors=True,
        )
        page = context.new_page()
        try:
            page.goto(str(https_server), wait_until="networkidle")
            _seed_fan(page, 390, count=5)

            fan_cards = page.locator(".fc-fan-card")
            expect(fan_cards).to_have_count(5)
            for i in range(5):
                deg = _rotation_deg(fan_cards.nth(i))
                assert abs(deg) < 0.1, f"Expected no rotation in reduced motion, got {deg}"

            # Shuffle in reduced motion: new order at once, no MIX animation
            orders = {tuple(page.evaluate("() => state.arena.entries.map(e => e.question.id)"))}
            for _ in range(5):
                page.locator("#fcShuffleBtn").click()
                assert page.locator(".fc-fan-deck").get_attribute("data-mix-style") is None
                expect(page.locator("#fcMsg")).to_have_text("Chọn một lá bất kỳ để bắt đầu")
                orders.add(tuple(page.evaluate("() => state.arena.entries.map(e => e.question.id)")))
            assert len(orders) >= 2

            # Pick card 4 -> instant transition
            _click_visible_strip(page, fan_cards.nth(3))
            expect(page.locator("#flashcardEl")).to_be_visible(timeout=200)
        finally:
            context.close()
            browser.close()


@pytest.mark.parametrize("first_tap", ["pick", "shuffle"])
def test_a_tap_while_the_fan_is_still_opening_is_not_lost(offline_page, first_tap):
    page = offline_page
    _seed_fan(page, 390, count=5)
    page.evaluate(
        """(tap) => {
            state.arena.fanDone = false;
            renderArenaCard();
            document.querySelector(tap === 'pick' ? '.fc-fan-card:last-child' : '#fcShuffleBtn').click();
        }""",
        first_tap,
    )
    if first_tap == "shuffle":
        expect(page.locator("#fcMsg")).to_have_text("Chọn một lá bất kỳ để bắt đầu", timeout=4000)
        page.wait_for_timeout(100)
        page.evaluate("document.querySelector('.fc-fan-card').click()")
    expect(page.locator("#flashcardEl")).to_be_visible(timeout=3000)


@pytest.mark.parametrize("action", ["fan", "swipe_left", "swipe_right"])
def test_account_change_during_an_animation_never_draws_the_next_card(offline_page, action):
    page = offline_page
    _seed_fan(page, 390, 4)
    expect(page.locator("#arenaReportBtn")).to_be_hidden()
    if action != "fan":
        page.locator(".fc-fan-card").first.press("Enter")
        expect(page.locator("#flashcardEl")).to_be_visible()
        expect(page.locator("#arenaReportBtn")).to_be_visible()
        page.locator("#flashcardEl").click()
        expect(page.locator("#flashcardEl")).to_have_class(re.compile(r"\bflipped\b"))
    page.evaluate(
        """(action) => {
            window.__leak = [];
            const current = action === 'fan' ? '' : 'Nội dung thẻ 1';
            new MutationObserver(() => {
                const text = document.getElementById('arenaBody').textContent;
                const hit = text.match(/Nội dung thẻ \\d/);
                if (hit && hit[0] !== current) window.__leak.push(hit[0]);
            }).observe(document.getElementById('arenaBody'), { childList: true, subtree: true });
            const key = (k) => document.getElementById('flashcardEl').dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true }));
            if (action === 'fan') document.querySelectorAll('.fc-fan-card')[1].click();
            if (action === 'swipe_left') key('ArrowLeft');
            if (action === 'swipe_right') key('ArrowRight');
            window.__work = clearPerUserCacheAndState({ clearAuth: true })
                .then(() => signIn('token-b', { id: 'user-b', username: 'b' }));
        }""",
        action,
    )
    page.evaluate("() => window.__work")
    expect(page.locator("#studyModal")).to_be_hidden(timeout=3000)
    page.wait_for_timeout(500)
    assert page.evaluate("() => window.__leak") == []
    owners = page.evaluate("() => FocusDeckDB.getAll('sync_queue').then((all) => all.filter((ev) => ev.type === 'answer').map((ev) => ev.user_id))")
    assert "user-b" not in owners and len(owners) == (1 if action != "fan" else 0)


@pytest.mark.parametrize("action", ["fan", "swipe_left", "swipe_right"])
@pytest.mark.parametrize("user", ["user-b", "same user"])
def test_a_new_token_during_an_animation_closes_the_old_lesson(offline_page, action, user):
    """Another tab signed in and this one has not reloaded yet: only the token tells, also for the same user."""
    page = offline_page
    _seed_fan(page, 390, 4)
    if action != "fan":
        page.locator(".fc-fan-card").first.press("Enter")
        expect(page.locator("#flashcardEl")).to_be_visible()
        page.locator("#flashcardEl").click()
        expect(page.locator("#flashcardEl")).to_have_class(re.compile(r"\bflipped\b"))
    before = page.evaluate(
        """([action, user]) => {
            window.__session = state.arena;
            const key = (k) => document.getElementById('flashcardEl').dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true }));
            if (action === 'fan') document.querySelectorAll('.fc-fan-card')[1].click();
            if (action === 'swipe_left') key('ArrowLeft');
            if (action === 'swipe_right') key('ArrowRight');
            localStorage.setItem('auth_token', 'another-token');
            if (user === 'user-b') localStorage.setItem('auth_user', JSON.stringify({ id: 'user-b', username: 'b' }));
            return StudySession.currentEntry(window.__session).key;
        }""",
        [action, user],
    )
    expect(page.locator("#studyModal")).to_be_hidden(timeout=3000)
    page.wait_for_timeout(400)
    assert page.evaluate("() => StudySession.currentEntry(window.__session).key") == before


@pytest.mark.parametrize("action", ["swipe_left", "swipe_right"])
def test_a_tap_after_the_same_user_signed_in_again_is_not_saved_for_the_old_lesson(offline_page, action):
    page = offline_page
    page.evaluate("""() => {
        localStorage.setItem('auth_token', 'first-token');
        localStorage.setItem('auth_user', JSON.stringify({ id: 'user-a', username: 'a' }));
    }""")
    _seed_fan(page, 390, 4)
    page.locator(".fc-fan-card").first.press("Enter")
    expect(page.locator("#flashcardEl")).to_be_visible()
    page.locator("#flashcardEl").click()
    expect(page.locator("#flashcardEl")).to_have_class(re.compile(r"\bflipped\b"))
    page.evaluate(
        """(action) => {
            localStorage.setItem('auth_token', 'another-token');
            const key = (k) => document.getElementById('flashcardEl').dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true }));
            if (action === 'swipe_left') key('ArrowLeft');
            if (action === 'swipe_right') key('ArrowRight');
        }""",
        action,
    )
    expect(page.locator("#studyModal")).to_be_hidden(timeout=3000)
    assert page.evaluate("() => FocusDeckDB.getAll('sync_queue').then((all) => all.length)") == 0
