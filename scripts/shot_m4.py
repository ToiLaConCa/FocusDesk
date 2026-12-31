"""Chụp ảnh UI Milestone M4 (F5 Mood thật & F6 Nút báo sai).

Lưu vào .shots/m4/desktop và .shots/m4/mobile.
Kiểm tra 0 console errors.
"""
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

temp_dir = tempfile.mkdtemp(prefix="moodlearn_m4_shot_")
os.environ["DATA_DIR"] = temp_dir
os.environ["AI_PROVIDER"] = "offline"

from backend.app.main import app

OUT = ROOT / ".shots" / "m4"
VIEWPORTS = {"mobile": (390, 844), "desktop": (1280, 800)}


def close_all_modals(page):
    page.evaluate(
        "document.querySelectorAll('.modal-backdrop').forEach(m => m.classList.add('hidden'))"
    )


def snap(page, folder: Path, name: str):
    folder.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(300)
    page.screenshot(path=str(folder / f"{name}.png"), full_page=False)
    print("Saved screenshot:", folder / f"{name}.png")


def run():
    port = 8777
    server_url = f"http://127.0.0.1:{port}"
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    time.sleep(1.2)

    # Tạo user-0 và lấy token
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "ShotDevice",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{server_url}/api/auth/setup",
        data=setup_data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        token = json.loads(resp.read().decode())["token"]

    errors = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for vp_name, (w, h) in VIEWPORTS.items():
            ctx = browser.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()

            page.on("console", lambda m, v=vp_name: m.type == "error" and errors.append(f"[{v}] {m.text}"))
            page.on("pageerror", lambda e, v=vp_name: errors.append(f"[{v}] pageerror: {e}"))
            folder = OUT / vp_name

            # Mở trang và thiết lập session
            page.goto(server_url, wait_until="commit")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
            }}""")
            page.goto(server_url, wait_until="networkidle")
            close_all_modals(page)

            # 1. Trang chủ
            snap(page, folder, "02-home")

            # 2. Mood modal (F5)
            page.click("#moodTriggerBtn")
            snap(page, folder, "03-mood-modal")

            # Chọn mood hyped
            page.click("#moodCardHyped")
            page.locator("#moodModal").wait_for(state="hidden")

            # 3. Arena hiển thị mood badge và nút report 🚩 (F5 + F6)
            page.evaluate("""() => {
                state.arena = {
                    session: { id: 1, day_number: 1 },
                    questions: [
                        {
                            id: 1,
                            subject_id: 1,
                            question: "Thuật toán lặp lại ngắt quãng SM-2 tính toán khoảng cách ôn tập dựa trên yếu tố nào sau đây?",
                            options: [
                                "Độ dễ (Easiness Factor) và số lần ôn liên tiếp đạt yêu cầu",
                                "Thời gian trả lời câu hỏi tính bằng giây",
                                "Số lượng tài liệu đã tải lên môn học",
                                "Tâm trạng tự đánh giá vào cuối tuần"
                            ],
                            correct_index: 0,
                            explanation: "SM-2 dùng Easiness Factor (EF) và số lần lặp lại (repetitions) để nhân số ngày ôn tập.",
                            flashcard_front: "SM-2 tính khoảng cách ôn tập dựa vào đâu?",
                            flashcard_back: "Dựa vào Easiness Factor (EF) và số lần ôn liên tiếp.",
                            source_excerpt: "Hệ thống SM-2 điều chỉnh khoảng thời gian I(n) = I(n-1) * EF."
                        }
                    ],
                    index: 0,
                    mode: "quiz",
                    answered: false,
                    correctInRun: 0,
                    flipped: false,
                    subjectId: 1
                };
                document.getElementById('arenaDayBadge').textContent = 'Day 1 • offline-fallback';
                document.getElementById('arenaMoodBadge').textContent = '🔥 Hứng (20 câu)';
                const reportBtn = document.getElementById('arenaReportBtn');
                if (reportBtn) reportBtn.classList.remove('hidden');
                openModal('studyModal');
                renderArenaCard();
            }""")
            snap(page, folder, "12-arena-mood-report")

            # 4. Report modal (F6)
            page.click("#arenaReportBtn")
            snap(page, folder, "13-report-modal")
            close_all_modals(page)

            # 5. Các màn cơ bản khác để đầy đủ bộ ảnh m4
            page.evaluate("""async () => {
                try {
                    await api('/api/subjects', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: 'Trí tuệ nhân tạo', code: 'AI-2026', icon: '🤖', color: '#6366f1' })
                    });
                    await refreshAll();
                } catch(e) {}
            }""")

            page.evaluate("openAddSubjectModal()")
            snap(page, folder, "04-add-subject")
            close_all_modals(page)

            page.click('[data-tab="path"]')
            page.wait_for_timeout(400)
            snap(page, folder, "05-path")
            page.click('[data-tab="notes"]')
            snap(page, folder, "06-notes")

            page.evaluate("openSettingsModal()")
            snap(page, folder, "07-settings")
            close_all_modals(page)

            ctx.close()
        browser.close()

    server.should_exit = True
    print("\n=== Console errors ===")
    print("\n".join(errors) if errors else "0 console errors (Hoàn hảo!)")
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    run()
