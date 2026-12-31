"""E2E tests for UI8 "Ghi chú trên dây" on the notes tab."""

from __future__ import annotations

import json
import sqlite3
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer, settle


def _auth_token(server_url: str) -> str:
    payload = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "NotesLineDevice",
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
    raise RuntimeError("Could not authenticate user-0")


def _open_page(browser, server_url: str, token: str, width: int = 1280, height: int = 800, reduced_motion: str = "no-preference"):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        reduced_motion=reduced_motion,
        accept_downloads=True,
    )
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{server_url}/api/health", wait_until="commit")
    page.evaluate(
        """([tok]) => {
            localStorage.setItem('auth_token', tok);
            localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' }));
            localStorage.setItem('today_mood', 'normal');
        }""",
        [token],
    )
    with settle(page):
        page.goto(server_url, wait_until="load")
    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)
    page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
    return ctx, page, errors


def _seed_subjects_and_notes(tmp_dir: str, count_extra: int = 0):
    today = date.today()
    day_month = f"{today.day}/{today.month}"
    with sqlite3.connect(Path(tmp_dir) / "moodlearn.db") as conn:
        s1 = conn.execute("INSERT INTO subjects (user_id, name, icon, color) VALUES ('user-0', 'DSA', '🧠', '#ffb454')").lastrowid
        s2 = conn.execute("INSERT INTO subjects (user_id, name, icon, color) VALUES ('user-0', 'C++17', '💻', '#5ee7d0')").lastrowid
        doc_id = conn.execute(
            "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, chunk_count) VALUES ('user-0', ?, 'a.md', 'a.md', 'md', 1)",
            (s1,),
        ).lastrowid
        chunk_id = conn.execute(
            "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, content, chapter) VALUES ('user-0', ?, ?, 0, 'noi dung', 'Ch1')",
            (s1, doc_id),
        ).lastrowid
        q_id = conn.execute(
            """INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index,
                                      explanation, flashcard_front, flashcard_back)
               VALUES ('user-0', ?, ?, 'QuickSort?', '["A","B"]', 0, 'ok', 'f', 'b')""",
            (s1, chunk_id),
        ).lastrowid

        conn.execute(
            "INSERT INTO notes (user_id, subject_id, title, content_md, source_question_id, updated_at) VALUES ('user-0', ?, ?, ?, ?, '2026-12-24 10:00:00')",
            (s1, "Quicksort chậm khi nào?", "Mảng đã sắp sẵn.", q_id),
        )
        conn.execute(
            "INSERT INTO notes (user_id, subject_id, title, content_md, updated_at) VALUES ('user-0', ?, ?, ?, '2026-12-23 10:00:00')",
            (s2, "Con trỏ và tham chiếu", "Con trỏ có thể là nullptr.",),
        )
        conn.execute(
            "INSERT INTO notes (user_id, subject_id, title, content_md, updated_at) VALUES ('user-0', ?, ?, ?, ?)",
            (s1, '<img src=x onerror="window.__xssTitle=1">', '<img src=x onerror="window.__xssBody=1">Nội dung an toàn', today.isoformat() + " 08:00:00"),
        )
        for i in range(count_extra):
            conn.execute(
                "INSERT INTO notes (user_id, subject_id, title, content_md, updated_at) VALUES ('user-0', ?, ?, ?, '2026-12-20 08:00:00')",
                (s1 if i % 2 == 0 else s2, f"Ghi chú #{i + 1}", f"Nội dung dòng {i + 1}"),
            )
        conn.commit()
    return s1, s2, day_month


def test_notes_line_chips_filter_open_edit_save_export_and_xss(tmp_path):
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        s1, s2, day_month = _seed_subjects_and_notes(srv.tmp_dir)
        browser = p.chromium.launch(headless=True)
        ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800)
        try:
            # #noteSubjectFilter is gone; #gcLoc replaces it
            assert page.locator("#noteSubjectFilter").count() == 0

            page.click('button[data-tab="notes"]')
            expect(page.locator("#page-notes")).to_be_visible()
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(3)

            # First item on the line is "Ghi chú mới"
            first_sheet = page.locator("#notesList .gc-o").first
            expect(first_sheet).to_have_class(r"gc-o gc-moi")
            expect(first_sheet).to_contain_text("Ghi chú mới")

            # Filter chips: "Tất cả" + each subject with book svg (.so-mon) and two subject colours + counts
            chips = page.locator("#gcLoc button")
            expect(chips).to_have_count(3)
            expect(chips.nth(0)).to_contain_text("Tất cả")
            expect(chips.nth(0)).to_contain_text("3")
            expect(chips.nth(1)).to_contain_text("DSA")
            expect(chips.nth(1)).to_contain_text("2")
            expect(chips.nth(2)).to_contain_text("C++17")
            expect(chips.nth(2)).to_contain_text("1")
            assert chips.nth(1).locator("svg.so-mon").count() == 1
            assert chips.nth(2).locator("svg.so-mon").count() == 1

            # "Chương nào còn yếu" chips also have .so-mon books with --c1 and --c2
            prog_chips = page.locator("#progressChapterChips button")
            expect(prog_chips).to_have_count(2)
            assert prog_chips.nth(0).locator("svg.so-mon").count() == 1
            prog_vars = prog_chips.nth(0).evaluate("el => [el.style.getPropertyValue('--c1').trim(), el.style.getPropertyValue('--c2').trim()]")
            expected_s1 = page.evaluate("(id) => FocusDeskSubjectColor.assign(state.subjects)[id]", s1)
            assert prog_vars == expected_s1

            # "từ bài làm" when source_question_id else day/month
            from_quiz = page.locator("#notesList .gc-o[data-note-id]:has-text('Quicksort chậm khi nào?')")
            expect(from_quiz.locator(".gc-chan em")).to_have_text("từ bài làm")
            from_manual = page.locator("#notesList .gc-o[data-note-id]:has-text('Con trỏ và tham chiếu')")
            expect(from_manual.locator(".gc-chan em")).to_have_text("23/12")
            today_sheet = page.locator("#notesList .gc-o[data-note-id]:has-text('<img src=x')")
            expect(today_sheet.locator(".gc-chan em")).to_have_text(day_month)

            # XSS safety: literal text, 0 <img> in list, no script executed
            expect(today_sheet.locator("b")).to_have_text('<img src=x onerror="window.__xssTitle=1">')
            assert page.locator("#notesList img").count() == 0
            assert page.evaluate("() => [window.__xssTitle, window.__xssBody]") == [None, None]

            # No card-level Edit/Delete/Export buttons on sheets
            assert page.locator("#notesList .gc-o:not(.gc-moi) button").count() == 3

            # Filter by C++17 -> 1 sheet, then back to Tất cả -> 3 sheets
            chips.nth(2).click()
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(1)
            expect(chips.nth(2)).to_have_attribute("aria-pressed", "true")
            chips.nth(0).click()
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(3)

            # Open "Ghi chú mới": Xoá & Tải về hidden, Hủy visible
            first_sheet.locator(".gc-to").click()
            expect(page.locator("#noteModal")).to_be_visible()
            expect(page.locator("#gcXoa")).to_be_hidden()
            expect(page.locator("#gcTai")).to_be_hidden()
            expect(page.locator("#gcHuy")).to_be_visible()
            page.click("#gcHuy")
            expect(page.locator("#noteModal")).to_be_hidden()

            # Open saved note: Xoá & Tải về visible, Hủy hidden; closing returns focus to sheet
            target_sheet_btn = from_manual.locator(".gc-to")
            target_sheet_btn.focus()
            target_sheet_btn.press("Enter")
            expect(page.locator("#noteModal")).to_be_visible()
            expect(page.locator("#gcXoa")).to_be_visible()
            expect(page.locator("#gcTai")).to_be_visible()
            expect(page.locator("#gcHuy")).to_be_hidden()
            assert page.locator("#noteModal img").count() == 0

            # Export from dialog
            with page.expect_download() as dl_info:
                page.click("#gcTai")
            dl_path = tmp_path / dl_info.value.suggested_filename
            dl_info.value.save_as(dl_path)
            assert "Con trỏ có thể là nullptr." in dl_path.read_text(encoding="utf-8")

            # Edit & save
            page.fill("#noteTitleInput", "Con trỏ đã sửa")
            page.fill("#noteContentInput", "Nội dung mới đã lưu")
            page.click("#noteModal button[type='submit']")
            expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)
            expect(page.locator("#notesList .gc-o[data-note-id]:has-text('Con trỏ đã sửa')")).to_have_count(1)

            # Escape closes untouched saved note modal and returns focus to the sheet
            edited_btn = page.locator("#notesList .gc-o[data-note-id]:has-text('Con trỏ đã sửa') .gc-to")
            edited_btn.click()
            expect(page.locator("#noteModal")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.locator("#noteModal")).to_be_hidden()
            expect(edited_btn).to_be_focused()

            assert errors == []
        finally:
            ctx.close()
            browser.close()


def test_notes_two_press_delete_and_3s_fallback():
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        _seed_subjects_and_notes(srv.tmp_dir)
        browser = p.chromium.launch(headless=True)
        ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800)
        try:
            page.evaluate("() => { window.confirm = () => { throw new Error('confirm() must not be called'); }; }")
            page.click('button[data-tab="notes"]')
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(3)

            page.locator("#notesList .gc-o[data-note-id]:has-text('Con trỏ và tham chiếu') .gc-to").click()
            expect(page.locator("#noteModal")).to_be_visible()

            del_btn = page.locator("#gcXoa")
            expect(del_btn).to_have_text("Xoá")
            del_btn.click()
            expect(del_btn).to_have_text("Bấm lần nữa để xoá")
            expect(page.locator("#noteModal")).to_be_visible()
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(3)

            # Falls back after 3 s
            page.wait_for_timeout(3200)
            expect(del_btn).to_have_text("Xoá")
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(3)

            # Two presses delete without confirm()
            del_btn.click()
            expect(del_btn).to_have_text("Bấm lần nữa để xoá")
            del_btn.click()
            expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(2)
            expect(page.locator("#gcSo")).to_have_text("2")
            assert errors == []
        finally:
            ctx.close()
            browser.close()


def test_notes_130_batches_60_at_a_time():
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        _seed_subjects_and_notes(srv.tmp_dir, count_extra=127)
        browser = p.chromium.launch(headless=True)
        ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800)
        try:
            page.click('button[data-tab="notes"]')
            expect(page.locator("#gcSo")).to_have_text("130")
            expect(page.locator("#gcLoc button").first).to_contain_text("130")
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(60)

            # Scroll near the end -> next 60 (120)
            page.locator("#notesList .gc-sentinel").scroll_into_view_if_needed()
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(120, timeout=5000)

            # Scroll near the end again -> remaining 10 (130)
            page.locator("#notesList .gc-sentinel").scroll_into_view_if_needed()
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(130, timeout=5000)
            assert page.locator("#notesList .gc-sentinel").count() == 0
            assert errors == []
        finally:
            ctx.close()
            browser.close()


def test_notes_reduced_motion_moves_nothing():
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        s1, _, _ = _seed_subjects_and_notes(srv.tmp_dir)
        browser = p.chromium.launch(headless=True)
        ctx, page, errors = _open_page(browser, srv.url, token, 1280, 800, reduced_motion="reduce")
        try:
            page.evaluate("""() => {
                window.__noteAnims = 0;
                const orig = Element.prototype.animate;
                Element.prototype.animate = function (...args) {
                    if (this.closest('#page-notes, #noteModal') || this.classList?.contains('gc-fly-back') || this.classList?.contains('gc-bong')) {
                        window.__noteAnims += 1;
                    }
                    return orig.apply(this, args);
                };
            }""")
            page.click('button[data-tab="notes"]')
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(3)
            assert not page.locator("#notesList").evaluate("el => el.classList.contains('cho')")
            assert page.locator("#notesList .gc-o:not(.gc-moi) .gc-to").first.evaluate("el => getComputedStyle(el).opacity") == "1"

            page.locator(f"#gcLoc button[data-subject-id='{s1}']").click()
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(2)

            page.locator("#notesList .gc-o:not(.gc-moi) .gc-to").first.click()
            expect(page.locator("#noteModal")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.locator("#noteModal")).to_be_hidden()

            assert page.evaluate("() => window.__noteAnims") == 0
            assert errors == []
        finally:
            ctx.close()
            browser.close()


@pytest.mark.parametrize("viewport", [(1280, 655), (1600, 855), (1024, 700), (954, 700), (390, 844)])
def test_notes_no_sideways_scroll_and_keyboard_focus_visible(viewport):
    vw, vh = viewport
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        _seed_subjects_and_notes(srv.tmp_dir, count_extra=4)
        browser = p.chromium.launch(headless=True)
        ctx, page, errors = _open_page(browser, srv.url, token, vw, vh)
        try:
            page.click('button[data-tab="notes"]')
            expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(7)
            page.wait_for_timeout(150)

            overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            assert overflow <= 0, f"Sideways scroll {overflow}px at {vw}x{vh}"

            # Chips and sheets are <button> with visible focus outline via keyboard Tab
            for sel in ("#gcLoc button", "#notesList .gc-moi .gc-to", "#notesList .gc-o:not(.gc-moi) .gc-to"):
                el = page.locator(sel).first
                assert el.evaluate("e => e.tagName") == "BUTTON"
            page.locator("#gcLoc button").first.focus()
            page.keyboard.press("Tab")
            chip_focused = page.evaluate("""() => {
                const e = document.activeElement, c = getComputedStyle(e);
                return [Boolean(e.closest('#gcLoc')), c.outlineStyle, parseFloat(c.outlineWidth)];
            }""")
            assert chip_focused[0] and chip_focused[1] != "none" and chip_focused[2] >= 2, chip_focused

            page.locator("#gcLoc button").last.focus()
            page.keyboard.press("Tab")
            new_sheet_focused = page.evaluate("""() => {
                const e = document.activeElement, c = getComputedStyle(e);
                return [e.closest('.gc-o')?.classList.contains('gc-moi'), c.outlineStyle, parseFloat(c.outlineWidth)];
            }""")
            assert new_sheet_focused[0] and new_sheet_focused[1] != "none" and new_sheet_focused[2] >= 2, new_sheet_focused

            page.keyboard.press("Tab")
            note_sheet_focused = page.evaluate("""() => {
                const e = document.activeElement, c = getComputedStyle(e);
                return [Boolean(e.closest('#notesList .gc-o:not(.gc-moi)')), c.outlineStyle, parseFloat(c.outlineWidth)];
            }""")
            assert note_sheet_focused[0] and note_sheet_focused[1] != "none" and note_sheet_focused[2] >= 2, note_sheet_focused

            # Open saved note modal -> no sideways scroll inside viewport or modal
            page.locator("#notesList .gc-o:not(.gc-moi) .gc-to").first.click()
            expect(page.locator("#noteModal")).to_be_visible()
            modal_overflow = page.evaluate("""() => {
                const c = document.querySelector('#noteModal .modal-card');
                return {
                    doc: document.documentElement.scrollWidth - window.innerWidth,
                    card: c.scrollWidth - c.clientWidth,
                };
            }""")
            assert modal_overflow["doc"] <= 0 and modal_overflow["card"] <= 0, (viewport, modal_overflow)
            assert errors == []
        finally:
            ctx.close()
            browser.close()
