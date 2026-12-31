"""E2E tests for UI8 boss battle lettering, sounds, fuse, 6-card layout, and winning scene."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer
from tests.e2e.test_boss_battle import (
    DATABASES,
    _answer_event,
    _api,
    _current_question_obj,
    _open_path_for,
    _push_answers,
    _seed_subject,
    _start_battle,
)


@pytest.fixture(scope="module")
def win_server():
    with IsolatedServer() as srv:
        DATABASES[srv.url] = Path(srv.tmp_dir) / "moodlearn.db"
        setup = _api(
            f"{srv.url}/api/auth/setup",
            method="POST",
            body={"username": "user-0", "password": "SuperSecret12345!", "device_name": "BossWinE2E"},
        )
        token = setup["token"]
        _api(f"{srv.url}/api/mood", method="POST", token=token, body={"mood": "normal"})
        yield srv.url, token


@pytest.fixture(autouse=True)
def _own_primary_device(win_server):
    with sqlite3.connect(DATABASES[win_server[0]]) as conn:
        conn.execute("UPDATE user_settings SET primary_device_id = NULL")


def _spy_sounds(page) -> None:
    page.evaluate("""() => {
        window.__bossSounds = [];
        if (AM.__spied) return;
        const orig = AM.phat.bind(AM);
        AM.phat = (k, n) => {
            window.__bossSounds.push({ k, t: performance.now() });
            return orig(k, n);
        };
        AM.__spied = true;
    }""")


def _answer_one(page, q_by_text: dict[str, dict], *, right: bool) -> None:
    q = _current_question_obj(page, q_by_text)
    idx = q["correct_index"] if right else (q["correct_index"] + 1) % len(q["options"])
    page.locator(f"#bossHand .boss-card[data-idx='{idx}']").click()


def test_win_4_stars_fonts_sounds_and_shelf_navigation(win_server):
    url, token = win_server
    sid, _ = _seed_subject(url, token, "DSA", days=15, question_target=16)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 655})
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid)
            _spy_sounds(page)

            # Battle fonts should not be active before opening a battle.
            loaded_before = page.evaluate(
                "() => [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family)"
            )
            assert "FD Dau" not in loaded_before

            _start_battle(page)
            battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
            q_by_text = {q["question"].strip(): q for q in battle["questions"] + battle["spares"]}

            # "TUYỆT KỸ" must not appear in finisher markup.
            assert "TUYỆT KỸ" not in page.locator("#bossFin").inner_text()

            # Check font families inside the battle.
            fonts = page.evaluate("""() => ({
                q: getComputedStyle(document.getElementById('bossQuestionText')).fontFamily,
                card: getComputedStyle(document.querySelector('#bossHand .boss-card-text')).fontFamily,
                badge: getComputedStyle(document.querySelector('#bossHand .boss-card b')).fontFamily,
            })""")
            assert "FD Noi" in fonts["q"]
            assert "Be Vietnam Pro" in fonts["card"]
            assert "FD Dau" in fonts["badge"]

            for _ in range(12):
                info = page.locator("#bossInfo").inner_text()
                _answer_one(page, q_by_text, right=True)
                page.wait_for_function(
                    "(was) => !document.querySelector('#bossEnd').classList.contains('hidden') || "
                    "(document.querySelector('#bossInfo').innerText !== was && document.querySelector('#bossHand .boss-card:not([disabled])'))",
                    arg=info,
                    timeout=5000,
                )

            # Finishing move runs with FocusDesk canvas flame (at most 2 canvases).
            expect(page.locator("#bossWinFin")).to_be_visible(timeout=4000)
            assert page.locator("#bossWinLua canvas").count() == 1
            assert page.locator("canvas").count() <= 2

            # Let the full winning scene play to the score card.
            expect(page.locator("#bossWinActions")).to_be_visible(timeout=18000)
            expect(page.locator("#bossWinTitle")).to_contain_text("Hạ được Kẻ Lãng Quên")
            expect(page.locator("#bossWinStars .s.on")).to_have_count(4)
            expect(page.locator("#bossWinDay")).to_have_text("Ngày 15")
            expect(page.locator("#bossWinDe")).to_have_text("DSA")
            expect(page.locator("#bossWinPages")).to_have_text("12")
            expect(page.locator("#bossWinExp")).to_have_text("+100 EXP")
            expect(page.locator("#bossWinMax")).to_have_text("/4.000")
            expect(page.locator("#bossWinPraise")).to_contain_text("Không sót câu nào… Ta tâm phục khẩu phục.")
            expect(page.locator("#bossWinExpTrack")).to_be_visible()

            sounds = [s["k"] for s in page.evaluate("() => window.__bossSounds")]
            assert sounds.count("danh") == 12
            assert sounds.count("boss") == 0
            assert sounds.count("ketlieu") == 1
            assert sounds.count("thang") == 1

            # "Đặt lên kệ" closes battle and opens profile tab.
            page.locator("#bossWinShelfBtn").click()
            expect(page.locator("#bossModal")).to_be_hidden(timeout=4000)
            expect(page.locator("#page-profile")).to_be_visible()
            expect(page.locator("#page-profile")).to_have_class(re.compile(r"\bpage\b.*\bactive\b"))
        finally:
            ctx.close()
            browser.close()


def test_win_1_star_skip_and_offline_win_and_rematch(win_server):
    url, token = win_server
    sid, _ = _seed_subject(url, token, "Mạng Máy Tính", days=15, question_target=16)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid)
            _spy_sounds(page)
            _start_battle(page)
            battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
            q_by_text = {q["question"].strip(): q for q in battle["questions"] + battle["spares"]}

            # 4 wrong answers then 8 right -> 80 HP down, 1 heart left, score 2666 (< 3000) => 1 star.
            for idx in range(12):
                info = page.locator("#bossInfo").inner_text()
                if idx == 11:
                    ctx.set_offline(True)
                _answer_one(page, q_by_text, right=idx >= 4)
                page.wait_for_function(
                    "(was) => !document.querySelector('#bossEnd').classList.contains('hidden') || "
                    "(document.querySelector('#bossInfo').innerText !== was && document.querySelector('#bossHand .boss-card:not([disabled])'))",
                    arg=info,
                    timeout=6000,
                )

            # One Escape press during winning animation goes straight to the score card.
            expect(page.locator("#bossWinFin")).to_be_visible(timeout=4000)
            page.keyboard.press("Escape")
            expect(page.locator("#bossWinActions")).to_be_visible(timeout=2000)
            expect(page.locator("#bossWinFin")).to_be_hidden()

            expect(page.locator("#bossWinStars .s.on")).to_have_count(1)
            expect(page.locator("#bossWinPages")).to_have_text("8")
            expect(page.locator("#bossWinExp")).to_have_text("+60 EXP")
            expect(page.locator("#bossWinPraise")).to_contain_text("Lì đòn ghê! Suýt nữa thì ta thắng rồi.")
            # Offline win: no level bar, shows "EXP cộng khi có mạng".
            expect(page.locator("#bossWinExpTrack")).to_have_count(0)
            expect(page.locator("#bossWinOfflineNote")).to_have_text("EXP cộng khi có mạng")

            # Sound "thang" plays once even when skipped.
            sounds = [s["k"] for s in page.evaluate("() => window.__bossSounds")]
            assert sounds.count("thang") == 1

            # Second Escape closes battle cleanly.
            ctx.set_offline(False)
            page.keyboard.press("Escape")
            expect(page.locator("#bossModal")).to_be_hidden(timeout=4000)
        finally:
            ctx.close()
            browser.close()

    # Rematch battle (attempt 2): at most 3 stars and 50% bonus EXP (+40 EXP for 3 stars).
    sid_r, _ = _seed_subject(url, token, "Đấu Lại", days=15, question_target=16)
    with sqlite3.connect(DATABASES[url]) as conn:
        user_id = conn.execute("SELECT id FROM users").fetchone()[0]
        conn.execute(
            """INSERT INTO boss_battles (user_id, subject_id, number, attempt, kind, questions, hp, hearts, started_on, finished_on, result, stars, score, bonus_exp)
               VALUES (?, ?, 1, 1, 'minor', '[]', 80, 5, '2025-02-01', '2025-02-01', 'lost', 0, 0, 0)""",
            (user_id, sid_r),
        )
    b2 = _api(f"{url}/api/boss/battles", method="POST", token=token, body={"subject_id": sid_r, "cards": []})
    assert b2["attempt"] == 2
    _push_answers(
        url,
        token,
        [
            _answer_event(q, correct=True, local_date="2025-06-01", minute=i, battle={"id": b2["id"], "turn": i + 1, "cards": []})
            for i, q in enumerate(b2["questions"][:-1])
        ],
    )
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 720}, reduced_motion="reduce")
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid_r)
            page.locator("#railBossBtn").click()
            expect(page.locator("#bossHand .boss-card").first).to_be_visible(timeout=5000)
            q_by_text = {q["question"].strip(): q for q in b2["questions"] + b2["spares"]}
            _answer_one(page, q_by_text, right=True)
            expect(page.locator("#bossWinStars .boss-win-star-slot")).to_have_count(3, timeout=4000)
            expect(page.locator("#bossWinStars .s.on")).to_have_count(3)
            expect(page.locator("#bossWinExp")).to_have_text("+40 EXP")
            expect(page.locator("#bossEnd")).to_contain_text("50%")
        finally:
            ctx.close()
            browser.close()


def test_major_boss_in_globe_and_reduced_motion(win_server):
    url, token = win_server
    sid, _ = _seed_subject(url, token, "Hệ Điều Hành", days=15, question_target=24)
    # Settle minor boss 1 via API, then add 15 study days for major boss 2.
    b1 = _api(f"{url}/api/boss/battles", method="POST", token=token, body={"subject_id": sid, "cards": []})
    _push_answers(
        url,
        token,
        [
            _answer_event(q, correct=True, local_date="2025-07-01", minute=i, battle={"id": b1["id"], "turn": i + 1, "cards": []})
            for i, q in enumerate(b1["questions"])
        ],
    )
    start_day = date(2025, 8, 1)
    _push_answers(
        url,
        token,
        [
            _answer_event(b1["questions"][k % len(b1["questions"])], correct=True, local_date=(start_day + timedelta(days=d)).isoformat(), minute=k)
            for d in range(15)
            for k in range(5)
        ],
    )
    b2 = _api(f"{url}/api/boss/battles", method="POST", token=token, body={"subject_id": sid, "cards": []})
    assert (b2["number"], b2["kind"]) == (2, "main")
    _push_answers(
        url,
        token,
        [
            _answer_event(q, correct=True, local_date="2025-09-01", minute=i, battle={"id": b2["id"], "turn": i + 1, "cards": []})
            for i, q in enumerate(b2["questions"][:-1])
        ],
    )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 720}, reduced_motion="reduce")
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid)
            page.locator("#railBossBtn").click()
            expect(page.locator("#bossHand .boss-card").first).to_be_visible(timeout=5000)
            q_by_text = {q["question"].strip(): q for q in b2["questions"] + b2["spares"]}
            _answer_one(page, q_by_text, right=True)
            expect(page.locator("#bossWinTitle")).to_contain_text("Hạ được Giám Khảo Đồng Hồ", timeout=4000)
            expect(page.locator("#bossWinGlobe .boss-major-svg")).to_be_visible()
            expect(page.locator("#bossWinDay")).to_have_text("Ngày 30")
            expect(page.locator("#bossWinStars .s.on")).to_have_count(4)
            expect(page.locator("#bossWinActions")).to_be_visible()
            assert page.evaluate(
                "() => document.getAnimations().filter(a => a.playState === 'running').length"
            ) == 0
        finally:
            ctx.close()
            browser.close()


def test_wrong_wait_2900ms_and_countdown_sounds_and_close_silence(win_server):
    url, token = win_server
    sid, _ = _seed_subject(url, token, "Boss Âm Thanh", days=15, question_target=16)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid)
            _spy_sounds(page)

            def with_clock(route):
                resp = route.fetch()
                data = resp.json()
                data["rules"]["minor"]["wrong_seconds"] = 6
                route.fulfill(response=resp, json=data)

            page.route("**/api/boss?*", with_clock)
            _start_battle(page)
            battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
            q_by_text = {q["question"].strip(): q for q in battle["questions"] + battle["spares"]}

            # Answer 1 wrong -> must NOT advance at 1850ms, must advance after 2900ms with fresh 6s clock.
            q1_text = page.locator("#bossQuestionText").inner_text().strip()
            _answer_one(page, q_by_text, right=False)
            page.wait_for_timeout(1850)
            assert page.locator("#bossQuestionText").inner_text().strip() == q1_text
            assert page.locator("#bossHand .boss-card").first.is_disabled()
            assert page.locator("#bossFuse").is_hidden()

            page.wait_for_timeout(1250)
            assert page.locator("#bossQuestionText").inner_text().strip() != q1_text
            expect(page.locator("#bossHand .boss-card").first).to_be_enabled()
            expect(page.locator("#bossInfo")).to_contain_text("Câu 2/12")
            expect(page.locator("#bossFuse")).to_be_visible()
            scale_at_start = page.evaluate(
                "() => new DOMMatrix(getComputedStyle(document.getElementById('bossTimeBar')).transform).a"
            )
            assert scale_at_start > 0.85

            # Let the 6s timer expire -> "dem" plays for 5..1s (5 times).
            expect(page.locator("#bossInfo")).to_contain_text("Câu 3/12", timeout=10000)
            sounds = [s["k"] for s in page.evaluate("() => window.__bossSounds")]
            assert sounds.count("boss") == 2
            assert sounds.count("dem") == 5

            # Leave right after a correct answer before 380ms hit timer -> no sounds after close!
            _answer_one(page, q_by_text, right=True)
            page.locator("#bossLeaveBtn").click()
            expect(page.locator("#bossModal")).to_be_hidden()
            count_at_close = len(page.evaluate("() => window.__bossSounds"))
            page.wait_for_timeout(600)
            sounds_after = [s["k"] for s in page.evaluate("() => window.__bossSounds")][count_at_close:]
            assert sounds_after == []
        finally:
            ctx.close()
            browser.close()


def test_lose_finisher_plays_ketlieu_and_thua_once(win_server):
    url, token = win_server
    sid, _ = _seed_subject(url, token, "Boss Thua", days=15, question_target=16)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid)
            _spy_sounds(page)
            _start_battle(page)
            battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
            q_by_text = {q["question"].strip(): q for q in battle["questions"] + battle["spares"]}

            for _ in range(5):
                info = page.locator("#bossInfo").inner_text()
                _answer_one(page, q_by_text, right=False)
                page.wait_for_function(
                    "(was) => !document.querySelector('#bossFin').classList.contains('hidden') || "
                    "(document.querySelector('#bossInfo').innerText !== was && document.querySelector('#bossHand .boss-card:not([disabled])'))",
                    arg=info,
                    timeout=5000,
                )

            expect(page.locator("#bossFin")).to_be_visible(timeout=4000)
            expect(page.locator("#bossEnd")).to_be_visible(timeout=7000)
            expect(page.locator("#bossEnd")).to_contain_text("Ký ức của bạn đã bị lấy đi")
            sounds = [s["k"] for s in page.evaluate("() => window.__bossSounds")]
            assert sounds.count("boss") == 5
            assert sounds.count("ketlieu") == 1
            assert sounds.count("thua") == 1
        finally:
            ctx.close()
            browser.close()


def test_6_cards_at_954px_and_no_sideways_scroll_across_viewports(win_server):
    url, token = win_server
    sid, _ = _seed_subject(url, token, "Boss 6 Lá", days=15, question_target=16, due_right_extra=26)
    with sqlite3.connect(DATABASES[url]) as conn:
        five = ["Một", "Hai", "Ba", "Bốn", "Năm"]
        conn.execute(
            "UPDATE questions SET options_json = ?, correct_index = 0 WHERE subject_id = ?",
            (json.dumps(five), sid),
        )

    def with_extra(route):
        resp = route.fetch()
        data = resp.json()
        b = data.get("battle") if isinstance(data, dict) and "battle" in data else data
        if isinstance(b, dict):
            for q in b.get("questions", []) + b.get("spares", []):
                q["extra_options"] = ["SáuSiêuDàiKhôngNgắtDòngRấtDài"]
        route.fulfill(response=resp, json=data)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for w, h in ((954, 700), (1024, 700), (1280, 655), (1600, 855), (390, 844)):
            ctx = browser.new_context(viewport={"width": w, "height": h})
            try:
                page = ctx.new_page()
                page.route("**/api/boss**", with_extra)
                _open_path_for(page, url, token, sid)
                page.locator("#railBossBtn").click()
                expect(page.locator("#bossEnterBtn, #bossHand .boss-card").first).to_be_visible(timeout=5000)
                if page.locator("#bossEnterBtn").is_visible():
                    page.locator("[data-pick-add='shield']").click()
                    page.locator("#bossEnterBtn").click()
                expect(page.locator("#bossHand .boss-card").first).to_be_visible(timeout=5000)

                overflow = page.evaluate("""() => ({
                    doc: document.documentElement.scrollWidth > window.innerWidth,
                    modal: document.getElementById('bossModal').scrollWidth > window.innerWidth,
                })""")
                assert not overflow["doc"] and not overflow["modal"], f"Sideways scroll at {w}x{h}: {overflow}"

                if w == 954:
                    battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
                    q_by_text = {q["question"].strip(): q for q in battle["questions"] + battle["spares"]}
                    # First wrong answer turns on wrong_before -> next question has 6 cards and debuffs!
                    info = page.locator("#bossInfo").inner_text()
                    _answer_one(page, q_by_text, right=False)
                    page.wait_for_function(
                        "(was) => document.querySelector('#bossInfo').innerText !== was && document.querySelector('#bossHand .boss-card:not([disabled])')",
                        arg=info,
                        timeout=5000,
                    )
                    expect(page.locator("#bossHand .boss-card")).to_have_count(6)
                    page.wait_for_function(
                        "() => [...document.querySelectorAll('#bossHand .boss-card')].every(c => c.getAnimations().length === 0)",
                        timeout=3000,
                    )
                    metrics = page.evaluate("""() => {
                        const cards = [...document.querySelectorAll('#bossHand .boss-card')];
                        const lastRect = cards[cards.length - 1].getBoundingClientRect();
                        const blockers = ['#bossBuffs', '#bossDebuffs', '#bossHearts']
                            .map(s => document.querySelector(s)?.getBoundingClientRect())
                            .filter(r => r && r.width > 0)
                            .map(r => r.left);
                        const sizes = cards.map(c => ({
                            txt: c.querySelector('.boss-card-text').textContent,
                            fs: parseFloat(getComputedStyle(c.querySelector('.boss-card-text')).fontSize),
                            bottom: c.querySelector('.boss-card-text').getBoundingClientRect().bottom,
                        }));
                        return {
                            lastRight: lastRect.right,
                            minBlockerLeft: Math.min(...blockers),
                            sizes,
                            innerHeight: window.innerHeight,
                            scrollOverflow: document.getElementById('bossModal').scrollWidth > window.innerWidth,
                        };
                    }""")
                    assert not metrics["scrollOverflow"]
                    assert metrics["lastRight"] <= metrics["minBlockerLeft"] + 2, metrics
                    normal_fs = {s["fs"] for s in metrics["sizes"] if len(s["txt"]) < 10}
                    assert len(normal_fs) == 1, metrics["sizes"]
                    long_card = next(s for s in metrics["sizes"] if len(s["txt"]) > 20)
                    assert long_card["fs"] <= next(iter(normal_fs))
                    assert all(s["bottom"] <= metrics["innerHeight"] for s in metrics["sizes"])

                    # Tabbing through all 6 cards never scrolls the page.
                    for _ in range(7):
                        page.keyboard.press("Tab")
                    scrolled = page.evaluate(
                        "() => document.documentElement.scrollTop + document.body.scrollTop + document.getElementById('bossModal').scrollTop"
                    )
                    assert scrolled == 0
            finally:
                ctx.close()
        browser.close()
