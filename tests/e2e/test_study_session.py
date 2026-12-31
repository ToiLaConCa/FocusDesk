"""Black-box E2E tests for study session state & IndexedDB integrity (docs/STUDY_SESSION.md)."""

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from conftest import pick_first_card
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer, settle

ROOT_DIR = Path(__file__).resolve().parents[2]

SAMPLE_DOC_A = (
    "# Sinh học tế bào\n\n"
    "Tế bào nhân thực có nhân hoàn chỉnh được bao bọc bởi màng nhân kép.\n"
    "Ti thể là bào quan tạo năng lượng ATP thông qua quá trình hô hấp tế bào.\n"
    "Lục lạp ở tế bào thực vật thực hiện quang hợp chuyển hóa quang năng thành hóa năng.\n"
    "Ribosome là nơi tổng hợp protein từ mRNA theo mã di truyền bộ ba.\n"
    "Mạng lưới nội chất hạt có gắn ribosome giúp tổng hợp và vận chuyển protein.\n"
    "Bộ máy Golgi tiếp nhận, biến đổi và đóng gói protein trước khi xuất bào.\n"
)

SAMPLE_DOC_B = (
    "# Vật lý cơ bản\n\n"
    "Định luật I Newton phát biểu vật giữ nguyên trạng thái đứng yên hoặc chuyển động thẳng đều.\n"
    "Gia tốc của vật cùng hướng với lực tác dụng và tỉ lệ nghịch với khối lượng.\n"
    "Động lượng của một vật bằng tích khối lượng và vận tốc của vật đó.\n"
    "Công cơ học bằng tích của lực tác dụng và quãng đường dịch chuyển theo phương lực.\n"
)


def _api_json(url: str, *, method: str = "GET", token: str | None = None, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _upload_doc(server_url: str, token: str, subj_id: int, filename: str, content: str) -> None:
    boundary = "----FocusDeckStudySessionBoundary"
    payload = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: text/plain\r\n\r\n"
    ).encode("utf-8") + content.encode("utf-8") + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(
        f"{server_url}/api/subjects/{subj_id}/documents",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        json.loads(resp.read().decode("utf-8"))


def _seed_user_and_subjects(server_url: str, subjects_spec: list[tuple[str, str, int]]) -> tuple[str, list[dict]]:
    """Seed user-0, mood, subjects, docs, and Day 0 sessions.

    subjects_spec: list of (subject_name, doc_content, question_count).
    Returns (token, [{"id": ..., "session": ..., "questions": ...}, ...]).
    """
    setup = _api_json(
        f"{server_url}/api/auth/setup",
        method="POST",
        body={"username": "user-0", "password": "SuperSecret12345!", "device_name": "StudyE2E"},
    )
    token = setup["token"]
    _api_json(f"{server_url}/api/mood", method="POST", token=token, body={"mood": "normal"})

    seeded = []
    for idx, (name, doc_content, q_count) in enumerate(subjects_spec):
        subj = _api_json(
            f"{server_url}/api/subjects",
            method="POST",
            token=token,
            body={"name": name, "description": "Study session E2E", "icon": "📘", "color": "#2F6B46"},
        )
        subj_id = subj["id"]
        _upload_doc(server_url, token, subj_id, f"doc_{idx}.txt", doc_content)
        started = _api_json(
            f"{server_url}/api/subjects/{subj_id}/sessions/start",
            method="POST",
            token=token,
            body={"count": q_count, "mood": "normal"},
        )
        assert len(started["questions"]) >= q_count, f"Expected >= {q_count} questions, got {len(started['questions'])}"
        seeded.append({
            "id": subj_id,
            "session": started["session"],
            "questions": started["questions"],
        })
    return token, seeded


def _open_authenticated_page(browser, server_url: str, token: str):
    context = browser.new_context(viewport={"width": 1280, "height": 800}, service_workers="block")
    page = context.new_page()
    page.goto(f"{server_url}/api/health")
    page.evaluate(
        """([t]) => {
            localStorage.setItem('auth_token', t);
            localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' }));
            localStorage.setItem('today_mood', 'normal');
        }""",
        [token],
    )
    with settle(page):
        page.goto(server_url, wait_until="load")
    page.wait_for_function("() => window.FocusDeckDB && typeof FocusDeckDB.getAll === 'function'")
    page.evaluate("async () => { await FocusDeckDB.init(); }")
    return context, page


def _abort_sync(page) -> None:
    page.route("**/api/sync/**", lambda route: route.abort())


def _launch_day(page, subject_id: int, day_number: int, mode: str = "quiz") -> None:
    page.evaluate("([s, d, m]) => launchDaySession(s, d, m)", [subject_id, day_number, mode])
    expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
    page.wait_for_function(
        "() => document.querySelector('#studyModal .modal-card').getAnimations().every(a => a.playState === 'finished')"
    )


def _close_arena_via_ui(page) -> None:
    page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
    expect(page.locator("#studyModal")).to_be_hidden(timeout=5000)


def _click_quiz_answer(page, idx: int, confidence: str = "sure") -> None:
    page.locator(f"#quizOptions [data-idx='{idx}']").click()
    conf_label = "Chắc chắn" if confidence == "sure" else "Đoán"
    conf_btn = page.locator("#quizConfidenceSeg button", has_text=conf_label)
    # Confidence step appears immediately when ask_confidence is enabled.
    try:
        conf_btn.wait_for(state="visible", timeout=500)
        conf_btn.click(timeout=1000)  # disabled when the choice kept from a failed save was sent at once
    except Exception:
        pass


def _answer_quiz_and_advance(page, idx: int, confidence: str = "sure") -> None:
    _click_quiz_answer(page, idx, confidence)
    expect(page.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)
    page.locator("#arenaNextBtn").click()


def _swipe_flashcard_right(page) -> None:
    card = page.locator("#flashcardEl")
    expect(card).to_be_visible(timeout=5000)
    box = card.bounding_box()
    assert box is not None
    cx = box["x"] + box["width"] * 0.5
    cy = box["y"] + box["height"] * 0.5
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx + max(140, box["width"] * 0.45), cy, steps=8)
    page.mouse.up()


def _wait_async(page, predicate: str, arg=None, timeout: int = 5000) -> None:
    """Poll an async predicate. wait_for_function treats the returned Promise as truthy and never waits."""
    deadline = time.monotonic() + timeout / 1000
    while not page.evaluate(predicate, arg):
        assert time.monotonic() < deadline, f"timed out: {predicate}"
        page.wait_for_timeout(50)


def _read_idb(page, store_name: str) -> list[dict]:
    return page.evaluate("(name) => FocusDeckDB.getAll(name)", store_name)


def _read_sync_queue(page) -> list[dict]:
    return sorted(_read_idb(page, "sync_queue"), key=lambda e: (e.get("seq") or 0, e.get("client_ts") or ""))


def _find_session_row(page, session_id: int) -> dict | None:
    rows = _read_idb(page, "sessions")
    for row in rows:
        if int(row["id"]) == int(session_id):
            return row
    return None


def _find_question_row(page, question_id: int) -> dict | None:
    return page.evaluate("(qid) => FocusDeckDB.get('questions', qid)", question_id)


def _hold_questions_tx(page) -> None:
    """Hold a readwrite IDB transaction on `questions` alive via repeated requests until released."""
    page.evaluate(
        """async () => {
            const db = await FocusDeckDB.open();
            await new Promise((resolve, reject) => {
                const tx = db.transaction("questions", "readwrite");
                const store = tx.objectStore("questions");
                let held = true;
                let started = false;
                let doneResolve;
                const donePromise = new Promise((r) => { doneResolve = r; });
                tx.oncomplete = () => doneResolve("complete");
                tx.onabort = () => doneResolve("abort");
                tx.onerror = () => doneResolve("error");
                window.__releaseQuestionsTx = () => {
                    held = false;
                    return donePromise;
                };
                function pump() {
                    const req = store.get(-999999);
                    req.onsuccess = () => {
                        if (!started) {
                            started = true;
                            resolve();
                        }
                        if (held) pump();
                    };
                    req.onerror = () => {
                        if (!started) reject(req.error);
                    };
                }
                pump();
            });
        }"""
    )


def _release_questions_tx(page) -> None:
    page.evaluate("() => window.__releaseQuestionsTx && window.__releaseQuestionsTx()")


def _install_store_quota_error(page, store_name: str) -> None:
    page.evaluate(
        """(targetStore) => {
            if (window.__idbPatchRestore) return;
            const origAdd = IDBObjectStore.prototype.add;
            const origPut = IDBObjectStore.prototype.put;
            IDBObjectStore.prototype.add = function (...args) {
                if (this.name === targetStore) {
                    throw new DOMException("QuotaExceededError", "QuotaExceededError");
                }
                return origAdd.apply(this, args);
            };
            IDBObjectStore.prototype.put = function (...args) {
                if (this.name === targetStore) {
                    throw new DOMException("QuotaExceededError", "QuotaExceededError");
                }
                return origPut.apply(this, args);
            };
            window.__idbPatchRestore = () => {
                IDBObjectStore.prototype.add = origAdd;
                IDBObjectStore.prototype.put = origPut;
                delete window.__idbPatchRestore;
            };
        }""",
        store_name,
    )


def _install_sync_queue_quota_error(page) -> None:
    _install_store_quota_error(page, "sync_queue")


def _remove_sync_queue_quota_error(page) -> None:
    page.evaluate("() => window.__idbPatchRestore && window.__idbPatchRestore()")


def _wait_for_failure_toast(page) -> str:
    """Wait until a toast other than the session-opening/saving-success banners is visible."""
    page.wait_for_function(
        """() => {
            const t = document.getElementById("toast");
            if (!t || t.classList.contains("hidden")) return false;
            const txt = (t.textContent || "").trim();
            if (!txt) return false;
            if (txt.includes("AI đang chuẩn bị")) return false;
            if (txt.startsWith("Đã sinh ")) return false;
            if (txt.startsWith("📚 Đang mở Day")) return false;
            if (txt === "Đã ghi, lịch ôn sẽ tính khi đồng bộ") return false;
            return true;
        }""",
        timeout=5000,
    )
    return page.locator("#toast").inner_text().strip()


# ---------------------------------------------------------------------------
# T1: Three regression tests that MUST FAIL on today's code
# ---------------------------------------------------------------------------


def test_bug_a_replay_completed_question_does_not_change_counts():
    """T1a: replaying an answered/completed question must not change correct_count or completed_questions."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        subj_id = seeded[0]["id"]
        sess_id = seeded[0]["session"]["id"]
        q1 = seeded[0]["questions"][0]
        q2 = seeded[0]["questions"][1]
        wrong_idx = (q1["correct_index"] + 1) % len(q1["options"])
        right_idx_2 = q2["correct_index"]

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            try:
                # Complete Day 0 online (Q1 wrong, Q2 right) and let sync flush to server.
                _launch_day(page, subj_id, 0)
                _answer_quiz_and_advance(page, wrong_idx)
                _answer_quiz_and_advance(page, right_idx_2)
                expect(page.locator("#arenaBody")).to_contain_text("PHIẾU KẾT QUẢ", timeout=5000)
                page.get_by_role("button", name="Về trang chủ").click()
                expect(page.locator("#studyModal")).to_be_hidden(timeout=5000)
                _wait_async(page, "async () => (await FocusDeckDB.getAll('sync_queue')).length === 0", timeout=10000)

                sess_before = _find_session_row(page, sess_id)
                assert sess_before is not None
                assert sess_before["status"] == "completed"
                assert sess_before["completed_questions"] == 2
                assert sess_before["correct_count"] == 1

                # Keep replay answer queued locally and replay Day 0 answering Q1 right.
                _abort_sync(page)
                _launch_day(page, subj_id, 0)
                _answer_quiz_and_advance(page, q1["correct_index"])

                queue = _read_idb(page, "sync_queue")
                assert len(queue) == 1
                assert int(queue[0]["payload"]["question_id"]) == int(q1["id"])

                sess_after = _find_session_row(page, sess_id)
                assert sess_after is not None
                assert sess_after["status"] == "completed"
                assert sess_after["completed_questions"] == 2
                assert sess_after["correct_count"] == 1
            finally:
                context.close()
                browser.close()


def test_bug_b_failed_save_last_question_keeps_session_incomplete_and_answerable():
    """T1b: failed save of the last question leaves the session not completed and the card answerable."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        subj_id = seeded[0]["id"]
        sess_id = seeded[0]["session"]["id"]

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            try:
                _abort_sync(page)
                _launch_day(page, subj_id, 0)
                _answer_quiz_and_advance(page, seeded[0]["questions"][0]["correct_index"])
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/2")
                assert len(_read_idb(page, "sync_queue")) == 1
                assert _find_session_row(page, sess_id)["completed_questions"] == 1

                # Fail the save of the last question at IndexedDB level.
                _install_sync_queue_quota_error(page)
                _click_quiz_answer(page, seeded[0]["questions"][1]["correct_index"])

                # Wait until either the session wrongly completes (bug) or failure toast + card re-enables.
                _wait_async(
                    page,
                    """async (sid) => {
                        const rows = await FocusDeckDB.getAll("sessions");
                        const s = rows.find((r) => Number(r.id) === Number(sid));
                        if (s && s.status === "completed") return true;
                        const opt = document.querySelector("#quizOptions [data-idx='1']");
                        const t = document.getElementById("toast");
                        return Boolean(opt && !opt.disabled && t && !t.classList.contains("hidden"));
                    }""",
                    arg=sess_id,
                    timeout=5000,
                )

                sess_after_fail = _find_session_row(page, sess_id)
                assert sess_after_fail["status"] != "completed"
                assert sess_after_fail["completed_questions"] == 1
                assert len(_read_idb(page, "sync_queue")) == 1
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/2")
                expect(page.locator("#quizOptions [data-idx='1']")).to_be_enabled()

                # Remove the fault and verify the last card can still be answered and completed.
                _remove_sync_queue_quota_error(page)
                _answer_quiz_and_advance(page, seeded[0]["questions"][1]["correct_index"])
                expect(page.locator("#arenaBody")).to_contain_text("PHIẾU KẾT QUẢ", timeout=5000)

                sess_done = _find_session_row(page, sess_id)
                assert sess_done["status"] == "completed"
                assert sess_done["completed_questions"] == 2
                assert len(_read_idb(page, "sync_queue")) == 2
            finally:
                context.close()
                browser.close()


def test_bug_c_slow_save_close_and_open_other_subject_leaves_second_untouched():
    """T1c: slow save then close + open another subject's day leaves second session row and screen untouched."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(
            srv.url,
            [("Sinh học", SAMPLE_DOC_A, 2), ("Vật lý", SAMPLE_DOC_B, 2)],
        )
        subj_a, subj_b = seeded[0], seeded[1]

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            try:
                _abort_sync(page)
                _launch_day(page, subj_a["id"], 0)
                _hold_questions_tx(page)
                _click_quiz_answer(page, 0)

                _close_arena_via_ui(page)
                _launch_day(page, subj_b["id"], 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
                stem_b = page.locator("#arenaBody .quiz-question").inner_text()

                _release_questions_tx(page)
                _wait_async(page, "async () => (await FocusDeckDB.getAll('sync_queue')).length >= 1", timeout=5000)
                # Allow any queued UI/session callbacks from Subject A to flush.
                page.wait_for_timeout(150)

                sess_a = _find_session_row(page, subj_a["session"]["id"])
                sess_b = _find_session_row(page, subj_b["session"]["id"])
                assert sess_a["completed_questions"] == 1
                assert sess_b["completed_questions"] == 0
                assert sess_b["correct_count"] == 0
                assert sess_b["status"] == "active"

                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
                expect(page.locator("#arenaBody .quiz-question")).to_have_text(stem_b)
                assert page.locator("#quizFeedback .feedback-box").count() == 0
                expect(page.locator("#quizOptions [data-idx='0']")).to_be_enabled()
            finally:
                context.close()
                browser.close()


# ---------------------------------------------------------------------------
# T2: Report race with rejected swipe save + delayed failed save on other day
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("report_finishes_first", [True, False], ids=["report_before_reject", "report_after_reject"])
def test_t2_report_and_rejected_swipe_save(report_finishes_first: bool):
    """T2: report finishing before or after a rejected swipe save keeps card answerable and yields 1 event on retry."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        subj_id = seeded[0]["id"]
        q1_id = int(seeded[0]["questions"][0]["id"])

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            held_reports = []

            def handle_report(route):
                held_reports.append(route)

            try:
                _abort_sync(page)
                _launch_day(page, subj_id, 0, mode="flashcard")
                pick_first_card(page)
                page.locator("#flashcardEl").click()
                expect(page.locator("#flashcardEl")).to_have_class(re.compile(r"\bflipped\b"))

                _hold_questions_tx(page)
                _install_sync_queue_quota_error(page)
                _swipe_flashcard_right(page)
                # Wait past the 180ms swipe animation timer so submit is in-flight behind the questions lock.
                page.wait_for_timeout(260)

                page.route("**/api/questions/drop", handle_report)
                page.locator("#arenaReportBtn").click()
                page.wait_for_function("() => true")
                deadline = time.monotonic() + 5.0
                while not held_reports and time.monotonic() < deadline:
                    page.wait_for_timeout(25)
                assert len(held_reports) == 1

                if report_finishes_first:
                    held_reports[0].fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({"ok": True, "question_id": q1_id, "reported": True}),
                    )
                    page.wait_for_timeout(150)
                    _release_questions_tx(page)
                else:
                    _release_questions_tx(page)
                    page.wait_for_timeout(200)
                    held_reports[0].fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({"ok": True, "question_id": q1_id, "reported": True}),
                    )

                # A reported card does not count until it is answered after all.
                expect(page.locator("#arenaCounter")).to_have_text("0/1 đã nhớ")
                assert _read_idb(page, "sync_queue") == []
                q1_row = _find_question_row(page, q1_id)
                assert int(q1_row.get("is_reported") or 0) == 1

                _remove_sync_queue_quota_error(page)
                _swipe_flashcard_right(page)
                expect(page.locator("#arenaCounter")).to_have_text("1/2 đã nhớ", timeout=5000)
                queue = _read_idb(page, "sync_queue")
                assert len(queue) == 1
                assert int(queue[0]["payload"]["question_id"]) == q1_id
            finally:
                context.close()
                browser.close()


def test_t2_delayed_failed_save_while_another_day_on_screen():
    """T2: delayed failed save arriving while another day's card is on screen leaves that card answerable once."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(
            srv.url,
            [("Sinh học", SAMPLE_DOC_A, 2), ("Vật lý", SAMPLE_DOC_B, 2)],
        )
        subj_a, subj_b = seeded[0], seeded[1]
        q_b1_id = int(subj_b["questions"][0]["id"])

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            try:
                _abort_sync(page)
                _launch_day(page, subj_a["id"], 0)
                _hold_questions_tx(page)
                _install_sync_queue_quota_error(page)
                _click_quiz_answer(page, 0)

                _close_arena_via_ui(page)
                _launch_day(page, subj_b["id"], 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")

                _release_questions_tx(page)
                _wait_for_failure_toast(page)
                _remove_sync_queue_quota_error(page)

                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
                expect(page.locator("#quizOptions [data-idx='0']")).to_be_enabled()
                assert _read_idb(page, "sync_queue") == []
                assert _find_session_row(page, subj_b["session"]["id"])["completed_questions"] == 0

                # Answer Subject B card 1 and try clicking a second option immediately.
                _click_quiz_answer(page, 0)
                opt1 = page.locator("#quizOptions [data-idx='1']").bounding_box()
                if opt1:
                    page.mouse.click(opt1["x"] + opt1["width"] / 2, opt1["y"] + opt1["height"] / 2)
                expect(page.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)

                queue = _read_idb(page, "sync_queue")
                assert len(queue) == 1
                assert int(queue[0]["payload"]["question_id"]) == q_b1_id
                assert _find_session_row(page, subj_b["session"]["id"])["completed_questions"] == 1
                expect(page.locator("#quizOptions [data-idx='1']")).to_be_disabled()
            finally:
                context.close()
                browser.close()


# ---------------------------------------------------------------------------
# T3: Duplicate input guards (double click, double swipe, swipe + button)
# ---------------------------------------------------------------------------


def test_t3_double_click_double_swipe_and_swipe_plus_button():
    """T3: double click, double swipe, swipe + button on one card each produce exactly one event."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 4)])
        subj_id = seeded[0]["id"]
        qs = seeded[0]["questions"]

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            try:
                _abort_sync(page)
                _launch_day(page, subj_id, 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/4")
                expect(page.locator("#toast")).to_be_hidden(timeout=6500)

                # 1. Double click in Quiz mode (on confidence button if shown, else option button).
                _hold_questions_tx(page)
                opt0 = page.locator(f"#quizOptions [data-idx='{qs[0]['correct_index']}']")
                opt0.click()
                conf_btn = page.locator("#quizConfidenceSeg button", has_text="Chắc chắn")
                try:
                    conf_btn.wait_for(state="visible", timeout=500)
                    conf_btn.scroll_into_view_if_needed()
                    box = conf_btn.bounding_box()
                except Exception:
                    opt0.scroll_into_view_if_needed()
                    box = opt0.bounding_box()
                assert box is not None
                bx, by = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                page.mouse.click(bx, by)
                page.mouse.click(bx, by)
                _release_questions_tx(page)
                expect(page.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)
                _close_arena_via_ui(page)

                # 2. Double ArrowRight, double swipe, and swipe+ArrowLeft in Flashcard mode during slow save.
                _launch_day(page, subj_id, 0, mode="flashcard")
                pick_first_card(page)
                page.locator("#flashcardEl").click()
                _hold_questions_tx(page)
                page.locator("#flashcardEl").press("ArrowRight")
                page.locator("#flashcardEl").press("ArrowRight")
                _release_questions_tx(page)
                expect(page.locator("#arenaCounter")).to_have_text("1/4 đã nhớ", timeout=5000)

                # 3. Double swipe on Flashcard (pointer drag + immediate ArrowRight twice).
                page.locator("#flashcardEl").click()
                _hold_questions_tx(page)
                _swipe_flashcard_right(page)
                page.keyboard.press("ArrowRight")
                page.keyboard.press("ArrowRight")
                page.wait_for_timeout(360)
                _release_questions_tx(page)
                expect(page.locator("#arenaCounter")).to_have_text("2/4 đã nhớ", timeout=5000)

                # 4. Swipe left + immediate ArrowRight on Flashcard during slow save.
                expect(page.locator("#toast")).to_be_hidden(timeout=6500)
                page.locator("#flashcardEl").click()
                _hold_questions_tx(page)
                _swipe_flashcard_right(page)
                page.keyboard.press("ArrowLeft")
                page.wait_for_timeout(360)
                _release_questions_tx(page)
                expect(page.locator("#arenaCounter")).to_have_text("3/4 đã nhớ", timeout=5000)

                # One event for the quiz answer, then one per card; the day opened again starts with its first question.
                queue = _read_sync_queue(page)
                qids = [int(ev["payload"]["question_id"]) for ev in queue]
                assert qids == [int(qs[i]["id"]) for i in (0, 0, 1, 2)]
            finally:
                context.close()
                browser.close()


# ---------------------------------------------------------------------------
# T4: Mode switch, close, open another day during slow save (succeed & fail)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("action", ["close", "open_other_day"])
@pytest.mark.parametrize("should_fail", [False, True], ids=["succeed", "fail"])
def test_t4_action_during_slow_save(action: str, should_fail: bool):
    """T4: close and open another day during a slow save that succeeds or fails."""
    specs = [("Sinh học", SAMPLE_DOC_A, 2)]
    if action == "open_other_day":
        specs.append(("Vật lý", SAMPLE_DOC_B, 2))

    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, specs)
        subj_a = seeded[0]
        subj_b = seeded[1] if len(seeded) > 1 else None
        q1_id = int(subj_a["questions"][0]["id"])
        sess_a_id = int(subj_a["session"]["id"])

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            try:
                _abort_sync(page)
                _launch_day(page, subj_a["id"], 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")

                _hold_questions_tx(page)
                if should_fail:
                    _install_sync_queue_quota_error(page)

                _click_quiz_answer(page, subj_a["questions"][0]["correct_index"])

                if action == "close":
                    _close_arena_via_ui(page)
                elif action == "open_other_day":
                    _close_arena_via_ui(page)
                    _launch_day(page, subj_b["id"], 0)
                    expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")

                _release_questions_tx(page)

                if should_fail:
                    _wait_for_failure_toast(page)
                    _remove_sync_queue_quota_error(page)

                    assert _read_idb(page, "sync_queue") == []
                    assert _find_session_row(page, sess_a_id)["completed_questions"] == 0
                    q1_row = _find_question_row(page, q1_id)
                    assert not q1_row.get("last_result")
                    assert int(q1_row.get("wrong_count") or 0) == 0

                    if action == "open_other_day":
                        assert _find_session_row(page, subj_b["session"]["id"])["completed_questions"] == 0
                        expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
                        _close_arena_via_ui(page)

                    # Reopen Day 0 offline and confirm Q1 is still unanswered.
                    page.route("**/api/subjects/*/sessions/start", lambda r: r.abort())
                    _launch_day(page, subj_a["id"], 0)
                    expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
                    expect(page.locator("#arenaBody .quiz-question")).to_have_text(subj_a["questions"][0]["question"])
                    expect(page.locator("#quizOptions [data-idx='0']")).to_be_enabled()
                else:
                    _wait_async(page, "async () => (await FocusDeckDB.getAll('sync_queue')).length === 1", timeout=5000)
                    queue = _read_idb(page, "sync_queue")
                    assert int(queue[0]["payload"]["question_id"]) == q1_id
                    assert _find_session_row(page, sess_a_id)["completed_questions"] == 1
                    q1_row = _find_question_row(page, q1_id)
                    assert q1_row.get("last_result") in (0, 1, "correct", "wrong")

                    if action == "open_other_day":
                        assert _find_session_row(page, subj_b["session"]["id"])["completed_questions"] == 0
                        expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
                        expect(page.locator("#arenaBody .quiz-question")).to_have_text(subj_b["questions"][0]["question"])
                        _close_arena_via_ui(page)

                    # Offline reopen of Subject A Day 0 skips answered Q1 and shows Q2.
                    page.route("**/api/subjects/*/sessions/start", lambda r: r.abort())
                    _launch_day(page, subj_a["id"], 0)
                    expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")
                    expect(page.locator("#arenaBody .quiz-question")).to_have_text(subj_a["questions"][1]["question"])
            finally:
                context.close()
                browser.close()


# ---------------------------------------------------------------------------
# T5: Duplicate question in one session, wrong then right, sync + offline reopen
# ---------------------------------------------------------------------------


def test_t5_same_question_twice_wrong_then_right_sync_and_offline_reopen():
    """T5: same question twice in one session (wrong then right) -> 2 events, counted once as wrong everywhere."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        subj_id = seeded[0]["id"]
        sess_id = int(seeded[0]["session"]["id"])
        q1, q2 = seeded[0]["questions"][0], seeded[0]["questions"][1]

        def dup_start_route(route):
            resp = route.fetch()
            body = resp.json()
            if body.get("questions"):
                first = body["questions"][0]
                body["questions"] = [first, dict(first)]
            route.fulfill(
                status=resp.status,
                content_type="application/json",
                body=json.dumps(body),
            )

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            try:
                _abort_sync(page)
                page.route(f"**/api/subjects/{subj_id}/sessions/start", dup_start_route)
                _launch_day(page, subj_id, 0, mode="flashcard")
                pick_first_card(page)
                expect(page.locator("#arenaCounter")).to_have_text("0/2 đã nhớ")

                page.locator("#flashcardEl").click()
                page.locator("#flashcardEl").press("ArrowLeft")
                page.wait_for_function("() => state.arena.index === 1", timeout=5000)
                page.locator("#flashcardEl").click()
                page.locator("#flashcardEl").press("ArrowRight")
                page.wait_for_function("() => state.arena.index === 2", timeout=5000)
                page.locator("#flashcardEl").click()
                page.locator("#flashcardEl").press("ArrowRight")  # the retry of the wrong card
                expect(page.locator("#arenaBody")).to_contain_text("Đọc xong 2 thẻ", timeout=5000)

                queue = _read_sync_queue(page)
                assert len(queue) == 3
                assert [int(ev["payload"]["question_id"]) for ev in queue] == [int(q1["id"])] * 3
                assert int(queue[0]["payload"]["quality"]) == 1
                assert int(queue[1]["payload"]["quality"]) >= 3

                sess_local = _find_session_row(page, sess_id)
                assert sess_local["completed_questions"] == 1
                assert sess_local["correct_count"] == 0
                assert sess_local["status"] == "active"

                # Real sync to server.
                page.unroute("**/api/sync/**")
                page.unroute(f"**/api/subjects/{subj_id}/sessions/start")
                _close_arena_via_ui(page)
                expect(page.locator("#studyModal")).to_be_hidden(timeout=5000)
                _wait_async(page, "async () => (await FocusDeckDB.getAll('sync_queue')).length === 0", timeout=10000)

                path_data = _api_json(f"{srv.url}/api/subjects/{subj_id}/path", token=token)
                server_sess = next(s for s in path_data["sessions"] if int(s["id"]) == sess_id)
                assert server_sess["completed_questions"] == 1
                assert server_sess["correct_count"] == 0
                assert server_sess["status"] == "active"

                # Offline reopen keeps the exact same counts and presents only Q2.
                _abort_sync(page)
                page.route(f"**/api/subjects/{subj_id}/sessions/start", lambda r: r.abort())
                _launch_day(page, subj_id, 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")
                expect(page.locator("#arenaBody .quiz-question")).to_have_text(q2["question"])
                sess_reopen = _find_session_row(page, sess_id)
                assert sess_reopen["completed_questions"] == 1
                assert sess_reopen["correct_count"] == 0
                assert sess_reopen["status"] == "active"
            finally:
                context.close()
                browser.close()


@pytest.mark.parametrize("report_finishes_first", [True, False], ids=["report_before_reject", "report_after_reject"])
def test_report_with_rejected_save_shows_unsaved_toast(report_finishes_first: bool):
    """Finding 1: accepted report + save rejected since send shows one toast mentioning both."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        subj_id = seeded[0]["id"]
        q1_id = int(seeded[0]["questions"][0]["id"])

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            held_reports = []

            def handle_report(route):
                held_reports.append(route)

            try:
                _abort_sync(page)
                _launch_day(page, subj_id, 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")

                _hold_questions_tx(page)
                _install_sync_queue_quota_error(page)
                _click_quiz_answer(page, 0)
                expect(page.locator("#quizOptions [data-idx='0']")).to_be_disabled(timeout=5000)

                page.route("**/api/questions/drop", handle_report)
                page.locator("#arenaReportBtn").click()
                deadline = time.monotonic() + 5.0
                while not held_reports and time.monotonic() < deadline:
                    page.wait_for_timeout(25)
                assert len(held_reports) == 1

                if report_finishes_first:
                    held_reports[0].fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({"ok": True, "question_id": q1_id, "reported": True}),
                    )
                    page.wait_for_timeout(150)
                    _release_questions_tx(page)
                    _wait_async(
                        page,
                        "async (qid) => { const r = await FocusDeckDB.get('questions', qid); return Boolean(r && Number(r.is_reported) === 1); }",
                        arg=q1_id,
                        timeout=5000,
                    )
                else:
                    _release_questions_tx(page)
                    _wait_async(
                        page,
                        "() => { const opt = document.querySelector(\"#quizOptions [data-idx='0']\"); return Boolean(opt && !opt.disabled); }",
                        timeout=5000,
                    )
                    held_reports[0].fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({"ok": True, "question_id": q1_id, "reported": True}),
                    )

                expect(page.locator("#quizOptions [data-idx='0']")).to_be_enabled(timeout=5000)
                # The reported question does not count until it is answered after all.
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")
                expect(page.locator("#toast")).to_be_visible(timeout=5000)

                toast_text = page.locator("#toast").inner_text().strip()
                assert "đã bỏ câu hỏi" in toast_text.lower()
                assert "chưa được lưu" in toast_text.lower() or "không thể lưu" in toast_text.lower()
                assert "trả lời lại" in toast_text.lower()
                assert _read_idb(page, "sync_queue") == []
            finally:
                context.close()
                browser.close()


def test_a_late_report_reply_leaves_the_next_question_to_be_reported():
    """Finding 2: the reply to an earlier report neither moves the lesson nor blocks the button of the question on screen."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        subj_id = seeded[0]["id"]
        q1_id = int(seeded[0]["questions"][0]["id"])
        q2_id = int(seeded[0]["questions"][1]["id"])

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            held_reports = []

            def handle_report(route):
                held_reports.append(route)

            try:
                _abort_sync(page)
                _launch_day(page, subj_id, 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")

                page.route("**/api/questions/drop", handle_report)
                page.locator("#arenaReportBtn").click()
                deadline = time.monotonic() + 5.0
                while len(held_reports) < 1 and time.monotonic() < deadline:
                    page.wait_for_timeout(25)
                assert len(held_reports) == 1
                assert held_reports[0].request.post_data_json == {"ids": [q1_id]}


                _answer_quiz_and_advance(page, seeded[0]["questions"][0]["correct_index"])
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/2", timeout=5000)

                held_reports[0].fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"ok": True, "question_id": q1_id, "reported": True}),
                )
                _wait_async(
                    page,
                    """async (qid) => {
                        const row = await FocusDeckDB.get('questions', qid);
                        const btn = document.getElementById('arenaReportBtn');
                        return Boolean(row && Number(row.is_reported) === 1 && btn && !btn.disabled);
                    }""",
                    arg=q1_id,
                    timeout=5000,
                )

                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/2")
                page.locator("#arenaReportBtn").click()
                deadline = time.monotonic() + 5.0
                while len(held_reports) < 2 and time.monotonic() < deadline:
                    page.wait_for_timeout(25)
                assert len(held_reports) == 2
                assert held_reports[1].request.post_data_json == {"ids": [q2_id]}

                held_reports[1].fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"ok": True, "question_id": q2_id, "reported": True}),
                )
                _wait_async(
                    page,
                    "async (qid) => { const r = await FocusDeckDB.get('questions', qid); return Boolean(r && Number(r.is_reported) === 1); }",
                    arg=q2_id,
                    timeout=5000,
                )
            finally:
                context.close()
                browser.close()


# ---------------------------------------------------------------------------
# ss-r3: R7/R8 reportArenaQuestion & R4 reopen/daylock regression tests (a-e)
# ---------------------------------------------------------------------------


def test_r3_a_report_dismiss_swipe_reply_during_animation():
    """a: send report, dismiss dialog, swipe, fulfil reply during animation -> no early advance, 1 advance, 1 event."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3)])
        subj_id = seeded[0]["id"]
        q1_id = int(seeded[0]["questions"][0]["id"])

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            held_reports = []

            def handle_report(route):
                held_reports.append(route)

            try:
                _abort_sync(page)
                _launch_day(page, subj_id, 0, mode="flashcard")
                pick_first_card(page)
                page.locator("#flashcardEl").click()
                expect(page.locator("#flashcardEl")).to_have_class(re.compile(r"\bflipped\b"))

                page.route("**/api/questions/drop", handle_report)
                page.locator("#arenaReportBtn").click()
                deadline = time.monotonic() + 5.0
                while not held_reports and time.monotonic() < deadline:
                    page.wait_for_timeout(25)
                assert len(held_reports) == 1


                # Record exact pointerup timestamp and when the next card is drawn.
                page.evaluate(
                    """() => {
                        window.__swipeStartMs = null;
                        window.__cardChanges = [];
                        const card = document.getElementById("flashcardEl");
                        card.addEventListener("pointerup", () => {
                            window.__swipeStartMs = performance.now();
                        }, { once: true });
                        new MutationObserver(() => {
                            const now = performance.now();
                            window.__cardChanges.push(window.__swipeStartMs == null ? null : now - window.__swipeStartMs);
                        }).observe(document.getElementById("arenaBody"), { childList: true });
                    }"""
                )

                _swipe_flashcard_right(page)
                # Fulfil the report reply immediately during the 180ms swipe animation.
                held_reports[0].fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"ok": True, "question_id": q1_id, "reported": True}),
                )

                expect(page.locator("#arenaCounter")).to_have_text("1/3 đã nhớ", timeout=5000)
                _wait_async(
                    page,
                    "async (qid) => { const r = await FocusDeckDB.get('questions', qid); return Boolean(r && Number(r.is_reported) === 1); }",
                    arg=q1_id,
                    timeout=5000,
                )
                page.wait_for_timeout(250)

                expect(page.locator("#arenaCounter")).to_have_text("1/3 đã nhớ")
                changes = page.evaluate("() => window.__cardChanges")
                assert len(changes) == 1
                assert changes[0] is not None and changes[0] >= 170

                queue = _read_sync_queue(page)
                assert len(queue) == 1
                assert int(queue[0]["payload"]["question_id"]) == q1_id
            finally:
                context.close()
                browser.close()


def test_r3_b_report_real_server_idb_put_fails_then_sync_recovers():
    """b: real server accepts report, IDB questions put fails -> honest toast; remove fault & real sync -> is_reported=1."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        subj_id = seeded[0]["id"]
        q1_id = int(seeded[0]["questions"][0]["id"])

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            try:
                _abort_sync(page)
                _launch_day(page, subj_id, 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")

                _install_store_quota_error(page, "questions")
                page.locator("#arenaReportBtn").click()

                expect(page.locator("#toast")).to_be_visible(timeout=5000)
                toast_lower = page.locator("#toast").inner_text().strip().lower()
                assert "đã bỏ câu hỏi" in toast_lower
                assert ("chưa thể lưu" in toast_lower) or ("không thể lưu" in toast_lower)

                q1_row = _find_question_row(page, q1_id)
                assert int(q1_row.get("is_reported") or 0) == 0
                assert _read_idb(page, "sync_queue") == []
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")

                _remove_sync_queue_quota_error(page)
                page.unroute("**/api/sync/**")
                page.evaluate("() => FocusDeckSync.sync(true)")
                _wait_async(
                    page,
                    "async (qid) => { const r = await FocusDeckDB.get('questions', qid); return Boolean(r && Number(r.is_reported) === 1); }",
                    arg=q1_id,
                    timeout=10000,
                )
                assert int(_find_question_row(page, q1_id).get("is_reported") or 0) == 1
            finally:
                context.close()
                browser.close()


def test_r3_c_report_sent_open_quiz_then_answer_then_reply_keeps_feedback():
    """c: report sent on open quiz card, then answer, then report reply -> feedback stays until next is pressed."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        subj_id = seeded[0]["id"]
        q1_id = int(seeded[0]["questions"][0]["id"])

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            held_reports = []

            def handle_report(route):
                held_reports.append(route)

            try:
                _abort_sync(page)
                _launch_day(page, subj_id, 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")

                page.route("**/api/questions/drop", handle_report)
                page.locator("#arenaReportBtn").click()
                deadline = time.monotonic() + 5.0
                while not held_reports and time.monotonic() < deadline:
                    page.wait_for_timeout(25)
                assert len(held_reports) == 1


                _click_quiz_answer(page, seeded[0]["questions"][0]["correct_index"])
                expect(page.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)

                held_reports[0].fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"ok": True, "question_id": q1_id, "reported": True}),
                )
                _wait_async(
                    page,
                    "async (qid) => { const r = await FocusDeckDB.get('questions', qid); return Boolean(r && Number(r.is_reported) === 1); }",
                    arg=q1_id,
                    timeout=5000,
                )
                page.wait_for_timeout(150)

                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
                expect(page.locator("#quizFeedback .feedback-box")).to_be_visible()

                page.locator("#arenaNextBtn").click()
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/2", timeout=5000)
            finally:
                context.close()
                browser.close()


def test_r3_d_stale_server_row_reopen_offline_does_not_complete_early():
    """d: save A offline on 3-q day, stale 0/3 server row overwrites, reopen offline, answer B -> not completed while C unanswered."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3)])
        subj_id = seeded[0]["id"]
        sess_id = int(seeded[0]["session"]["id"])
        q3 = seeded[0]["questions"][2]

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            try:
                _abort_sync(page)
                _launch_day(page, subj_id, 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/3")

                _answer_quiz_and_advance(page, seeded[0]["questions"][0]["correct_index"])
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/3")
                _close_arena_via_ui(page)

                assert _find_session_row(page, sess_id)["completed_questions"] == 1

                # The Path page brings the server's stale 0/3 row while the answer is still queued: the count stays.
                with page.expect_response(lambda r: r.url.endswith(f"/api/subjects/{subj_id}/path")) as path:
                    page.locator(".nav-item[data-tab='path']").click()
                stale = next(r for r in path.value.json()["sessions"] if int(r["id"]) == sess_id)
                assert stale["completed_questions"] == 0
                page.evaluate("(row) => FocusDeckDB.saveSessions([row])", stale)
                assert _find_session_row(page, sess_id)["completed_questions"] == 1
                # Even a stale row that got into the store must not finish the day early.
                page.evaluate("(row) => FocusDeckDB.put('sessions', row)", stale)

                # Reopen Day 0 offline and answer B (Q2); C (Q3) remains unanswered.
                page.route("**/api/subjects/*/sessions/start", lambda r: r.abort())
                page.route("**/api/subjects/*/path", lambda r: r.abort())
                _launch_day(page, subj_id, 0)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")

                _answer_quiz_and_advance(page, seeded[0]["questions"][1]["correct_index"])
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/2", timeout=5000)
                expect(page.locator("#arenaBody .quiz-question")).to_have_text(q3["question"])
                assert "PHIẾU KẾT QUẢ" not in page.locator("#arenaBody").inner_text()

                sess_after = _find_session_row(page, sess_id)
                assert sess_after["status"] != "completed"
                assert sess_after["completed_questions"] == 2
                assert len(_read_idb(page, "sync_queue")) == 2
            finally:
                context.close()
                browser.close()


def test_r3_e_free_flashcard_rating_on_locked_day_card_adds_no_count():
    """e: a free flashcard rating on a card of a locked day adds nothing to that day's count."""
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        subj_id = seeded[0]["id"]
        sess0_id = int(seeded[0]["session"]["id"])
        locked_sess_id = sess0_id + 1000
        q1_id = int(seeded[0]["questions"][1]["id"])

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context, page = _open_authenticated_page(browser, srv.url, token)
            try:
                _abort_sync(page)
                _launch_day(page, subj_id, 0)
                _close_arena_via_ui(page)

                # Seed a locked Day 1 session row and bind Q1 to it while Day 0 remains active (0/2).
                page.evaluate(
                    """async ([subjId, lockedSessId, q1Id]) => {
                        await FocusDeckDB.saveSessions([{
                            id: lockedSessId,
                            subject_id: subjId,
                            day_number: 1,
                            total_questions: 1,
                            completed_questions: 0,
                            correct_count: 0,
                            status: "active",
                        }]);
                        const q1 = await FocusDeckDB.get("questions", q1Id);
                        await FocusDeckDB.put("questions", { ...q1, session_id: lockedSessId });
                    }""",
                    [subj_id, locked_sess_id, q1_id],
                )

                page.route("**/api/subjects/*/flashcards", lambda r: r.abort())
                page.evaluate("(sid) => startFreeFlashcards(sid)", subj_id)
                expect(page.locator("#studyModal")).to_be_visible(timeout=5000)
                pick_first_card(page)

                for expected_after in ("1/2 đã nhớ", None):
                    expect(page.locator("#flashcardEl")).to_be_visible(timeout=5000)
                    page.locator("#flashcardEl").click()
                    expect(page.locator("#flashcardEl")).to_have_class(re.compile(r"\bflipped\b"))
                    _swipe_flashcard_right(page)
                    if expected_after:
                        expect(page.locator("#arenaCounter")).to_have_text(expected_after, timeout=5000)

                expect(page.locator("#arenaBody")).to_contain_text("Đọc xong 2 thẻ", timeout=5000)
                _wait_async(page, "async () => (await FocusDeckDB.getAll('sync_queue')).length === 2", timeout=5000)

                locked_row = _find_session_row(page, locked_sess_id)
                assert locked_row is not None
                assert locked_row["completed_questions"] == 0
                assert locked_row["correct_count"] == 0
                assert locked_row["status"] == "active"
                counted_locked = page.evaluate("(sid) => FocusDeckDB.get('meta', 'counted:' + sid)", locked_sess_id)
                assert counted_locked is None
            finally:
                context.close()
                browser.close()
