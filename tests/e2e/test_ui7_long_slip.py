"""E2E tests for ui7-long-slip (long result slip > 5 questions, hover/focus expand, gather flight, resize)."""

import re

import pytest
from conftest import answer_quiz
from playwright.sync_api import expect, sync_playwright
from test_study_session import _abort_sync
from test_ui3_quiz import (
    _let_the_report_through,
    _open_page,
    _report_on_screen,
    _seed_ui3_arena,
    ui3_server,  # noqa: F401
)


def _make_questions(count: int, *, long_first: bool = False) -> list[dict]:
    out = []
    for i in range(1, count + 1):
        q_text = (
            "Câu hỏi rất dài để kiểm tra cắt hai dòng với dấu ba chấm và mở rộng đầy đủ khi rê chuột hoặc lấy tiêu điểm bàn phím qua các lớp thuật toán đồ thị phức tạp bậc nhất?"
            if long_first and i == 1
            else f"Câu {i}: chiều cao nhỏ nhất của cây nhị phân có 7 nút là bao nhiêu tầng?"
        )
        right_opt = (
            "Phương án B rất dài mô tả chi tiết trường hợp xấu nhất khi dữ liệu đầu vào đã sắp xếp ngược theo thứ tự giảm dần trên toàn mảng lớn"
            if long_first and i == 1
            else "Đáp án đúng 3"
        )
        out.append(
            {
                "id": 9900 + i,
                "subject_id": 77,
                "session_id": 501,
                "question": q_text,
                "options": ["Phương án sai", right_opt, "4", "7"],
                "correct_index": 1,
                "explanation": "Cây đầy đủ.",
                "flashcard_front": f"Thẻ {i}",
                "flashcard_back": right_opt,
            }
        )
    return out


def _finish_quiz(page, total: int, wrong_indices: set[int] | tuple[int, ...] = ()) -> None:
    wrong = set(wrong_indices)
    for i in range(total):
        answer_quiz(page, 0 if i in wrong else 1)
        page.locator("#arenaNextBtn").click()
    expect(page.locator("#lessonDone")).to_be_visible(timeout=5000)


def test_ui7_short_slip_unchanged_and_long_slip_layouts(ui3_server):  # noqa: F811
    """5 questions keep the short DOM; 6, 10, 20 questions match desktop stub/list and mobile fixed-bar layouts."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            # 5 questions: exact short slip DOM & look
            for width, height in ((1280, 800), (390, 844)):
                ctx, page = _open_page(browser, server_url, token, width, height, reduced_motion=True)
                try:
                    _abort_sync(page)
                    _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=5, questions=_make_questions(5))
                    _finish_quiz(page, 5, wrong_indices={1})
                    expect(page.locator("#lessonDone")).not_to_have_class(re.compile(r"\bis-long\b"))
                    expect(page.locator(".lesson-slip")).not_to_have_class(re.compile(r"\bis-long\b"))
                    short_check = page.evaluate("""() => ({
                        tabIndices: Array.from(document.querySelectorAll('.lesson-slip-list li')).map(li => li.getAttribute('tabindex')),
                        actsInsideSlip: document.querySelector('.lesson-slip').contains(document.querySelector('.lesson-acts')),
                    })""")
                    assert short_check["tabIndices"] == [None] * 5
                    assert short_check["actsInsideSlip"] is False
                finally:
                    ctx.close()

            # 6, 10, 20 questions across 1280x800, 1280x720, 390x844
            for count in (6, 10, 20):
                qs = _make_questions(count)
                for width, height in ((1280, 800), (1280, 720), (390, 844)):
                    ctx, page = _open_page(browser, server_url, token, width, height, reduced_motion=True)
                    try:
                        _abort_sync(page)
                        _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=10, questions=qs)
                        _finish_quiz(page, count, wrong_indices={0, 2})

                        expect(page.locator("#lessonDone")).to_have_class(re.compile(r"\bis-long\b"))
                        expect(page.locator(".lesson-slip")).to_have_class(re.compile(r"\bis-long\b"))
                        expect(page.locator(".lesson-slip-list li")).to_have_count(count)
                        for button in ("#lessonRetryWrongBtn", "#lessonHomeBtn"):
                            expect(page.locator(button)).to_be_in_viewport(ratio=1)
                        page.evaluate("() => { document.getElementById('studyModalArena').scrollTop = 0; }")
                        for button in ("#lessonRetryWrongBtn", "#lessonHomeBtn"):
                            expect(page.locator(button)).to_be_in_viewport(ratio=1)

                        clear = page.evaluate("""() => {
                            const range = document.createRange(); range.selectNodeContents(document.querySelector('#lessonDone h2'));
                            const t = range.getBoundingClientRect(), f = document.querySelector('.lesson-hold > svg').getBoundingClientRect();
                            return f.left >= t.right || f.right <= t.left || f.bottom <= t.top || f.top >= t.bottom;
                        }""")
                        assert clear, (count, width, height)

                        if width > 760:
                            wide_info = page.evaluate("""() => {
                                const arena = document.getElementById('studyModalArena');
                                const slip = document.querySelector('.lesson-slip');
                                const ul = slip.querySelector('.lesson-slip-list');
                                const acts = slip.querySelector('.lesson-acts');
                                const h2 = slip.querySelector('h2');
                                const sum = slip.querySelector('.lesson-sum');
                                const sr = slip.getBoundingClientRect();
                                const ur = ul.getBoundingClientRect();
                                const sumR = sum.getBoundingClientRect();
                                const actsR = acts ? acts.getBoundingClientRect() : null;
                                const h2Range = document.createRange();
                                h2Range.selectNodeContents(h2);
                                return {
                                    docScroll: document.documentElement.scrollHeight > window.innerHeight,
                                    arenaScroll: arena.scrollHeight > arena.clientHeight + 1,
                                    slipInsideWindow: sr.top >= 0 && sr.bottom <= window.innerHeight && sr.left >= 0 && sr.right <= window.innerWidth,
                                    actsInSlip: Boolean(acts),
                                    stubLeftOfList: sumR.right <= ur.left + 2 && actsR.right <= ur.left + 2,
                                    h2Lines: h2Range.getClientRects().length,
                                    ulScrollable: ul.scrollHeight > ul.clientHeight + 1,
                                    hasMore: ul.classList.contains('is-more'),
                                };
                            }""")
                            assert not wide_info["docScroll"], (count, width, height, wide_info)
                            assert not wide_info["arenaScroll"], (count, width, height, wide_info)
                            assert wide_info["slipInsideWindow"], (count, width, height, wide_info)
                            assert wide_info["actsInSlip"] and wide_info["stubLeftOfList"], (count, width, height, wide_info)
                            assert wide_info["h2Lines"] >= 2, (count, width, height, wide_info)
                            if count == 20:
                                assert wide_info["ulScrollable"] and wide_info["hasMore"], (width, height, wide_info)
                                page.evaluate("() => { const ul = document.querySelector('.lesson-slip-list'); ul.scrollTop = ul.scrollHeight; ul.dispatchEvent(new Event('scroll')); }")
                                expect(page.locator(".lesson-slip-list")).not_to_have_class(re.compile(r"\bis-more\b"))
                        else:
                            narrow_info = page.evaluate("""() => {
                                const arena = document.getElementById('studyModalArena');
                                const h2 = document.querySelector('.lesson-slip h2').getBoundingClientRect();
                                const sub = document.getElementById('lessonDoneSub').getBoundingClientRect();
                                const sum = document.querySelector('.lesson-sum').getBoundingClientRect();
                                const ul = document.querySelector('.lesson-slip-list').getBoundingClientRect();
                                const acts = document.querySelector('.lesson-acts');
                                return {
                                    actsPos: getComputedStyle(acts).position,
                                    orderOk: h2.bottom <= sub.top + 4 && sub.bottom <= sum.top + 4 && sum.bottom <= ul.top + 4,
                                    arenaScrolls: arena.scrollHeight > arena.clientHeight,
                                };
                            }""")
                            assert narrow_info["actsPos"] == "fixed", (count, narrow_info)
                            assert narrow_info["orderOk"], (count, narrow_info)
                            if count >= 10:
                                assert narrow_info["arenaScrolls"], (count, narrow_info)
                            page.evaluate("() => { const a = document.getElementById('studyModalArena'); a.scrollTop = a.scrollHeight; }")
                            last_clear = page.evaluate("""() => {
                                const last = document.querySelector('.lesson-slip-list li:last-child').getBoundingClientRect();
                                const acts = document.querySelector('.lesson-acts').getBoundingClientRect();
                                return last.bottom <= acts.top + 1 && Math.abs(acts.bottom - innerHeight) <= 1;
                            }""")
                            assert last_clear, (count, width, height)
                    finally:
                        ctx.close()
        finally:
            browser.close()


@pytest.mark.parametrize("size", [(1280, 655), (1366, 640), (1366, 700), (1280, 800), (1600, 855)])
def test_ui7_the_stub_shows_both_buttons_whole_on_a_short_laptop_window(ui3_server, size):  # noqa: F811
    """At 1280x655 the torn edge cut the lower button and the stamp lay on the dashes."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token, *size, reduced_motion=True)
        try:
            _abort_sync(page)
            _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=10, questions=_make_questions(10))
            _finish_quiz(page, 10, wrong_indices={1, 4})
            seen = page.evaluate("""() => {
                const box = (s) => document.querySelector(s).getBoundingClientRect();
                const slip = box('.lesson-slip'), stub = box('.lesson-slip-list').left - slip.left;
                const buttons = [...document.querySelectorAll('.lesson-slip .lesson-acts button')].map((b) => b.getBoundingClientRect());
                return {
                    underTheLower: Math.round(slip.bottom - Math.max(...buttons.map((b) => b.bottom))),
                    acrossTheStub: (Math.max(...buttons.map((b) => b.right)) - Math.min(...buttons.map((b) => b.left))) / stub,
                    stampUnderTheDashes: Math.round(box('.lesson-grade').top - box('#lessonDoneSub').bottom),
                    stampOverTheButtons: Math.round(Math.min(...buttons.map((b) => b.top)) - box('.lesson-grade').bottom),
                    flameUnderTheChip: Math.round(box('.lesson-hold > svg path').top - box('#arenaXpChip').bottom),
                    flameOverTheRedRow: Math.round(box('.lesson-slip-list li:nth-child(2)').top - box('.lesson-hold > svg path').bottom),
                };
            }""")
            # the teeth of the torn edge are 10 px high
            assert seen["underTheLower"] >= 14 and seen["acrossTheStub"] > 0.75, seen
            assert seen["stampUnderTheDashes"] >= 0 and seen["stampOverTheButtons"] >= 0, seen
            assert seen["flameUnderTheChip"] >= 0 and seen["flameOverTheRedRow"] >= 0, seen
        finally:
            ctx.close()
            browser.close()


def test_ui7_resize_across_760_without_redrawing_and_no_sideways_scroll(ui3_server):  # noqa: F811
    """Resizing across 760px updates the layout without redrawing the slip; no sideways scrolling at 360..1280."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token, 390, 844, reduced_motion=True)
        try:
            _abort_sync(page)
            _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=4, questions=_make_questions(10))
            _finish_quiz(page, 10, wrong_indices={1, 4})

            page.evaluate("""() => {
                window.__ui7Slip = document.querySelector('.lesson-slip');
                window.__ui7Row = document.querySelector('.lesson-slip-list li');
                window.__ui7Xp = document.getElementById('lessonDoneXp');
            }""")

            for width, height in ((1280, 800), (1228, 700), (1100, 800), (960, 655), (768, 1024), (760, 900), (360, 740), (390, 844)):
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(80)
                snap = page.evaluate("""() => {
                    const arena = document.getElementById('studyModalArena');
                    const slip = document.querySelector('.lesson-slip');
                    const acts = document.querySelector('.lesson-acts');
                    return {
                        sameNodes: slip === window.__ui7Slip
                            && document.querySelector('.lesson-slip-list li') === window.__ui7Row
                            && document.getElementById('lessonDoneXp') === window.__ui7Xp,
                        actsInSlip: slip.contains(acts),
                        actsPos: getComputedStyle(acts).position,
                        // (the top bar behind the quiz is too wide at 360 px while it says that answers wait: BOARD `topbar-360`)
                        slipOutside: slip.getBoundingClientRect().left < 0 || slip.getBoundingClientRect().right > window.innerWidth,
                        arenaOverflow: arena.scrollWidth > arena.clientWidth,
                    };
                }""")
                assert snap["sameNodes"], (width, snap)
                assert not snap["slipOutside"] and not snap["arenaOverflow"], (width, snap)
                if width > 760:
                    assert snap["actsInSlip"] and snap["actsPos"] == "static", (width, snap)
                else:
                    assert not snap["actsInSlip"] and snap["actsPos"] == "fixed", (width, snap)
        finally:
            ctx.close()
            browser.close()


@pytest.mark.parametrize(
    "size,count",
    [((390, 844), 20), ((844, 390), 6), ((844, 390), 20), ((1280, 655), 20)],
)
def test_ui7_nothing_of_the_slip_is_cut_off_on_a_laptop_or_a_turned_phone(ui3_server, size, count):  # noqa: F811
    """The torn edge is a clip path: what lies below the height of the slip cannot be reached by scrolling either."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token, *size, reduced_motion=True)
        try:
            _abort_sync(page)
            _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=10, questions=_make_questions(count))
            page.evaluate("() => { state.subjects[0].name = 'Tên môn dài nhất được phép '.repeat(4).slice(0, 100); }")
            _finish_quiz(page, count, wrong_indices={0})
            expect(page.locator("#lessonDoneSub")).to_contain_text("Tên môn dài nhất")
            seen = page.evaluate("""() => {
                const slip = document.querySelector('.lesson-slip');
                return Object.fromEntries(['h2', '.lesson-grade', '#lessonDoneXp', '.lesson-slip-list li:first-child', '.lesson-slip-list li:last-child', '#lessonRetryWrongBtn', '#lessonHomeBtn'].map((s) => {
                    const el = document.querySelector(`#lessonDone ${s}`); el.scrollIntoView({ block: 'center' });
                    const r = el.getBoundingClientRect(), c = slip.getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
                    return [s, Boolean(hit) && (el === hit || el.contains(hit) || hit.contains(el)) && (!slip.contains(el) || (r.top >= c.top && r.bottom <= c.bottom))];
                }));
            }""")
            assert all(seen.values()), seen
        finally:
            ctx.close()
            browser.close()


def test_ui7_long_text_clamp_hover_focus_ring_and_screen_reader_text(ui3_server):  # noqa: F811
    """Rows of a long slip clamp >2 lines with ellipsis, show full text on hover/focus, and expose a focus ring."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token, 1280, 800, reduced_motion=True)
        try:
            _abort_sync(page)
            qs = _make_questions(6, long_first=True)
            _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=2, questions=qs)
            _finish_quiz(page, 6, wrong_indices={0})

            row = page.locator(".lesson-slip-list li").first
            tab_indices = page.locator(".lesson-slip-list li").evaluate_all("(els) => els.map(e => e.getAttribute('tabindex'))")
            assert tab_indices == ["0"] * 6

            clamped = row.evaluate("""(li) => {
                const s = li.querySelector('span');
                const a = li.querySelector('small');
                return {
                    spanClamp: getComputedStyle(s).webkitLineClamp,
                    smallClamp: getComputedStyle(a).webkitLineClamp,
                    spanTruncated: s.scrollHeight > s.clientHeight,
                    smallTruncated: a.scrollHeight > a.clientHeight,
                    spanFull: s.textContent,
                    smallFull: a.textContent,
                };
            }""")
            assert clamped["spanClamp"] == "2" and clamped["smallClamp"] == "2"
            assert clamped["spanTruncated"] and clamped["smallTruncated"]
            assert clamped["spanFull"] == qs[0]["question"]
            assert clamped["smallFull"] == qs[0]["options"][1]

            row.hover()
            hovered = row.evaluate("""(li) => {
                const s = li.querySelector('span'), a = li.querySelector('small');
                return {
                    spanClamp: getComputedStyle(s).webkitLineClamp,
                    smallClamp: getComputedStyle(a).webkitLineClamp,
                    spanFull: s.scrollHeight <= s.clientHeight + 2,
                    smallFull: a.scrollHeight <= a.clientHeight + 2,
                };
            }""")
            assert hovered["spanClamp"] == "none" and hovered["smallClamp"] == "none"
            assert hovered["spanFull"] and hovered["smallFull"]

            page.mouse.move(10, 10)
            # Tab to first row via keyboard so :focus-visible matches
            page.evaluate("() => document.querySelector('.lesson-slip-list li').focus()")
            page.keyboard.press("Tab")
            page.keyboard.press("Shift+Tab")
            focused = row.evaluate("""(li) => {
                const cs = getComputedStyle(li);
                const s = li.querySelector('span'), a = li.querySelector('small');
                return {
                    isFocused: document.activeElement === li,
                    outlineStyle: cs.outlineStyle,
                    outlineWidth: parseFloat(cs.outlineWidth),
                    spanClamp: getComputedStyle(s).webkitLineClamp,
                    smallClamp: getComputedStyle(a).webkitLineClamp,
                };
            }""")
            assert focused["isFocused"]
            assert focused["outlineStyle"] != "none" and focused["outlineWidth"] >= 2
            assert focused["spanClamp"] == "none" and focused["smallClamp"] == "none"
        finally:
            ctx.close()
            browser.close()


def test_ui7_flame_helper_and_entrance_animations(ui3_server):  # noqa: F811
    """FocusDeskFlame.svg is shared, entrance uses phieu.js timings (transform/opacity only), calm skips animation."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page = _open_page(browser, server_url, token, 1280, 800, reduced_motion=False)
            try:
                _abort_sync(page)
                svg_markup = page.evaluate("() => FocusDeskFlame.svg({ eyes: 'M25 46v4M39 46v4', mouth: 'M24 56q8 7 16 0', cls: 'lesson-flame-svg' })")
                for cls_name in ("lesson-flame-svg", "flame-out", "flame-in", "eyes", "mouth"):
                    assert cls_name in svg_markup

                _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=6, questions=_make_questions(20))
                _finish_quiz(page, 20, wrong_indices={0, 1})

                anim_info = page.evaluate("""() => {
                    const rowAnims = Array.from(document.querySelectorAll('.lesson-slip-list li'))
                        .flatMap(li => li.getAnimations().map(a => a.effect.getComputedTiming().delay));
                    const gradeDelay = document.querySelector('.lesson-grade').getAnimations()[0]?.effect.getComputedTiming().delay;
                    const slipDelay = document.querySelector('.lesson-slip').getAnimations()[0]?.effect.getComputedTiming().delay;
                    const flameDelay = document.querySelector('.lesson-hold > svg').getAnimations().find(a => a.effect.getComputedTiming().iterations === 1)?.effect.getComputedTiming().delay;
                    const badProps = Array.from(document.querySelectorAll('#lessonDone, #lessonDone *'))
                        .flatMap(el => el.getAnimations())
                        .flatMap(a => a.effect.getKeyframes().flatMap(k => Object.keys(k)))
                        .filter(k => !['offset', 'easing', 'composite', 'computedOffset', 'transform', 'opacity'].includes(k));
                    return { rowAnims, gradeDelay, slipDelay, flameDelay, badProps };
                }""")
                assert len(anim_info["rowAnims"]) == 20
                assert anim_info["rowAnims"][0] == pytest.approx(450, abs=2)
                assert anim_info["rowAnims"][1] - anim_info["rowAnims"][0] == pytest.approx(30, abs=2)
                assert anim_info["gradeDelay"] == pytest.approx(1425, abs=5)
                assert anim_info["slipDelay"] == pytest.approx(1685, abs=5)
                assert anim_info["flameDelay"] == pytest.approx(1725, abs=5)
                assert anim_info["badProps"] == []
            finally:
                ctx.close()

            ctx, page = _open_page(browser, server_url, token, 1280, 800, reduced_motion=True)
            try:
                _abort_sync(page)
                _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=6, questions=_make_questions(6))
                _finish_quiz(page, 6, wrong_indices={0})
                calm_info = page.evaluate("""() => ({
                    xp: document.getElementById('lessonDoneXp').textContent,
                    anims: Array.from(document.querySelectorAll('#lessonDone, #lessonDone *')).flatMap(el => el.getAnimations()).length,
                })""")
                assert calm_info["xp"] == "52"
                assert calm_info["anims"] == 0
            finally:
                ctx.close()
        finally:
            browser.close()


def test_ui7_retry_wrong_gather_guards_and_late_reports(ui3_server):  # noqa: F811
    """Gather flight (<=760ms, aria-hidden inside #studyModalArena, cleaned up), calm instant, double-tap/leave guards, late report."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            # 1. 20 red rows: <= 760ms, flying copies aria-hidden inside #studyModalArena, gone afterwards, double-tap/Enter safe
            ctx, page = _open_page(browser, server_url, token, 1280, 800, reduced_motion=False)
            try:
                _abort_sync(page)
                _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=3, questions=_make_questions(20))
                _finish_quiz(page, 20, wrong_indices=set(range(20)))
                page.evaluate("() => { window.__againCalls = 0; const orig = StudySession.again; StudySession.again = function(...a){ window.__againCalls++; return orig.apply(this, a); }; }")

                btn = page.locator("#lessonRetryWrongBtn")
                btn.focus()
                btn.press("Enter")
                btn.press("Enter")
                btn.click(force=True)

                fly_info = page.evaluate("""() => {
                    const arena = document.getElementById('studyModalArena');
                    const inside = Array.from(arena.querySelectorAll('.lesson-slip-fly'));
                    const outside = Array.from(document.querySelectorAll('.lesson-slip-fly')).filter(el => !arena.contains(el));
                    return {
                        count: inside.length,
                        allHidden: inside.every(el => el.getAttribute('aria-hidden') === 'true'),
                        outsideCount: outside.length,
                    };
                }""")
                assert fly_info["count"] == 20 and fly_info["allHidden"] and fly_info["outsideCount"] == 0

                page.wait_for_timeout(820)
                expect(page.locator("#quizPage")).to_be_visible(timeout=500)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/20")
                assert page.evaluate("() => window.__againCalls") == 1
                page.wait_for_timeout(250)
                assert page.locator(".lesson-slip-fly").count() == 0
            finally:
                ctx.close()

            # 2. Reduced motion opens at once with 0 flying copies
            ctx, page = _open_page(browser, server_url, token, 1280, 800, reduced_motion=True)
            try:
                _abort_sync(page)
                _seed_ui3_arena(page, mode="quiz", ask_confidence=False, questions=_make_questions(6))
                _finish_quiz(page, 6, wrong_indices={0, 1})
                page.locator("#lessonRetryWrongBtn").click()
                assert page.locator(".lesson-slip-fly").count() == 0
                expect(page.locator("#quizPage")).to_be_visible(timeout=200)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
            finally:
                ctx.close()

            # 3. Clicking "Về trang chủ" or X during gather flight never opens a round after leaving & removes flying copies
            for exit_btn in ("#lessonHomeBtn", "#arenaCloseBtn"):
                ctx, page = _open_page(browser, server_url, token, 1280, 800, reduced_motion=False)
                try:
                    _abort_sync(page)
                    _seed_ui3_arena(page, mode="quiz", ask_confidence=False, questions=_make_questions(6))
                    _finish_quiz(page, 6, wrong_indices={0, 1, 2})
                    page.evaluate("() => { window.__againCalls = 0; const orig = StudySession.again; StudySession.again = function(...a){ window.__againCalls++; return orig.apply(this, a); }; }")
                    page.locator("#lessonRetryWrongBtn").click()
                    page.wait_for_timeout(50)
                    assert page.locator("#studyModalArena .lesson-slip-fly").count() == 3
                    page.locator(exit_btn).click(force=True)
                    expect(page.locator("#studyModal")).to_be_hidden()
                    assert page.locator(".lesson-slip-fly").count() == 0
                    page.wait_for_timeout(800)
                    expect(page.locator("#studyModal")).to_be_hidden()
                    assert page.evaluate("() => window.__againCalls") == 0
                finally:
                    ctx.close()

            # 4. Late report during flight: (a) 2 wrong, 1 reported -> opens 1; (b) 1 wrong, reported -> slip stays whole
            ctx, page = _open_page(browser, server_url, token, 1280, 800, reduced_motion=False)
            try:
                _abort_sync(page)
                qs = _make_questions(6)
                _seed_ui3_arena(page, mode="quiz", ask_confidence=False, questions=qs)
                answer_quiz(page, 0)
                report1 = _report_on_screen(page)
                page.locator("#arenaNextBtn").click()
                answer_quiz(page, 0)
                page.locator("#arenaNextBtn").click()
                for _ in range(4):
                    answer_quiz(page, 1)
                    page.locator("#arenaNextBtn").click()
                page.locator("#lessonRetryWrongBtn").click()
                page.wait_for_timeout(40)
                _let_the_report_through(page, report1)
                expect(page.locator("#quizPage")).to_be_visible(timeout=2000)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")
                expect(page.locator("#quizPage")).to_contain_text("Câu 2:")
            finally:
                ctx.close()

            ctx, page = _open_page(browser, server_url, token, 1280, 800, reduced_motion=False)
            try:
                _abort_sync(page)
                qs = _make_questions(6)
                _seed_ui3_arena(page, mode="quiz", ask_confidence=False, questions=qs)
                answer_quiz(page, 0)
                report_only = _report_on_screen(page)
                page.locator("#arenaNextBtn").click()
                for _ in range(5):
                    answer_quiz(page, 1)
                    page.locator("#arenaNextBtn").click()
                page.locator("#lessonRetryWrongBtn").click()
                page.wait_for_timeout(40)
                _let_the_report_through(page, report_only)
                page.wait_for_timeout(600)
                expect(page.locator("#lessonDone")).to_be_visible()
                expect(page.locator("#lessonRetryWrongBtn")).to_be_hidden()
                whole = page.evaluate("""() => ({
                    fly: document.querySelectorAll('.lesson-slip-fly').length,
                    holdOpacity: getComputedStyle(document.querySelector('.lesson-hold')).opacity,
                    badVisibility: getComputedStyle(document.querySelector('.lesson-slip-list li.bad')).visibility,
                    inSlip: Boolean(document.getElementById('lessonDone')),
                })""")
                assert whole == {"fly": 0, "holdOpacity": "1", "badVisibility": "visible", "inSlip": True}
            finally:
                ctx.close()
        finally:
            browser.close()
