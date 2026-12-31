"""Chụp ảnh các màn hình chính của FocusDeck ở 2 viewport để AI tự kiểm tra UI.

Dùng:  python scripts/shot.py http://127.0.0.1:8765 [thu_muc_ra]
Cần:   pip install playwright && playwright install chromium
Ảnh ra .shots/<viewport>/NN-ten.png. In ra các lỗi console (nếu có).
Selector bám index.html hiện tại; đổi id thì sửa ở đây.
"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else ".shots")
VIEWPORTS = {"mobile": (390, 844), "desktop": (1280, 800)}


def close_all_modals(page):
    page.evaluate(
        "document.querySelectorAll('.modal-backdrop').forEach(m => m.classList.add('hidden'))"
    )


def snap(page, folder: Path, name: str):
    folder.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(350)
    page.screenshot(path=str(folder / f"{name}.png"), full_page=False)
    print("saved", folder / f"{name}.png")


def run():
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for vp_name, (w, h) in VIEWPORTS.items():
            ctx = browser.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()
            page.on("console", lambda m, v=vp_name: m.type == "error" and errors.append(f"[{v}] {m.text}"))
            page.on("pageerror", lambda e, v=vp_name: errors.append(f"[{v}] pageerror: {e}"))
            folder = OUT / vp_name

            page.goto(BASE, wait_until="networkidle")
            snap(page, folder, "01-mood-modal-or-home")      # popup mood có thể tự bật
            close_all_modals(page)
            snap(page, folder, "02-home")

            page.click("#moodTriggerBtn")
            snap(page, folder, "03-mood-modal")
            close_all_modals(page)

            page.evaluate("openAddSubjectModal()")
            snap(page, folder, "04-add-subject")
            close_all_modals(page)

            page.click('[data-tab="path"]')
            snap(page, folder, "05-path")
            page.click('[data-tab="notes"]')
            snap(page, folder, "06-notes")

            page.evaluate("openSettingsModal()")
            snap(page, folder, "07-settings")
            close_all_modals(page)

            ctx.close()
        browser.close()

    print("\n=== Console errors ===")
    print("\n".join(errors) if errors else "(không có)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    run()
