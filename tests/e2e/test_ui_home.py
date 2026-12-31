"""E2E tests for ui-a4-home (mobile 390px and desktop 1280px home screen per mockup)."""
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from conftest import answer_quiz, glossary
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer as _IsolatedServer
from tests.e2e.isolated_server import settle

ROOT_DIR = Path(__file__).resolve().parents[2]


def _get_or_create_auth_token(server_url: str, ssl_context=None) -> str:
    payload = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "UiHomeDevice",
    }).encode("utf-8")
    for path in ("/api/auth/setup", "/api/auth/login"):
        req = urllib.request.Request(
            f"{server_url}{path}",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, context=ssl_context) as resp:
                return json.loads(resp.read().decode())["token"]
        except (urllib.error.HTTPError, urllib.error.URLError):
            continue
    raise RuntimeError("Could not authenticate user-0 for UI home test")


def _open_authed_page(browser, server_url: str, token: str, width: int, height: int):
    ctx = browser.new_context(viewport={"width": width, "height": height}, ignore_https_errors=server_url.startswith("https:"))
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{server_url}/api/health")
    page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{token}');
        localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
        localStorage.setItem('today_mood', 'normal');
    }}""")
    with settle(page):
        page.goto(server_url, wait_until="load")
    page.wait_for_timeout(150)
    page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
    return ctx, page, errors


def _seed_subjects(page, items):
    page.evaluate("""async (items) => {
        const existing = await api('/api/subjects');
        for (const s of existing) {
            await api('/api/subjects/' + s.id, { method: 'DELETE' });
        }
        for (const item of items) {
            await api('/api/subjects', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(item)
            });
        }
        await refreshAll();
    }""", items)
    page.wait_for_load_state("networkidle")  # a late subject reload would undo state injected by the tests
    page.wait_for_timeout(300)


def test_home_mobile_390_matches_mockup(live_server):
    token = _get_or_create_auth_token(live_server)
    subjects_seed = [
        {"name": "DSA", "description": "Cây nhị phân và đồ thị", "icon": "🧠", "color": "#FF9F43"},
        {"name": "C++17", "description": "Con trỏ và OOP hiện đại", "icon": "💻", "color": "#10B981"},
        {"name": "Luật ĐC", "description": "Hiến pháp và dân sự", "icon": "📘", "color": "#FF9F43"},
        {
            "name": "KienTrucMayTinhVaLapTrinhHeThongSieuDaiKhongKhoangTrang12345 <img src=x onerror=alert(1)>",
            "description": "Mô tả <script>alert(1)</script> rất dài để kiểm tra cắt dòng",
            "icon": "🇯🇵",
            "color": "#10B981",
        },
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            try:
                _seed_subjects(page, subjects_seed)
                page.wait_for_timeout(120)

                info = page.evaluate("""() => {
                    const khoCard = document.querySelector('.home-kho-card');
                    const title = khoCard.querySelector('h2');
                    const progress = khoCard.querySelector('.kho-today-progress');
                    const addBtn = khoCard.querySelector('.kho-add-btn');
                    const searchWrap = document.querySelector('.home-search-wrap');
                    const searchInput = document.getElementById('subjectSearchInput');
                    const searchIcon = searchWrap ? searchWrap.querySelector('svg[data-icon="search"]') : null;
                    const filterSelect = document.getElementById('subjectFilterSelect');
                    const cards = Array.from(document.querySelectorAll('#subjectGrid .subject-tile'));
                    const docBtns = Array.from(document.querySelectorAll('#subjectGrid .tile-doc-btn'))
                        .filter(el => window.getComputedStyle(el).display !== 'none');

                    const tr = title.getBoundingClientRect();
                    const pr = progress ? progress.getBoundingClientRect() : null;
                    const br = addBtn.getBoundingClientRect();
                    const sr = searchInput.getBoundingClientRect();

                    return {
                        overflow: document.documentElement.scrollWidth > window.innerWidth,
                        titleText: title.innerText.trim(),
                        progressText: progress ? progress.innerText.trim() : '',
                        addBtnText: addBtn.innerText.trim(),
                        addBtnBg: window.getComputedStyle(addBtn).backgroundColor,
                        titleTop: tr.top,
                        progressTop: pr ? pr.top : null,
                        addBtnTop: br.top,
                        addBtnLeft: br.left,
                        titleRight: tr.right,
                        addBtnHeight: br.height,
                        addBtnWidth: br.width,
                        searchPlaceholder: searchInput.getAttribute('placeholder') || '',
                        searchWidth: sr.width,
                        searchHeight: sr.height,
                        searchPaddingLeft: parseFloat(window.getComputedStyle(searchInput).paddingLeft),
                        searchFontSize: parseFloat(window.getComputedStyle(searchInput).fontSize),
                        hasSearchIcon: !!searchIcon,
                        filterVisible: window.getComputedStyle(filterSelect).display !== 'none',
                        visibleDocButtons: docBtns.length,
                        cardCount: cards.length,
                        imgCount: document.querySelectorAll('#subjectGrid img').length,
                        cards: cards.map((card, i) => {
                            const r = card.getBoundingClientRect();
                            const cs = window.getComputedStyle(card);
                            const nameEl = card.querySelector('.tile-name');
                            const docBtn = card.querySelector('.tile-doc-btn');
                            const studyBtn = card.querySelector('.tile-study-btn');
                            const docRect = docBtn ? docBtn.getBoundingClientRect() : null;
                            const studyRect = studyBtn ? studyBtn.getBoundingClientRect() : null;
                            const metaEl = card.querySelector('.tile-meta-line');
                            const knownEl = card.querySelector('.tile-known');
                            return {
                                index: i,
                                top: Math.round(r.top),
                                left: Math.round(r.left),
                                width: r.width,
                                height: r.height,
                                borderRadius: cs.borderRadius,
                                bgImage: cs.backgroundImage,
                                scrollOverflow: card.scrollWidth > card.clientWidth + 1,
                                nameFontSize: nameEl ? parseFloat(window.getComputedStyle(nameEl).fontSize) : 0,
                                metaText: metaEl ? metaEl.innerText.trim() : '',
                                knownText: knownEl ? knownEl.innerText.trim() : '',
                                hasBar: !!card.querySelector('.tile-bar i'),
                                docText: docBtn ? docBtn.innerText.trim() : '',
                                docHeight: docRect ? docRect.height : 0,
                                studyText: studyBtn ? studyBtn.innerText.trim() : '',
                                studyHasChevron: !!(studyBtn && studyBtn.querySelector('svg[data-icon="chevron-right"]')),
                                studyHeight: studyRect ? studyRect.height : 0,
                            };
                        }),
                    };
                }""")

                assert not info["overflow"], "Horizontal overflow at 390px"
                assert info["titleText"] == "Kho môn học"
                assert info["progressText"].startswith("Tiến độ hôm nay:")
                assert info["addBtnText"] == "Thêm môn"
                assert info["addBtnBg"] == "rgb(255, 165, 82)"
                assert info["addBtnHeight"] >= 44 and info["addBtnWidth"] >= 44
                assert info["addBtnLeft"] > info["titleRight"]
                assert info["progressTop"] > info["titleTop"]
                assert abs(info["addBtnTop"] - info["titleTop"]) < 24

                assert info["searchPlaceholder"] == "Tìm môn học..."
                assert info["hasSearchIcon"]
                assert info["searchWidth"] >= 300
                assert info["searchHeight"] >= 44
                assert info["searchPaddingLeft"] >= 36
                assert info["searchFontSize"] >= 16
                assert not info["filterVisible"]

                assert info["visibleDocButtons"] == 4
                assert info["cardCount"] == 4
                assert info["imgCount"] == 0, "XSS must be escaped"

                # 1-column stacked cards at 390px (mau-home-390)
                assert info["cards"][1]["top"] > info["cards"][0]["top"] + 50
                assert info["cards"][2]["top"] > info["cards"][1]["top"] + 50

                # Card styling, gradient, 28-32px bold name, "Đã thuộc x%" bar, Tài liệu + Học buttons
                for c in info["cards"]:
                    assert c["borderRadius"] == "28px", c["borderRadius"]
                    assert "gradient" in c["bgImage"]
                    assert not c["scrollOverflow"], f"Long name overflowed card {c['index']}"
                    assert 28 <= c["nameFontSize"] <= 32, c["nameFontSize"]
                    assert c["hasBar"] and c["knownText"].startswith(("Đã thuộc ", "Đang nhớ "))
                    assert "Tài liệu" in c["docText"] and c["docHeight"] >= 44
                    assert "Học" in c["studyText"] and c["studyHasChevron"]
                    assert c["studyHeight"] >= 44

                assert info["cards"][0]["metaText"] == "0 tài liệu · Ngày 1"

                # Tapping Tài liệu button opens subject detail
                page.locator("#subjectGrid .subject-tile").first.locator(".tile-doc-btn").click()
                page.wait_for_selector("#subjectDetailModal:not(.hidden)", timeout=4000)
                assert "DSA" in page.locator("#detailName").inner_text()
                page.click("#subjectDetailModal button[aria-label='Đóng']")
                page.wait_for_selector("#subjectDetailModal", state="hidden", timeout=4000)

                # Keyboard accessibility on Tài liệu button
                page.locator("#subjectGrid .subject-tile").first.locator(".tile-doc-btn").focus()
                page.keyboard.press("Enter")
                page.wait_for_selector("#subjectDetailModal:not(.hidden)", timeout=4000)
                page.click("#subjectDetailModal button[aria-label='Đóng']")
                page.wait_for_selector("#subjectDetailModal", state="hidden", timeout=4000)

                assert errors == [], f"Console/page errors: {errors}"
            finally:
                ctx.close()
        finally:
            browser.close()


def test_home_desktop_1280_matches_mockup_and_offline_game(live_server):
    token = _get_or_create_auth_token(live_server)
    subjects_seed = [
        {"name": "Môn A - DSA", "description": "Phân tích độ phức tạp Big-O, cây nhị phân.", "icon": "🧠", "color": "#FF9F43"},
        {"name": "Môn B - C++17", "description": "Con trỏ, cấp phát động, OOP, template.", "icon": "💻", "color": "#10B981"},
        {"name": "Môn C - Luật ĐC", "description": "Hệ thống pháp luật và hiến pháp.", "icon": "📘", "color": "#FF9F43"},
        {"name": "Môn D - Tiếng Nhật", "description": "Từ vựng và ngữ pháp cơ bản.", "icon": "🇯🇵", "color": "#10B981"},
        {"name": "Môn E - PPCS", "description": "Phương pháp tính và giải tích số.", "icon": "🧮", "color": "#FF9F43"},
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 1280, 800)
            try:
                # The server says the same, because the app syncs by itself one second after opening. From the start, or an earlier reply arrives last.
                game = {"exp": 450, "level": 4, "exp_into_level": 150, "exp_for_next": 300, "streak": 7,
                        "longest_streak": 7, "at_risk": False}
                page.route("**/api/game", lambda r: r.fulfill(json=game))
                _seed_subjects(page, subjects_seed)

                # Populate realistic game stats to verify D2/D3/D5 (chapters come from real IndexedDB data).
                page.evaluate("""(game) => {
                    state.game = game;
                    if (window.FocusDeckDB) {
                        FocusDeckDB.setMeta('game', state.game).catch(() => {});
                    }
                    renderProfile();
                    renderHomeGrid();
                }""", game)
                page.wait_for_function("() => (document.getElementById('homeLevelNum') || {}).textContent.trim() === '4'", timeout=10000)

                info = page.evaluate("""() => {
                    const khoCard = document.querySelector('.home-kho-card');
                    const streakCard = document.querySelector('.home-streak-card');
                    const xpSection = streakCard.querySelector('.home-xp-section');
                    const levelEl = document.getElementById('homeLevelNum');
                    const xpBarFill = document.getElementById('homeExpBarFill');
                    const xpTicks = Array.from(document.querySelectorAll('#homeXpTicks span')).map(s => s.innerText.trim());
                    const searchInput = document.getElementById('subjectSearchInput');
                    const filterSelect = document.getElementById('subjectFilterSelect');
                    const cards = Array.from(document.querySelectorAll('#subjectGrid .subject-tile'));
                    const addTile = document.querySelector('#subjectGrid .add-tile');
                    const weekFlames = document.querySelectorAll('#streakWeekDays .day-circle svg[data-icon="flame"]');

                    return {
                        overflow: document.documentElement.scrollWidth > window.innerWidth,
                        khoText: khoCard.innerText,
                        hasKhoSub: !!khoCard.querySelector('.kho-sub'),
                        streakText: streakCard.innerText,
                        hasStreakMainFlame: !!streakCard.querySelector('.streak-big svg[data-icon="flame"]'),
                        weekDaysCount: document.querySelectorAll('#streakWeekDays .day-circle').length,
                        weekFlamesCount: weekFlames.length,
                        hasXpDivider: !!xpSection && parseFloat(window.getComputedStyle(xpSection).borderTopWidth) >= 1,
                        homeLevel: levelEl ? levelEl.innerText.trim() : '',
                        xpTransform: xpBarFill ? xpBarFill.style.transform : '',
                        xpTransition: xpBarFill ? window.getComputedStyle(xpBarFill).transitionProperty : '',
                        xpTicks,
                        searchPlaceholder: searchInput.getAttribute('placeholder') || '',
                        filterVisible: window.getComputedStyle(filterSelect).display !== 'none',
                        hasSlideControl: document.getElementById('page-home').innerText.includes('Slide'),
                        cardCount: cards.length,
                        row1Tops: cards.slice(0, 3).map(c => Math.round(c.getBoundingClientRect().top)),
                        row2Tops: cards.slice(3, 5).map(c => Math.round(c.getBoundingClientRect().top)),
                        addTileTop: Math.round(addTile.getBoundingClientRect().top),
                        addTileLeft: Math.round(addTile.getBoundingClientRect().left),
                        card5Right: Math.round(cards[4].getBoundingClientRect().right),
                        addTileText: addTile.innerText.trim(),
                        addTileRatio: addTile.getBoundingClientRect().width / addTile.getBoundingClientRect().height,
                        cards: cards.map((card, i) => {
                            const r = card.getBoundingClientRect();
                            const cs = window.getComputedStyle(card);
                            const docBtn = card.querySelector('.tile-doc-btn');
                            const studyBtn = card.querySelector('.tile-study-btn');
                            return {
                                index: i,
                                height: r.height,
                                borderRadius: cs.borderRadius,
                                bgImage: cs.backgroundImage,
                                metaText: (card.querySelector('.tile-meta-line') || {}).innerText || '',
                                knownText: (card.querySelector('.tile-known') || {}).innerText || '',
                                hasBar: !!card.querySelector('.tile-bar i'),
                                nameFontSize: parseFloat(window.getComputedStyle(card.querySelector('.tile-name')).fontSize),
                                docBtnVisible: docBtn && window.getComputedStyle(docBtn).display !== 'none',
                                docBtnHeight: docBtn ? docBtn.getBoundingClientRect().height : 0,
                                studyBtnHeight: studyBtn ? studyBtn.getBoundingClientRect().height : 0,
                                studyHasChevron: !!(studyBtn && studyBtn.querySelector('svg[data-icon="chevron-right"]')),
                            };
                        }),
                    };
                }""")

                assert not info["overflow"], "Horizontal overflow at 1280px"
                assert "Kho môn học" in info["khoText"]
                assert "5 môn đã tạo" in info["khoText"]
                assert "Thêm môn học" in info["khoText"]
                assert not info["hasKhoSub"]

                assert "Chuỗi học" in info["streakText"]
                assert info["hasStreakMainFlame"]
                # Future days are dim dots, so the flame count depends on the weekday (states: test_ui_review.py).
                assert info["weekDaysCount"] == 7 and info["weekFlamesCount"] <= 7
                assert info["hasXpDivider"]
                assert info["homeLevel"] == "4"
                assert "scaleX(0.5" in info["xpTransform"]
                assert "width" not in info["xpTransition"]
                assert len(info["xpTicks"]) >= 4 and info["xpTicks"][0] == "0" and info["xpTicks"][-1] == "300"
                assert "Mục tiêu ngày: hoàn thành ≥ 1 phiên" in info["streakText"]
                assert "Còn 150 EXP tới Level 5" in info["streakText"]

                assert info["searchPlaceholder"] == "Tìm môn học hoặc từ khóa tài liệu..."
                assert info["filterVisible"]
                assert not info["hasSlideControl"]

                assert info["cardCount"] == 5
                assert len(set(info["row1Tops"])) == 1
                assert len(set(info["row2Tops"])) == 1 and info["row2Tops"][0] > info["row1Tops"][0]
                assert abs(info["addTileTop"] - info["row2Tops"][0]) <= 2
                assert info["addTileLeft"] > info["card5Right"]
                assert "Thêm môn học mới" in info["addTileText"]
                assert "Tải lên PDF / Markdown / TXT" in info["addTileText"]

                tones = set()
                for c in info["cards"]:
                    assert c["height"] >= 220
                    assert c["borderRadius"] == "28px"
                    assert "gradient" in c["bgImage"]
                    tones.add(c["bgImage"])
                    assert "0 tài liệu · Ngày 1" in c["metaText"]
                    assert "Đã thuộc 0%" in c["knownText"] and c["hasBar"]
                    assert 28 <= c["nameFontSize"] <= 32
                    assert c["docBtnVisible"] and c["docBtnHeight"] >= 44
                    assert c["studyBtnHeight"] >= 44 and c["studyHasChevron"]
                assert len(tones) >= 3, "Expected distinct FocusDeskSubjectColor gradients"
                assert errors == [], f"Console/page errors: {errors}"

                # Offline check: abort network APIs, clear state.game, reload via switchTab('home')
                page.route("**/api/game", lambda r: r.abort())
                page.route("**/api/bootstrap", lambda r: r.abort())
                page.route("**/api/progress", lambda r: r.abort())
                page.route("**/api/subjects", lambda r: r.abort())
                page.evaluate("state.game = null;")
                page.click('.nav-item[data-tab="profile"]')
                expect(page.locator("#profileLevel")).to_have_text("4", timeout=2000)
                page.click('.nav-item[data-tab="home"]')
                expect(page.locator("#homeLevelNum")).to_have_text("4", timeout=2000)
                assert "scaleX(0.5" in (page.locator("#homeExpBarFill").get_attribute("style") or "")
            finally:
                ctx.close()
        finally:
            browser.close()


def test_home_topics_from_real_indexeddb_offline_and_escaped(tmp_path):
    doc_file = tmp_path / "dsa_chapters.md"
    doc_file.write_text(glossary("Big-O <img src=x onerror=alert(1)>", "BST", "Sorting", "Graph"), encoding="utf-8")

    with _IsolatedServer() as srv:
        token = _get_or_create_auth_token(srv.url)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                ctx, page, errors = _open_authed_page(browser, srv.url, token, 1280, 800)
                try:
                    _seed_subjects(
                        page,
                        [
                            {"name": "DSA Real", "description": "Cấu trúc dữ liệu", "icon": "🧠", "color": "#FF9F43"},
                            {"name": "Môn Trống", "description": "Chưa có câu hỏi", "icon": "📘", "color": "#10B981"},
                        ],
                    )

                    # Upload doc through real UI flow and let Subject Detail cache questions in IndexedDB
                    page.locator("#subjectGrid .subject-tile").first.locator(".tile-doc-btn").click()
                    page.wait_for_selector("#subjectDetailModal:not(.hidden)", timeout=4000)
                    page.locator("#detailFileUpload").set_input_files(str(doc_file))
                    page.wait_for_function(
                        "() => (document.getElementById('detailUploadJobs')?.innerText || '').includes('Sẵn sàng')",
                        timeout=20000,
                    )
                    page.wait_for_selector("#detailQuestionGroups .chapter-group-card", timeout=10000)
                    page.wait_for_function("() => Object.keys(state.subjectChapters || {}).length > 0", timeout=10000)
                    page.click("#subjectDetailModal button[aria-label='Đóng']")
                    page.wait_for_selector("#subjectDetailModal", state="hidden", timeout=4000)

                    page.wait_for_selector("#railMap", state="attached")  # js/warm.js has asked for Luyện tập, once

                    # Track API calls during search typing to assert no per-render request storm
                    api_calls_during_render = []
                    page.on("request", lambda req: "/api/" in req.url and api_calls_during_render.append(req.url))

                    page.locator("#subjectSearchInput").fill("BST")
                    page.wait_for_timeout(100)
                    assert page.locator("#subjectGrid .subject-tile").count() == 1
                    page.locator("#subjectSearchInput").fill("")
                    page.wait_for_timeout(100)
                    assert api_calls_during_render == [], f"Unexpected API storm on render/search: {api_calls_during_render}"

                    chapters = page.evaluate("() => state.subjectChapters[String(state.subjects[0].id)] || []")
                    assert chapters == [
                        "Big-O <img src=x onerror=alert(1)>",
                        "BST",
                        "Sorting",
                    ]
                    assert page.evaluate("() => document.querySelectorAll('#subjectGrid img').length") == 0
                    assert errors == [], f"Console/page errors before offline route: {errors}"

                    # Offline reload: all /api/** aborted -> must still cache chapters from IndexedDB & filter by chapter
                    offline_page_errors = []
                    page.on("pageerror", lambda e: offline_page_errors.append(str(e)))
                    page.route("**/api/**", lambda r: r.abort())
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_selector("#subjectGrid .subject-tile", timeout=6000)
                    page.wait_for_timeout(200)
                    page.locator("#subjectSearchInput").fill("BST")
                    assert page.locator("#subjectGrid .subject-tile").count() == 1
                    assert offline_page_errors == [], f"Page errors during offline reload: {offline_page_errors}"
                finally:
                    ctx.close()
            finally:
                browser.close()


def test_home_topic_chips_survive_a_real_sync_and_appear_on_a_new_device(tmp_path):
    doc_file = tmp_path / "sync_chapters.md"
    doc_file.write_text(glossary("Big-O", "BST"), encoding="utf-8")
    full_pull = """async () => {
        await FocusDeckDB.setSyncCursor(0);
        await FocusDeckSync.sync(true);
        await refreshAll();
    }"""

    with _IsolatedServer() as srv:
        token = _get_or_create_auth_token(srv.url)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                ctx, page, errors = _open_authed_page(browser, srv.url, token, 1280, 800)
                try:
                    _seed_subjects(page, [{"name": "DSA Sync", "description": "", "icon": "🧠", "color": "#FF9F43"}])
                    page.locator("#subjectGrid .subject-tile").first.locator(".tile-doc-btn").click()
                    page.wait_for_selector("#subjectDetailModal:not(.hidden)", timeout=4000)
                    page.locator("#detailFileUpload").set_input_files(str(doc_file))
                    page.wait_for_function("() => (document.getElementById('detailUploadJobs')?.innerText || '').includes('Sẵn sàng')", timeout=20000)
                    page.click("#subjectDetailModal button[aria-label='Đóng']")

                    page.evaluate(full_pull)
                    page.wait_for_timeout(500)
                    assert page.evaluate("() => state.subjectChapters[String(state.subjects[0].id)]") == ["Big-O", "BST"]
                    assert errors == [], f"Console/page errors: {errors}"
                finally:
                    ctx.close()

                # A device that never opened the subject gets chapters from sync alone.
                ctx, page, errors = _open_authed_page(browser, srv.url, token, 1280, 800)
                try:
                    page.evaluate(full_pull)
                    page.wait_for_function("() => Object.keys(state.subjectChapters || {}).length > 0", timeout=10000)
                    assert page.evaluate("() => state.subjectChapters[String(state.subjects[0].id)]") == ["Big-O", "BST"]
                    assert errors == [], f"Console/page errors: {errors}"
                finally:
                    ctx.close()
            finally:
                browser.close()


def test_home_mobile_ignores_desktop_filter_and_rerenders_across_breakpoint(tmp_path):
    doc_file = tmp_path / "one_doc.md"
    doc_file.write_text(
        "# Chương 1\n\n"
        "Cấu trúc dữ liệu tổ chức thông tin hiệu quả trong bộ nhớ.\n",
        encoding="utf-8",
    )

    with _IsolatedServer() as srv:
        token = _get_or_create_auth_token(srv.url)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                ctx, page, errors = _open_authed_page(browser, srv.url, token, 1280, 800)
                try:
                    _seed_subjects(
                        page,
                        [
                            {"name": "Có tài liệu", "description": "Đã upload", "icon": "🧠", "color": "#FF9F43"},
                            {"name": "Chưa có tài liệu", "description": "Trống", "icon": "📘", "color": "#10B981"},
                        ],
                    )
                    page.locator("#subjectGrid .subject-tile").first.locator(".tile-doc-btn").click()
                    page.wait_for_selector("#subjectDetailModal:not(.hidden)", timeout=4000)
                    page.locator("#detailFileUpload").set_input_files(str(doc_file))
                    page.wait_for_function(
                        "() => (document.getElementById('detailUploadJobs')?.innerText || '').includes('Sẵn sàng')",
                        timeout=20000,
                    )
                    page.click("#subjectDetailModal button[aria-label='Đóng']")
                    page.wait_for_selector("#subjectDetailModal", state="hidden", timeout=4000)

                    # Choose desktop filter "no_docs" -> only 1 card shown on desktop
                    page.select_option("#subjectFilterSelect", "no_docs")
                    # the uploaded document reaches the subject list with the refresh after the job
                    page.wait_for_function("() => document.querySelectorAll('#subjectGrid .subject-tile').length === 1", timeout=5000)
                    assert "Chưa có tài liệu" in page.locator("#subjectGrid .subject-tile").first.inner_text()

                    # Resize to mobile (<768px): filter control is hidden, all 2 cards must be shown
                    page.set_viewport_size({"width": 390, "height": 844})
                    page.wait_for_timeout(150)
                    assert page.locator("#subjectGrid .subject-tile").count() == 2

                    # Resize back to desktop: selected desktop filter re-applies
                    page.set_viewport_size({"width": 1280, "height": 800})
                    page.wait_for_timeout(150)
                    assert page.locator("#subjectGrid .subject-tile").count() == 1
                    assert errors == [], f"Console/page errors: {errors}"
                finally:
                    ctx.close()
            finally:
                browser.close()


def test_home_mobile_card_trigger_keyboard_focus_visible(live_server):
    token = _get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            try:
                _seed_subjects(
                    page,
                    [{"name": "Focus Test", "description": "Kiểm tra focus", "icon": "🧠", "color": "#FF9F43"}],
                )
                page.locator("#subjectSearchInput").focus()
                page.keyboard.press("Tab")
                page.wait_for_timeout(80)

                focus_info = page.evaluate("""() => {
                    const trigger = document.querySelector('#subjectGrid .subject-tile .tile-doc-btn');
                    const cs = window.getComputedStyle(trigger);
                    const width = parseFloat(cs.outlineWidth) || 0;
                    return {
                        isActive: document.activeElement === trigger,
                        matchesFocusVisible: trigger.matches(':focus-visible'),
                        outlineStyle: cs.outlineStyle,
                        outlineWidth: width,
                    };
                }""")
                assert focus_info["isActive"], "Tab from search input should focus first card Tài liệu button"
                assert focus_info["matchesFocusVisible"], "Keyboard Tab must trigger :focus-visible"
                assert focus_info["outlineStyle"] == "solid"
                assert focus_info["outlineWidth"] >= 2
                assert errors == [], f"Console/page errors: {errors}"
            finally:
                ctx.close()
        finally:
            browser.close()


@pytest.mark.parametrize("control,width", [(".tile-doc-btn", 390), (".tile-study-btn", 1280), (".add-tile", 1280)])
def test_a_redraw_keeps_the_control_chosen_with_the_keyboard(live_server, control, width):
    """Every sync draws the grid again: the person who is on a card with Tab must not be thrown back to the page start."""
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, _ = _open_authed_page(browser, live_server, token, width, 800)
            _seed_subjects(page, [{"name": name, "icon": "🧠", "color": "#FF9F43"} for name in ("Một", "Hai")])
            page.locator("#subjectSearchInput").focus()
            chosen = "(control) => document.activeElement === [...document.querySelectorAll('#subjectGrid ' + control)].at(-1)"
            for _ in range(12):
                page.keyboard.press("Tab")
                if page.evaluate(chosen, control):
                    break
            assert page.evaluate(chosen, control)
            page.evaluate("() => renderHomeGrid()")
            assert page.evaluate(chosen, control)
            assert page.evaluate("() => document.activeElement.matches(':focus-visible')")
            page.evaluate("() => { document.activeElement.blur(); renderHomeGrid(); }")
            assert page.evaluate("() => document.activeElement === document.body")
            ctx.close()
        finally:
            browser.close()


def _assert_progress(page, expected):
    page.wait_for_function(
        """expected => {
            const text = id => document.getElementById(id).textContent.trim();
            return text('topProgress') === expected &&
                ['sidebar', 'mobile'].every(prefix =>
                    text(prefix + 'TodayDone') + '/' + text(prefix + 'TodayTarget') === expected);
        }""", arg=expected, timeout=5000,
    )


def _seed_due_wrong_new_in_db(data_dir: str, user_id: str, subject_id: int, *, due_count: int, wrong_count: int, bank_new_count: int):
    import sqlite3
    from datetime import date, timedelta

    db_path = Path(data_dir) / "moodlearn.db"
    today_str = date.today().isoformat()
    future_str = (date.today() + timedelta(days=5)).isoformat()
    conn = sqlite3.connect(str(db_path))
    try:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES (?, ?, 'db_seed.md', '/tmp/db_seed.md', 'md', 1000, 1)
            """,
            (user_id, subject_id),
        )
        doc_id = doc_cur.lastrowid
        c_cur = conn.execute(
            """
            INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content)
            VALUES (?, ?, ?, 0, 'Chuong 1', 'Muc 1', 'Noi dung chuong 1 ve lap trinh he thong va quan ly bo nho.')
            """,
            (user_id, subject_id, doc_id),
        )
        chunk_id = c_cur.lastrowid

        def _ins(stem: str, next_rev: str, reps: int, wrong: int, last_res: str | None):
            conn.execute(
                """
                INSERT INTO questions (
                    user_id, subject_id, chunk_id, session_id,
                    question, options_json, correct_index, explanation,
                    flashcard_front, flashcard_back, source_excerpt,
                    repetitions, interval_days, ease_factor, next_review_date,
                    wrong_count, last_result
                ) VALUES (?, ?, ?, NULL, ?, '["Đáp án A","Đáp án B","Đáp án C","Đáp án D"]', 0, 'Giải thích', 'Mặt trước', 'Mặt sau', 'trích dẫn', ?, 1, 2.5, ?, ?, ?)
                """,
                (user_id, subject_id, chunk_id, stem, reps, next_rev, wrong, last_res),
            )

        for i in range(due_count):
            _ins(f"Câu ôn tập {subject_id}-{i}?", today_str, 1, 0, "1")
        for i in range(wrong_count):
            _ins(f"Câu từng sai {subject_id}-{i}?", future_str, 1, 2, "0")
        for i in range(bank_new_count):
            _ins(f"Câu mới ngân hàng {subject_id}-{i}?", today_str, 0, 0, None)
        conn.commit()
    finally:
        conn.close()


# One server per size: closing a page ends its offline mode, and the app then sends the choice still waiting.
@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_home_progress_target_follows_mood_online_and_offline(width, height):
    """8 due, 2 wrong and 6 bank questions: a lesson of 8, 12 or 16, where hyped finds 14 and generates two."""
    with _IsolatedServer(https=True) as srv, sync_playwright() as p:
        token = _get_or_create_auth_token(srv.url, srv.ssl_context)
        browser = p.chromium.launch(headless=True, args=["--ignore-certificate-errors"])
        try:
            ctx, page, errors = _open_authed_page(browser, srv.url, token, width, height)
            try:
                _seed_subjects(page, [{"name": "OS Plan", "icon": "💻", "color": "#10B981"}])
                sid = page.evaluate("state.subjects[0].id")
                _seed_due_wrong_new_in_db(
                    srv.tmp_dir, "user-0", sid, due_count=8, wrong_count=2, bank_new_count=6,
                )
                page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=8000)
                page.evaluate("refreshAll()")
                _assert_progress(page, "0/12")
                for mood, target in [("tired", 8), ("hyped", 16), ("normal", 12)]:
                    page.evaluate("mood => selectMood(mood)", mood)
                    _assert_progress(page, f"0/{target}")

                ctx.set_offline(True)
                page.reload(wait_until="domcontentloaded")
                _assert_progress(page, "0/12")
                page.evaluate("selectMood('tired')")
                _assert_progress(page, "0/8")
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_home_offline_queued_answers_raise_progress_without_double_count(tmp_path):
    """Offline answers raise x immediately, survive reload, and are not double-counted after sync."""
    doc_file = tmp_path / "offline_progress.md"
    doc_file.write_text(glossary("Hệ điều hành"), encoding="utf-8")

    with _IsolatedServer(https=True) as srv:
        token = _get_or_create_auth_token(srv.url, srv.ssl_context)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--ignore-certificate-errors"])
            try:
                ctx = browser.new_context(viewport={"width": 1280, "height": 800}, ignore_https_errors=True)
                try:
                    page = ctx.new_page()
                    errors = []
                    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
                    page.on("pageerror", lambda e: errors.append(str(e)))

                    page.goto(f"{srv.url}/api/health")
                    page.evaluate(
                        f"""() => {{
                            localStorage.setItem('auth_token', '{token}');
                            localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                        }}"""
                    )
                    page.goto(srv.url, wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)

                    # Pick mood via real UI, seed subject + upload doc to generate real questions
                    page.click("#accountTriggerBtn")
                    page.wait_for_selector("#accountMoodBtn")
                    page.click("#accountMoodBtn")
                    page.wait_for_selector("#moodModal:not(.hidden)")
                    page.click("#moodCardNormal")
                    page.wait_for_selector("#moodModal", state="hidden")

                    _seed_subjects(page, [{"name": "OS", "description": "Operating Systems", "icon": "💻", "color": "#10B981"}])
                    page.locator("#subjectGrid .subject-tile").first.locator(".tile-doc-btn").click()
                    page.wait_for_selector("#subjectDetailModal:not(.hidden)", timeout=4000)
                    page.locator("#detailFileUpload").set_input_files(str(doc_file))
                    page.wait_for_selector("#detailQuestionGroups .chapter-group-card", timeout=20000)
                    page.click("#subjectDetailModal button[aria-label='Đóng']")

                    # Ensure Service Worker controls the page so offline reload works via SW cache
                    page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=8000)
                    page.reload(wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null && navigator.serviceWorker.controller !== null", timeout=5000)

                    assert page.locator("#topProgress").text_content().strip() == "0/12"
                    assert page.locator("#sidebarTodayDone").text_content().strip() == "0"
                    assert page.locator("#mobileTodayDone").text_content().strip() == "0"

                    # Start a real quiz session online (caches questions/session), then go offline
                    page.locator("#subjectGrid .subject-tile .tile-mini-btn.primary").first.click()
                    page.wait_for_selector(".lesson-way[data-way='quiz']", timeout=10000)
                    page.locator(".lesson-way[data-way='quiz']").click()
                    page.wait_for_selector("#quizOptions .quiz-opt", timeout=10000)

                    ctx.set_offline(True)
                    answer_quiz(page, 0)

                    # x raises immediately after offline answer
                    page.wait_for_function(
                        "() => document.getElementById('topProgress').textContent.trim() === '1/12'",
                        timeout=5000,
                    )
                    assert page.locator("#sidebarTodayDone").text_content().strip() == "1"
                    assert page.locator("#mobileTodayDone").text_content().strip() == "1"

                    # Close arena offline and verify x stays 1
                    page.click("#studyModal .arena-close-btn")
                    page.wait_for_selector("#studyModal", state="hidden")
                    assert page.locator("#topProgress").text_content().strip() == "1/12"
                    assert page.locator("#sidebarTodayDone").text_content().strip() == "1"
                    assert page.locator("#mobileTodayDone").text_content().strip() == "1"

                    # Reload while still offline -> queued answer still counts toward x
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_function(
                        "() => document.getElementById('topProgress').textContent.trim() === '1/12'",
                        timeout=5000,
                    )
                    assert page.locator("#sidebarTodayDone").text_content().strip() == "1"
                    assert page.locator("#mobileTodayDone").text_content().strip() == "1"

                    # Go back online, sync, and verify x is 1 (not counted twice)
                    ctx.set_offline(False)
                    page.evaluate("async () => { await FocusDeckSync.sync(true); await refreshAll(); }")
                    page.wait_for_function(
                        "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 0 && state.bootstrap && state.bootstrap.studied_today_count === 1",
                        timeout=5000,
                    )
                    assert page.locator("#topProgress").text_content().strip() == "1/12"
                    assert page.locator("#sidebarTodayDone").text_content().strip() == "1"
                    assert page.locator("#mobileTodayDone").text_content().strip() == "1"

                    page.reload(wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)
                    assert page.locator("#topProgress").text_content().strip() == "1/12"
                    assert page.locator("#sidebarTodayDone").text_content().strip() == "1"
                    assert page.locator("#mobileTodayDone").text_content().strip() == "1"

                    assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
                finally:
                    ctx.close()
            finally:
                browser.close()


def test_home_lost_push_ack_does_not_double_count_today_answers(tmp_path):
    """An answer committed on server whose push ack was lost (still queued, also in bootstrap) is counted once."""
    doc_file = tmp_path / "lost_ack.md"
    doc_file.write_text(glossary("Mạng máy tính"), encoding="utf-8")

    with _IsolatedServer(https=True) as srv:
        token = _get_or_create_auth_token(srv.url, srv.ssl_context)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--ignore-certificate-errors"])
            try:
                ctx = browser.new_context(viewport={"width": 1280, "height": 800}, ignore_https_errors=True)
                try:
                    page = ctx.new_page()
                    errors = []
                    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
                    page.on("pageerror", lambda e: errors.append(str(e)))

                    page.goto(f"{srv.url}/api/health")
                    page.evaluate(
                        f"""() => {{
                            localStorage.setItem('auth_token', '{token}');
                            localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                        }}"""
                    )
                    page.goto(srv.url, wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)

                    page.click("#accountTriggerBtn")
                    page.wait_for_selector("#accountMoodBtn")
                    page.click("#accountMoodBtn")
                    page.wait_for_selector("#moodModal:not(.hidden)")
                    page.click("#moodCardNormal")
                    page.wait_for_selector("#moodModal", state="hidden")

                    _seed_subjects(page, [{"name": "Net", "description": "Networking", "icon": "💻", "color": "#10B981"}])
                    page.locator("#subjectGrid .subject-tile").first.locator(".tile-doc-btn").click()
                    page.wait_for_selector("#subjectDetailModal:not(.hidden)", timeout=4000)
                    page.locator("#detailFileUpload").set_input_files(str(doc_file))
                    page.wait_for_selector("#detailQuestionGroups .chapter-group-card", timeout=20000)
                    page.click("#subjectDetailModal button[aria-label='Đóng']")

                    page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=8000)
                    page.reload(wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null && navigator.serviceWorker.controller !== null", timeout=5000)

                    # Answer Q1 offline
                    page.locator("#subjectGrid .subject-tile .tile-mini-btn.primary").first.click()
                    page.wait_for_selector(".lesson-way[data-way='quiz']", timeout=10000)
                    page.locator(".lesson-way[data-way='quiz']").click()
                    page.wait_for_selector("#quizOptions .quiz-opt", timeout=10000)
                    ctx.set_offline(True)
                    answer_quiz(page, 0)
                    page.wait_for_function("() => document.getElementById('topProgress').textContent.trim() === '1/12'", timeout=5000)

                    # Go online, intercept /api/sync/push so server commits Q1, then abort response (lost ack)
                    dropped_once = {"done": False}

                    def _drop_push_ack(route):
                        if not dropped_once["done"]:
                            dropped_once["done"] = True
                            resp = route.fetch()
                            assert resp.status == 200
                            route.abort("failed")
                        else:
                            route.abort("failed")

                    page.route("**/api/sync/push", _drop_push_ack)
                    ctx.set_offline(False)
                    page.evaluate("async () => { await FocusDeckSync.sync(true); await refreshAll(); }")
                    page.wait_for_function(
                        "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 1 && state.bootstrap && state.bootstrap.studied_today_count === 1",
                        timeout=5000,
                    )

                    # Still queued AND already in bootstrap.studied_today_count == 1 -> MUST show 1/12, not 2/12
                    assert page.locator("#topProgress").text_content().strip() == "1/12"
                    assert page.locator("#sidebarTodayDone").text_content().strip() == "1"
                    assert page.locator("#mobileTodayDone").text_content().strip() == "1"

                    # Reload while push ack is still dropped -> still 1/12
                    page.reload(wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap && state.bootstrap.studied_today_count === 1", timeout=5000)
                    assert page.locator("#topProgress").text_content().strip() == "1/12"
                    assert page.locator("#sidebarTodayDone").text_content().strip() == "1"
                    assert page.locator("#mobileTodayDone").text_content().strip() == "1"

                    # Answer Q2 offline while Q1 is still unacked in queue -> 2/12
                    page.locator("#subjectGrid .subject-tile .tile-mini-btn.primary").first.click()
                    page.wait_for_selector(".lesson-way[data-way='quiz']", timeout=10000)
                    page.locator(".lesson-way[data-way='quiz']").click()
                    page.wait_for_selector("#quizOptions .quiz-opt", timeout=10000)
                    ctx.set_offline(True)
                    answer_quiz(page, 0)
                    page.wait_for_function("() => document.getElementById('topProgress').textContent.trim() === '2/12'", timeout=5000)
                    page.click("#studyModal .arena-close-btn")
                    page.wait_for_selector("#studyModal", state="hidden")

                    # Restore push ack -> sync drains Q1 (duplicate) + Q2 (accepted) -> still 2/12
                    page.unroute("**/api/sync/push")
                    ctx.set_offline(False)
                    page.evaluate("async () => { await FocusDeckSync.sync(true); await refreshAll(); }")
                    page.wait_for_function(
                        "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 0 && state.bootstrap && state.bootstrap.studied_today_count === 2",
                        timeout=5000,
                    )
                    assert page.locator("#topProgress").text_content().strip() == "2/12"
                    assert page.locator("#sidebarTodayDone").text_content().strip() == "2"
                    assert page.locator("#mobileTodayDone").text_content().strip() == "2"
                    assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e and "ERR_FAILED" not in e and "Failed to fetch" not in e] == []
                finally:
                    ctx.close()
            finally:
                browser.close()


def test_home_progress_real_session_lifecycle_two_subjects_and_offline_reload():
    """Verify x/y before start, mid-session, completed, with two subjects, offline reload, and user isolation."""
    import sqlite3

    from backend.app.auth import hash_password

    with _IsolatedServer(https=True) as srv:
        token = _get_or_create_auth_token(srv.url, srv.ssl_context)
        db_path = Path(srv.tmp_dir) / "moodlearn.db"
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute(
                "INSERT OR IGNORE INTO users (id, username, password_hash, created_at) VALUES ('user-1', 'user-1', ?, datetime('now'))",
                (hash_password("SuperSecret12345!"),),
            )
            conn.execute(
                "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES ('user-1', 25, 10)"
            )
            conn.commit()
        finally:
            conn.close()

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--ignore-certificate-errors"])
            try:
                ctx = browser.new_context(viewport={"width": 1280, "height": 800}, ignore_https_errors=True)
                try:
                    page = ctx.new_page()
                    errors = []
                    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
                    page.on("pageerror", lambda e: errors.append(str(e)))

                    page.goto(f"{srv.url}/api/health")
                    page.evaluate(
                        f"""() => {{
                            localStorage.setItem('auth_token', '{token}');
                            localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                        }}"""
                    )
                    page.goto(srv.url, wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)

                    # Pick normal mood via real UI
                    page.click("#accountTriggerBtn")
                    page.wait_for_selector("#accountMoodBtn")
                    page.click("#accountMoodBtn")
                    page.wait_for_selector("#moodModal:not(.hidden)")
                    page.click("#moodCardNormal")
                    page.wait_for_selector("#moodModal", state="hidden")

                    # Create two subjects:
                    # s1 ("Mon A"): 10 due + 6 new -> 12, the size of a normal lesson
                    # s2 ("Mon B"): 2 due + 6 new -> 8
                    subj_ids = page.evaluate("""async () => {
                        const a = await api('/api/subjects', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ name: 'Mon A', description: 'A', icon: '💻', color: '#10B981' }),
                        });
                        const b = await api('/api/subjects', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ name: 'Mon B', description: 'B', icon: '📘', color: '#2F6B46' }),
                        });
                        return [a.id, b.id];
                    }""")
                    s1, s2 = subj_ids
                    _seed_due_wrong_new_in_db(srv.tmp_dir, "user-0", s1, due_count=10, wrong_count=0, bank_new_count=6)
                    _seed_due_wrong_new_in_db(srv.tmp_dir, "user-0", s2, due_count=2, wrong_count=0, bank_new_count=6)
                    # Nothing is generated, so Mon B stays below the size of a lesson.
                    with sqlite3.connect(Path(srv.tmp_dir) / "moodlearn.db") as conn:
                        conn.execute("INSERT OR IGNORE INTO user_settings (user_id) VALUES ('user-0')")
                        conn.execute("UPDATE user_settings SET daily_gen_limit = 0 WHERE user_id = 'user-0'")
                    conn.close()

                    # Ensure SW controls page and refresh data
                    page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=8000)
                    page.evaluate("refreshAll()")
                    page.reload(wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null && navigator.serviceWorker.controller !== null", timeout=5000)

                    # 1. Before start (activeSubjectId defaults to s1 -> 0/12; switching activeSubjectId to s2 -> 0/8)
                    _assert_progress(page, "0/12")
                    page.evaluate(f"() => {{ state.activeSubjectId = {s2}; renderDailyProgress(); }}")
                    _assert_progress(page, "0/8")

                    # 2. Start session for Mon B (s2, total_questions = 8), answer 2 questions -> mid-session 2/8
                    page.locator("#subjectGrid .subject-tile .tile-mini-btn.primary").nth(1).click()
                    page.wait_for_selector(".lesson-way[data-way='quiz']", timeout=10000)
                    page.locator(".lesson-way[data-way='quiz']").click()
                    page.wait_for_selector("#quizOptions .quiz-opt", timeout=10000)
                    _assert_progress(page, "0/8")

                    answer_quiz(page, 0)
                    page.click("#arenaNextBtn")
                    page.wait_for_selector("#quizOptions .quiz-opt", timeout=5000)
                    answer_quiz(page, 0)
                    _assert_progress(page, "2/8")

                    # Unrelated answers must change neither x nor y.
                    page.evaluate("state.bootstrap.studied_today_count = 99; renderDailyProgress()")
                    _assert_progress(page, "2/8")
                    page.evaluate("state.bootstrap.studied_today_count = 2; renderDailyProgress()")

                    # 3. Offline reload mid-session -> still 2/8 identically
                    page.click("#studyModal .arena-close-btn")
                    page.wait_for_selector("#studyModal", state="hidden")
                    ctx.set_offline(True)
                    page.reload(wait_until="domcontentloaded")
                    _assert_progress(page, "2/8")

                    # 4. Complete Mon B online -> 8/8
                    ctx.set_offline(False)
                    page.evaluate("async () => { await FocusDeckSync.sync(true); await refreshAll(); }")
                    page.locator("#subjectGrid .subject-tile .tile-mini-btn.primary").nth(1).click()
                    page.wait_for_selector(".lesson-way[data-way='quiz']", timeout=10000)
                    page.locator(".lesson-way[data-way='quiz']").click()
                    for idx in range(6):
                        page.wait_for_selector("#quizOptions .quiz-opt", timeout=5000)
                        answer_quiz(page, 0)
                        if idx < 5:
                            page.click("#arenaNextBtn")
                    _assert_progress(page, "8/8")
                    page.click("#studyModal .arena-close-btn")
                    page.wait_for_selector("#studyModal", state="hidden")

                    # 5. Also start Mon A (s1, total_questions = 12) today -> y sums both today sessions (8 + 12 = 20), x <= y
                    page.locator("#subjectGrid .subject-tile .tile-mini-btn.primary").nth(0).click()
                    page.wait_for_selector(".lesson-way[data-way='quiz']", timeout=10000)
                    page.locator(".lesson-way[data-way='quiz']").click()
                    page.wait_for_selector("#quizOptions .quiz-opt", timeout=10000)
                    answer_quiz(page, 0)
                    _assert_progress(page, "9/20")
                    page.click("#studyModal .arena-close-btn")
                    page.wait_for_selector("#studyModal", state="hidden")

                    # Offline reload with two sessions today -> still 9/20
                    ctx.set_offline(True)
                    page.reload(wait_until="domcontentloaded")
                    _assert_progress(page, "9/20")

                    # 6. Switch to user-1 -> never sees user-0's 9/20, even offline with poisoned cache
                    ctx.set_offline(False)
                    page.click("#accountTriggerBtn")
                    page.wait_for_selector("#accountModal:not(.hidden)")
                    page.locator("#accountModal button", has_text="Đăng xuất").click()
                    page.locator("#confirmYes").click()
                    page.wait_for_selector("#authModal:not(.hidden)", timeout=5000)
                    page.fill("#authUsernameInput", "user-1")
                    page.fill("#authPasswordInput", "SuperSecret12345!")
                    page.click("#authLoginBtn")
                    page.wait_for_function("() => state.bootstrap && state.bootstrap.user_id === 'user-1'", timeout=5000)
                    _assert_progress(page, "0/0")

                    page.evaluate("""async () => {
                        await FocusDeckDB.setMeta('bootstrap', {
                            user_id: 'user-0',
                            today: formatLocalDate(new Date()),
                            studied_today_count: 9,
                            daily_plan: { sessions: { 1: 20 }, by_subject: {} },
                        });
                    }""")
                    ctx.set_offline(True)
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_function("() => typeof state !== 'undefined' && state.authUser && state.authUser.id === 'user-1'", timeout=5000)
                    page.wait_for_timeout(200)
                    _assert_progress(page, "0/0")

                    assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
                finally:
                    ctx.close()
            finally:
                browser.close()
