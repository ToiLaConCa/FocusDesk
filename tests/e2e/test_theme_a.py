"""Theme A (T8): colours come from tokens, amber keeps its few jobs, five drawn dock icons, readable text."""
import json
import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
CSS = re.sub(r"/\*.*?\*/", "", (ROOT / "frontend/css/style.css").read_text(encoding="utf-8"), flags=re.DOTALL)
ROOT_BLOCK = re.search(r":root\s*\{(.*?)\n\}", CSS, re.DOTALL)
VARS = dict(re.findall(r"(--[\w-]+):\s*([^;]+);", ROOT_BLOCK.group(1)))
RULES = re.findall(r"([^{}]+)\{([^{}]*)\}", CSS.replace(ROOT_BLOCK.group(0), ""))
TOKENS = json.loads((ROOT / "docs/wireframes/style/tokens.fixed.json").read_text(encoding="utf-8"))["colors"]

THEME = {
    "--background": "#14161D", "--surface-dark": "#1E222C", "--surface-elevated": "#2A303D", "--border": "#3A4252",
    "--text-primary": "#ECEEF3", "--text-secondary": "#A9B3C3", "--text-secondary-elevated": "#A9B3C3",
    "--amber": "#FFA552", "--text-on-primary-action": "#1A1208",
    "--selected-bg": "#3B4354", "--selected-text": "#FFFFFF",
    "--answer-correct-bg": "#16362D", "--answer-correct": "#6EE7B7",
    "--answer-wrong-bg": "#3B2025", "--answer-wrong": "#FFA39B",
}
# "Xáo bài" has the amber edge of the approved mockup.
# Primary buttons, XP/level, streak, progress (the rail and "due" counts show progress), the open dock tab, the flame logo.
AMBER_OK = re.compile(
    r"btn-primary|add-subject|exp-|xp-|-lvl|level-|streak|^\s*\.flame-icon\s*$|heat-cell|day-circle|day-flame|progress|prog-bar|"
    r"duo-node|rail-node|duo-rail|rail-travel-light|pulse-ring|active-status-tag|nav-item|brand-logo|^\s*\.fc-shuffle-btn\s*$|"
    r"stats-days|stats-segs|stats-cta|stats-due|"
    r"arena-seg|quiz-conf-sure|feedback-next-btn|lesson-way|lesson-act-primary|fc-to-quiz-btn|"
    r"^\s*\.modal-card\.paper :is\(\.btn-primary|^\s*\.btn-success\)|"  # the one main button of a paper dialog (approved mockup)
    r"^\s*#page-chatbot \.cb-paper button\s*$|"  # the one main button of the chatbot's paper (approved mockup)
    r"^\s*\.boss-(?:figure-main|say|card)\b"  # inside the battle, whose colours Fish approved with its own picture
)


def _amber_vars() -> set[str]:
    """--amber and everything in :root that is painted with it, also through aliases."""
    names = {k for k, v in VARS.items() if re.search(r"#FFA552|#FF9F43|255, ?1(59|65), ?(67|82)|#D97706", v, re.IGNORECASE)}
    while True:
        more = {k for k, v in VARS.items() if any(f"var({n})" in v for n in names)} - names
        if not more:
            return names
        names |= more


def test_css_and_token_file_hold_theme_a():
    assert {k: VARS.get(k, "").upper() for k in THEME} == THEME
    flat = json.dumps(TOKENS).upper()
    assert [c for c in THEME.values() if c not in flat] == []


def test_no_raw_colour_outside_root():
    raw = re.compile(r"(?:#|%23)[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(\s*[\d.]")
    found = [(sel.strip()[:60], line.strip()) for sel, body in RULES for line in body.split(";")
             if raw.search(line) and "mask-image" not in line]
    assert found == []


def test_no_text_uses_a_colour_too_dark_to_read():
    """Also in states the page walk does not reach: disabled buttons, error lines written by app.js."""
    dark = re.compile(r"(?<![-\w])color:\s*var\(--(?:danger|text-muted|border|border-strong|amber-pressed|brand-disabled)\)")
    files = {"css": CSS, "html": (ROOT / "frontend/index.html").read_text(encoding="utf-8"),
             **{f.name: f.read_text(encoding="utf-8") for f in (ROOT / "frontend/js").rglob("*.js")}}
    assert {n: dark.findall(t) for n, t in files.items() if dark.search(t)} == {}


def test_keyboard_focus_is_visible_on_the_home_tools_and_dock():
    import theme_review as T
    with T.H.Demo() as demo, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            ctx, page = demo.page(browser, (1280, 720))
            seen = {}
            for _ in range(40):
                page.keyboard.press("Tab")
                name, ring = page.evaluate("""() => { const e = document.activeElement, c = getComputedStyle(e);
                    return [e.id || e.dataset.tab || e.className, [c.outlineStyle, parseFloat(c.outlineWidth), c.outlineColor]]; }""")
                if page.evaluate("() => document.activeElement !== document.body"):  # past the last control
                    seen[name] = ring
            assert {"subjectSearchInput", "home", "path"} <= set(seen), list(seen)
            weak = {n: ring for n, ring in seen.items() if ring[0] != "solid" or ring[1] < 2 or ring[2] != "rgb(236, 238, 243)"}
            assert weak == {}
            ctx.close()
        finally:
            browser.close()


def test_amber_is_only_used_for_its_jobs():
    amber = _amber_vars() - {"--glow-card-front", "--paper-focus"}  # the ring in the approved picture of the paper dialogs
    wrong = [(sel.strip()[:80], line.strip()) for sel, body in RULES for line in body.split(";")
             if any(f"var({n})" in line for n in amber)
             and any(not AMBER_OK.search(part) for part in sel.split(","))]
    assert wrong == []


SELECTED = ("rgb(59, 67, 84)", "rgb(255, 255, 255)")
QUIZ_PICK = ("rgb(59, 53, 96)", "rgb(236, 238, 243)")
CARD_BG = "(i) => getComputedStyle(document.querySelector(`#quizOptions .quiz-opt-card[data-opt-row='${i}']`)).backgroundColor"
OPTION = "(i) => { const c = getComputedStyle(document.querySelector(`#quizOptions .quiz-opt[data-idx='${i}']`)); return [c.color, c.opacity]; }"
HOLD_SAVE = """() => { const open = FocusDeckDB.open.bind(FocusDeckDB); const gate = new Promise((r) => { window.__save = r; });
    FocusDeckDB.open = async () => { await gate; return open(); }; }"""


@pytest.fixture()
def quiz_page():
    import theme_review as T
    with T.H.Demo() as demo, sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = demo.page(browser, (1280, 720))
        page.evaluate("() => launchDaySession(1, 4, 'quiz')")
        page.wait_for_selector("#quizOptions .quiz-opt")
        page.wait_for_timeout(400)
        yield T, page
        ctx.close()
        browser.close()


def test_chosen_answer_keeps_its_colour_on_hover_and_while_saving(quiz_page):
    """Answer first, confidence second."""
    T, page = quiz_page
    T.opt(page, 0)
    page.locator("#quizOptions .quiz-opt[data-idx='0']").hover()
    page.wait_for_timeout(300)
    assert page.evaluate(CARD_BG, 0) == QUIZ_PICK[0]
    assert page.evaluate(OPTION, 0) == [QUIZ_PICK[1], "1"]
    page.evaluate(HOLD_SAVE)
    T.conf(page, "sure")
    expect(page.locator("#quizOptions .quiz-opt[data-idx='0']")).to_be_disabled()
    page.wait_for_timeout(300)
    assert page.evaluate(CARD_BG, 0) == QUIZ_PICK[0]
    assert page.evaluate(OPTION, 0) == [QUIZ_PICK[1], "1"]
    assert page.evaluate(CARD_BG, 1) != QUIZ_PICK[0]
    page.evaluate("() => window.__save()")
    expect(page.locator("#quizOptions .quiz-opt.correct")).to_have_count(1)
    expect(page.locator("#quizOptions .pending-selected")).to_have_count(0)


def test_dont_know_after_choosing_an_answer_unmarks_it(quiz_page):
    T, page = quiz_page
    T.opt(page, 0)
    page.evaluate(HOLD_SAVE)
    page.locator("#quizDontKnowBtn").click()
    expect(page.locator("#quizDontKnowBtn")).to_be_disabled()
    page.wait_for_timeout(300)
    assert page.evaluate(CARD_BG, 0) != QUIZ_PICK[0]


def test_theme_colour_of_the_browser_bar_follows():
    head = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    assert re.search(r'name="theme-color"\s+content="#14161D"', head, re.IGNORECASE)
    manifest = json.loads((ROOT / "frontend/manifest.json").read_text(encoding="utf-8"))
    assert (manifest["background_color"].upper(), manifest["theme_color"].upper()) == ("#14161D", "#14161D")


def test_dock_has_the_drawn_icons():
    html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    dock = html[html.index('<nav class="bottom-nav"'):]
    dock = dock[:dock.index("</nav>")]
    for tab in ("profile", "home", "path", "notes"):
        drawn = (ROOT / f"docs/review/theme-a/mau/{tab}.svg").read_text(encoding="utf-8")
        button = dock[dock.index(f'data-tab="{tab}"'):]
        button = button[:button.index("</button>")]
        assert re.findall(r' d="([^"]+)"', button) == re.findall(r' d="([^"]+)"', drawn), tab
        svg = button[button.index("<svg"):button.index(">", button.index("<svg"))]
        assert 'viewBox="0 0 64 64"' in svg and 'stroke-width="5"' in svg and 'stroke-linecap="round"' in svg, tab


def test_text_is_readable_on_home_quiz_and_cards():
    import theme_review as T
    with T.H.Demo() as demo, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            assert T.review(demo, browser) == {}
        finally:
            browser.close()


def test_flame_icon_marks_only_the_logo_and_the_streak():
    """.flame-icon is amber, so nothing else may carry it (the mood "Hăng hái" also shows a flame)."""
    files = [ROOT / "frontend/index.html", *(ROOT / "frontend/js").rglob("*.js")]
    lines = [line for f in files for line in f.read_text(encoding="utf-8").splitlines()]
    users = [i for i, line in enumerate(lines) if re.search(r"[\"' ]flame-icon[\"' ]", line)]
    wrong = [lines[i].strip()[:90] for i in users
             if not re.search(r"brand-logo|streak|chuỗi|day-flame", " ".join(lines[max(0, i - 2):i + 1]), re.IGNORECASE)]
    assert users and wrong == []


def test_mood_dialog_colours():
    import theme_review as T
    with T.H.Demo() as demo, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            ctx, page = demo.page(browser, (1280, 720))
            page.evaluate("async () => { await selectMood('hyped'); updateMoodModalUI(); openModal('moodModal'); }")
            expect(page.locator("#moodCardHyped.active")).to_be_visible()
            page.wait_for_timeout(400)
            colour = "(s) => getComputedStyle(document.querySelector(s)).color"
            for part in ("title", "badge", "desc"):
                assert page.evaluate(colour, f"#moodCardHyped .mood-card-{part}") == SELECTED[1], part
            for mood in ("Tired", "Normal", "Hyped"):
                assert page.evaluate(colour, f"#moodCard{mood} .lucide-icon") in {"rgb(236, 238, 243)", SELECTED[1]}, mood
            assert page.evaluate(T.CONTRAST) == []
            ctx.close()
        finally:
            browser.close()


def test_text_is_readable_on_the_learning_path():
    import theme_review as T
    with T.H.Demo() as demo, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for size in T.H.VIEWPORTS.values():
                ctx, page = demo.page(browser, size)
                page.evaluate("() => switchTab('path')")
                expect(page.locator("#page-path #railMap")).to_be_visible()
                page.wait_for_timeout(500)
                assert page.evaluate(T.CONTRAST) == [], size
                assert page.evaluate("() => getComputedStyle(document.getElementById('pathActiveSubjectIcon')).color") == "rgb(236, 238, 243)"
                ctx.close()
        finally:
            browser.close()


def test_dock_icons_have_the_chosen_sizes():
    import theme_review as T
    with T.H.Demo() as demo, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for size in T.H.VIEWPORTS.values():
                ctx, page = demo.page(browser, size)
                sizes = page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('.bottom-nav [data-tab]')].map((b) => {
                    const c = getComputedStyle(b.querySelector('svg')); return [b.dataset.tab, [c.width, c.height]]; }))""")
                small = ["24px", "24px"]
                assert sizes == {"profile": small, "home": ["26px", "26px"], "path": small, "notes": small}, size
                ctx.close()
        finally:
            browser.close()
