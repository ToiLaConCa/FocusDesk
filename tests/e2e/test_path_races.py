"""Learning path: a late reply never replaces what the learner is looking at now (docs/review/root-cause.md, groups A-C)."""
import pytest
from playwright.sync_api import expect, sync_playwright
from test_study_session import (
    SAMPLE_DOC_A,
    IsolatedServer,
    _open_authenticated_page,
    _seed_user_and_subjects,
)

from tests.e2e.isolated_server import FIRST_SYNC, ONLY_MY_SYNCS

# Holds the first reply for a subject's path until window.__release() is called.
HOLD_FIRST = """(id) => {
    const real = window.fetch; let used = false;
    const gate = new Promise((r) => { window.__release = r; });
    window.fetch = async (url, opts) => {
        const hold = !used && String(url).includes(`/subjects/${id}/path`);
        if (hold) used = true;
        const res = await real(url, opts);
        if (hold) { window.__held = true; await gate; }
        return res;
    };
}"""
# In one tab the account changes only through these two; another tab makes this one reload (storage event).
SWITCH_TO_B = """() => clearPerUserCacheAndState({ clearAuth: true })
    .then(() => signIn('token-of-b', { id: 'user-b', username: 'user-b' }))"""


@pytest.fixture
def two_subjects():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(
            srv.url, [("Môn Một", SAMPLE_DOC_A, 2), ("Môn Hai", SAMPLE_DOC_A, 2)]
        )
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        page.wait_for_function("() => state.subjects.length === 2")
        try:
            yield page, seeded[0]["id"], seeded[1]["id"]
        finally:
            context.close()
            browser.close()


def _open_first_held(page, first):
    page.evaluate(HOLD_FIRST, first)
    page.evaluate("(id) => { state.activeSubjectId = id; switchTab('path'); }", first)
    page.wait_for_function("() => window.__held === true")


def _cached_name(page, subject_id):
    return page.evaluate(
        "async (id) => { const d = await FocusDeckDB.getMeta(`path_${id}`, null); return d && d.subject.name; }", subject_id
    )


def test_a_quick_second_subject_wins_over_the_late_first_reply(two_subjects):
    page, first, second = two_subjects
    _open_first_held(page, first)
    page.locator(".subj-pill", has_text="Môn Hai").click()
    expect(page.locator("#page-path #railMap")).to_be_visible()
    page.evaluate("() => window.__release()")
    page.wait_for_timeout(400)
    expect(page.locator("#pathActiveSubjectName")).to_contain_text("Môn Hai")
    expect(page.locator(".subj-pill.active")).to_contain_text("Môn Hai")
    expect(page.locator("#page-path #railMap")).to_be_visible()  # its reply is here
    assert _cached_name(page, second) == "Môn Hai"
    assert _cached_name(page, first) in (None, "Môn Một")


def test_a_reply_after_an_account_change_is_neither_drawn_nor_stored(two_subjects):
    page, first, _ = two_subjects
    page.evaluate(FIRST_SYNC)  # the app's first sync, a second after the start, would put the server's numbers back
    _open_first_held(page, first)
    page.evaluate("() => { state.bootstrap.streak = 7; state.game = { level: 5, streak: 7 }; renderPathGameStats(); }")
    expect(page.locator("#pathStreakCount")).to_have_text("7")
    page.evaluate(SWITCH_TO_B)
    page.evaluate("() => window.__release()")
    page.wait_for_timeout(400)
    shown = page.locator("#page-path").text_content()
    assert "Môn Một" not in shown and "Môn Hai" not in shown
    assert page.locator("#pathStreakCount").text_content() == "–"
    assert page.locator("#pathLevelNum").text_content() == "–"
    assert page.locator("#page-path #railMap").count() == 0
    assert _cached_name(page, first) is None


def test_b_an_older_reply_for_the_same_subject_does_not_undo_the_newer_one(two_subjects):
    page, first, _ = two_subjects
    page.evaluate(HOLD_FIRST, first)
    page.evaluate(
        """(id) => {
            const real = window.api; let n = 0;
            window.api = async (path, ...rest) => {
                const res = await real(path, ...rest);
                if (!String(path).endsWith(`/subjects/${id}/path`)) return res;
                n += 1;
                return { ...res, correct: 100 + n, answers: 200, due_review_count: 100 + n };  // tells the replies apart: 101 = first to arrive
            };
            state.activeSubjectId = id;
            switchTab('path');
        }""",
        first,
    )
    page.wait_for_function("() => window.__held === true")
    page.evaluate("() => { loadPathPage(); }")
    expect(page.locator("#railDonutCount")).to_have_text("101 câu")
    page.evaluate("() => window.__release()")
    page.wait_for_timeout(400)
    expect(page.locator("#railDonutCount")).to_have_text("101 câu")


def test_c_progress_panel_counts_the_same_days_as_the_rail(two_subjects):
    page, first, _ = two_subjects
    page.evaluate("(id) => { state.activeSubjectId = id; switchTab('path'); }", first)
    expect(page.locator("#page-path #railMap")).to_be_visible()
    for done in (1, 2):
        page.evaluate(
            """([id, done]) => renderLearningPath({
                subject: state.subjects.find((s) => s.id === id), chunk_count: 1, total_questions: 4, due_review_count: 0,
                answers: done * 5, correct: done * 4, latest_day: done,
                days: Array.from({ length: done }, (_, k) => ({ date: `2025-01-0${k + 1}`, answers: 5, correct: 4, stars: 3, lesson_day: k })),
                sessions: Array.from({ length: done + 1 }, (_, day) => ({ id: day + 1, day_number: day, status: day < done ? 'completed' : 'active', total_questions: 2, completed_questions: day < done ? 2 : 1, correct_count: 0 })),
            }, { number: 1, days_left: 14 - done, kind: 'minor', rules: { days_per_boss: 15 } })""",
            [first, done],
        )
        assert page.locator("#railMap .rail-node.done").count() == done
        assert page.locator("#railDaysGrid i.d").count() == done


@pytest.mark.parametrize("home_scroll", [0, 400])
def test_opening_from_a_scrolled_home_still_shows_the_active_node(two_subjects, home_scroll):
    page, first, _ = two_subjects
    page.set_viewport_size({"width": 390, "height": 844})
    page.evaluate("(y) => window.scrollTo(0, y)", home_scroll)
    page.wait_for_timeout(100)
    page.evaluate("(id) => { state.activeSubjectId = id; switchTab('path'); }", first)
    expect(page.locator("#nextDayBtn")).to_be_visible()
    page.wait_for_timeout(400)
    assert page.evaluate("""() => { const n = document.getElementById('nextDayBtn'), r = n.getBoundingClientRect();
        const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return Boolean(hit) && n.contains(hit); }""")


def test_a_signing_out_on_the_path_clears_the_old_accounts_path(two_subjects):
    page, first, _ = two_subjects
    page.evaluate("(id) => { state.activeSubjectId = id; switchTab('path'); }", first)
    expect(page.locator("#page-path #railMap")).to_be_visible()
    page.evaluate("() => { window.askConfirm = async () => true; return handleLogout(); }")
    text = page.evaluate("() => document.getElementById('page-path').textContent")
    assert "Môn Một" not in text and "Môn Hai" not in text
    assert page.locator("#railDonutCount").text_content() == "–"
    assert page.locator("#pathLevelNum").text_content() == "–"


def test_a_subject_changed_without_a_request_loads_its_own_path(two_subjects):
    page, first, second = two_subjects
    _open_first_held(page, first)
    page.evaluate("(id) => { chooseSubject(id); window.__release(); }", second)
    expect(page.locator("#pathActiveSubjectName")).to_contain_text("Môn Hai")
    expect(page.locator(".subj-pill.active")).to_contain_text("Môn Hai")
    expect(page.locator("#page-path #railMap")).to_be_visible()  # its reply is here
    assert _cached_name(page, second) == "Môn Hai"
    assert _cached_name(page, first) is None


@pytest.mark.parametrize("now", ["other account", "same account"])
def test_a_late_401_signs_out_only_the_session_that_sent_it(two_subjects, now):
    page, first, _ = two_subjects
    page.evaluate(ONLY_MY_SYNCS)  # the server would rightly answer 401 to a sync of the made-up session of b
    page.evaluate("""(id) => {
        const real = window.fetch; const gate = new Promise((r) => { window.__release = r; });
        window.fetch = async (url, opts) => {
            // token-of-b exists only in this test: the server would refuse the background sync with it.
            if (window.__held && String(url).includes('/api/sync/')) return new Promise(() => {});
            if (!String(url).includes(`/subjects/${id}/path`)) return real(url, opts);
            window.__held = true; await gate;
            return new Response('{"code":"UNAUTHORIZED"}', { status: 401, headers: { 'Content-Type': 'application/json' } });
        };
        state.activeSubjectId = id; switchTab('path');
    }""", first)
    page.wait_for_function("() => window.__held === true")
    if now == "other account":
        page.evaluate(SWITCH_TO_B)
    page.evaluate("() => window.__release()")
    page.wait_for_timeout(400)
    token = page.evaluate("() => localStorage.getItem('auth_token')")
    assert token == ("token-of-b" if now == "other account" else None)


def test_a_late_reply_does_not_jump_after_a_scrollbar_drag(two_subjects):
    """A scrollbar drag sends no wheel, touch or key event: only the position tells."""
    page, first, _ = two_subjects
    page.set_viewport_size({"width": 390, "height": 500})
    page.evaluate("(id) => { state.activeSubjectId = id; switchTab('path'); }", first)
    expect(page.locator("#page-path #railMap")).to_be_visible()
    page.wait_for_timeout(300)
    page.evaluate(HOLD_FIRST, first)
    page.evaluate("(id) => { selectPathSubject(id); }", first)
    page.wait_for_function("() => window.__held === true")
    page.evaluate("() => document.getElementById('railMid').scrollBy(0, -150)")
    before = page.evaluate("() => document.getElementById('railMid').scrollTop")
    page.evaluate("() => window.__release()")
    expect(page.locator("#page-path #railMap")).to_be_visible()
    page.wait_for_timeout(300)
    assert page.evaluate("() => document.getElementById('railMid').scrollTop") == before


def test_a_failed_load_does_not_keep_the_numbers_of_the_previous_subject(two_subjects):
    page, first, second = two_subjects
    page.evaluate("(id) => { chooseSubject(id); switchTab('path'); }", first)
    expect(page.locator("#page-path #railMap")).to_be_visible()
    expect(page.locator("#railDonutCount")).to_have_text("Chưa có câu nào")
    page.route(f"**/api/subjects/{second}/path", lambda route: route.fulfill(
        status=500, content_type="application/json", body='{"detail":"Lỗi thử","code":"X"}'))
    page.locator(".subj-pill", has_text="Môn Hai").click()
    expect(page.locator("#pathContent")).to_contain_text("Lỗi thử")
    expect(page.locator("#pathActiveSubjectName")).to_have_text("Môn Hai")
    for box in ("railDonutCount", "railDonutPct", "railCountNum"):
        expect(page.locator(f"#{box}")).to_have_text("–")


def test_a_late_game_reply_of_the_old_account_does_not_set_the_new_ones_level(two_subjects):
    page, _first, _ = two_subjects
    page.evaluate("""() => {
        const real = window.fetch; const gate = new Promise((r) => { window.__release = r; });
        window.fetch = async (url, opts) => {
            if (!String(url).includes('/api/game') || window.__held) return real(url, opts);
            window.__held = true; await gate;
            return new Response('{"exp":950,"level":9,"exp_into_level":50,"exp_for_next":100,"streak":44,"longest_streak":44}',
                { status: 200, headers: { 'Content-Type': 'application/json' } });
        };
        refreshAll();
    }""")
    page.wait_for_function("() => window.__held === true")
    page.evaluate(SWITCH_TO_B)
    page.evaluate("() => { switchTab('path'); window.__release(); }")
    page.wait_for_timeout(400)
    assert page.locator("#pathLevelNum").text_content() == "–"
    assert page.locator("#pathStreakCount").text_content() == "–"


def test_signing_out_in_another_tab_clears_the_open_path(two_subjects):
    page, first, _ = two_subjects
    page.evaluate("(id) => { chooseSubject(id); switchTab('path'); }", first)
    expect(page.locator("#page-path #railMap")).to_be_visible()
    other = page.context.new_page()
    other.goto(page.url)
    other.wait_for_function("() => state.subjects.length === 2")
    other.evaluate("() => { window.askConfirm = async () => true; return handleLogout(); }")
    expect(page.locator("#authModal")).to_be_visible()
    assert "Môn Một" not in page.locator("#page-path").text_content()


def test_the_path_after_signing_in_again_from_the_open_path(two_subjects):
    page, first, _ = two_subjects
    page.evaluate("(id) => { chooseSubject(id); switchTab('path'); }", first)
    expect(page.locator("#page-path #railMap")).to_be_visible()
    page.evaluate("() => { window.askConfirm = async () => true; return handleLogout(); }")
    page.fill("#authUsernameInput", "user-0")
    page.fill("#authPasswordInput", "SuperSecret12345!")
    page.click("#authLoginBtn")
    page.wait_for_function("() => state.subjects.length === 2")
    page.evaluate("(id) => { chooseSubject(id); switchTab('path'); }", first)
    expect(page.locator("#page-path #railMap")).to_be_visible()
    expect(page.locator("#pathActiveSubjectName")).to_have_text("Môn Một")


def test_an_older_reply_does_not_replace_the_newer_cached_path(two_subjects):
    """A, then B, then A again: the first reply for A comes last."""
    page, first, second = two_subjects
    _open_first_held(page, first)
    page.evaluate("(id) => selectPathSubject(id)", second)
    expect(page.locator("#pathActiveSubjectName")).to_contain_text("Môn Hai")
    page.evaluate("(id) => selectPathSubject(id)", first)
    expect(page.locator("#pathActiveSubjectName")).to_contain_text("Môn Một")
    expect(page.locator("#page-path #railMap")).to_be_visible()  # the second reply is here
    page.evaluate("(id) => FocusDeckDB.setMeta(`path_${id}`, { subject: { name: 'mới hơn' } })", first)
    page.evaluate("() => window.__release()")
    page.wait_for_timeout(400)
    assert _cached_name(page, first) == "mới hơn"


def test_the_chapter_of_the_old_subject_leaves_with_it(two_subjects):
    page, first, second = two_subjects
    page.evaluate("(id) => { chooseSubject(id); switchTab('path'); }", first)
    expect(page.locator("#railTag")).to_be_visible()
    page.evaluate("() => { const real = window.api; window.api = async (path, ...rest) => { await new Promise((r) => { window.__go = r; }); return real(path, ...rest); }; }")
    page.evaluate("(id) => selectPathSubject(id)", second)
    expect(page.locator("#pathActiveSubjectName")).to_contain_text("Môn Hai")
    expect(page.locator("#railTag")).to_be_hidden(timeout=1000)


def test_a_reply_after_the_page_was_left_starts_no_motion(two_subjects):
    page, first, _second = two_subjects
    _open_first_held(page, first)
    page.evaluate("() => switchTab('home')")
    page.evaluate("() => window.__release()")
    page.wait_for_timeout(400)
    assert page.evaluate("() => _pathMotionCleanup === null")
    page.evaluate("() => switchTab('path')")
    expect(page.locator("#railMap")).to_be_visible()
    assert page.evaluate("() => _pathMotionCleanup !== null")


def test_a_refresh_keeps_the_focus_on_the_subject_pill(two_subjects):
    page, first, _second = two_subjects
    page.evaluate("(id) => { chooseSubject(id); switchTab('path'); }", first)
    expect(page.locator("#railMap")).to_be_visible()
    page.locator("#pathSubjectPills .subj-pill.active").focus()
    page.evaluate("() => loadPathPage()")
    expect(page.locator("#pathSubjectPills .subj-pill.active")).to_be_focused()


@pytest.mark.parametrize("stored", ["no path", "a path of the app before the rail"])
def test_lessons_without_stored_study_days_draw_no_invented_rail_offline(two_subjects, stored):
    page, _first, second = two_subjects
    page.route("**/api/**", lambda route: route.abort())
    page.evaluate("""async ([id, old]) => {
        const lesson = (n, status) => ({ id: 900 + n, subject_id: id, day_number: n, status, total_questions: 4, completed_questions: status === 'active' ? 1 : 4 });
        await FocusDeckDB.saveSessions([lesson(0, 'completed'), lesson(1, 'active')], FocusDeskSession.snapshot().owner, Date.now());
        await FocusDeckDB.setMeta(`path_${id}`, old ? { subject: { id, name: 'Môn Hai' }, chunk_count: 1, total_questions: 8, sessions: [] } : null);
        chooseSubject(id); switchTab('path');
    }""", [second, stored != "no path"])
    expect(page.locator("#pathContent")).to_contain_text("chưa có đường ray đã lưu")
    assert page.locator("#railMap").count() == 0
    expect(page.locator("#railTag")).to_be_hidden()
    expect(page.locator("#railCountNum")).to_have_text("–")
    page.locator("#nextDayBtn").click()  # what was downloaded can still be learned
    expect(page.locator("#railPop")).to_have_attribute("data-lesson", "1")
    expect(page.locator("#railPop")).to_contain_text("Còn 3 câu")


@pytest.mark.parametrize("kept", ["nothing", "documents"])
def test_a_subject_never_loaded_shows_no_invented_numbers_offline(two_subjects, kept):
    page, _first, second = two_subjects
    page.route("**/api/**", lambda route: route.abort())
    page.evaluate("""async ([id, kept]) => {
        for (const store of ['questions', 'sessions', 'documents']) await FocusDeckDB.clear(store);
        if (kept === 'documents') await FocusDeckDB.put('documents', { id: 1, subject_id: id, filename: 'a.md' });
        chooseSubject(id); switchTab('path');
    }""", [second, kept])
    expect(page.locator("#pathContent")).to_contain_text("Chưa có dữ liệu ngoại tuyến")
    for box in ("railDonutCount", "railDonutPct", "railCountNum"):
        expect(page.locator(f"#{box}")).to_have_text("–")
