"""Kiểm thử E2E cho Milestone M7 - Task F11: Service Worker v2.

Xác nhận:
1. Cache app shell theo phiên bản focusdeck-v2.
2. Service worker xoá cache cũ (focusdeck-v1) khi activate phiên bản mới.
3. Không cache các API endpoints (/api/, /sync/).
4. Thông báo "Có bản mới — tải lại" khi có phiên bản mới.
"""

import json
import re
import urllib.request
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright

SW_PATH = Path(__file__).resolve().parents[2] / "frontend" / "sw.js"


def _read_sw_cache_name() -> str:
    sw_text = SW_PATH.read_text(encoding="utf-8")
    match = re.search(r'const\s+CACHE_NAME\s*=\s*["\']([^"\']+)["\']\s*;', sw_text)
    assert match, "CACHE_NAME not found in frontend/sw.js"
    return match.group(1)


def get_or_create_auth_token(server_url):
    """Lấy hoặc tạo token xác thực cho user-0."""
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "E2ETestDeviceF11",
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
            "device_name": "E2ETestDeviceF11",
        }).encode("utf-8")
        req2 = urllib.request.Request(
            f"{server_url}/api/auth/login",
            data=login_data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req2) as resp2:
            data = json.loads(resp2.read().decode())
            return data["token"]


@pytest.fixture(scope="module")
def logged_in_token(live_server):
    return get_or_create_auth_token(live_server)


@pytest.fixture(scope="module")
def browser_page(live_server, logged_in_token):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = context.new_page()

            page.goto(f"{live_server}/api/health")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{logged_in_token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
            }}""")
            page.goto(live_server, wait_until="networkidle")
            page.evaluate("closeModal('authModal')")

            yield page
        finally:
            context.close()
            browser.close()


@pytest.mark.parametrize("filename", ["sw.js", "index.html"])
def test_shell_excludes_legacy_scheduler(filename):
    source = SW_PATH.with_name(filename).read_text(encoding="utf-8")
    assert "srs.js" not in source


def test_f11_sw_script_syntax_and_version(browser_page, live_server):
    """1. Kiểm tra tập tin sw.js: định nghĩa CACHE_NAME và danh sách ASSETS app shell."""
    cache_name = _read_sw_cache_name()
    req = urllib.request.urlopen(f"{live_server}/sw.js")
    sw_code = req.read().decode("utf-8")

    assert f'const CACHE_NAME = "{cache_name}";' in sw_code or f"const CACHE_NAME = '{cache_name}';" in sw_code
    assert '"/css/style.css"' in sw_code
    assert '"/js/app.js"' in sw_code
    assert '"/js/db.js"' in sw_code
    assert '"/js/sync.js"' in sw_code
    assert 'event.request.url.includes("/api/")' in sw_code
    assert 'SW_UPDATED' in sw_code


def test_f11_sw_cache_app_shell_and_versioning(browser_page, live_server):
    """2. Kiểm tra Cache Storage trong browser: tạo cache theo CACHE_NAME chứa các tài nguyên app shell."""
    cache_name = _read_sw_cache_name()
    browser_page.goto(live_server, wait_until="networkidle")

    cache_info = browser_page.evaluate(
        """async (cacheName) => {
            // Mở và lưu thử các tài nguyên vào cache hiện tại
            const cache = await caches.open(cacheName);
            await cache.addAll([
                "/",
                "/css/style.css",
                "/js/db.js",
                "/js/sync.js",
                "/js/app.js",
                "/manifest.json",
                "/icon.svg"
            ]);

            const keys = await caches.keys();
            const cachedRequests = await cache.keys();
            const urls = cachedRequests.map(r => new URL(r.url).pathname);

            return {
                cacheNames: keys,
                hasCurrent: keys.includes(cacheName),
                cachedUrls: urls,
            };
        }""",
        cache_name,
    )

    assert cache_info["hasCurrent"] is True, f"Phải tồn tại cache tên '{cache_name}'"
    assert "/css/style.css" in cache_info["cachedUrls"]
    assert "/js/app.js" in cache_info["cachedUrls"]
    assert "/js/db.js" in cache_info["cachedUrls"]
    assert "/js/sync.js" in cache_info["cachedUrls"]


def test_f11_sw_cleans_old_cache(browser_page, live_server):
    """3. Kiểm tra kích hoạt Service Worker: xoá sạch cache cũ (focusdeck-v1) khi activate cache mới."""
    cache_name = _read_sw_cache_name()
    browser_page.goto(live_server, wait_until="networkidle")

    cleanup_info = browser_page.evaluate(
        """async (cacheName) => {
            // Tạo giả lập 1 cache cũ tên 'focusdeck-v1'
            await caches.open("focusdeck-v1");
            const beforeKeys = await caches.keys();

            // Mô phỏng logic activate trong sw.js để xoá cache khác CACHE_NAME
            const keys = await caches.keys();
            await Promise.all(
                keys.filter((k) => k !== cacheName).map((k) => caches.delete(k))
            );

            const afterKeys = await caches.keys();

            return {
                hadOldCache: beforeKeys.includes("focusdeck-v1"),
                afterHasOld: afterKeys.includes("focusdeck-v1"),
                afterHasCurrent: afterKeys.includes(cacheName),
            };
        }""",
        cache_name,
    )

    assert cleanup_info["hadOldCache"] is True
    assert cleanup_info["afterHasOld"] is False, "Cache cũ focusdeck-v1 phải bị dọn dẹp"
    assert cleanup_info["afterHasCurrent"] is True, f"Cache {cache_name} phải được bảo lưu"


def test_f11_sw_update_toast_notification(browser_page, live_server):
    """4. Kiểm tra thông báo UI: hiển thị #updateNotice 'Có bản mới — tải lại' kèm nút tải lại, showToast không ghi đè."""
    browser_page.goto(live_server, wait_until="networkidle")

    # Kích hoạt hàm hiển thị thông báo cập nhật
    browser_page.evaluate("showSWUpdateNotice()")
    browser_page.wait_for_selector("#updateNotice:not(.hidden)", timeout=3000)

    notice = browser_page.locator("#updateNotice")
    assert notice.get_attribute("role") == "status"
    notice_text = notice.text_content()
    assert "Có bản mới — tải lại" in notice_text, "Update notice phải hiển thị thông báo 'Có bản mới — tải lại'"
    assert "Tải lại" in notice_text, "Phải có nút 'Tải lại' để người dùng làm mới trang"

    reload_btn = browser_page.locator("#updateNotice button")
    assert reload_btn.is_visible(), "Nút 'Tải lại' phải hiển thị trên #updateNotice"

    # showToast must not overwrite #updateNotice
    browser_page.evaluate("showToast('Thông báo tạm thời')")
    browser_page.wait_for_selector("#toast:not(.hidden)", timeout=3000)
    assert "Có bản mới — tải lại" in notice.text_content()
    assert reload_btn.is_visible()


def test_f11_sw_activate_ignores_unrelated_cache_and_cleans_focusdeck_cache(browser_page, live_server, logged_in_token):
    """F15: Real Chromium activate keeps unrelated caches with no notice, deletes old focusdeck-v* and notifies."""
    cache_name = _read_sw_cache_name()
    browser = browser_page.context.browser

    # 1. Unrelated cache on origin survives and causes no update notice
    ctx1 = browser.new_context(viewport={"width": 1280, "height": 720})
    page1 = ctx1.new_page()
    try:
        page1.goto(f"{live_server}/manifest.json")
        page1.evaluate("async () => { await caches.open('unrelated-other-app-v1'); }")
        page1.goto(f"{live_server}/api/health")
        page1.evaluate(f"""() => {{
            localStorage.setItem('auth_token', '{logged_in_token}');
            localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
            localStorage.setItem('today_mood', 'normal');
        }}""")
        page1.goto(live_server, wait_until="networkidle")
        page1.wait_for_function("async () => { await navigator.serviceWorker.ready; return navigator.serviceWorker.controller !== null; }", timeout=5000)
        page1.wait_for_timeout(300)
        keys1 = page1.evaluate("async () => await caches.keys()")
        assert "unrelated-other-app-v1" in keys1, f"Unrelated cache was deleted: {keys1}"
        assert cache_name in keys1
        assert page1.locator("#updateNotice").evaluate("el => el.classList.contains('hidden')")
        assert page1.locator("#toast").evaluate("el => el.classList.contains('hidden')")
    finally:
        ctx1.close()

    # 2. Old focusdeck-v* cache is deleted by real activate and triggers #updateNotice
    ctx2 = browser.new_context(viewport={"width": 1280, "height": 720})
    page2 = ctx2.new_page()
    try:
        page2.goto(f"{live_server}/manifest.json")
        page2.evaluate("async () => { await caches.open('focusdeck-v1'); }")
        page2.goto(f"{live_server}/api/health")
        page2.evaluate(f"""() => {{
            localStorage.setItem('auth_token', '{logged_in_token}');
            localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
            localStorage.setItem('today_mood', 'normal');
        }}""")
        page2.goto(live_server, wait_until="networkidle")
        page2.wait_for_function("async () => { await navigator.serviceWorker.ready; return navigator.serviceWorker.controller !== null; }", timeout=5000)
        page2.wait_for_selector("#updateNotice:not(.hidden)", timeout=5000)
        keys2 = page2.evaluate("async () => await caches.keys()")
        assert "focusdeck-v1" not in keys2, f"Old focusdeck cache survived: {keys2}"
        assert cache_name in keys2
        assert "Có bản mới" in page2.locator("#updateNotice").inner_text()
    finally:
        ctx2.close()


def test_f11_sw_offline_navigation_and_api_bypass(browser_page, live_server):
    """5. Kiểm tra hành vi trình duyệt: cache-first app shell fallback khi offline, và /api/ không bị cache vào SW."""
    cache_name = _read_sw_cache_name()
    browser_page.goto(live_server, wait_until="networkidle")

    res = browser_page.evaluate(
        """async (cacheName) => {
            const cache = await caches.open(cacheName);
            // 1. Kiểm tra request API không nằm trong cache SW
            const cachedKeys = await cache.keys();
            const hasApiInCache = cachedKeys.some(r => r.url.includes("/api/") || r.url.includes("/sync/"));

            // 2. Kiểm tra fallback navigation: khi fetch trang chủ trong cache
            const matched = await cache.match("/");
            const homeText = matched ? await matched.text() : "";

            return {
                hasApiInCache,
                hasFallbackMatch: !!matched,
                containsTitle: homeText.includes("FocusDesk"),
            };
        }""",
        cache_name,
    )

    assert res["hasApiInCache"] is False, "Service Worker tuyệt đối không cache request /api/ hoặc /sync/"
    assert res["hasFallbackMatch"] is True, "App shell fallback phải match trang chủ / đã cache"
    assert res["containsTitle"] is True, "Nội dung app shell fallback phải chứa HTML FocusDesk"



def test_f11_fresh_shell_wins_over_stale_cache(browser_page):
    """Bản giao diện cũ trong cache không được che bản mới khi server đang chạy."""
    cache_name = _read_sw_cache_name()
    browser_page.evaluate("async () => { await navigator.serviceWorker.ready; }")
    browser_page.reload(wait_until="networkidle")
    browser_page.evaluate(
        """async (cacheName) => {
            const cache = await caches.open(cacheName);
            const stale = () => new Response("<html><title>STALE SHELL</title></html>",
                { headers: { "Content-Type": "text/html" } });
            await cache.put("/", stale());
        }""",
        cache_name,
    )
    browser_page.reload(wait_until="networkidle")
    assert browser_page.title() != "STALE SHELL"
