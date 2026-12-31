"""E2E tests for UI2 screens: Progress page, Flame, Motion, Home gradient cards, and shared subject colours."""

from __future__ import annotations

import json
import sqlite3
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import FIRST_SYNC, IsolatedServer, settle


def _auth_token(server_url: str) -> str:
    payload = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "Ui2ProgressDevice",
    }).encode("utf-8")
    for path in ("/api/auth/setup", "/api/auth/login"):
        req = urllib.request.Request(
            f"{server_url}{path}",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return json.loads(resp.read().decode())["token"]
        except (urllib.error.HTTPError, urllib.error.URLError):
            continue
    raise RuntimeError("Could not authenticate user-0")


def _open_page(browser, server_url: str, token: str, width: int, height: int, reduced_motion: str = "no-preference"):
    ctx = browser.new_context(viewport={"width": width, "height": height}, reduced_motion=reduced_motion)
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(server_url, wait_until="commit")
    page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{token}');
        localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
        localStorage.setItem('today_mood', 'normal');
    }}""")
    with settle(page):
        page.goto(server_url, wait_until="load")
    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)
    page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
    return ctx, page, errors


def _seed_progress_db(data_dir: str, today: date):
    with sqlite3.connect(Path(data_dir) / "moodlearn.db") as conn:
        s1 = conn.execute("INSERT INTO subjects (user_id, name, icon, color) VALUES ('user-0', 'DSA', '🧠', '#ffb454')").lastrowid
        s2 = conn.execute("INSERT INTO subjects (user_id, name, icon, color) VALUES ('user-0', 'C++17', '💻', '#5ee7d0')").lastrowid
        s3 = conn.execute("INSERT INTO subjects (user_id, name, icon, color) VALUES ('user-0', 'Mạng <img src=x>', '📘', '#ff9ac1')").lastrowid

        def add_chunk(sid, idx, chap):
            doc = conn.execute(
                "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, chunk_count) VALUES ('user-0', ?, 'a.md', 'a.md', 'md', 1)",
                (sid,),
            ).lastrowid
            return conn.execute(
                "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, content, chapter) VALUES ('user-0', ?, ?, ?, 'noi dung', ?)",
                (sid, doc, idx, chap),
            ).lastrowid

        # s1: 10 chapters (> 8 -> radar shows 8 weakest)
        for i in range(10):
            cid = add_chunk(s1, i, f"Ch{i + 1}")
            reps = 3 if i >= 8 else 1 if i >= 5 else 0  # 2 known, 3 learning, 5 not yet right
            wrong = 3 - i if i < 3 else 0
            conn.execute(
                """INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index,
                                          explanation, flashcard_front, flashcard_back, repetitions, next_review_date,
                                          last_result, wrong_count)
                   VALUES ('user-0', ?, ?, ?, '["A","B"]', 0, 'ok', 'f', 'b', ?, ?, '1', ?)""",
                (s1, cid, f"Câu yếu {i + 1}?", reps, (today + timedelta(days=i % 7)).isoformat(), wrong),
            )

        # s2: 2 chapters (< 3 -> bars instead of radar)
        for i, chap in enumerate(("Pointers", "OOP")):
            cid = add_chunk(s2, i, chap)
            conn.execute(
                """INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index,
                                          explanation, flashcard_front, flashcard_back, repetitions, next_review_date, last_result)
                   VALUES ('user-0', ?, ?, 'Câu C++?', '["A","B"]', 0, 'ok', 'f', 'b', ?, ?, '1')""",
                (s2, cid, 3 if i == 0 else 1, today.isoformat()),
            )

        for days_ago in (20, 13):  # What makes the ones with 3 repetitions remembered (CONTRACT C29).
            conn.execute(
                """INSERT INTO review_log (event_id, user_id, subject_id, question_id, result, mode, format, quality, local_date, answered_at, source)
                   SELECT ? || id, user_id, subject_id, id, 'correct', 'daily', 'quiz', 4, ?, ? || 'T05:00:00+00:00', 'live'
                   FROM questions WHERE repetitions = 3""",
                (f"known-{days_ago}-", *[(today - timedelta(days=days_ago)).isoformat()] * 2),
            )

        # s3: 0 chapters (empty state)
        add_chunk(s3, 0, "")

        # Active today session for s1 (4/10 done)
        conn.execute(
            """INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, completed_questions, status)
               VALUES ('user-0', ?, 0, ?, 10, 4, 'active')""",
            (s1, today.isoformat()),
        )

        # Streak + activity log for last 5 days + review_log for accuracy_7d
        for offset in range(5):
            d_str = (today - timedelta(days=offset)).isoformat()
            for k in range(12 if offset == 0 else 4):
                conn.execute(
                    "INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour) VALUES (?, 'user-0', ?, 'answer', 1, ?, 9)",
                    (f"ev-{offset}-{k}", s1, d_str),
                )
        q_first = conn.execute("SELECT id FROM questions WHERE subject_id = ? LIMIT 1", (s1,)).fetchone()[0]
        for idx, res in enumerate(("correct", "correct", "correct", "wrong")):
            conn.execute(
                "INSERT INTO review_log (event_id, user_id, subject_id, question_id, result, mode, format, quality, local_date, source) VALUES (?, 'user-0', ?, ?, ?, 'daily', 'quiz', 4, ?, 'live')",
                (f"rl-{idx}", s1, q_first, res, today.isoformat()),
            )
        conn.execute(
            "INSERT INTO notes (user_id, subject_id, title, content_md) VALUES ('user-0', ?, 'Note DSA', 'Noi dung')",
            (s1,),
        )
        conn.commit()
    return s1, s2, s3


BAR_PARTS = """(parts) => parts.map((el) => {
    const bar = el.parentElement.getBoundingClientRect(), part = el.getBoundingClientRect();
    if (Math.abs(part.left - bar.left) > 0.5) throw new Error('a part does not start at the left end');
    return [el.className, Math.round(100 * part.width / bar.width) / 100];
})"""


def test_progress_page_renders_real_numbers_and_empty_states():
    today = date.today()
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        browser = p.chromium.launch(headless=True)
        try:
            # 1. Empty account: plain sentences, no broken drawings, grey still flame, no "Phủ tài liệu"
            ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800)
            try:
                page.click('.nav-item[data-tab="notes"]')
                page.wait_for_selector("#page-notes.active")
                page.wait_for_timeout(200)
                empty_text = page.locator("#page-notes").inner_text()
                assert "Phủ tài liệu" not in empty_text
                assert page.locator("#progressFireBtn").evaluate("el => el.tagName === 'BUTTON' && el.classList.contains('off') && Boolean(el.getAttribute('aria-label'))")
                assert page.locator("#progressStreakDays").inner_text().strip() == "0"
                assert page.locator("#progressRadar").count() == 0
                assert page.locator("#subjectProgressList .stats-empty").count() == 1
                assert errors == []
            finally:
                ctx.close()

            # 2. Populated account
            _, s2, s3 = _seed_progress_db(srv.tmp_dir, today)
            ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800)
            try:
                page.evaluate(FIRST_SYNC)  # brings the lessons of today to this device
                page.click('.nav-item[data-tab="notes"]')
                page.wait_for_selector("#subjectProgressList .stats-row", timeout=5000)
                page.wait_for_timeout(750)  # allow % count-up to settle

                stats_text = page.locator("#page-notes").inner_text()
                assert "Phủ tài liệu" not in stats_text
                assert "Còn 6 câu nữa là xong hôm nay" in stats_text
                assert "Đã làm 4/10" in stats_text
                assert "Hay sai · 7 ngày qua đúng 75%" in stats_text

                # Segments: 10 segments, 4 filled
                assert page.locator("#progressTodaySegs > i").count() == 10
                assert page.locator("#progressTodaySegs > i.d").count() == 4

                # Rows: colour badge, Đã thuộc x%, days, accuracy, known/total, notes
                first_row = page.locator("#subjectProgressList .stats-row").first.inner_text()
                assert "DSA" in first_row and "Đã thuộc 20%" in first_row and "Thuộc 2/10 câu" in first_row and "1 note" in first_row
                assert "Đang học 3 câu" in first_row
                # Two colours in one bar: the light part (learning) goes on where the dark part (known) ends.
                assert page.locator("#subjectProgressList .stats-row").first.locator(".stats-bar i").evaluate_all(BAR_PARTS) == [
                    ["is-learning", 0.5], ["", 0.2]
                ]
                assert page.locator("#subjectProgressList img").count() == 0

                # Heatmap: 365 cells, today last, dd/mm · n câu title
                heat_info = page.evaluate("""() => {
                    const cells = [...document.querySelectorAll('#activityHeatmap i')];
                    return { count: cells.length, lastTitle: cells.at(-1)?.title || '' };
                }""")
                assert heat_info["count"] == 365
                assert heat_info["lastTitle"] == f"{today.strftime('%d/%m')} · 12 câu"
                heat = page.locator("#activityHeatmap")
                assert (heat.get_attribute("role"), heat.get_attribute("aria-label")) == ("img", "Cả năm qua: học 5 ngày, 28 câu")

                # Radar: s1 has 10 chapters -> 8 weakest (Ch1..Ch8)
                radar_labels = page.locator("#progressRadar text").all_inner_texts()
                assert len(radar_labels) == 8
                assert "Ch9" not in radar_labels and "Ch10" not in radar_labels

                # s2 has 2 chapters -> horizontal bars, no radar
                chip = page.locator(f'#progressChapterChips button[data-subject-id="{s2}"]')
                chip.press("Enter")
                expect(chip).to_be_focused()
                assert page.locator('#progressChapterChips [aria-pressed="true"]').all_inner_texts() == ["C++17"]
                assert page.locator("#progressRadar").count() == 0
                assert page.locator("#progressRadarWrap .stats-chap-bar").count() == 2

                # s3 has 0 chapters -> plain sentence
                page.locator(f'#progressChapterChips button[data-subject-id="{s3}"]').click()
                assert page.locator("#progressRadarWrap .stats-empty").count() == 1

                # >30 questions today -> single progress bar, x=y -> "Xong hôm nay"
                page.evaluate("""() => {
                    state.dailyPlan = {
                        ...state.dailyPlan,
                        sessions: { '999': { total: 35, done: 35, subject: state.activeSubjectId } },
                        reviewed: 2,
                    };
                    renderProgressHero(state.progress, false);
                }""")
                assert page.locator("#progressTodayTitle").inner_text().strip() == "Xong hôm nay"
                assert page.locator("#progressTodaySegs .stats-segs-bar").count() == 1
                assert "ôn lại +2" in page.locator("#progressTodaySub").inner_text()

                # "Học tiếp" asks the mood of the day, then opens the lesson of the active subject
                page.locator("#progressContinueBtn").click()
                page.locator("#moodCardNormal").click()
                expect(page.locator("#studyModal")).to_be_visible(timeout=8000)
                assert page.locator("#toast").is_hidden()  # "AI đang chuẩn bị" is over and would cover the buttons
                page.click("#studyModal .arena-close-btn")
                expect(page.locator("#studyModal")).to_be_hidden()

                # 390px: newest weeks visible in heatmap, chips big enough for a finger
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.locator("#progressChapterChips button").first.bounding_box()["height"] >= 44
                page.wait_for_timeout(150)
                page.evaluate("() => { const h = document.getElementById('activityHeatmap'); h.scrollLeft = h.scrollWidth; }")
                last_visible = page.evaluate("""() => {
                    const h = document.getElementById('activityHeatmap');
                    const hr = h.getBoundingClientRect();
                    const last = h.querySelector('i:last-child').getBoundingClientRect();
                    return last.right <= hr.right + 2 && last.left >= hr.left - 2;
                }""")
                assert last_visible

                assert errors == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_flame_levels_burst_and_pause():
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800)
            try:
                page.click('.nav-item[data-tab="notes"]')
                page.wait_for_selector("#page-notes.active")

                levels = page.evaluate("""() => {
                    const btn = document.getElementById('progressFireBtn');
                    const days = document.getElementById('progressStreakDays');
                    return [0, 1, 3, 7, 14, 30].map((n) => {
                        FocusDeskFlame.update(btn, days, n, { burstOnOpen: false });
                        return {
                            n,
                            f1: btn.style.getPropertyValue('--f1').trim(),
                            off: btn.classList.contains('off'),
                            rings: btn.querySelectorAll('.ring').length,
                        };
                    });
                }""")
                assert levels[0]["off"] is True and levels[0]["f1"] == "#5b6072"
                assert len({lv["f1"] for lv in levels}) == 6
                assert all(not lv["off"] for lv in levels[1:])
                assert levels[1]["rings"] >= 1  # burst on level up

                # Tap triggers burst
                page.locator("#progressFireBtn").click()
                assert page.locator("#progressFireBtn .spit").count() >= 10

                # Pauses when leaving page
                page.click('.nav-item[data-tab="home"]')
                assert page.locator("#progressFireBtn").evaluate("el => el.classList.contains('fire-paused')")

                assert errors == []
            finally:
                ctx.close()

            # Reduced motion: no burst, animations disabled
            ctx_r, page_r, errors_r = _open_page(browser, srv.url, token, 1280, 800, reduced_motion="reduce")
            try:
                page_r.click('.nav-item[data-tab="notes"]')
                page_r.wait_for_selector("#page-notes.active")
                page_r.evaluate("""() => {
                    FocusDeskFlame.update(document.getElementById('progressFireBtn'), document.getElementById('progressStreakDays'), 10, { burstOnOpen: true });
                }""")
                assert page_r.locator("#progressFireBtn .ring").count() == 0
                assert page_r.locator("#progressFireBtn").evaluate("el => el.classList.contains('fire-paused')")
                assert errors_r == []
            finally:
                ctx_r.close()
        finally:
            browser.close()


def test_motion_entrance_once_and_heatmap_under_50ms_at_cpu_4x():
    today = date.today()
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        _seed_progress_db(srv.tmp_dir, today)
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800)
            try:
                # Entrance does not replay on redraw
                replayed = page.evaluate("""() => {
                    let calls = 0;
                    const orig = FocusDeskMotion.enterHome;
                    FocusDeskMotion.enterHome = (...a) => { calls += 1; return orig(...a); };
                    renderHomeGrid();
                    renderHomeGrid();
                    return calls;
                }""")
                assert replayed == 0

                # A year with every day at the brightest levels: each cell flares once, a few weeks a frame, and no cell
                # itself is scaled (that took 130 ms a frame at CPU 4x; scripts/ui2_review.py --measure shows the times).
                def busy_year(route):
                    days = [{"date": f"2026-01-{i % 28 + 1:02}", "count": 15 if i % 2 else 8} for i in range(365)]
                    route.fulfill(json={**route.fetch().json(), "days": days})

                page.route("**/api/game", busy_year)
                page.evaluate("async () => { await refreshAll(); }")
                page.evaluate("""() => {
                    window.__flares = [];
                    const animate = Element.prototype.animate;
                    Element.prototype.animate = function (frames, options) {
                        if (this.parentElement?.id === 'activityHeatmap') window.__flares.push([options.pseudoElement, document.timeline.currentTime]);
                        return animate.call(this, frames, options);
                    };
                }""")
                page.click('.nav-item[data-tab="notes"]')
                page.wait_for_function("() => window.__flares.length >= 365", timeout=8000)
                page.wait_for_timeout(300)
                flares = page.evaluate("window.__flares")
                assert len(flares) == 365 and {pseudo for pseudo, _ in flares} == {"::after"}
                assert len({frame for _, frame in flares}) >= 10

                # Redraw on Progress does not replay entrance
                prog_replays = page.evaluate("""async () => {
                    let calls = 0;
                    const orig = FocusDeskMotion.enterProgress;
                    FocusDeskMotion.enterProgress = (...a) => { calls += 1; return orig(...a); };
                    await showProgress({ ...state.progress, accuracy_7d: 12 }, FocusDeskSession.snapshot());
                    return calls;
                }""")
                assert prog_replays == 0
                assert errors == []
            finally:
                ctx.close()
        finally:
            browser.close()


@pytest.mark.parametrize("tab, shown", [("notes", "#subjectProgressList .stats-row"), ("home", "#subjectGrid .subject-tile")])
def test_the_reply_of_the_server_does_not_cut_the_entrance_off(tab, shown):
    """The page opens with what the device holds; the same numbers from the server must not draw it again."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        _seed_progress_db(srv.tmp_dir, date.today())
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800)
            try:
                page.evaluate("async () => { await switchTab('notes'); await switchTab('profile'); }")
                got = page.evaluate("""async ([tab, shown]) => {
                    document.getAnimations().forEach((a) => a.cancel()); // of the first visit
                    const opened = switchTab(tab);
                    let first = document.querySelector(shown);
                    for (let n = 0; n < 50 && !first.getAnimations().length; n++) {
                        await new Promise((r) => setTimeout(r, 2));
                        first = document.querySelector(shown);
                    }
                    const started = first.getAnimations().length;
                    await opened;
                    return { started, kept: first.isConnected };
                }""", [tab, shown])
                assert got == {"started": 1, "kept": True}
                # New numbers are drawn, without a second entrance.
                assert page.evaluate("""async ([tab, shown]) => {
                    document.getAnimations().forEach((a) => a.cancel());
                    state.subjects[0].name = 'Tên mới';
                    if (tab === 'home') renderHomeGrid();
                    else await showProgress({ ...state.progress, subjects: state.progress.subjects.map((s, i) => (i ? s : { ...s, name: 'Tên mới' })) }, FocusDeskSession.snapshot());
                    const first = document.querySelector(shown);
                    return [first.innerText.includes('Tên mới'), first.getAnimations().length];
                }""", [tab, shown]) == [True, 0]
                assert errors == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_home_colors_widths_add_dialog_and_reviewed_pill():
    today = date.today()
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        s1, _, _ = _seed_progress_db(srv.tmp_dir, today)
        browser = p.chromium.launch(headless=True)
        try:
            # Widths 390, 1280, 1920: centred & grows with window
            widths = {}
            for w in (390, 1280, 1920):
                ctx, page, errors = _open_page(browser, srv.url, token, w, 900)
                try:
                    widths[w] = page.evaluate("""() => {
                        const m = document.querySelector('.main-container').getBoundingClientRect();
                        return { width: m.width, left: m.left, right: m.right, overflow: document.documentElement.scrollWidth > window.innerWidth };
                    }""")
                    assert not widths[w]["overflow"], f"Overflow at {w}px"
                    assert errors == []
                finally:
                    ctx.close()
            assert widths[1920]["width"] > widths[1280]["width"] > widths[390]["width"]

            # Colors across Home, Path, Notes, Add-subject modal, and "ôn lại +n"
            ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800)
            try:
                page.click(".kho-add-btn")
                page.wait_for_selector("#addSubjectModal:not(.hidden)")
                picker = page.evaluate("""() => {
                    const opts = [...document.querySelectorAll('#colorPicker .color-opt')];
                    const active = opts.find(b => b.classList.contains('active'));
                    return {
                        values: opts.map(b => b.dataset.val),
                        activeVal: active ? active.dataset.val : null,
                        expectedNext: FocusDeskSubjectColor.next(state.subjects),
                        palette: FocusDeskSubjectColor.PALETTE.map(p => p[0]),
                    };
                }""")
                assert picker["values"] == picker["palette"]
                assert picker["activeVal"] == picker["expectedNext"]
                page.click("#addSubjectModal button[aria-label='Đóng']")

                # Reviewed +n shows alongside x/y on top pill and Home
                page.evaluate("""() => {
                    state.dailyPlan = { ...state.dailyPlan, reviewed: 3 };
                    renderDailyProgress();
                }""")
                assert "ôn lại +3" in page.locator("#topProgressBtn").inner_text()
                assert "ôn lại +3" in page.locator(".streak-today-line").inner_text()

                # The rail of a subject has the two colours of its tile on Home
                tiles = page.evaluate("""() => state.subjects.map((s, i) => {
                    const tile = document.querySelectorAll('#subjectGrid .subject-tile')[i];
                    return [s.id, tile.style.getPropertyValue('--c1'), tile.style.getPropertyValue('--c2')];
                })""")
                assert len({(c1, c2) for _, c1, c2 in tiles}) == len(tiles) > 1
                page.click('.nav-item[data-tab="path"]')
                for sid, c1, c2 in tiles:
                    page.evaluate("(id) => selectPathSubject(id)", sid)
                    expect(page.locator("#railMap")).to_be_visible()
                    page.wait_for_function("(id) => document.querySelector('#pathSubjectPills .subj-pill.active')?.getAttribute('onclick') === `selectPathSubject(${id})`", arg=sid)
                    shown = page.evaluate("""() => {
                        const style = getComputedStyle(document.getElementById('railWrap'));
                        return ['--rail-c1', '--rail-c2'].map((name) => style.getPropertyValue(name).trim());
                    }""")
                    assert shown == [c1, c2]
                expected_c1 = page.evaluate(f"() => FocusDeskSubjectColor.assign(state.subjects)[{s1}][0]")

                # Notes chips and sheet match subject colour
                page.click('.nav-item[data-tab="notes"]')
                page.wait_for_selector("#notesList .gc-o:not(.gc-moi)")
                chip_s1 = page.locator(f"#gcLoc button[data-subject-id='{s1}']")
                chip_s1.click()
                page.wait_for_timeout(150)
                assert chip_s1.get_attribute("aria-pressed") == "true"
                chip_c1 = chip_s1.evaluate("el => el.style.getPropertyValue('--c1').trim()")
                sheet_c1 = page.evaluate("() => document.querySelector('#notesList .gc-o:not(.gc-moi)').style.getPropertyValue('--c1').trim()")
                assert chip_c1 == expected_c1 and sheet_c1 == expected_c1

                assert errors == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_both_pages_round_the_known_percent_the_same_way():
    root = Path(__file__).resolve().parents[2]
    pairs = [(known, total) for total in range(1, 201) for known in range(total + 1)] + [(0, 0), (5, 4)]
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.add_script_tag(path=str(root / "frontend/js/logic/known-percent.js"))
        shown = page.evaluate("pairs => pairs.map(([known, total]) => FocusDeskKnown.percent(known, total))", pairs)
        browser.close()
    assert shown[-2:] == [0, 100]
    assert shown[:-2] == [(200 * known + total) // (2 * total) for known, total in pairs[:-2]]


def test_progress_page_is_drawn_again_after_a_lesson_and_radar_shows_zero_as_zero():
    today = date.today()
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        s1, _, _ = _seed_progress_db(srv.tmp_dir, today)
        browser = p.chromium.launch(headless=True)
        ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800)
        try:
            page.click('.nav-item[data-tab="notes"]')
            expect(page.locator("#progressOftenWrong .stats-wrong").first).to_contain_text("3 lần")
            page.locator(f'#progressChapterChips button[data-subject-id="{s1}"]').click()
            points = page.locator("#progressRadar polygon").last.get_attribute("points").split()
            assert points.count("0.0,0.0") + points.count("-0.0,0.0") + points.count("0.0,-0.0") + points.count("-0.0,-0.0") == len(points), points

            # One chapter being learnt and nothing else: an area without a width, which only its outline shows.
            with sqlite3.connect(Path(srv.tmp_dir) / "moodlearn.db") as conn:
                conn.execute("UPDATE questions SET repetitions = (question = 'Câu yếu 1?') WHERE subject_id = ?", (s1,))
            page.reload(wait_until="networkidle")
            page.evaluate("closeModal('moodModal')")
            page.click('.nav-item[data-tab="notes"]')
            page.locator(f'#progressChapterChips button[data-subject-id="{s1}"]').click()
            light = page.locator("#progressRadar polygon.is-learning")
            assert sum(float(p.split(",")[1]) < -80 for p in light.get_attribute("points").split()) == 1
            outline = light.evaluate("(el) => { const c = getComputedStyle(el); return [c.stroke, parseFloat(c.strokeWidth), parseFloat(c.strokeOpacity)]; }")
            assert outline[0] != "none" and outline[1] >= 2 and outline[2] >= 0.4, outline

            # A lesson opened from this page: the numbers of the server change, then the lesson is closed.
            page.evaluate("async (id) => openPracticeArena(await api(`/api/subjects/${id}/flashcards`), id, true, 'quiz')", s1)
            with sqlite3.connect(Path(srv.tmp_dir) / "moodlearn.db") as conn:
                conn.execute("UPDATE questions SET wrong_count = 9 WHERE question = 'Câu yếu 1?'")
            page.evaluate("() => closeStudyArena()")
            expect(page.locator("#progressOftenWrong .stats-wrong").first).to_contain_text("9 lần")
            assert errors == []
        finally:
            ctx.close()
            browser.close()


# What each part of the page says, without the parts that only move.
PAGE_SAYS = """() => Object.fromEntries(
    ['progressTodayTitle', 'progressStreakDays', 'progressAccuracy7d', 'subjectProgressList', 'progressRadarWrap', 'progressDue7d', 'progressOftenWrong', 'activityHeatmap'].map((id) => {
        const el = document.getElementById(id);
        const cells = [...el.querySelectorAll('[aria-label], [title], [data-level], polygon')]
            .map((c) => [c.getAttribute('aria-label'), c.getAttribute('title'), c.dataset.level, c.getAttribute('points')].join('|'));
        return [id, el.innerText + cells.join(';')];
    }))"""


@pytest.mark.parametrize("steps_done", [0, 1])
def test_two_refreshes_with_the_same_numbers_leave_nothing_old_on_the_page(steps_done):
    """The later refresh takes over while the earlier one is still drawing the same numbers."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        _seed_progress_db(srv.tmp_dir, date.today())
        browser = p.chromium.launch(headless=True)
        ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800, reduced_motion="reduce")
        try:
            page.evaluate("async () => { await switchTab('notes'); }")
            before = page.evaluate(PAGE_SAYS)
            page.evaluate("""async (stepsDone) => {
                const data = structuredClone(state.progress);
                data.subjects[0].name = 'Tên mới';
                data.often_wrong[0].wrong_count = 9;
                state.game = { ...state.game, days: state.game.days.map((d) => ({ ...d, count: (d.count || 0) + 40 })) };
                let steps = 0, taken = false;
                const commit = FocusDeskSession.commitIfCurrent;
                FocusDeskSession.commitIfCurrent = function (snap, change) {
                    const done = commit.call(this, snap, change);
                    if (snap.first && done) steps++;
                    return done;
                };
                const first = showProgress(data, Object.assign(FocusDeskSession.snapshot(() => !taken), { first: true }));
                while (steps < stepsDone) await new Promise((r) => setTimeout(r));
                taken = true;
                await Promise.all([first, showProgress(data, FocusDeskSession.snapshot())]);
                FocusDeskSession.commitIfCurrent = commit;
            }""", steps_done)
            after = page.evaluate(PAGE_SAYS)
            assert "Tên mới" in after["subjectProgressList"]
            assert "9 lần" in after["progressOftenWrong"]
            assert after["activityHeatmap"] != before["activityHeatmap"]
            assert errors == []
        finally:
            ctx.close()
            browser.close()


@pytest.mark.parametrize("offline", [False, True])
def test_an_answer_and_closing_at_once_changes_every_part_of_the_page(offline):
    """Sync and close refresh at the same time; the page must end as a page opened anew."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        s1, _, _ = _seed_progress_db(srv.tmp_dir, date.today())
        browser = p.chromium.launch(headless=True)
        ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800, reduced_motion="reduce")
        try:
            page.click('.nav-item[data-tab="notes"]')
            expect(page.locator("#progressOftenWrong .stats-wrong").first).to_contain_text("3 lần")
            before = page.evaluate(PAGE_SAYS)
            page.evaluate("async (id) => openPracticeArena(await api(`/api/subjects/${id}/flashcards`), id, false, 'quiz')", s1)
            page.locator("#quizOptions [data-idx='1']").click()
            page.locator("#quizConfidenceSeg button").last.click()
            expect(page.locator("#quizFeedback .feedback-box")).to_be_visible()
            page.evaluate("() => closeStudyArena()")
            page.wait_for_function("async () => (await FocusDeckDB.getPendingSyncEvents('user-0')).length === 0")
            if offline:
                ctx.set_offline(True)
                page.evaluate("() => refreshAll()")
            page.wait_for_timeout(600)
            after = page.evaluate(PAGE_SAYS)
            assert after["activityHeatmap"] != before["activityHeatmap"]
            page.evaluate("async () => { await switchTab('home'); await switchTab('notes'); }")
            page.wait_for_timeout(300)
            assert page.evaluate(PAGE_SAYS) == after
            if not offline:
                assert errors == []
        finally:
            ctx.close()
            browser.close()
