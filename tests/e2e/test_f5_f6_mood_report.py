import re
import json
import urllib.request
import pytest
from playwright.sync_api import sync_playwright


def get_or_create_auth_token(server_url):
    """Lấy hoặc tạo token xác thực cho user-0."""
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "E2ETestDevice",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{server_url}/api/auth/setup",
        data=setup_data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode())
            return data["token"]
    except Exception:
        # Nếu đã setup rồi thì login
        login_data = json.dumps({
            "username": "user-0",
            "password": "SuperSecret12345!",
            "device_name": "E2ETestDevice",
        }).encode("utf-8")
        req2 = urllib.request.Request(
            f"{server_url}/api/auth/login",
            data=login_data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req2) as resp2:
            data = json.loads(resp2.read().decode())
            return data["token"]


@pytest.fixture(scope="module")
def logged_in_token(live_server):
    return get_or_create_auth_token(live_server)


@pytest.fixture(scope="module")
def browser_page(live_server, logged_in_token):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = context.new_page()

            # Điều hướng và inject session
            page.goto(f"{live_server}/api/health")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{logged_in_token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
            }}""")
            page.goto(live_server, wait_until="networkidle")
            page.evaluate("closeModal('authModal')")

            yield page
        finally:
            context.close()
            browser.close()


def test_mood_modal_dom_and_cards(browser_page, live_server, logged_in_token):
    """Kiểm tra DOM modal mood: 3 thẻ tâm trạng (tired, normal, hyped) và label trạng thái."""
    browser_page.goto(live_server, wait_until="networkidle")
    browser_page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{logged_in_token}');
        localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
        localStorage.removeItem('today_mood');
        state.today_mood = null;
        closeModal('authModal');
        closeModal('moodModal');
    }}""")

    # Mở modal qua account modal
    browser_page.click("#accountTriggerBtn")
    browser_page.wait_for_selector("#accountMoodBtn")
    browser_page.click("#accountMoodBtn")
    mood_modal = browser_page.locator("#moodModal")
    assert not mood_modal.evaluate("el => el.classList.contains('hidden')")

    # Kiểm tra 3 thẻ
    assert browser_page.locator("#moodCardTired").count() == 1
    assert browser_page.locator("#moodCardNormal").count() == 1
    assert browser_page.locator("#moodCardHyped").count() == 1

    # Kiểm tra text các thẻ
    assert "Mệt mỏi" in browser_page.locator("#moodCardTired .mood-card-title").inner_text()
    assert "8 câu" in browser_page.locator("#moodCardTired .mood-card-badge").inner_text()

    assert "Bình thường" in browser_page.locator("#moodCardNormal .mood-card-title").inner_text()
    assert "12 câu" in browser_page.locator("#moodCardNormal .mood-card-badge").inner_text()

    assert "Hăng hái" in browser_page.locator("#moodCardHyped .mood-card-title").inner_text()
    assert "16 câu" in browser_page.locator("#moodCardHyped .mood-card-badge").inner_text()
    # The mood changes the length alone, so the words promise nothing else, and the length is the one really asked.
    assert not re.search(r"flashcard|độ khó|làm sai|daily", mood_modal.inner_text(), re.I)
    browser_page.evaluate("() => { state.bootstrap.lesson_sizes = { tired: 5, normal: 7, hyped: 9 }; openMoodModal(); }")
    assert browser_page.locator("#moodModal .mood-card-badge").all_inner_texts() == ["5 câu", "7 câu", "9 câu"]

    # Label hiện tại
    assert "Chưa chọn" in browser_page.locator("#currentMoodLabel").inner_text()

    browser_page.evaluate("closeModal('moodModal')")


def test_select_mood_flow(browser_page, live_server, logged_in_token):
    """Kiểm tra chọn mood: lưu state, localStorage, cập nhật topbar, toast và gọi POST /api/mood."""
    browser_page.goto(live_server, wait_until="networkidle")
    browser_page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{logged_in_token}');
        closeModal('authModal');
        closeModal('moodModal');
    }}""")

    # Pill hiển thị số câu dự kiến theo mood. Kế hoạch đến từ /api/bootstrap như thật: chọn mood sẽ đồng bộ và
    # tải lại bootstrap, nên một kế hoạch gài thẳng vào state sẽ bị thay.
    subject_id = browser_page.evaluate("""async () => (await api('/api/subjects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: 'Mood flow', description: '', icon: '📘', color: '#2F6B46' }),
    })).id""")

    def _with_plan(route):
        body = route.fetch().json()
        body["daily_plan"] = {"sessions": {}, "by_subject": {str(subject_id): {"tired": 6, "normal": 11, "hyped": 21}}}
        route.fulfill(json=body)

    def _pill_after_sync(text):
        browser_page.evaluate("async () => { await FocusDeckSync.sync(); await refreshAll(); }")
        assert browser_page.locator("#topProgress").text_content().strip() == text

    browser_page.route("**/api/bootstrap", _with_plan)
    browser_page.evaluate("async (id) => { state.activeSubjectId = id; await refreshAll(); }", subject_id)

    # 1. Chọn Tired
    browser_page.evaluate("openMoodModal()")
    browser_page.click("#moodCardTired")

    # Modal đóng sau khi chọn mood
    browser_page.locator("#moodModal").wait_for(state="hidden")
    mood_modal = browser_page.locator("#moodModal")
    assert mood_modal.evaluate("el => el.classList.contains('hidden')")

    # Kiểm tra state, localStorage và header không còn mood pill
    assert browser_page.evaluate("() => state.today_mood") == "tired"
    assert browser_page.evaluate("() => localStorage.getItem('today_mood')") == "tired"
    assert browser_page.locator(".topbar #moodTriggerBtn").count() == 0
    assert browser_page.locator("#topProgress").text_content().strip().endswith("/6")
    _pill_after_sync("0/6")

    # 2. Chọn Hyped
    browser_page.evaluate("openMoodModal()")
    # Thẻ tired đang active
    assert browser_page.locator("#moodCardTired").evaluate("el => el.classList.contains('active')")
    assert not browser_page.locator("#moodCardHyped").evaluate("el => el.classList.contains('active')")

    browser_page.click("#moodCardHyped")
    browser_page.locator("#moodModal").wait_for(state="hidden")
    assert browser_page.evaluate("() => state.today_mood") == "hyped"
    assert browser_page.evaluate("() => localStorage.getItem('today_mood')") == "hyped"
    assert browser_page.locator("#topProgress").text_content().strip().endswith("/21")
    _pill_after_sync("0/21")

    browser_page.unroute("**/api/bootstrap")
    browser_page.evaluate("async (id) => { await api(`/api/subjects/${id}`, { method: 'DELETE' }); await refreshAll(); }", subject_id)


def test_arena_mood_badge_and_launch_session(browser_page, live_server, logged_in_token):
    """Kiểm tra phiên học gửi mood trong startSession và hiển thị huy hiệu mood trong Arena."""
    browser_page.goto(live_server, wait_until="networkidle")
    browser_page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{logged_in_token}');
        closeModal('authModal');
        closeModal('moodModal');
    }}""")

    res = browser_page.evaluate("""async () => {
        let sentStartBody = null;
        state.today_mood = 'tired';
        localStorage.setItem('today_mood', 'tired');

        const origFetch = window.fetch;
        window.fetch = async (url, opts) => {
            if (url.includes('/sessions/start')) {
                sentStartBody = JSON.parse(opts.body);
                return new Response(JSON.stringify({
                    session: { id: 101, day_number: 1 },
                    ai_source: "offline-fallback",
                    daily_gen_used: 1,
                    daily_gen_limit: 25,
                    newly_generated: 5,
                    questions: [
                        {
                            id: 1,
                            subject_id: 1,
                            question: "Câu hỏi test 1",
                            options: ["A", "B", "C", "D"],
                            correct_index: 0,
                            explanation: "Giải thích test",
                            flashcard_front: "Mặt trước",
                            flashcard_back: "Mặt sau",
                            is_review: false
                        }
                    ]
                }), {
                    status: 200,
                    headers: { 'content-type': 'application/json' }
                });
            }
            return origFetch(url, opts);
        };

        try {
            await launchDaySession(1, null);
        } finally {
            window.fetch = origFetch;
        }

        return {
            sentStartBody,
            dayBadgeText: document.getElementById('arenaDayBadge').textContent,
            todayMood: state.today_mood
        };
    }""")

    assert res["sentStartBody"]["mood"] == "tired"
    assert "Ngày 1" in res["dayBadgeText"]
    assert res["todayMood"] == "tired"

    # Đóng arena
    browser_page.evaluate("closeStudyArena()")


def test_arena_report_button(browser_page, live_server, logged_in_token):
    """Kiểm tra nút 🚩 Báo sai trong Arena."""
    browser_page.goto(live_server, wait_until="networkidle")
    browser_page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{logged_in_token}');
        closeModal('authModal');
        closeModal('moodModal');
        state.arena = StudySession.create({{
            subjectId: 1,
            sessionId: 1,
            seedRow: {{ id: 1, day_number: 1 }},
            questions: [
                {{
                    id: 99,
                    subject_id: 1,
                    question: "Câu hỏi bị sai sự thật",
                    options: ["A", "B", "C", "D"],
                    correct_index: 1,
                    explanation: "Giải thích",
                    flashcard_front: "Trước",
                    flashcard_back: "Sau"
                }}
            ],
            mode: "quiz",
        }});
        openModal("studyModal");
        renderArenaCard();
    }}""")

    # Nút báo sai trong Arena
    report_btn = browser_page.locator("#arenaReportBtn")
    assert report_btn.count() == 1
    assert report_btn.get_attribute("aria-label") == "Báo câu hỏng"
    assert not report_btn.evaluate("el => el.classList.contains('hidden')")

    browser_page.evaluate("closeModal('studyModal');")


def test_submit_report_flow(browser_page, live_server, logged_in_token):
    """Kiểm tra gửi báo cáo: POST /api/questions/drop, toast có Hoàn tác và chuyển sang câu tiếp theo."""
    browser_page.goto(live_server, wait_until="networkidle")
    browser_page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{logged_in_token}');
        closeModal('authModal');
        closeModal('moodModal');
    }}""")

    res = browser_page.evaluate("""async () => {
        let sentReport = null;
        let sentHeaders = null;

        state.arena = StudySession.create({
            subjectId: 1,
            sessionId: 1,
            seedRow: { id: 1, day_number: 1 },
            questions: [
                {
                    id: 101,
                    subject_id: 1,
                    question: "Câu hỏi 1 bị sai",
                    options: ["A", "B"],
                    correct_index: 0,
                    explanation: "G1",
                    flashcard_front: "F1",
                    flashcard_back: "B1"
                },
                {
                    id: 102,
                    subject_id: 1,
                    question: "Câu hỏi 2 chuẩn",
                    options: ["C", "D"],
                    correct_index: 0,
                    explanation: "G2",
                    flashcard_front: "F2",
                    flashcard_back: "B2"
                }
            ],
            mode: "quiz",
        });

        openModal("studyModal");
        renderArenaCard();

        const origFetch = window.fetch;
        window.fetch = async (url, opts) => {
            if (url.includes('/api/questions/drop')) {
                sentReport = JSON.parse(opts.body);
                sentHeaders = {
                    auth: opts.headers['Authorization'] || opts.headers['authorization'],
                    contentType: opts.headers['Content-Type'] || opts.headers['content-type']
                };
                return new Response(JSON.stringify({ ok: true }), {
                    status: 200,
                    headers: { 'content-type': 'application/json' }
                });
            }
            return origFetch(url, opts);
        };

        try {
            await reportArenaQuestion();
        } finally {
            window.fetch = origFetch;
        }

        return {
            sentReport,
            sentHeaders,
            undo: document.getElementById('toastActionBtn')?.textContent,
            currentIndex: state.arena.index,
            currentQuestionText: document.querySelector('.quiz-question') ? document.querySelector('.quiz-question').textContent : ''
        };
    }""")

    assert res["sentReport"] == {"ids": [101]}
    assert "Bearer " in res["sentHeaders"]["auth"]
    assert res["undo"] == "Hoàn tác"
    # Đã tự động chuyển sang câu số 2 (index 1)
    assert res["currentIndex"] == 1
    assert res["currentQuestionText"] == "Câu hỏi 2 chuẩn"

    browser_page.evaluate("closeStudyArena()")


def test_f5_f6_responsive_390px(browser_page, live_server, logged_in_token):
    """Kiểm tra hiển thị responsive ở màn hình hẹp 390px (mobile): không vỡ layout, không tràn ngang."""
    browser_page.set_viewport_size({"width": 390, "height": 844})
    browser_page.goto(live_server, wait_until="networkidle")
    browser_page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{logged_in_token}');
        closeModal('authModal');
        closeModal('moodModal');
    }}""")

    # Mở mood modal
    browser_page.evaluate("openMoodModal()")
    mood_cards = browser_page.locator(".mood-select-card")
    assert mood_cards.count() == 3

    # Kiểm tra không bị tràn ngang
    overflow_x = browser_page.evaluate("() => document.body.scrollWidth > window.innerWidth")
    assert not overflow_x

    # Mở Arena với nút báo sai và huy hiệu mood
    browser_page.evaluate("""() => {
        closeModal("moodModal");
        state.today_mood = 'hyped';
        state.arena = StudySession.create({
            subjectId: 1,
            sessionId: 1,
            seedRow: { id: 1, day_number: 1 },
            questions: [
                {
                    id: 201,
                    subject_id: 1,
                    question: "Câu hỏi test 390px mobile",
                    options: ["Lựa chọn 1", "Lựa chọn 2"],
                    correct_index: 0,
                    explanation: "Giải thích",
                    flashcard_front: "Trước",
                    flashcard_back: "Sau"
                }
            ],
            mode: "quiz",
        });
        openModal("studyModal");
        renderArenaCard();
    }""")

    report_btn = browser_page.locator("#arenaReportBtn")
    assert report_btn.is_visible()
    day_badge = browser_page.locator("#arenaDayBadge")
    assert day_badge.is_visible()

    # The answers slide in from the side (clipped, nothing to scroll to): measured when they have arrived.
    browser_page.evaluate("""() => Promise.allSettled(document.getElementById('studyModal').getAnimations({ subtree: true })
        .filter((a) => a.effect.getComputedTiming().endTime !== Infinity).map((a) => a.finished))""")
    overflow_arena = browser_page.evaluate("() => document.querySelector('.modal-arena').scrollWidth > window.innerWidth")
    assert not overflow_arena

    browser_page.evaluate("closeStudyArena()")
    # Restore viewport
    browser_page.set_viewport_size({"width": 1280, "height": 800})
