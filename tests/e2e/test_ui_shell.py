"""E2E and token compliance tests for ui-a1-tokens (Calm Morning Dark theme)."""
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from conftest import glossary, pick_first_card
from playwright.sync_api import sync_playwright

from tests.e2e.isolated_server import IsolatedServer as _ShellIsolatedServer
from tests.e2e.isolated_server import settle

ROOT_DIR = Path(__file__).resolve().parents[2]
TOKENS_PATH = ROOT_DIR / "docs" / "wireframes" / "style" / "tokens.fixed.json"
STYLE_CSS_PATH = ROOT_DIR / "frontend" / "css" / "style.css"


def _load_tokens() -> dict:
    return json.loads(TOKENS_PATH.read_text(encoding="utf-8"))


def _get_or_create_auth_token(server_url: str) -> str:
    payload = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "UiShellDevice",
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
        except urllib.error.URLError:
            continue
    raise RuntimeError("Could not authenticate user-0 for UI shell test")


def _open_authed_page(browser, server_url: str, token: str, width: int, height: int):
    ctx = browser.new_context(viewport={"width": width, "height": height})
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


def test_css_custom_properties_match_tokens_fixed_json(live_server):
    tokens = _load_tokens()
    token = _get_or_create_auth_token(live_server)

    expected_vars = {
        "--background": tokens["colors"]["base"]["background"],
        "--surface-dark": tokens["colors"]["base"]["surfaceDark"],
        "--surface-elevated": tokens["colors"]["base"]["surfaceElevated"],
        "--border": tokens["colors"]["base"]["border"],
        "--border-strong": "#66738A",
        "--text-primary": tokens["colors"]["text"]["primary"],
        "--text-secondary": tokens["colors"]["text"]["secondary"],
        "--text-muted": tokens["colors"]["text"]["muted"]["value"],
        "--text-on-primary-action": tokens["colors"]["text"]["onPrimaryAction"],
        "--text-secondary-elevated": tokens["colors"]["text"]["secondaryOnElevated"],
        "--amber": tokens["colors"]["brand"]["primaryAmber"],
        "--amber-pressed": tokens["colors"]["brand"]["pressedAmber"],
        "--brand-disabled": tokens["colors"]["brand"]["disabled"],
        "--success": tokens["colors"]["status"]["success"]["solid"],
        "--success-text": tokens["colors"]["status"]["success"]["text"],
        "--danger": tokens["colors"]["status"]["danger"]["solid"],
        "--danger-text": tokens["colors"]["status"]["danger"]["text"],
        "--danger-text-on-dark": tokens["colors"]["status"]["danger"]["textOnDark"],
        "--radius-none": tokens["borderRadius"]["none"],
        "--radius-xs": tokens["borderRadius"]["xs"],
        "--radius-sm": tokens["borderRadius"]["sm"],
        "--radius-md": tokens["borderRadius"]["md"],
        "--radius-lg": tokens["borderRadius"]["lg"],
        "--radius-card-tall": tokens["borderRadius"]["cardTall"],
        "--radius-pill": tokens["borderRadius"]["pill"],
        "--space-2xs": tokens["spacing"]["2xs"],
        "--space-xs": tokens["spacing"]["xs"],
        "--space-sm": tokens["spacing"]["sm"],
        "--space-md": tokens["spacing"]["md"],
        "--space-lg": tokens["spacing"]["lg"],
        "--space-xl": tokens["spacing"]["xl"],
        "--space-2xl": tokens["spacing"]["2xl"],
        "--space-row-quiz": tokens["spacing"]["rowMinHeightQuiz"],
        "--progress-bar-thickness": tokens["spacing"]["progressBarThickness"],
    }

    expected_aliases = {
        "--bg": tokens["colors"]["base"]["background"],
        "--card": tokens["colors"]["base"]["surfaceDark"],
        "--surface": tokens["colors"]["base"]["surfaceDark"],
        "--surface-2": tokens["colors"]["base"]["surfaceElevated"],
        "--ink": tokens["colors"]["text"]["primary"],
        "--text": tokens["colors"]["text"]["primary"],
        "--soft": tokens["colors"]["text"]["secondary"],
        "--muted": tokens["colors"]["text"]["secondary"],
        "--line": tokens["colors"]["base"]["border"],
        "--act": tokens["colors"]["brand"]["primaryAmber"],
        "--act-hover": tokens["colors"]["brand"]["pressedAmber"],
        "--acttext": tokens["colors"]["text"]["onPrimaryAction"],
        "--mark": tokens["colors"]["brand"]["primaryAmber"],
        "--mark-ink": tokens["colors"]["text"]["onPrimaryAction"],
        "--tint": tokens["colors"]["base"]["surfaceElevated"],
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 1280, 800)
            try:
                var_names = list(expected_vars.keys()) + list(expected_aliases.keys())
                info = page.evaluate("""(names) => {
                    const cs = window.getComputedStyle(document.documentElement);
                    const bs = window.getComputedStyle(document.body);
                    const vars = {};
                    for (const n of names) {
                        vars[n] = cs.getPropertyValue(n).trim();
                    }
                    const metaTheme = document.querySelector('meta[name="theme-color"]');
                    return {
                        vars,
                        themeColor: metaTheme ? metaTheme.getAttribute('content') : null,
                        hasReuClass: document.body.classList.contains('reu'),
                        bodyBg: bs.backgroundColor,
                        bodyColor: bs.color,
                        bodyFont: bs.fontFamily,
                        bodySize: bs.fontSize,
                        bodyLineHeight: bs.lineHeight,
                    };
                }""", var_names)

                for name, expected in expected_vars.items():
                    assert info["vars"][name].lower() == expected.lower(), (
                        f"{name}: expected {expected!r}, got {info['vars'][name]!r}"
                    )
                for name, expected in expected_aliases.items():
                    assert info["vars"][name].lower() == expected.lower(), (
                        f"alias {name}: expected {expected!r}, got {info['vars'][name]!r}"
                    )

                assert info["themeColor"].lower() == tokens["colors"]["base"]["background"].lower()
                assert not info["hasReuClass"]
                assert info["bodyBg"] == "rgb(20, 22, 29)"
                assert info["bodyColor"] == "rgb(236, 238, 243)"
                assert "Be Vietnam Pro" in info["bodyFont"]
                assert info["bodySize"] == tokens["typography"]["scale"]["body"]["fontSize"]
                assert info["bodyLineHeight"] == tokens["typography"]["scale"]["body"]["lineHeight"]
                assert errors == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_no_light_moss_colors_and_accessible_targets(live_server):
    css_text = STYLE_CSS_PATH.read_text(encoding="utf-8")
    forbidden_colors = [
        "#ECEFE9", "#F4F7F2", "#E3ECE4", "#1D2921", "#55645A", "#D3DAD1",
        "#2F6B46", "#255739", "#1D452D", "#7BA68A", "#FFF8E6", "#FDF2F0",
        "#E0A8A0", "#B43C2E", "#F2C14E", "#1D2910", "#B58922",
    ]
    for color in forbidden_colors:
        assert not re.search(re.escape(color), css_text, re.IGNORECASE), (
            f"Found forbidden light/moss color {color} in style.css"
        )
    assert "rgba(29, 41, 33" not in css_text
    assert "body.reu" not in css_text

    tokens = _load_tokens()
    token = _get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for vw, vh in [(1280, 800), (390, 844)]:
                ctx, page, errors = _open_authed_page(browser, live_server, token, vw, vh)
                try:
                    # Check type scale, inputs >= 16px, buttons >= 44px, no horizontal overflow
                    metrics = page.evaluate("""() => {
                        const inputs = Array.from(document.querySelectorAll(
                            '#subjectSearchInput, #subjectFilterSelect'
                        )).filter(el => el.offsetParent !== null);
                        const inputChecks = inputs.map(el => {
                            const cs = window.getComputedStyle(el);
                            const r = el.getBoundingClientRect();
                            return {
                                id: el.id,
                                fontSize: parseFloat(cs.fontSize),
                                height: r.height,
                                borderColor: cs.borderTopColor,
                            };
                        });
                        const btns = Array.from(document.querySelectorAll(
                            '.kho-add-btn, .nav-item'
                        )).filter(el => el.offsetParent !== null);
                        const btnChecks = btns.map(el => ({
                            cls: el.className,
                            height: el.getBoundingClientRect().height,
                        }));
                        const h1 = document.querySelector('#page-profile h1');
                        const h2 = document.querySelector('.home-kho-card h2');
                        const h1Style = window.getComputedStyle(h1);
                        const h2Style = window.getComputedStyle(h2);
                        return {
                            overflow: document.documentElement.scrollWidth > window.innerWidth,
                            inputChecks,
                            btnChecks,
                            h1Size: h1Style.fontSize,
                            h2Size: h2Style.fontSize,
                            h2LineHeight: h2Style.lineHeight,
                        };
                    }""")
                    assert not metrics["overflow"], f"Horizontal overflow at {vw}px"
                    for inp in metrics["inputChecks"]:
                        assert inp["fontSize"] >= 16.0, f"{inp['id']} fontSize={inp['fontSize']} < 16"
                        assert inp["height"] >= 44.0, f"{inp['id']} height={inp['height']} < 44"
                        assert inp["borderColor"] == "rgb(102, 115, 138)", (
                            f"{inp['id']} border={inp['borderColor']} != --border-strong"
                        )
                    for btn in metrics["btnChecks"]:
                        assert btn["height"] >= 44.0, f"{btn['cls']} height={btn['height']} < 44"
                    assert metrics["h1Size"] == tokens["typography"]["scale"]["heading1"]["fontSize"]
                    assert metrics["h2Size"] == tokens["typography"]["scale"]["heading2"]["fontSize"]
                    assert metrics["h2LineHeight"] == tokens["typography"]["scale"]["heading2"]["lineHeight"]

                    # Verify modal inputs & buttons when modal opens
                    page.click(".kho-add-btn")
                    page.wait_for_selector("#addSubjectModal:not(.hidden)")
                    page.wait_for_timeout(260)
                    modal_metrics = page.evaluate("""() => {
                        const els = Array.from(document.querySelectorAll(
                            '#addSubjectModal input[type="text"], #addSubjectModal button'
                        )).filter(el => el.offsetParent !== null);
                        return els.map(el => {
                            const cs = window.getComputedStyle(el);
                            const r = el.getBoundingClientRect();
                            return {
                                tag: el.tagName,
                                id: el.id || el.className,
                                fontSize: parseFloat(cs.fontSize),
                                height: r.height,
                            };
                        });
                    }""")
                    for item in modal_metrics:
                        assert item["height"] >= 44.0, f"Modal {item['id']} height={item['height']} < 44"
                        if item["tag"] == "INPUT":
                            assert item["fontSize"] >= 16.0, f"Modal {item['id']} fontSize={item['fontSize']} < 16"

                    assert errors == [], f"Console errors at {vw}px: {errors}"
                finally:
                    ctx.close()
        finally:
            browser.close()


INDEX_HTML_PATH = ROOT_DIR / "frontend" / "index.html"
AMBER_RGBS = {"rgb(255, 165, 82)", "rgb(217, 119, 6)"}


def test_shell_no_emojis_in_index_html_and_brand_flame():
    """S4 / Acceptance 2: index.html has no emojis as UI icons; brand logo is flame SVG; emoji-picker keeps data-val."""
    html_text = INDEX_HTML_PATH.read_text(encoding="utf-8")
    # Strip stored data-val="..." attributes before checking for UI emojis
    html_without_data_val = re.sub(r'data-val="[^"]*"', '', html_text)
    allowed_symbols = set("—–•…≥≤×✓✕“”‘’")
    found_emojis = [
        (idx, ch)
        for idx, line in enumerate(html_without_data_val.splitlines(), 1)
        for ch in line
        if ord(ch) > 0x2000 and ch not in allowed_symbols
    ]
    assert found_emojis == [], f"Found emojis in index.html: {found_emojis[:10]}"
    assert '<span class="brand-logo" aria-hidden="true">M</span>' not in html_text
    assert re.search(r'<img class="brand-logo" src="/assets/brand/logo-ngang.svg" alt="FocusDesk"', html_text), "The approved logo stands in the top bar"

    expected_vals = ["📘", "💻", "🧮", "🇯🇵", "⚡", "🧠", "📚", "🎯"]
    actual_vals = re.findall(r'class="emoji-opt[^"]*"[^>]*data-val="([^"]+)"', html_text)
    assert actual_vals == expected_vals


def test_shell_nav_order_raised_home_amber_and_motion(live_server):
    """N1-N8, X1: nav order/labels, raised Home on every tab, amber only on active item, >=44px targets."""
    token = _get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for vw, vh in [(1280, 800), (390, 844)]:
                ctx, page, errors = _open_authed_page(browser, live_server, token, vw, vh)
                try:
                    nav_layout = page.evaluate("""() => {
                        const nav = document.querySelector('.bottom-nav');
                        const nr = nav.getBoundingClientRect();
                        const items = Array.from(document.querySelectorAll('.bottom-nav .nav-item'));
                        return {
                            navLeft: nr.left,
                            navRight: nr.right,
                            vw: window.innerWidth,
                            overflow: document.documentElement.scrollWidth > window.innerWidth,
                            items: items.map(el => {
                                const r = el.getBoundingClientRect();
                                const icon = el.querySelector('.nav-icon').getBoundingClientRect();
                                const lbl = el.querySelector('.nav-label').getBoundingClientRect();
                                return {
                                    tab: el.dataset.tab,
                                    label: el.innerText.trim(),
                                    width: r.width,
                                    height: r.height,
                                    left: r.left,
                                    iconLeft: icon.left,
                                    iconTop: icon.top,
                                    lblLeft: lbl.left,
                                    lblTop: lbl.top,
                                };
                            }),
                        };
                    }""")
                    assert not nav_layout["overflow"], f"Overflow at {vw}px"
                    assert [i["tab"] for i in nav_layout["items"]] == [
                        "profile", "home", "path", "notes"
                    ]
                    assert [i["label"] for i in nav_layout["items"]] == [
                        "Cá nhân", "Trang chủ", "Luyện tập", "Ghi chú"
                    ]
                    xs = [i["left"] for i in nav_layout["items"]]
                    assert xs == sorted(xs) and len(set(xs)) == 4

                    for item in nav_layout["items"]:
                        assert item["height"] >= 44.0, f"Nav {item['tab']} height={item['height']} < 44 at {vw}px"
                        assert item["width"] >= 44.0, f"Nav {item['tab']} width={item['width']} < 44 at {vw}px"
                        if item["tab"] != "home":
                            if vw >= 900:
                                assert item["iconLeft"] < item["lblLeft"], f"Desktop nav icon must be left of label ({item['tab']})"
                            else:
                                assert item["iconTop"] < item["lblTop"], f"Mobile nav icon must be above label ({item['tab']})"

                    if vw >= 900:
                        assert nav_layout["navLeft"] > 0 and nav_layout["navRight"] < vw
                    else:
                        assert abs(nav_layout["navLeft"] - 0) <= 1 and abs(nav_layout["navRight"] - vw) <= 1

                    # Check every tab: Home circle stays raised and amber (theme A, Fish 2026-12-23), other tabs amber only when active
                    for tab in ("home", "path", "notes", "profile"):
                        page.click(f'.nav-item[data-tab="{tab}"]')
                        page.wait_for_timeout(200)
                        state = page.evaluate("""() => {
                            const nav = document.querySelector('.bottom-nav');
                            const navRect = nav.getBoundingClientRect();
                            const homeBtn = document.querySelector('.nav-item-home');
                            const homeIcon = homeBtn.querySelector('.nav-icon');
                            const isDesktop = window.innerWidth >= 900;
                            const circleEl = isDesktop ? homeBtn : homeIcon;
                            const circleStyle = window.getComputedStyle(circleEl);
                            const circleRect = circleEl.getBoundingClientRect();
                            const items = Array.from(document.querySelectorAll('.bottom-nav .nav-item')).map(el => {
                                const cs = window.getComputedStyle(el);
                                const iconCs = window.getComputedStyle(el.querySelector('.nav-icon'));
                                const lblCs = window.getComputedStyle(el.querySelector('.nav-label'));
                                return {
                                    tab: el.dataset.tab,
                                    active: el.classList.contains('active'),
                                    bg: cs.backgroundColor,
                                    color: cs.color,
                                    iconBg: iconCs.backgroundColor,
                                    iconColor: iconCs.color,
                                    lblColor: lblCs.color,
                                };
                            });
                            const indCs = window.getComputedStyle(document.getElementById('navIndicator'));
                            return {
                                circleTop: circleRect.top,
                                navTop: navRect.top,
                                circleRadius: circleStyle.borderRadius,
                                circleBg: circleStyle.backgroundColor,
                                circleColor: circleStyle.color,
                                items,
                                indTransition: indCs.transitionProperty,
                                indOpacity: indCs.opacity,
                            };
                        }""")
                        assert state["circleTop"] < state["navTop"], (
                            f"Home circle not raised on tab {tab} at {vw}px: {state['circleTop']} >= {state['navTop']}"
                        )
                        assert "50%" in state["circleRadius"] or float(state["circleRadius"].rstrip("px")) >= 24

                        assert state["circleBg"] in AMBER_RGBS, f"Home circle not amber on tab {tab} at {vw}px"
                        assert state["circleColor"] == "rgb(26, 18, 8)"
                        for item in state["items"]:
                            if item["tab"] == "home" and not item["active"]:
                                assert vw >= 900 or item["lblColor"] not in AMBER_RGBS, "Home label amber while another tab is open"
                                continue
                            colors = {item["bg"], item["color"], item["iconBg"], item["iconColor"], item["lblColor"]}
                            has_amber = bool(colors & AMBER_RGBS)
                            if item["active"]:
                                assert has_amber, f"Active tab {item['tab']} missing amber at {vw}px: {colors}"
                            else:
                                assert not has_amber, f"Inactive tab {item['tab']} has amber on tab={tab} at {vw}px: {colors}"

                        for forbidden in ("width", "height", "top", "left", "margin", "padding"):
                            assert forbidden not in state["indTransition"]

                    assert errors == [], f"Console errors at {vw}px: {errors}"
                finally:
                    ctx.close()
        finally:
            browser.close()


def test_shell_header_desktop_and_mobile(live_server):
    """H1-H5, X1, Ambiguities 1-2: desktop header order, mobile header + sync pill + account modal links."""
    token = _get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            # Desktop 1280x800
            ctx, page, errors = _open_authed_page(browser, live_server, token, 1280, 800)
            try:
                page.evaluate("""async () => {
                    if (window.FocusDeckDB) {
                        await FocusDeckDB.clear('sync_queue');
                        await FocusDeckDB.clear('upload_queue');
                    }
                    if (window.FocusDeckSync) {
                        FocusDeckSync.status = 'idle';
                        await FocusDeckSync.updateStatusUI();
                    }
                }""")
                page.wait_for_timeout(150)

                desktop = page.evaluate("""() => {
                    const topbar = document.querySelector('.topbar');
                    const ts = window.getComputedStyle(topbar);
                    const brand = document.querySelector('.brand');
                    const logo = brand.querySelector('img.brand-logo');
                    const brandSub = document.querySelector('.brand-sub');
                    const settingsBtn = document.getElementById('settingsTriggerBtn');
                    const progressBtn = document.getElementById('topProgressBtn');
                    const avatarBtn = document.getElementById('accountTriggerBtn');
                    const syncBtn = document.getElementById('syncStatusBtn');
                    const visibleHeaderEls = Array.from(document.querySelectorAll('.topbar button, .topbar .stat-pill'))
                        .filter(el => window.getComputedStyle(el).display !== 'none');
                    return {
                        borderBottomWidth: ts.borderBottomWidth,
                        logo: [logo.naturalWidth > 0, logo.alt, Math.round(logo.width / logo.height * 10)],
                        brandSubText: brandSub ? brandSub.innerText.trim() : '',
                        brandSubVisible: brandSub ? window.getComputedStyle(brandSub).display !== 'none' : false,
                        hasMoodBtn: !!document.getElementById('moodTriggerBtn'),
                        hasTopQuota: !!document.getElementById('topQuota') || !!document.querySelector('.topbar .quota-pill'),
                        hasTopStreak: !!document.getElementById('topStreak') || !!document.querySelector('.topbar .streak-pill'),
                        syncDisplayWhenSynced: syncBtn ? window.getComputedStyle(syncBtn).display : null,
                        visibleHeaderIds: visibleHeaderEls.map(el => el.id || el.className),
                        settingsX: settingsBtn.getBoundingClientRect().x,
                        settingsText: settingsBtn.innerText.trim(),
                        progressX: progressBtn ? progressBtn.getBoundingClientRect().x : null,
                        progressText: progressBtn ? progressBtn.innerText.trim() : '',
                        avatarX: avatarBtn.getBoundingClientRect().x,
                        avatarText: avatarBtn.innerText.trim(),
                        btnHeights: visibleHeaderEls.map(b => ({ id: b.id || b.className, h: b.getBoundingClientRect().height, w: b.getBoundingClientRect().width })),
                        overflow: document.documentElement.scrollWidth > window.innerWidth,
                    };
                }""")
                assert not desktop["overflow"]
                assert desktop["borderBottomWidth"] == "1px"
                assert desktop["logo"] == [True, "FocusDesk", 55]
                assert desktop["brandSubVisible"]
                assert desktop["brandSubText"] == "local-first · user-0"
                assert not desktop["hasMoodBtn"]
                assert not desktop["hasTopQuota"]
                assert not desktop["hasTopStreak"]
                assert desktop["syncDisplayWhenSynced"] == "none"
                assert desktop["visibleHeaderIds"] == ["brand", "settingsTriggerBtn", "topProgressBtn", "accountTriggerBtn"]
                assert "Cài đặt" in desktop["settingsText"]
                assert desktop["progressX"] is not None
                assert "Tiến độ" in desktop["progressText"]
                assert "U0" in desktop["avatarText"]
                assert desktop["settingsX"] < desktop["progressX"] < desktop["avatarX"]
                for b in desktop["btnHeights"]:
                    assert b["h"] >= 44.0 and b["w"] >= 44.0, f"Desktop header target too small: {b}"

                # When sync state != "Đã đồng bộ", sync pill becomes visible on desktop too
                page.context.set_offline(True)
                page.evaluate("""async () => {
                    if (window.FocusDeckDB && window.FocusDeckSync) {
                        await FocusDeckDB.enqueueSyncEvent('mood', { mood: 'normal' });
                        await FocusDeckSync.updateStatusUI();
                    }
                }""")
                page.wait_for_timeout(120)
                desktop_unsynced = page.evaluate("""() => {
                    const syncBtn = document.getElementById('syncStatusBtn');
                    const r = syncBtn.getBoundingClientRect();
                    return {
                        display: window.getComputedStyle(syncBtn).display,
                        height: r.height,
                        width: r.width,
                        overflow: document.documentElement.scrollWidth > window.innerWidth,
                    };
                }""")
                assert desktop_unsynced["display"] != "none"
                assert desktop_unsynced["height"] >= 44.0 and desktop_unsynced["width"] >= 44.0
                assert not desktop_unsynced["overflow"]
                page.evaluate("""async () => {
                    if (window.FocusDeckDB && window.FocusDeckSync) {
                        await FocusDeckDB.clear('sync_queue');
                        FocusDeckSync.status = 'idle';
                        await FocusDeckSync.updateStatusUI();
                    }
                }""")
                page.context.set_offline(False)

                # Mood reachable via account modal & Câu mới đã tạo hôm nay shown in Settings modal on desktop
                page.click("#accountTriggerBtn")
                page.wait_for_selector("#accountModal:not(.hidden)")
                assert page.locator("#accountMoodBtn").is_visible()
                assert page.locator("#accountSettingsBtn").is_visible()
                page.click("#accountSettingsBtn")
                page.wait_for_selector("#settingsModal:not(.hidden)")
                settings_text = page.locator("#settingsModal").inner_text()
                assert "Câu mới đã tạo hôm nay" in settings_text
                boot = page.evaluate("() => state.bootstrap")
                assert page.locator("#settingsNewQuota").inner_text().strip() == f"{boot['daily_gen_used']}/{boot['daily_gen_limit']}"
                page.evaluate("closeModal('settingsModal')")
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()

            # Mobile 390x844
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            try:
                page.evaluate("""async () => {
                    if (window.FocusDeckDB) {
                        await FocusDeckDB.clear('sync_queue');
                        await FocusDeckDB.clear('upload_queue');
                    }
                    if (window.FocusDeckSync) {
                        FocusDeckSync.status = 'idle';
                        await FocusDeckSync.updateStatusUI();
                    }
                }""")
                page.wait_for_timeout(150)

                mobile_synced = page.evaluate("""() => {
                    const visibleIds = Array.from(document.querySelectorAll('.topbar button'))
                        .filter(el => window.getComputedStyle(el).display !== 'none')
                        .map(el => ({
                            id: el.id || el.className,
                            h: el.getBoundingClientRect().height,
                            w: el.getBoundingClientRect().width,
                        }));
                    const brandSub = document.querySelector('.brand-sub');
                    return {
                        visibleIds,
                        brandSubDisplay: brandSub ? window.getComputedStyle(brandSub).display : null,
                        overflow: document.documentElement.scrollWidth > window.innerWidth,
                    };
                }""")
                assert not mobile_synced["overflow"]
                assert mobile_synced["brandSubDisplay"] == "none"
                ids = [item["id"] for item in mobile_synced["visibleIds"]]
                assert ids == ["", "accountTriggerBtn"] or any("brand" in i for i in ids) and "accountTriggerBtn" in ids and len(ids) == 2, ids
                for item in mobile_synced["visibleIds"]:
                    assert item["h"] >= 44.0 and item["w"] >= 44.0, f"Mobile synced header target too small: {item}"

                # When sync state != "Đã đồng bộ", sync pill becomes visible on mobile and >= 44px without overflow
                page.context.set_offline(True)  # otherwise background sync may drain the queue first
                page.evaluate("""async () => {
                    if (window.FocusDeckDB && window.FocusDeckSync) {
                        await FocusDeckDB.enqueueSyncEvent('mood', { mood: 'normal' });
                        await FocusDeckSync.updateStatusUI();
                    }
                }""")
                page.wait_for_timeout(120)
                mobile_unsynced = page.evaluate("""() => {
                    const syncBtn = document.getElementById('syncStatusBtn');
                    const r = syncBtn.getBoundingClientRect();
                    return {
                        display: window.getComputedStyle(syncBtn).display,
                        height: r.height,
                        width: r.width,
                        overflow: document.documentElement.scrollWidth > window.innerWidth,
                    };
                }""")
                assert mobile_unsynced["display"] != "none"
                assert mobile_unsynced["height"] >= 44.0 and mobile_unsynced["width"] >= 44.0
                assert not mobile_unsynced["overflow"]
                page.evaluate("""async () => {
                    if (window.FocusDeckDB && window.FocusDeckSync) {
                        await FocusDeckDB.clear('sync_queue');
                        await FocusDeckSync.updateStatusUI();
                    }
                }""")
                page.context.set_offline(False)

                # Mood and settings reachable from account modal
                page.click("#accountTriggerBtn")
                page.wait_for_selector("#accountModal:not(.hidden)")
                assert page.locator("#accountMoodBtn").is_visible()
                assert page.locator("#accountSettingsBtn").is_visible()
                assert page.locator("#accountMoodBtn").bounding_box()["height"] >= 44.0
                assert page.locator("#accountSettingsBtn").bounding_box()["height"] >= 44.0
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []  # expected while offline above
            finally:
                ctx.close()
        finally:
            browser.close()


ALLOWED_UI_SYMBOLS = set("—–•…≥≤×✓✕“”‘’→←↓↑↺")


def _find_ui_emojis(text: str, user_strings: list[str] | None = None) -> list[tuple[str, str]]:
    cleaned = text
    for s in sorted(set(user_strings or []), key=len, reverse=True):
        if s:
            cleaned = cleaned.replace(s, "")
    return [
        (ch, f"U+{ord(ch):04X}")
        for ch in cleaned
        if ord(ch) > 0x2000 and ch not in ALLOWED_UI_SYMBOLS
    ]


def test_no_emoji_in_rendered_ui_and_progress_pill(live_server):
    """S4 & H3: no emoji code point in rendered UI across screens; FocusDeckIcons + #topProgress sync."""
    token = _get_or_create_auth_token(live_server)

    html_text = INDEX_HTML_PATH.read_text(encoding="utf-8")
    sw_text = (ROOT_DIR / "frontend" / "sw.js").read_text(encoding="utf-8")
    assert "/js/icons.js" in html_text
    assert html_text.index("/js/icons.js") < html_text.index("/js/app.js")
    assert '"/js/icons.js"' in sw_text

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 1280, 800)
            try:
                assert page.evaluate("() => typeof window.FocusDeckIcons?.svg === 'function'")
                fallback_svg = page.evaluate("() => window.FocusDeckIcons.svg('unknown-icon-name')")
                assert "<svg" in fallback_svg and 'aria-hidden="true"' in fallback_svg

                # Seed clean subject with an unknown stored emoji icon -> must render book SVG, never emoji text
                subj_id = page.evaluate("""async () => {
                    const subj = await api('/api/subjects', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            name: 'MonHocNoEmoji',
                            description: 'Mo ta sach se',
                            icon: '🦄',
                            color: '#2F6B46',
                        }),
                    });
                    const docText = [
                        '# Sinh hoc va Cau truc du lieu',
                        'Te bao nhan thuc co nhan hoan chinh duoc bao boc boi mang nhan kep.',
                        'Ti the la bao quan tao nang luong ATP thong qua qua trinh ho hap te bao.',
                        'Luc lap o te bao thuc vat thuc hien quang hop chuyen hoa quang nang thanh hoa nang.',
                        'Ribosome la noi tong hop protein tu mRNA theo ma di truyen bo ba.',
                        'Cau truc du lieu ngan xep hoat dong theo nguyen tac vao sau ra truoc LIFO.',
                        'Hang doi hoat dong theo nguyen tac vao truoc ra truoc FIFO.',
                        'Thuat toan tim kiem nhi phan co do phuc tap thoi gian O(log n).',
                        'Bang bam cho phep tra cuu du lieu voi do phuc tap trung binh O(1).',
                        'Cay nhi phan tim kiem co nut ben trai nho hon nut goc va ben phai lon hon.',
                        'Do thi gom tap dinh va tap canh dung de bieu dien cac moi quan he.',
                    ].join('\\n');
                    await api('/api/settings', {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ daily_gen_limit: 100, questions_per_session: 5 }),
                    });
                    const file = new File([docText], 'clean_notes.txt', { type: 'text/plain' });
                    const fd = new FormData();
                    fd.append('file', file);
                    await api(`/api/subjects/${subj.id}/documents`, { method: 'POST', body: fd });
                    await api('/api/notes', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            subject_id: subj.id,
                            title: 'Ghi chu sach se',
                            content_md: 'Noi dung on tap khong co emoji',
                        }),
                    });
                    await refreshAll();
                    return subj.id;
                }""")
                page.wait_for_timeout(150)

                user_strings = page.evaluate("""async () => {
                    const out = [];
                    for (const s of state.subjects || []) {
                        if (s.name) out.push(s.name);
                        if (s.description) out.push(s.description);
                    }
                    try {
                        const notes = await api('/api/notes');
                        for (const n of notes || []) {
                            if (n.title) out.push(n.title);
                            if (n.content_md) out.push(n.content_md);
                        }
                    } catch (_) {}
                    return out;
                }""")

                # H3: #topProgress matches #sidebarTodayDone/#sidebarTodayTarget and #mobileTodayDone/#mobileTodayTarget using the planned size for the mood (no mood = normal)
                initial_counts = page.evaluate("""() => ({
                    top: document.getElementById('topProgress').innerText.trim(),
                    done: document.getElementById('sidebarTodayDone').innerText.trim(),
                    target: document.getElementById('sidebarTodayTarget').innerText.trim(),
                    mDone: document.getElementById('mobileTodayDone').textContent.trim(),
                    mTarget: document.getElementById('mobileTodayTarget').textContent.trim(),
                })""")
                assert initial_counts["top"] == f"{initial_counts['done']}/{initial_counts['target']}"
                assert initial_counts["done"] == initial_counts["mDone"]
                assert initial_counts["target"] == initial_counts["mTarget"]

                mood_counts = page.evaluate("""async () => {
                    const prevDone = state.bootstrap.studied_today_count;
                    const prevLimit = state.bootstrap.daily_gen_limit;
                    const prevMood = state.today_mood;
                    const prevPlan = state.dailyPlan;
                    state.dailyPlan = {
                        ...prevPlan,
                        sessions: {},
                        bySubject: { [state.activeSubjectId]: { tired: 6, normal: 11, hyped: 21 } },
                    };
                    // Answers alone (no session today) must not move x.
                    state.bootstrap.studied_today_count = 4;
                    state.bootstrap.daily_gen_limit = 30;
                    const snap = {};
                    for (const [label, mood] of [['none', null], ['tired', 'tired'], ['normal', 'normal'], ['hyped', 'hyped']]) {
                        state.today_mood = mood;
                        renderTopbar();
                        snap[label] = {
                            top: document.getElementById('topProgress').innerText.trim(),
                            done: document.getElementById('sidebarTodayDone').innerText.trim(),
                            target: document.getElementById('sidebarTodayTarget').innerText.trim(),
                            mTarget: document.getElementById('mobileTodayTarget').textContent.trim(),
                        };
                    }
                    state.bootstrap.studied_today_count = prevDone;
                    state.bootstrap.daily_gen_limit = prevLimit;
                    state.today_mood = prevMood;
                    state.dailyPlan = prevPlan;
                    renderTopbar();
                    return snap;
                }""")
                assert mood_counts["none"] == {"top": "0/11", "done": "0", "target": "11", "mTarget": "11"}
                assert mood_counts["tired"] == {"top": "0/6", "done": "0", "target": "6", "mTarget": "6"}
                assert mood_counts["normal"] == {"top": "0/11", "done": "0", "target": "11", "mTarget": "11"}
                assert mood_counts["hyped"] == {"top": "0/21", "done": "0", "target": "21", "mTarget": "21"}

                # 1. Home
                home_text = page.evaluate("""() => [
                    document.querySelector('.topbar').innerText,
                    document.getElementById('page-home').innerText,
                    document.querySelector('.bottom-nav').innerText,
                ].join('\\n')""")
                assert _find_ui_emojis(home_text, user_strings) == []
                assert page.locator("#subjectGrid .subject-tile svg").count() >= 1

                # 2. Subject detail
                page.evaluate(f"openSubjectDetail({subj_id})")
                page.wait_for_selector("#subjectDetailModal:not(.hidden)")
                page.wait_for_timeout(200)
                detail_text = page.locator("#subjectDetailModal").inner_text()
                assert _find_ui_emojis(detail_text, user_strings) == []
                assert page.locator("#detailIcon svg").count() == 1
                page.evaluate("closeModal('subjectDetailModal')")

                # 3. Path
                page.evaluate(f"state.activeSubjectId = {subj_id};")
                page.click('.nav-item[data-tab="path"]')
                page.wait_for_selector("#page-path.active #railMap")
                path_text = page.locator("#page-path").inner_text()
                assert _find_ui_emojis(path_text, user_strings) == []
                assert page.locator("#page-path .rail-node svg").count() >= 1

                # 4. Study Arena: Choose + Quiz (including feedback)
                page.click("#nextDayBtn")
                page.wait_for_selector("#railPop .rail-pop-quiz")
                page.click("#railPop .rail-pop-quiz")
                page.wait_for_selector("#studyModal:not(.hidden)")
                page.wait_for_selector("#quizOptions .quiz-opt")
                quiz_q_strings = page.evaluate("""() => {
                    const out = [];
                    for (const q of state.arena?.questions || []) {
                        if (q.question) out.push(q.question);
                        if (q.explanation) out.push(q.explanation);
                        if (q.source_excerpt) out.push(q.source_excerpt);
                        if (q.flashcard_front) out.push(q.flashcard_front);
                        if (q.flashcard_back) out.push(q.flashcard_back);
                        for (const o of q.options || []) out.push(o);
                    }
                    return out;
                }""")
                all_user_strings = user_strings + quiz_q_strings
                page.locator("#quizOptions .quiz-opt").first.click()
                sure_btn = page.get_by_role("button", name="Chắc chắn", exact=True)
                if sure_btn.is_visible():
                    sure_btn.click()
                page.wait_for_selector("#quizFeedback .feedback-box")
                quiz_text = page.locator("#studyModal").inner_text()
                assert _find_ui_emojis(quiz_text, all_user_strings) == []
                page.evaluate("closeStudyArena()")
                page.wait_for_selector("#studyModal", state="hidden")

                # 5. Study Arena: Flashcard
                page.click("#nextDayBtn")
                page.click("#railPop .rail-pop-flash")
                pick_first_card(page)
                page.click("#flashcardEl")
                fc_text = page.locator("#studyModal").inner_text()
                assert _find_ui_emojis(fc_text, all_user_strings) == []
                page.evaluate("closeStudyArena()")
                page.wait_for_selector("#studyModal", state="hidden")

                # 6. Notes
                page.click('.nav-item[data-tab="notes"]')
                page.wait_for_selector("#page-notes.active #notesList .gc-o:not(.gc-moi)")
                notes_text = page.locator("#page-notes").inner_text()
                assert _find_ui_emojis(notes_text, all_user_strings) == []

                # 7. Profile
                page.click('.nav-item[data-tab="profile"]')
                page.wait_for_selector("#page-profile.active")
                profile_text = page.locator("#page-profile").inner_text()
                assert _find_ui_emojis(profile_text, all_user_strings) == []

                assert errors == [], f"Console/page errors: {errors}"
            finally:
                ctx.close()
        finally:
            browser.close()


def test_mood_card_description_uses_elevated_secondary():
    """.mood-card-desc also sits on the elevated (active) card, where --text-secondary is 4.38:1."""
    css = (Path(__file__).resolve().parents[2] / "frontend" / "css" / "style.css").read_text(encoding="utf-8")
    rule = css.split(".mood-card-desc {", 1)[1].split("}", 1)[0]
    assert "var(--text-secondary-elevated)" in rule


def test_sw_cache_name_is_v32():
    sw_text = (ROOT_DIR / "frontend" / "sw.js").read_text(encoding="utf-8")
    assert int(sw_text.split('const CACHE_NAME = "focusdeck-v', 1)[1].split('"', 1)[0]) >= 32


def test_persisted_mood_scoped_to_local_date_and_user():
    """Yesterday's mood or another user's mood must not apply when bootstrap.today_mood is null."""
    yesterday = datetime.now() - timedelta(days=1)
    today = datetime.now()

    with _ShellIsolatedServer() as srv:
        token = _get_or_create_auth_token(srv.url)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                ctx = browser.new_context(viewport={"width": 1280, "height": 800})
                try:
                    page = ctx.new_page()
                    errors = []
                    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
                    page.on("pageerror", lambda e: errors.append(str(e)))

                    page.clock.set_fixed_time(yesterday)
                    page.goto(f"{srv.url}/api/health")
                    page.evaluate(
                        f"""() => {{
                            localStorage.setItem('auth_token', '{token}');
                            localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                        }}"""
                    )
                    page.goto(srv.url, wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)

                    # Pick mood yesterday while offline so /api/mood doesn't write today's server date;
                    # sync pushes the queued mood event with yesterday's local date.
                    ctx.set_offline(True)
                    page.click("#accountTriggerBtn")
                    page.wait_for_selector("#accountMoodBtn")
                    page.click("#accountMoodBtn")
                    page.wait_for_selector("#moodModal:not(.hidden)")
                    page.click("#moodCardHyped")
                    page.wait_for_selector("#moodModal", state="hidden")
                    assert page.evaluate("() => state.today_mood") == "hyped"
                    # No subject yet, so nothing is planned whatever the mood.
                    assert page.locator("#topProgress").text_content().strip() == "0/0"

                    ctx.set_offline(False)
                    page.evaluate("async () => { await FocusDeckSync.sync(true); }")
                    page.wait_for_function(
                        "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 0",
                        timeout=5000,
                    )

                    # Returning user on today's local date: server bootstrap.today_mood is null
                    page.clock.set_fixed_time(today)
                    page.reload(wait_until="networkidle")
                    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)

                    progress_today = page.evaluate("""() => ({
                        bootMood: state.bootstrap.today_mood,
                        stateMood: state.today_mood,
                        top: document.getElementById('topProgress').textContent.trim(),
                        sidebarTarget: document.getElementById('sidebarTodayTarget').textContent.trim(),
                        mobileTarget: document.getElementById('mobileTodayTarget').textContent.trim(),
                    })""")
                    assert progress_today["bootMood"] is None
                    assert progress_today["stateMood"] is None
                    assert progress_today["top"] == "0/0"
                    assert progress_today["sidebarTarget"] == "0"
                    assert progress_today["mobileTarget"] == "0"

                    page.click("#accountTriggerBtn")
                    page.wait_for_selector("#accountMoodBtn")
                    page.click("#accountMoodBtn")
                    page.wait_for_selector("#moodModal:not(.hidden)")
                    modal_state = page.evaluate("""() => ({
                        label: document.getElementById('currentMoodLabel').textContent.trim(),
                        activeCards: Array.from(document.querySelectorAll('#moodModal .mood-card.active')).map(el => el.id),
                    })""")
                    assert modal_state["label"] == "Chưa chọn"
                    assert modal_state["activeCards"] == []

                    # Now user-0 picks 'tired' today, then another user (user-1) opens the app in the same origin
                    page.click("#moodCardTired")
                    page.wait_for_selector("#moodModal", state="hidden")
                    assert page.evaluate("() => state.today_mood") == "tired"
                    assert page.locator("#topProgress").text_content().strip() == "0/0"

                    page2 = ctx.new_page()
                    page2_errors = []
                    page2.on("console", lambda m: m.type == "error" and page2_errors.append(m.text))
                    page2.on("pageerror", lambda e: page2_errors.append(str(e)))
                    page2.clock.set_fixed_time(today)

                    def _route_user1(route):
                        url = route.request.url
                        if url.endswith("/api/auth/me"):
                            route.fulfill(
                                status=200,
                                content_type="application/json",
                                body=json.dumps({"user": {"id": "user-1", "username": "user-1"}}),
                            )
                        elif url.endswith("/api/bootstrap"):
                            route.fulfill(
                                status=200,
                                content_type="application/json",
                                body=json.dumps({
                                    "user_id": "user-1",
                                    "today": today.strftime("%Y-%m-%d"),
                                    "streak": 0,
                                    "studied_today_count": 0,
                                    "should_show_mood_popup": False,
                                    "daily_gen_used": 0,
                                    "daily_gen_limit": 25,
                                    "questions_per_session": 10,
                                    "ask_confidence": True,
                                    "subject_count": 0,
                                    "today_mood": None,
                                }),
                            )
                        else:
                            route.continue_()

                    page2.route("**/api/**", _route_user1)
                    page2.goto(f"{srv.url}/api/health")
                    page2.evaluate(
                        f"""() => {{
                            localStorage.setItem('auth_token', '{token}');
                            localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-1', username: 'user-1' }}));
                        }}"""
                    )
                    page2.goto(srv.url, wait_until="networkidle")
                    page2.wait_for_function("() => state.bootstrap && state.bootstrap.user_id === 'user-1'", timeout=5000)

                    u1_state = page2.evaluate("""() => ({
                        stateMood: state.today_mood,
                        top: document.getElementById('topProgress').textContent.trim(),
                        sidebarTarget: document.getElementById('sidebarTodayTarget').textContent.trim(),
                        mobileTarget: document.getElementById('mobileTodayTarget').textContent.trim(),
                    })""")
                    assert u1_state == {
                        "stateMood": None,
                        "top": "0/0",
                        "sidebarTarget": "0",
                        "mobileTarget": "0",
                    }
                    page2.click("#accountTriggerBtn")
                    page2.wait_for_selector("#accountMoodBtn")
                    page2.click("#accountMoodBtn")
                    page2.wait_for_selector("#moodModal:not(.hidden)")
                    assert page2.locator("#currentMoodLabel").text_content().strip() == "Chưa chọn"
                    assert page2.locator("#moodModal .mood-card.active").count() == 0

                    assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
                    assert page2_errors == []
                finally:
                    ctx.close()
            finally:
                browser.close()


def _create_second_user_in_db(data_dir: str, user_id: str, username: str, password: str) -> None:
    import sqlite3
    from backend.app.auth import hash_password

    db_path = Path(data_dir) / "moodlearn.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "INSERT INTO users (id, username, password_hash, created_at) VALUES (?, ?, ?, datetime('now'))",
            (user_id, username, hash_password(password)),
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES (?, 25, 10)",
            (user_id,),
        )
        conn.commit()
    finally:
        conn.close()


def test_logout_and_user_switch_isolates_cache_and_preserves_sync_queue(tmp_path):
    """Logout/user switch clears per-user mood/progress/cache, never trusts cached bootstrap, and preserves user A's sync_queue."""
    from conftest import answer_quiz

    doc_file = tmp_path / "isolation_doc.md"
    doc_file.write_text(glossary("Thuật toán"), encoding="utf-8")

    with _ShellIsolatedServer() as srv:
        _get_or_create_auth_token(srv.url)
        _create_second_user_in_db(srv.tmp_dir, "user-1", "user-1", "SuperSecret12345!")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                ctx = browser.new_context(viewport={"width": 1280, "height": 800})
                try:
                    page = ctx.new_page()
                    errors = []
                    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
                    page.on("pageerror", lambda e: errors.append(str(e)))

                    # 1. Real UI login as user-0
                    page.goto(srv.url, wait_until="networkidle")
                    page.wait_for_selector("#authModal:not(.hidden)", timeout=5000)
                    page.fill("#authUsernameInput", "user-0")
                    page.fill("#authPasswordInput", "SuperSecret12345!")
                    page.click("#authLoginBtn")
                    page.wait_for_function("() => state.bootstrap && state.bootstrap.user_id === 'user-0'", timeout=5000)

                    # Register SW and reload so real offline reload works
                    page.evaluate("async () => { if (navigator.serviceWorker) await navigator.serviceWorker.ready; }")
                    page.reload(wait_until="networkidle")
                    page.wait_for_function(
                        "() => state.bootstrap && state.bootstrap.user_id === 'user-0' && navigator.serviceWorker.controller !== null",
                        timeout=5000,
                    )

                    # 2. User A picks 'hyped' mood, creates subject, uploads doc, answers 1 online + 1 offline
                    page.click("#accountTriggerBtn")
                    page.wait_for_selector("#accountMoodBtn")
                    page.click("#accountMoodBtn")
                    page.wait_for_selector("#moodModal:not(.hidden)")
                    page.click("#moodCardHyped")
                    page.wait_for_selector("#moodModal", state="hidden")

                    page.evaluate("""async () => {
                        await api('/api/subjects', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ name: 'Môn Bí Mật A', description: 'Riêng của A', icon: '🧠', color: '#FF9F43' }),
                        });
                        await refreshAll();
                    }""")
                    page.wait_for_selector("#subjectGrid .subject-tile", timeout=5000)
                    page.locator("#subjectGrid .subject-tile").first.locator(".tile-doc-btn").click()
                    page.wait_for_selector("#subjectDetailModal:not(.hidden)", timeout=4000)
                    page.locator("#detailFileUpload").set_input_files(str(doc_file))
                    page.wait_for_selector("#detailQuestionGroups .chapter-group-card", timeout=20000)
                    page.click("#subjectDetailModal button[aria-label='Đóng']")
                    page.wait_for_selector("#subjectDetailModal", state="hidden")

                    # Start quiz, answer Q1 online, then go offline and answer Q2 so evA remains queued
                    page.locator("#subjectGrid .subject-tile .tile-mini-btn.primary").first.click()
                    page.wait_for_selector(".lesson-way[data-way='quiz']", timeout=10000)
                    page.locator(".lesson-way[data-way='quiz']").click()
                    page.wait_for_selector("#quizOptions .quiz-opt", timeout=10000)
                    planned = page.evaluate("() => state.arena.session.total_questions")
                    assert planned > 2
                    answer_quiz(page, 0)
                    page.wait_for_function(
                        "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 0",
                        timeout=5000,
                    )
                    page.click("#arenaNextBtn")
                    page.wait_for_selector("#quizOptions .quiz-opt", timeout=5000)

                    ctx.set_offline(True)
                    answer_quiz(page, 0)
                    page.wait_for_function(
                        "(n) => document.getElementById('topProgress').textContent.trim() === `2/${n}`",
                        arg=planned,
                        timeout=5000,
                    )
                    ev_a_id = page.evaluate("async () => (await FocusDeckDB.getPendingSyncEvents())[0].event_id")
                    page.click("#studyModal .arena-close-btn")
                    page.wait_for_selector("#studyModal", state="hidden")

                    # 3. User A logs out via real UI while offline
                    page.click("#accountTriggerBtn")
                    page.wait_for_selector("#accountModal:not(.hidden)")
                    page.locator("#accountModal button", has_text="Đăng xuất").click()
                    page.locator("#confirmYes").click()
                    page.wait_for_selector("#authModal:not(.hidden)", timeout=5000)

                    after_logout = page.evaluate("""async () => ({
                        authToken: localStorage.getItem('auth_token'),
                        authUser: localStorage.getItem('auth_user'),
                        todayMoodKey: localStorage.getItem('today_mood'),
                        todayMoodMetaKey: localStorage.getItem('today_mood_meta'),
                        stateMood: state.today_mood,
                        stateBoot: state.bootstrap,
                        stateProgress: state.progress,
                        stateGame: state.game,
                        stateSubjects: state.subjects,
                        dailyPlan: state.dailyPlan,
                        topProgress: document.getElementById('topProgress').textContent.trim(),
                        sidebarDone: document.getElementById('sidebarTodayDone').textContent.trim(),
                        sidebarTarget: document.getElementById('sidebarTodayTarget').textContent.trim(),
                        sidebarStreak: document.getElementById('sidebarStreakCount').textContent.trim(),
                        idbBoot: await FocusDeckDB.getMeta('bootstrap', null),
                        idbProgress: await FocusDeckDB.getMeta('progress', null),
                        idbGame: await FocusDeckDB.getMeta('game', null),
                        idbSubjects: await FocusDeckDB.getSubjects(),
                        rawSyncQueue: await FocusDeckDB.getAll('sync_queue'),
                    })""")
                    assert after_logout["authToken"] is None
                    assert after_logout["authUser"] is None
                    assert after_logout["todayMoodKey"] is None
                    assert after_logout["todayMoodMetaKey"] is None
                    assert after_logout["stateMood"] is None
                    assert after_logout["stateBoot"] is None
                    assert after_logout["stateProgress"] is None
                    assert after_logout["stateGame"] is None
                    assert after_logout["stateSubjects"] == []
                    assert after_logout["dailyPlan"] is None
                    assert after_logout["topProgress"] == "0/0"
                    assert after_logout["sidebarDone"] == "0"
                    assert after_logout["sidebarTarget"] == "0"
                    assert after_logout["sidebarStreak"] == "0"
                    assert after_logout["idbBoot"] is None
                    assert after_logout["idbProgress"] is None
                    assert after_logout["idbGame"] is None
                    assert after_logout["idbSubjects"] == []
                    assert any(ev["event_id"] == ev_a_id for ev in after_logout["rawSyncQueue"]), "User A sync_queue must be preserved on logout"

                    # 4. Back online: User B logs in via real UI; must never send or see User A's queue/data
                    pushed_event_ids_for_b = []

                    def _spy_push(route):
                        try:
                            body = json.loads(route.request.post_data or "{}")
                            for ev in body.get("events", []):
                                pushed_event_ids_for_b.append(ev.get("event_id"))
                        except Exception:
                            pass
                        route.continue_()

                    page.route("**/api/sync/push", _spy_push)
                    ctx.set_offline(False)
                    page.fill("#authUsernameInput", "user-1")
                    page.fill("#authPasswordInput", "SuperSecret12345!")
                    page.click("#authLoginBtn")
                    page.wait_for_function("() => state.bootstrap && state.bootstrap.user_id === 'user-1'", timeout=5000)
                    page.evaluate("async () => { await FocusDeckSync.sync(true); }")
                    page.wait_for_timeout(200)

                    assert ev_a_id not in pushed_event_ids_for_b, "User A's unsent event must NOT be sent under User B's token"
                    user_b_online = page.evaluate("""async () => ({
                        mood: state.today_mood,
                        topProgress: document.getElementById('topProgress').textContent.trim(),
                        subjectCount: state.subjects.length,
                        syncText: document.getElementById('syncStatusText').textContent.trim(),
                        rawSyncQueue: await FocusDeckDB.getAll('sync_queue'),
                    })""")
                    assert user_b_online["mood"] is None
                    assert user_b_online["topProgress"] == "0/0"
                    assert user_b_online["subjectCount"] == 0
                    assert "Chờ đồng bộ" not in user_b_online["syncText"]
                    assert any(ev["event_id"] == ev_a_id for ev in user_b_online["rawSyncQueue"]), "User A sync_queue must still exist"

                    # 5. User B offline reload + poisoned cached bootstrap claiming user-0 must never leak User A's mood/progress
                    page.evaluate("""async () => {
                        await FocusDeckDB.setMeta('bootstrap', {
                            user_id: 'user-0',
                            today: formatLocalDate(new Date()),
                            today_mood: 'tired',
                            studied_today_count: 9,
                            streak: 42,
                        });
                        localStorage.setItem('today_mood', 'tired');
                        localStorage.setItem('today_mood_meta', JSON.stringify({
                            mood: 'tired',
                            date: formatLocalDate(new Date()),
                            user: 'user-0',
                        }));
                    }""")
                    ctx.set_offline(True)
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_function("() => typeof state !== 'undefined' && state.authUser && state.authUser.id === 'user-1'", timeout=5000)
                    page.wait_for_timeout(250)

                    user_b_offline = page.evaluate("""() => ({
                        mood: state.today_mood,
                        boot: state.bootstrap,
                        topProgress: document.getElementById('topProgress').textContent.trim(),
                        sidebarDone: document.getElementById('sidebarTodayDone').textContent.trim(),
                        sidebarTarget: document.getElementById('sidebarTodayTarget').textContent.trim(),
                        sidebarStreak: document.getElementById('sidebarStreakCount').textContent.trim(),
                    })""")
                    assert user_b_offline["mood"] is None
                    assert user_b_offline["boot"] is None
                    assert user_b_offline["topProgress"] == "0/0"
                    assert user_b_offline["sidebarDone"] == "0"
                    assert user_b_offline["sidebarTarget"] == "0"
                    assert user_b_offline["sidebarStreak"] == "0"

                    # 6. User B logs out, User A logs back in online -> User A's preserved event syncs and progress is 2/planned
                    page.unroute("**/api/sync/push")
                    ctx.set_offline(False)
                    page.click("#accountTriggerBtn")
                    page.wait_for_selector("#accountModal:not(.hidden)")
                    page.locator("#accountModal button", has_text="Đăng xuất").click()
                    page.locator("#confirmYes").click()
                    page.wait_for_selector("#authModal:not(.hidden)", timeout=5000)

                    page.fill("#authUsernameInput", "user-0")
                    page.fill("#authPasswordInput", "SuperSecret12345!")
                    page.click("#authLoginBtn")
                    page.wait_for_function("() => state.bootstrap && state.bootstrap.user_id === 'user-0'", timeout=5000)
                    page.evaluate("async () => { await FocusDeckSync.sync(true); await refreshAll(); }")
                    page.wait_for_function(
                        "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 0 && state.bootstrap && state.bootstrap.studied_today_count === 2",
                        timeout=5000,
                    )
                    assert page.locator("#topProgress").text_content().strip() == f"2/{planned}"
                    assert any("Môn Bí Mật A" in t for t in page.locator("#subjectGrid .subject-tile").all_inner_texts())
                    assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
                finally:
                    ctx.close()
            finally:
                browser.close()
