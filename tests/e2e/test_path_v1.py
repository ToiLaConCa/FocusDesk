"""E2E tests for learning rail: 3-column desktop / 390 phone layout, autoscroll, motion lifecycle, escaping, 0/1/40 days."""
from playwright.sync_api import expect, sync_playwright
from test_study_session import (
    SAMPLE_DOC_A,
    IsolatedServer,
    _seed_user_and_subjects,
)


def _seed_many_days(page, subj_id, study_days, active_last=True):
    """Render `study_days` study days via renderLearningPath."""
    num_sessions = max(1, study_days + (1 if active_last else 0))
    chapter_num = (study_days // 15) + 1
    days_left = max(0, chapter_num * 15 - (study_days + 1))
    page.evaluate(
        """([id, studyDays, activeLast, numSessions, chapterNum, daysLeft]) => renderLearningPath({
            subject: state.subjects.find((s) => s.id === id),
            chunk_count: 3,
            total_questions: Math.max(2, numSessions * 2),
            due_review_count: 1,
            answers: studyDays * 5,
            correct: studyDays * 4,
            latest_day: numSessions - 1,
            days: Array.from({ length: studyDays }, (_, k) => ({
                date: `2025-01-${String((k % 28) + 1).padStart(2, '0')}`,
                answers: 5,
                correct: 4,
                stars: (k % 3) + 1,
                lesson_day: k,
            })),
            sessions: Array.from({ length: numSessions }, (_, day) => ({
                id: day + 1,
                day_number: day,
                status: activeLast && day === numSessions - 1 ? 'active' : 'completed',
                total_questions: 2,
                completed_questions: activeLast && day === numSessions - 1 ? 1 : 2,
                correct_count: 1,
            })),
        }, { number: chapterNum, days_left: daysLeft, kind: chapterNum % 2 === 0 ? 'main' : 'minor', rules: { days_per_boss: 15 } })""",
        [subj_id, study_days, active_last, num_sessions, chapter_num, days_left],
    )


def _assert_labels_off_rail(page):
    """Verify no stage label box touches a stage button or the middle of the rail."""
    overlaps = page.evaluate("""() => {
        const nodes = [...document.querySelectorAll('#railMap .rail-node')].map((n) => n.getBoundingClientRect());
        const issues = [];
        const line = document.querySelector('#railMap path[stroke-width="50"]');  // the rail; the first path is grass
        const toScreen = line.getScreenCTM();
        const pts = Array.from({ length: 601 }, (_, i) => line.getPointAtLength((line.getTotalLength() * i) / 600).matrixTransform(toScreen));
        document.querySelectorAll('#railMap .rail-lab').forEach((el) => {
            const r = el.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) return;
            if (pts.some((pt) => pt.x > r.left && pt.x < r.right && pt.y > r.top && pt.y < r.bottom)) issues.push(`${el.textContent.trim()} is on the rail`);
            for (const nr of nodes) {
                const ix = Math.max(0, Math.min(r.right, nr.right) - Math.max(r.left, nr.left));
                const iy = Math.max(0, Math.min(r.bottom, nr.bottom) - Math.max(r.top, nr.top));
                if (ix > 4 && iy > 4) {
                    issues.push(`${el.textContent.trim()} overlaps node`);
                    break;
                }
            }
        });
        return issues;
    }""")
    assert overlaps == [], f"Labels overlap: {overlaps}"


def _assert_active_visible_above_dock(page):
    res = page.evaluate("""() => {
        const node = document.querySelector('#nextDayBtn') || document.querySelector('#railMap .rail-node.now');
        const mid = document.getElementById('railMid');
        const dock = document.querySelector('.bottom-nav');
        if (!node || !mid) return { ok: false, reason: 'missing active node or railMid' };
        const nr = node.getBoundingClientRect();
        const mr = mid.getBoundingClientRect();
        const dr = dock ? dock.getBoundingClientRect() : { top: window.innerHeight };
        return {
            ok: nr.top >= mr.top - 2 && nr.bottom <= mr.bottom + 2 && nr.bottom <= dr.top + 2,
            nodeTop: nr.top,
            nodeBottom: nr.bottom,
            midTop: mr.top,
            midBottom: mr.bottom,
            dockTop: dr.top,
        };
    }""")
    assert res["ok"], f"Active node not cleanly visible inside rail box above dock: {res}"


def test_1280_three_columns_and_390_stacked_and_actions():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _seeded = _seed_user_and_subjects(
            srv.url, [("Giải tích", SAMPLE_DOC_A, 3), ("Vật lý", SAMPLE_DOC_A, 2)]
        )
        browser = p.chromium.launch(headless=True)
        ctx_desk = browser.new_context(viewport={"width": 1280, "height": 720})
        try:
            page = ctx_desk.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"{srv.url}/api/health")
            page.evaluate(
                f"""() => {{
                    localStorage.setItem('auth_token', '{token}');
                    localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                }}"""
            )
            page.goto(srv.url, wait_until="networkidle")
            page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
            page.wait_for_function("() => state.subjects.length === 2")
            game = {"exp": 145, "level": 2, "exp_into_level": 45, "exp_for_next": 200, "streak": 7, "longest_streak": 7, "at_risk": False}
            page.route("**/api/game", lambda route: route.fulfill(json=game))  # the server says the same when the tab asks again
            page.evaluate("(game) => { state.game = game; }", game)
            page.locator('.nav-item[data-tab="path"]').click()
            expect(page.locator("#page-path #railMap")).to_be_visible()
            expect(page.locator("#pathStreakCount")).to_have_text("7")  # it counts up when the tab opens
            page.wait_for_timeout(300)

            expect(page.locator("#railCountNum")).to_have_text("14")  # the number counts up first
            layout = page.evaluate("""() => {
                const left = document.querySelector('#pathLeftCol').getBoundingClientRect();
                const center = document.querySelector('#railMidWrap').getBoundingClientRect();
                const right = document.querySelector('#pathRightCol').getBoundingClientRect();
                const pill = document.querySelector('#railSubjBox');
                const expBar = document.querySelector('#pathExpProgressBar');
                return {
                    left, center, right,
                    pillText: pill ? pill.innerText.trim() : '',
                    pillHasSvg: !!document.querySelector('#pathActiveSubjectIcon svg'),
                    expText: document.querySelector('#pathExpText')?.innerText.trim() || '',
                    levelNum: document.querySelector('#pathLevelNum')?.innerText.trim() || '',
                    expBarVisible: !!expBar && expBar.getBoundingClientRect().height > 0,
                    donutText: document.querySelector('#railDonutCount')?.innerText.trim() || '',
                    countNum: document.querySelector('#railCountNum')?.innerText.trim() || '',
                    countKind: document.querySelector('#railCountKind')?.innerText.trim() || '',
                    streakCount: document.querySelector('#pathStreakCount')?.innerText.trim() || '',
                    overflowX: document.documentElement.scrollWidth > window.innerWidth,
                };
            }""")
            assert layout["left"]["right"] <= layout["center"]["left"] + 4, f"Left col not left of center: {layout}"
            assert layout["center"]["right"] <= layout["right"]["left"] + 4, f"Center col not left of right: {layout}"
            assert layout["pillHasSvg"] and "Giải tích" in layout["pillText"]
            assert layout["levelNum"] == "2" and "45 / 200 XP" in layout["expText"] and layout["expBarVisible"]
            assert layout["donutText"] == "Chưa có câu nào"
            assert layout["countNum"] == "14" and "tới boss phụ" in layout["countKind"].lower()
            assert layout["streakCount"] == "7"
            assert not layout["overflowX"]
            _assert_active_visible_above_dock(page)
            _assert_labels_off_rail(page)
            assert errors == []
        finally:
            ctx_desk.close()

        ctx_mob = browser.new_context(viewport={"width": 390, "height": 844})
        try:
            page = ctx_mob.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"{srv.url}/api/health")
            page.evaluate(
                f"""() => {{
                    localStorage.setItem('auth_token', '{token}');
                    localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                }}"""
            )
            page.goto(srv.url, wait_until="networkidle")
            page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
            page.wait_for_function("() => state.subjects.length === 2")
            page.locator('.nav-item[data-tab="path"]').click()
            expect(page.locator("#page-path #railMap")).to_be_visible()
            page.wait_for_timeout(300)

            mob = page.evaluate("""() => {
                const subj = document.querySelector('#railSubjBox').getBoundingClientRect();
                const exp = document.querySelector('#railExpBox').getBoundingClientRect();
                const mid = document.querySelector('#railMidWrap').getBoundingClientRect();
                const donut = document.querySelector('#railDonutBox').getBoundingClientRect();
                const count = document.querySelector('#railCountBox').getBoundingClientRect();
                const streak = document.querySelector('#railStreakBox').getBoundingClientRect();
                const targets = ['#railDocsBtn', '#practiceStartBtn', '#nextDayBtn', '#railBossBtn'].map((sel) => {
                    const b = document.querySelector(sel);
                    const r = b ? b.getBoundingClientRect() : { width: 0, height: 0 };
                    return { sel, w: r.width, h: r.height };
                });
                return {
                    subj, exp, mid, donut, count, streak, targets,
                    overflowX: document.documentElement.scrollWidth > window.innerWidth,
                };
            }""")
            assert not mob["overflowX"], "390px must have zero horizontal overflow"
            assert mob["subj"]["bottom"] <= mob["mid"]["top"] + 4 and mob["exp"]["bottom"] <= mob["mid"]["top"] + 4
            assert mob["mid"]["bottom"] <= mob["donut"]["top"] + 4
            assert mob["donut"]["right"] <= mob["count"]["left"] + 4 and mob["count"]["right"] <= mob["streak"]["left"] + 4
            small = [t for t in mob["targets"] if t["w"] < 44 or t["h"] < 44]
            assert small == [], f"Touch targets < 44px: {small}"
            _assert_active_visible_above_dock(page)

            page.locator(".subj-pill", has_text="Vật lý").click()
            expect(page.locator("#pathActiveSubjectName")).to_contain_text("Vật lý")
            page.locator("#railDocsBtn").click()
            expect(page.locator("#subjectDetailModal")).to_be_visible()
            page.evaluate("closeModal('subjectDetailModal')")
            page.locator("#practiceStartBtn").click()
            page.locator("#railPop .rail-pop-flash").click()
            expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
            page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
            expect(page.locator("#studyModal")).to_be_hidden()
            page.locator("#nextDayBtn").click()
            page.locator("#railPop .rail-pop-quiz").click()
            expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
            page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
            assert errors == []
        finally:
            ctx_mob.close()
            browser.close()


def test_autoscroll_once_and_no_jump_if_learner_scrolled():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(
            srv.url, [("Môn Dài", SAMPLE_DOC_A, 3), ("Môn Khác", SAMPLE_DOC_A, 2)]
        )
        subj1, subj2 = seeded[0]["id"], seeded[1]["id"]
        browser = p.chromium.launch(headless=True)
        for width, height in ((1280, 720), (390, 844)):
            ctx = browser.new_context(viewport={"width": width, "height": height})
            try:
                page = ctx.new_page()
                page.goto(f"{srv.url}/api/health")
                page.evaluate(
                    f"""() => {{
                        localStorage.setItem('auth_token', '{token}');
                        localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                    }}"""
                )
                page.goto(srv.url, wait_until="networkidle")
                page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
                page.wait_for_function("() => state.subjects.length === 2")

                page.evaluate(
                    """(s1) => {
                        const real = window.api;
                        window.api = async (path, ...rest) => {
                            const res = await real(path, ...rest);
                            if (String(path).endsWith(`/subjects/${s1}/path`)) {
                                const days = Array.from({ length: 11 }, (_, k) => ({
                                    date: `2025-01-${String(k + 1).padStart(2, '0')}`,
                                    answers: 5, correct: 4, stars: 3, lesson_day: k,
                                }));
                                return { ...res, chunk_count: 3, total_questions: 20, answers: 55, correct: 44, days };
                            }
                            return res;
                        };
                    }""",
                    subj1,
                )
                page.evaluate(f"state.activeSubjectId = {subj1};")
                page.locator('.nav-item[data-tab="path"]').click()
                expect(page.locator("#page-path #railMap")).to_be_visible()
                page.wait_for_timeout(100)
                _assert_active_visible_above_dock(page)

                # User scrolls #railMid to top; redraw on same subject must NOT jump
                page.evaluate("() => { const m = document.getElementById('railMid'); m.scrollTop = 0; }")
                page.evaluate("() => loadPathPage({ preserveHint: true })")
                page.wait_for_timeout(250)
                assert page.evaluate("() => document.getElementById('railMid').scrollTop") < 5, "Redraw jumped user scroll!"

                # Switching subject scrolls once to that subject's active node
                page.locator(".subj-pill", has_text="Môn Khác").click()
                expect(page.locator("#pathActiveSubjectName")).to_contain_text("Môn Khác")
                page.wait_for_timeout(100)
                _assert_active_visible_above_dock(page)

                # If user scrolls #railMid while loadPathPage is awaiting, late reply does NOT jump
                page.evaluate(
                    """(s1) => {
                        const real = window.api;
                        window.__pathGate = new Promise((r) => { window.__releasePath = r; });
                        window.api = async (path, ...rest) => {
                            const res = await real(path, ...rest);
                            if (String(path).endsWith(`/subjects/${s1}/path`)) {
                                await window.__pathGate;
                            }
                            return res;
                        };
                    }""",
                    subj1,
                )
                page.locator(".subj-pill", has_text="Môn Dài").click()
                page.evaluate("() => { document.getElementById('railMid').scrollTop = 120; }")
                page.wait_for_timeout(150)
                page.evaluate("() => window.__releasePath && window.__releasePath()")
                page.wait_for_timeout(250)
                assert abs(page.evaluate("() => document.getElementById('railMid').scrollTop") - 120) < 5, "Late load jumped after user scrolled!"
            finally:
                ctx.close()
        browser.close()


def test_double_ring_icons_labels_and_motion_lifecycle():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(srv.url, [("Toán", SAMPLE_DOC_A, 3)])
        subj_id = seeded[0]["id"]
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        try:
            page = ctx.new_page()
            page.goto(f"{srv.url}/api/health")
            page.evaluate(
                f"""() => {{
                    localStorage.setItem('auth_token', '{token}');
                    localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                }}"""
            )
            page.goto(srv.url, wait_until="networkidle")
            page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
            page.wait_for_function("() => state.subjects.length === 1")

            page.evaluate("""() => {
                window.__obsCreated = 0;
                window.__obsDisconnected = 0;
                const RealIO = window.IntersectionObserver;
                window.IntersectionObserver = function(...args) {
                    window.__obsCreated += 1;
                    const inst = new RealIO(...args);
                    const realDisc = inst.disconnect.bind(inst);
                    inst.disconnect = () => { window.__obsDisconnected += 1; return realDisc(); };
                    return inst;
                };
                window.__visAdded = 0;
                window.__visRemoved = 0;
                const realAdd = document.addEventListener.bind(document);
                const realRem = document.removeEventListener.bind(document);
                document.addEventListener = (t, ...rest) => { if (t === 'visibilitychange') window.__visAdded += 1; return realAdd(t, ...rest); };
                document.removeEventListener = (t, ...rest) => { if (t === 'visibilitychange') window.__visRemoved += 1; return realRem(t, ...rest); };
            }""")

            page.locator('.nav-item[data-tab="path"]').click()
            expect(page.locator("#page-path #railMap")).to_be_visible()
            page.wait_for_timeout(300)

            _seed_many_days(page, subj_id, 2, active_last=True)

            states = page.evaluate("""() => {
                const doneBtn = document.querySelector('#railMap .rail-node.done');
                const activeBtn = document.querySelector('#railMap .rail-node.now');
                const lockedBtn = document.querySelector('#railMap .rail-node.lock');
                const ringStyle = window.getComputedStyle(activeBtn, '::before');
                const flameStyle = window.getComputedStyle(document.querySelector('#railCart .rail-flame-o'));
                const infAnims = document.getAnimations().filter((a) => a.effect?.target?.closest('#page-path') && a.effect.getTiming().iterations === Infinity);
                const kfProps = new Set();
                infAnims.forEach((a) => {
                    (a.effect.getKeyframes() || []).forEach((kf) => {
                        Object.keys(kf).filter((k) => !['offset', 'computedOffset', 'easing', 'composite'].includes(k)).forEach((k) => kfProps.add(k));
                    });
                });
                return {
                    names: [doneBtn, activeBtn, lockedBtn].map((b) => b.getAttribute('aria-label')),
                    hasDoneSvg: !!doneBtn.querySelector('svg'),
                    hasLockSvg: !!lockedBtn.querySelector('svg'),
                    nowText: activeBtn.innerText.trim(),
                    ringAnim: ringStyle.animationName,
                    ringPlay: ringStyle.animationPlayState,
                    flamePlay: flameStyle.animationPlayState,
                    infCount: infAnims.length,
                    kfProps: [...kfProps].sort(),
                };
            }""")
            assert states["names"] == ["Ngày 1, đã xong, 1 sao", "Ngày 3, hôm nay", "Ngày 4, chưa mở"]
            assert states["hasDoneSvg"] and states["hasLockSvg"] and states["nowText"] == "3"
            assert states["ringAnim"] != "none" and states["infCount"] <= 2
            assert states["ringPlay"] == "running" and states["flamePlay"] == "running"
            assert set(states["kfProps"]).issubset({"transform", "opacity"})

            # 1. Pause when active node scrolled off screen inside #railMid
            page.evaluate("() => { document.getElementById('railMid').scrollTop = 0; }")
            page.wait_for_timeout(150)
            offscreen_play = page.evaluate("""() => [
                window.getComputedStyle(document.querySelector('#railMap .rail-node.now'), '::before').animationPlayState,
                window.getComputedStyle(document.querySelector('#railCart .rail-flame-o')).animationPlayState,
            ]""")
            assert offscreen_play == ["paused", "paused"], f"Must pause when off screen: {offscreen_play}"

            # Scroll back into view -> running
            page.evaluate("() => document.querySelector('#nextDayBtn').scrollIntoView({ block: 'center' })")
            page.wait_for_timeout(150)
            inview_play = page.evaluate("""() => [
                window.getComputedStyle(document.querySelector('#railMap .rail-node.now'), '::before').animationPlayState,
                window.getComputedStyle(document.querySelector('#railCart .rail-flame-o')).animationPlayState,
            ]""")
            assert inview_play == ["running", "running"], f"Must resume when in view: {inview_play}"

            # 2. Pause when tab hidden
            page.evaluate("""() => {
                Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
                document.dispatchEvent(new Event('visibilitychange'));
            }""")
            hidden_play = page.evaluate("""() => [
                window.getComputedStyle(document.querySelector('#railMap .rail-node.now'), '::before').animationPlayState,
                window.getComputedStyle(document.querySelector('#railCart .rail-flame-o')).animationPlayState,
            ]""")
            assert hidden_play == ["paused", "paused"]
            page.evaluate("""() => {
                Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
                document.dispatchEvent(new Event('visibilitychange'));
            }""")

            # 3. Pause when page is not open, and nothing goes on watching it
            page.locator('.nav-item[data-tab="home"]').click()
            page.wait_for_timeout(150)
            assert page.evaluate("() => [__obsCreated - __obsDisconnected, __visAdded - __visRemoved]") == [0, 0]
            closed_play = page.evaluate("""() => [
                window.getComputedStyle(document.querySelector('#railMap .rail-node.now'), '::before').animationPlayState,
                window.getComputedStyle(document.querySelector('#railCart .rail-flame-o')).animationPlayState,
            ]""")
            assert closed_play == ["paused", "paused"]

            # 4. Redraw cleanup: no leaked observers or visibilitychange listeners
            page.locator('.nav-item[data-tab="path"]').click()
            expect(page.locator("#page-path #railMap")).to_be_visible()
            page.wait_for_timeout(300)
            for _ in range(4):
                _seed_many_days(page, subj_id, 3, active_last=True)
            leaks = page.evaluate("() => ({ obsActive: window.__obsCreated - window.__obsDisconnected, visActive: window.__visAdded - window.__visRemoved })")
            assert leaks["obsActive"] == 1, f"Leaked IntersectionObservers: {leaks}"
            assert leaks["visActive"] == 1, f"Leaked visibilitychange listeners: {leaks}"

            # 5. prefers-reduced-motion: neither loop runs
            page.emulate_media(reduced_motion="reduce")
            _seed_many_days(page, subj_id, 3, active_last=True)
            reduced = page.evaluate("""() => [
                window.getComputedStyle(document.querySelector('#railMap .rail-node.now'), '::before').animationName,
                window.getComputedStyle(document.querySelector('#railCart .rail-flame-o')).animationName,
            ]""")
            assert reduced == ["none", "none"], f"Animations must not run under reduced motion: {reduced}"
        finally:
            ctx.close()
            browser.close()


def test_xss_escaping_long_80char_names_and_0_1_40_days():
    long_80 = "MônHọcSiêuDàiKhôngKhoảngTrắng_" + "A" * 50
    assert len(long_80) == 80
    xss_name = """<img src=x onerror="window.__xss=1">'&"Test"""

    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(
            srv.url, [(xss_name, SAMPLE_DOC_A, 1), (long_80, SAMPLE_DOC_A, 1)]
        )
        xss_id, long_id = seeded[0]["id"], seeded[1]["id"]
        browser = p.chromium.launch(headless=True)

        for width, height in ((1280, 720), (390, 844)):
            ctx = browser.new_context(viewport={"width": width, "height": height})
            try:
                page = ctx.new_page()
                page.goto(f"{srv.url}/api/health")
                page.evaluate(
                    f"""() => {{
                        localStorage.setItem('auth_token', '{token}');
                        localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                    }}"""
                )
                page.goto(srv.url, wait_until="networkidle")
                page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
                page.wait_for_function("() => state.subjects.length === 2")

                page.evaluate(f"state.activeSubjectId = {xss_id};")
                page.locator('.nav-item[data-tab="path"]').click()
                expect(page.locator("#page-path #railMap")).to_be_visible()
                assert page.evaluate("() => window.__xss === undefined")
                assert xss_name in page.locator("#pathActiveSubjectName").inner_text()

                page.locator(".subj-pill", has_text=long_80[:20]).click()
                expect(page.locator("#pathActiveSubjectName")).to_contain_text(long_80)
                assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth"), f"Overflow on {width}"

                _seed_many_days(page, long_id, 0, active_last=False)
                assert page.locator("#railMap .rail-node").count() == 14
                assert page.locator("#railMap .rail-node.done").count() == 0

                _seed_many_days(page, long_id, 1, active_last=False)
                assert page.locator("#railMap .rail-node.done").count() == 1

                _seed_many_days(page, long_id, 39, active_last=True)
                expect(page.locator("#railTag")).to_have_text("Chương 3 · ngày 31–45")
                assert page.locator("#railMap .rail-node.done").count() == 9
            finally:
                ctx.close()
        browser.close()
