"""Fish, 25/12: this version has no AI. Nobody who uses the app can see that an older one had it."""

import json
import re
import sqlite3
from contextlib import closing, contextmanager
from itertools import pairwise
from pathlib import Path

import pytest
from conftest import answer_quiz, pick_first_card
from playwright.sync_api import expect, sync_playwright
from test_study_session import (
    SAMPLE_DOC_A,
    SAMPLE_DOC_B,
    _launch_day,
    _seed_user_and_subjects,
    _swipe_flashcard_right,
)

from tests.e2e.isolated_server import IsolatedServer

ROOT = Path(__file__).resolve().parents[2]
# "ai" is a Vietnamese word ("ai đó"): only the capitals count.
NAMES_AI = re.compile(r"\bAI\b|(?i:api[ -]?key|gemini|openai|openrouter|ollama|chatbot|provider|token|offline fallback|rate limit|quota)")
TABS = ("profile", "home", "path", "notes")
DIALOGS = ("moodModal", "addSubjectModal", "subjectDetailModal", "noteModal", "settingsModal", "accountModal")
# Text on screen and every text a screen reader or a hover gives, open or not: the hidden part of a page is shown by the next tap.
SAID = """() => {
    const out = [document.title];
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) if (!walk.currentNode.parentElement.closest('script, style')) out.push(walk.currentNode.data);
    for (const el of document.querySelectorAll('*'))
        for (const name of ['aria-label', 'title', 'placeholder', 'alt', 'aria-description', 'label']) if (el.hasAttribute(name)) out.push(el.getAttribute(name));
    return [...out, ...(window.__toasts || [])].map((text) => text.trim()).filter(Boolean);
}"""


def _clean(page, where):
    assert [text for text in page.evaluate(SAID) if NAMES_AI.search(text)] == [], where


@contextmanager
def _app(size=(1280, 655), subjects=(), before=None):
    """A page signed in to a server started as the app starts it: AI_ENABLED is not set."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(srv.url, list(subjects))
        if before:
            before(srv, seeded)
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, service_workers="block")
        page = ctx.new_page()
        asked, errors = [], []
        page.on("request", lambda request: asked.append(request.url))
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{srv.url}/api/health")
        page.evaluate("""([token]) => {
            localStorage.setItem('auth_token', token);
            localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' }));
            localStorage.setItem('today_mood', 'normal');
        }""", [token])
        page.goto(srv.url, wait_until="networkidle")
        page.evaluate("""() => {
            closeModal('authModal'); closeModal('moodModal');
            window.__toasts = [];
            new MutationObserver(() => window.__toasts.push(document.getElementById('toast').textContent))
                .observe(document.getElementById('toast'), { childList: true, characterData: true, subtree: true });
        }""")
        try:
            yield page, seeded
            assert [url for url in asked if re.search(r"/api/ai-config|/prefetch|chatbot|ai-settings", url)] == []
            assert errors == []
        finally:
            ctx.close()
            browser.close()


def _old_jobs(srv, seeded):
    """What an older version left behind: uploads that failed because of its AI, and one that failed for its own reason."""
    with closing(sqlite3.connect(Path(srv.tmp_dir) / "moodlearn.db")) as conn, conn:
        conn.executemany(
            "INSERT INTO jobs (id, user_id, subject_id, status, filename, error_code, error_detail) VALUES (?, 'user-0', ?, 'failed', ?, ?, ?)",
            [("old-1", seeded[0]["id"], "mot.pdf", "AUTH", "Gemini từ chối API key."),
             ("old-2", seeded[0]["id"], "hai.pdf", "TOKEN_BUDGET", "Đã vượt trần token AI theo ngày."),
             ("old-3", seeded[0]["id"], "ba.pdf", "PARSE_FAILED", "Tệp ba.pdf bị hỏng.")],
        )


def test_no_page_and_no_dialog_names_ai():
    with _app(subjects=[("Sinh học", SAMPLE_DOC_A, 3), ("Vật lý", SAMPLE_DOC_B, 1)], before=_old_jobs) as (page, seeded):
        for tab in TABS:
            page.click(f'.nav-item[data-tab="{tab}"]')
            page.wait_for_timeout(500)
            _clean(page, tab)
        page.click('.nav-item[data-tab="home"]')
        page.evaluate("(id) => openSubjectDetail(id)", seeded[0]["id"])
        jobs = page.locator("#detailUploadJobs")
        page.evaluate("""async (subjectId) => {
            for (const job of await api('/api/jobs?ids=old-1,old-2,old-3')) activeUploadJobs[job.id] = { filename: job.id, ...job, subjectId };
            renderUploadJobs();
        }""", seeded[0]["id"])
        expect(jobs.locator(".job-item")).to_have_count(3)
        expect(jobs.get_by_text("Tạo câu hỏi chưa thành công. Bấm Thử lại.")).to_have_count(2)
        expect(jobs.get_by_text("Tệp ba.pdf bị hỏng.")).to_have_count(1)
        _clean(page, "subject details")
        for dialog in DIALOGS:
            page.evaluate("(id) => { document.querySelectorAll('.modal-backdrop').forEach((el) => closeModal(el.id)); openModal(id); }", dialog)
            _clean(page, dialog)
        page.evaluate("() => document.querySelectorAll('.modal-backdrop').forEach((el) => closeModal(el.id))")
        for mode in ("login", "setup"):
            page.evaluate("(mode) => { openModal('authModal'); switchAuthMode(mode); }", mode)
            _clean(page, mode)


def test_the_gear_opens_the_study_settings_and_they_are_saved():
    with _app(subjects=[("Sinh học", SAMPLE_DOC_A, 1)]) as (page, _):
        page.click("#settingsTriggerBtn")
        dialog = page.locator("#settingsModal")
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text("Số câu mới tạo mỗi ngày")
        page.fill("#settingDailyLimit", "21")
        dialog.locator("button[type='submit']").click()
        expect(dialog).to_be_hidden()
        page.wait_for_function("() => state.bootstrap.daily_gen_limit === 21")
        _clean(page, "saved")


def test_a_lesson_from_its_first_card_to_the_slip_names_no_ai():
    with _app(subjects=[("Sinh học", SAMPLE_DOC_A, 2)]) as (page, seeded):
        subject = seeded[0]["id"]
        _launch_day(page, subject, 0, mode="flashcard")
        _clean(page, "fan of cards")
        pick_first_card(page)
        _clean(page, "flashcard")
        page.locator("#flashcardEl").click()
        _clean(page, "flashcard back")
        _swipe_flashcard_right(page)
        page.locator("#arenaCloseBtn").click()
        _launch_day(page, subject, 0, mode="quiz")
        _clean(page, "quiz")
        for _ in range(page.evaluate("() => state.arena.questions.length")):
            answer_quiz(page, 0)
            expect(page.locator("#quizFeedback .feedback-box")).to_be_visible()
            _clean(page, "feedback")
            page.locator("#arenaNextBtn").click()
        expect(page.locator("#lessonDone")).to_be_visible()
        _clean(page, "slip")
        page.locator("#arenaCloseBtn").click()
        page.evaluate("(id) => FocusDeskBossUI.openForSubject(id)", subject)
        page.wait_for_timeout(800)
        _clean(page, "boss")


def test_an_empty_account_names_no_ai():
    with _app() as (page, _):
        for tab in TABS:
            page.click(f'.nav-item[data-tab="{tab}"]')
            page.wait_for_timeout(400)
            _clean(page, tab)


def test_a_link_to_the_old_chatbot_tab_opens_home():
    with _app(subjects=[("Sinh học", SAMPLE_DOC_A, 1)]) as (page, _):
        page.click('.nav-item[data-tab="notes"]')
        page.evaluate("() => switchTab('chatbot')")
        expect(page.locator("#page-home")).to_have_class(re.compile(r"\bactive\b"))
        expect(page.locator('.nav-item[data-tab="home"]')).to_have_class(re.compile(r"\bactive\b"))
        assert page.locator(".page.active").count() == 1
        assert page.locator("#page-chatbot, [data-tab='chatbot']").count() == 0


@pytest.mark.parametrize("size", [(1280, 655), (1600, 855), (390, 844)], ids=lambda size: f"{size[0]}x{size[1]}")
def test_the_menu_of_four_is_even_and_in_the_middle(size):
    with _app(size) as (page, _):
        page.wait_for_timeout(400)
        seen = page.evaluate("""() => {
            const box = (el) => { const r = el.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, mid: (r.left + r.right) / 2 }; };
            const items = [...document.querySelectorAll('.bottom-nav .nav-item')];
            return { nav: box(document.querySelector('.bottom-nav')), width: innerWidth, height: innerHeight, items: items.map((el) => ({
                name: el.querySelector('.nav-label').textContent.trim(), ...box(el), icon: box(el.querySelector('.nav-icon')), label: box(el.querySelector('.nav-label')),
                cut: el.querySelector('.nav-label').scrollWidth > el.querySelector('.nav-label').clientWidth + 1 })),
                columns: getComputedStyle(document.querySelector('.bottom-nav-inner')).gridTemplateColumns.split(' ').map(parseFloat) };
        }""")
        items = seen["items"]
        assert [item["name"] for item in items] == ["Cá nhân", "Trang chủ", "Luyện tập", "Ghi chú"]
        assert len(seen["columns"]) == 4 and max(seen["columns"]) - min(seen["columns"]) < 1
        assert abs(seen["nav"]["mid"] - seen["width"] / 2) < 1
        mids = [item["mid"] for item in items]
        steps = [b - a for a, b in pairwise(mids)]
        assert max(steps) - min(steps) < 1.5, mids
        assert abs((mids[0] + mids[-1]) / 2 - seen["nav"]["mid"]) < 1.5
        assert items[1]["icon"]["top"] < seen["nav"]["top"] + 12 < items[0]["icon"]["top"] + 12  # raised
        for item in items:
            assert not item["cut"] and item["left"] >= seen["nav"]["left"] and item["right"] <= seen["nav"]["right"], item
            assert item["label"]["bottom"] <= seen["height"], item


def test_the_files_of_the_app_do_not_carry_ai():
    manifest = json.loads((ROOT / "frontend/manifest.json").read_text(encoding="utf-8"))
    assert not NAMES_AI.search(json.dumps(manifest, ensure_ascii=False))
    html, worker = ((ROOT / "frontend" / name).read_text(encoding="utf-8") for name in ("index.html", "sw.js"))
    for part in ("chatbot", "ai-settings", "apiKeyModal", "arenaAiBanner"):
        assert part not in html and part not in worker, part
    for kept in ("chatbot.js", "ai-settings.js", "ai-settings.html"):
        assert (ROOT / "frontend/js/views" / kept).is_file(), kept
