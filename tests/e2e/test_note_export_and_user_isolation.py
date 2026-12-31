"""Test E2E cho luồng Xuất Note Markdown (Blob download kèm Authorization) và hiển thị Hạn mức / Dung lượng (C11)."""
import json
import urllib.request
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright


def get_or_create_auth_token(server_url: str) -> str:
    """Lấy hoặc tạo token xác thực cho user-0."""
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "NoteExportDevice",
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
            "device_name": "NoteExportDevice",
        }).encode("utf-8")
        req2 = urllib.request.Request(
            f"{server_url}/api/auth/login",
            data=login_data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req2) as resp2:
            data = json.loads(resp2.read().decode())
            return data["token"]


def test_note_export_flow_authenticated(live_server, tmp_path):
    """Nút tải Note .md gọi fetch có kèm Authorization header và tải về file markdown hoàn chỉnh."""
    token = get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=True)
        try:
            page = ctx.new_page()

            console_errors = []
            page.on("console", lambda m: m.type == "error" and console_errors.append(m.text))

            # Thiết lập phiên đăng nhập
            page.goto(f"{live_server}/api/health")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
            }}""")
            page.goto(live_server, wait_until="networkidle")
            page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")

            # 1. Tạo môn học và Note kiểm thử
            note_title = "Kiến trúc Microservices"
            note_content = "# Microservices Pattern\n\nGhi chú quan trọng về Event-driven và Service Mesh."

            created_info = page.evaluate("""async (payload) => {
                try {
                    const s = await api('/api/subjects', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: 'Kiến trúc Phần mềm', code: 'ARCH-101', icon: '🏗️', color: '#6366f1' })
                    });
                    const n = await api('/api/notes', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            subject_id: s.id,
                            title: payload.title,
                            content_md: payload.content
                        })
                    });
                    return { subject_id: s.id, note_id: n.id };
                } catch(e) {
                    return { error: e.message };
                }
            }""", {"title": note_title, "content": note_content})
            assert "error" not in created_info, f"Lỗi tạo dữ liệu: {created_info.get('error')}"

            # 2. Điều hướng sang Tab Note và mở tờ ghi chú
            page.click('button[data-tab="notes"]')
            sheet_btn = page.locator(f".gc-o[data-note-id='{created_info['note_id']}'] .gc-to")
            sheet_btn.wait_for(state="visible")
            sheet_btn.click()

            # 3. Tìm nút tải về trong hộp thoại ghi chú
            export_btn = page.locator("#gcTai")
            export_btn.wait_for(state="visible")
            assert export_btn.count() == 1, "Nút tải note #gcTai phải hiển thị!"

            # 4. Kích hoạt tải về và bắt sự kiện download
            with page.expect_download() as download_info:
                export_btn.click()

            download = download_info.value
            filename = download.suggested_filename
            assert filename.endswith(".md"), f"File tải về phải có đuôi .md, got: {filename}"

            # 5. Lưu và kiểm tra nội dung file tải về
            save_path = tmp_path / filename
            download.save_as(save_path)
            content = save_path.read_text(encoding="utf-8")
            assert note_title in content, f"Tiêu đề '{note_title}' phải có trong file xuất!"
            assert "Microservices Pattern" in content, "Nội dung markdown phải có trong file xuất!"

            # 6. Kiểm tra hiển thị thông báo toast thành công
            toast = page.locator("#toast")
            assert "thành công" in toast.inner_text().lower()

            # 7. Kiểm tra 0 console errors
            assert len(console_errors) == 0
        finally:
            ctx.close()
            browser.close()


def test_account_usage_display_c11(live_server):
    """Màn hình tài khoản hiển thị đầy đủ thông tin Hạn mức & Dung lượng (C11)."""
    token = get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})

            page.goto(f"{live_server}/api/health")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
            }}""")
            page.goto(live_server, wait_until="networkidle")

            # Đóng các modal mặc định nếu có
            page.evaluate("document.querySelectorAll('.modal-backdrop').forEach(m => m.classList.add('hidden'))")
            page.wait_for_timeout(200)

            # Mở Account Modal
            page.click("#accountTriggerBtn")
            page.wait_for_selector("#accountModal:not(.hidden)")

            # Kiểm tra thẻ thống kê dung lượng & hạn mức
            usage_card = page.locator("#accountModal .usage-card")
            assert usage_card.count() == 1
            assert "Hạn mức & Dung lượng" in usage_card.inner_text()
            assert "500 MB" in page.locator("#usageStorageText").inner_text()
            assert "/30" in page.locator("#usageSubjectsCount").inner_text()
        finally:
            browser.close()
