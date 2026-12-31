"""E2E tests for ui-review-layout: quiz feedback non-overlap & 3-state weekly streak row."""
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def _get_or_create_auth_token(server_url: str) -> str:
    payload = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "UiReviewDevice",
    }).encode("utf-8")
    for path in ("/api/auth/setup", "/api/auth/login"):
        req = urllib.request.Request(
            f"{server_url}{path}",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return json.loads(resp.read().decode())["token"]
        except (urllib.error.HTTPError, urllib.error.URLError):
            continue
    raise RuntimeError("Could not authenticate user-0 for UI review test")


def _open_authed_page(browser, server_url: str, token: str, width: int, height: int):
    ctx = browser.new_context(viewport={"width": width, "height": height})
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{server_url}/api/health")
    page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{token}');
        localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
        localStorage.setItem('today_mood', 'normal');
    }}""")
    page.goto(server_url, wait_until="networkidle")
    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)
    page.evaluate("""async () => {
        if (window.FocusDeskDeviceRole) {
            await FocusDeskDeviceRole.claimPrimary('SuperSecret12345!');
        }
    }""")
    page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
    return ctx, page, errors


def test_quiz_feedback_scrolls_above_sticky_action_row(live_server):
    token = _get_or_create_auth_token(live_server)
    long_explanation = " ".join(
        [
            "ROLLBACK hủy toàn bộ các thay đổi chưa được xác nhận trong giao dịch hiện tại để đảm bảo tính nguyên tử (Atomicity) của ACID."
        ]
        * 6
    )
    long_source = "acid-transactions-deep-dive-chapter-04-concurrency-recovery.pdf · Trang 128 · Mục 4.3.2"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for width, height in ((1280, 800), (390, 844)):
                ctx, page, errors = _open_authed_page(browser, live_server, token, width, height)
                try:
                    page.evaluate(
                        """async ([expText, srcText]) => {
                            await FocusDeckDB.clear("questions").catch(() => {});
                            await FocusDeckDB.clear("sync_queue").catch(() => {});
                            const q = {
                                id: 9801,
                                subject_id: 88,
                                question: "Trong mô hình giao dịch ACID, lệnh ROLLBACK có tác dụng gì khi gặp sự cố giữa chừng?",
                                options: [
                                    "Hủy toàn bộ thay đổi chưa xác nhận",
                                    "Ghi vĩnh viễn dữ liệu ra đĩa cứng",
                                    "Tạo chỉ mục B-Tree mới cho bảng",
                                    "Xóa toàn bộ bảng dữ liệu liên quan",
                                ],
                                correct_index: 0,
                                explanation: expText,
                                source_excerpt: srcText,
                                flashcard_front: "ROLLBACK",
                                flashcard_back: "Hủy thay đổi chưa xác nhận",
                                repetitions: 0,
                                interval_days: 0,
                                ease_factor: 2.5,
                                next_review_date: "2000-01-01",
                            };
                            state.subjects = [{ id: 88, name: "Cơ sở dữ liệu", icon: "📚" }];
                            state.bootstrap = { ...(state.bootstrap || {}), ask_confidence: true };
                            await FocusDeckDB.setAskConfidence(true).catch(() => {});
                            await FocusDeckDB.saveQuestions([q]);
                            _openSessionArena(
                                88,
                                { id: 601, day_number: 1, total_questions: 3, completed_questions: 0 },
                                [q],
                                "quiz"
                            );
                            renderArenaCard();
                        }""",
                        [long_explanation, long_source],
                    )
                    page.wait_for_selector("#quizOptions .quiz-opt")

                    page.context.set_offline(True)
                    page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
                    page.locator("#quizConfidenceSeg").get_by_role("button", name="Chắc chắn", exact=True).click()

                    fb = page.locator("#quizFeedback .feedback-box")
                    src = page.locator("#quizFeedback .feedback-source")
                    expect(fb).to_be_visible(timeout=5000)
                    expect(src).to_be_visible(timeout=5000)
                    expect(src).to_contain_text("Nguồn:")

                    # Scroll to the bottom of the arena modal and verify bounding boxes do not overlap or clip
                    geom = page.evaluate("""() => {
                        const modalArena = document.querySelector('#studyModal .modal-arena');
                        const feedback = document.querySelector('#quizFeedback .feedback-box');
                        const source = document.querySelector('#quizFeedback .feedback-source');
                        modalArena.scrollTop = modalArena.scrollHeight;
                        const maRect = modalArena.getBoundingClientRect();
                        const fbRect = feedback.getBoundingClientRect();
                        const srcRect = source.getBoundingClientRect();
                        return {
                            overflowDoc: document.documentElement.scrollWidth > window.innerWidth,
                            overflowModal: modalArena.scrollWidth > modalArena.clientWidth,
                            fbTop: fbRect.top,
                            fbBottom: fbRect.bottom,
                            srcTop: srcRect.top,
                            srcBottom: srcRect.bottom,
                            maTop: maRect.top,
                            maBottom: maRect.bottom,
                        };
                    }""")

                    assert not geom["overflowDoc"], f"Document overflow at {width}x{height}: {geom}"
                    assert not geom["overflowModal"], f"Modal overflow at {width}x{height}: {geom}"
                    assert geom["fbBottom"] <= geom["maBottom"] + 1, f"Feedback card clipped at {width}x{height}: {geom}"
                    assert geom["srcBottom"] <= geom["maBottom"] + 1, f"Source line clipped at {width}x{height}: {geom}"
                    assert geom["srcTop"] >= geom["maTop"] - 1, f"Source line scrolled out above modal at {width}x{height}: {geom}"
                    assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
                finally:
                    ctx.close()
        finally:
            browser.close()


def test_weekly_streak_three_states_and_today_not_missed(live_server):
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            page = ctx.new_page()
            errors = []
            page.on("console", lambda m: m.type == "error" and errors.append(m.text))
            page.on("pageerror", lambda e: errors.append(str(e)))

            # Fix browser clock to Thursday 2026-12-17 10:00 local time
            page.clock.install(time="2026-12-17T10:00:00")

            # Intercept bootstrap & progress to return a deterministic week containing:
            # T2 (studied), T3 (missed), T4 (studied), T5/today (not yet studied), T6..CN (future)
            def handle_bootstrap(route):
                resp = route.fetch()
                data = resp.json()
                data["today"] = "2026-12-17"
                data["streak"] = 1
                route.fulfill(status=resp.status, headers=resp.headers, body=json.dumps(data))

            progress_payload = {
                "streak": 1,
                "activity_14d": [
                    {"date": "2026-12-14", "count": 4},
                    {"date": "2026-12-16", "count": 2},
                ],
                "subjects": [],
            }

            page.route("**/api/bootstrap", handle_bootstrap)
            page.route(
                "**/api/progress",
                lambda route: route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(progress_payload),
                ),
            )

            try:
                page.goto(f"{live_server}/api/health")
                page.evaluate(f"""() => {{
                    localStorage.setItem('auth_token', '{token}');
                    localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                    localStorage.setItem('today_mood', 'normal');
                }}""")
                page.goto(live_server, wait_until="networkidle")
                page.wait_for_function("() => state.bootstrap && state.bootstrap.today === '2026-12-17'", timeout=5000)
                page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
                page.wait_for_timeout(150)

                days = page.evaluate("""() => {
                    return Array.from(document.querySelectorAll('#streakWeekDays .day-circle')).map(el => {
                        const label = el.querySelector('.day-label')?.textContent?.trim() || '';
                        const flameOn = el.querySelector('svg[data-icon="flame"].day-flame-on');
                        const flameOff = el.querySelector('svg[data-icon="flame"].day-flame-off');
                        const dot = el.querySelector('.day-dot');
                        return {
                            label,
                            state: el.dataset.state || '',
                            ariaLabel: el.getAttribute('aria-label') || '',
                            hasLitFlame: !!flameOn,
                            hasGreyFlame: !!flameOff,
                            hasDimDot: !!dot,
                            litColor: flameOn ? window.getComputedStyle(flameOn).color : null,
                            greyColor: flameOff ? window.getComputedStyle(flameOff).color : null,
                        };
                    });
                }""")

                assert [d["label"] for d in days] == ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]

                # T2 (Mon 12-14) & T4 (Wed 12-16): studied -> lit flame
                for idx in (0, 2):
                    assert days[idx]["hasLitFlame"] and not days[idx]["hasGreyFlame"] and not days[idx]["hasDimDot"], days[idx]
                    assert days[idx]["state"] == "studied", days[idx]
                    assert days[idx]["ariaLabel"] and "đã học" in days[idx]["ariaLabel"].lower(), days[idx]

                # T3 (Tue 12-15): past day not studied -> missed (grey flame)
                assert days[1]["hasGreyFlame"] and not days[1]["hasLitFlame"] and not days[1]["hasDimDot"], days[1]
                assert days[1]["state"] == "missed", days[1]
                assert days[1]["ariaLabel"] and "bỏ lỡ" in days[1]["ariaLabel"].lower(), days[1]
                assert days[0]["litColor"] != days[1]["greyColor"]

                # T5 (Thu 12-17): today not yet studied -> NOT missed, uses dim dot
                assert days[3]["hasDimDot"] and not days[3]["hasGreyFlame"] and not days[3]["hasLitFlame"], days[3]
                assert days[3]["state"] == "today", days[3]
                assert days[3]["ariaLabel"] and "hôm nay" in days[3]["ariaLabel"].lower(), days[3]
                assert "bỏ lỡ" not in days[3]["ariaLabel"].lower(), days[3]

                # T6..CN (Fri..Sun): future days -> dim dot
                for idx in (4, 5, 6):
                    assert days[idx]["hasDimDot"] and not days[idx]["hasGreyFlame"] and not days[idx]["hasLitFlame"], days[idx]
                    assert days[idx]["state"] == "future", days[idx]
                    assert days[idx]["ariaLabel"] and ("sắp tới" in days[idx]["ariaLabel"].lower() or "tương lai" in days[idx]["ariaLabel"].lower()), days[idx]

                # When today IS studied, T5 flips to lit flame
                page.evaluate("""() => {
                    state.progress = {
                        streak: 2,
                        activity_14d: [
                            { date: '2026-12-14', count: 4 },
                            { date: '2026-12-16', count: 2 },
                            { date: '2026-12-17', count: 1 },
                        ],
                        subjects: [],
                    };
                    renderStreakWeekDays();
                }""")
                t5_studied = page.evaluate("""() => {
                    const el = document.querySelectorAll('#streakWeekDays .day-circle')[3];
                    return {
                        state: el.dataset.state || '',
                        hasLitFlame: !!el.querySelector('svg[data-icon="flame"].day-flame-on'),
                        hasDimDot: !!el.querySelector('.day-dot'),
                        ariaLabel: el.getAttribute('aria-label') || '',
                        isToday: el.classList.contains('today'),
                    };
                }""")
                assert t5_studied["hasLitFlame"] and not t5_studied["hasDimDot"], t5_studied
                assert t5_studied["state"] == "studied" and t5_studied["isToday"], t5_studied
                assert "đã học" in t5_studied["ariaLabel"].lower(), t5_studied
                assert errors == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_sw_cache_name_bumped():
    sw_path = Path(__file__).resolve().parents[2] / "frontend" / "sw.js"
    text = sw_path.read_text(encoding="utf-8")
    m = re.search(r'const\s+CACHE_NAME\s*=\s*"focusdeck-v(\d+)"', text)
    assert m, "CACHE_NAME not found in frontend/sw.js"
    assert int(m.group(1)) >= 61, f"Expected CACHE_NAME >= v61, got v{m.group(1)}"
