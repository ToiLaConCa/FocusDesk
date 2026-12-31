"""Browser tests for offline notes deduplication, edits, deletes, exports, and lost POST replies."""

import json
import sqlite3
import urllib.request

import pytest
from playwright.sync_api import expect, sync_playwright
from test_study_session import (
    SAMPLE_DOC_A,
    IsolatedServer,
    _open_authenticated_page,
    _seed_user_and_subjects,
    _wait_async,
)


def _fetch_server_notes(server_url: str, token: str) -> list[dict]:
    req = urllib.request.Request(
        f"{server_url}/api/notes",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _open_notes_tab(page) -> None:
    page.click('button[data-tab="notes"]')
    expect(page.locator("#page-notes")).to_be_visible()


def _create_note_via_ui(page, title: str, content: str) -> None:
    page.click('#notesList .gc-moi .gc-to')
    expect(page.locator("#noteModal")).to_be_visible()
    page.fill("#noteTitleInput", title)
    page.fill("#noteContentInput", content)
    page.click('#noteModal button[type="submit"]')
    expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)
    # Until its list has loaded, going online shows the server's list without this note (BOARD: waiting-note-hidden).
    page.evaluate("() => FocusDeskSession.storeWorkNow(20000)")


def _sync_and_reload_notes(page, skip_refresh: bool = False) -> None:
    page.evaluate(
        "async (skipRefresh) => { await FocusDeckSync.sync(false, { skipRefresh }); if (!skipRefresh) await loadNotes(); }",
        skip_refresh,
    )


def _setup_session():
    srv = IsolatedServer(https=True)
    srv.__enter__()
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.HTTPSHandler(context=srv.ssl_context)))
    token, seeded = _seed_user_and_subjects(srv.url, [("Giải tích", SAMPLE_DOC_A, 2)])
    pw = sync_playwright()
    p = pw.__enter__()
    browser = p.chromium.launch(headless=True, args=["--ignore-certificate-errors"])
    context, page = _open_authenticated_page(browser, srv.url, token)
    page.wait_for_function("() => state.subjects.length === 1")
    page.evaluate("async () => { await FocusDeckSync.sync(); }")
    page.evaluate("() => { FocusDeckSync.init = () => {}; }")
    return srv, pw, browser, context, page, token, seeded[0]


def _teardown_session(srv, pw, browser, context):
    urllib.request.install_opener(None)
    try:
        context.close()
        browser.close()
    finally:
        try:
            pw.__exit__(None, None, None)
        finally:
            srv.__exit__(None, None, None)


def test_offline_note_write_sync_keeps_single_copy():
    srv, pw, browser, context, page, token, _ = _setup_session()
    try:
        _open_notes_tab(page)
        context.set_offline(True)
        _create_note_via_ui(page, "Note ngoại tuyến", "Nội dung duy nhất")
        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(1)

        context.set_offline(False)
        _sync_and_reload_notes(page)

        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(1)
        idb_notes = page.evaluate("async () => await FocusDeckDB.getAll('notes')")
        server_notes = _fetch_server_notes(srv.url, token)
        assert len(idb_notes) == 1
        assert len(server_notes) == 1
        assert idb_notes[0]["id"] == server_notes[0]["id"]
        assert server_notes[0]["title"] == "Note ngoại tuyến"
    finally:
        _teardown_session(srv, pw, browser, context)


def test_offline_note_write_and_edit_before_sync():
    srv, pw, browser, context, page, token, _ = _setup_session()
    try:
        _open_notes_tab(page)
        context.set_offline(True)
        _create_note_via_ui(page, "Bản V1 offline", "Nội dung V1")

        page.locator('#notesList .gc-o:not(.gc-moi) .gc-to').click()
        expect(page.locator("#noteModal")).to_be_visible()
        page.fill("#noteTitleInput", "Bản V2 offline")
        page.fill("#noteContentInput", "Nội dung V2")
        page.click('#noteModal button[type="submit"]')
        expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)

        context.set_offline(False)
        _sync_and_reload_notes(page)

        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(1)
        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_contain_text("Bản V2 offline")
        idb_notes = page.evaluate("async () => await FocusDeckDB.getAll('notes')")
        server_notes = _fetch_server_notes(srv.url, token)
        assert len(idb_notes) == 1
        assert len(server_notes) == 1
        assert server_notes[0]["title"] == "Bản V2 offline"
        assert server_notes[0]["content_md"] == "Nội dung V2"
    finally:
        _teardown_session(srv, pw, browser, context)


def test_offline_note_write_and_delete_before_sync():
    srv, pw, browser, context, page, token, _ = _setup_session()
    try:
        _open_notes_tab(page)
        context.set_offline(True)
        _create_note_via_ui(page, "Note sẽ xóa offline", "Nội dung tạm")
        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(1)

        page.locator('#notesList .gc-o:not(.gc-moi) .gc-to').click()
        expect(page.locator("#noteModal")).to_be_visible()
        page.click("#gcXoa")
        page.click("#gcXoa")
        expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)
        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(0)

        context.set_offline(False)
        _sync_and_reload_notes(page)

        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(0)
        assert page.evaluate("async () => (await FocusDeckDB.getAll('notes')).length") == 0
        assert _fetch_server_notes(srv.url, token) == []
    finally:
        _teardown_session(srv, pw, browser, context)


def test_stale_temp_note_on_screen_acts_on_server_note_after_sync(tmp_path):
    srv, pw, browser, context, page, token, _ = _setup_session()
    try:
        _open_notes_tab(page)
        context.set_offline(True)
        _create_note_via_ui(page, "Note tạm trên màn hình", "Nội dung xuất")
        temp_id = page.locator("#notesList .gc-o:not(.gc-moi)").get_attribute("data-note-id")

        context.set_offline(False)
        _sync_and_reload_notes(page, skip_refresh=True)
        # The list on screen still holds the temporary id before any refresh.
        assert page.locator("#notesList .gc-o:not(.gc-moi)").get_attribute("data-note-id") == temp_id

        page.locator('#notesList .gc-o:not(.gc-moi) .gc-to').click()
        expect(page.locator("#noteModal")).to_be_visible()
        with page.expect_download() as dl_info:
            page.click("#gcTai")
        dl_path = tmp_path / dl_info.value.suggested_filename
        dl_info.value.save_as(dl_path)
        assert "Nội dung xuất" in dl_path.read_text(encoding="utf-8")

        page.fill("#noteTitleInput", "Đã sửa từ thẻ tạm")
        page.click('#noteModal button[type="submit"]')
        expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)

        server_notes = _fetch_server_notes(srv.url, token)
        assert len(server_notes) == 1
        assert server_notes[0]["title"] == "Đã sửa từ thẻ tạm"

        # Open dialog before sync, then sync while dialog is open, then save.
        context.set_offline(True)
        _create_note_via_ui(page, "Mở trước sync", "Nội dung đầu")
        page.locator('#notesList .gc-o:not(.gc-moi):has-text("Mở trước sync") .gc-to').click()
        expect(page.locator("#noteModal")).to_be_visible()
        context.set_offline(False)
        _sync_and_reload_notes(page, skip_refresh=True)
        page.fill("#noteTitleInput", "Sửa khi mở trước sync")
        page.click('#noteModal button[type="submit"]')
        expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)

        server_notes = _fetch_server_notes(srv.url, token)
        assert len(server_notes) == 2
        assert any(n["title"] == "Sửa khi mở trước sync" for n in server_notes)

        # Delete using a stale card on screen after sync.
        context.set_offline(True)
        _create_note_via_ui(page, "Xóa từ thẻ tạm", "Nội dung xóa")
        context.set_offline(False)
        _sync_and_reload_notes(page, skip_refresh=True)
        page.locator('#notesList .gc-o:not(.gc-moi):has-text("Xóa từ thẻ tạm") .gc-to').click()
        expect(page.locator("#noteModal")).to_be_visible()
        page.click("#gcXoa")
        page.click("#gcXoa")
        expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)
        expect(page.locator('#notesList .gc-o:not(.gc-moi):has-text("Xóa từ thẻ tạm")')).to_have_count(0, timeout=5000)

        server_notes = _fetch_server_notes(srv.url, token)
        assert all(n["title"] != "Xóa từ thẻ tạm" for n in server_notes)
    finally:
        _teardown_session(srv, pw, browser, context)


def test_post_stored_but_reply_lost_makes_one_note():
    srv, pw, browser, context, page, token, subject_info = _setup_session()
    try:
        # The server stores the note, its reply never reaches the app.
        lose_reply = """() => { window.__realFetch = window.fetch;
            window.fetch = async (url, options) => {
                const reply = await window.__realFetch(url, options);
                if (!String(url).endsWith('/api/notes') || options?.method !== 'POST') return reply;
                window.__lost = (window.__lost || 0) + reply.ok;
                throw new TypeError('Failed to fetch');
            }; }"""
        back_to_normal = "() => { window.fetch = window.__realFetch; return window.__lost; }"
        page.evaluate(lose_reply)
        _open_notes_tab(page)
        _create_note_via_ui(page, "Mất phản hồi POST", "Chỉ có 1 bản")
        assert page.evaluate(back_to_normal) == 1

        _sync_and_reload_notes(page)
        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(1)
        assert page.evaluate("async () => (await FocusDeckDB.getAll('notes')).length") == 1
        server_notes = _fetch_server_notes(srv.url, token)
        assert len(server_notes) == 1
        assert server_notes[0]["title"] == "Mất phản hồi POST"

        # Same for storeQuestionAsNote in arena.
        page.evaluate(lose_reply)
        page.evaluate("([s]) => launchDaySession(s, 0, 'quiz')", [subject_info["id"]])
        expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
        page.locator("#quizOptions .quiz-opt").first.click()
        sure_btn = page.get_by_role("button", name="Chắc chắn", exact=True)
        if sure_btn.is_visible():
            sure_btn.click()
        expect(page.locator("#arenaSaveNoteBtn")).to_be_visible(timeout=5000)
        page.click("#arenaSaveNoteBtn")
        _wait_async(page, "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 1")
        assert page.evaluate(back_to_normal) == 2

        _sync_and_reload_notes(page)
        assert page.evaluate("async () => (await FocusDeckDB.getAll('notes')).length") == 2
        assert len(_fetch_server_notes(srv.url, token)) == 2
    finally:
        _teardown_session(srv, pw, browser, context)


def test_offline_note_change_survives_a_change_of_account_right_after_the_tap():
    """The first step of an edit or a delete reads the store: what the person did must be queued for them even then."""
    srv, pw, browser, context, page, _, _ = _setup_session()
    try:
        _open_notes_tab(page)
        context.set_offline(True)
        _create_note_via_ui(page, "Của A", "Nội dung")
        queued = page.evaluate(
            """async () => {
                const id = window._cachedNotes[0].id;
                openNoteModal(id);
                document.getElementById('noteContentInput').value = 'Sửa';
                const work = [handleSaveNote({ preventDefault() {} }), handleDeleteNote(id)];
                const out = clearPerUserCacheAndState({ clearAuth: true });
                await Promise.all([...work, out]);
                return (await FocusDeckDB.getAll('sync_queue')).map((e) => [e.type, e.user_id, e.payload.content_md ?? null]);
            }"""
        )
        owner = {row[1] for row in queued}
        assert len(owner) == 1 and None not in owner
        assert sorted((row[0], row[2]) for row in queued if row[2] != "Nội dung") == [("note_delete", None), ("note_upsert", "Sửa")]
    finally:
        _teardown_session(srv, pw, browser, context)


def test_two_old_notes_with_one_client_id_stay_two_notes():
    """The app before this fix left two rows with one client_id: both are listed, and deleting one keeps the other."""
    srv, pw, browser, context, page, token, subject = _setup_session()
    try:
        with sqlite3.connect(f"{srv.tmp_dir}/moodlearn.db") as conn:
            conn.executemany(
                "INSERT INTO notes (user_id, subject_id, title, content_md, client_id) VALUES ('user-0', ?, ?, 'x', 'cid-old')",
                [(subject["id"], "Bản nháp"), (subject["id"], "Bản đã sửa")],
            )
        _open_notes_tab(page)
        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(2)
        _wait_async(page, "async () => (await FocusDeckDB.getAll('notes')).length === 2")
        page.locator('#notesList .gc-o:not(.gc-moi):has-text("Bản nháp") .gc-to').click()
        expect(page.locator("#noteModal")).to_be_visible()
        page.click("#gcXoa")
        page.click("#gcXoa")
        expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)
        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(1)
        _sync_and_reload_notes(page)
        assert [n["title"] for n in _fetch_server_notes(srv.url, token)] == ["Bản đã sửa"]
        assert page.evaluate("async () => (await FocusDeckDB.getAll('notes')).map((n) => n.title)") == ["Bản đã sửa"]
    finally:
        _teardown_session(srv, pw, browser, context)


def _edit_shown_note(page, **fields) -> None:
    page.locator('#notesList .gc-o:not(.gc-moi) .gc-to').click()
    expect(page.locator("#noteModal")).to_be_visible()
    for name, text in fields.items():
        page.fill({"title": "#noteTitleInput", "content": "#noteContentInput"}[name], text)
    page.click('#noteModal button[type="submit"]')
    expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)


@pytest.mark.parametrize("pulled", [False, True], ids=["temporary-id", "server-id"])
def test_an_edit_waiting_to_be_sent_is_not_replaced_by_the_older_server_row(pulled):
    """V1 is on the server. V2 was written offline and still waits when the list is opened with the server back."""
    srv, pw, browser, context, page, token, _ = _setup_session()
    try:
        _open_notes_tab(page)
        context.set_offline(True)
        _create_note_via_ui(page, "Tên cũ", "V1")
        if not pulled:
            page.route("**/api/sync/pull*", lambda route: route.abort())
        context.set_offline(False)
        page.evaluate("() => FocusDeckSync.sync().catch(() => {})")
        _wait_async(page, "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 0")
        assert [n["content_md"] for n in _fetch_server_notes(srv.url, token)] == ["V1"]
        if pulled:
            page.evaluate("() => loadNotes()")

        page.route("**/api/sync/push", lambda route: route.abort())
        context.set_offline(True)
        _edit_shown_note(page, content="V2")
        context.set_offline(False)
        page.evaluate("() => loadNotes()")
        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(1)
        expect(page.locator("#notesList .gc-o:not(.gc-moi) .gc-chu")).to_have_text("V2")
        assert page.evaluate("async () => (await FocusDeckDB.getAll('notes')).map((n) => n.content_md)") == ["V2"]
        if pulled:
            # A sign-out empties the stored notes and keeps the queue.
            page.evaluate("async () => { await FocusDeckDB.delete('notes', window._cachedNotes[0].id); await loadNotes(); }")
            expect(page.locator("#notesList .gc-o:not(.gc-moi) .gc-chu")).to_have_text("V2")

        context.set_offline(True)
        _edit_shown_note(page, title="Tên mới")
        page.unroute("**/api/sync/push")
        page.unroute("**/api/sync/pull*")
        context.set_offline(False)
        _wait_async(page, "async () => { await FocusDeckSync.sync(true); return !(await FocusDeckDB.getPendingSyncEvents()).length; }")
        page.evaluate("() => loadNotes()")
        assert [(n["title"], n["content_md"]) for n in _fetch_server_notes(srv.url, token)] == [("Tên mới", "V2")]
        assert page.evaluate("async () => (await FocusDeckDB.getAll('notes')).map((n) => [n.title, n.content_md])") == [["Tên mới", "V2"]]
        expect(page.locator("#notesList .gc-o:not(.gc-moi) .gc-chu")).to_have_text("V2")
    finally:
        _teardown_session(srv, pw, browser, context)


def test_a_list_asked_for_before_the_edit_was_sent_does_not_bring_the_old_text_back():
    """The reply with V1 is held until V2 is on the server and pulled: nothing waits any more, yet the reply is older."""
    srv, pw, browser, context, page, token, _ = _setup_session()
    try:
        _open_notes_tab(page)
        _create_note_via_ui(page, "Ghi chú", "V1")
        page.evaluate("() => FocusDeckSync.sync(true)")
        page.route("**/api/sync/push", lambda route: route.abort())
        context.set_offline(True)
        _edit_shown_note(page, content="V2")
        context.set_offline(False)
        page.evaluate(
            """() => {
                const realFetch = window.fetch;
                const held = new Promise((resolve) => { window.__release = resolve; });
                window.fetch = async (url, options) => {
                    const reply = await realFetch(url, options);
                    if (String(url).endsWith('/api/notes')) { window.__answered = true; await held; }
                    return reply;
                };
                window.__list = loadNotes();
            }"""
        )
        page.wait_for_function("() => window.__answered")
        page.unroute("**/api/sync/push")
        shown = page.evaluate(
            """async () => {
                await FocusDeckSync.sync(true, { skipRefresh: true });
                const waiting = (await FocusDeckDB.getPendingSyncEvents()).length;
                window.__release();
                await window.__list;
                return [waiting, document.querySelector('#notesList .gc-o:not(.gc-moi) .gc-chu').textContent];
            }"""
        )
        assert shown == [0, "V2"]
        assert page.evaluate("async () => (await FocusDeckDB.getAll('notes')).map((n) => n.content_md)") == ["V2"]
        assert [n["content_md"] for n in _fetch_server_notes(srv.url, token)] == ["V2"]
    finally:
        _teardown_session(srv, pw, browser, context)


def test_a_note_deleted_offline_does_not_come_back_with_the_list():
    srv, pw, browser, context, page, token, _ = _setup_session()
    try:
        _open_notes_tab(page)
        _create_note_via_ui(page, "Sẽ xóa", "V1")
        page.evaluate("() => FocusDeckSync.sync(true)")
        page.route("**/api/sync/push", lambda route: route.abort())
        context.set_offline(True)
        page.locator('#notesList .gc-o:not(.gc-moi) .gc-to').click()
        expect(page.locator("#noteModal")).to_be_visible()
        page.click("#gcXoa")
        page.click("#gcXoa")
        expect(page.locator("#noteModal")).to_be_hidden(timeout=5000)
        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(0)
        context.set_offline(False)
        page.evaluate("() => loadNotes()")
        expect(page.locator("#notesList .gc-o:not(.gc-moi)")).to_have_count(0)
        assert page.evaluate("async () => (await FocusDeckDB.getAll('notes')).length") == 0
        page.unroute("**/api/sync/push")
        _wait_async(page, "async () => { await FocusDeckSync.sync(true); return !(await FocusDeckDB.getPendingSyncEvents()).length; }")
        assert _fetch_server_notes(srv.url, token) == []
    finally:
        _teardown_session(srv, pw, browser, context)
