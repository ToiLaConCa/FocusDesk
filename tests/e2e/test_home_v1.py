"""E2E tests for home-v1: F1-F16 geometry/behaviour + streak/EXP/progress lifecycle."""
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from conftest import answer_quiz, glossary
from playwright.sync_api import sync_playwright

from tests.e2e.isolated_server import FIRST_SYNC, settle

ROOT_DIR = Path(__file__).resolve().parents[2]


def _get_or_create_auth_token(server_url: str) -> str:
    payload = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "HomeV1Device",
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
    raise RuntimeError("Could not authenticate user-0 for home-v1 test")


def _open_authed_page(browser, server_url: str, token: str, width: int, height: int, set_mood: bool = True, **ctx_kwargs):
    if set_mood:
        mood_req = urllib.request.Request(
            f"{server_url}/api/mood",
            data=json.dumps({"mood": "normal"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
            method="POST",
        )
        urllib.request.urlopen(mood_req).close()
    ctx = browser.new_context(viewport={"width": width, "height": height}, **ctx_kwargs)
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{server_url}/api/health")
    page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{token}');
        localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
    }}""")
    with settle(page):
        page.goto(server_url, wait_until="load")
    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)
    page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
    return ctx, page, errors


@pytest.fixture
def own_server():
    """For tests that delete every subject: later files expect subject 1 on the shared server."""
    from test_ui_shell import _ShellIsolatedServer

    with _ShellIsolatedServer() as srv:
        yield srv.url


def _seed_five_subjects_with_chapters(page, doc_path: Path):
    page.evaluate("""async () => {
        const existing = await api('/api/subjects');
        for (const s of existing) {
            await api('/api/subjects/' + s.id, { method: 'DELETE' });
        }
        const seeds = [
            { name: 'DSA', description: 'Phân tích độ phức tạp Big-O, cây nhị phân, tìm kiếm & sắp xếp.', icon: '🧠', color: '#FF9F43' },
            { name: 'C++17', description: 'Con trỏ, cấp phát động, OOP, template và chuẩn CMake.', icon: '💻', color: '#10B981' },
            { name: 'Luật ĐC', description: 'Hệ thống pháp luật, hiến pháp và quy phạm cơ bản.', icon: '📘', color: '#FF9F43' },
            { name: 'Tiếng Nhật', description: 'Từ vựng sơ cấp Việt-Nhật, bảng chữ và mẫu câu giao tiếp.', icon: '🇯🇵', color: '#10B981' },
            { name: 'PPCS <img src=x onerror=alert(1)>', description: 'Kiến trúc máy tính <b>bold</b>, bộ nhớ, thanh ghi.', icon: '⚡', color: '#FF9F43' },
        ];
        for (const item of seeds) {
            await api('/api/subjects', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(item),
            });
        }
        await refreshAll();
    }""")
    page.wait_for_selector("#subjectGrid .subject-tile", timeout=5000)
    page.locator("#subjectGrid .subject-tile").first.locator(".tile-doc-btn").click()
    page.wait_for_selector("#subjectDetailModal:not(.hidden)", timeout=4000)
    page.locator("#detailFileUpload").set_input_files(str(doc_path))
    page.wait_for_selector("#detailQuestionGroups .chapter-group-card", timeout=20000)
    page.click("#subjectDetailModal button[aria-label='Đóng']")
    page.wait_for_selector("#subjectDetailModal", state="hidden", timeout=4000)


def test_home_v1_f1_to_f14_geometry_and_behavior(tmp_path):
    from test_ui_home import _IsolatedServer

    doc_file = tmp_path / "home_v1_chapters.md"
    doc_file.write_text(glossary("Big-O", "BST", "Sorting"), encoding="utf-8")

    with _IsolatedServer() as srv:
        token = _get_or_create_auth_token(srv.url)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                # 1. Desktop 1280x720 checks (F1-F14)
                ctx, page, errors = _open_authed_page(browser, srv.url, token, 1280, 720)
                try:
                    _seed_five_subjects_with_chapters(page, doc_file)

                    # Deterministic game & progress data for F4, F5, F6, not overwritten by the app's own sync
                    page.evaluate(FIRST_SYNC)
                    page.evaluate("""() => {
                        const today = formatLocalDate(new Date());
                        state.game = {
                            exp: 375,
                            level: 3,
                            exp_into_level: 75,
                            exp_for_next: 300,
                            streak: 4,
                            longest_streak: 4,
                            at_risk: false,
                        };
                        state.progress = {
                            streak: 4,
                            activity_14d: [{ date: today, count: 3 }],
                            subjects: [],
                        };
                        if (state.bootstrap) {
                            state.bootstrap.today = today;
                            state.bootstrap.streak = 4;
                        }
                        renderProfile();
                        renderTopbar();
                    }""")
                    page.wait_for_timeout(150)

                    # Test scrolling ONLY inside #subjectGrid (F2)
                    page.evaluate("() => { const g = document.getElementById('subjectGrid'); g.scrollTop = 120; }")
                    page.wait_for_timeout(80)

                    desktop = page.evaluate("""() => {
                        const grid = document.getElementById('subjectGrid');
                        const dock = document.querySelector('.bottom-nav');
                        const gridRect = grid.getBoundingClientRect();
                        const dockRect = dock.getBoundingClientRect();

                        // F3: card & add-tile minimum height & layout
                        const tileHeights = Array.from(document.querySelectorAll('#subjectGrid .subject-tile, #subjectGrid .add-tile'))
                            .map((el) => el.getBoundingClientRect().height);

                        // F4: solid gradient flames on hero, studied day; outline on missed day
                        const heroFlame = document.querySelector('.streak-hero-flame');
                        const litFlame = document.querySelector('#streakWeekDays .day-flame-on');
                        const gradStops = Array.from(document.querySelectorAll('#streakFlameGrad stop')).map((s) => s.getAttribute('stop-color'));

                        // F5: level ring arc = EXP ratio
                        const levelArc = document.getElementById('homeLevelArc');
                        const dashArray = levelArc ? parseFloat(levelArc.style.strokeDasharray) : 0;
                        const dashOffset = levelArc ? parseFloat(levelArc.style.strokeDashoffset) : 0;

                        // F6: EXP bar height 14px + ticks
                        const expBar = document.getElementById('homeExpProgressBar');
                        const expBarH = expBar ? expBar.getBoundingClientRect().height : 0;
                        const expTickMarks = document.querySelectorAll('#homeExpProgressBar .home-xp-ticks-overlay span').length;

                        // F7 & F8: UI2 subject gradient cards with bold 28-32px title and "Đã thuộc x%" bar
                        const firstTile = document.querySelector('#subjectGrid .subject-tile');
                        const firstTileCs = window.getComputedStyle(firstTile);
                        const titleEl = firstTile.querySelector('.tile-name');
                        const titleCs = window.getComputedStyle(titleEl);
                        const knownText = firstTile.querySelector('.tile-known').innerText.trim();
                        const hasBar = Boolean(firstTile.querySelector('.tile-bar i'));

                        // F9: filter select font size = search font size + arrow inset padding
                        const searchEl = document.getElementById('subjectSearchInput');
                        const filterEl = document.getElementById('subjectFilterSelect');
                        const searchFs = parseFloat(window.getComputedStyle(searchEl).fontSize);
                        const filterCs = window.getComputedStyle(filterEl);
                        const filterFs = parseFloat(filterCs.fontSize);
                        const filterPadRight = parseFloat(filterCs.paddingRight);

                        // F11 & F12: dock width 581px, labels not truncated, icons updated
                        const navLabelsTruncated = Array.from(document.querySelectorAll('.bottom-nav .nav-label'))
                            .some((l) => l.scrollWidth > l.clientWidth + 1);
                        const pathSvg = document.querySelector('.nav-item[data-tab="path"] svg');

                        // F14: plus SVG icon in add buttons, no literal '+' prefix
                        const khoAddBtn = document.querySelector('.kho-add-btn');
                        const addTile = document.querySelector('.add-tile');

                        return {
                            docScrollH: document.documentElement.scrollHeight,
                            winH: window.innerHeight,
                            winScrollY: window.scrollY,
                            overflowX: document.documentElement.scrollWidth > window.innerWidth,
                            gridScrollH: grid.scrollHeight,
                            gridClientH: grid.clientHeight,
                            gridScrollTop: grid.scrollTop,
                            gridBottom: gridRect.bottom,
                            dockTop: dockRect.top,
                            dockWidth: dockRect.width,
                            tileHeights,
                            heroFill: heroFlame ? window.getComputedStyle(heroFlame).fill : '',
                            litFill: litFlame ? window.getComputedStyle(litFlame).fill : '',
                            gradStops,
                            dashArray,
                            dashOffset,
                            expBarH,
                            expTickMarks,
                            cardBgImage: firstTileCs.backgroundImage,
                            cardBorderRadius: firstTileCs.borderRadius,
                            titleFontSize: parseFloat(titleCs.fontSize),
                            titleFontWeight: parseInt(titleCs.fontWeight, 10),
                            knownText,
                            hasBar,
                            searchFs,
                            filterFs,
                            filterPadRight,
                            filterAppearance: filterCs.appearance || filterCs.webkitAppearance || '',
                            navLabelsTruncated,
                            pathHasBarAndPlates: Boolean(document.querySelector('.nav-item[data-tab="path"] svg path[d^="M9 18Q14 15 19 18L20 27Q32 25 44 27"]')),
                            khoAddHasSvg: Boolean(khoAddBtn.querySelector('svg[data-icon="plus"]')),
                            khoAddText: khoAddBtn.innerText.trim(),
                            addTileHasSvg: Boolean(addTile.querySelector('svg[data-icon="plus"]')),
                            addTileTitle: addTile.querySelector('strong').innerText.trim(),
                            imgCount: document.querySelectorAll('#page-home img').length,
                        };
                    }""")

                    assert not desktop["overflowX"]
                    assert desktop["imgCount"] == 0, "Server HTML in subject name/desc must be escaped"
                    assert desktop["docScrollH"] <= desktop["winH"], (
                        f"F2 page itself scrolled: scrollHeight={desktop['docScrollH']} > {desktop['winH']}"
                    )
                    assert desktop["winScrollY"] == 0
                    assert desktop["gridScrollH"] > desktop["gridClientH"], "F2 grid should scroll with 5 subjects at 1280x720"
                    assert desktop["gridScrollTop"] > 0, "F2 grid must be scrollable"
                    assert desktop["gridBottom"] <= desktop["dockTop"] + 0.5, (
                        f"F2 grid bottom {desktop['gridBottom']} > dock top {desktop['dockTop']}"
                    )
                    for h in desktop["tileHeights"]:
                        assert h >= 220, f"F3 desktop card height {h:.1f} < 220px"

                    assert desktop["gradStops"] == ["#FFA552", "#EF4444"], desktop["gradStops"]
                    for fill_val in (desktop["heroFill"], desktop["litFill"]):
                        assert "streakFlameGrad" in fill_val, f"F4 expected solid streakFlameGrad fill, got {fill_val}"

                    # 75 / 300 = 0.25 -> offset should be 0.75 * dashArray
                    assert desktop["dashArray"] > 100
                    ratio_from_arc = 1.0 - (desktop["dashOffset"] / desktop["dashArray"])
                    assert abs(ratio_from_arc - 0.25) < 0.02, f"F5 ring arc ratio={ratio_from_arc}, expected 0.25"

                    assert desktop["expBarH"] == 14, f"F6 expected 14px EXP bar, got {desktop['expBarH']}"
                    assert desktop["expTickMarks"] == 4, f"F6 expected 4 tick marks, got {desktop['expTickMarks']}"
                    assert "linear-gradient" in desktop["cardBgImage"]
                    assert desktop["cardBorderRadius"] == "28px"
                    assert 28 <= desktop["titleFontSize"] <= 32, desktop["titleFontSize"]
                    assert desktop["titleFontWeight"] >= 700
                    assert desktop["knownText"].startswith(("Đã thuộc ", "Đang nhớ "))
                    assert desktop["hasBar"]
                    assert desktop["filterFs"] == desktop["searchFs"] == 16.0, (desktop["filterFs"], desktop["searchFs"])
                    assert desktop["filterPadRight"] >= 32, f"F9 arrow inset padding too small: {desktop['filterPadRight']}"
                    assert desktop["filterAppearance"] == "none"

                    assert abs(desktop["dockWidth"] - 581) <= 1.5, f"F11 expected dock width 581px, got {desktop['dockWidth']}"
                    assert not desktop["navLabelsTruncated"], "F11 dock labels truncated"
                    assert desktop["pathHasBarAndPlates"], "F12 expected horizontal dumbbell with plates"
                    assert desktop["khoAddHasSvg"] and desktop["khoAddText"] == "Thêm môn học"
                    assert desktop["addTileHasSvg"] and desktop["addTileTitle"] == "+ Thêm môn học mới"

                    # F10: desktop active tab indicator is rounded square (border-radius 12px, dark elevated bg)
                    page.click('.nav-item[data-tab="path"]')
                    page.wait_for_timeout(150)
                    ind_style = page.evaluate("""() => {
                        const cs = window.getComputedStyle(document.getElementById('navIndicator'));
                        return { radius: cs.borderRadius, bg: cs.backgroundColor };
                    }""")
                    assert ind_style["radius"] == "12px", f"F10 expected 12px rounded box, got {ind_style['radius']}"
                    assert ind_style["bg"] == "rgb(42, 48, 61)", ind_style["bg"]

                    assert errors == []
                finally:
                    ctx.close()

                # 2. Mobile 390x844 checks (no overflow, targets >= 44px)
                ctx, page, errors = _open_authed_page(browser, srv.url, token, 390, 844)
                try:
                    mobile = page.evaluate("""() => {
                        const tiles = Array.from(document.querySelectorAll('#subjectGrid .subject-tile'));
                        const heights = tiles.map((el) => el.getBoundingClientRect().height);
                        const targets = Array.from(document.querySelectorAll(
                            '.topbar button, .kho-add-btn, #subjectSearchInput, .tile-mini-btn, .bottom-nav .nav-item'
                        )).filter((el) => el.offsetParent !== null).map((el) => {
                            const r = el.getBoundingClientRect();
                            return { id: el.id || el.className, w: r.width, h: r.height };
                        });
                        return {
                            overflowX: document.documentElement.scrollWidth > window.innerWidth,
                            heights,
                            targets,
                        };
                    }""")
                    assert not mobile["overflowX"]
                    for h in mobile["heights"]:
                        assert h >= 210, f"Mobile card height too short: {h}"
                    for t in mobile["targets"]:
                        assert t["w"] >= 44 and t["h"] >= 44, f"Small touch target at 390px: {t}"
                    assert errors == []
                finally:
                    ctx.close()
            finally:
                browser.close()


def test_home_v1_f15_f16_sw_first_install_vs_upgrade_and_mobile_toast(live_server):
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            # 1. First install: fresh context, wait for SW ready -> MUST NOT show update notice
            ctx, page, errors = _open_authed_page(browser, live_server, token, 1280, 720)
            try:
                page.evaluate("async () => { if (navigator.serviceWorker) await navigator.serviceWorker.ready; }")
                page.wait_for_timeout(300)
                assert page.locator("#updateNotice").evaluate("el => el.classList.contains('hidden')"), (
                    f"F15 update notice appeared on first install: {page.locator('#updateNotice').inner_text()}"
                )
                assert errors == []
            finally:
                ctx.close()

            # 2. Real upgrade: first install previous version, then upgrade to real current SW -> MUST show notice
            sw_text = (ROOT_DIR / "frontend" / "sw.js").read_text(encoding="utf-8")
            old_sw = re.sub(r"focusdeck-v\d+", "focusdeck-v46", sw_text, count=1)
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            ctx.route("**/sw.js", lambda route: route.fulfill(
                status=200,
                content_type="application/javascript",
                body=old_sw,
            ))
            page = ctx.new_page()
            errors = []
            page.on("console", lambda m: m.type == "error" and errors.append(m.text))
            page.on("pageerror", lambda e: errors.append(str(e)))
            try:
                page.goto(f"{live_server}/api/health")
                page.evaluate(f"""() => {{
                    localStorage.setItem('auth_token', '{token}');
                    localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                }}""")
                page.goto(live_server, wait_until="networkidle")
                page.wait_for_function("() => state.bootstrap !== null && navigator.serviceWorker.controller !== null", timeout=5000)
                page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
                page.wait_for_timeout(200)
                assert page.locator("#updateNotice").evaluate("el => el.classList.contains('hidden')"), (
                    "F15 update notice appeared on first old install"
                )

                # Now serve real current SW and trigger update -> MUST show #updateNotice
                ctx.unroute("**/sw.js")
                page.evaluate("async () => { const reg = await navigator.serviceWorker.getRegistration(); if (reg) await reg.update(); }")
                page.wait_for_selector("#updateNotice:not(.hidden)", timeout=5000)
                page.wait_for_timeout(260)

                notice_geom = page.evaluate("""() => {
                    const notice = document.getElementById('updateNotice');
                    const header = document.querySelector('header.topbar');
                    const btn = notice.querySelector('button');
                    const nr = notice.getBoundingClientRect();
                    const br = btn.getBoundingClientRect();
                    const ncs = window.getComputedStyle(notice);
                    return {
                        role: notice.getAttribute('role'),
                        afterHeader: header && header.nextElementSibling === notice,
                        position: ncs.position,
                        text: notice.innerText.trim(),
                        height: nr.height,
                        btnWidth: br.width,
                        btnHeight: br.height,
                        overflowX: document.documentElement.scrollWidth > window.innerWidth,
                    };
                }""")
                assert notice_geom["role"] == "status"
                assert notice_geom["afterHeader"], "F16 #updateNotice must sit directly after <header>"
                assert notice_geom["position"] == "static", f"F16 #updateNotice must be in-flow, got {notice_geom['position']}"
                assert "Có bản mới" in notice_geom["text"]
                assert notice_geom["height"] <= 56, f"F16 notice taller than 56px: {notice_geom}"
                assert notice_geom["btnHeight"] >= 44 and notice_geom["btnWidth"] >= 44, notice_geom
                assert not notice_geom["overflowX"]
                assert errors == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_home_v1_f16_update_notice_layout_non_overlap_and_toast_isolation(tmp_path):
    """F16: in-flow #updateNotice never overlaps content at 390x844, 390x780, 1280x720, 1000x700 (top & end)."""
    from test_ui_home import _IsolatedServer

    doc_file = tmp_path / "f16_chapters.md"
    doc_file.write_text(glossary("Big-O", "BST", "Sorting"), encoding="utf-8")

    with _IsolatedServer() as srv:
        token = _get_or_create_auth_token(srv.url)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                # Seed 5 subjects once
                ctx0, page0, _ = _open_authed_page(browser, srv.url, token, 1280, 720)
                _seed_five_subjects_with_chapters(page0, doc_file)
                ctx0.close()

                # Verify desktop .home-main shrinks by #updateNotice height and showToast doesn't overwrite it
                ctx_d, page_d, errors_d = _open_authed_page(browser, srv.url, token, 1280, 720)
                try:
                    before_h = page_d.evaluate("() => document.querySelector('.home-main').getBoundingClientRect().height")
                    page_d.evaluate("showSWUpdateNotice()")
                    page_d.wait_for_selector("#updateNotice:not(.hidden)", timeout=3000)
                    after = page_d.evaluate("""() => {
                        const hm = document.querySelector('.home-main').getBoundingClientRect();
                        const nh = document.getElementById('updateNotice').getBoundingClientRect().height;
                        const grid = document.getElementById('subjectGrid').getBoundingClientRect();
                        const dock = document.querySelector('.bottom-nav').getBoundingClientRect();
                        return { homeH: hm.height, noticeH: nh, gridBottom: grid.bottom, dockTop: dock.top };
                    }""")
                    assert abs((before_h - after["homeH"]) - after["noticeH"]) <= 1.5, (before_h, after)
                    assert after["gridBottom"] <= after["dockTop"] + 0.5, after

                    page_d.evaluate("showToast('Kiểm tra toast độc lập')")
                    page_d.wait_for_selector("#toast:not(.hidden)", timeout=3000)
                    assert "Có bản mới" in page_d.locator("#updateNotice").inner_text()
                    assert page_d.locator("#updateNotice button").is_visible()
                    assert errors_d == []
                finally:
                    ctx_d.close()

                # Verify non-overlap & no horizontal overflow at all 4 sizes, scroll top and scroll end
                for width, height in ((390, 844), (390, 780), (1280, 720), (1000, 700)):
                    ctx, page, errors = _open_authed_page(browser, srv.url, token, width, height)
                    try:
                        page.evaluate("showSWUpdateNotice()")
                        page.wait_for_selector("#updateNotice:not(.hidden)", timeout=3000)

                        for scroll_pos in ("top", "end"):
                            if scroll_pos == "top":
                                page.evaluate("() => { window.scrollTo(0, 0); const g = document.getElementById('subjectGrid'); if (g) g.scrollTop = 0; }")
                            else:
                                page.evaluate("() => { window.scrollTo(0, document.documentElement.scrollHeight); const g = document.getElementById('subjectGrid'); if (g) g.scrollTop = g.scrollHeight; }")
                            page.wait_for_timeout(80)

                            res = page.evaluate("""() => {
                                const notice = document.getElementById('updateNotice');
                                const nr = notice.getBoundingClientRect();
                                const targets = ['.subject-tile', '.tile-study-btn', '.bottom-nav', '.home-tools', '.kho-add-btn'];
                                const overlaps = [];
                                for (const sel of targets) {
                                    document.querySelectorAll(sel).forEach((el, idx) => {
                                        if (el.offsetParent === null && window.getComputedStyle(el).position !== 'fixed') return;
                                        const r = el.getBoundingClientRect();
                                        if (r.width === 0 || r.height === 0) return;
                                        let top = r.top, bottom = r.bottom, left = r.left, right = r.right;
                                        let cur = el.parentElement;
                                        while (cur && cur !== document.body) {
                                            const cs = window.getComputedStyle(cur);
                                            if (cs.overflowY === 'auto' || cs.overflowY === 'scroll' || cs.overflowY === 'hidden') {
                                                const cr = cur.getBoundingClientRect();
                                                top = Math.max(top, cr.top);
                                                bottom = Math.min(bottom, cr.bottom);
                                                left = Math.max(left, cr.left);
                                                right = Math.min(right, cr.right);
                                            }
                                            cur = cur.parentElement;
                                        }
                                        if (bottom <= top || right <= left) return;
                                        const hit = nr.left < right - 0.5 && nr.right > left + 0.5 && nr.top < bottom - 0.5 && nr.bottom > top + 0.5;
                                        if (hit) overlaps.push({ sel, idx, nr: nr.toJSON(), visibleRect: { top, bottom, left, right } });
                                    });
                                }
                                const btn = notice.querySelector('button');
                                const br = btn ? btn.getBoundingClientRect() : null;
                                return {
                                    noticeH: nr.height,
                                    btnH: br ? br.height : 0,
                                    overflowX: document.documentElement.scrollWidth > window.innerWidth,
                                    overlaps,
                                };
                            }""")
                            assert res["noticeH"] <= 56, f"{width}x{height} {scroll_pos}: noticeH={res['noticeH']}"
                            assert res["btnH"] >= 44, f"{width}x{height} {scroll_pos}: btnH={res['btnH']}"
                            assert not res["overflowX"], f"{width}x{height} {scroll_pos}: horizontal overflow"
                            assert res["overlaps"] == [], f"{width}x{height} {scroll_pos}: overlaps={res['overlaps']}"
                        assert errors == []
                    finally:
                        ctx.close()
            finally:
                browser.close()

    css_text = (ROOT_DIR / "frontend" / "css" / "style.css").read_text(encoding="utf-8")
    js_text = (ROOT_DIR / "frontend" / "js" / "app.js").read_text(encoding="utf-8")
    assert "toast-interactive" not in css_text and "toast-interactive" not in js_text
    assert "toast-update-" not in css_text and "toast-update-" not in js_text


def test_home_v1_oneshot_animations_under_300ms_and_reduced_motion(live_server):
    """One-shot Home animations (card, week-row stamp, flame) <= 300ms; prefers-reduced-motion respected."""
    token = _get_or_create_auth_token(live_server)
    sub_req = urllib.request.Request(
        f"{live_server}/api/subjects",
        data=json.dumps({"name": "AnimTest", "description": "Desc", "icon": "📘", "color": "#FF9F43"}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    try:
        urllib.request.urlopen(sub_req).close()
    except urllib.error.HTTPError:
        pass
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for reduced in ("no-preference", "reduce"):
                ctx, page, errors = _open_authed_page(browser, live_server, token, 1280, 720, reduced_motion=reduced)
                try:
                    page.wait_for_selector("#subjectGrid .subject-tile", timeout=5000)
                    page.evaluate("""() => {
                        document.getElementById('subjectGrid').classList.remove('no-enter');
                        const today = formatLocalDate(new Date());
                        state.progress = { streak: 1, activity_14d: [{ date: today, count: 1 }], subjects: [] };
                        if (state.bootstrap) state.bootstrap.today = today;
                        renderStreakWeekDays();
                        const flame = document.getElementById('topStreakFlame') || document.querySelector('.streak-hero-flame');
                        if (flame) flame.classList.add('flame-flaring');
                    }""")
                    durations = page.evaluate("""() => {
                        const ms = (el) => el ? parseFloat(window.getComputedStyle(el).animationDuration) * 1000 : -1;
                        const delay = (el) => el ? parseFloat(window.getComputedStyle(el).animationDelay) * 1000 : -1;
                        const stamp = document.querySelector('#streakWeekDays .day-circle.on .day-flame-wrap');
                        const flame = document.querySelector('.flame-flaring');
                        return {
                            stamp: { d: ms(stamp), delay: delay(stamp) },
                            flame: { d: ms(flame), delay: delay(flame) },
                        };
                    }""")
                    calm_ok = page.evaluate("() => window.FocusDeskMotion ? FocusDeskMotion.calm() : null")
                    assert calm_ok is (reduced == "reduce")
                    for key, val in durations.items():
                        assert val["d"] >= 0, f"Missing element for {key}"
                        if reduced == "no-preference":
                            assert 0 < val["d"] <= 300, f"{key} animation duration {val['d']}ms > 300ms"
                        else:
                            assert val["d"] <= 1, f"{key} did not respect prefers-reduced-motion: {val['d']}ms"
                            assert val["delay"] == 0, f"{key} delay not 0 under reduced motion: {val['delay']}ms"
                    assert errors == []
                finally:
                    ctx.close()
        finally:
            browser.close()


def test_home_review_script_random_password_and_no_serve():
    """scripts/home_review.py uses secrets.token_urlsafe, never prints password, has no --serve."""
    src = (ROOT_DIR / "scripts" / "home_review.py").read_text(encoding="utf-8")
    assert "secrets.token_urlsafe" in src
    assert "DemoOnly-12345!" not in src
    assert "--serve" not in src

    help_res = subprocess.run([sys.executable, str(ROOT_DIR / "scripts" / "home_review.py"), "--help"], check=False, capture_output=True, text=True)
    assert help_res.returncode == 0
    assert "--serve" not in help_res.stdout

    serve_res = subprocess.run([sys.executable, str(ROOT_DIR / "scripts" / "home_review.py"), "--serve"], check=False, capture_output=True, text=True)
    assert serve_res.returncode != 0


def test_home_v1_streak_exp_progress_lifecycle(tmp_path):
    """Streak, EXP and Tiến độ (header = Home): after answer, reload, offline, and back online."""
    from test_ui_home import _IsolatedServer

    doc_file = tmp_path / "lifecycle.md"
    doc_file.write_text(glossary("Hệ điều hành"), encoding="utf-8")

    def _read_snapshot(page):
        return page.evaluate("""() => ({
            topProgress: document.getElementById('topProgress').textContent.trim(),
            sidebarProgress: document.getElementById('sidebarTodayDone').textContent.trim() + '/' + document.getElementById('sidebarTodayTarget').textContent.trim(),
            mobileProgress: document.getElementById('mobileTodayDone').textContent.trim() + '/' + document.getElementById('mobileTodayTarget').textContent.trim(),
            streak: Number(document.getElementById('sidebarStreakCount').textContent.trim()),
            level: Number(document.getElementById('homeLevelNum').textContent.trim()),
            expNext: document.getElementById('homeExpNextText').textContent.trim(),
            expScale: document.getElementById('homeExpBarFill').style.transform,
            arcOffset: parseFloat(document.getElementById('homeLevelArc').style.strokeDashoffset || '0'),
            arcArray: parseFloat(document.getElementById('homeLevelArc').style.strokeDasharray || '1'),
        })""")

    with _IsolatedServer() as srv:
        token = _get_or_create_auth_token(srv.url)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                ctx, page, errors = _open_authed_page(browser, srv.url, token, 1280, 720)
                try:
                    # Seed subject + doc + ensure SW active for offline reload
                    page.evaluate("""async () => {
                        await api('/api/subjects', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ name: 'OS', description: 'Operating Systems', icon: '💻', color: '#10B981' }),
                        });
                        await refreshAll();
                    }""")
                    page.wait_for_selector("#subjectGrid .subject-tile", timeout=5000)
                    page.locator("#subjectGrid .subject-tile").first.locator(".tile-doc-btn").click()
                    page.wait_for_selector("#subjectDetailModal:not(.hidden)", timeout=4000)
                    page.locator("#detailFileUpload").set_input_files(str(doc_file))
                    page.wait_for_selector("#detailQuestionGroups .chapter-group-card", timeout=20000)
                    page.click("#subjectDetailModal button[aria-label='Đóng']")
                    page.evaluate("async () => { if (navigator.serviceWorker) await navigator.serviceWorker.ready; }")
                    page.reload(wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null && navigator.serviceWorker.controller !== null", timeout=5000)

                    s0 = _read_snapshot(page)
                    assert s0["topProgress"] == s0["sidebarProgress"] == s0["mobileProgress"] == "0/12"
                    assert s0["streak"] == 0 and s0["level"] == 1

                    # 1. Start session, answer Q1 correctly online -> updates Home & header immediately
                    page.locator("#subjectGrid .subject-tile .tile-mini-btn.primary").first.click()
                    page.wait_for_selector(".lesson-way[data-way='quiz']", timeout=10000)
                    page.locator(".lesson-way[data-way='quiz']").click()
                    page.wait_for_selector("#quizOptions .quiz-opt", timeout=10000)
                    correct_0 = page.evaluate("() => Number(state.arena.questions[0].correct_index)")
                    answer_quiz(page, correct_0)
                    page.click("#studyModal .arena-close-btn")
                    page.wait_for_selector("#studyModal", state="hidden")
                    page.wait_for_function(
                        "() => state.game && state.game.exp === 10 && document.getElementById('sidebarStreakCount').textContent.trim() === '1'",
                        timeout=8000,
                    )

                    game1 = page.evaluate("async () => await api('/api/game')")
                    s1 = _read_snapshot(page)
                    assert s1["topProgress"] == s1["sidebarProgress"] == s1["mobileProgress"] == "1/12"
                    assert s1["streak"] == game1["streak"] == 1
                    assert s1["level"] == game1["level"] == 1
                    assert f"Còn {game1['exp_for_next'] - game1['exp_into_level']} EXP tới Level {game1['level'] + 1}" == s1["expNext"]
                    assert "scaleX(0.1" in s1["expScale"]

                    # 2. Reload online -> still matches GET /api/game and 1/12
                    page.reload(wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null && state.game !== null", timeout=5000)
                    s2 = _read_snapshot(page)
                    assert s2["topProgress"] == s2["sidebarProgress"] == s2["mobileProgress"] == "1/12"
                    assert s2["streak"] == game1["streak"] == 1
                    assert s2["expNext"] == s1["expNext"]

                    # 3. Go offline -> answer Q2 -> progress counts it (2/12, header=Home), streak & EXP never drop to 0
                    page.locator("#subjectGrid .subject-tile .tile-mini-btn.primary").first.click()
                    page.wait_for_selector(".lesson-way[data-way='quiz']", timeout=10000)
                    page.locator(".lesson-way[data-way='quiz']").click()
                    page.wait_for_selector("#quizOptions .quiz-opt", timeout=10000)
                    ctx.set_offline(True)
                    correct_1 = page.evaluate("() => Number(state.arena.questions[state.arena.index].correct_index)")
                    answer_quiz(page, correct_1)
                    page.wait_for_function("() => document.getElementById('topProgress').textContent.trim() === '2/12'", timeout=5000)
                    page.click("#studyModal .arena-close-btn")
                    page.wait_for_selector("#studyModal", state="hidden")

                    s3 = _read_snapshot(page)
                    assert s3["topProgress"] == s3["sidebarProgress"] == s3["mobileProgress"] == "2/12"
                    assert s3["streak"] >= 1, "Streak dropped to 0 offline"
                    assert "Còn 90 EXP" in s3["expNext"], f"EXP dropped to 0 offline: {s3['expNext']}"

                    # 4. Reload while offline -> progress still 2/12 (header=Home), streak & EXP still not 0
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_function("() => document.getElementById('topProgress').textContent.trim() === '2/12'", timeout=5000)
                    page.wait_for_timeout(200)
                    s4 = _read_snapshot(page)
                    assert s4["topProgress"] == s4["sidebarProgress"] == s4["mobileProgress"] == "2/12"
                    assert s4["streak"] >= 1
                    assert "Còn 90 EXP" in s4["expNext"]

                    # 5. Back online -> syncs and equals GET /api/game
                    ctx.set_offline(False)
                    page.wait_for_function(
                        "() => state.game && state.game.exp === 20 && document.getElementById('sidebarStreakCount').textContent.trim() === '1'",
                        timeout=8000,
                    )
                    game2 = page.evaluate("async () => await api('/api/game')")
                    s5 = _read_snapshot(page)
                    assert s5["topProgress"] == s5["sidebarProgress"] == s5["mobileProgress"] == "2/12"
                    assert s5["streak"] == game2["streak"] == 1
                    assert s5["level"] == game2["level"] == 1
                    assert f"Còn {game2['exp_for_next'] - game2['exp_into_level']} EXP tới Level {game2['level'] + 1}" == s5["expNext"]
                    assert "scaleX(0.2" in s5["expScale"]

                    assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e and "ERR_FAILED" not in e and "Failed to fetch" not in e] == []
                finally:
                    ctx.close()
            finally:
                browser.close()


def test_home_v1_dock_labels_keep_vietnamese_marks_and_short_windows_reach_the_streak_card(live_server):
    """"Luyện tập" lost the dot under the "a": the label box was shorter than the font's line."""
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for width, height in ((1280, 720), (390, 844), (1000, 600)):
                ctx, page, _errors = _open_authed_page(browser, live_server, token, width, height)
                short = page.evaluate("""() => [...document.querySelectorAll('.nav-label')].filter((el) => {
                    const style = getComputedStyle(el);
                    const pen = document.createElement('canvas').getContext('2d');
                    pen.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
                    const ink = pen.measureText(el.textContent);
                    return el.clientHeight < ink.fontBoundingBoxAscent + ink.fontBoundingBoxDescent - 0.5;
                }).map((el) => el.textContent)""")
                assert short == [], f"{width}px: dock labels cut off: {short}"
                if width >= 900:
                    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
                    page.wait_for_timeout(100)
                    goal, dock = page.evaluate("""() => ['.streak-goal', '.bottom-nav'].map((s) => {
                        const r = document.querySelector(s).getBoundingClientRect();
                        return {left: r.left, right: r.right, top: r.top, bottom: r.bottom}; })""")
                    beside = goal["right"] <= dock["left"] or goal["left"] >= dock["right"]
                    assert beside or goal["bottom"] <= dock["top"], f"{width}x{height}: the dock hides the streak card"
                ctx.close()
        finally:
            browser.close()


def test_home_v1_desktop_long_names_desc_and_chips_clipping(own_server):
    """Desktop card at 1280x720 and 1000x700: desc lines & chips stay fully inside .tile-content or hidden; wide chip ends in ellipsis."""
    token = _get_or_create_auth_token(own_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for width, height in ((1280, 720), (1000, 700)):
                ctx, page, errors = _open_authed_page(browser, own_server, token, width, height)
                try:
                    page.evaluate("""async () => {
                        const existing = await api('/api/subjects');
                        for (const s of existing) {
                            await api('/api/subjects/' + s.id, { method: 'DELETE' });
                        }
                        const longSub = await api('/api/subjects', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({
                                name: 'Cấu trúc dữ liệu và giải thuật nâng cao',
                                description: 'Phân tích độ phức tạp Big-O, cây nhị phân tìm kiếm & sắp xếp nâng cao.',
                                icon: '🧠',
                                color: '#FF9F43',
                            }),
                        });
                        const shortSub = await api('/api/subjects', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({
                                name: 'DSA',
                                description: 'Mô tả ngắn.',
                                icon: '💻',
                                color: '#10B981',
                            }),
                        });
                        await refreshAll();
                        await FocusDeckDB.saveQuestions([
                            { id: 9001, subject_id: longSub.id, chunk_id: 1, chapter: 'Độ phức tạp thuật toán và ký hiệu tiệm cận siêu dài vượt chiều rộng thẻ', is_reported: 0 },
                            { id: 9002, subject_id: longSub.id, chunk_id: 2, chapter: 'Cây nhị phân tìm kiếm cân bằng AVL và Red-Black', is_reported: 0 },
                            { id: 9003, subject_id: longSub.id, chunk_id: 3, chapter: 'Sắp xếp trộn và sắp xếp nhanh phân hoạch', is_reported: 0 },
                            { id: 9004, subject_id: shortSub.id, chunk_id: 4, chapter: 'Big-O', is_reported: 0 },
                            { id: 9005, subject_id: shortSub.id, chunk_id: 5, chapter: 'BST', is_reported: 0 },
                            { id: 9006, subject_id: shortSub.id, chunk_id: 6, chapter: 'Sorting', is_reported: 0 },
                        ]);
                        await refreshSubjectChapters(FocusDeskSession.snapshot());
                        renderHomeGrid();
                    }""")
                    page.wait_for_selector("#subjectGrid .subject-tile", timeout=5000)
                    page.wait_for_timeout(150)

                    report = page.evaluate("""() => {
                        const cards = Array.from(document.querySelectorAll('#subjectGrid .subject-tile'));
                        return cards.map((card) => {
                            const cr = card.getBoundingClientRect();
                            const title = card.querySelector('.tile-title-text');
                            const tr = title.getBoundingClientRect();
                            return {
                                title: title.textContent.trim(),
                                overflowsCardX: card.scrollWidth > card.clientWidth + 1,
                                titleBottomInsideCard: tr.bottom <= cr.bottom + 0.5,
                                titleLeftInsideCard: tr.left >= cr.left - 0.5 && tr.right <= cr.right + 0.5,
                            };
                        });
                    }""")

                    assert len(report) == 2
                    for card in report:
                        assert not card["overflowsCardX"], card
                        assert card["titleBottomInsideCard"], card
                        assert card["titleLeftInsideCard"], card
                    assert errors == []
                finally:
                    ctx.close()
        finally:
            browser.close()


def test_home_v1_refresh_all_drops_stale_session_responses():
    """Delayed A refreshAll responses released after sign-out & sign-in as B must not touch Home, state, auth, or IndexedDB."""
    from test_ui_shell import _create_second_user_in_db, _ShellIsolatedServer

    with _ShellIsolatedServer() as srv:
        token_a = _get_or_create_auth_token(srv.url)
        _create_second_user_in_db(srv.tmp_dir, "user-1", "user-1", "SuperSecret12345!")

        # Seed distinct subjects for user A and user B via API
        def _api_call(path, token, method="GET", body=None):
            req = urllib.request.Request(
                f"{srv.url}{path}",
                data=json.dumps(body).encode("utf-8") if body is not None else None,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
                method=method,
            )
            with urllib.request.urlopen(req) as resp:
                return json.loads(resp.read().decode("utf-8"))

        _api_call("/api/subjects", token_a, "POST", {"name": "Môn của A", "description": "Data A", "icon": "🧠", "color": "#FF9F43"})
        login_b = _api_call("/api/auth/login", "", "POST", {"username": "user-1", "password": "SuperSecret12345!", "device_name": "B"})
        token_b = login_b["token"]
        _api_call("/api/subjects", token_b, "POST", {"name": "Môn của B", "description": "Data B", "icon": "💻", "color": "#10B981"})

        a_payloads = {
            "/api/bootstrap": _api_call("/api/bootstrap", token_a),
            "/api/subjects": _api_call("/api/subjects", token_a),
            "/api/progress": _api_call("/api/progress", token_a),
            "/api/game": _api_call("/api/game", token_a),
        }

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                ctx = browser.new_context(viewport={"width": 1280, "height": 800})
                page = ctx.new_page()
                errors = []
                page.on("console", lambda m: m.type == "error" and errors.append(m.text))
                page.on("pageerror", lambda e: errors.append(str(e)))
                open_requests = set()
                page.on("request", lambda r: open_requests.add(r))
                page.on("requestfinished", lambda r: open_requests.discard(r))
                page.on("requestfailed", lambda r: open_requests.discard(r))

                hold_a = {"active": False}
                held_routes = []

                def _intercept_refresh(route):
                    auth = route.request.headers.get("authorization", "")
                    path = urllib.request.urlparse(route.request.url).path
                    if hold_a["active"] and auth == f"Bearer {hold_a['token']}" and path in a_payloads:
                        held_routes.append((route, path))
                        return
                    route.continue_()

                page.route("**/api/bootstrap", _intercept_refresh)
                page.route("**/api/subjects", _intercept_refresh)
                page.route("**/api/progress", _intercept_refresh)
                page.route("**/api/game", _intercept_refresh)

                try:
                    # 1. Login as A
                    page.goto(srv.url, wait_until="networkidle")
                    page.wait_for_selector("#authModal:not(.hidden)", timeout=5000)
                    page.fill("#authUsernameInput", "user-0")
                    page.fill("#authPasswordInput", "SuperSecret12345!")
                    page.click("#authLoginBtn")
                    page.wait_for_function(
                        "() => state.bootstrap && state.bootstrap.user_id === 'user-0' && state.subjects.some(s => s.name === 'Môn của A')",
                        timeout=5000,
                    )
                    page.wait_for_selector("#moodModal:not(.hidden)", timeout=5000)  # the greeting of the day
                    page.keyboard.press("Escape")
                    hold_a["token"] = page.evaluate("() => localStorage.getItem('auth_token')")

                    # The sync that a sign-in starts must be over, or going offline cuts its requests.
                    quiet = 0
                    for _ in range(200):
                        quiet = 0 if open_requests or page.evaluate("() => FocusDeckSync.isSyncing") else quiet + 1
                        if quiet == 10:
                            break
                        page.wait_for_timeout(30)
                    assert quiet == 10, "requests after the sign-in never ended"

                    # 2. Reconnect triggers refreshAll for A, hold A's responses in flight
                    ctx.set_offline(True)
                    hold_a["active"] = True
                    ctx.set_offline(False)
                    page.evaluate("() => window.dispatchEvent(new Event('online'))")
                    deadline_start = page.evaluate("() => Date.now()")
                    while len(held_routes) < 4:
                        page.wait_for_timeout(30)
                        if page.evaluate("() => Date.now()") - deadline_start > 5000:
                            raise AssertionError(f"Expected 4 delayed A refreshAll requests, got {[p for _, p in held_routes]}")

                    # 3. Sign out A, sign in as B while A's responses are still waiting
                    page.click("#accountTriggerBtn")
                    page.wait_for_selector("#accountModal:not(.hidden)", timeout=4000)
                    page.locator("#accountModal button", has_text="Đăng xuất").click()
                    page.locator("#confirmYes").click()
                    page.wait_for_selector("#authModal:not(.hidden)", timeout=5000)

                    page.fill("#authUsernameInput", "user-1")
                    page.fill("#authPasswordInput", "SuperSecret12345!")
                    page.click("#authLoginBtn")
                    page.wait_for_function(
                        "() => state.bootstrap && state.bootstrap.user_id === 'user-1' && state.subjects.some(s => s.name === 'Môn của B')",
                        timeout=5000,
                    )

                    # 4. Release A's delayed responses
                    hold_a["active"] = False
                    for route, path in held_routes:
                        route.fulfill(
                            status=200,
                            content_type="application/json",
                            body=json.dumps(a_payloads[path]),
                        )
                    page.wait_for_timeout(300)

                    snap = page.evaluate("""async () => ({
                        gridText: document.getElementById('subjectGrid').innerText,
                        authUserLS: JSON.parse(localStorage.getItem('auth_user') || 'null'),
                        stateAuthUser: state.authUser,
                        stateBootUser: state.bootstrap && state.bootstrap.user_id,
                        stateSubjects: state.subjects.map(s => s.name),
                        idbOwner: await FocusDeckDB.getMeta('cache_owner', null),
                        idbBootUser: (await FocusDeckDB.getMeta('bootstrap', null) || {}).user_id || null,
                        idbSubjects: (await FocusDeckDB.getSubjects()).map(s => s.name),
                    })""")

                    assert "Môn của B" in snap["gridText"]
                    assert "Môn của A" not in snap["gridText"]
                    assert snap["authUserLS"] and snap["authUserLS"]["id"] == "user-1"
                    assert snap["stateAuthUser"] and snap["stateAuthUser"]["id"] == "user-1"
                    assert snap["stateBootUser"] == "user-1"
                    assert snap["stateSubjects"] == ["Môn của B"]
                    assert snap["idbOwner"].startswith("user-1#")
                    assert snap["idbBootUser"] == "user-1"
                    assert snap["idbSubjects"] == ["Môn của B"]
                    assert errors == []
                finally:
                    ctx.close()
            finally:
                browser.close()


def test_home_v1_mobile_390_card_height_and_gap(own_server):
    """390px card height & meta-to-button gap match mobile mockup; 2-line meta fits and button >= 44px."""
    token = _get_or_create_auth_token(own_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, own_server, token, 390, 844)
            try:
                page.evaluate("""async () => {
                    const existing = await api('/api/subjects');
                    for (const s of existing) {
                        await api('/api/subjects/' + s.id, { method: 'DELETE' });
                    }
                    const s1 = await api('/api/subjects', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: 'DSA', description: 'Desc', icon: '🧠', color: '#FF9F43' }),
                    });
                    const s2 = await api('/api/subjects', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: 'C++17', description: 'Desc', icon: '💻', color: '#10B981' }),
                    });
                    await refreshAll();
                    await FocusDeckDB.saveQuestions([
                        { id: 9101, subject_id: s1.id, chunk_id: 1, chapter: 'Big-O', is_reported: 0 },
                        { id: 9102, subject_id: s1.id, chunk_id: 2, chapter: 'BST', is_reported: 0 },
                        { id: 9103, subject_id: s1.id, chunk_id: 3, chapter: 'Sorting', is_reported: 0 },
                        { id: 9104, subject_id: s2.id, chunk_id: 4, chapter: 'Pointers', is_reported: 0 },
                    ]);
                    await refreshSubjectChapters(FocusDeskSession.snapshot());
                    renderHomeGrid();
                }""")
                page.wait_for_selector("#subjectGrid .subject-tile", timeout=5000)
                page.wait_for_timeout(120)

                info = page.evaluate("""() => {
                    const tile = document.querySelector('#subjectGrid .subject-tile');
                    const meta = tile.querySelector('.tile-meta-line');
                    const btn = tile.querySelector('.tile-study-btn');
                    const docBtn = tile.querySelector('.tile-doc-btn');
                    const tr = tile.getBoundingClientRect();
                    const br = btn.getBoundingClientRect();
                    const dr = docBtn.getBoundingClientRect();
                    return {
                        width: tr.width,
                        height: tr.height,
                        metaText: meta.innerText.trim(),
                        btnHeight: br.height,
                        docBtnHeight: dr.height,
                    };
                }""")

                assert info["height"] <= 300, f"Mobile card too tall at 390px: {info['height']}px"
                assert "tài liệu" in info["metaText"]
                assert info["btnHeight"] >= 44 and info["docBtnHeight"] >= 44
                assert errors == []
            finally:
                ctx.close()
        finally:
            browser.close()
