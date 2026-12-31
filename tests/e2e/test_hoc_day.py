import pytest
import test_q7_offline_first_scenarios as q7
from playwright.sync_api import expect

from backend.app.database import db_session

https_server = q7.https_server
https_auth_token = q7.https_auth_token
https_browser_page = q7.https_browser_page


def seed_subject(name, completed_days, latest_day):
    with db_session(mode="immediate") as conn:
        subject_id = conn.execute("INSERT INTO subjects (name) VALUES (?)", (name,)).lastrowid
        doc_id = conn.execute("""
            INSERT INTO documents (subject_id, filename, stored_path, file_type, chunk_count)
            VALUES (?, 'test.txt', 'test.txt', 'txt', 1)
        """, (subject_id,)).lastrowid
        chunk_id = conn.execute("""
            INSERT INTO chunks (subject_id, document_id, chunk_index, content)
            VALUES (?, ?, 0, 'Một tuần có bảy ngày.')
        """, (subject_id, doc_id)).lastrowid
        sessions = []
        for day in range(latest_day + 1):
            done = day < completed_days
            sessions.append(conn.execute("""
                INSERT INTO daily_sessions (subject_id, day_number, session_date,
                                            total_questions, completed_questions, status)
                VALUES (?, ?, date('now'), 1, ?, ?)
            """, (subject_id, day, int(done), "completed" if done else "active")).lastrowid)
        # Leave a question in the bank for the next new day.
        for session_id in [*sessions, None]:
            conn.execute("""
                INSERT INTO questions (subject_id, chunk_id, session_id, question, options_json,
                                       correct_index, explanation, flashcard_front, flashcard_back)
                VALUES (?, ?, ?, 'Một tuần có mấy ngày?', '["7","8"]', 0, '7 ngày', 'Tuần', '7 ngày')
            """, (subject_id, chunk_id, session_id))
    return subject_id


@pytest.mark.parametrize("width", [390, 1280])
@pytest.mark.parametrize("completed,latest,expected", [(0, 0, 0), (1, 1, 1), (1, 0, None)])
def test_hoc_day(https_browser_page, width, completed, latest, expected):
    page = https_browser_page
    name = f"Môn {width}-{completed}-{latest}"
    subject_id = seed_subject(name, completed, latest)
    page.set_viewport_size({"width": width, "height": 844 if width == 390 else 800})
    page.evaluate("selectMood('normal')")
    page.reload(wait_until="networkidle")
    tile = page.locator(".subject-tile", has_text=name)
    with page.expect_response(f"**/api/subjects/{subject_id}/sessions/start", timeout=5000) as start:
        tile.get_by_role("button", name="Học", exact=True).click(timeout=5000)
    response = start.value
    assert response.request.method == "POST"
    assert response.request.post_data_json["day_number"] == expected
    assert response.ok
    page.locator(".lesson-way[data-way='quiz']").click()
    expect(page.locator("#studyModal .quiz-question")).to_be_visible()
    expect(page.locator("#toast")).not_to_contain_text("bị khóa")
    if expected == 0:
        page.screenshot(animations="disabled", path=f".shots/hoc-day-{width}.png")
