"""E2E tests for UI3 boss battle screen (docs/CONTRACT.md C22 & docs/STUDY_SESSION.md section H)."""

from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.request
import uuid
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer, settle

DATABASES: dict[str, Path] = {}  # server url -> its database


def _api(url: str, *, method: str = "GET", token: str | None = None, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _push_answers(server_url: str, token: str, events: list[dict]) -> dict:
    return _api(
        f"{server_url}/api/sync/push",
        method="POST",
        token=token,
        body={"device_id": "boss-e2e-dev", "events": events},
    )


def _answer_event(
    q: dict,
    *,
    correct: bool,
    local_date: str,
    minute: int = 0,
    battle: dict | None = None,
) -> dict:
    sel = q["correct_index"] if correct else (q["correct_index"] + 1) % len(q["options"])
    payload: dict = {
        "question_id": q["id"],
        "mode": "quiz",
        "selected_index": sel,
        "confidence": "sure",
        "session_id": -1,
        "local_date": local_date,
        "local_hour": 9 + (minute // 60),
    }
    if battle is not None:
        payload["battle"] = battle
    return {
        "event_id": str(uuid.uuid4()),
        "type": "answer",
        "payload": payload,
        "client_ts": f"{local_date}T09:{minute % 60:02d}:00Z",
    }


def _seed_subject(
    server_url: str,
    token: str,
    name: str,
    *,
    days: int,
    question_target: int = 16,
    due_right_extra: int = 0,
    answered: int = 4,
) -> tuple[int, list[dict]]:
    subj = _api(
        f"{server_url}/api/subjects",
        method="POST",
        token=token,
        body={"name": name, "description": "Boss E2E", "icon": "📘", "color": "#2F6B46"},
    )
    sid = subj["id"]
    questions = []
    with sqlite3.connect(DATABASES[server_url]) as conn:
        user_id = conn.execute("SELECT id FROM users").fetchone()[0]
        for n in range(question_target):
            options = [f"{word} {n}" for word in ("Đúng là", "Không phải", "Gần giống", "Trái với")]
            options = options[-(n % 4):] + options[: -(n % 4)] if n % 4 else options
            question = {"question": f"{name}: câu {n}?", "options": options, "correct_index": n % 4}
            question["id"] = conn.execute(
                """INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front,
                   flashcard_back, bloom, next_review_date) VALUES (?,?,?,?,?,'Vì sao',?,?,?,'2025-01-01')""",
                (user_id, sid, question["question"], json.dumps(options), n % 4, question["question"], options[n % 4], n % 4 + 1),
            ).lastrowid
            questions.append(question)
    _push_answers(
        server_url, token, [_answer_event(q, correct=True, local_date="2025-01-01", minute=n) for n, q in enumerate(questions[:answered])]
    )

    start_day = date(2025, 3, 1)
    all_events: list[dict] = []
    for d in range(days):
        d_str = (start_day + timedelta(days=d)).isoformat()
        for k in range(5):
            q = questions[(d * 5 + k) % len(questions)]
            all_events.append(_answer_event(q, correct=True, local_date=d_str, minute=k))
    if all_events:
        _push_answers(server_url, token, all_events)

    # Long after the study days, so that every answer is a due one: 25 of them earn a card.
    _push_answers(server_url, token, [
        _answer_event(questions[n % len(questions)], correct=True, local_date=("2025-10-01", "2026-10-01")[n // len(questions)], minute=n)
        for n in range(due_right_extra)
    ])

    return sid, questions


@pytest.fixture(scope="module")
def boss_server():
    with IsolatedServer() as srv:
        DATABASES[srv.url] = Path(srv.tmp_dir) / "moodlearn.db"
        setup = _api(
            f"{srv.url}/api/auth/setup",
            method="POST",
            body={"username": "user-0", "password": "SuperSecret12345!", "device_name": "BossE2E"},
        )
        token = setup["token"]
        _api(f"{srv.url}/api/mood", method="POST", token=token, body={"mood": "normal"})
        yield srv.url, token


@pytest.fixture(autouse=True)
def _own_primary_device(boss_server):
    """Every test is a fresh browser: let it be the main device (C20), otherwise it may not work offline."""
    with sqlite3.connect(DATABASES[boss_server[0]]) as conn:
        conn.execute("UPDATE user_settings SET primary_device_id = NULL")


def _open_path_for(page, url: str, token: str, subject_id: int) -> None:
    page.goto(f"{url}/api/health")
    page.evaluate(
        """([t, sid]) => {
            localStorage.setItem('auth_token', t);
            localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' }));
            localStorage.setItem('today_mood', 'normal');
            localStorage.setItem('active_subject_id', String(sid));
        }""",
        [token, subject_id],
    )
    with settle(page):
        page.goto(url, wait_until="load")
    page.evaluate(
        """async (sid) => {
            if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }
            state.activeSubjectId = sid;
            await switchTab('path');
        }""",
        subject_id,
    )
    expect(page.locator("#page-path")).to_be_visible()


def _current_question_obj(page, q_by_text: dict[str, dict]) -> dict:
    txt = page.locator("#bossQuestionText").inner_text().strip()
    return q_by_text[txt]


def test_entry_status_lines_and_offline_without_battle(boss_server):
    url, token = boss_server
    sid_new, _ = _seed_subject(url, token, "Môn Mới", days=0, question_target=10)
    _sid_few, qs_few = _seed_subject(url, token, "Môn Ít Câu", days=0, question_target=5)
    base = date(2025, 4, 1)
    _push_answers(
        url,
        token,
        [
            _answer_event(qs_few[k % len(qs_few)], correct=True, local_date=(base + timedelta(days=d)).isoformat(), minute=k)
            for d in range(15)
            for k in range(5)
        ],
    )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid_new)
            expect(page.locator("#railBossBtn")).not_to_have_class(re.compile(r"\bready\b"))
            expect(page.locator("#railBossBtn")).to_have_attribute("aria-label", re.compile("ngày học tới boss phụ"))

            page.locator(".subj-pill", has_text="Môn Ít Câu").click()
            expect(page.locator("#railBossBtn")).not_to_have_class(re.compile(r"\bready\b"))
            expect(page.locator("#railBossBtn")).to_have_attribute("aria-label", re.compile("Chưa đủ 8 câu hỏi đã làm"))

            ctx.set_offline(True)
            page.evaluate("sid => FocusDeskBossUI.openForSubject(sid)", sid_new)
            expect(page.locator("#bossModal")).to_be_visible(timeout=4000)
            expect(page.locator("#bossModal")).to_contain_text("ngoại tuyến")
            page.locator("#bossLeaveBtn").click()
            expect(page.locator("#bossModal")).to_be_hidden()
        finally:
            ctx.close()
            browser.close()


def test_minor_boss_setup_hold_resume_offline_overkill_and_win(boss_server):
    url, token = boss_server
    sid, _ = _seed_subject(url, token, "Boss Phụ Win", days=15, question_target=16, due_right_extra=26)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid)
            btn = page.locator("#railBossBtn")
            expect(btn).to_be_visible()
            expect(btn).to_contain_text("Kẻ Lãng Quên")

            btn.click()
            dialog = page.locator("#bossModal")
            expect(dialog).to_be_visible()
            assert dialog.get_attribute("role") == "dialog"
            assert dialog.get_attribute("aria-modal") == "true"
            expect(dialog).to_contain_text("Kẻ Lãng Quên")
            expect(dialog).to_contain_text("12")
            expect(dialog).to_contain_text("5")

            # Choose double card and start battle
            page.locator("[data-pick-add='double']").click()
            page.locator("#bossEnterBtn").click()
            expect(page.locator("#bossHand .boss-card").first).to_be_visible(timeout=5000)

            battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
            q_by_text = {q["question"].strip(): q for q in battle["questions"] + battle["spares"]}

            # Touch hold 280ms lifts card without answering
            first_card = page.locator("#bossHand .boss-card").first
            first_card.dispatch_event("pointerdown", {"pointerType": "touch"})
            page.wait_for_timeout(310)
            expect(first_card).to_have_class(re.compile(r"\bup\b"))
            first_card.dispatch_event("pointerup", {"pointerType": "touch"})
            first_card.dispatch_event("click")  # the click a browser sends after the finger is lifted
            expect(page.locator("#bossInfo")).to_contain_text("Câu 1/12")

            # Answer 3 right in a row (with double on 3rd -> -40) and double-tap protection
            for step in range(3):
                if step == 2:
                    page.locator("#bossTool-double").click()
                q = _current_question_obj(page, q_by_text)
                page.evaluate(
                    "(idx) => { const b = document.querySelector(`#bossHand .boss-card[data-idx='${idx}']`); b.click(); b.click(); }",
                    q["correct_index"],
                )
                page.wait_for_timeout(250)

            expect(page.locator("#bossHpn")).to_have_text("20/80")

            # Leave and resume offline on primary device after reload
            page.locator("#bossLeaveBtn").click()
            expect(dialog).to_be_hidden()
            page.reload(wait_until="networkidle")
            _open_path_for(page, url, token, sid)
            ctx.set_offline(True)
            page.locator("#railBossBtn").click()
            expect(dialog).to_be_visible()
            expect(page.locator("#bossInfo")).to_contain_text("Câu 4/12")

            # Answer remaining questions right -> overkill message after boss drops, then win
            saw_down_msg = False
            for _ in range(9):
                q = _current_question_obj(page, q_by_text)
                page.locator(f"#bossHand .boss-card[data-idx='{q['correct_index']}']").click()
                page.wait_for_timeout(250)
                if "Boss đã gục" in page.locator("#bossInfo").inner_text():
                    saw_down_msg = True
            assert saw_down_msg
            expect(page.locator("#bossEnd")).to_be_visible(timeout=3000)
            expect(page.locator("#bossEnd")).to_contain_text("Hạ được Kẻ Lãng Quên")
            expect(page.locator("#bossEnd")).to_contain_text("4 sao")
            expect(page.locator("#bossEnd")).to_contain_text("EXP")
            ctx.set_offline(False)
            page.locator("#bossEndLeaveBtn").click()
            expect(dialog).to_be_hidden()
        finally:
            ctx.close()
            browser.close()


def test_main_boss_debuffs_timer_cutscene_practice_and_rematch(boss_server):
    url, token = boss_server
    sid, _ = _seed_subject(url, token, "Boss Chính", days=15, question_target=24, due_right_extra=26)
    # Win minor boss 1 via API, then add 15 more days for main boss 2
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

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid)
            page.locator("#railBossBtn").click()
            expect(page.locator("#bossModal")).to_contain_text("Giám Khảo Đồng Hồ")
            page.locator("#bossEnterBtn").click()
            expect(page.locator("#bossHand .boss-card").first).to_be_visible(timeout=5000)
            expect(page.locator("#bossActor .boss-major-svg")).to_be_visible()

            battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
            q_by_text = {q["question"].strip(): q for q in battle["questions"] + battle["spares"]}

            # Lose all 8 hearts -> cut-scene plays, Esc skips, then Làm nốt đề opens practice arena
            for turn in range(8):
                q = _current_question_obj(page, q_by_text)
                wrong_idx = (q["correct_index"] + 1) % len(q["options"])
                page.locator(f"#bossHand .boss-card[data-idx='{wrong_idx}']").click()
                if turn < 7:
                    page.wait_for_timeout(3050)
                    expect(page.locator("#bossDebuffs [data-id='hard']")).to_be_visible()
                    expect(page.locator("#bossDebuffs [data-id='time']")).to_be_visible()
                    expect(page.locator("#bossTimeBar")).to_be_visible()
                else:
                    expect(page.locator("#bossFin")).to_be_visible(timeout=4500)
                    page.keyboard.press("Escape")

            expect(page.locator("#bossEnd")).to_be_visible(timeout=2000)
            expect(page.locator("#bossEnd")).to_contain_text("Ký ức của bạn đã bị lấy đi")
            expect(page.locator("#bossEnd")).to_contain_text("đấu lại")
            page.locator("#bossFinishRestBtn").click()
            expect(page.locator("#bossModal")).to_be_hidden()
            expect(page.locator("#studyModal")).to_be_visible()
            page.locator("#studyModal button[aria-label='Đóng bài tập']").click()

            # Now REMATCH_LATER text appears on path page
            _open_path_for(page, url, token, sid)
            expect(page.locator("#railBossBtn")).to_have_attribute("aria-label", re.compile("Cần thêm 1 ngày học sau trận thua"))
        finally:
            ctx.close()
            browser.close()


def test_tools_hint_swap_save_fail_second_device_viewports_and_signout(boss_server):
    url, token = boss_server
    sid, _ = _seed_subject(url, token, "Boss Tools", days=15, question_target=20, due_right_extra=26)
    # Also make main boss / 2 cards or test minor boss with 1 card + viewports
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for width, height in ((390, 844), (390, 667), (1280, 800), (1920, 1080)):
            ctx = browser.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce")
            try:
                page = ctx.new_page()
                _open_path_for(page, url, token, sid)
                page.locator("#railBossBtn").click()
                expect(page.locator("#bossEnterBtn, #bossHand .boss-card").first).to_be_visible(timeout=5000)
                if page.locator("#bossEnterBtn").is_visible():
                    page.locator("[data-pick-add='hint']").click()
                    page.locator("#bossEnterBtn").click()
                expect(page.locator("#bossHand .boss-card").first).to_be_visible(timeout=5000)

                metrics = page.evaluate("""() => {
                    const modal = document.getElementById('bossModal');
                    const overflow = modal.scrollWidth > window.innerWidth;
                    const leaveRect = document.getElementById('bossLeaveBtn').getBoundingClientRect();
                    return { overflow, leaveOk: leaveRect.width >= 44 && leaveRect.height >= 44 };
                }""")
                assert not metrics["overflow"], f"Overflow at {width}x{height}"
                assert metrics["leaveOk"], f"Leave button too small at {width}x{height}"

                if width == 390 and height == 844:
                    # Use hint -> 2 wrong cards become gone and tool disabled
                    hint_btn = page.locator("#bossTool-hint")
                    if hint_btn.is_enabled():
                        hint_btn.click()
                        expect(page.locator("#bossHand .boss-card.is-gone")).to_have_count(2)
                        expect(hint_btn).to_be_disabled()

                    # Simulate second device offline -> refused without losing question
                    page.evaluate("""() => {
                        FocusDeskDeviceRole.mayWorkOffline = () => false;
                        FocusDeskDeviceRole.checkHealthBeforeAnswer = async () => ({
                            allowed: false,
                            reason: 'Thiết bị thứ hai chỉ làm bài khi có mạng.'
                        });
                    }""")
                    page.locator("#bossHand .boss-card:not(.is-gone)").first.click()
                    expect(page.locator("#bossSaveAlert")).to_contain_text("Thiết bị thứ hai")
                    expect(page.locator("#bossInfo")).to_contain_text("Câu 1/12")

                    # Sign out closes and empties the battle
                    page.evaluate("() => resetInMemoryUserState({ clearAuth: true })")
                    expect(page.locator("#bossModal")).to_be_hidden()
            finally:
                ctx.close()
        browser.close()


def test_stage_never_scrolls_and_answers_of_deleted_questions_are_dropped(boss_server):
    url, token = boss_server
    sid, _ = _seed_subject(url, token, "Boss Cuộn", days=15)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid)
            page.locator("#railBossBtn").click()
            page.locator("#bossEnterBtn").click()
            cards = page.locator("#bossHand .boss-card")
            expect(cards.first).to_be_visible(timeout=5000)

            for n in range(cards.count()):  # The cards reach below the edge of the screen.
                cards.nth(n).focus()
            moved = page.evaluate("() => [...document.querySelectorAll('#bossModal, #bossModal *')].filter((e) => e.scrollTop && !e.closest('.boss-hand')).length")
            assert moved == 0, "the whole scene moved up"

            # Big cards in layers; the text of a covered card keeps clear of the next one.
            page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")  # styles are in force
            boxes = page.evaluate("""() => [...document.querySelectorAll('#bossHand .boss-card')].map((c) => {
                const t = c.querySelector('.boss-card-text'), left = c.offsetLeft;
                return { left, right: left + c.offsetWidth, text: left + t.offsetLeft + t.offsetWidth - parseFloat(getComputedStyle(t).paddingRight) };
            })""")
            for a, b in pairwise(boxes):
                assert b["left"] < a["right"], boxes
                assert a["text"] <= b["left"], boxes

            battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
            with sqlite3.connect(DATABASES[url]) as conn:
                conn.execute("DELETE FROM questions WHERE id = ?", (battle["questions"][1]["id"],))
            left = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
            turns = page.evaluate(
                """async ([battle, gone]) => {
                    const answer = (turn, id) => ({ turn, question_id: id, correct: true, cards: [] });
                    await FocusDeckDB.setMeta(`battle:user-0:${battle.id}`, [answer(1, battle.questions[0].id), answer(2, gone)]);
                    return (await StudySession.readBattleAnswers(FocusDeckDB, battle)).map((a) => a.turn);
                }""",
                [left, battle["questions"][1]["id"]],
            )
            assert (left["total"], turns) == (11, [1])

            page.locator("#bossLeaveBtn").click()
            page.locator("#railBossBtn").click()
            expect(page.locator("#bossModal")).to_be_visible()
        finally:
            ctx.close()
            browser.close()


def test_escape_closes_the_screens_around_the_battle_but_not_the_battle(boss_server):
    url, token = boss_server
    sid, _ = _seed_subject(url, token, "Boss Esc", days=15)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid)
            page.locator("#railBossBtn").click()
            expect(page.locator("#bossEnterBtn")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.locator("#bossModal")).to_be_hidden()
            page.locator("#railBossBtn").click()
            page.locator("#bossEnterBtn").click()
            expect(page.locator("#bossHand .boss-card").first).to_be_visible(timeout=5000)
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            expect(page.locator("#bossModal")).to_be_visible()
        finally:
            ctx.close()
            browser.close()


@pytest.mark.parametrize("width", [1280, 390])
def test_the_cut_scene_figure_stands_in_the_middle(boss_server, width):
    url, _token = boss_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": 844})
        try:
            page.goto(url, wait_until="load")
            middle = page.evaluate("""async () => {
                const modal = document.getElementById('bossModal');
                modal.innerHTML = FocusDeskBossScene.buildBattleShellHtml('minor', 'Kẻ Lãng Quên');
                modal.classList.remove('hidden');
                const stop = FocusDeskBossScene.startFinisher('minor', () => {});
                document.querySelector('#bossFinWind').getAnimations().forEach((a) => { a.pause(); a.currentTime = 1500; });
                const box = document.querySelector('#bossFinWind').getBoundingClientRect();
                stop();
                return box.left + box.width / 2;
            }""")
            assert abs(middle - width / 2) < 3
        finally:
            browser.close()


def test_battle_is_usable_without_seeing_it_and_stops_the_page_behind(boss_server):
    url, token = boss_server
    sid, _ = _seed_subject(url, token, "Boss Nghe", days=15)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = ctx.new_page()
            _open_path_for(page, url, token, sid)
            rail_moves = "() => document.getAnimations().filter((a) => a.playState === 'running' && a.effect.target.closest('#page-path') && a.effect.getTiming().iterations === Infinity).length"
            page.locator("#railBossBtn").click()
            page.locator("#bossEnterBtn").click()
            expect(page.locator("#bossHand .boss-card").first).to_be_visible(timeout=5000)
            assert page.evaluate(rail_moves) == 0
            assert page.evaluate("() => document.activeElement.id") == "bossQuestion"  # the question is read out, no card is lifted

            battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
            q = _current_question_obj(page, {q["question"].strip(): q for q in battle["questions"]})
            page.locator(f"#bossHand .boss-card[data-idx='{(q['correct_index'] + 1) % 4}']").click()
            expect(page.locator("#bossResult")).to_have_text(f"Sai. Đáp án đúng: {q['options'][q['correct_index']]}. Còn 4 tim, boss còn 80 máu.")
            expect(page.get_by_role("img", name="Còn 4 trên 5 tim")).to_be_visible()
            expect(page.locator("#bossInfo")).to_contain_text("Câu 2/12", timeout=4000)
            page.wait_for_function("() => document.activeElement.id === 'bossQuestion'")
        finally:
            ctx.close()
            browser.close()


def _fight_on(page, battle: dict, *, right: bool = True, turns: int = 99) -> int:
    """Answer until the battle ends or `turns` are over; how many answers that took."""
    by_text = {q["question"].strip(): q for q in battle["questions"] + battle["spares"]}
    for turn in range(turns):
        info = page.locator("#bossInfo").inner_text()
        q = _current_question_obj(page, by_text)
        idx = q["correct_index"] if right else (q["correct_index"] + 1) % 4
        page.locator(f"#bossHand .boss-card[data-idx='{idx}']").click()
        page.wait_for_function(
            "(was) => !document.querySelector('#bossEnd').classList.contains('hidden') || (document.querySelector('#bossInfo').innerText !== was"
            " && document.querySelector('#bossHand .boss-card:not([disabled])'))", arg=info, timeout=5000)
        if page.locator("#bossEnd").is_visible():
            return turn + 1
    return turns


def _answers_on_server(url: str, token: str, sid: int, count: int) -> list[dict]:
    """The answers of the battle, once the app has sent `count` of them (it sends after leaving, in the background)."""
    deadline = time.monotonic() + 10
    while True:
        answers = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]["answers"]
        if len(answers) >= count or time.monotonic() > deadline:
            assert len(answers) == count
            return answers
        time.sleep(0.1)


def _report(url: str, token: str, question_id: int) -> None:
    _api(f"{url}/api/questions/{question_id}/report", method="POST", token=token, body={"reason": "wrong"})


def _start_battle(page, *cards: str) -> None:
    page.locator("#railBossBtn").click()
    for card in cards:
        page.locator(f"[data-pick-add='{card}']").click()
    page.locator("#bossEnterBtn").click()
    expect(page.locator("#bossHand .boss-card").first).to_be_visible(timeout=5000)


@pytest.fixture()
def boss_page():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
        try:
            yield ctx.new_page()
        finally:
            ctx.close()
            browser.close()


def test_reporting_an_answered_question_takes_no_other_question_away(boss_server, boss_page):
    url, token = boss_server
    page = boss_page
    sid, _ = _seed_subject(url, token, "Boss Báo lỗi", days=15, question_target=20, due_right_extra=26)
    _open_path_for(page, url, token, sid)
    _start_battle(page, "swap")
    battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
    page.locator("#bossTool-swap").click()
    assert _fight_on(page, battle, turns=2) == 2
    page.locator("#bossLeaveBtn").click()
    answered = _answers_on_server(url, token, sid, 2)
    for question_id in (answered[0]["question_id"], answered[1]["question_id"], answered[0]["swapped"]):
        _report(url, token, question_id)  # the spare one, an ordinary one and the one that was swapped away
    page.locator("#railBossBtn").click()
    expect(page.locator("#bossInfo")).to_contain_text("Câu 3/12")
    assert _fight_on(page, battle) == 10
    expect(page.locator("#bossEnd")).to_contain_text("4 sao")
    page.locator("#bossEndLeaveBtn").click()
    expect(page.locator("#railTag")).to_have_text("Chương 2 · ngày 16–30")
    state = _api(f"{url}/api/boss?subject_id={sid}", token=token)
    assert (state["battle"], state["passed"][0]["result"]) == (None, "won")


def test_a_battle_decided_while_it_was_closed_is_written_when_it_is_opened(boss_server, boss_page):
    url, token = boss_server
    page = boss_page
    sid, _ = _seed_subject(url, token, "Boss Chốt", days=15)
    _open_path_for(page, url, token, sid)
    _start_battle(page)
    battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
    assert _fight_on(page, battle, turns=11) == 11
    page.locator("#bossLeaveBtn").click()
    _answers_on_server(url, token, sid, 11)
    _report(url, token, battle["questions"][11]["id"])
    page.locator("#railBossBtn").click()
    expect(page.locator("#bossEnd")).to_contain_text("+100 EXP")
    state = _api(f"{url}/api/boss?subject_id={sid}", token=token)
    assert (state["battle"], state["passed"]) == (None, [{"number": 1, "kind": "minor", "stars": 4, "result": "won"}])
    page.locator("#bossEndLeaveBtn").click()
    expect(page.locator("#railTag")).to_have_text("Chương 2 · ngày 16–30")


def test_keys_answer_only_without_a_modifier_and_not_while_held(boss_server, boss_page):
    url, token = boss_server
    page = boss_page
    sid, _ = _seed_subject(url, token, "Boss Phím", days=15)
    _open_path_for(page, url, token, sid)
    _start_battle(page)
    for combo in ("Control+c", "Meta+c", "Alt+c"):
        page.keyboard.press(combo)
    page.evaluate("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'c', repeat: true, bubbles: true }))")
    page.wait_for_timeout(400)
    expect(page.locator("#bossInfo")).to_contain_text("Câu 1/12")
    page.keyboard.press("c")
    expect(page.locator("#bossInfo")).to_contain_text("Câu 2/12")


def test_the_clock_goes_on_after_a_save_that_failed(boss_server, boss_page):
    url, token = boss_server
    page = boss_page
    sid, _ = _seed_subject(url, token, "Boss Giờ", days=15)
    _open_path_for(page, url, token, sid)
    page.route("**/api/boss?*", lambda route: _with_clock(route, seconds=30))
    _start_battle(page)
    battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
    assert _fight_on(page, battle, right=False, turns=1) == 1
    bar = "() => new DOMMatrix(getComputedStyle(document.querySelector('#bossTimeBar')).transform).a"
    page.evaluate("""() => { const open = FocusDeckDB.open.bind(FocusDeckDB); window.__broken = true;
        FocusDeckDB.open = async () => { if (window.__broken) throw new Error('Đĩa đầy'); return open(); }; }""")
    page.wait_for_timeout(500)
    page.locator("#bossHand .boss-card").first.click()
    expect(page.locator("#bossSaveAlert")).to_contain_text("Đĩa đầy")
    before = page.evaluate(bar)
    page.wait_for_timeout(600)
    assert 0 < page.evaluate(bar) < before < 1
    page.evaluate("window.__broken = false")
    assert _fight_on(page, battle, turns=1) == 1
    expect(page.locator("#bossInfo")).to_contain_text("Câu 3/12")


def test_time_up_with_a_broken_save_gives_the_question_back_with_its_time(boss_server, boss_page):
    url, token = boss_server
    page = boss_page
    sid, _ = _seed_subject(url, token, "Boss Hết giờ", days=15)
    _open_path_for(page, url, token, sid)
    page.route("**/api/boss?*", lambda route: _with_clock(route, seconds=2))
    _start_battle(page)
    battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
    assert _fight_on(page, battle, right=False, turns=1) == 1
    page.evaluate("""() => { const open = FocusDeckDB.open.bind(FocusDeckDB); window.__broken = true;
        FocusDeckDB.open = async () => { if (window.__broken) throw new Error('Đĩa đầy'); return open(); }; }""")
    expect(page.locator("#bossSaveAlert")).to_contain_text("Đĩa đầy", timeout=4000)
    page.evaluate("window.__broken = false")
    expect(page.locator("#bossInfo")).to_contain_text("Câu 3/12", timeout=5000)  # time is up a second time, now it is stored
    page.locator("#bossLeaveBtn").click()
    page.wait_for_timeout(400)
    answers = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]["answers"]
    assert [a["correct"] for a in answers][:2] == [False, False]


def _with_clock(route, *, seconds: int) -> None:
    """The clock of a main boss on a minor one: the rules come with the battle."""
    response = route.fetch()
    data = response.json()
    data["rules"]["minor"]["wrong_seconds"] = seconds
    route.fulfill(response=response, json=data)


def test_sign_out_during_a_save_leaves_nothing_of_the_battle(boss_server, boss_page):
    url, token = boss_server
    page = boss_page
    sid, _ = _seed_subject(url, token, "Boss Đăng xuất", days=15)
    _open_path_for(page, url, token, sid)
    _start_battle(page)
    page.evaluate("""() => { const open = FocusDeckDB.open.bind(FocusDeckDB); const gate = new Promise((r) => { window.__save = r; });
        FocusDeckDB.open = async () => { await gate; return open(); }; }""")
    page.locator("#bossHand .boss-card").first.click()
    page.wait_for_timeout(100)
    page.evaluate("() => { resetInMemoryUserState({ clearAuth: true }); window.__save(); }")
    page.wait_for_timeout(600)
    expect(page.locator("#bossModal")).to_be_hidden()
    assert page.evaluate("document.querySelector('#bossModal').innerHTML") == ""
    assert page.evaluate("document.body.classList.contains('boss-open')") is False


def test_a_battle_opened_again_at_once_waits_for_the_answer_still_being_saved(boss_server, boss_page):
    url, token = boss_server
    page = boss_page
    sid, _ = _seed_subject(url, token, "Boss Vội", days=15)
    _open_path_for(page, url, token, sid)
    _start_battle(page)
    page.evaluate("""() => { const open = FocusDeckDB.open.bind(FocusDeckDB); let first = true;
        FocusDeckDB.open = async () => { if (first) { first = false; await new Promise((r) => setTimeout(r, 1200)); } return open(); }; }""")
    page.locator("#bossHand .boss-card").first.click()
    page.locator("#bossLeaveBtn").click()
    page.locator("#railBossBtn").click()
    expect(page.locator("#bossInfo")).to_contain_text("Câu 2/12")


def test_a_hint_for_the_question_swapped_away_comes_back(boss_server, boss_page):
    url, token = boss_server
    page = boss_page
    sid, _ = _seed_subject(url, token, "Boss Gợi ý rồi đổi", days=15, question_target=20, due_right_extra=26)
    battle = _api(f"{url}/api/boss/battles", method="POST", token=token, body={"subject_id": sid, "cards": ["swap"]})
    with sqlite3.connect(DATABASES[url]) as conn:  # two cards, as a main boss gives them
        conn.execute("UPDATE boss_battles SET cards = '[\"hint\", \"swap\"]' WHERE id = ?", (battle["id"],))
    due = "SELECT next_review_date, repetitions FROM questions WHERE id = ?"
    spare = battle["spares"][0]["id"]
    with sqlite3.connect(DATABASES[url]) as conn:
        before = conn.execute(due, (spare,)).fetchone()
    _open_path_for(page, url, token, sid)
    page.locator("#railBossBtn").click()
    page.locator("#bossTool-hint").click()
    expect(page.locator("#bossHand .boss-card.is-gone")).to_have_count(2)
    page.locator("#bossTool-swap").click()
    expect(page.locator("#bossQuestionText")).to_have_text(battle["spares"][0]["question"])
    expect(page.locator("#bossHand .boss-card.is-gone")).to_have_count(0)
    expect(page.locator("#bossTool-hint")).to_be_enabled()
    assert _fight_on(page, battle, turns=1) == 1
    page.locator("#bossTool-hint").click()
    assert _fight_on(page, battle, turns=1) == 1
    assert [a["cards"] for a in _answers_on_server(url, token, sid, 2)] == [["swap"], ["hint"]]
    with sqlite3.connect(DATABASES[url]) as conn:
        assert conn.execute(due, (spare,)).fetchone() != before  # answered without help: its review moves


def test_a_battle_goes_on_after_the_answered_spare_was_deleted(boss_server, boss_page):
    url, token = boss_server
    page = boss_page
    sid, _ = _seed_subject(url, token, "Boss Câu dự bị bị xoá", days=15, question_target=20, due_right_extra=26)
    _open_path_for(page, url, token, sid)
    _start_battle(page, "swap")
    battle = _api(f"{url}/api/boss?subject_id={sid}", token=token)["battle"]
    page.context.set_offline(True)
    page.locator("#bossTool-swap").click()
    assert _fight_on(page, battle) == 12
    page.locator("#bossEndLeaveBtn").click()
    with sqlite3.connect(DATABASES[url]) as conn:
        conn.execute("DELETE FROM questions WHERE id = ?", (battle["spares"][0]["id"],))
    page.context.set_offline(False)
    page.evaluate("async () => { await flushPendingSyncBeforeRefresh(); await loadPathPage(); }")
    _answers_on_server(url, token, sid, 11)
    page.locator("#railBossBtn").click()
    expect(page.locator("#bossQuestionText")).to_have_text(battle["questions"][0]["question"])  # its place taker is gone
    assert _fight_on(page, battle) == 1
    expect(page.locator("#bossEnd")).to_contain_text("4 sao")
    page.locator("#bossEndLeaveBtn").click()
    expect(page.locator("#railBossBtn")).not_to_have_class(re.compile(r"\bready\b"))
    assert _api(f"{url}/api/boss?subject_id={sid}", token=token)["passed"][0]["result"] == "won"


def test_nothing_of_the_battle_listens_after_it_is_left(boss_server, boss_page):
    url, token = boss_server
    page = boss_page
    sid, _ = _seed_subject(url, token, "Boss Rời trận", days=15, question_target=20)
    page.add_init_script("""
        window.heard = new Map();
        for (const on of [document, window]) for (const [name, step] of [['addEventListener', 1], ['removeEventListener', -1]]) {
            const plain = on[name].bind(on);
            on[name] = (type, fn, ...more) => {
                if (['keydown', 'resize', 'visibilitychange'].includes(type)) heard.set(fn, step > 0 ? type : null);
                return plain(type, fn, ...more);
            };
        }""")
    _open_path_for(page, url, token, sid)
    listening = "() => [...heard.values()].filter(Boolean).sort()"
    before = page.evaluate(listening)
    _start_battle(page)
    assert len(page.evaluate(listening)) == len(before) + 3
    page.locator("#bossLeaveBtn").click()
    assert page.evaluate(listening) == before
    page.locator("#railBossBtn").click()  # and it hears the keys again
    expect(page.locator("#bossHand .boss-card").first).to_be_visible()
    page.keyboard.press("a")
    expect(page.locator("#bossHand .boss-card").first).to_be_disabled()
