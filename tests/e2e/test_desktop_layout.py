"""Test E2E cho Wireframe FocusDesk (floating pill dock 5 mục, home 26%/74% 3 cột, 390px 2 cột, token Rêu, font local)."""
import json
import urllib.request

from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import FIRST_SYNC, settle


def get_or_create_auth_token(server_url):
    """Lấy hoặc tạo token xác thực cho user-0."""
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "DesktopFrameDevice",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{server_url}/api/auth/setup",
        data=setup_data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())["token"]
    except Exception:
        login_data = json.dumps({
            "username": "user-0",
            "password": "SuperSecret12345!",
            "device_name": "DesktopFrameDevice",
        }).encode("utf-8")
        req2 = urllib.request.Request(
            f"{server_url}/api/auth/login",
            data=login_data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req2) as resp2:
            return json.loads(resp2.read().decode())["token"]


def _open_authed_page(browser, server_url, token, width, height, reduced_motion="no-preference"):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        reduced_motion=reduced_motion,
    )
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
    page.wait_for_timeout(200)
    page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
    return ctx, page, errors


def _seed_subjects(page, count=4):
    page.evaluate(f"""async () => {{
        const existing = await api('/api/subjects');
        for (let i = existing.length; i < {count}; i++) {{
            await api('/api/subjects', {{
                method: 'POST',
                headers: {{ 'Content-Type': 'application/json' }},
                body: JSON.stringify({{
                    name: 'Môn học ' + (i + 1),
                    description: 'Mô tả môn ' + (i + 1),
                    icon: '📘',
                    color: '#2F6B46'
                }})
            }});
        }}
        await refreshAll();
    }}""")
    page.wait_for_timeout(480)


def test_desktop_wireframe_dock_tokens_and_home_layout(live_server):
    token = get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for vw, vh in [(1280, 800), (900, 720)]:
                ctx, page, errors = _open_authed_page(browser, live_server, token, vw, vh)
                try:
                    _seed_subjects(page, 4)

                    # Subtitle & dark tokens / no CDN check
                    tokens = page.evaluate("""() => {
                        const bs = window.getComputedStyle(document.body);
                        const links = Array.from(document.querySelectorAll('link[rel="stylesheet"], link[rel="preconnect"]'))
                            .map(l => l.getAttribute('href') || '');
                        const metaTheme = document.querySelector('meta[name="theme-color"]');
                        return {
                            brandSub: document.querySelector('.brand-sub').innerText.trim(),
                            bg: bs.backgroundColor,
                            color: bs.color,
                            fontFamily: bs.fontFamily,
                            hasCdn: links.some(h => h.includes('fonts.googleapis.com') || h.includes('fonts.gstatic.com') || h.includes('cdn')),
                            themeColor: metaTheme ? metaTheme.getAttribute('content') : null,
                            hasPalettePick: document.querySelectorAll('.pick').length,
                        };
                    }""")
                    assert tokens["brandSub"] == "local-first · user-0"
                    assert tokens["bg"] == "rgb(20, 22, 29)"
                    assert tokens["color"] == "rgb(236, 238, 243)"
                    assert "Be Vietnam Pro" in tokens["fontFamily"]
                    assert not tokens["hasCdn"]
                    assert tokens["themeColor"].lower() == "#14161d"
                    assert tokens["hasPalettePick"] == 0

                    # Floating bottom pill dock on >=900px (NO left sidebar)
                    dock_info = page.evaluate("""() => {
                        const nav = document.querySelector('.bottom-nav');
                        const main = document.querySelector('.main-container');
                        const items = Array.from(document.querySelectorAll('.nav-item'));
                        const ns = window.getComputedStyle(nav);
                        const nr = nav.getBoundingClientRect();
                        const mr = main.getBoundingClientRect();
                        const ind = document.getElementById('navIndicator');
                        const cs = window.getComputedStyle(ind);
                        const homeBtn = document.querySelector('.nav-item-home');
                        const hr = homeBtn.getBoundingClientRect();
                        return {
                            position: ns.position,
                            navRect: { x: nr.x, y: nr.y, width: nr.width, height: nr.height, bottom: nr.bottom },
                            mainRect: { x: mr.x, width: mr.width },
                            items: items.map(el => ({
                                tab: el.dataset.tab,
                                text: el.innerText.trim(),
                                x: el.getBoundingClientRect().x,
                            })),
                            homeTop: hr.top,
                            navTop: nr.top,
                            transitionProp: cs.transitionProperty,
                            styleAttr: ind.getAttribute('style') || '',
                            overflow: document.documentElement.scrollWidth > window.innerWidth,
                        };
                    }""")
                    assert dock_info["position"] == "fixed"
                    assert dock_info["navRect"]["bottom"] >= vh - 40
                    assert dock_info["navRect"]["height"] < 120
                    assert dock_info["navRect"]["x"] > 0
                    assert dock_info["mainRect"]["x"] < 120
                    assert not dock_info["overflow"], f"Horizontal overflow at {vw}px"

                    assert [i["tab"] for i in dock_info["items"]] == ["profile", "home", "path", "notes"]
                    assert [i["text"] for i in dock_info["items"]] == [
                        "Cá nhân", "Trang chủ", "Luyện tập", "Ghi chú"
                    ]
                    xs = [i["x"] for i in dock_info["items"]]
                    assert xs == sorted(xs) and len(set(xs)) == 4
                    assert dock_info["homeTop"] < dock_info["navTop"]  # raised centre circle
                    assert "translateX" in dock_info["styleAttr"]
                    for forbidden in ("width", "height", "top", "left", "margin", "padding"):
                        assert forbidden not in dock_info["transitionProp"]

                    # Topbar controls (desktop mockup order: Cài đặt, Tiến độ, U0)
                    topbar_text = page.locator(".topbar").inner_text()
                    for expected in ("Cài đặt", "Tiến độ", "U0"):
                        assert expected in topbar_text
                    assert page.locator("#accountTriggerBtn").is_visible()

                    # Home 2-column layout (~26% left / ~74% right) + 3-column subject grid
                    home_info = page.evaluate("""() => {
                        const layout = document.querySelector('#page-home .home-layout').getBoundingClientRect();
                        const aside = document.querySelector('#page-home .home-sidebar').getBoundingClientRect();
                        const right = document.querySelector('#page-home .home-main').getBoundingClientRect();
                        const cards = Array.from(document.querySelectorAll('#subjectGrid .subject-tile'));
                        const addTile = document.querySelector('#subjectGrid .add-tile');
                        const days = document.querySelectorAll('#streakWeekDays .day-circle');
                        return {
                            asideRatio: aside.width / layout.width,
                            rightRatio: right.width / layout.width,
                            asideLeftOfRight: aside.right <= right.left + 2,
                            asideText: document.querySelector('#page-home .home-sidebar').innerText,
                            daysCount: days.length,
                            hasSearch: !!document.getElementById('subjectSearchInput'),
                            hasFilter: !!document.getElementById('subjectFilterSelect'),
                            cardTops: cards.slice(0, 3).map(c => Math.round(c.getBoundingClientRect().top)),
                            fourthTop: cards[3] ? Math.round(cards[3].getBoundingClientRect().top) : null,
                            firstCardText: cards[0] ? cards[0].innerText : '',
                            addTileText: addTile ? addTile.innerText : '',
                        };
                    }""")
                    assert 0.22 <= home_info["asideRatio"] <= 0.30, home_info["asideRatio"]
                    assert home_info["rightRatio"] >= 0.68, home_info["rightRatio"]
                    assert home_info["asideLeftOfRight"]
                    assert "Kho môn học" in home_info["asideText"]
                    assert "Thêm môn học" in home_info["asideText"]
                    assert "Chuỗi học" in home_info["asideText"]
                    assert home_info["daysCount"] == 7
                    assert home_info["hasSearch"] and home_info["hasFilter"]
                    assert len(set(home_info["cardTops"])) == 1  # 3 cards on row 1
                    assert home_info["fourthTop"] > home_info["cardTops"][0]
                    assert "Tài liệu" in home_info["firstCardText"]
                    assert "Học" in home_info["firstCardText"]
                    assert "Thêm môn học mới" in home_info["addTileText"]

                    # "Cá nhân" tab shows level/EXP
                    page.click('.nav-item[data-tab="profile"]')
                    page.wait_for_timeout(150)
                    profile_text = page.locator("#page-profile").inner_text()
                    assert "Level" in profile_text
                    assert "EXP" in profile_text
                    assert "Chưa làm" not in profile_text

                    assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")

                    page.click('.nav-item[data-tab="home"]')
                    page.wait_for_timeout(150)

                    # Dock never covers content when scrolled to bottom
                    scroll_ok = page.evaluate("""() => {
                        window.scrollTo(0, document.documentElement.scrollHeight);
                        const navRect = document.querySelector('.bottom-nav').getBoundingClientRect();
                        const gridRect = document.querySelector('#subjectGrid').getBoundingClientRect();
                        const goal = document.querySelector('.streak-goal').getBoundingClientRect();
                        return {
                            grid: gridRect.bottom <= navRect.top,
                            streakCard: goal.right <= navRect.left || goal.bottom <= navRect.top,
                        };
                    }""")
                    assert scroll_ok == {"grid": True, "streakCard": True}, f"{vw}px: dock covers content: {scroll_ok}"

                    assert len(errors) == 0, f"Console/page errors at {vw}px: {errors}"
                finally:
                    ctx.close()
        finally:
            browser.close()


def test_mobile_390_compact_cards_topbar_and_dock(live_server):
    token = get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = None
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            page.evaluate(FIRST_SYNC)  # while it runs, its button shows in the bar too
            _seed_subjects(page, 3)

            page.evaluate("""() => {
                state.today_mood = 'hyped';
                renderTopbar();
            }""")
            page.wait_for_timeout(100)

            mobile = page.evaluate("""() => {
                const topbar = document.querySelector('.topbar').getBoundingClientRect();
                const controls = Array.from(document.querySelectorAll('.topbar button'))
                    .filter(el => window.getComputedStyle(el).display !== 'none');
                const dock = document.querySelector('.bottom-nav').getBoundingClientRect();
                const cards = Array.from(document.querySelectorAll('#subjectGrid .subject-tile'));
                return {
                    overflow: document.documentElement.scrollWidth > window.innerWidth,
                    topbarBottom: topbar.bottom,
                    controls: controls.map(el => {
                        const r = el.getBoundingClientRect();
                        return { id: el.id || el.className, left: r.left, right: r.right, top: r.top, bottom: r.bottom, height: r.height, width: r.width };
                    }),
                    dockLeft: dock.left,
                    dockRight: dock.right,
                    dockBottom: dock.bottom,
                    row1Tops: cards.slice(0, 2).map(c => Math.round(c.getBoundingClientRect().top)),
                    card3Top: cards[2] ? Math.round(cards[2].getBoundingClientRect().top) : null,
                    searchVisible: document.getElementById('subjectSearchInput').getBoundingClientRect().width > 120,
                };
            }""")
            assert not mobile["overflow"], "Horizontal overflow at 390px"
            assert [c["id"] for c in mobile["controls"]] == ["brand", "accountTriggerBtn"]
            for ctrl in mobile["controls"]:
                assert ctrl["left"] >= 8, f"{ctrl['id']} left={ctrl['left']} < 8"
                assert ctrl["right"] <= 390 - 8, f"{ctrl['id']} right={ctrl['right']} > 382"
                assert ctrl["top"] >= 0 and ctrl["bottom"] <= mobile["topbarBottom"] + 1
                assert ctrl["height"] >= 44, f"{ctrl['id']} height={ctrl['height']} < 44"
                assert ctrl["width"] >= 44, f"{ctrl['id']} width={ctrl['width']} < 44"
            assert mobile["dockLeft"] >= 0 and mobile["dockRight"] <= 390
            assert mobile["dockBottom"] <= 844
            assert mobile["row1Tops"][1] > mobile["row1Tops"][0]  # 1-column stacked cards (mau-home)
            assert mobile["card3Top"] > mobile["row1Tops"][1]
            assert mobile["searchVisible"]
            assert len(errors) == 0, f"Console/page errors at 390px: {errors}"
        finally:
            if ctx is not None:
                ctx.close()
            browser.close()


def test_reduced_motion_and_the_gear_opens_the_study_settings(live_server):
    token = get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = None
        try:
            ctx, page, errors = _open_authed_page(
                browser, live_server, token, 1280, 800, reduced_motion="reduce"
            )

            durations = page.evaluate("""() => {
                const ind = document.getElementById('navIndicator');
                const pg = document.querySelector('.page.active');
                return {
                    indTransition: window.getComputedStyle(ind).transitionDuration,
                    pageAnim: window.getComputedStyle(pg).animationDuration,
                };
            }""")
            assert durations["indTransition"] in ("0.00001s", "0s", "1e-05s"), durations
            assert durations["pageAnim"] in ("0.00001s", "0s", "1e-05s"), durations

            # The gear opens the study settings, the only settings there are
            page.click("#settingsTriggerBtn")
            page.wait_for_selector("#settingsModal:not(.hidden)")
            expect(page.locator("#settingDailyLimit")).to_be_visible()

            assert len(errors) == 0
        finally:
            if ctx is not None:
                ctx.close()
            browser.close()
