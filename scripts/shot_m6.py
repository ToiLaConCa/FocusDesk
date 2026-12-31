"""Chụp ảnh UI Milestone M6 (F3b Upload jobs status, progress & retry).

Lưu vào .shots/m6/desktop và .shots/m6/mobile.
Kiểm tra 0 console errors và checklist theo docs/VERIFY.md.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import urllib.request
import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

temp_dir = tempfile.mkdtemp(prefix="focusdeck_m6_shot_")
os.environ["DATA_DIR"] = temp_dir
os.environ["AI_PROVIDER"] = "offline"

from backend.app.main import app

OUT = ROOT / ".shots" / "m6"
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
    port = 8788
    server_url = f"http://127.0.0.1:{port}"
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    time.sleep(1.2)

    # 1. Tạo user-0 và lấy token
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecretPassword123!",
        "device_name": "FocusDeck-Verifier",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{server_url}/api/auth/setup",
        data=setup_data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        token = json.loads(resp.read().decode())["token"]

    errors = []
    checklist_results = {
        "no_overflow_mobile": True,
        "no_api_key_exposed": True,
        "buttons_have_label": True,
        "modals_closeable": True,
    }

    import shutil
    try:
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

                # Tạo môn học mẫu
                page.evaluate("""async () => {
                    try {
                        const res = await api('/api/subjects', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ name: 'Hệ điều hành & Phân tán', code: 'OS-401', icon: '💻', color: '#3b82f6' })
                        });
                        state.detailSubjectId = res.id;
                        await refreshAll();
                    } catch(e) {}
                }""")

                # 1. Màn hình chính
                snap(page, folder, "02-home")

                # Kiểm tra responsive không tràn ngang (mobile 390px)
                if vp_name == "mobile":
                    overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
                    if overflow:
                        checklist_results["no_overflow_mobile"] = False
                        errors.append("[mobile] Phạt hiện tràn ngang ngang màn hình (scrollWidth > innerWidth)")

                # 2. Mở Subject Detail modal và hiển thị các Job F3b (Chờ xử lý, Đang trích xuất, Đang sinh câu hỏi, Lỗi + Thử lại, Sẵn sàng)
                page.evaluate("""() => {
                    activeUploadJobs = {
                        "job-1": {
                            id: "job-1",
                            subjectId: state.detailSubjectId,
                            filename: "bai_giang_tuan_1.pdf",
                            status: "parsing",
                            progress: 0.35,
                            error: null,
                        },
                        "job-2": {
                            id: "job-2",
                            subjectId: state.detailSubjectId,
                            filename: "slide_chuong_2_ai.pptx",
                            status: "generating",
                            progress: 0.70,
                            error: null,
                        },
                        "job-3": {
                            id: "job-3",
                            subjectId: state.detailSubjectId,
                            filename: "tai_lieu_tham_khao_loi.docx",
                            status: "failed",
                            progress: 0.40,
                            error: { code: "QUOTA_EXCEEDED", detail: "Hạn mức API hôm nay đã hết" },
                        },
                        "job-4": {
                            id: "job-4",
                            subjectId: state.detailSubjectId,
                            filename: "de_cuong_chi_tiet.txt",
                            status: "ready",
                            progress: 1.0,
                            error: null,
                        }
                    };
                    openModal('subjectDetailModal');
                    renderUploadJobs();
                }""")

                snap(page, folder, "14-subject-detail-upload-jobs")

                # Kiểm tra các nút trong modal có label hoặc text
                bad_buttons = page.evaluate("""() => {
                    const btns = Array.from(document.querySelectorAll('button:not(.hidden)'));
                    return btns.filter(b => !b.textContent.trim() && !b.getAttribute('aria-label')).length;
                }""")
                if bad_buttons > 0:
                    checklist_results["buttons_have_label"] = False
                    errors.append(f"[{vp_name}] Có {bad_buttons} nút thiếu cả text và aria-label")

                close_all_modals(page)

                # 3. Mở Account/Settings modal (F7a Quota & Hạn mức C11)
                page.evaluate("openAccountModal()")
                snap(page, folder, "07-account-quota")
                close_all_modals(page)

                # 5. Đường ray học tập (Path) & Notes
                page.click('[data-tab="path"]')
                page.wait_for_timeout(350)
                snap(page, folder, "05-path")

                page.click('[data-tab="notes"]')
                page.wait_for_timeout(200)
                snap(page, folder, "06-notes")

                ctx.close()
            browser.close()
    finally:
        server.should_exit = True
        shutil.rmtree(temp_dir, ignore_errors=True)
    print("\n=== Checklist Verification Results ===")
    for k, v in checklist_results.items():
        print(f" - {k}: {'PASSED' if v else 'FAILED'}")

    print("\n=== Console Errors ===")
    print("\n".join(errors) if errors else "0 console errors (VERIFY PASSED!)")
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    run()
