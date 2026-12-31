"""Pictures, video and long-task times of the page Luyện tập on a throwaway server with the demo lessons.

usage: python scripts/rail_review.py OUT_DIR [--shots] [--video] [--measure]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import home_review as H
from boss_seed import seed_boss

SIZES = {"1280": (1280, 800), "390": (390, 844)}
# In the demo: C++17 stands on day 12, DSA before a minor boss, Luật ĐC before the main boss, PPCS on its third day.
SUBJECTS = {"0-giua-chuong": "C++17", "2-boss-phu": "DSA", "4-boss-chinh": "Luật ĐC", "5-moi-hoc": "PPCS", "6-dau-lai": "Tiếng Nhật"}


def choose(page, subject):
    page.evaluate("(name) => selectPathSubject(state.subjects.find((s) => s.name === name).id)", subject)
    page.wait_for_timeout(1800)


def shots(demo, browser, out, name):
    ctx, page = demo.page(browser, SIZES[name], has_touch=name == "390")
    page.evaluate("switchTab('path')")
    page.wait_for_timeout(1500)
    for label, subject in SUBJECTS.items():
        choose(page, subject)
        page.screenshot(path=out / f"app-{label}-{name}.png")
        print(name, label, page.locator("#railTag").inner_text(), "|", " ".join(page.locator("#railCountBox").inner_text().split()), "|",
              " ".join(page.locator("#railDonutBox").inner_text().split()))
    choose(page, "C++17")
    page.locator("#nextDayBtn").click()
    page.wait_for_timeout(500)
    page.screenshot(path=out / f"app-1-chon-kieu-{name}.png")
    page.keyboard.press("Escape")
    page.locator("#practiceStartBtn").click()
    page.wait_for_timeout(500)
    page.screenshot(path=out / f"app-3-on-tu-do-{name}.png")
    page.keyboard.press("Escape")
    page.evaluate("document.querySelector('#railMid').scrollTop = 0; scrollTo(0, 1e5)")
    page.wait_for_timeout(400)
    page.screenshot(path=out / f"app-7-dinh-{name}.png")
    print(name, "errors:", page.errors, "overflow x:", page.evaluate("document.documentElement.scrollWidth - innerWidth"))
    ctx.close()


def video(demo, browser, out, size):
    ctx, page = demo.page(browser, size, record_video_dir=str(out / "raw"), record_video_size={"width": size[0], "height": size[1]})
    page.evaluate("async () => { state.activeSubjectId = state.subjects.find((s) => s.name === 'C++17').id; await switchTab('path'); }")
    page.wait_for_timeout(3500)
    page.locator("#railMap .rail-node.lock").first.dispatch_event("click")
    page.wait_for_timeout(1500)
    page.locator("#nextDayBtn").click()
    page.wait_for_timeout(1500)
    page.keyboard.press("Escape")
    for subject in ("DSA", "Luật ĐC", "PPCS"):
        choose(page, subject)
        page.wait_for_timeout(1200)
    ctx.close()
    Path(page.video.path()).rename(out / f"app-{size[0]}.webm")


def measure(demo, browser, size):
    """Input-to-next-paint and tasks over 50 ms with the CPU four times slower."""
    ctx, page = demo.page(browser, size)
    ctx.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": 4})
    page.evaluate(H.OBSERVE)
    pill = lambda name: page.locator("#pathSubjectPills button", has_text=name).click()
    steps = [
        ("mở trang", lambda: page.locator(".nav-item[data-tab='path']:visible, [data-tab='path']:visible").first.click()),
        ("đổi môn", lambda: pill("C++17")), ("bấm chặng khoá", lambda: page.locator("#railMap .rail-node.lock").first.dispatch_event("click")),
        ("bấm hôm nay", lambda: page.locator("#nextDayBtn").click()), ("đóng", lambda: page.keyboard.press("Escape")),
        ("ôn tự do", lambda: page.locator("#practiceStartBtn").click()), ("đóng lần 2", lambda: page.keyboard.press("Escape")),
        ("cuộn", lambda: page.evaluate("document.querySelector('#railMid').scrollBy({ top: -900, behavior: 'smooth' })")),
        ("đứng yên 4 giây", lambda: None),
    ]
    for label, act in steps:
        page.evaluate("() => { __ev.length = 0; __long.length = 0; }")
        act()
        page.wait_for_timeout(4000)
        events, longs = page.evaluate("() => [__ev.map((e) => e[1]), __long.slice()]")
        print(f"{size[0]:5} {label:18} tap {max(events, default=0):4} ms   tasks over 50 ms: {longs}")
    print("animated:", json.dumps({k: sorted(v) for k, v in page.evaluate("__props").items()}, ensure_ascii=False))
    print("endless loops:", page.evaluate("() => document.getAnimations().filter((a) => a.playState === 'running' && a.effect.getTiming().iterations === Infinity).map((a) => a.animationName)"))
    ctx.close()


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with H.Demo() as demo, H.sync_playwright() as p:
        seed_boss(Path(demo.dir) / "moodlearn.db")
        browser = p.chromium.launch()
        for name, size in SIZES.items():
            if "--shots" in sys.argv:
                shots(demo, browser, out, name)
            if "--video" in sys.argv:
                video(demo, browser, out, size)
            if "--measure" in sys.argv:
                measure(demo, browser, size)
        browser.close()
