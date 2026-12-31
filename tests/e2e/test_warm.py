"""js/warm.js: the screens are drawn once, unseen, before they are opened (first visits were 50-100 ms late in the Linux app)."""
from playwright.sync_api import expect
from test_tab_refill import app


def _warm(page):
    page.wait_for_function("document.getElementById('railMap') && document.querySelectorAll('#activityHeatmap i').length > 300", timeout=10000)
    page.wait_for_function("!document.querySelector('.is-warming')")


def test_a_page_drawn_beforehand_is_not_watched():
    """Observers and listeners of the rail belong to the open page only."""
    with app() as page:
        page.evaluate("closeModal('moodModal')")
        page.evaluate("FocusDeskWarm.pages()")
        _warm(page)
        assert page.evaluate("[_pathMotionCleanup, document.getElementById('railMid').classList.contains('motion-paused')]") == [None, True]
        page.click('.nav-item[data-tab="path"]')
        page.wait_for_function("_pathMotionCleanup && !document.getElementById('railMid').classList.contains('motion-paused')", timeout=5000)


def test_the_pages_are_drawn_before_the_first_visit_and_stay_closed():
    with app() as page:
        assert page.evaluate("window._currentTabName || 'home'") == "home"
        page.evaluate("closeModal('moodModal')")
        page.evaluate("FocusDeskWarm.pages()")
        _warm(page)
        expect(page.locator("#page-home")).to_be_visible()
        for shut in ("#page-path", "#page-notes", "#studyModal"):
            expect(page.locator(shut)).to_be_hidden()
        assert page.evaluate("[document.getElementById('arenaBody').childNodes.length, state.arena.entries.length, document.body.className.includes('study-open')]") == [0, 0, False]


def test_the_sample_question_is_drawn_unseen_and_leaves_a_real_one_alone():
    with app() as page:
        seen = page.evaluate("""async () => {
            const modal = document.getElementById('studyModal'), body = document.getElementById('arenaBody'), out = [];
            const drawing = FocusDeskWarm.lesson(), style = getComputedStyle(modal);
            out.push(style.display, Number(style.opacity) < 0.01, style.pointerEvents, body.querySelectorAll('.quiz-opt').length, modal.classList.contains('hidden'),
                modal.getAttribute('aria-hidden'), body.firstElementChild.inert);
            await drawing;
            out.push(body.childElementCount, getComputedStyle(modal).display);
            const second = FocusDeskWarm.lesson();
            openModal('studyModal'); body.innerHTML = '<p id="real">bài thật</p>';      // a lesson opened meanwhile
            out.push(getComputedStyle(modal).pointerEvents, Number(getComputedStyle(modal).opacity) < 0.01 && !modal.getAnimations().length);
            await second;
            out.push(body.textContent, getComputedStyle(modal).display, modal.hasAttribute('aria-hidden'));
            return out;
        }""")
        assert seen == ["flex", True, "none", 4, True, "true", True, 0, "none", "auto", False, "bài thật", "flex", False]


def test_someone_who_went_on_is_not_disturbed():
    with app() as page:
        page.evaluate("closeModal('moodModal')")
        page.evaluate("switchTab('notes')")
        page.wait_for_timeout(400)
        page.evaluate("window.__n = 0; const old = loadPathPage; loadPathPage = (...a) => { window.__n++; return old(...a); }; FocusDeskWarm.pages()")
        page.wait_for_timeout(2500)
        assert page.evaluate("window.__n") == 0
