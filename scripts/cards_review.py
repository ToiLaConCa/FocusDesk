"""Flashcard fan review tool on the demo session. usage: python scripts/cards_review.py shots|video|measure OUT [cpu]"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

import home_review as H
from playwright.sync_api import sync_playwright
from quiz_review import open_lesson, way  # also puts the demo questions into H.seed


def drag(page, dx, dy, steps=8, drop=True):
    b = page.locator("#flashcardSwipeWrap").bounding_box()
    x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    page.mouse.move(x, y); page.mouse.down(); page.mouse.move(x + dx, y + dy, steps=steps)
    if drop: page.mouse.up()

def to_fan(page):
    open_lesson(page); way(page, "flashcard"); page.wait_for_selector(".fc-fan-card")

def pick(page, i=2):
    card = page.locator(".fc-fan-card").nth(i); b = card.bounding_box()  # aim at the part that shows
    page.mouse.click(b["x"] + b["width"] * (0.5 if i == 2 else 0.2 if i < 2 else 0.8), b["y"] + b["height"] / 2)

def short_card(page):
    """Long text scrolls inside the card, so drag-up scrolls there. Show the gesture on a card that fits."""
    for _ in range(9):
        if not page.evaluate("() => [...document.querySelectorAll('.fc-face-center')].some(e => e.scrollHeight > e.clientHeight + 1)"): return
        page.locator("#fcSkipBtn").click(); page.wait_for_timeout(300)

FITS = """() => { const m = document.querySelector('#studyModal .modal-arena'); return {client: m.clientHeight, full: m.scrollHeight,
  overflowX: document.documentElement.scrollWidth - innerWidth, counter: document.querySelector('#arenaCounter').textContent,
  small: [...document.querySelectorAll('.modal-arena button')].map(b => [b.textContent.trim().slice(0, 18) || b.ariaLabel, b.getBoundingClientRect()]).filter(([, b]) => b.width && (b.width < 44 || b.height < 44)).map(([t]) => t)}; }"""

def shots(demo, browser, out):
    def one_view(name, size):
        ctx, page = demo.page(browser, size, device_scale_factor=2)
        def snap(k, wait=700):
            page.wait_for_timeout(wait)
            page.evaluate("() => document.querySelectorAll('.toast').forEach(t => t.style.visibility = 'hidden')")
            page.screenshot(path=out / f"{name}-{k}.png"); print(name, k, page.evaluate(FITS))
        to_fan(page); snap("1-quat")
        pick(page); page.wait_for_timeout(110); page.screenshot(path=out / f"{name}-2-dang-chon.png")
        snap("3-cau-hoi"); page.locator("#flashcardEl").click(); snap("4-dap-an")
        drag(page, 70, 0, drop=False); snap("5-vuot-phai", 150); page.mouse.up(); page.wait_for_timeout(400)
        drag(page, 150, 0); page.wait_for_timeout(700)
        page.locator("#flashcardEl").click(); page.wait_for_timeout(400); drag(page, -70, 0, drop=False); snap("6-vuot-trai", 150)
        page.mouse.up(); page.wait_for_timeout(400); drag(page, -150, 0); page.wait_for_timeout(700)
        snap("9-chu-dai"); short_card(page)
        drag(page, 0, -60, drop=False); snap("7-keo-len", 150); page.mouse.up(); page.wait_for_timeout(400)
        drag(page, 0, -160); snap("8-chong-da-qua")
        print(name, "errors", page.errors); ctx.close()

    for view in H.VIEWPORTS.items():
        one_view(*view)

def video(demo, browser, out):
    def one_view(name, size):
        tmp = tempfile.mkdtemp(prefix="focusdesk-cards-video.")
        ctx, page = demo.page(browser, size, record_video_dir=tmp, record_video_size={"width": size[0], "height": size[1]})
        to_fan(page); page.wait_for_timeout(900); pick(page, 3); page.wait_for_timeout(1000)
        for dx, dy, flip in ((150, 0, True), (-150, 0, True), (0, -160, False), (0, -40, False), (150, 0, True)):
            if flip: page.locator("#flashcardEl").click(); page.wait_for_timeout(700)
            else: short_card(page)
            drag(page, dx, dy, steps=18); page.wait_for_timeout(900)
        ctx.close(); shutil.move(page.video.path(), out / f"cards-{name}.webm"); shutil.rmtree(tmp, ignore_errors=True)

    for view in H.VIEWPORTS.items():
        one_view(*view)

def measure(demo, browser, out, rate):
    rows = []
    def one_view(name, size):
        ctx, page = demo.page(browser, size)
        page.context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": rate})
        open_lesson(page); page.evaluate(H.OBSERVE); page.wait_for_timeout(400)
        page.evaluate("""() => { const b = document.createElement('button'); b.id = 'probe'; b.style.cssText = 'position:fixed;top:0;left:0;width:30px;height:30px;z-index:9999';
          b.onclick = () => { let x = 0; for (let i = 0; i < 6e7; i++) x += Math.sqrt(i); window.__x = x; }; document.body.append(b); }""")
        page.locator("#probe").click(); page.wait_for_timeout(1500)
        ev, lg = page.evaluate("() => [__ev.map(e => e[1]), __long.slice()]")
        assert lg and max(ev, default=0) >= max(lg) - 8, f"instrument is blind {ev} {lg}"
        rows.append({"cpu": rate, "view": name, "action": "(tự kiểm: chặn cố ý)", "inp_ms": max(ev), "long_ms": lg}); page.evaluate("() => probe.remove()")
        flip = lambda: page.locator("#flashcardEl").click()
        for label, act in [("mở quạt", lambda: way(page, "flashcard")), ("chọn thẻ", lambda: pick(page)), ("lật thẻ", flip),
                           ("vuốt phải", lambda: drag(page, 150, 0)), ("(chọn thẻ ngắn)", lambda: short_card(page)), ("kéo lên bỏ qua", lambda: drag(page, 0, -160)), ("nút Bỏ qua", lambda: page.locator("#fcSkipBtn").click()),
                           ("lật thẻ 2", flip), ("vuốt trái", lambda: drag(page, -150, 0)), ("lật thẻ 3", flip), ("nút Nhớ", lambda: page.locator(".fc-rate-btn").nth(2).click())]:
            page.evaluate("() => { __ev.length = 0; __long.length = 0; }"); act(); page.wait_for_timeout(900 if rate == 1 else 1400)
            ev, lg = page.evaluate("() => [__ev.map(e => e[1]), __long.slice()]")
            rows.append({"cpu": rate, "view": name, "action": label, "inp_ms": max(ev, default=0), "long_ms": lg})
        rows.append({"cpu": rate, "view": name, "animated": {k: sorted(v) for k, v in page.evaluate("__props").items()}}); ctx.close()

    for view in H.VIEWPORTS.items():
        one_view(*view)
    (out / f"measure-{rate}x.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
    for r in rows: print(json.dumps(r, ensure_ascii=False))

if __name__ == "__main__":
    out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    with H.Demo() as d, sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        {"shots": shots, "video": video}[sys.argv[1]](d, b, out) if sys.argv[1] != "measure" else measure(d, b, out, int(sys.argv[3]))
        b.close()
