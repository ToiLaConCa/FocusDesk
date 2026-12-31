"""E2E tests for UI2 flashcards: mockup sizing, grab-point tilt, both-axis drag, velocity throw, halves tint, grade pill, R12 retry, and scroll."""

import re
import time

import pytest
import test_m_sm2_c1b as c1b
from playwright.sync_api import expect, sync_playwright

https_server = c1b.https_server
offline_page = c1b.offline_page


def _seed_cards(page, width: int, height: int = 844, cards=None):
    page.set_viewport_size({"width": width, "height": height})
    if cards is None:
        cards = [
            {
                "id": 101,
                "subject_id": 31,
                "question": "Câu 1 <img src=x onerror=window.__xss=1>",
                "options": ["A", "B"],
                "correct_index": 0,
                "flashcard_front": "Thẻ 1 <img src=x onerror=window.__xss=1>",
                "flashcard_back": "Đáp án 1 <script>window.__xss=2</script>",
                "source_excerpt": "Trích đoạn <b>1</b>",
            },
            {
                "id": 102,
                "subject_id": 31,
                "question": "Câu 2",
                "options": ["A", "B"],
                "correct_index": 0,
                "flashcard_front": "Thẻ 2",
                "flashcard_back": "Đáp án 2",
            },
            {
                "id": 103,
                "subject_id": 31,
                "question": "Câu 3",
                "options": ["A", "B"],
                "correct_index": 0,
                "flashcard_front": "Thẻ 3",
                "flashcard_back": "Đáp án 3",
            },
            {
                "id": 104,
                "subject_id": 31,
                "question": "Câu 4",
                "options": ["A", "B"],
                "correct_index": 0,
                "flashcard_front": "Thẻ 4",
                "flashcard_back": "Đáp án 4",
            },
        ]
    page.evaluate(
        """async (questions) => {
            window.__xss = undefined;
            closeModal('authModal');
            closeModal('moodModal');
            state.bootstrap = { daily_gen_used: 3, daily_gen_limit: 30, streak: 1 };
            renderTopbar();
            await FocusDeckDB.saveQuestions(questions);
            openPracticeArena(questions, 31, true, 'flashcard');
        }""",
        cards,
    )
    if len(cards) >= 2:
        fan_first = page.locator(".fc-fan-card").first
        expect(fan_first).to_be_visible()
        fan_first.focus()
        fan_first.press("Enter")
    expect(page.locator("#flashcardEl")).to_be_visible()
    page.wait_for_function(
        "() => document.querySelector('#studyModal .modal-card').getAnimations().every(a => a.playState === 'finished')"
    )
    page.wait_for_timeout(350)


def _drag(page, dx: float, dy: float, release: bool = True, steps: int = 8, y_frac: float = 0.5):
    card = page.locator("#flashcardEl")
    box = card.bounding_box()
    assert box is not None
    sx = box["x"] + box["width"] / 2
    sy = box["y"] + box["height"] * y_frac
    page.mouse.move(sx, sy)
    page.mouse.down()
    page.mouse.move(sx + dx, sy + dy, steps=steps)
    if release:
        page.mouse.up()


@pytest.mark.parametrize("viewport", [(390, 844), (390, 667), (1280, 800), (1920, 1080)])
def test_flashcard_face_layout_sizes_and_xss_escape(offline_page, viewport):
    width, height = viewport
    page = offline_page
    _seed_cards(page, width, height)

    card = page.locator("#flashcardEl")
    box = card.bounding_box()
    assert box is not None

    # As big as the window allows, with the buttons under it still on screen
    assert box["height"] >= 0.55 * height or box["height"] >= 640, box
    assert abs(box["width"] - min(box["height"] * 0.72, width - 32)) <= 2, box

    # No old rate buttons, caption, skip button, icon tile, or flip pill
    assert page.locator(".fc-rate-btn, .fc-rate-grid, .fc-rate-caption, #fcSkipBtn, .fc-skip-btn, .fc-icon-tile, .fc-flip-pill").count() == 0

    front = card.locator(".flashcard-face.front")
    styles = front.evaluate(
        """el => {
            const cs = getComputedStyle(el);
            return { radius: cs.borderTopLeftRadius, bgImage: cs.backgroundImage };
        }"""
    )
    assert styles["radius"] == "28px"
    assert "gradient" in styles["bgImage"]

    arena_box = page.locator("#arenaBody").bounding_box()
    assert arena_box is not None
    assert abs((box["x"] + box["width"] / 2) - (arena_box["x"] + arena_box["width"] / 2)) <= 8

    expect(front.locator(".fc-text")).to_contain_text("<img src=x onerror=window.__xss=1>")
    expect(front.locator(".fc-face-hint")).to_have_text("Chạm để xem đáp án")
    expect(page.locator("#fcHalfLeft")).to_have_text("Quên")
    expect(page.locator("#fcHalfRight")).to_have_text("Nhớ")

    expect(page.locator("#studyModal")).not_to_contain_text("vào Note")  # Fish, 26/12: only the report flag stays
    rb = page.locator("#arenaReportBtn").bounding_box()
    assert rb is not None and rb["height"] >= 44 and rb["width"] >= 44
    room = page.evaluate("() => (document.querySelector('.bottom-nav').offsetParent || getComputedStyle(document.querySelector('.bottom-nav')).display !== 'none') ? document.querySelector('.bottom-nav').getBoundingClientRect().top : innerHeight")
    assert box["y"] + box["height"] <= rb["y"] and rb["y"] + rb["height"] <= room, (box, rb, room)

    assert page.locator("#studyModal .taunt, #studyModal .particles, #studyModal canvas").count() == 0
    assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")

    card.click()
    expect(card).to_have_class(re.compile(r"\bflipped\b"))
    expect(card.locator(".flashcard-face.back .fc-text")).to_contain_text("<script>window.__xss=2</script>")
    expect(card.locator(".flashcard-face.back .fc-face-hint")).to_have_text("Kéo sang trái: Quên · sang phải: Nhớ")
    assert page.evaluate("() => window.__xss === undefined")


def test_swipe_blocked_before_first_flip(offline_page):
    page = offline_page
    _seed_cards(page, 390, 844)
    card = page.locator("#flashcardEl")

    for key in ["ArrowLeft", "ArrowRight"]:
        card.press(key)
        expect(page.locator("#fcMsg")).to_have_text("Lật thẻ xem đáp án trước đã")

    for dx in (-140, 140):
        _drag(page, dx, 0, release=True)
        page.wait_for_timeout(320)
        expect(page.locator("#fcMsg")).to_have_text("Lật thẻ xem đáp án trước đã")
        expect(page.locator("#fcHalfLeft")).to_have_css("opacity", "0.12")
        expect(page.locator("#fcHalfRight")).to_have_css("opacity", "0.12")

    assert page.evaluate("() => state.arena.index") == 0
    expect(card).to_have_attribute("aria-pressed", "false")
    assert page.evaluate("() => FocusDeckDB.getPendingSyncEvents()") == []


def test_drag_both_axes_grab_tilt_halves_tint_velocity_and_grade_pill(offline_page):
    page = offline_page
    _seed_cards(page, 1280, 800)
    card = page.locator("#flashcardEl")
    wrap = page.locator("#flashcardSwipeWrap")

    # Dragging in both axes moves X and Y; grabbing top vs bottom flips tilt sign
    _drag(page, 70, 45, release=False, y_frac=0.2)
    top_tf = wrap.evaluate(
        """el => {
            const m = new DOMMatrixReadOnly(getComputedStyle(el).transform);
            return { x: m.m41, y: m.m42, deg: Math.atan2(m.b, m.a) * (180 / Math.PI) };
        }"""
    )
    assert top_tf["x"] > 40 and top_tf["y"] > 20 and top_tf["deg"] > 1
    page.wait_for_function("() => Number(getComputedStyle(document.querySelector('#fcHalfRight')).opacity) > 0.4", timeout=1000)
    assert float(page.locator("#fcHalfLeft").evaluate("el => getComputedStyle(el).opacity")) == pytest.approx(0.12, abs=0.02)
    page.mouse.up()
    page.wait_for_timeout(350)
    expect(page.locator("#fcHalfRight")).to_have_css("opacity", "0.12")

    _drag(page, 70, -30, release=False, y_frac=0.8)
    bot_deg = wrap.evaluate("el => Math.atan2(new DOMMatrixReadOnly(getComputedStyle(el).transform).b, new DOMMatrixReadOnly(getComputedStyle(el).transform).a) * (180 / Math.PI)")
    assert bot_deg < -1, f"Expected opposite tilt when grabbed near bottom, got {bot_deg}"
    page.mouse.up()
    page.wait_for_timeout(350)

    # Space flips card; drag left lights up Quên and swipe LEFT queues q=1 + R12 retry
    card.press("Space")
    expect(card).to_have_class(re.compile(r"\bflipped\b"))
    _drag(page, -80, 0, release=False)
    page.wait_for_function("() => Number(getComputedStyle(document.querySelector('#fcHalfLeft')).opacity) > 0.5", timeout=1000)
    page.mouse.up()
    page.wait_for_timeout(350)

    _drag(page, -140, 20, release=True)
    page.wait_for_function("() => state.arena.questions[state.arena.index]?.id === 102", timeout=3000)
    pill = page.locator("#fcGradePill")
    expect(pill).to_be_visible()
    expect(pill).to_have_attribute("role", "status")
    expect(pill).to_contain_text("Quên · nghĩ")

    assert page.evaluate("() => state.arena.entries.map(e => e.retry)") == [False, False, False, False, True]
    expect(page.locator("#arenaCounter")).to_have_text("0/4 đã nhớ · 1 cần đọc lại")

    # Card 102: flip, set thoughtMs = 14000 -> flick velocity > 0.6 px/ms with |x| < 100 -> "Khó · nghĩ 14 giây" in #ffb454
    card.press("Enter")
    page.evaluate("() => { StudySession.currentEntry(state.arena).thoughtMs = 14000; }")
    # In the page: from here the speed would depend on how busy the machine is.
    card.evaluate(
        """async (el) => {
            const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
            const send = (type, dx) => el.dispatchEvent(new PointerEvent(type,
                { bubbles: true, cancelable: true, pointerId: 1, isPrimary: true, button: 0, buttons: 1, clientX: x + dx, clientY: y }));
            const start = performance.now();
            send('pointerdown', 0);
            for (const dx of [20, 40, 60, 75]) { while (performance.now() < start + dx) {} send('pointermove', dx); }
            send('pointerup', 75);
        }"""
    )

    page.wait_for_function("() => state.arena.questions[state.arena.index]?.id === 103", timeout=3000)
    expect(pill).to_have_text("Khó · nghĩ 14 giây")
    assert pill.evaluate("el => getComputedStyle(el).backgroundColor") == "rgb(255, 180, 84)"
    page.wait_for_timeout(1750)
    expect(pill).to_be_hidden()

    # Card 103: failed save must NOT show grade pill; retry succeeds
    card.click()
    page.evaluate(
        """() => {
            window.__origOpen = FocusDeckDB.open.bind(FocusDeckDB);
            FocusDeckDB.open = async () => { throw new DOMException('Quota exceeded', 'QuotaExceededError'); };
        }"""
    )
    card.press("ArrowRight")
    expect(page.locator("#toast")).to_contain_text("Bộ nhớ thiết bị đã đầy", timeout=3000)
    expect(pill).to_be_hidden()
    page.evaluate("() => { FocusDeckDB.open = window.__origOpen; }")
    expect(page.locator(".flashcard-swipe-wrap.is-exiting")).to_have_count(0)  # the card has come back
    card.press("ArrowRight")
    page.wait_for_function("() => state.arena.questions[state.arena.index]?.id === 104", timeout=3000)

    # Card 104: ArrowRight
    card.click()
    card.press("ArrowRight")
    page.wait_for_function("() => state.arena.questions[state.arena.index]?.id === 101", timeout=3000)

    # Retry 101: wrong retry is NOT re-asked again
    expect(page.locator("#arenaCounter")).to_have_text("3/4 đã nhớ · 1 cần đọc lại")
    card.click()
    card.press("ArrowLeft")

    expect(page.locator("#arenaBody")).to_contain_text("Đọc xong 4 thẻ", timeout=3000)
    expect(page.locator("#arenaCounter")).to_have_text("3/4 đã nhớ · 1 cần đọc lại")
    final_events = page.evaluate("() => FocusDeckDB.getPendingSyncEvents()")
    assert [(e["payload"]["question_id"], e["payload"]["quality"]) for e in final_events] == [
        (101, 1),
        (102, 3),
        (103, 5),
        (104, 5),
        (101, 1),
    ]


def test_reduced_motion_no_rotation_or_flight(https_server):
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
            _seed_cards(page, 390, 844)
            card = page.locator("#flashcardEl")

            card.click()
            expect(card).to_have_class(re.compile(r"\bflipped\b"))
            tf = card.evaluate("el => getComputedStyle(el).transform")
            assert tf in ("none", "matrix(1, 0, 0, 1, 0, 0)"), f"Expected no rotation on flip, got {tf}"

            _drag(page, 60, 0, release=False)
            wrap_tf = page.locator("#flashcardSwipeWrap").evaluate("el => el.style.transform")
            assert "rotate" not in wrap_tf
            page.mouse.up()

            card.press("ArrowRight")
            page.wait_for_function("() => state.arena.questions[state.arena.index]?.id === 102", timeout=2000)
        finally:
            context.close()
            browser.close()


def test_long_text_shrinks_and_scrolls_while_sideways_drag_moves_card(https_server):
    long_back = "\n".join(
        f"Dòng giải thích chi tiết số {i}: Nội dung rất dài để kiểm tra cuộn dọc trên thẻ 390px."
        for i in range(1, 22)
    )
    cards = [
        {
            "id": 101,
            "subject_id": 31,
            "question": "Câu dài",
            "options": ["A", "B"],
            "correct_index": 0,
            "flashcard_front": "Thẻ có đáp án dài",
            "flashcard_back": long_back,
            "source_excerpt": "Trích đoạn dài ở cuối thẻ.",
        },
        {
            "id": 102,
            "subject_id": 31,
            "question": "Câu ngắn",
            "options": ["A", "B"],
            "correct_index": 0,
            "flashcard_front": "Thẻ ngắn",
            "flashcard_back": "Đáp án ngắn",
        },
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 390, "height": 667},
            has_touch=True,
            ignore_https_errors=True,
        )
        page = context.new_page()
        cdp = context.new_cdp_session(page)
        try:
            c1b.open_offline_on_main_device(page, https_server)
            _seed_cards(page, 390, 667, cards=cards)

            card = page.locator("#flashcardEl")
            card.click()
            expect(card).to_have_class(re.compile(r"\bflipped\b"))
            page.wait_for_function(
                "() => document.querySelector('#flashcardEl')?.getAnimations().every(a => a.playState === 'finished')"
            )

            expect(card.locator(".flashcard-face.back .fc-text")).to_have_class(re.compile(r"\bis-long\b"))
            back_scroll = page.locator(".flashcard-face.back .fc-face-center")
            metrics = back_scroll.evaluate("el => ({ sh: el.scrollHeight, ch: el.clientHeight, st: el.scrollTop })")
            assert metrics["sh"] > metrics["ch"] + 40, f"Expected overflowing back face, got {metrics}"
            assert metrics["st"] == 0

            # Vertical finger drag on overflowing text scrolls it without swiping or flipping
            box = back_scroll.bounding_box()
            assert box is not None
            sx = box["x"] + box["width"] / 2
            sy = box["y"] + box["height"] * 0.75
            ey = box["y"] + box["height"] * 0.25

            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": sx, "y": sy, "id": 1}]})
            time.sleep(0.02)
            for step in range(1, 10):
                y = sy + (ey - sy) * (step / 9)
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": sx, "y": y, "id": 1}]})
                time.sleep(0.02)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            page.wait_for_timeout(150)

            assert back_scroll.evaluate("el => el.scrollTop") > 20
            assert page.evaluate("() => state.arena.questions[state.arena.index]?.id") == 101
            expect(card).to_have_class(re.compile(r"\bflipped\b"))

            # Sideways finger drag on overflowing text moves the card and submits it
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": box["x"] + 40, "y": sy, "id": 2}]})
            time.sleep(0.02)
            for step in range(1, 10):
                x = box["x"] + 40 + 20 * step
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": sy, "id": 2}]})
                time.sleep(0.02)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            page.wait_for_function("() => state.arena.questions[state.arena.index]?.id === 102", timeout=3000)
        finally:
            context.close()
            browser.close()


@pytest.mark.parametrize(
    ("thinking", "quality", "label"), [(1, 5, "Dễ"), (8, 4, "Nhớ"), (20, 3, "Khó"), (90, 4, "Nhớ")]
)
def test_thinking_time_runs_from_the_card_on_screen_to_its_first_flip(offline_page, thinking, quality, label):
    page = offline_page
    _seed_cards(page, 1280, 800)
    skip = "(s) => { const now = performance.now.bind(performance); performance.now = () => now() + s * 1000; }"
    card = page.locator("#flashcardEl")
    page.evaluate(skip, thinking)
    card.press("Enter")
    page.evaluate(skip, 30)  # Reading the answer, and looking at both sides again, does not count.
    card.press("Enter")
    card.press("Enter")
    card.press("ArrowRight")
    expect(page.locator("#fcGradePill")).to_contain_text(label)
    events = page.evaluate("() => FocusDeckDB.getPendingSyncEvents()")
    assert [e["payload"]["quality"] for e in events] == [quality]
