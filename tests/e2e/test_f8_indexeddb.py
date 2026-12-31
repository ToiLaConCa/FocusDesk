"""Kiểm thử E2E cho Kho dữ liệu cục bộ IndexedDB (F8 - Milestone M7).

Xác nhận:
1. Cơ sở dữ liệu focusdeck_db tồn tại với 8 stores:
   subjects, documents, questions, notes, jobs, sync_queue, upload_queue, meta.
2. Store meta quản lý cursor, device_id (UUID), last_synced_at.
3. Store upload_queue lưu trữ được File/Blob nhị phân thật.
4. Store sync_queue lưu trữ event với UUID event_id và client_ts.
5. Store notes lưu trữ client_id và client_ts phục vụ LWW.
6. Offline-first: Đọc dữ liệu từ IndexedDB trước, hiển thị lên UI, escape chống XSS.
"""
import json
import urllib.request
import pytest
from playwright.sync_api import sync_playwright


def get_or_create_auth_token(server_url):
    """Lấy hoặc tạo token xác thực cho user-0."""
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "E2ETestDeviceF8",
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
            "device_name": "E2ETestDeviceF8",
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


def test_f8_indexeddb_stores_and_version(browser_page, live_server):
    """1. Kiểm tra database focusdeck_db và 8 object stores bắt buộc theo CONTRACT C9."""
    browser_page.goto(live_server, wait_until="networkidle")

    # Kiểm tra window.FocusDeckDB đã được mount
    has_db = browser_page.evaluate("() => typeof window.FocusDeckDB !== 'undefined'")
    assert has_db, "window.FocusDeckDB chưa được định nghĩa!"

    # Kiểm tra các store names
    info = browser_page.evaluate(
        """async () => {
            const db = await FocusDeckDB.open();
            return {
                name: db.name,
                version: db.version,
                stores: Array.from(db.objectStoreNames)
            };
        }"""
    )
    assert info["name"] == "focusdeck_db"
    assert info["version"] >= 1

    expected_stores = [
        "subjects",
        "documents",
        "questions",
        "notes",
        "jobs",
        "sync_queue",
        "upload_queue",
        "meta",
    ]
    for s in expected_stores:
        assert s in info["stores"], f"Thiếu object store: {s}"


def test_f8_meta_store_device_id_and_cursor(browser_page, live_server):
    """2. Kiểm tra meta store: sinh device_id tự động (UUID) và lưu trữ cursor, last_synced_at."""
    browser_page.goto(live_server, wait_until="networkidle")

    meta_test = browser_page.evaluate(
        """async () => {
            // 1. Lấy device_id (tự sinh nếu chưa có)
            const devId = await FocusDeckDB.getDeviceId();
            const devId2 = await FocusDeckDB.getDeviceId();

            // 2. Lưu và đọc cursor
            await FocusDeckDB.setSyncCursor(42);
            const cursor = await FocusDeckDB.getSyncCursor();

            // 3. Lưu và đọc last_synced_at
            const nowIso = "2026-11-21T09:30:00Z";
            await FocusDeckDB.setLastSyncedAt(nowIso);
            const lastSync = await FocusDeckDB.getLastSyncedAt();

            return { devId, devId2, cursor, lastSync };
        }"""
    )

    assert meta_test["devId"].startswith("dev-")
    assert meta_test["devId"] == meta_test["devId2"], "device_id phải được lưu cố định, không sinh mới mỗi lần gọi!"
    assert meta_test["cursor"] == 42
    assert meta_test["lastSync"] == "2026-11-21T09:30:00Z"


def test_f8_upload_queue_stores_real_blob(browser_page, live_server):
    """3. Kiểm tra upload_queue lưu trữ được đối tượng Blob thật và đọc lại toàn vẹn nội dung."""
    browser_page.goto(live_server, wait_until="networkidle")

    blob_test = browser_page.evaluate(
        """async () => {
            const testText = "FocusDeck Offline Blob Content 12345";
            const blob = new Blob([testText], { type: "text/plain" });

            const uploadId = await FocusDeckDB.enqueueUpload(blob, 101, "offline_doc.txt", "hash-xyz-123");
            const pending = await FocusDeckDB.getPendingUploads();
            const record = pending.find(p => p.upload_id === uploadId);

            let readContent = null;
            if (record && record.file_blob) {
                readContent = await record.file_blob.text();
            }

            // Dọn dẹp
            await FocusDeckDB.removeUpload(uploadId);
            const afterDelete = await FocusDeckDB.getPendingUploads();

            return {
                uploadId,
                found: !!record,
                filename: record ? record.filename : null,
                size: record ? record.file_size : 0,
                readContent,
                cleaned: !afterDelete.some(p => p.upload_id === uploadId)
            };
        }"""
    )

    assert blob_test["found"] is True
    assert blob_test["filename"] == "offline_doc.txt"
    assert blob_test["size"] > 0
    assert blob_test["readContent"] == "FocusDeck Offline Blob Content 12345"
    assert blob_test["cleaned"] is True


def test_f8_sync_queue_event_id_and_client_ts(browser_page, live_server):
    """4. Kiểm tra sync_queue lưu trữ event với UUID event_id và client_ts sắp xếp tăng dần."""
    browser_page.goto(live_server, wait_until="networkidle")

    sync_test = browser_page.evaluate(
        """async () => {
            const evId1 = await FocusDeckDB.enqueueSyncEvent(
                "answer",
                { question_id: 1, is_correct: 1 },
                "2026-11-21T09:00:00Z"
            );
            const evId2 = await FocusDeckDB.enqueueSyncEvent(
                "mood",
                { mood: "hyped" },
                "2026-11-21T09:05:00Z"
            );

            const events = await FocusDeckDB.getPendingSyncEvents();
            const found1 = events.find(e => e.event_id === evId1);
            const found2 = events.find(e => e.event_id === evId2);

            // Xóa sự kiện
            await FocusDeckDB.removeSyncEvents([evId1, evId2]);
            const remaining = await FocusDeckDB.getPendingSyncEvents();

            return {
                evId1,
                evId2,
                found1: !!found1,
                found2: !!found2,
                type1: found1 ? found1.type : null,
                type2: found2 ? found2.type : null,
                remainingCount: remaining.filter(e => e.event_id === evId1 || e.event_id === evId2).length
            };
        }"""
    )

    assert sync_test["found1"] is True
    assert sync_test["found2"] is True
    assert sync_test["type1"] == "answer"
    assert sync_test["type2"] == "mood"
    assert sync_test["remainingCount"] == 0


def test_f8_notes_store_client_id_and_client_ts(browser_page, live_server):
    """5. Kiểm tra notes store lưu trữ client_id và client_ts phục vụ giải quyết xung đột LWW."""
    browser_page.goto(live_server, wait_until="networkidle")

    notes_test = browser_page.evaluate(
        """async () => {
            const sampleNote = {
                id: 9999,
                subject_id: 1,
                title: "Ghi chú Offline LWW",
                content_md: "Nội dung ghi chú tạo offline",
                client_id: "client-note-uuid-001",
                client_ts: "2026-11-21T09:15:00Z"
            };

            await FocusDeckDB.put("notes", sampleNote);
            const retrieved = await FocusDeckDB.get("notes", 9999);
            const listBySubj = await FocusDeckDB.getNotes(1);

            // Dọn dẹp
            await FocusDeckDB.delete("notes", 9999);

            return {
                retrieved,
                inList: listBySubj.some(n => n.id === 9999)
            };
        }"""
    )

    assert notes_test["retrieved"] is not None
    assert notes_test["retrieved"]["client_id"] == "client-note-uuid-001"
    assert notes_test["retrieved"]["client_ts"] == "2026-11-21T09:15:00Z"
    assert notes_test["inList"] is True


def test_f8_offline_first_renders_from_indexeddb_and_escapes(browser_page, live_server):
    """6. Kiểm tra Offline-first: UI đọc từ IndexedDB và escape nội dung chống XSS."""
    browser_page.goto(live_server, wait_until="networkidle")

    # Nạp dữ liệu giả vào IndexedDB có chứa ký tự độc hại XSS
    browser_page.evaluate(
        """async () => {
            await FocusDeckDB.saveSubjects([
                {
                    id: 8888,
                    name: "<script>alert('xss')</script>Môn Bảo Mật",
                    description: "<b>bold</b> description",
                    icon: "🛡️",
                    color: "#10b981",
                    coverage_pct: 75,
                    due_review_count: 3
                }
            ]);
            await FocusDeckDB.saveNotes([
                {
                    id: 7777,
                    subject_id: 8888,
                    subject_name: "<script>xss</script>",
                    subject_icon: "🛡️",
                    title: "<img src=x onerror=alert(1)>Tiêu đề Note",
                    content_md: "### Nội dung <script>evil()</script>"
                }
            ]);
        }"""
    )

    # 1. Chặn API subjects để mô phỏng server offline
    browser_page.route("**/api/subjects*", lambda route: route.abort())
    try:
        browser_page.evaluate("async () => { await initApp(); }")
        browser_page.wait_for_selector(".subject-tile", timeout=5000)

        subject_cards_text = browser_page.locator(".subject-tile").all_text_contents()
        assert any("Môn Bảo Mật" in t for t in subject_cards_text)
        # Xác nhận không có script injection trong DOM
        script_injected = browser_page.locator(".subject-tile script").count()
        assert script_injected == 0
    finally:
        browser_page.unroute("**/api/subjects*")

    # 2. Chặn API notes để mô phỏng offline khi xem Notes
    browser_page.route("**/api/notes*", lambda route: route.abort())
    try:
        browser_page.evaluate("async () => { await switchTab('notes'); await loadNotes(); }")
        browser_page.wait_for_selector("#notesList", timeout=5000)

        notes_text = browser_page.locator("#notesList").all_text_contents()
        assert any("Tiêu đề Note" in t for t in notes_text)
        # Xác nhận thẻ img độc hại không bị parse thành thẻ img có onerror
        img_injected = browser_page.locator("#notesList img[onerror]").count()
        assert img_injected == 0
    finally:
        browser_page.unroute("**/api/notes*")
    assert img_injected == 0
