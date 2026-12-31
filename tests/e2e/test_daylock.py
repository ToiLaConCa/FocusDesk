"""E2E tests for Path UI Day Lock (online & offline cached data, tap reason)."""

import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from conftest import STATIONS_UP, answer_quiz
from playwright.sync_api import expect, sync_playwright

from tests.e2e.test_core_loop import IsolatedServer

ROOT_DIR = Path(__file__).resolve().parents[2]
SHOTS_DIR = ROOT_DIR / ".shots"


def _save_failure_shot(page, name: str) -> None:
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = int(time.time())
    shot_path = SHOTS_DIR / f"{name}_{ts}.png"
    page.screenshot(path=str(shot_path), full_page=True)
    shots = sorted(SHOTS_DIR.glob(f"{name}_*.png"), key=lambda p: p.stat().st_mtime)
    for old in shots[:-3]:
        old.unlink(missing_ok=True)


def _api_json(url: str, *, method: str = "GET", token: str | None = None, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def test_path_ui_daylock_online_and_offline_390px(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "1")  # days made ahead come from /prefetch, a route of the AI mode
    with IsolatedServer() as srv:
        # 1. Setup user, subject, document, Day 0 (active) + prefetched Day 1 & Day 2 via API
        setup = _api_json(
            f"{srv.url}/api/auth/setup",
            method="POST",
            body={"username": "user-0", "password": "SuperSecret12345!", "device_name": "DayLockE2E"},
        )
        token = setup["token"]
        subj = _api_json(
            f"{srv.url}/api/subjects",
            method="POST",
            token=token,
            body={"name": "Kiến trúc máy tính", "icon": "🖥️", "color": "#2F6B46"},
        )
        subj_id = subj["id"]

        doc_path = Path(srv.tmp_dir) / "arch.md"
        doc_path.write_text(
            "# Chương 1\n"
            "Bộ xử lý trung tâm CPU gồm khối điều khiển CU và khối số học logic ALU.\n"
            "Thanh ghi lưu trữ tạm thời các toán hạng và địa chỉ lệnh đang thực thi.\n"
            "Bộ nhớ đệm cache giúp giảm độ trễ truy xuất dữ liệu từ RAM chính.\n"
            "Pipeline chia chu kỳ lệnh thành các công đoạn nạp, giải mã và thực thi.\n",
            encoding="utf-8",
        )

        # Seed doc + chunks + Day 0 + prefetch Day 1 & Day 2 via helper subprocess against srv.tmp_dir
        seed_code = f"""
import os, asyncio
os.environ['DATA_DIR'] = {srv.tmp_dir!r}
os.environ['AI_PROVIDER'] = 'offline'
from backend.app.database import db_session
with db_session(mode='immediate') as conn:
    doc_id = conn.execute(
        "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count) VALUES ('user-0', ?, 'arch.md', ?, 'md', 250, 2)",
        ({subj_id}, {str(doc_path)!r})
    ).lastrowid
    conn.execute(
        "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 0, 'Chương 1', 'CPU', 'Bộ xử lý trung tâm CPU gồm khối điều khiển CU và khối số học logic ALU.')",
        ({subj_id}, doc_id)
    )
    conn.execute(
        "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 1, 'Chương 2', 'Cache', 'Bộ nhớ đệm cache giúp giảm độ trễ truy xuất dữ liệu từ RAM chính.')",
        ({subj_id}, doc_id)
    )
"""
        subprocess.run([sys.executable, "-c", seed_code], cwd=str(ROOT_DIR), check=True)

        day0 = _api_json(
            f"{srv.url}/api/subjects/{subj_id}/sessions/start",
            method="POST",
            token=token,
            body={"count": 2},
        )
        assert day0["session"]["day_number"] == 0
        pf = _api_json(
            f"{srv.url}/api/subjects/{subj_id}/prefetch",
            method="POST",
            token=token,
            body={"days_ahead": 2},
        )
        run_pf = f"""
import os, asyncio
os.environ['DATA_DIR'] = {srv.tmp_dir!r}
os.environ['AI_PROVIDER'] = 'offline'
from backend.app.jobs import execute_job
asyncio.run(execute_job({pf['job_id']!r}))
"""
        subprocess.run([sys.executable, "-c", run_pf], cwd=str(ROOT_DIR), check=True)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 390, "height": 844})
            page = context.new_page()
            console_errors = []
            page_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on("console", lambda msg: msg.type == "error" and console_errors.append(msg.text))

            try:
                page.goto(f"{srv.url}/api/health")
                page.evaluate(f"""() => {{
                    localStorage.setItem('auth_token', '{token}');
                    localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                }}""")
                page.goto(srv.url, wait_until="networkidle")
                page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")

                # Sync once so IndexedDB caches subjects, sessions, and prefetched questions
                page.evaluate("async () => { if (window.FocusDeckSync) await FocusDeckSync.sync(true); }")

                # Open Path tab online
                page.locator('.nav-item[data-tab="path"]').click()
                expect(page.locator("#page-path")).to_be_visible()
                expect(page.locator("#railMap")).to_be_visible()

                # Stage 1 is now; Stages 2 & 3 are locked
                stage1 = page.locator('#railMap .rail-node[data-stage="1"]')
                stage2 = page.locator('#railMap .rail-node[data-stage="2"]')
                stage3 = page.locator('#railMap .rail-node[data-stage="3"]')
                expect(stage1).to_have_class(re.compile(r"\bnow\b"))
                expect(stage2).to_have_class(re.compile(r"\block\b"))
                expect(stage3).to_have_class(re.compile(r"\block\b"))
                expect(stage2).to_be_disabled()
                expect(stage3).to_be_disabled()

                # Tap locked Stage 2 -> stays closed, shows short reason toast
                page.wait_for_function(STATIONS_UP)
                stage2.click(force=True)
                expect(page.locator("#studyModal")).to_be_hidden()
                expect(page.locator("#toast")).to_be_visible()
                expect(page.locator("#toast")).to_contain_text("Chặng này mở vào ngày học sau.")

                # 2. Switch offline -> reload/re-open Path -> same lock rule applies from cached data
                context.set_offline(True)
                page.evaluate("loadPathPage()")
                expect(page.locator("#railMap")).to_be_visible()
                expect(page.locator('#railMap .rail-node[data-stage="2"]')).to_have_class(re.compile(r"\block\b"))

                # Tap locked Stage 2 offline -> cannot start, short reason shown
                page.wait_for_function(STATIONS_UP)
                page.locator('#railMap .rail-node[data-stage="2"]').click(force=True)
                expect(page.locator("#studyModal")).to_be_hidden()
                expect(page.locator("#toast")).to_contain_text("Chặng này mở vào ngày học sau.")

                # Open Stage 1 (Day 0) offline and finish all questions
                page.locator('#railMap .rail-node[data-stage="1"]').click()
                expect(page.locator("#railPop")).to_have_attribute("data-lesson", "0")
                page.locator("#railPop .rail-pop-quiz").click()
                expect(page.locator("#studyModal")).to_be_visible(timeout=10000)

                total_q = int(page.locator("#arenaCounter").inner_text().split("/")[1])
                for _ in range(total_q):
                    correct_idx = page.evaluate("() => Number(state.arena.questions[state.arena.index].correct_index)")
                    answer_quiz(page, correct_idx)
                    page.locator("#arenaNextBtn").click()

                expect(page.locator("#arenaBody")).to_contain_text("PHIẾU KẾT QUẢ", timeout=10000)
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(page.locator("#studyModal")).to_be_hidden()

                # Still offline: first unfinished lesson is now Day 1, and Stage 1 opens Day 1!
                page.locator("#nextDayBtn").click()
                expect(page.locator("#railPop")).to_have_attribute("data-lesson", "1")
                page.locator("#railPop .rail-pop-quiz").click()
                expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(page.locator("#studyModal")).to_be_hidden()

                # Completed Day 0 stays reviewable offline
                page.evaluate(f"launchDaySession({subj_id}, 0)")
                expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()

                assert page_errors == [], f"Uncaught page errors: {page_errors}"
                # Note: offline fetch logs net::ERR_FAILED in console when context.set_offline(True),
                # so check zero pageerrors (and zero console errors while online).
            except Exception:
                _save_failure_shot(page, "daylock_fail")
                raise
            finally:
                context.close()
                browser.close()


def test_offline_reopen_unfinished_and_gap_390px(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "1")  # the same
    with IsolatedServer() as srv:
        setup = _api_json(
            f"{srv.url}/api/auth/setup",
            method="POST",
            body={"username": "user-0", "password": "SuperSecret12345!", "device_name": "DayLockReopenE2E"},
        )
        token = setup["token"]
        subj = _api_json(
            f"{srv.url}/api/subjects",
            method="POST",
            token=token,
            body={"name": "Cơ sở dữ liệu", "icon": "🗄️", "color": "#2F6B46"},
        )
        subj_id = subj["id"]

        doc_path = Path(srv.tmp_dir) / "db.md"
        doc_path.write_text(
            "# Chương 1\n"
            "Khóa chính xác định duy nhất mỗi bản ghi trong bảng quan hệ.\n"
            "Chuẩn hóa dữ liệu giúp giảm dư thừa và dị thường cập nhật.\n",
            encoding="utf-8",
        )
        seed_code = f"""
import os
os.environ['DATA_DIR'] = {srv.tmp_dir!r}
os.environ['AI_PROVIDER'] = 'offline'
from backend.app.database import db_session
with db_session(mode='immediate') as conn:
    doc_id = conn.execute(
        "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count) VALUES ('user-0', ?, 'db.md', ?, 'md', 200, 2)",
        ({subj_id}, {str(doc_path)!r})
    ).lastrowid
    conn.execute(
        "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 0, 'Chương 1', 'Key', 'Khóa chính xác định duy nhất mỗi bản ghi trong bảng quan hệ.')",
        ({subj_id}, doc_id)
    )
    conn.execute(
        "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 1, 'Chương 2', 'Norm', 'Chuẩn hóa dữ liệu giúp giảm dư thừa và dị thường cập nhật.')",
        ({subj_id}, doc_id)
    )
"""
        subprocess.run([sys.executable, "-c", seed_code], cwd=str(ROOT_DIR), check=True)

        # Complete Day 0 and mark its 2 questions due
        day0 = _api_json(
            f"{srv.url}/api/subjects/{subj_id}/sessions/start",
            method="POST",
            token=token,
            body={"count": 2},
        )
        for q in day0["questions"]:
            _api_json(
                f"{srv.url}/api/questions/{q['id']}/answer",
                method="POST",
                token=token,
                body={"mode": "quiz", "selected_index": q["correct_index"], "session_id": day0["session"]["id"]},
            )
        mark_due = f"""
import os
os.environ['DATA_DIR'] = {srv.tmp_dir!r}
from backend.app.database import db_session
with db_session(mode='immediate') as conn:
    conn.execute("UPDATE questions SET next_review_date = '2000-01-01' WHERE subject_id = ?", ({subj_id},))
"""
        subprocess.run([sys.executable, "-c", mark_due], cwd=str(ROOT_DIR), check=True)

        # Start Day 1 (2 due + 2 new = 4 questions) and prefetch Day 2
        day1 = _api_json(
            f"{srv.url}/api/subjects/{subj_id}/sessions/start",
            method="POST",
            token=token,
            body={"count": 2},
        )
        assert day1["session"]["total_questions"] == 4
        pf = _api_json(
            f"{srv.url}/api/subjects/{subj_id}/prefetch",
            method="POST",
            token=token,
            body={"days_ahead": 1},
        )
        run_pf = f"""
import os, asyncio
os.environ['DATA_DIR'] = {srv.tmp_dir!r}
os.environ['AI_PROVIDER'] = 'offline'
from backend.app.jobs import execute_job
asyncio.run(execute_job({pf['job_id']!r}))
"""
        subprocess.run([sys.executable, "-c", run_pf], cwd=str(ROOT_DIR), check=True)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 390, "height": 844})
            page = context.new_page()
            page_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            try:
                page.goto(f"{srv.url}/api/health")
                page.evaluate(f"""() => {{
                    localStorage.setItem('auth_token', '{token}');
                    localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                }}""")
                page.goto(srv.url, wait_until="networkidle")
                page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
                page.evaluate("async () => { if (window.FocusDeckSync) await FocusDeckSync.sync(true); }")

                # Verify daylock.js resolves gap (Days 0 & 2 completed, 1 missing -> 1)
                gap_check = page.evaluate("""() => {
                    const sess = [{day_number: 0, status: 'completed'}, {day_number: 2, status: 'completed'}];
                    return {
                        target: FocusDeskDayLock.resolveTargetDay(sess, null),
                        access: FocusDeskDayLock.checkDayAccess(sess, null),
                    };
                }""")
                assert gap_check["target"] == 1
                assert gap_check["access"]["allowed"] is True
                assert gap_check["access"]["targetDay"] == 1

                # Switch offline -> open Path -> open Day 1 (4 questions)
                context.set_offline(True)
                page.locator('.nav-item[data-tab="path"]').click()
                expect(page.locator("#nextDayBtn")).to_be_visible()

                page.locator("#nextDayBtn").click()
                expect(page.locator("#railPop")).to_have_attribute("data-lesson", "1")
                expect(page.locator("#railPop")).to_contain_text("Còn 4 câu")
                page.locator("#railPop .rail-pop-quiz").click()
                expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/4")

                # Answer 1 question, then close without finishing
                answer_quiz(page, 0)
                page.locator("#arenaNextBtn").click()
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(page.locator("#studyModal")).to_be_hidden()

                # Reopen unfinished Day 1 offline -> must return 3 remaining (own unanswered + due from cache)
                page.locator("#nextDayBtn").click()
                expect(page.locator("#railPop")).to_have_attribute("data-lesson", "1")
                expect(page.locator("#railPop")).to_contain_text("Còn 3 câu")
                page.locator("#railPop .rail-pop-quiz").click()
                expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/3")

                for _ in range(3):
                    correct_idx = page.evaluate("() => Number(state.arena.questions[state.arena.index].correct_index)")
                    answer_quiz(page, correct_idx)
                    page.locator("#arenaNextBtn").click()

                expect(page.locator("#arenaBody")).to_contain_text("PHIẾU KẾT QUẢ", timeout=10000)
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(page.locator("#studyModal")).to_be_hidden()

                # Day 2 now opens offline!
                page.locator("#nextDayBtn").click()
                expect(page.locator("#railPop")).to_have_attribute("data-lesson", "2")
                page.locator("#railPop .rail-pop-quiz").click()
                expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()

                # Back online -> sync -> Day 2 opens online too!
                context.set_offline(False)
                page.evaluate("async () => { if (window.FocusDeckSync) await FocusDeckSync.sync(true); }")
                day2_online = _api_json(
                    f"{srv.url}/api/subjects/{subj_id}/sessions/start",
                    method="POST",
                    token=token,
                    body={"day_number": 2},
                )
                assert day2_online["session"]["day_number"] == 2
                assert len(day2_online["questions"]) > 0
                assert page_errors == [], f"Uncaught page errors: {page_errors}"
            except Exception:
                _save_failure_shot(page, "daylock_reopen_fail")
                raise
            finally:
                context.close()
                browser.close()
