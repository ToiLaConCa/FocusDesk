"""E2E tests for ROADMAP U.1: flashcard tap-to-flip and left/right swipe gestures."""

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer

ROOT_DIR = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT_DIR / "frontend"
SW_PATH = FRONTEND_DIR / "sw.js"
STYLE_PATH = FRONTEND_DIR / "css" / "style.css"
FLASHCARD_JS_PATH = FRONTEND_DIR / "js" / "flashcard.js"

SAMPLE_DOC_CONTENT = (
    "# Sinh học tế bào\n\n"
    "Tế bào nhân thực có nhân hoàn chỉnh được bao bọc bởi màng nhân kép.\n"
    "Ti thể là bào quan tạo năng lượng ATP thông qua quá trình hô hấp tế bào.\n"
    "Lục lạp ở tế bào thực vật thực hiện quang hợp chuyển hóa quang năng thành hóa năng.\n"
    "Ribosome là nơi tổng hợp protein từ mRNA theo mã di truyền bộ ba.\n"
    "Mạng lưới nội chất hạt có gắn ribosome giúp tổng hợp và vận chuyển protein.\n"
    "Bộ máy Golgi tiếp nhận, biến đổi và đóng gói protein trước khi xuất bào.\n"
    "Lysosome chứa các enzyme thủy phân giúp phân giải các bào quan già và chất thải.\n"
    "Màng sinh chất có cấu trúc khảm lỏng gồm lớp kép phospholipid và protein.\n"
    "ADN trong nhân chứa thông tin di truyền quy định cấu trúc các loại protein.\n"
    "Quá trình nguyên phân giúp tạo ra hai tế bào con có bộ nhiễm sắc thể giống hệt tế bào mẹ.\n"
)


def _api_request(url: str, token: str | None = None, method: str = "GET", body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _seed_user_and_flashcards(server_url: str, tmp_dir: str) -> tuple[str, int]:
    setup = _api_request(
        f"{server_url}/api/auth/setup",
        method="POST",
        body={
            "username": "user-0",
            "password": "SuperSecret12345!",
            "device_name": "SwipePhone",
        },
    )
    token = setup["token"]
    subj = _api_request(
        f"{server_url}/api/subjects",
        token=token,
        method="POST",
        body={"name": "Sinh học tế bào", "description": "Swipe test", "icon": "🧬", "color": "#2F6B46"},
    )
    subj_id = subj["id"]

    # Upload document synchronously via /api/subjects/{subj_id}/documents
    doc_bytes = SAMPLE_DOC_CONTENT.encode("utf-8")
    boundary = "----MoodLearnSwipeBoundary"
    payload = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="bio.txt"\r\n'
        f"Content-Type: text/plain\r\n\r\n"
    ).encode() + doc_bytes + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{server_url}/api/subjects/{subj_id}/documents",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        json.loads(resp.read().decode("utf-8"))

    # Start Day 0 session so questions are generated
    _api_request(
        f"{server_url}/api/subjects/{subj_id}/sessions/start",
        token=token,
        method="POST",
        body={"mood": "normal"},
    )
    return token, subj_id


def _touch_drag(
    cdp,
    start_x: float,
    start_y: float,
    end_x: float,
    end_y: float,
    steps: int = 8,
    release: bool = True,
    touch_id: int = 1,
):
    """Dispatch real touchStart / touchMove / touchEnd via CDP."""
    cdp.send(
        "Input.dispatchTouchEvent",
        {"type": "touchStart", "touchPoints": [{"x": start_x, "y": start_y, "id": touch_id}]},
    )
    time.sleep(0.02)
    for i in range(1, steps + 1):
        t = i / steps
        x = start_x + (end_x - start_x) * t
        y = start_y + (end_y - start_y) * t
        cdp.send(
            "Input.dispatchTouchEvent",
            {"type": "touchMove", "touchPoints": [{"x": x, "y": y, "id": touch_id}]},
        )
        time.sleep(0.02)
    if release:
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


def test_flashcard_module_and_sw_assets():
    assert FLASHCARD_JS_PATH.is_file(), "frontend/js/flashcard.js must exist"
    sw_src = SW_PATH.read_text(encoding="utf-8")
    assert '"/js/flashcard.js"' in sw_src, "sw.js ASSETS must include /js/flashcard.js"
    m = re.search(r'const\s+CACHE_NAME\s*=\s*["\']focusdeck-v(\d+)["\']\s*;', sw_src)
    assert m and int(m.group(1)) >= 7, f"sw.js CACHE_NAME must be bumped >= focusdeck-v7, got: {m and m.group(0)}"

    css_src = STYLE_PATH.read_text(encoding="utf-8")
    assert "@media (prefers-reduced-motion: reduce)" in css_src
    assert ".flashcard-swipe-wrap" in css_src


def test_flashcard_swipe_gestures_390px_and_offline_sync():
    with IsolatedServer() as srv:
        token, subj_id = _seed_user_and_flashcards(srv.url, srv.tmp_dir)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 390, "height": 844},
                has_touch=True,
                is_mobile=True,
            )
            page = context.new_page()
            cdp = context.new_cdp_session(page)

            page_errors = []
            console_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on("console", lambda msg: msg.type == "error" and console_errors.append(msg.text))

            try:
                page.goto(f"{srv.url}/api/health")
                page.evaluate(
                    """([t]) => {
                        localStorage.setItem('auth_token', t);
                        localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' }));
                        localStorage.setItem('today_mood', 'normal');
                    }""",
                    [token],
                )
                page.goto(srv.url, wait_until="networkidle")
                page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
                # Wait for initial sync & service worker ready so offline test works
                page.evaluate("async () => { if (navigator.serviceWorker) await navigator.serviceWorker.ready; }")
                page.wait_for_function(
                    "() => window.FocusDeskFlashcard && typeof window.FocusDeskFlashcard.attach === 'function'"
                )

                # Start free flashcard session (all cards from subject)
                page.evaluate(f"() => startFreeFlashcards({subj_id})")
                expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
                fan_first = page.locator(".fc-fan-card").first
                expect(fan_first).to_be_visible()
                fan_first.focus()
                fan_first.press("Enter")
                expect(page.locator("#flashcardEl")).to_be_visible()
                # Wait for modal entrance animation (0.22s) so baseline coordinates are settled
                page.wait_for_function(
                    "() => document.querySelector('#studyModal .modal-card').getAnimations().every(a => a.playState === 'finished')"
                )

                counter_text = page.locator("#arenaCounter").inner_text().strip()
                m = re.match(r"^0/(\d+) đã nhớ$", counter_text)
                assert m and int(m.group(1)) >= 4, f"Need >= 4 flashcards, got: {counter_text}"
                total_cards = int(m.group(1))

                # 1. Tap flips card (front -> back -> front)
                card = page.locator("#flashcardEl")
                box = card.bounding_box()
                assert box is not None
                cx = box["x"] + box["width"] / 2
                cy = box["y"] + box["height"] / 2

                page.touchscreen.tap(cx, cy)
                expect(card).to_have_class(re.compile(r"\bflipped\b"))
                assert card.get_attribute("aria-pressed") == "true"

                page.touchscreen.tap(cx, cy)
                expect(card).not_to_have_class(re.compile(r"\bflipped\b"))
                assert card.get_attribute("aria-pressed") == "false"

                # 2. Card follows finger during horizontal drag & short drag snaps back without recording
                _touch_drag(cdp, cx, cy, cx + 45, cy, steps=5, release=False)
                mid_box = card.bounding_box()
                assert mid_box is not None
                assert mid_box["x"] > box["x"] + 20, f"Card did not follow finger right: {box['x']} -> {mid_box['x']}"
                # No horizontal document overflow while dragging at 390px
                assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")

                # Release short drag -> snaps back, stays on card 1, does not flip, records nothing
                cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
                page.wait_for_timeout(320)
                snapped_box = card.bounding_box()
                assert snapped_box is not None
                assert abs(snapped_box["x"] - box["x"]) < 4, f"Card did not snap back: {snapped_box['x']} vs {box['x']}"
                expect(page.locator("#arenaCounter")).to_have_text(f"0/{total_cards} đã nhớ")
                expect(card).not_to_have_class(re.compile(r"\bflipped\b"))

                # 3. Vertical scroll still works on non-card area when modal overflows
                modal_card = page.locator("#studyModal .modal-card")
                # Force modal content taller than modal max-height and wait for compositor commit
                is_scrollable = page.evaluate("""async () => {
                    const mc = document.querySelector('#studyModal .modal-card');
                    const spacer = document.createElement('div');
                    spacer.id = 'e2eScrollSpacer';
                    spacer.style.height = '600px';
                    document.getElementById('arenaBody').appendChild(spacer);
                    mc.scrollTop = 0;
                    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                    return mc.scrollHeight > mc.clientHeight;
                }""")
                assert is_scrollable, "Expected modal_card to be vertically scrollable"
                box_scroll = page.locator("#fcMsg").bounding_box()
                assert box_scroll is not None
                _touch_drag(
                    cdp,
                    box_scroll["x"] + box_scroll["width"] / 2,
                    box_scroll["y"] + box_scroll["height"] / 2,
                    box_scroll["x"] + box_scroll["width"] / 2,
                    box_scroll["y"] + box_scroll["height"] / 2 - 140,
                    steps=10,
                    release=True,
                    touch_id=2,
                )
                page.wait_for_function(
                    "() => (document.querySelector('#studyModal .modal-card')?.scrollTop || 0) > 20",
                    timeout=3000,
                )
                scroll_top = modal_card.evaluate("el => el.scrollTop")
                assert scroll_top > 20, f"Vertical touch scroll did not scroll modal: scrollTop={scroll_top}"
                expect(page.locator("#arenaCounter")).to_have_text(f"0/{total_cards} đã nhớ")
                page.evaluate("""async () => {
                    document.getElementById('e2eScrollSpacer')?.remove();
                    document.querySelector('#studyModal .modal-card').scrollTop = 0;
                    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                }""")

                # 4. Swipe RIGHT past threshold -> remembered (quality=4), shows next card (2/N)
                box_r = card.bounding_box()
                _touch_drag(
                    cdp,
                    box_r["x"] + box_r["width"] * 0.25,
                    box_r["y"] + box_r["height"] / 2,
                    box_r["x"] + box_r["width"] * 0.85,
                    box_r["y"] + box_r["height"] / 2,
                    steps=8,
                    release=True,
                )
                expect(page.locator("#arenaCounter")).to_have_text(f"1/{total_cards} đã nhớ", timeout=3000)

                # 5. Swipe LEFT past threshold -> review again (quality=1) and requeues retry, shows next card (3/N)
                card.click()
                page.wait_for_function(
                    "() => document.querySelector('#flashcardEl')?.getAnimations().every(a => a.playState === 'finished')"
                )
                box_l = card.bounding_box()
                _touch_drag(
                    cdp,
                    box_l["x"] + box_l["width"] * 0.75,
                    box_l["y"] + box_l["height"] / 2,
                    box_l["x"] + box_l["width"] * 0.15,
                    box_l["y"] + box_l["height"] / 2,
                    steps=8,
                    release=True,
                )
                expect(page.locator("#arenaCounter")).to_have_text(f"1/{total_cards} đã nhớ · 1 cần đọc lại", timeout=3000)

                # Check immediate grades and the server schedules for both swipes.
                grades = page.evaluate("state.arena.questions.slice(0, 2).map(q => [q.last_result, q.wrong_count])")
                assert grades == [[1, 0], [0, 1]]
                page.evaluate("flushPendingSyncBeforeRefresh()")
                reps = page.evaluate("""async () => Promise.all(state.arena.questions.slice(0, 2)
                    .map(async q => (await FocusDeckDB.get('questions', q.id)).repetitions))""")
                assert reps == [1, 0]

                # 6. Keyboard accessibility: Enter flips, ArrowRight records remembered & advances (4/N)
                card.focus()
                page.keyboard.press("Enter")
                expect(card).to_have_class(re.compile(r"\bflipped\b"))
                page.keyboard.press("ArrowRight")
                expect(page.locator("#arenaCounter")).to_have_text(f"2/{total_cards} đã nhớ · 1 cần đọc lại", timeout=3000)

                assert page_errors == [], f"Uncaught page errors before offline: {page_errors}"
                assert console_errors == [], f"Console errors before offline: {console_errors}"

                # 7. Keyboard swipe + offline swipe go through same answer path
                context.set_offline(True)
                card.click()
                card.press("ArrowRight")
                if total_cards > 4:
                    expect(page.locator("#arenaCounter")).to_have_text(f"3/{total_cards} đã nhớ · 1 cần đọc lại", timeout=3000)
                    # Swipe right while offline AND immediately press ArrowRight -> must only count once
                    card.click()
                    page.wait_for_function(
                        "() => document.querySelector('#flashcardEl')?.getAnimations().every(a => a.playState === 'finished')"
                    )
                    box_off = card.bounding_box()
                    _touch_drag(
                        cdp,
                        box_off["x"] + box_off["width"] * 0.25,
                        box_off["y"] + box_off["height"] / 2,
                        box_off["x"] + box_off["width"] * 0.85,
                        box_off["y"] + box_off["height"] / 2,
                        steps=8,
                        release=True,
                    )
                    card.press("ArrowRight")
                    expect(page.locator("#arenaCounter")).to_have_text(
                        f"4/{total_cards} đã nhớ · 1 cần đọc lại",
                        timeout=3000,
                    )

                # Verify queued answer events in IndexedDB before coming back online (once per offline card)
                queued = page.evaluate("""async () => {
                    if (!window.FocusDeckDB) return [];
                    return await FocusDeckDB.getPendingSyncEvents();
                }""")
                offline_ans = [e for e in queued if e.get("type") == "answer" and e["payload"].get("mode") == "flashcard"]
                assert len(offline_ans) >= (2 if total_cards > 4 else 1)
                for event in offline_ans:
                    assert event["payload"]["quality"] >= 3
                    assert 0 <= event["payload"]["response_ms"] <= 3600000
                offline_qids = [e["payload"]["question_id"] for e in offline_ans]
                assert len(offline_qids) == len(set(offline_qids)), f"Duplicate answer per card: {offline_qids}"

                # Bring back online, flush sync, verify EXP and streak updated on backend
                context.set_offline(False)
                page.evaluate("async () => { await flushPendingSyncBeforeRefresh(); }")
                page.wait_for_timeout(400)

                game_stats = _api_request(f"{srv.url}/api/game", token=token)
                expected_answered = 5 if total_cards > 4 else 4
                expected_correct = expected_answered - 1  # card 2 was swiped left (review again)
                assert game_stats["exp"] == 0, f"Cards are for reading, only a quiz earns EXP (C12): {game_stats}"
                assert game_stats["days"][-1]["count"] == expected_answered, game_stats["days"][-1]
                assert game_stats["streak"] >= 1, f"Expected streak >= 1, got: {game_stats}"

                # Verify each answered question only has 1 answer (no double submission per card)
                progress = _api_request(f"{srv.url}/api/progress", token=token)
                subj_prog = next(s for s in progress["subjects"] if s["id"] == subj_id)
                assert subj_prog["total_attempts"] == expected_answered, (
                    f"Expected exactly {expected_answered} attempts, got: {subj_prog}"
                )
                assert subj_prog["correct_attempts"] == expected_correct, (
                    f"Expected {expected_correct} correct attempts, got: {subj_prog}"
                )

                assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
                assert page_errors == [], f"Uncaught page errors: {page_errors}"
                non_offline_errors = [e for e in console_errors if "ERR_INTERNET_DISCONNECTED" not in e]
                assert non_offline_errors == [], f"Unexpected console errors: {non_offline_errors}"
            finally:
                context.close()
                browser.close()


def test_flashcard_swipe_reduced_motion():
    with IsolatedServer() as srv:
        token, subj_id = _seed_user_and_flashcards(srv.url, srv.tmp_dir)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 390, "height": 844},
                has_touch=True,
                reduced_motion="reduce",
            )
            page = context.new_page()
            cdp = context.new_cdp_session(page)
            try:
                page.goto(f"{srv.url}/api/health")
                page.evaluate(
                    """([t]) => {
                        localStorage.setItem('auth_token', t);
                        localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' }));
                        localStorage.setItem('today_mood', 'normal');
                    }""",
                    [token],
                )
                page.goto(srv.url, wait_until="networkidle")
                page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
                page.evaluate(f"() => startFreeFlashcards({subj_id})")
                fan_first = page.locator(".fc-fan-card").first
                expect(fan_first).to_be_visible(timeout=10000)
                fan_first.focus()
                fan_first.press("Enter")
                expect(page.locator("#flashcardEl")).to_be_visible(timeout=10000)

                dur = page.locator("#flashcardEl").evaluate("el => getComputedStyle(el).transitionDuration")
                assert dur in ("0s", "0.01ms", "1e-05s"), f"Expected reduced-motion transitionDuration, got {dur}"

                page.locator("#flashcardEl").press("Space")
                box = page.locator("#flashcardEl").bounding_box()
                _touch_drag(
                    cdp,
                    box["x"] + box["width"] * 0.25,
                    box["y"] + box["height"] / 2,
                    box["x"] + box["width"] * 0.85,
                    box["y"] + box["height"] / 2,
                    steps=6,
                    release=True,
                )
                expect(page.locator("#arenaCounter")).to_contain_text("1/", timeout=2000)
            finally:
                context.close()
                browser.close()
