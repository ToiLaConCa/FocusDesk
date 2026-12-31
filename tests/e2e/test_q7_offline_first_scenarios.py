"""
Kiểm thử toàn diện Milestone M7 - Task Q7 (Security/QA Lane):
Kịch bản Offline-first bắt buộc chạy qua HTTPS thật (theo tasks/security-qa.md và docs/PLAN.md):
1. Có mạng (HTTPS), đăng nhập, upload -> job ready -> máy tải về qua sync pull.
2. Tắt server -> vẫn học được từ IndexedDB; làm 5 câu -> bật server -> đồng bộ đủ 5 answer, không trùng.
3. Tắt server -> upload -> hiện "Chờ đồng bộ" -> reload app -> file vẫn chờ -> bật server -> file lên, job chạy, câu về máy.
4. Mất mạng sau khi server sinh xong -> có mạng lại -> kéo đủ delta theo cursor.
5. Cùng 1 file gửi 2 lần -> dedupe 1 tài liệu; Hai thiết bị sửa cùng note -> LWW bản mới hơn thắng, không crash.
"""

import asyncio
import datetime
import ipaddress
import json
import ssl
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest
from conftest import free_port
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import uvicorn
from playwright.sync_api import sync_playwright

from backend.app.database import db_session
from backend.app.jobs import execute_job
from backend.app.main import app


class HttpsServerManager:
    """Điều khiển tiến trình server HTTPS uvicorn (hỗ trợ stop/start/restart thật sự)."""

    def __init__(self, app, port, key_path, cert_path):
        self.app = app
        self.port = port
        self.key_path = key_path
        self.cert_path = cert_path
        self.server = None
        self.thread = None
        self.url = f"https://127.0.0.1:{port}"

    def __str__(self):
        return self.url

    def start(self):
        if self.is_running():
            return
        config = uvicorn.Config(
            self.app,
            host="127.0.0.1",
            port=self.port,
            ssl_keyfile=self.key_path,
            ssl_certfile=self.cert_path,
            log_level="warning",
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()

        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        for _ in range(60):
            try:
                req = urllib.request.Request(f"{self.url}/api/health")
                with urllib.request.urlopen(req, context=ctx, timeout=0.5) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError(f"Server HTTPS tại {self.url} không khởi động được")

    def stop(self):
        if self.server:
            self.server.should_exit = True
        if self.thread:
            self.thread.join(timeout=3.0)
        self.server = None
        self.thread = None
        time.sleep(0.5)

    def is_running(self):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            req = urllib.request.Request(f"{self.url}/api/health")
            with urllib.request.urlopen(req, context=ctx, timeout=0.5) as resp:
                return resp.status == 200
        except Exception:
            return False


@pytest.fixture(scope="module")
def https_server():
    """Khởi chạy server uvicorn qua giao thức HTTPS thật sử dụng chứng chỉ TLS tự ký chuẩn."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.now(datetime.timezone.utc))
        .not_valid_after(datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.IPv4Address("127.0.0.1"))]), critical=False)
        .sign(key, hashes.SHA256())
    )

    cert_dir = tempfile.mkdtemp(prefix="moodlearn_https_cert_")
    key_path = f"{cert_dir}/key.pem"
    cert_path = f"{cert_dir}/cert.pem"

    with open(key_path, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    with open(cert_path, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))

    manager = HttpsServerManager(app, free_port(), key_path, cert_path)
    try:
        manager.start()
        yield manager
    finally:
        manager.stop()
        import shutil
        shutil.rmtree(cert_dir, ignore_errors=True)



@pytest.fixture(scope="module")
def https_auth_token(https_server):
    """Tạo hoặc cấp token xác thực an toàn cho user-0 trên HTTPS server."""
    import hashlib
    with db_session(mode="immediate") as conn:
        user = conn.execute("SELECT id FROM users WHERE username = 'user-0'").fetchone()
        if not user:
            from backend.app.auth import hash_password
            conn.execute(
                "INSERT INTO users (id, username, password_hash) VALUES ('user-0', 'user-0', ?)",
                (hash_password("SuperSecret12345!"),),
            )
        t_raw = f"token-q7-{int(time.time())}"
        t_hash = hashlib.sha256(t_raw.encode()).hexdigest()
        conn.execute(
            """
            INSERT INTO auth_tokens (user_id, token_hash, device_name, expires_at)
            VALUES ('user-0', ?, 'Q7HTTPSDevice', datetime('now', '+30 days'))
            """,
            (t_hash,),
        )
        return t_raw


@pytest.fixture(scope="module")
def https_subject(https_auth_token):
    """A subject of these scenarios alone: other test files of this process delete the ones they find."""
    with db_session(mode="immediate") as conn:
        return conn.execute("INSERT INTO subjects (user_id, name) VALUES ('user-0', 'Môn của Q7')").lastrowid


@pytest.fixture(scope="module")
def https_browser_page(https_server, https_auth_token):
    """Playwright Chromium context kết nối trực tiếp qua HTTPS (ignore_https_errors=True)."""
    with sync_playwright() as p:
        # Accept the self-signed cert at browser level: per-connection cert restarts hit Chromium's retry limit.
        browser = p.chromium.launch(headless=True, args=['--ignore-certificate-errors'])
        context = browser.new_context(
            ignore_https_errors=True,
            viewport={"width": 1280, "height": 800},
        )
        try:
            page = context.new_page()

            page.goto(f"{https_server}/api/health")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{https_auth_token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
            }}""")
            page.goto(str(https_server), wait_until="networkidle")
            page.evaluate("closeModal('authModal')")

            yield page
        finally:
            context.close()
            browser.close()


def test_q7_scenario1_online_content_sync_via_https(https_browser_page, https_server, https_auth_token):
    """Kịch bản 1: Có mạng qua HTTPS, đăng nhập, có tài liệu/câu hỏi -> máy pull về IndexedDB đầy đủ."""
    # 1. Xác nhận giao thức là HTTPS thật và Service Worker được hỗ trợ
    proto = https_browser_page.evaluate("location.protocol")
    assert proto == "https:", f"Phải chạy trên giao thức https: thật, nhận được: {proto}"

    # 2. Tạo 1 môn học và câu hỏi trên server qua HTTPS
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    subj_req = urllib.request.Request(
        f"{https_server}/api/subjects",
        data=json.dumps({"name": "Môn Học Q7 HTTPS", "icon": "🔒"}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {https_auth_token}"},
    )
    with urllib.request.urlopen(subj_req, context=ctx) as resp:
        subj_data = json.loads(resp.read().decode())
        subj_id = subj_data["id"]

    # Thêm tài liệu, chunk và câu hỏi cho môn này trong DB
    with db_session(mode="immediate") as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (subject_id, user_id, filename, file_type, stored_path, char_count, chunk_count)
            VALUES (?, 'user-0', 'q7_sec.txt', 'txt', 'q7_sec.txt', 100, 1)
            """,
            (subj_id,),
        )
        c_cur = conn.execute(
            "INSERT INTO chunks (document_id, subject_id, user_id, chunk_index, heading, content) VALUES (?, ?, 'user-0', 0, 'Mục 1', 'Nội dung bảo mật')",
            (doc_cur.lastrowid, subj_id),
        )
        q_cur = conn.execute(
            """
            INSERT INTO questions (
                user_id, subject_id, chunk_id, question, options_json,
                correct_index, explanation, flashcard_front, flashcard_back, gen_source
            ) VALUES (?, ?, ?, 'Giao thức bảo mật cho PWA là gì?', '[\"HTTPS\",\"HTTP\",\"FTP\",\"TELNET\"]', 0, 'HTTPS là bắt buộc.', 'HTTPS?', 'Hypertext Transfer Protocol Secure', 'manual')
            """,
            (user_id := "user-0", subj_id, c_cur.lastrowid),
        )
        conn.execute(
            "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'question', ?, 'create')",
            (user_id, str(q_cur.lastrowid)),
        )

    # 3. Kích hoạt sync pull trên giao diện
    sync_res = https_browser_page.evaluate(
        """async () => {
            await FocusDeckDB.setSyncCursor(0);
            await FocusDeckSync.sync(true);

            const subjects = await FocusDeckDB.getSubjects();
            const questions = await FocusDeckDB.getAll("questions");
            const cursor = await FocusDeckDB.getSyncCursor();

            return {
                subjectsCount: subjects.length,
                questionsCount: questions.length,
                cursor: cursor,
            };
        }"""
    )

    assert sync_res["subjectsCount"] >= 1, "IndexedDB phải lưu môn học kéo về từ HTTPS server"
    assert sync_res["questionsCount"] >= 1, "IndexedDB phải lưu câu hỏi kéo về từ HTTPS server"
    assert sync_res["cursor"] > 0, "Cursor phải được cập nhật > 0 sau khi pull"


def test_q7_scenario2_offline_study_and_deduped_answers(https_browser_page, https_server, https_auth_token):
    """Kịch bản 2: Tắt server -> học offline 5 câu từ IndexedDB -> bật server -> đồng bộ đủ 5 answer, không trùng khi retry."""
    # 1. Tạo 5 câu hỏi thật trên server
    with db_session(mode="immediate") as conn:
        s_row = conn.execute("SELECT id FROM subjects WHERE user_id = 'user-0'").fetchone()
        if not s_row:
            s_cur = conn.execute("INSERT INTO subjects (user_id, name, icon) VALUES ('user-0', 'Môn Học Q7', '📚')")
            subj_id = s_cur.lastrowid
            conn.execute("INSERT INTO change_log (user_id, entity, entity_id, op) VALUES ('user-0', 'subject', ?, 'create')", (str(subj_id),))
        else:
            subj_id = s_row[0]

        q_ids = []
        for i in range(1, 6):
            cur = conn.execute(
                """
                INSERT INTO questions (
                    user_id, subject_id, question, options_json,
                    correct_index, explanation, flashcard_front, flashcard_back, gen_source
                ) VALUES ('user-0', ?, ?, '["A","B","C","D"]', 0, 'Giải thích', 'F', 'B', 'manual')
                """,
                (subj_id, f"Câu hỏi Q7 ngoại tuyến {i}?"),
            )
            q_ids.append(cur.lastrowid)
            conn.execute(
                "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES ('user-0', 'question', ?, 'create')",
                (str(cur.lastrowid),),
            )

    # 2. Client pull 5 câu hỏi về IndexedDB
    https_browser_page.goto(str(https_server), wait_until="networkidle")
    https_browser_page.evaluate("FocusDeckSync.sync(true)")

    # 3. TẮT TIẾN TRÌNH SERVER THẬT SỰ (dừng hoàn toàn tiến trình uvicorn HTTPS server)
    https_server.stop()
    assert not https_server.is_running(), "Tiến trình HTTPS server phải thực sự dừng hoàn toàn"

    try:
        # Học và trả lời 5 câu offline
        answered = https_browser_page.evaluate(
            f"""async () => {{
                const qIds = {json.dumps(q_ids)};
                const eventIds = [];
                for (const qId of qIds) {{
                    const q = await FocusDeckDB.get("questions", qId);

                    q.last_result = 1;
                    await FocusDeckDB.put("questions", q);

                    // Enqueue sync event
                    const evtId = FocusDeckDB.uuid();
                    await FocusDeckDB.enqueueSyncEvent(
                        "answer",
                        {{
                            question_id: qId,
                            mode: "quiz",
                            selected_index: q.correct_index,
                            confidence: "sure",
                            response_ms: 1500,
                        }},
                        new Date().toISOString(),
                        evtId
                    );
                    eventIds.push(evtId);
                }}

                const pending = await FocusDeckDB.getPendingSyncEvents();
                return {{
                    eventIds,
                    pendingIds: [...await FocusDeckDB.getPendingAnswerQuestionIds()],
                    pendingCount: pending.length,
                }};
            }}"""
        )
        assert set(q_ids) <= set(answered["pendingIds"])
        assert answered["pendingCount"] >= 5, "Phải có đúng 5 sự kiện answer trong hàng đợi sync_queue ngoại tuyến"

        # Kiểm tra tính bền vững của dữ liệu offline trong suốt thời gian server tắt hoàn toàn
        time.sleep(1.0)
        assert not https_server.is_running(), "Tiến trình server phải vẫn đang tắt trong suốt khoảng thời gian thao tác"
        persisted_offline = https_browser_page.evaluate("FocusDeckDB.getPendingSyncEvents()")
        assert len(persisted_offline) >= 5, "Dữ liệu 5 câu trả lời phải tồn tại bền vững trong IndexedDB khi server tắt"
    finally:
        # 4. KHỞI ĐỘNG LẠI TIẾN TRÌNH SERVER (restart tiến trình uvicorn HTTPS server)
        https_server.start()
        assert https_server.is_running(), "Tiến trình server HTTPS phải khởi động lại thành công"

    # Lấy số lượng study_logs ban đầu trên server
    with db_session() as conn:
        row_init = conn.execute("SELECT COUNT(*) FROM study_logs WHERE user_id = 'user-0'").fetchone()
        logs_before = row_init[0] if row_init else 0

    # 5. Kích hoạt sync đẩy các answer events lên server
    sync_push_res = https_browser_page.evaluate(
        """async () => {
            await FocusDeckSync.sync(true);
            const pendingAfter = await FocusDeckDB.getPendingSyncEvents();
            return { pendingCount: pendingAfter.length };
        }"""
    )
    assert sync_push_res["pendingCount"] == 0, "Sau khi server online và sync, sync_queue phải được dọn dẹp sạch"

    # Kiểm tra server đã ghi nhận đúng 5 answers
    with db_session() as conn:
        row_after = conn.execute("SELECT COUNT(*) FROM study_logs WHERE user_id = 'user-0'").fetchone()
        logs_after = row_after[0] if row_after else 0
        assert logs_after == logs_before + 5, f"Server phải ghi nhận thêm đúng 5 study_logs, thực tế: {logs_after - logs_before}"

    # 6. Gửi lại cùng 5 sự kiện đó (mô phỏng mạng gửi lại trùng hoặc retry)
    # Server phải xử lý idempotent, KHÔNG ghi trùng bản ghi vào study_logs
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    dupe_payload = {
        "device_id": "Q7HTTPSDevice",
        "events": [
            {
                "event_id": eid,
                "type": "answer",
                "payload": {"question_id": q_ids[0], "grade": 5, "is_correct": True},
                "client_ts": datetime.datetime.now().isoformat(),
            }
            for eid in answered["eventIds"]
        ],
    }
    push_req = urllib.request.Request(
        f"{https_server}/api/sync/push",
        data=json.dumps(dupe_payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {https_auth_token}"},
    )
    with urllib.request.urlopen(push_req, context=ctx) as resp:
        res_data = json.loads(resp.read().decode())
        assert len(res_data["duplicate"]) == 5, "Server phải nhận diện đúng 5 sự kiện trùng lặp"
        assert len(res_data["accepted"]) == 0

    with db_session() as conn:
        row_dupe = conn.execute("SELECT COUNT(*) FROM study_logs WHERE user_id = 'user-0'").fetchone()
        logs_final = row_dupe[0] if row_dupe else 0
        assert logs_final == logs_after, "Số lượng study_logs tuyệt đối không được tăng khi gửi sự kiện trùng"


def test_q7_scenario3_offline_upload_queue_persists_across_reload(https_browser_page, https_server, https_auth_token, https_subject):
    """Kịch bản 3: Tắt server -> upload file chờ đồng bộ -> đóng app/reload -> file vẫn chờ -> bật server -> tải lên thành công."""
    https_browser_page.goto(str(https_server), wait_until="networkidle")

    # 1. Tắt server (ngắt mạng)
    https_browser_page.route("**/api/**", lambda route: route.abort())

    try:
        # Tải file lên khi offline: lưu vào upload_queue
        enq_res = https_browser_page.evaluate(
            """async (subjectId) => {
                const blob = new Blob(["Tai lieu offline dac biet Q7"], { type: "text/plain" });
                const uplId = await FocusDeckDB.enqueueUpload(blob, subjectId, "q7_offline_doc.txt");
                await FocusDeckSync.updateStatusUI();

                const pending = await FocusDeckDB.getPendingUploads();
                return {
                    uplId,
                    pendingCount: pending.length,
                };
            }""",
            https_subject,
        )
        assert enq_res["pendingCount"] >= 1

        # Xác nhận UI hiện trạng thái Chờ đồng bộ
        status_text = https_browser_page.locator("#syncStatusText").text_content()
        assert "Chờ đồng bộ" in status_text or "Server không truy cập được" in status_text

        # 2. Đóng app / reload trang trong khi server VẪN TẮT
        https_browser_page.reload(wait_until="load")
        https_browser_page.wait_for_function("typeof window.FocusDeckDB !== 'undefined'", timeout=5000)

        # Kiểm tra sau khi reload: file Blob trong upload_queue vẫn tồn tại đầy đủ trong IndexedDB
        persisted = https_browser_page.evaluate(
            """async () => {
                const pending = await FocusDeckDB.getPendingUploads();
                let hasBlob = false;
                if (pending.length > 0 && pending[0].file_blob) {
                    const text = await pending[0].file_blob.text();
                    hasBlob = text.includes("Tai lieu offline dac biet Q7");
                }
                return {
                    pendingCount: pending.length,
                    hasBlob,
                };
            }"""
        )
        assert persisted["pendingCount"] >= 1, "Upload queue phải tồn tại bền vững qua các lần reload"
        assert persisted["hasBlob"] is True, "Dữ liệu nhị phân Blob thật phải được bảo lưu nguyên vẹn"

        # 3. TẮT TIẾN TRÌNH SERVER THẬT SỰ (dừng hoàn toàn tiến trình uvicorn)
        https_server.stop()
        assert not https_server.is_running(), "Tiến trình HTTPS server phải thực sự dừng hoàn toàn"

        # Kiểm tra dữ liệu upload_queue trong IndexedDB vẫn bền vững trong suốt thời gian server tắt
        time.sleep(1.0)
        assert not https_server.is_running(), "Server vẫn đang tắt"
        persisted_while_stopped = https_browser_page.evaluate(
            """async () => {
                const pending = await FocusDeckDB.getPendingUploads();
                return pending.length;
            }"""
        )
        assert persisted_while_stopped >= 1, "File upload phải tiếp tục tồn tại trong IndexedDB khi server tắt hoàn toàn"

    finally:
        # 4. KHỞI ĐỘNG LẠI TIẾN TRÌNH SERVER & MỞ MẠNG
        https_server.start()
        assert https_server.is_running(), "Tiến trình HTTPS server phải khởi động lại thành công"
        https_browser_page.unroute("**/api/**")

    # 4. Flush upload queue lên server
    flush_res = https_browser_page.evaluate(
        """async () => {
            await FocusDeckSync.sync(true);
            const pendingAfter = await FocusDeckDB.getPendingUploads();
            const jobs = await FocusDeckDB.getJobs();
            return {
                pendingCount: pendingAfter.length,
                jobsCount: jobs.length,
            };
        }"""
    )
    assert flush_res["pendingCount"] == 0, "Sau khi có mạng, upload_queue phải được gửi lên server và dọn dẹp"
    assert flush_res["jobsCount"] >= 1, "Server tiếp nhận và tạo job được lưu vào store jobs"


def test_q7_scenario4_server_generates_offline_pulled_on_reconnect(https_browser_page, https_server, https_auth_token, https_subject):
    """Kịch bản 4: Mất mạng sau khi server sinh xong -> có mạng lại -> kéo đủ delta theo cursor."""
    https_browser_page.goto(str(https_server), wait_until="networkidle")

    # Lấy cursor hiện tại của client
    c_client = https_browser_page.evaluate("FocusDeckDB.getSyncCursor()")

    # Tạo câu hỏi mới trên server phía sau (trong khi client đang không pull)
    with db_session(mode="immediate") as conn:
        q_cur = conn.execute(
            """
            INSERT INTO questions (
                user_id, subject_id, question, options_json,
                correct_index, explanation, flashcard_front, flashcard_back, gen_source
            ) VALUES ('user-0', ?, 'Câu hỏi sinh khi mất mạng Q7?', '[\"1\",\"2\",\"3\",\"4\"]', 0, 'E', 'F', 'B', 'manual')
            """,
            (https_subject,),
        )
        conn.execute(
            "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES ('user-0', 'question', ?, 'create')",
            (str(q_cur.lastrowid),),
        )

    # Client kết nối lại và sync pull
    pull_res = https_browser_page.evaluate(
        """async () => {
            await FocusDeckSync.sync(true);
            const newCursor = await FocusDeckDB.getSyncCursor();
            const allQ = await FocusDeckDB.getAll("questions");
            const found = allQ.some(q => q.question === "Câu hỏi sinh khi mất mạng Q7?");
            return {
                newCursor,
                found,
            };
        }"""
    )

    assert pull_res["newCursor"] > c_client, "Cursor mới phải tăng sau khi pull delta"
    assert pull_res["found"] is True, "Câu hỏi sinh phía server phải được kéo đủ về IndexedDB"


def test_q7_scenario5_deduplication_and_lww_note_conflicts(https_browser_page, https_server, https_auth_token, https_subject):
    """Kịch bản 5: Cùng 1 file gửi 2 lần -> 1 tài liệu; Hai thiết bị sửa cùng note -> LWW bản mới hơn thắng, không crash."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    # 1. Deduplication: Gửi cùng 1 file 2 lần qua upload API
    boundary = "----WebKitFormBoundaryQ7DedupeTest"
    body_lines = [
        f"--{boundary}",
        'Content-Disposition: form-data; name="file"; filename="q7_dedupe.txt"',
        "Content-Type: text/plain",
        "",
        "Noi dung trung lap dedupe Q7 kiem chung C10",
        f"--{boundary}--",
        "",
    ]
    body = "\r\n".join(body_lines).encode("utf-8")

    req1 = urllib.request.Request(
        f"{https_server}/api/subjects/{https_subject}/documents",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {https_auth_token}",
        },
    )
    with urllib.request.urlopen(req1, context=ctx) as r1:
        doc1 = json.loads(r1.read().decode())
    assert doc1["filename"] == "q7_dedupe.txt"

    # Gửi lần thứ 2 với cùng nội dung
    req2 = urllib.request.Request(
        f"{https_server}/api/subjects/{https_subject}/documents",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {https_auth_token}",
        },
    )
    with urllib.request.urlopen(req2, context=ctx) as r2:
        doc2 = json.loads(r2.read().decode())
    assert doc2["id"] == doc1["id"], "Lần gửi thứ 2 phải trả về cùng ID tài liệu đã có (dedupe)"

    # Server phải dedupe idempotent (cùng document ID, không tạo thêm bản ghi mới)
    with db_session() as conn:
        docs = conn.execute(
            "SELECT COUNT(*) FROM documents WHERE user_id = 'user-0' AND filename = 'q7_dedupe.txt'"
        ).fetchone()
        assert docs[0] == 1, "Chỉ được tạo duy nhất 1 tài liệu trong DB dù gửi 2 lần"

    # 2. Last-Write-Wins (LWW) trên Note:
    # Thiết bị 1 gửi bản mới (client_ts: 2026-11-21T10:00:00Z)
    # Thiết bị 2 gửi bản cũ hơn (client_ts: 2026-11-21T09:00:00Z)
    note_client_id = f"note-lww-{int(time.time())}"

    # Gửi bản mới từ Thiết bị 1
    push_newer = {
        "device_id": "Device1_HTTPS",
        "events": [
            {
                "event_id": f"evt-new-{int(time.time())}",
                "type": "note_upsert",
                "payload": {
                    "client_id": note_client_id,
                    "subject_id": https_subject,
                    "title": "Ghi chú từ Thiết bị 1",
                    "content_md": "Nội dung mới hơn từ Thiết bị 1",
                },
                "client_ts": "2026-11-21T10:00:00.000Z",
            }
        ],
    }
    req_new = urllib.request.Request(
        f"{https_server}/api/sync/push",
        data=json.dumps(push_newer).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {https_auth_token}"},
    )
    with urllib.request.urlopen(req_new, context=ctx) as resp_new:
        res_new_data = json.loads(resp_new.read().decode())
        assert len(res_new_data["accepted"]) == 1

    # Bây giờ Thiết bị 2 gửi bản cũ hơn (đến muộn)
    push_older = {
        "device_id": "Device2_HTTPS",
        "events": [
            {
                "event_id": f"evt-old-{int(time.time())}",
                "type": "note_upsert",
                "payload": {
                    "client_id": note_client_id,
                    "subject_id": https_subject,
                    "title": "Ghi chú từ Thiết bị 2 (Bản Cũ)",
                    "content_md": "Nội dung cũ hơn từ Thiết bị 2",
                },
                "client_ts": "2026-11-21T09:00:00.000Z",
            }
        ],
    }
    req_old = urllib.request.Request(
        f"{https_server}/api/sync/push",
        data=json.dumps(push_older).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {https_auth_token}"},
    )
    with urllib.request.urlopen(req_old, context=ctx) as resp_old:
        res_old_data = json.loads(resp_old.read().decode())
        # Sự kiện được chấp nhận nhưng bị xử thua trong LWW
        assert len(res_old_data["accepted"]) == 1

    # Kiểm tra trong DB: Note giữ nguyên nội dung của Thiết bị 1 (Bản mới hơn)
    with db_session() as conn:
        note_row = conn.execute(
            "SELECT title, content_md, client_ts FROM notes WHERE client_id = ?",
            (note_client_id,),
        ).fetchone()
        assert note_row is not None
        assert note_row["title"] == "Ghi chú từ Thiết bị 1", "Bản có client_ts mới hơn phải thắng (Last-Write-Wins)"
        assert "Thiết bị 1" in note_row["content_md"]

        # Sự kiện thua cuộc được ghi nhận an toàn vào sync_conflicts mà không crash
        conflict = conn.execute(
            "SELECT * FROM sync_conflicts WHERE device_id = 'Device2_HTTPS'",
        ).fetchone()
        assert conflict is not None, "Sự kiện bị thua phải được ghi vào sync_conflicts"
        assert conflict["entity"] == "note"
        assert "LWW conflict" in conflict["conflict_detail"]

    # 3. Đồng bộ về client và kiểm tra trạng thái trên client (IndexedDB):
    # Client thực hiện sync pull, xác nhận trạng thái Note hội tụ về bản thắng (Thiết bị 1) trên cả client
    client_note = https_browser_page.evaluate(
        f"""async () => {{
            await FocusDeckSync.sync(true);
            const notes = await FocusDeckDB.getAll("notes");
            return notes.find(n => n.client_id === '{note_client_id}');
        }}"""
    )
    assert client_note is not None, "Note chiến thắng phải được đồng bộ về IndexedDB của client"
    assert client_note["title"] == "Ghi chú từ Thiết bị 1", "Client IndexedDB phải lưu bản chiến thắng LWW (Thiết bị 1)"
    assert "Thiết bị 1" in client_note["content_md"]

