"""
Kiểm thử E2E cho Milestone M7 - Task F9: Engine đồng bộ 2 chiều (CONTRACT C9)
- Push sự kiện chờ (answer, mood, note_upsert, note_delete)
- Pull delta theo cursor và cập nhật IndexedDB
- Đẩy upload đang chờ trong upload_queue
- Chấm điểm tại máy khi ngoại tuyến
- Hiển thị trạng thái đồng bộ: "Đã đồng bộ...", "Chờ đồng bộ...", "Server không truy cập được..."
"""

import json
import urllib.request
import pytest
from conftest import answer_quiz
from playwright.sync_api import sync_playwright

from tests.e2e.isolated_server import ONLY_MY_SYNCS


def get_or_create_auth_token(server_url):
    """Lấy hoặc tạo token xác thực cho user-0."""
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "E2ETestDeviceF9",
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
        login_data = json.dumps({
            "username": "user-0",
            "password": "SuperSecret12345!",
            "device_name": "E2ETestDeviceF9",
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
def sample_subject(live_server, logged_in_token):
    """Tạo 1 môn học mẫu để có dữ liệu cho user-0."""
    subj_data = json.dumps({
        "name": "Môn Học Mẫu F9",
        "description": "Mô tả môn mẫu F9",
        "icon": "📚",
        "color": "#6366f1",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{live_server}/api/subjects",
        data=subj_data,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {logged_in_token}"},
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


@pytest.fixture(scope="module")
def browser_page(live_server, logged_in_token):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = context.new_page()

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


def test_f9_sync_push_pending_events(browser_page, live_server, sample_subject):
    """1. Kiểm tra Push sự kiện ngoại tuyến: đưa vào sync_queue, sync thành công thì dọn dẹp hàng đợi."""
    browser_page.goto(live_server, wait_until="networkidle")

    push_result = browser_page.evaluate(
        """async subjectId => {
            // Đảm bảo có device_id
            await FocusDeckDB.getDeviceId();

            // 1. Thêm 1 note_upsert và 1 mood event vào sync_queue
            const noteEventId = FocusDeckDB.uuid();
            const noteClientId = FocusDeckDB.uuid();
            await FocusDeckDB.enqueueSyncEvent(
                "note_upsert",
                {
                    client_id: noteClientId,
                    subject_id: subjectId,
                    title: "Note Ngoại Tuyến F9",
                    content_md: "### Nội dung đồng bộ từ F9",
                },
                new Date().toISOString(),
                noteEventId
            );

            const moodEventId = FocusDeckDB.uuid();
            await FocusDeckDB.enqueueSyncEvent(
                "mood",
                {
                    mood: "hyped",
                    date: new Date().toISOString().slice(0, 10),
                },
                new Date().toISOString(),
                moodEventId
            );

            const queueBefore = await FocusDeckDB.getPendingSyncEvents();

            // 2. Chạy sync()
            await FocusDeckSync.sync(true);

            const queueAfter = await FocusDeckDB.getPendingSyncEvents();
            const lastSync = await FocusDeckDB.getLastSyncedAt();

            return {
                beforeCount: queueBefore.length,
                afterCount: queueAfter.length,
                lastSync: lastSync,
            };
        }""",
        sample_subject["id"],
    )

    assert push_result["beforeCount"] >= 2, "Hàng đợi trước khi sync phải có ít nhất 2 sự kiện"
    assert push_result["afterCount"] == 0, "Sau khi sync thành công, toàn bộ sự kiện đã accepted phải được dọn dẹp"
    assert push_result["lastSync"] is not None, "last_synced_at phải được cập nhật thời gian ISO"


def test_f9_sync_pull_delta_updates_indexeddb(browser_page, live_server, sample_subject):
    """2. Kiểm tra Pull delta: kéo dữ liệu từ cursor và cập nhật vào các stores của IndexedDB."""
    browser_page.goto(live_server, wait_until="networkidle")

    pull_result = browser_page.evaluate(
        """async () => {
            // Đặt cursor = 0 để kéo toàn bộ dữ liệu mẫu ban đầu
            await FocusDeckDB.setSyncCursor(0);

            // Chạy sync pull
            await FocusDeckSync.sync(true);

            const cursorAfter = await FocusDeckDB.getSyncCursor();
            const subjects = await FocusDeckDB.getSubjects();

            return {
                cursorAfter,
                subjectsCount: subjects.length,
            };
        }"""
    )

    assert pull_result["cursorAfter"] >= 0, "Cursor sau khi pull phải là số >= 0"
    assert pull_result["subjectsCount"] >= 1, "IndexedDB phải lưu được các môn học kéo về từ server"


def test_f9_sync_upload_queue_flushes_to_jobs(browser_page, live_server, sample_subject):
    """3. Kiểm tra upload_queue: khi sync chạy, các file Blob chờ được gửi lên /api/uploads và chuyển sang jobs store."""
    browser_page.goto(live_server, wait_until="networkidle")

    upload_result = browser_page.evaluate(
        f"""async () => {{
            const blob = new Blob(["Content for sync upload queue test F9"], {{ type: "text/plain" }});
            const uplId = await FocusDeckDB.enqueueUpload(blob, {sample_subject['id']}, "f9_sync_upload.txt");

            const pendingBefore = await FocusDeckDB.getPendingUploads();

            // Chạy sync để flush upload_queue
            await FocusDeckSync.sync(true);

            const pendingAfter = await FocusDeckDB.getPendingUploads();
            const allJobs = await FocusDeckDB.getJobs();

            return {{
                pendingBeforeCount: pendingBefore.length,
                pendingAfterCount: pendingAfter.length,
                hasJobs: allJobs.length > 0,
            }};
        }}"""
    )

    assert upload_result["pendingBeforeCount"] >= 1
    assert upload_result["pendingAfterCount"] == 0, "File trong upload_queue phải được gửi và dọn dẹp"
    assert upload_result["hasJobs"] is True, "Job được tạo ra phải được lưu vào store jobs của IndexedDB"


def test_f9_client_sm2_offline_grading(browser_page, live_server):
    """4. Kiểm tra chấm điểm tại máy khi ngoại tuyến: không lỗi mạng, sinh answer event có event_id UUID."""
    browser_page.goto(live_server, wait_until="networkidle")

    # Tạo câu hỏi mẫu trong IndexedDB
    browser_page.evaluate(
        """async () => {
            const testQ = {
                id: 9988,
                subject_id: 1,
                question: "Hàm nào mở kết nối IndexedDB trong JavaScript?",
                options: ["indexedDB.open()", "indexedDB.connect()", "db.init()", "window.openDB()"],
                options_json: '["indexedDB.open()", "indexedDB.connect()", "db.init()", "window.openDB()"]',
                correct_index: 0,
                explanation: "indexedDB.open() là API chuẩn của W3C.",
                repetitions: 0,
                interval_days: 1,
                ease_factor: 2.5,
                flashcard_front: "Hàm mở IndexedDB?",
                flashcard_back: "indexedDB.open()",
            };
            await FocusDeckDB.saveQuestions([testQ]);

            // Thiết lập Arena vào câu hỏi này
            state.arena = StudySession.create({
                subjectId: 1,
                sessionId: null,
                seedRow: null,
                questions: [testQ],
                mode: "quiz",
            });
            closeModal("moodModal");
            openModal("studyModal");
            renderArenaCard();
        }"""
    )

    # 1. Chặn toàn bộ API mạng để mô phỏng hoàn toàn ngoại tuyến
    browser_page.route("**/api/questions/**", lambda route: route.abort())
    browser_page.route("**/api/sync/**", lambda route: route.abort())

    try:
        # Bấm chọn đáp án đúng (index 0)
        answer_quiz(browser_page, 0)
        feedback_text = browser_page.locator(".feedback-box").text_content()
        assert "Đúng, và bạn chắc!" in feedback_text, "Giao diện phải chấm đúng ngay lập tức tại máy"

        assert "Lịch ôn sẽ tính khi đồng bộ" in feedback_text
        q_data = browser_page.evaluate(
            """async () => {
                const updatedQ = await FocusDeckDB.get("questions", 9988);
                const syncQueue = await FocusDeckDB.getPendingSyncEvents();
                const answerEvt = syncQueue.find(e => e.type === "answer" && e.payload.question_id === 9988);
                return {
                    payload: answerEvt?.payload,
                    reps: updatedQ.repetitions,
                    lastResult: updatedQ.last_result,
                    hasAnswerEvent: !!answerEvt,
                    eventId: answerEvt ? answerEvt.event_id : null,
                };
            }"""
        )

        assert q_data["reps"] == 0
        assert q_data["payload"]["confidence"] == "sure"
        assert 0 <= q_data["payload"]["response_ms"] <= 3600000
        assert q_data["lastResult"] == 1, "last_result của câu hỏi phải là 1"
        assert q_data["hasAnswerEvent"] is True, "Sự kiện answer phải được ghi vào sync_queue"
        assert len(q_data["eventId"]) >= 10, "event_id phải là UUID hợp lệ"

    finally:
        browser_page.unroute("**/api/questions/**")
        browser_page.unroute("**/api/sync/**")


def test_f9_sync_status_ui_indicator(browser_page, live_server):
    """5. Kiểm tra UI Indicator: hiển thị đúng các trạng thái đồng bộ ("Đã đồng bộ", "Chờ đồng bộ", "Server không truy cập được")."""
    browser_page.goto(live_server, wait_until="networkidle")
    browser_page.evaluate(ONLY_MY_SYNCS)

    # Xóa hàng chờ để kiểm tra trạng thái ban đầu sạch
    browser_page.evaluate(
        """async () => {
            await FocusDeckDB.clear("sync_queue");
            await FocusDeckDB.clear("upload_queue");
            FocusDeckSync.status = "idle";
            FocusDeckSync.lastSyncTime = new Date();
            await FocusDeckSync.updateStatusUI();
        }"""
    )

    # 1. Trạng thái bình thường (khi đã đồng bộ, sync pill ẩn trên cả desktop & mobile)
    browser_page.wait_for_selector("#syncStatusBtn", state="attached", timeout=5000)
    assert browser_page.locator("#syncStatusBtn").is_hidden()
    btn_text = browser_page.locator("#syncStatusText").text_content()
    assert "Đã đồng bộ" in btn_text

    # 2. Thêm mục vào hàng đợi -> Trạng thái "Chờ đồng bộ (n mục)" (hiện sync pill)
    browser_page.evaluate(
        """async () => {
            await FocusDeckDB.enqueueSyncEvent("mood", { mood: "normal" });
            await FocusDeckSync.updateStatusUI();
        }"""
    )
    assert browser_page.locator("#syncStatusBtn").is_visible()
    pending_text = browser_page.locator("#syncStatusText").text_content()
    assert "Chờ đồng bộ" in pending_text

    # 3. Chuyển sang trạng thái ngoại tuyến (hiện sync pill)
    browser_page.evaluate(
        """async () => {
            FocusDeckSync.status = "offline";
            await FocusDeckSync.updateStatusUI();
        }"""
    )
    assert browser_page.locator("#syncStatusBtn").is_visible()
    offline_text = browser_page.locator("#syncStatusText").text_content()
    assert "Server không truy cập được — đang dùng dữ liệu đã tải" in offline_text

    # Dọn dẹp
    browser_page.evaluate(
        """async () => {
            await FocusDeckDB.clear("sync_queue");
            FocusDeckSync.status = "idle";
            await FocusDeckSync.updateStatusUI();
        }"""
    )
    assert browser_page.locator("#syncStatusBtn").is_hidden()
