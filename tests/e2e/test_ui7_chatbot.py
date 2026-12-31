"""UI7 Chatbot placeholder ("Lửa đang tập nói"): board drop, writing sequence, taps, pause, calm mode, layout."""
from __future__ import annotations

import pytest
from playwright.sync_api import expect
from test_tab_refill import WATCH, app

pytestmark = pytest.mark.skip(reason="the Chatbot page is out of this version (no AI); chatbot.js stays on disk and these tests with it")

WORDS = ["Xin chào!", "Cảm ơn!", "Câu hỏi hay", "Không biết", "Đúng rồi"]
HAPPY_EYES = "M22 49q3-6 6 0M36 49q3-6 6 0"


def _board_state(page):
    return page.evaluate("""() => {
        const pg = document.getElementById('page-chatbot');
        const head = pg.querySelector('.cb-head')?.textContent || '';
        const rightEl = pg.querySelector('.cb-right');
        const wrongEl = pg.querySelector('.cb-wrong');
        const eyes = pg.querySelector('.cb-pot .cb-eyes')?.getAttribute('d') || '';
        const running = ['.cb-board', '.cb-paper', '.cb-pot .cb-body'].flatMap((sel) => {
            const el = pg.querySelector(sel);
            return el ? el.getAnimations({ subtree: true }).filter((a) => a.playState === 'running').length : [0];
        }).reduce((a, b) => a + b, 0);
        return {
            word: head + (rightEl?.textContent || ''),
            wrongOpacity: wrongEl ? getComputedStyle(wrongEl).opacity : '',
            rightOpacity: rightEl ? getComputedStyle(rightEl).opacity : '',
            eyes,
            running,
            still: pg.classList.contains('cb-still'),
        };
    }""")


def _wait_word_finished(page, expected_word):
    page.wait_for_function(
        """([word, happy]) => {
            const pg = document.getElementById('page-chatbot');
            const head = pg.querySelector('.cb-head')?.textContent || '';
            const rightEl = pg.querySelector('.cb-right');
            const wrongEl = pg.querySelector('.cb-wrong');
            const eyes = pg.querySelector('.cb-pot .cb-eyes')?.getAttribute('d') || '';
            const running = ['.cb-board', '.cb-paper', '.cb-pot .cb-body'].some((sel) => {
                const el = pg.querySelector(sel);
                return el && el.getAnimations({ subtree: true }).some((a) => a.playState === 'running');
            });
            return (
                head + (rightEl?.textContent || '') === word &&
                eyes === happy &&
                wrongEl && getComputedStyle(wrongEl).opacity === '0' &&
                rightEl && getComputedStyle(rightEl).opacity === '1' &&
                !running
            );
        }""",
        arg=[expected_word, HAPPY_EYES],
        timeout=5000,
    )


def test_chatbot_structure_filters_accessibility_and_css_tokens():
    with app() as page:
        page.click('.nav-item[data-tab="chatbot"]')
        info = page.evaluate("""() => {
            const pg = document.getElementById('page-chatbot');
            const board = pg.querySelector('.cb-board');
            const pot = pg.querySelector('.cb-pot');
            const potSvg = pot?.querySelector('svg');
            const h1 = pg.querySelector('.cb-paper h1');
            const asks = [...pg.querySelectorAll('.cb-asks li')].map((li) => li.textContent);
            return {
                apiKeys: Object.keys(window.FocusDeskChatbot || {}).sort(),
                flameFns: ['figure', 'setFace'].every((k) => typeof window.FocusDeskFlame?.[k] === 'function'),
                hasUnbuilt: Boolean(document.querySelector('.unbuilt-card')),
                hasChalkFilter: Boolean(pg.querySelector('#cbChalk')),
                hasEdgeFilter: Boolean(pg.querySelector('#cbEdge')),
                boardAriaHidden: board?.getAttribute('aria-hidden'),
                potTag: pot?.tagName,
                potLabel: pot?.getAttribute('aria-label'),
                potSvgAriaHidden: potSvg?.getAttribute('aria-hidden'),
                h1Text: h1?.textContent,
                asks,
                topVar: getComputedStyle(pg).getPropertyValue('--top').trim(),
            };
        }""")
        assert info["apiKeys"] == ["left", "opened"]
        assert info["flameFns"] is True
        assert info["hasUnbuilt"] is False
        assert info["hasChalkFilter"] and info["hasEdgeFilter"]
        assert info["boardAriaHidden"] == "true"
        assert info["potTag"] == "BUTTON"
        assert info["potLabel"] == "Lửa viết chữ khác"
        assert info["potSvgAriaHidden"] == "true"
        assert info["h1Text"] == "Lửa đang tập nói"
        assert info["asks"] == ["Chương 2 nói gì?", "Cho ví dụ khác đi", "Sao câu này sai?"]
        assert info["topVar"] == "65px"


@pytest.mark.parametrize("width, height", [(360, 700), (390, 700), (390, 844), (768, 1024), (1280, 720), (1280, 800)])
def test_chatbot_no_horizontal_overflow_and_clear_of_bottom_dock(width, height):
    with app(width, height) as page:
        page.click('.nav-item[data-tab="chatbot"]')
        page.wait_for_timeout(200)
        assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
        if (width, height) in {(1280, 720), (390, 700)}:
            clearance = page.evaluate("""() => {
                window.scrollTo(0, document.documentElement.scrollHeight);
                const nav = document.querySelector('.bottom-nav').getBoundingClientRect();
                return ['.cb-board', '.cb-pot', '.cb-paper', '.cb-paper button'].map((sel) => {
                    const r = document.querySelector(`#page-chatbot ${sel}`).getBoundingClientRect();
                    const overlapsX = r.right > nav.left && r.left < nav.right;
                    return { sel, clear: !overlapsX || r.bottom <= nav.top + 1, bottom: r.bottom, navTop: nav.top };
                });
            }""")
            assert all(item["clear"] for item in clearance), clearance


@pytest.mark.parametrize("width, height", [(1280, 655), (1366, 640), (1024, 700), (1280, 800), (1600, 855)])
def test_the_paper_covers_neither_the_word_nor_a_question_on_the_board(width, height):
    """At 1280x655 the paper hid most of the third question: the word only followed the width of the window."""
    with app(width, height, reduced="reduce") as page:
        page.click('.nav-item[data-tab="chatbot"]')
        page.wait_for_timeout(200)
        covered = page.evaluate("""() => {
            const box = (e) => e.getBoundingClientRect(), paper = box(document.querySelector('#page-chatbot .cb-paper'));
            const meet = (r) => r.right > paper.left && r.left < paper.right && r.bottom > paper.top && r.top < paper.bottom;
            const nav = box(document.querySelector('.bottom-nav'));
            return { asks: [...document.querySelectorAll('#page-chatbot .cb-asks li')].map((li) => meet(box(li))), dock: paper.bottom > nav.top };
        }""")
        assert covered == {"asks": [False, False, False], "dock": False}


def test_chatbot_drop_on_open_five_words_tap_without_drop_and_rapid_taps():
    with app() as page:
        page.evaluate(WATCH, [])
        page.click('.nav-item[data-tab="chatbot"]')
        dropped = page.evaluate("() => window.__seen.moved.has(document.querySelector('#page-chatbot .cb-board'))")
        assert dropped is True
        _wait_word_finished(page, WORDS[0])

        # Tapping flame or board skips the drop and cycles through all five words.
        for idx, target in enumerate([".cb-pot", ".cb-board", ".cb-pot", ".cb-board", ".cb-pot"], start=1):
            page.evaluate(WATCH, [])
            page.click(f"#page-chatbot {target}")
            board_moved = page.evaluate("() => window.__seen.moved.has(document.querySelector('#page-chatbot .cb-board'))")
            assert board_moved is False
            _wait_word_finished(page, WORDS[idx % len(WORDS)])

        # Rapid tapping stops prior runs so only the last word runs to completion.
        for _ in range(4):
            page.click("#page-chatbot .cb-pot")
            page.wait_for_timeout(20)
        _wait_word_finished(page, WORDS[(5 + 4) % len(WORDS)])


def test_chatbot_left_visibilitychange_and_signout_stop_run_and_show_finished_word():
    with app() as page:
        # 1. left() via switching tabs
        page.click('.nav-item[data-tab="chatbot"]')
        page.wait_for_timeout(180)
        page.click('.nav-item[data-tab="home"]')
        state_after_left = _board_state(page)
        assert state_after_left["still"] is True
        assert state_after_left["running"] == 0
        assert state_after_left["word"] == WORDS[0]
        assert state_after_left["wrongOpacity"] == "0"
        assert state_after_left["rightOpacity"] == "1"
        assert state_after_left["eyes"] == HAPPY_EYES
        page.wait_for_timeout(1800)
        assert _board_state(page)["word"] == WORDS[0]

        # 2. Opening again starts the next word; hidden browser tab stops it for good
        page.click('.nav-item[data-tab="chatbot"]')
        page.wait_for_timeout(180)
        page.evaluate("""() => {
            Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
        hidden_state = _board_state(page)
        assert hidden_state["still"] is True
        assert hidden_state["running"] == 0
        assert hidden_state["word"] == WORDS[1]
        assert hidden_state["wrongOpacity"] == "0"
        assert hidden_state["rightOpacity"] == "1"
        assert hidden_state["eyes"] == HAPPY_EYES
        page.evaluate("""() => {
            Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
        page.wait_for_timeout(1800)
        visible_again = _board_state(page)
        assert visible_again["still"] is False
        assert visible_again["running"] == 0
        assert visible_again["word"] == WORDS[1]

        # 3. Sign-out stops the run for good
        page.click("#page-chatbot .cb-pot")
        page.wait_for_timeout(180)
        page.evaluate("() => { clearPerUserCacheAndState({ clearAuth: true }); }")
        signout_state = _board_state(page)
        assert signout_state["still"] is True
        assert signout_state["running"] == 0
        assert signout_state["word"] == WORDS[2]
        assert signout_state["wrongOpacity"] == "0"
        assert signout_state["rightOpacity"] == "1"
        assert signout_state["eyes"] == HAPPY_EYES

        # Re-opening starts the next word
        page.evaluate("() => closeModal('authModal')")
        page.click('.nav-item[data-tab="chatbot"]')
        _wait_word_finished(page, WORDS[3])


def test_chatbot_sway_pauses_with_cb_still_for_inactive_hidden_and_dialog():
    with app() as page:
        assert page.locator("#page-chatbot").evaluate("el => el.classList.contains('cb-still')") is True

        page.click('.nav-item[data-tab="chatbot"]')
        page.wait_for_timeout(100)
        sway_running = page.evaluate("""() => {
            const pg = document.getElementById('page-chatbot');
            const sway = pg.querySelector('.cb-pot .cb-sway');
            return [pg.classList.contains('cb-still'), getComputedStyle(sway).animationPlayState];
        }""")
        assert sway_running == [False, "running"]

        # Opening a dialog pauses the sway
        page.evaluate("() => openModal('noteModal')")
        page.wait_for_timeout(50)
        sway_dialog = page.evaluate("""() => {
            const pg = document.getElementById('page-chatbot');
            const sway = pg.querySelector('.cb-pot .cb-sway');
            return [pg.classList.contains('cb-still'), getComputedStyle(sway).animationPlayState];
        }""")
        assert sway_dialog == [True, "paused"]

        page.evaluate("() => closeModal('noteModal')")
        page.wait_for_timeout(50)
        assert page.locator("#page-chatbot").evaluate("el => el.classList.contains('cb-still')") is False


def test_chatbot_reduced_motion_shows_finished_words_with_zero_animation():
    with app(reduced="reduce") as page:
        page.evaluate(WATCH, [])
        page.click('.nav-item[data-tab="chatbot"]')
        assert page.evaluate("() => window.__seen.moved.size") == 0
        state_0 = _board_state(page)
        assert state_0["word"] == WORDS[0]
        assert state_0["wrongOpacity"] == "0"
        assert state_0["rightOpacity"] == "1"
        assert state_0["eyes"] == HAPPY_EYES
        assert page.evaluate("() => getComputedStyle(document.querySelector('#page-chatbot .cb-sway')).animationName") == "none"

        page.click("#page-chatbot .cb-pot")
        assert page.evaluate("() => window.__seen.moved.size") == 0
        state_1 = _board_state(page)
        assert state_1["word"] == WORDS[1]
        assert state_1["eyes"] == HAPPY_EYES


def test_chatbot_write_question_button_with_and_without_subject():
    with app() as page:
        page.click('.nav-item[data-tab="chatbot"]')
        page.click("#page-chatbot .cb-paper button")
        expect(page.locator("#noteModal")).to_be_visible()
        assert page.locator("#noteTitleInput").input_value() == "Câu muốn hỏi"
        assert page.evaluate("() => document.activeElement?.id") == "noteContentInput"

        # Without a subject: only the existing toast shows, nothing is filled in
        page.evaluate("""() => {
            closeModal('noteModal');
            document.getElementById('noteTitleInput').value = '';
            document.getElementById('noteContentInput').value = '';
            state.subjects = [];
        }""")
        page.click("#page-chatbot .cb-paper button")
        assert page.locator("#noteModal").evaluate("el => el.classList.contains('hidden')") is True
        expect(page.locator("#toast")).to_be_visible()
        assert page.locator("#noteTitleInput").input_value() == ""
