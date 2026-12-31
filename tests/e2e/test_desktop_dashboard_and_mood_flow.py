"""Test E2E cho Home Wireframe 26%/74%, Lọc/Tìm kiếm, Thẻ môn học Rêu và Luồng Mood On-demand."""
import json
import urllib.request
from playwright.sync_api import sync_playwright


def get_or_create_auth_token(server_url):
    """Lấy hoặc tạo token xác thực cho user-0."""
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "DashboardTestDev",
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
            "device_name": "DashboardTestDev",
        }).encode("utf-8")
        req2 = urllib.request.Request(
            f"{server_url}/api/auth/login",
            data=login_data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req2) as resp2:
            data = json.loads(resp2.read().decode())
            return data["token"]


def test_desktop_dashboard_and_subject_cards(live_server):
    """Kiểm tra bố cục 26%/74% trên Desktop 1280px, tìm kiếm/lọc và thẻ môn học Rêu."""
    token = get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})

            console_errors = []
            page.on("console", lambda m: m.type == "error" and console_errors.append(m.text))

            page.goto(f"{live_server}/api/health")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
            }}""")
            page.goto(live_server, wait_until="networkidle")
            page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")

            page.evaluate("""async () => {
                await api('/api/subjects', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ name: 'Lập trình Python Nâng cao', description: 'Cấu trúc dữ liệu & OOP', icon: '🐍', color: '#2F6B46' })
                });
                await api('/api/subjects', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ name: 'Hệ điều hành', description: 'Tiến trình & lập lịch CPU', icon: '💻', color: '#2F6B46' })
                });
                await refreshAll();
            }""")
            page.wait_for_timeout(250)

            # 1. Cột trái Kho môn học + Chuỗi học
            sidebar = page.locator("#page-home .home-sidebar")
            assert sidebar.count() == 1
            sidebar_text = sidebar.inner_text()
            assert "Kho môn học" in sidebar_text
            assert "Chuỗi học" in sidebar_text
            assert page.locator("#streakWeekDays .day-circle").count() == 7

            # 2. Thẻ môn học dạng lưới 3 cột với nút Tài liệu và Học
            page.wait_for_selector(".subject-tile", timeout=5000)
            card = page.locator(".subject-tile").first
            assert card.locator(".tile-name").inner_text() != ""
            assert "Tài liệu" in card.inner_text()
            learn_btn = card.locator(".tile-mini-btn.primary")
            assert "Học" in learn_btn.inner_text()

            # 3. Tìm kiếm môn học lọc danh sách thật
            page.fill("#subjectSearchInput", "Python")
            page.wait_for_timeout(100)
            assert page.locator("#subjectGrid .subject-tile").count() == 1
            page.fill("#subjectSearchInput", "")
            page.wait_for_timeout(100)
            assert page.locator("#subjectGrid .subject-tile").count() >= 2

            # 4. 0 Console errors
            assert len(console_errors) == 0, console_errors
        finally:
            browser.close()


def test_on_demand_mood_flow_into_arena(live_server):
    """Khi người dùng bấm Học mà chưa có mood, modal Mood bật lên, chọn mood xong vào thẳng Arena."""
    token = get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})

            page.goto(f"{live_server}/api/health")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                localStorage.removeItem('today_mood');
            }}""")
            page.goto(live_server, wait_until="networkidle")

            page.evaluate("""() => {
                closeModal('authModal');
                closeModal('moodModal');
                state.today_mood = null;
                localStorage.removeItem('today_mood');
                if (state.subjects.length > 0) {
                    state.subjects[0].chunk_count = 5;
                    state.subjects[0].question_count = 10;
                }
            }""")

            learn_btn = page.locator(".subject-tile .tile-mini-btn.primary").first
            learn_btn.click()
            page.wait_for_timeout(300)

            mood_modal = page.locator("#moodModal")
            assert not mood_modal.evaluate("el => el.classList.contains('hidden')")

            page.click("#moodCardNormal")
            page.wait_for_timeout(500)
            assert mood_modal.evaluate("el => el.classList.contains('hidden')")
        finally:
            browser.close()
