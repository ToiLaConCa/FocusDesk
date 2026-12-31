"""Browser checks for UI7 paper dialogs: add subject, subject detail, and note."""

import re

import pytest
from playwright.sync_api import expect, sync_playwright
from test_account_scope import STARTED_HERE
from test_study_session import (
    SAMPLE_DOC_A,
    IsolatedServer,
    _api_json,
    _seed_user_and_subjects,
    _upload_doc,
)


def _open_seeded_page(browser, url, token, width=1280, height=800, has_touch=False, reduced_motion="no-preference"):
    context = browser.new_context(
        viewport={"width": width, "height": height},
        has_touch=has_touch,
        reduced_motion=reduced_motion,
    )
    page = context.new_page()
    page.goto(f"{url}/api/health")
    page.evaluate(
        "([tok]) => { localStorage.setItem('auth_token', tok); "
        "localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' })); }",
        [token],
    )
    page.goto(url, wait_until="networkidle")
    page.evaluate("() => { if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); } }")
    page.wait_for_function("() => state.subjects.length >= 1")
    return context, page


def test_paper_dialogs_classes_words_icons_and_isolation():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(srv.url, [("DSA", SAMPLE_DOC_A, 1)])
        subj_id = seeded[0]["id"]
        browser = p.chromium.launch(headless=True)
        context, page = _open_seeded_page(browser, srv.url, token)
        try:
            # Home tile "+ Thêm môn học mới" stays
            expect(page.locator("#subjectGrid .add-tile")).to_contain_text("+ Thêm môn học mới")

            # Paper class only on the three dialogs
            for mid in ("#addSubjectModal", "#subjectDetailModal", "#noteModal"):
                expect(page.locator(f"{mid} .modal-card")).to_have_class(re.compile(r"\bpaper\b"))
                assert page.locator(f"{mid} button[aria-label='Đóng'] svg[data-icon='x']").count() == 1
            for other in ("#settingsModal", "#accountModal", "#moodModal"):
                cls = page.locator(f"{other} .modal-card").get_attribute("class") or ""
                assert "paper" not in cls.split()

            # Other dialog keeps dark surface, while paper dialog uses #f4ead6
            settings_bg = page.evaluate("() => getComputedStyle(document.querySelector('#settingsModal .modal-card')).backgroundColor")
            paper_bg = page.evaluate("() => getComputedStyle(document.querySelector('#addSubjectModal .modal-card')).backgroundColor")
            assert paper_bg == "rgb(244, 234, 214)"
            assert settings_bg != paper_bg

            # 1. Add Subject wording & keyboard color picker
            page.evaluate("() => openAddSubjectModal()")
            expect(page.locator("#addSubjectModal")).to_be_visible()
            add_text = page.locator("#addSubjectModal").inner_text()
            for expected in ("Môn mới", "Tên môn", "Ghi thêm cho dễ nhớ", "Màu sổ", "Tài liệu, thêm sau cũng được", "Tạo môn"):
                assert expected in add_text
            assert "user-0" not in add_text
            assert "cloud" not in add_text.lower()

            second_color = page.locator("#colorPicker .color-opt").nth(1)
            second_color.focus()
            second_color.press("Enter")
            expect(second_color).to_have_class(re.compile(r"\bactive\b"))
            assert second_color.get_attribute("aria-pressed") == "true"
            page.evaluate("() => closeModal('addSubjectModal')")

            # 2. Subject Detail wording, subject colours (--c1/--c2), sticky head, releaseButton
            page.evaluate("(id) => openSubjectDetail(id)", subj_id)
            expect(page.locator("#subjectDetailModal")).to_be_visible()
            detail_text = page.locator("#subjectDetailModal").inner_text()
            for expected in ("Thêm tài liệu", "Tài liệu của môn", "Vào đường ray"):
                assert expected in detail_text
            for forbidden in ("Hỗ trợ .pdf", "50 file/môn", "user-0"):
                assert forbidden not in detail_text
            assert "cloud" not in detail_text.lower()

            vars_pair = page.evaluate(
                """(id) => {
                    const card = document.querySelector('#subjectDetailModal .modal-card');
                    const expected = FocusDeskSubjectColor.assign(state.subjects)[id];
                    return {
                        c1: card.style.getPropertyValue('--c1').trim(),
                        c2: card.style.getPropertyValue('--c2').trim(),
                        expected,
                        headPos: getComputedStyle(document.querySelector('#subjectDetailModal .modal-head')).position,
                    };
                }""",
                subj_id,
            )
            assert [vars_pair["c1"], vars_pair["c2"]] == vars_pair["expected"]
            assert vars_pair["headPos"] == "sticky"

            # releaseButton keeps "Thêm tài liệu"
            page.evaluate("() => { document.getElementById('uploadDocBtn').textContent = 'Đang tải...'; releaseButton('uploadDocBtn'); }")
            expect(page.locator("#uploadDocBtn")).to_have_text("Thêm tài liệu")
            page.evaluate("() => closeModal('subjectDetailModal')")

            # 3. Note modal wording (new and edit)
            page.evaluate("() => openNoteModal()")
            expect(page.locator("#noteModal")).to_be_visible()
            expect(page.locator("#noteModalTitle")).to_have_text("Ghi chú mới")
            note_text = page.locator("#noteModal").inner_text()
            for expected in ("Môn", "Tiêu đề", "Nội dung", "Lưu ghi chú"):
                assert expected in note_text
            assert "Markdown" not in page.locator("#noteModalTitle").inner_text()
            page.fill("#noteTitleInput", "Ghi chú 1")
            page.fill("#noteContentInput", "Nội dung 1")
            page.click("#noteModal button[type='submit']")
            expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)

            page.click("button[data-tab='notes']")
            page.locator("#notesList .gc-o:not(.gc-moi) .gc-to").click()
            expect(page.locator("#noteModal")).to_be_visible()
            expect(page.locator("#noteModalTitle")).to_have_text("Sửa ghi chú")
            assert "Markdown" not in page.locator("#noteModalTitle").inner_text()
        finally:
            context.close()
            browser.close()


def test_file_drop_states_touch_reset_upload_and_signout():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(srv.url, [("Toán", SAMPLE_DOC_A, 1)])
        subj_id = seeded[0]["id"]
        browser = p.chromium.launch(headless=True)

        # Desktop context: drop wording, drag state, single/multi files, XSS safety, reset, upload, sign-out
        context, page = _open_seeded_page(browser, srv.url, token, width=1280, height=800, has_touch=False)
        try:
            page.evaluate("() => openAddSubjectModal()")
            drop_bold = page.locator("#addSubjectModal .file-drop b")
            expect(drop_bold).to_have_text("Thả tệp vào đây, hoặc bấm để chọn")
            expect(page.locator("#addSubjectModal .file-drop small")).to_have_text(
                "PDF, Word, PowerPoint, Markdown, TXT. Tối đa 20 MB mỗi tệp."
            )

            # Drag over toggles is-over
            page.dispatch_event("#addSubjectModal .file-drop", "dragenter")
            expect(page.locator("#addSubjectModal .file-drop")).to_have_class(re.compile(r"\bis-over\b"))
            page.dispatch_event("#addSubjectModal .file-drop", "dragleave")
            expect(page.locator("#addSubjectModal .file-drop")).not_to_have_class(re.compile(r"\bis-over\b"))

            # Single file (with HTML characters) sets textContent only
            page.set_input_files("#subjInitFiles", [{"name": "<img src=x>.txt", "mimeType": "text/plain", "buffer": b"hi"}])
            expect(drop_bold).to_have_text("<img src=x>.txt")
            assert page.locator("#addSubjectModal .file-drop b img").count() == 0

            # Multiple files -> "3 tệp"
            page.set_input_files("#subjInitFiles", [
                {"name": "1.txt", "mimeType": "text/plain", "buffer": b"1"},
                {"name": "2.txt", "mimeType": "text/plain", "buffer": b"2"},
                {"name": "3.txt", "mimeType": "text/plain", "buffer": b"3"},
            ])
            expect(drop_bold).to_have_text("3 tệp")

            # form.reset() restores default label
            page.evaluate("() => document.getElementById('addSubjectForm').reset()")
            expect(drop_bold).to_have_text("Thả tệp vào đây, hoặc bấm để chọn")
            page.evaluate("() => closeModal('addSubjectModal')")

            # Subject detail: upload empties input & resets label, openSubjectDetail resets label, sign-out resets label
            page.evaluate("(id) => openSubjectDetail(id)", subj_id)
            detail_bold = page.locator("#subjectDetailModal .file-drop b")
            expect(detail_bold).to_have_text("Thả tệp vào đây, hoặc bấm để chọn")
            page.evaluate(STARTED_HERE)
            page.set_input_files("#detailFileUpload", [{"name": "bai1.txt", "mimeType": "text/plain", "buffer": b"Noi dung tai lieu moi."}])
            expect(detail_bold).to_have_text("bai1.txt")
            page.click("#uploadDocBtn")
            expect(detail_bold).to_have_text("Thả tệp vào đây, hoặc bấm để chọn", timeout=5000)

            page.evaluate(STARTED_HERE)
            page.set_input_files("#detailFileUpload", [{"name": "bai2.txt", "mimeType": "text/plain", "buffer": b"Hai"}])
            expect(detail_bold).to_have_text("bai2.txt")
            page.evaluate("() => clearAccountScreens()")
            expect(detail_bold).to_have_text("Thả tệp vào đây, hoặc bấm để chọn")
        finally:
            context.close()

        # Touch screen context: "Chọn tệp trong máy"
        touch_ctx, touch_page = _open_seeded_page(browser, srv.url, token, width=390, height=844, has_touch=True)
        try:
            touch_page.evaluate("() => openAddSubjectModal()")
            expect(touch_page.locator("#addSubjectModal .file-drop b")).to_have_text("Chọn tệp trong máy")
        finally:
            touch_ctx.close()
            browser.close()


@pytest.mark.parametrize("viewport", [(360, 740), (390, 844)])
def test_mobile_sheet_layout_touch_targets_overflow_and_reduced_motion(viewport):
    vw, vh = viewport
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(srv.url, [("Giải tích", SAMPLE_DOC_A, 1)])
        subj_id = seeded[0]["id"]
        browser = p.chromium.launch(headless=True)
        context, page = _open_seeded_page(browser, srv.url, token, width=vw, height=vh, reduced_motion="reduce")
        try:
            for opener, mid in [
                ("openAddSubjectModal()", "#addSubjectModal"),
                (f"openSubjectDetail({subj_id})", "#subjectDetailModal"),
                ("openNoteModal()", "#noteModal"),
            ]:
                page.evaluate(f"() => {opener}")
                expect(page.locator(mid)).to_be_visible()
                metrics = page.evaluate(
                    """([sel, vh]) => {
                        const card = document.querySelector(`${sel} .modal-card`);
                        card.scrollTop = card.scrollHeight;
                        const cardRect = card.getBoundingClientRect();
                        const btns = [...card.querySelectorAll('button, input:not([type="file"]), select, textarea')]
                            .filter((el) => el.offsetParent !== null);
                        const minH = Math.min(...btns.map((el) => el.getBoundingClientRect().height));
                        const footerBtns = [...card.querySelectorAll('.modal-footer button')]
                            .filter((el) => el.offsetParent !== null);
                        const lastBottom = footerBtns.length
                            ? Math.max(...footerBtns.map((el) => el.getBoundingClientRect().bottom))
                            : cardRect.bottom;
                        const cs = getComputedStyle(card);
                        return {
                            docOverflow: document.documentElement.scrollWidth > window.innerWidth,
                            cardOverflow: card.scrollWidth > card.clientWidth + 1,
                            bottomGap: Math.abs(cardRect.bottom - vh),
                            lastBottom,
                            minH,
                            animName: cs.animationName,
                        };
                    }""",
                    [mid, vh],
                )
                assert not metrics["docOverflow"], f"Viewport overflow in {mid} at {vw}x{vh}"
                assert not metrics["cardOverflow"], f"Card overflow in {mid} at {vw}x{vh}"
                assert metrics["bottomGap"] <= 1.5, f"Sheet not docked at bottom in {mid}: gap={metrics['bottomGap']}"
                assert metrics["lastBottom"] <= vh + 0.5, f"Footer button clipped in {mid}: {metrics['lastBottom']} > {vh}"
                assert metrics["minH"] >= 43.5, f"Touch target < 44px in {mid}: {metrics['minH']}"
                assert metrics["animName"] == "none", f"Reduced motion should disable animations in {mid}"
                page.evaluate(f"() => closeModal('{mid.lstrip('#')}')")
        finally:
            context.close()
            browser.close()


def test_paper_dialogs_take_the_keyboard_and_escape_never_throws_text_away():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(srv.url, [("DSA", SAMPLE_DOC_A, 1)])
        browser = p.chromium.launch(headless=True)
        context, page = _open_seeded_page(browser, srv.url, token)
        focused = "() => document.activeElement.id || document.activeElement.className"
        try:
            # Add subject: typing goes into the name at once; Escape closes an untouched paper, back to the button.
            add = page.locator("#subjectGrid .add-tile")
            add.click()
            expect(page.locator("#subjName")).to_be_focused()
            page.keyboard.press("Escape")
            expect(page.locator("#addSubjectModal")).to_be_hidden()
            expect(add).to_be_focused()

            add.click()
            page.keyboard.type("Mạng máy tính")
            expect(page.locator("#subjName")).to_have_value("Mạng máy tính")
            page.keyboard.press("Escape")  # typed, not saved: the paper stays
            expect(page.locator("#addSubjectModal")).to_be_visible()
            page.locator("#addSubjectModal button", has_text="Hủy").click()
            expect(add).to_be_focused()

            # Note: the title first; a changed note stays as well.
            page.click("button[data-tab='notes']")
            page.evaluate("() => openNoteModal()")
            expect(page.locator("#noteTitleInput")).to_be_focused()
            page.locator("#noteContentInput").press_sequentially("abc")
            page.keyboard.press("Escape")
            expect(page.locator("#noteModal")).to_be_visible()
            page.evaluate("() => closeModal('noteModal')")

            # Subject detail has nothing to type in: the close button.
            page.click("button[data-tab='home']")
            page.evaluate("(id) => openSubjectDetail(id)", seeded[0]["id"])
            expect(page.locator("#subjectDetailModal button[aria-label='Đóng']")).to_be_focused()
            page.evaluate(STARTED_HERE)
            page.locator("#detailFileUpload").set_input_files({"name": "a.md", "mimeType": "text/markdown", "buffer": b"# A"})
            page.keyboard.press("Escape")  # a file was chosen and is not uploaded yet
            expect(page.locator("#subjectDetailModal")).to_be_visible()
            page.evaluate("() => closeModal('subjectDetailModal')")

            # Every other dialog is as before: Escape leaves it open and the focus where it was.
            page.locator("body").evaluate("() => document.activeElement.blur()")
            page.evaluate("() => openModal('accountModal')")
            before = page.evaluate(focused)
            page.keyboard.press("Escape")
            expect(page.locator("#accountModal")).to_be_visible()
            assert page.evaluate(focused) == before
        finally:
            context.close()
            browser.close()


def test_the_new_note_button_behind_the_open_note_never_clears_what_is_being_written():
    """The keyboard can reach the page behind the dialog: a second press must not start the note again."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("DSA", SAMPLE_DOC_A, 1)])
        browser = p.chromium.launch(headless=True)
        context, page = _open_seeded_page(browser, srv.url, token)
        try:
            page.click("button[data-tab='notes']")
            button = page.locator("#notesList .gc-moi .gc-to")
            button.click()
            page.fill("#noteTitleInput", "Heap")
            page.fill("#noteContentInput", "Vì sao heap không cần sắp xếp hết?")
            button.focus()
            page.keyboard.press("Enter")
            expect(page.locator("#noteContentInput")).to_have_value("Vì sao heap không cần sắp xếp hết?")
            expect(page.locator("#noteTitleInput")).to_have_value("Heap")
        finally:
            context.close()
            browser.close()


@pytest.mark.parametrize("viewport", [(1280, 655), (1366, 640), (1280, 800)])
def test_the_new_subject_paper_fits_a_short_laptop_window(viewport):
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("DSA", SAMPLE_DOC_A, 1)])
        browser = p.chromium.launch(headless=True)
        context, page = _open_seeded_page(browser, srv.url, token, width=viewport[0], height=viewport[1])
        try:
            for opened, last in (("openAddSubjectModal()", "#createSubjectSubmitBtn"), ("openNoteModal()", "#noteModal button[type='submit']")):
                page.evaluate(f"() => {opened}")
                page.wait_for_timeout(400)
                seen = page.locator(last).evaluate(
                    """(b) => { const card = b.closest('.modal-card'), r = b.getBoundingClientRect(), c = card.getBoundingClientRect();
                    return { hidden: card.scrollHeight - card.clientHeight, under: Math.round(r.bottom - Math.min(innerHeight, c.bottom)) }; }"""
                )
                assert seen["hidden"] <= 1 and seen["under"] <= 0, (opened, seen)
                page.evaluate("() => document.querySelectorAll('.modal-backdrop:not(.hidden)').forEach((m) => closeModal(m.id))")
        finally:
            context.close()
            browser.close()


@pytest.mark.parametrize("viewport", [(360, 640), (390, 844), (1280, 655)])
def test_the_longest_name_and_description_never_cover_the_subject_paper(viewport):
    """100 and 300 letters are allowed: the head that stays on top may not hide the rest of the paper."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("DSA", SAMPLE_DOC_A, 1)])
        body = {"name": "W" * 100, "description": "Ẫ " * 150, "icon": "📘", "color": "#2F6B46"}
        subject = _api_json(f"{srv.url}/api/subjects", method="POST", token=token, body=body)["id"]
        _upload_doc(srv.url, token, subject, "W" * 150 + ".txt", SAMPLE_DOC_A)
        browser = p.chromium.launch(headless=True)
        context, page = _open_seeded_page(browser, srv.url, token, *viewport, has_touch=viewport[0] < 500)
        try:
            page.evaluate("(id) => openSubjectDetail(id)", subject)
            expect(page.locator("#detailDocList .doc-item")).to_have_count(1)
            page.wait_for_timeout(500)
            seen = page.evaluate("""() => {
                const card = document.querySelector('#subjectDetailModal .modal-card'), head = card.querySelector('.modal-head');
                const reach = (sel) => { const el = card.querySelector(sel); el.scrollIntoView({ block: 'center' }); const r = el.getBoundingClientRect();
                    return el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); };
                const text = card.querySelector('#detailDesc').parentElement;
                return { headShare: head.offsetHeight / card.clientHeight, sideways: card.scrollWidth - card.clientWidth,
                    reached: ['#uploadDocBtn', '#detailChapterSelect', '.modal-footer .btn-danger-outline', '.modal-footer .btn-success', '.modal-head .icon-btn'].map(reach),
                    readable: text.scrollHeight <= text.clientHeight + 1 || getComputedStyle(text).overflowY === 'auto' };
            }""")
            assert seen["headShare"] <= 0.42 and seen["sideways"] <= 0 and seen["readable"], seen
            assert seen["reached"] == [True] * 5, seen
            page.evaluate("() => { closeModal('subjectDetailModal'); openNoteModal(); }")
            page.wait_for_timeout(300)
            assert page.evaluate("() => { const c = document.querySelector('#noteModal .modal-card'); return c.scrollWidth - c.clientWidth; }") <= 0
        finally:
            context.close()
            browser.close()
