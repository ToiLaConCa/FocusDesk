"""What Fish asked for on 26/12/2026: numbers that move after a lesson, and a plain word when nothing new is left (C15)."""

import sqlite3

import pytest
from desktop_app import data_of
from playwright.sync_api import expect
from test_desktop_app import _start


@pytest.mark.parametrize("size", [(1280, 655), (390, 844)])
def test_the_numbers_move_and_the_same_questions_do_not_come_back(tmp_path, size):
    home = tmp_path / "du-lieu"
    with _start(home) as (_, call):
        call("POST", "/api/desktop/name", {"name": "An"})
        call("POST", "/api/desktop/pin/skip")
        sid = call("POST", "/api/subjects", {"name": "OOP"})[1]["id"]
    with sqlite3.connect(data_of(home) / "moodlearn.db") as conn:
        doc = conn.execute("INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type) VALUES ('user-0', ?, 'a.txt', 'a.txt', 'txt')", (sid,)).lastrowid
        conn.execute("INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, content) VALUES ('user-0', ?, ?, 0, 'x')", (sid, doc))
        for name in "AB":
            conn.execute(
                """INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, dang)
                   VALUES ('user-0', ?, ?, '["a","b","c","d"]', 0, 'x', 'x', 'x', 'trac_nghiem')""", (sid, name))
    with _start(home, size=size) as (page, call):
        call("POST", "/api/mood", {"mood": "normal"})
        page.reload(wait_until="networkidle")
        known = page.locator("#subjectGrid .tile-known")
        expect(known).to_have_text("Đang nhớ 0/2 câu · thuộc 0%")
        box = known.bounding_box()
        assert box["height"] < 26, box  # one line
        lesson = call("POST", f"/api/subjects/{sid}/sessions/start", {"mood": "normal"})[1]
        for q in lesson["questions"]:
            call("POST", f"/api/questions/{q['id']}/answer", {"mode": "quiz", "selected_index": 0, "session_id": lesson["session"]["id"]})
        page.evaluate("refreshAll()")
        expect(known).to_have_text("Đang nhớ 2/2 câu · thuộc 0%")

        page.locator(".tile-study-btn").click()
        sheet = page.locator("#doneTodayModal")
        expect(sheet).to_contain_text("Hôm nay hết câu mới rồi, mai ôn tiếp 2 câu.")
        expect(page.locator("#studyModal")).to_be_hidden()
        page.screenshot(path=str(tmp_path / "het-cau.png"))
        sheet.get_by_role("button", name="Thêm tài liệu").click()
        expect(sheet).to_be_hidden()
        expect(page.locator("#subjectDetailModal")).to_be_visible()
        page.evaluate("closeModal('subjectDetailModal')")
        page.locator(".tile-study-btn").click()
        sheet.get_by_role("button", name="Vẫn muốn ôn lại").click()
        expect(page.locator("#studyModal")).to_be_visible()
        expect(sheet).to_be_hidden()
        page.locator("#studyModal button[aria-label='Đóng bài tập']").click()

        with sqlite3.connect(data_of(home) / "moodlearn.db") as conn:  # new questions after a repeat lesson nobody began
            conn.execute(
                """INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, dang)
                   VALUES ('user-0', ?, 'Câu mới?', '["a","b","c","d"]', 0, 'x', 'x', 'x', 'trac_nghiem')""", (sid,))
        page.evaluate("refreshAll()")
        expect(known).to_have_text("Đang nhớ 2/3 câu · thuộc 0%")
        page.locator(".tile-study-btn").click()
        expect(page.locator("#studyModal")).to_be_visible()
        assert page.evaluate("state.arena?.questions?.map((q) => q.question) ?? []") in ([], ["Câu mới?"])
        page.locator("#studyModal button[aria-label='Đóng bài tập']").click()

        page.evaluate("switchTab('profile')")
        page.locator(".sach").first.click()
        expect(page.locator("#corner")).to_contain_text("OOP: đang nhớ 2/3 câu, thuộc 0. Có 1 tài liệu.")


def test_a_chosen_file_goes_up_at_once_and_the_button_opens_the_chooser(tmp_path):
    """Fish pressed the orange button without a file and thought the upload was broken: nothing had been asked of the server."""
    with _start(tmp_path / "du-lieu") as (page, call):
        call("POST", "/api/desktop/name", {"name": "An"})
        call("POST", "/api/desktop/pin/skip")
        sid = call("POST", "/api/subjects", {"name": "OOP"})[1]["id"]
        call("POST", "/api/mood", {"mood": "normal"})  # no greeting over the page
        page.reload(wait_until="networkidle")
        page.evaluate("(id) => openSubjectDetail(id)", sid)
        for n in range(3):  # one after the other, as Fish did
            with page.expect_file_chooser() as chooser:
                page.locator("#uploadDocBtn").click()
            chooser.value.set_files({"name": f"bai-{n}.txt", "mimeType": "text/plain", "buffer": f"Bài {n}. ".encode() + "Đóng gói là việc gom dữ liệu và hàm vào một lớp. ".encode() * 9})
            expect(page.locator("#detailDocList")).to_contain_text(f"bai-{n}.txt", timeout=20000)
            expect(page.locator("#uploadDocBtn")).to_be_enabled()
            expect(page.locator("#uploadDocBtn")).to_contain_text("Thêm tài liệu")
        assert len(call("GET", f"/api/subjects/{sid}/documents")[1]) == 3
        with page.expect_file_chooser() as chooser:
            page.locator("#detailFileUpload").click()  # the dashed box itself
        chooser.value.set_files({"name": "anh.png", "mimeType": "image/png", "buffer": b"x"})
        expect(page.locator("#toast")).to_be_visible()
        assert page.evaluate("document.getElementById('detailFileUpload').files.length") == 0
        page.wait_for_timeout(300)
        assert len(call("GET", f"/api/subjects/{sid}/documents")[1]) == 3


def _drop(page, selector, *paths):
    """A real drop, as from a file manager: the page gets the events the browser makes of it."""
    box = page.locator(selector).bounding_box()
    cdp = page.context.new_cdp_session(page)
    at = {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2, "data": {"items": [], "files": [str(p) for p in paths], "dragOperationsMask": 1}}
    for kind in ("dragEnter", "dragOver", "dragOver", "drop"):
        cdp.send("Input.dispatchDragEvent", {"type": kind, **at})


def test_a_dropped_file_is_taken_by_both_boxes_and_nowhere_else(tmp_path):
    files = [tmp_path / f"tha-{n}.txt" for n in range(3)]
    for n, path in enumerate(files):
        path.write_text(f"Bài {n}. " + "Đóng gói là việc gom dữ liệu và hàm vào một lớp. " * 9, encoding="utf-8")
    with _start(tmp_path / "du-lieu") as (page, call):
        call("POST", "/api/desktop/name", {"name": "An"})
        call("POST", "/api/desktop/pin/skip")
        call("POST", "/api/subjects", {"name": "OOP"})
        call("POST", "/api/mood", {"mood": "normal"})
        page.reload(wait_until="networkidle")
        page.evaluate("openAddSubjectModal()")
        page.wait_for_timeout(400)
        _drop(page, "#addSubjectModal .file-drop", *files[:2])
        expect(page.locator("#addSubjectModal .file-drop b")).to_have_text("2 tệp")
        page.locator("#subjName").fill("DSA")
        page.locator("#addSubjectModal button[type=submit]").click()
        sid = page.wait_for_function("() => state.subjects.find((s) => s.name === 'DSA')?.id").json_value()
        page.wait_for_function("async (id) => (await api(`/api/subjects/${id}/documents`)).length === 2", arg=sid)

        page.evaluate("(id) => openSubjectDetail(id)", sid)
        page.wait_for_timeout(400)
        where = page.url
        _drop(page, "#detailName", files[2])  # beside the box
        page.wait_for_timeout(400)
        assert page.url == where and len(call("GET", f"/api/subjects/{sid}/documents")[1]) == 2
        _drop(page, "#subjectDetailModal .file-drop", files[2])
        expect(page.locator("#detailDocList")).to_contain_text("tha-2.txt", timeout=20000)
        assert len(call("GET", f"/api/subjects/{sid}/documents")[1]) == 3


def test_the_flame_is_told_itself_when_its_page_comes_and_goes(tmp_path):
    """Qt WebEngine 140 kept it hidden after a lesson: once animated, it missed that its page was shown again. The Chromium of
    these tests does not, so the words on the flame are held here; the walk in the engine of the package is
    reports/kiem-goi/lua_nhieu_lan.py."""
    with _start(tmp_path / "du-lieu") as (page, call):
        call("POST", "/api/desktop/name", {"name": "An"})
        call("POST", "/api/desktop/pin/skip")
        call("POST", "/api/subjects", {"name": "OOP"})
        page.reload(wait_until="networkidle")
        said = """() => { const room = [...document.querySelectorAll('#page-profile *')].find((x) => x.shadowRoot), e = room?.shadowRoot.querySelector('.lean'); return e && [e.style.visibility, getComputedStyle(e).visibility]; }"""
        for _ in range(3):
            page.evaluate("switchTab('profile')")
            page.wait_for_function(f"({said})()?.[1] === 'visible'")
            assert page.evaluate(said) == ["inherit", "visible"]
            page.evaluate("switchTab('home')")
            assert page.evaluate(said) == ["hidden", "hidden"]
