"""Pictures, video and long-task times of the boss battle on a throwaway server with the demo lessons.

usage: python scripts/boss_review.py OUT_DIR [--shots] [--video] [--measure]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import home_review as H
from boss_seed import seed_boss

SIZES = {"1280": (1280, 800), "390": (390, 844)}


def open_setup(page, subject):
    page.evaluate("async (name) => { await switchTab('path'); selectPathSubject(state.subjects.find((s) => s.name === name).id); }", subject)
    page.wait_for_selector("#railBossBtn.ready")
    page.wait_for_timeout(900)
    page.locator("#railBossBtn").click()
    page.wait_for_selector("#bossEnterBtn, .boss-card")


def fight(page, *cards):
    for card in cards:
        page.locator(f"[data-pick-add='{card}']").click()
    page.locator("#bossEnterBtn").click()
    page.wait_for_selector(".boss-card")
    page.wait_for_timeout(2600)


def answer(page, right, wait=2400):
    """In the demo the right answer always stands first in the question (data-idx 0)."""
    page.locator(".boss-card[data-idx='0']" if right else ".boss-card:not(.is-gone):not([data-idx='0'])").first.click()
    page.wait_for_timeout(wait)


def shots(demo, browser, out, name):
    size = SIZES[name]
    ctx, page = demo.page(browser, size, has_touch=name == "390")
    snap = lambda label: page.screenshot(path=out / f"app-{label}-{name}.png")
    page.evaluate("switchTab('path')")
    page.wait_for_timeout(900)
    snap("duong-ray")
    open_setup(page, "DSA")
    page.wait_for_timeout(500)
    snap("chon-the")
    fight(page, "double")
    snap("0-cau-hoi")
    page.locator(".boss-card").nth(1).hover()
    page.wait_for_timeout(400)
    snap("1-phong-la")
    page.mouse.move(5, 5)
    answer(page, True, 700)
    snap("2-dung")
    page.wait_for_timeout(1700)
    answer(page, False, 900)
    snap("3-sai")
    page.wait_for_timeout(1700)
    snap("4-hieu-ung-xau")
    page.wait_for_timeout(15500)
    snap("5-khieu-khich")
    while page.locator("#bossEnd.hidden").count() and page.locator(".boss-card").count():
        answer(page, True)
    page.wait_for_timeout(600)
    snap("6-thang")
    page.locator("#bossEndLeaveBtn").click()
    page.wait_for_timeout(1200)
    open_setup(page, "Luật ĐC")
    snap("chon-the-chinh")
    fight(page, "shield", "hint")
    snap("chinh-0")
    page.locator("#bossTool-hint").click()
    page.wait_for_timeout(500)
    snap("chinh-1-goi-y")
    answer(page, False)
    snap("chinh-2-ep-gio")
    while page.locator("#bossFin.hidden").count() and page.locator(".boss-card").count():
        answer(page, False, 2000)
    for n, wait in enumerate((300, 1500, 1800)):
        page.wait_for_timeout(wait)
        snap(f"7-canh-thua-{n}")
    page.wait_for_selector("#bossEnd:not(.hidden)", timeout=15000)
    page.wait_for_timeout(700)
    snap("8-ket-qua-thua")
    print(name, "errors:", page.errors, "overflow x:", page.evaluate("document.documentElement.scrollWidth - innerWidth"))
    ctx.close()


def video(demo, browser, out, size):
    ctx, page = demo.page(browser, size, record_video_dir=str(out / "raw"), record_video_size={"width": size[0], "height": size[1]})
    open_setup(page, "DSA")
    fight(page, "double")
    for right in (True, True, True, False, True, False, False):
        answer(page, right)
    page.wait_for_timeout(8000)
    page.locator("#bossLeaveBtn").click()
    page.wait_for_timeout(1000)
    open_setup(page, "Tiếng Nhật")
    fight(page)
    while page.locator("#bossFin.hidden").count() and page.locator(".boss-card").count():
        answer(page, False, 1900)
    page.wait_for_selector("#bossEnd:not(.hidden)", timeout=15000)
    page.wait_for_timeout(1500)
    ctx.close()
    Path(page.video.path()).rename(out / f"app-{size[0]}.webm")


def measure(demo, browser, size):
    """Input-to-next-paint and tasks over 50 ms with the CPU four times slower."""
    ctx, page = demo.page(browser, size)
    ctx.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": 4})
    page.evaluate(H.OBSERVE)
    page.evaluate("switchTab('path')")
    page.wait_for_timeout(2500)
    steps = [
        ("mở màn chọn thẻ", lambda: page.locator("#railBossBtn").click()), ("chọn thẻ", lambda: page.locator("[data-pick-add='double']").click()),
        ("vào trận", lambda: page.locator("#bossEnterBtn").click()), ("đúng", lambda: page.locator(".boss-card[data-idx='0']").click()),
        ("dùng thẻ", lambda: page.locator("#bossTool-double").click()), ("đúng, gấp đôi", lambda: page.locator(".boss-card[data-idx='0']").click()),
        ("sai", lambda: page.locator(".boss-card[data-idx='1']").click()), ("đứng chờ 5 giây", lambda: page.wait_for_timeout(3000)),
        ("rời trận", lambda: page.locator("#bossLeaveBtn").click()),
    ]
    for label, act in steps:
        page.evaluate("() => { __ev.length = 0; __long.length = 0; }")
        act()
        page.wait_for_timeout(4000)
        events, longs = page.evaluate("() => [__ev.map((e) => e[1]), __long.slice()]")
        print(f"{size[0]:5} {label:18} tap {max(events, default=0):4} ms   tasks over 50 ms: {longs}")
    print("animated:", json.dumps({k: sorted(v) for k, v in page.evaluate("__props").items()}, ensure_ascii=False))
    ctx.close()


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for flag, run in (("--shots", lambda d, b: shots(d, b, out, "1280")), ("--shots", lambda d, b: shots(d, b, out, "390")),
                      ("--video", lambda d, b: video(d, b, out, SIZES["1280"])), ("--video", lambda d, b: video(d, b, out, SIZES["390"])),
                      ("--measure", lambda d, b: measure(d, b, SIZES["1280"])), ("--measure", lambda d, b: measure(d, b, SIZES["390"]))):
        if flag not in sys.argv:
            continue
        with H.Demo() as demo, H.sync_playwright() as p:  # its own server: a battle changes what the next part finds
            seed_boss(Path(demo.dir) / "moodlearn.db")
            browser = p.chromium.launch()
            run(demo, browser)
            browser.close()
