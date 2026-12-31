"""Learning path review tool on demo data. usage: python scripts/path_review.py shots|video|measure OUT [cpu]"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

import home_review as H
from playwright.sync_api import sync_playwright

FITS = """() => { const n = document.querySelector('.duo-node.next-active'), r = n && n.getBoundingClientRect();
  const hit = r && document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
  return { overflowX: document.documentElement.scrollWidth - innerWidth, scrollY: Math.round(scrollY), activeOnTop: Boolean(hit && n.contains(hit)),
  loops: document.getAnimations().filter(a => a.playState === 'running' && a.effect.getComputedTiming().iterations === Infinity).map(a => a.animationName || a.id || 'waapi'),
  small: [...document.querySelectorAll('#page-path button')].map(b => [b.textContent.trim().slice(0, 18) || b.ariaLabel, b.getBoundingClientRect()]).filter(([, b]) => b.width && (b.width < 44 || b.height < 44)).map(([t]) => t) }; }"""
LONG = "Cấu trúc dữ liệu và giải thuật nâng cao dành cho sinh viên năm hai ngành phần mềm"
FAKE = """([days, name]) => renderLearningPath({ subject: { ...state.subjects[0], name: name || state.subjects[0].name }, chunk_count: 3, total_questions: 5 * days, due_review_count: 3, latest_day: Math.max(0, days - 1),
  sessions: Array.from({ length: days }, (_, d) => ({ id: d + 1, day_number: d, status: d === days - 1 ? 'active' : 'completed', total_questions: 5, completed_questions: d === days - 1 ? 2 : 5, correct_count: 2 })) })"""


def open_path(page):
    page.locator('.nav-btn[data-tab="path"]:visible, [data-tab="path"]:visible').first.click()
    page.wait_for_selector("#page-path .duo-rail-container")


def shots(demo, browser, out):
    def one_view(name, size):
        ctx, page = demo.page(browser, size, device_scale_factor=2)
        def snap(k, full=False):
            page.wait_for_timeout(700); page.evaluate("() => { const t = document.getElementById('toast'); if (t) t.style.visibility = 'hidden'; }"); page.screenshot(path=out / f"{name}-{k}.png", full_page=full); print(name, k, page.evaluate(FITS))
        open_path(page); snap("1-mo-man"); page.evaluate("() => scrollTo(0, 0)"); snap("2-ca-trang", True)
        page.evaluate(FAKE, [1, None]); snap("3-ngay-dau")
        page.evaluate(FAKE, [40, None]); snap("4-40-ngay")
        page.evaluate(FAKE, [3, LONG]); snap("5-ten-dai")
        print(name, "errors", page.errors); ctx.close()

    for view in H.VIEWPORTS.items():
        one_view(*view)
    ctx, page = demo.page(browser, H.VIEWPORTS["1280"], reduced_motion="reduce")
    open_path(page); page.wait_for_timeout(600); print("reduced", page.evaluate(FITS)["loops"]); ctx.close()


def video(demo, browser, out):
    def one_view(name, size):
        tmp = tempfile.mkdtemp(prefix="focusdesk-path-video.")
        ctx, page = demo.page(browser, size, record_video_dir=tmp, record_video_size={"width": size[0], "height": size[1]})
        page.wait_for_timeout(500); open_path(page); page.wait_for_timeout(4000)
        page.locator(".subj-pill").nth(1).click(); page.wait_for_timeout(2500)
        page.mouse.move(size[0] / 2, size[1] / 2); page.mouse.wheel(0, 400); page.wait_for_timeout(1500)
        ctx.close(); shutil.move(page.video.path(), out / f"path-{name}.webm"); shutil.rmtree(tmp, ignore_errors=True)

    for view in H.VIEWPORTS.items():
        one_view(*view)


def measure(demo, browser, out, rate):
    rows = []
    def one_view(name, size):
        ctx, page = demo.page(browser, size)
        page.context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": rate})
        page.evaluate(H.OBSERVE); page.wait_for_timeout(400)
        page.evaluate("""() => { const b = document.createElement('button'); b.id = 'probe'; b.style.cssText = 'position:fixed;top:0;left:0;width:30px;height:30px;z-index:9999';
          b.onclick = () => { let x = 0; for (let i = 0; i < 6e7; i++) x += Math.sqrt(i); window.__x = x; }; document.body.append(b); }""")
        def step(label, act, wait):
            page.evaluate("() => { __ev.length = 0; __long.length = 0; }"); act(); page.wait_for_timeout(wait)
            ev, lg = page.evaluate("() => [__ev.map(e => e[1]), __long.slice()]")
            rows.append({"cpu": rate, "view": name, "action": label, "inp_ms": max(ev, default=0), "long_ms": lg}); return ev, lg
        ev, lg = step("(tự kiểm: chặn cố ý)", lambda: page.locator("#probe").click(), 1500)
        assert lg and max(ev, default=0) >= max(lg) - 8, f"instrument is blind {ev} {lg}"
        page.evaluate("() => probe.remove()")
        step("mở Luyện tập", lambda: open_path(page), 1500)
        for i in (1, 2, 0): step(f"đổi môn {i}", lambda i=i: page.locator(".subj-pill").nth(i).click(), 1200)
        step("vẽ 40 ngày", lambda: page.evaluate(FAKE, [40, None]), 1200)
        step("đứng yên 3 giây", lambda: None, 3000)
        fps = page.evaluate("() => new Promise(r => { let n = 0, t0 = performance.now(), last = t0, worst = 0; const f = t => { n++; worst = Math.max(worst, t - last); last = t; t - t0 < 2000 ? requestAnimationFrame(f) : r({ fps: Math.round(n / (t - t0) * 1000), worst_ms: Math.round(worst) }); }; requestAnimationFrame(f); })")
        rows.append({"cpu": rate, "view": name, "idle": fps, "animated": {k: sorted(v) for k, v in page.evaluate("__props").items()}}); ctx.close()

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
