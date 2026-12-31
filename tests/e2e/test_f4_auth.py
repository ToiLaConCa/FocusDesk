import pytest
from playwright.sync_api import sync_playwright


@pytest.fixture(scope="module")
def browser_page(live_server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = context.new_page()
            page.goto(live_server, wait_until="networkidle")
            yield page
        finally:
            context.close()
            browser.close()


def test_auth_dom_and_mode_switching(browser_page, live_server):
    """Kiểm tra DOM modal đăng nhập, chuyển đổi giữa login và setup, toggle ẩn/hiện mật khẩu."""
    browser_page.goto(live_server, wait_until="networkidle")

    # 1. Nút account trên topbar
    btn = browser_page.locator("#accountTriggerBtn")
    assert btn.count() == 1
    assert browser_page.locator("#topUsername").count() == 1

    # 2. Mở auth modal chế độ login (giả lập server chưa có tài khoản để kiểm tra lối chuyển sang setup)
    browser_page.route(
        "**/api/health",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body='{"ok": true, "version": "1.0.0", "has_account": false}',
        ),
    )
    browser_page.evaluate("openAuthModal('login')")
    browser_page.wait_for_timeout(150)
    auth_modal = browser_page.locator("#authModal")
    assert not auth_modal.evaluate("el => el.classList.contains('hidden')")
    assert not browser_page.locator("#authLoginView").evaluate("el => el.classList.contains('hidden')")
    assert browser_page.locator("#authSetupView").evaluate("el => el.classList.contains('hidden')")

    # 3. Chuyển sang setup
    browser_page.evaluate("switchAuthMode('setup')")
    assert browser_page.locator("#authLoginView").evaluate("el => el.classList.contains('hidden')")
    assert not browser_page.locator("#authSetupView").evaluate("el => el.classList.contains('hidden')")

    # 4. Kiểm tra nút toggle ẩn/hiện mật khẩu
    pwd_input = browser_page.locator("#authSetupPasswordInput")
    assert pwd_input.get_attribute("type") == "password"
    toggle_btn = browser_page.locator("#authSetupView .toggle-pwd-btn").first
    toggle_btn.click()
    assert pwd_input.get_attribute("type") == "text"
    toggle_btn.click()
    assert pwd_input.get_attribute("type") == "password"

    browser_page.unroute("**/api/health")
    browser_page.evaluate("closeModal('authModal')")


def test_bearer_token_attachment_in_api(browser_page, live_server):
    """Kiểm tra api() tự động đính kèm header Authorization: Bearer <token> khi đã lưu token."""
    browser_page.goto(live_server, wait_until="networkidle")

    # Thiết lập token giả lập trong localStorage
    browser_page.evaluate("""() => {
        localStorage.setItem('auth_token', 'test_secret_token_abcdef123456');
    }""")

    # Gọi hàm api() và bắt request header
    headers = browser_page.evaluate("""async () => {
        let sentAuth = null;
        const origFetch = window.fetch;
        window.fetch = async (url, opts) => {
            if (opts && opts.headers) {
                sentAuth = opts.headers['Authorization'] || opts.headers['authorization'];
            }
            return new Response(JSON.stringify({ ok: true }), {
                status: 200,
                headers: { 'content-type': 'application/json' }
            });
        };
        try {
            await api('/api/test-auth-header');
        } finally {
            window.fetch = origFetch;
        }
        return sentAuth;
    }""")

    assert headers == "Bearer test_secret_token_abcdef123456"


def test_401_clears_token_and_opens_login(browser_page, live_server):
    """Kiểm tra khi nhận 401 UNAUTHORIZED, client xóa token và tự động mở modal đăng nhập."""
    browser_page.goto(live_server, wait_until="networkidle")

    # Thiết lập token trước
    browser_page.evaluate("""() => {
        localStorage.setItem('auth_token', 'expired_token_123');
        localStorage.setItem('auth_user', JSON.stringify({ username: 'user-0' }));
        closeModal('authModal');
    }""")

    # Giả lập response 401 từ server
    browser_page.evaluate("""async () => {
        const origFetch = window.fetch;
        window.fetch = async () => {
            return new Response(JSON.stringify({ code: 'UNAUTHORIZED', detail: 'Token hết hạn' }), {
                status: 401,
                headers: { 'content-type': 'application/json' }
            });
        };
        try {
            await api('/api/subjects');
        } catch (_) {}
        finally {
            window.fetch = origFetch;
        }
    }""")

    # Token phải bị xóa khỏi localStorage
    token_in_storage = browser_page.evaluate("localStorage.getItem('auth_token')")
    assert token_in_storage is None

    # Modal đăng nhập phải được tự động mở
    auth_modal_open = browser_page.evaluate("!document.getElementById('authModal').classList.contains('hidden')")
    assert auth_modal_open is True


def test_password_never_saved_on_client(browser_page, live_server):
    """Đảm bảo mật khẩu không bao giờ được lưu vào localStorage, state hay còn lưu trên input sau submit."""
    browser_page.goto(f"{live_server}?mock=1", wait_until="networkidle")

    # Điền form login
    browser_page.evaluate("""() => {
        openAuthModal('login');
        document.getElementById('authUsernameInput').value = 'user-0';
        document.getElementById('authPasswordInput').value = 'SuperSecret12345!';
        document.getElementById('authDeviceNameInput').value = 'TestBrowser';
    }""")

    # Submit login
    browser_page.click("#authLoginBtn")
    browser_page.wait_for_timeout(300)

    # 1. Input mật khẩu phải được xóa sạch ngay lập tức
    pwd_val = browser_page.evaluate("document.getElementById('authPasswordInput').value")
    assert pwd_val == ""

    # 2. Không tồn tại mật khẩu trong localStorage
    storage_dump = browser_page.evaluate("JSON.stringify(localStorage)")
    assert "SuperSecret12345!" not in storage_dump

    # 3. Không tồn tại mật khẩu trong state toàn cục
    state_dump = browser_page.evaluate("JSON.stringify(state)")
    assert "SuperSecret12345!" not in state_dump


def test_offline_preserves_session(browser_page, live_server):
    """Mở app lúc offline giữ phiên đã lưu, không kích user ra ngoài."""
    browser_page.goto(live_server, wait_until="networkidle")

    # Giả lập đã có session
    browser_page.evaluate("""() => {
        localStorage.setItem('auth_token', 'valid_offline_token_789');
        localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'chủ_máy' }));
        state.authToken = 'valid_offline_token_789';
        state.authUser = { id: 'user-0', username: 'chủ_máy' };
        updateAuthUI(state.authUser);
    }""")

    # Tên user hiển thị đúng trên topbar
    username_text = browser_page.locator("#topUsername").inner_text()
    assert "chủ_máy" in username_text

    # Giả lập mất mạng khi initApp gọi refreshAll
    browser_page.evaluate("""async () => {
        const origFetch = window.fetch;
        window.fetch = async () => {
            throw new TypeError('Failed to fetch');
        };
        try {
            await initApp();
        } finally {
            window.fetch = origFetch;
        }
    }""")

    # Phiên vẫn còn nguyên vẹn trong localStorage
    saved_token = browser_page.evaluate("localStorage.getItem('auth_token')")
    assert saved_token == "valid_offline_token_789"


def test_account_modal_device_list_and_logout(browser_page, live_server):
    """Kiểm tra màn quản lý thiết bị, hiển thị badge thiết bị này và nút đăng xuất."""
    browser_page.goto(f"{live_server}?mock=1", wait_until="networkidle")
    # The real server refuses the made-up token, and a refused token closes every dialog of the account.
    browser_page.route("**/api/usage", lambda route: route.fulfill(json={"storage_bytes": 0, "subjects": 0, "documents": 0, "questions": 0}))

    browser_page.evaluate("""() => {
        localStorage.setItem('auth_token', 'mock_token_abc');
        localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' }));
        openAccountModal();
    }""")
    browser_page.wait_for_timeout(350)

    # Kiểm tra modal hiển thị
    assert not browser_page.locator("#accountModal").evaluate("el => el.classList.contains('hidden')")
    assert "user-0" in browser_page.locator("#accountUsername").inner_text()
    assert "Thiết bị này" in browser_page.locator("#accountDeviceList").inner_text()
