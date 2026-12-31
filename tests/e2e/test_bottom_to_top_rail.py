"""Test E2E cho Đường ray học tập Bottom-to-Top Ascent, không con cú, có radar pulse & typography."""
import json
import urllib.request
import pytest
from playwright.sync_api import sync_playwright


def get_or_create_auth_token(server_url):
    """Lấy hoặc tạo token xác thực cho user-0 bằng mật khẩu chuẩn."""
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "RailTestDevice",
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
            "device_name": "RailTestDevice",
        }).encode("utf-8")
        req2 = urllib.request.Request(
            f"{server_url}/api/auth/login",
            data=login_data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req2) as resp2:
            data = json.loads(resp2.read().decode())
            return data["token"]


def test_learning_rail_bottom_to_top_and_no_mascot(live_server):
    token = get_or_create_auth_token(live_server)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        # Test trên mobile 390px
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        try:
            page = ctx.new_page()

            console_errors = []
            page.on("console", lambda m: m.type == "error" and console_errors.append(m.text))

            page.goto(f"{live_server}/api/health")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
            }}""")
            page.goto(live_server, wait_until="networkidle")
            page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")

            # 1. Kiểm tra Font chữ
            font_family = page.evaluate("() => window.getComputedStyle(document.body).fontFamily")
            assert "Be Vietnam Pro" in font_family, f"Expected Be Vietnam Pro in font, got: {font_family}"

            # 2. Tạo một môn học có tài liệu để mở đường ray
            page.evaluate("""async () => {
                try {
                    const subj = await api('/api/subjects', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: 'Luyện thi AI', code: 'AI-101', icon: '🤖', color: '#6366f1' })
                    });
                    const file = new File(['Cây nhị phân và đồ thị là cấu trúc dữ liệu nền tảng.'], 'ai.txt', { type: 'text/plain' });
                    const fd = new FormData();
                    fd.append('file', file);
                    await api(`/api/subjects/${subj.id}/documents`, { method: 'POST', body: fd });
                    await refreshAll();
                } catch(e) {}
            }""")

            # 3. Chuyển sang Tab Đường ray
            page.click('[data-tab="path"]')
            page.wait_for_selector("#railMap")

            # 4. Kiểm tra tuyệt đối không có con cú / mascot
            assert page.locator(".duo-owl").count() == 0, "Không được có .duo-owl!"
            assert page.locator(".duo-mascot-wrap").count() == 0, "Không được có .duo-mascot-wrap!"
            assert page.locator(".duo-speech-bubble").count() == 0, "Không được có .duo-speech-bubble!"

            # 5. Kiểm tra Bottom-to-Top Ascent
            # Chặng 1 phải ở ĐÁY (tọa độ Y lớn hơn chặng kế tiếp ở trên)
            nodes = page.locator("#railMap .rail-node").all()
            assert len(nodes) >= 2, "Cần có ít nhất 2 trạm trên đường ray"
            node0_box = nodes[0].bounding_box()
            node1_box = nodes[1].bounding_box()
            assert node0_box is not None and node1_box is not None
            assert node0_box["y"] > node1_box["y"], (
                f"Trạm 0 (chặng 1) phải ở phía dưới chặng 2 (leo từ dưới lên): "
                f"node0.y={node0_box['y']} should be > node1.y={node1_box['y']}"
            )

            # 6. Kiểm tra trạm Active có vòng sáng và đường ray tĩnh
            now_ring = page.evaluate("() => window.getComputedStyle(document.querySelector('#railMap .rail-node.now'), '::before').animationName")
            assert now_ring != "none", "Trạm active phải có ring animation"

            # 7. Đường ray tĩnh (không dùng trackFlow stroke-dashoffset)
            track_anim = page.evaluate("() => window.getComputedStyle(document.getElementById('railLit')).animationName")
            assert track_anim == "none", f"SVG track phải đứng yên (không dùng trackFlow), got: {track_anim}"

            # 8. Kiểm tra không tràn ngang trên màn hình 390px
            is_overflowing = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
            assert not is_overflowing, "Giao diện không được tràn ngang ở 390px!"

            # 9. 0 Console errors
            assert len(console_errors) == 0, f"Có console errors: {console_errors}"
        finally:
            ctx.close()
            browser.close()
