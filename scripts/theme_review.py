"""Colours on Home, Quiz and the card deck, demo data. usage: python scripts/theme_review.py OUT  (pictures + contrast list)"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import home_review as H
from playwright.sync_api import sync_playwright
from quiz_review import (  # also puts the demo questions into H.seed
    answer,
    conf,
    nxt,
    open_lesson,
    open_quiz,
    opt,
    way,
)

# Every visible text against the worst colour painted under it (solid layers, tints and gradient stops).
CONTRAST = r"""() => {
  const cv = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
  const rgba = (c) => { cv.clearRect(0, 0, 1, 1); cv.fillStyle = c; cv.fillRect(0, 0, 1, 1); const d = cv.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const over = (f, b) => [0, 1, 2].map((i) => f[3] * f[i] + (1 - f[3]) * b[i]).concat(1);
  const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const page = rgba(getComputedStyle(document.body).backgroundColor);
  const under = (el) => {
    const layers = [];
    for (let e = el; e; e = e.parentElement) {
      const s = getComputedStyle(e); const own = [rgba(s.backgroundColor)];
      if (s.backgroundImage !== 'none') own.push(...(s.backgroundImage.match(/rgba?\([^)]*\)/g) || []).map(rgba));
      layers.unshift(own.filter((c) => c[3] > 0));
    }
    let bases = [page];
    for (const own of layers) for (const c of own) bases = c[3] === 1 && c === own[0] ? [c] : bases.flatMap((b) => [b, over(c, b)]).slice(-64);
    return bases;
  };
  const out = [], modal = document.querySelector('#studyModal:not(.hidden)');  // the page behind an open study screen is covered
  for (const el of (modal || document.body).querySelectorAll('*')) {
    const text = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join(' ').trim();
    if (!text || el.closest('[aria-hidden="true"], script, style, option')) continue;
    const r = el.getBoundingClientRect(); if (!r.width || !r.height || !el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) continue;
    const fg = rgba(getComputedStyle(el).color);
    const worst = Math.min(...under(el).map((b) => ratio(over(fg, b), b)));
    if (worst < 4.5) out.push(`${worst.toFixed(2)} ${el.className || el.tagName} "${text.slice(0, 30)}"`);
  }
  return out;
}"""


def walk(demo, browser, size, see):
    """Goes through the three screens and calls see(page, name) on each state."""
    ctx, page = demo.page(browser, size)
    page.evaluate("() => { const t = document.getElementById('toast'); if (t) t.style.visibility = 'hidden'; }")
    see(page, "1-home")
    open_quiz(page); see(page, "2-quiz")
    opt(page, 2); page.wait_for_timeout(500); see(page, "3-quiz-chon")
    conf(page, "sure"); page.wait_for_timeout(700); see(page, "4-quiz-cau-1")
    nxt(page); answer(page, True); page.wait_for_timeout(700); see(page, "5-quiz-cau-2")
    while page.locator("#quizOptions").count():
        nxt(page)
        if page.locator("#quizOptions").count():
            answer(page, True)
    page.wait_for_timeout(2200); see(page, "5b-phieu-ket-qua")
    page.locator("#arenaCloseBtn").click(); page.wait_for_timeout(500)
    open_lesson(page); see(page, "5c-chon-kieu"); way(page, "flashcard")
    page.wait_for_selector(".fc-fan-card"); page.wait_for_timeout(700); see(page, "6-quat")
    b = page.locator(".fc-fan-card").nth(2).bounding_box()
    page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); page.wait_for_timeout(900); see(page, "7-the-truoc")
    page.locator("#flashcardEl").click(); page.wait_for_timeout(800); see(page, "8-the-sau")
    errors = page.errors
    ctx.close()
    return errors


def review(demo, browser, out=None):
    """One pass per size (answers stay on the demo server). Returns the unreadable texts and the console errors."""
    bad = {}
    for name, size in H.VIEWPORTS.items():
        def see(page, k, n=name):
            bad[f"{n} {k}"] = page.evaluate(CONTRAST)
            if out:
                page.screenshot(path=out / f"{n}-{k}.png")
        bad[f"{name} console"] = walk(demo, browser, size, see)
    return {k: v for k, v in bad.items() if v}


def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    with H.Demo() as demo, sync_playwright() as p:
        browser = p.chromium.launch()
        print("contrast < 4.5 and console errors:", json.dumps(review(demo, browser, out), ensure_ascii=False, indent=1))
        browser.close()


if __name__ == "__main__":
    main()
