"""Test E2E cho Tab Switch UI Motion trên Floating Pill Dock 5 mục."""
import json
import urllib.request
from playwright.sync_api import sync_playwright


def get_or_create_auth_token(server_url):
    """Lấy hoặc tạo token xác thực cho user-0."""
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "TabSwitchDevice",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{server_url}/api/auth/setup",
        data=setup_data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode())
            return data["token"]
    except Exception:
        login_data = json.dumps({
            "username": "user-0",
            "password": "SuperSecret12345!",
            "device_name": "TabSwitchDevice",
        }).encode("utf-8")
        req2 = urllib.request.Request(
            f"{server_url}/api/auth/login",
            data=login_data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req2) as resp2:
            data = json.loads(resp2.read().decode())
            return data["token"]


def test_tab_switch_sliding_pill_and_direction_aware(live_server):
    token = get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        try:
            page = ctx.new_page()

            console_errors = []
            page.on("console", lambda m: m.type == "error" and console_errors.append(m.text))

            page.goto(f"{live_server}/api/health")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                localStorage.setItem('today_mood', 'normal');
            }}""")
            page.goto(live_server, wait_until="networkidle")
            page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")

            # 1. Floating pill dock có 4 nút và navIndicator
            assert page.locator(".bottom-nav-inner").count() == 1
            assert page.locator(".nav-item").count() == 4
            indicator = page.locator("#navIndicator")
            assert indicator.count() == 1

            # 2. Tab mặc định: Trang chủ (index 1)
            home_btn = page.locator('.nav-item[data-tab="home"]')
            assert "active" in (home_btn.get_attribute("class") or "")

            page.wait_for_timeout(200)
            indicator_style = indicator.get_attribute("style") or ""
            assert "width" in indicator_style, f"Indicator phải có width, style: {indicator_style}"
            assert "translateX" in indicator_style, f"Indicator phải có translateX, style: {indicator_style}"

            # 3. Chuyển từ 'home' (1) -> 'path' (2): slide-from-right và indicator hiện rõ
            page.click('.nav-item[data-tab="path"]')
            page.wait_for_timeout(260)
            path_classes = page.locator("#page-path").get_attribute("class") or ""
            assert "active" in path_classes
            assert "slide-from-right" in path_classes
            assert indicator.evaluate("el => window.getComputedStyle(el).opacity") == "1"

            # 4. Chuyển từ 'path' (2) -> 'home' (1): slide-from-left
            page.click('.nav-item[data-tab="home"]')
            page.wait_for_timeout(120)
            home_classes = page.locator("#page-home").get_attribute("class") or ""
            assert "active" in home_classes
            assert "slide-from-left" in home_classes

            # 5. Chuyển sang tab 'profile' (0 < 1): slide-from-left
            page.click('.nav-item[data-tab="profile"]')
            page.wait_for_timeout(120)
            profile_classes = page.locator("#page-profile").get_attribute("class") or ""
            assert "active" in profile_classes
            assert "slide-from-left" in profile_classes

            # 6. Icon spring animation
            icon_anim = page.evaluate(
                "() => window.getComputedStyle(document.querySelector('.nav-item.active .nav-icon')).animationName"
            )
            assert "tabIconSpring" in icon_anim

            # 7. Không tràn ngang ở 390px và 0 console errors
            assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
            assert len(console_errors) == 0, f"Có console errors: {console_errors}"
        finally:
            ctx.close()
            browser.close()
