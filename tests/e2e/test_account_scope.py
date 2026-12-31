"""Work begun for one account or subject never lands in another one (docs/ARCHITECTURE.md rule 3)."""

import pytest
from playwright.sync_api import expect, sync_playwright
from test_study_session import (
    SAMPLE_DOC_A,
    IsolatedServer,
    _open_authenticated_page,
    _seed_user_and_subjects,
)

from tests.e2e.isolated_server import ONLY_MY_SYNCS

STORES = ["subjects", "documents", "questions", "notes", "jobs", "sessions"]
# Holds every reply whose URL contains one of the parts until window.__release().
HOLD = """(parts) => {
    const real = window.__realFetch = window.__realFetch || window.fetch;
    const gate = new Promise((r) => { window.__release = r; });
    window.__held = 0;
    window.fetch = async (url, opts) => {
        const hold = parts.some((part) => String(url).includes(part));
        const res = await real(url, opts);
        if (hold) { window.__held += 1; await gate; }
        return res;
    };
}"""
# Holds writes to a local store: the first transaction opened on it waits until window.__releaseTx().
HOLD_STORE = """(store) => {
    const real = IDBDatabase.prototype.transaction;
    let armed = true;
    window.__txHeld = false;
    IDBDatabase.prototype.transaction = function (names, mode, ...rest) {
        const tx = real.call(this, names, mode, ...rest);
        if (armed && mode === "readwrite" && [names].flat().includes(store)) {
            armed = false;
            window.__txHeld = true;
            let go = false;
            window.__releaseTx = () => { go = true; };
            const spin = () => { if (!go) tx.objectStore(store).count().onsuccess = spin; };
            spin();
        }
        return tx;
    };
}"""
STORED = """async (names) => {
    const out = {};
    for (const name of names) out[name] = (await FocusDeckDB.getAll(name)).length;
    out.cursor = await FocusDeckDB.getMeta("cursor", 0);
    return out;
}"""
EMPTY = {**dict.fromkeys(STORES, 0), "cursor": 0}
SIGN_OUT = "() => clearPerUserCacheAndState({ clearAuth: true })"
SIGN_IN_B = "() => signIn('token-of-b', { id: 'user-b', username: 'user-b' })"
SHOWN = "() => JSON.stringify([state.subjects, state.subjectChapters, state.bootstrap, state.game, state.progress])"


@pytest.fixture
def signed_in():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(
            srv.url, [("Môn Một", SAMPLE_DOC_A, 2), ("Môn Hai", SAMPLE_DOC_A, 2)]
        )
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        page.wait_for_function("() => state.subjects.length === 2")
        page.evaluate(ONLY_MY_SYNCS)
        page.evaluate("async () => { window.askConfirm = async () => true; await FocusDeckSync.sync(); }")
        try:
            yield page, token, [subject["id"] for subject in seeded]
        finally:
            context.close()
            browser.close()

# These tests start the upload themselves, at the moment they need; choosing a file would send it at once.
STARTED_HERE = "() => { document.getElementById('detailFileUpload').onchange = null; }"


def _settle(page):
    page.wait_for_timeout(300)


def test_a3_sign_out_while_a_pull_is_being_written(signed_in):
    page, _, _ = signed_in
    page.evaluate("async () => { await FocusDeckDB.setSyncCursor(0); }")
    page.evaluate(HOLD_STORE, "questions")
    page.evaluate("() => { window.__sync = FocusDeckSync.sync(); }")
    page.wait_for_function("() => window.__txHeld === true")
    page.evaluate(f"() => {{ window.__out = ({SIGN_OUT})(); }}")
    page.evaluate("async () => { window.__releaseTx(); await window.__out; await window.__sync; }")
    _settle(page)
    assert page.evaluate(STORED, STORES) == EMPTY


def test_a3_sign_out_before_a_pull_is_written(signed_in):
    page, _, _ = signed_in
    page.evaluate("async () => { await FocusDeckDB.setSyncCursor(0); }")
    page.evaluate(HOLD, ["/api/sync/pull"])
    page.evaluate("() => { window.__sync = FocusDeckSync.sync(); }")
    page.wait_for_function("() => window.__held === 1")
    page.evaluate(f"async () => {{ await ({SIGN_OUT})(); window.__release(); await window.__sync; }}")
    assert page.evaluate(STORED, STORES) == EMPTY


def test_a3_the_next_account_pulls_from_the_start(signed_in):
    """A's sync may still be running when B signs in: B neither waits for it nor continues from its cursor."""
    page, token, _ = signed_in
    everything = page.evaluate(STORED, STORES)
    assert everything["questions"] == 4 and everything["cursor"] > 0
    page.evaluate(HOLD, ["/api/sync/pull"])
    page.evaluate("() => { window.__sync = FocusDeckSync.sync(); }")
    page.wait_for_function("() => window.__held === 1")
    page.evaluate(f"async () => {{ await ({SIGN_OUT})(); window.fetch = window.__realFetch; }}")
    # The server knows one account; its second sign-in stands for the next one.
    page.evaluate(
        """async (token) => {
            await signIn(token, { id: 'user-0', username: 'user-0' });
            await FocusDeckSync.sync();
        }""",
        token,
    )
    assert page.evaluate(STORED, STORES) == everything
    page.evaluate("async () => { window.__release(); await window.__sync; }")
    assert page.evaluate(STORED, STORES) == everything


def test_an_owner_that_lost_the_cache_cannot_write_any_store(signed_in):
    page, _, _ = signed_in
    wrote = page.evaluate(
        """async (names) => {
            const old = FocusDeckDB.currentOwner();
            await clearPerUserCacheAndState({ clearAuth: true });
            await signIn('second-token', { id: 'user-0', username: 'user-0' });
            const wrote = [];
            for (const name of names) wrote.push(await FocusDeckDB.put(name, { id: 1 }, old));
            wrote.push(await FocusDeckDB.setMeta("game", {}, old));
            wrote.push(await FocusDeckDB.setSyncCursor(99, old));
            wrote.push(await FocusDeckDB.applyPull({ cursor: 99, changes: { notes: [{ id: 2 }] } }, old));
            wrote.push(await FocusDeckDB.applyAnswerResult(1, {}, old));
            wrote.push(await FocusDeckDB.getOwnedCursor(old));
            return wrote;
        }""",
        STORES,
    )
    assert wrote == [False] * 10 + [None]
    assert page.evaluate(STORED, STORES) == EMPTY


def test_a_cache_from_before_owners_is_kept_for_its_user_only(signed_in):
    page, _, _ = signed_in
    unowned = "async () => { await FocusDeckDB.delete('meta', 'cache_owner'); }"
    page.evaluate(unowned)
    assert page.evaluate("() => FocusDeckDB.openCache(FocusDeckDB.currentOwner())") is True
    assert page.evaluate(STORED, STORES)["subjects"] == 2
    page.evaluate(unowned)
    assert page.evaluate("() => FocusDeckDB.openCache(FocusDeckDB.ownerOf('user-b', 'x'))") is False
    assert page.evaluate(STORED, STORES) == EMPTY


@pytest.mark.parametrize("change", ["out", "b", "again"])
@pytest.mark.parametrize(("start", "parts"), [
    ("() => refreshAll()", ["/api/bootstrap", "/api/subjects", "/api/progress", "/api/game"]),
    ("() => loadProfile()", ["/api/game"]),
], ids=["refresh", "profile"])
def test_a_late_reply_does_not_show_in_the_next_account(signed_in, start, parts, change):
    page, _, _ = signed_in
    page.evaluate(HOLD, parts)
    page.evaluate(f"() => {{ window.__work = ({start})().catch(() => {{}}); }}")
    page.wait_for_function("(n) => window.__held >= n", arg=len(parts))
    page.evaluate(SIGN_OUT)
    if change != "out":
        user = "user-b" if change == "b" else "user-0"
        page.evaluate("(id) => signIn('token-2', { id, username: id })", user)
    before = page.evaluate(SHOWN)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    _settle(page)
    assert page.evaluate(SHOWN) == before
    assert page.evaluate(STORED, STORES) == EMPTY
    assert page.evaluate("() => FocusDeckDB.getMeta('game', null)") is None


def test_a_slow_local_read_does_not_show_in_the_next_account(signed_in):
    """Reviewer's case of T3: the cache of A is read, B signs in, the read comes back."""
    page, _, _ = signed_in
    page.evaluate(
        """() => {
            const real = FocusDeckDB.getSubjects.bind(FocusDeckDB);
            const gate = new Promise((r) => { window.__release = r; });
            FocusDeckDB.getSubjects = async () => { const rows = await real(); window.__held = rows.length; await gate; return rows; };
            window.__work = restorePerUserCacheFromDB();
        }"""
    )
    page.wait_for_function("() => window.__held === 2")
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    before = page.evaluate(SHOWN)
    assert page.evaluate("async () => { window.__release(); return window.__work; }") is False
    assert page.evaluate(SHOWN) == before
    expect(page.locator("#page-home")).not_to_contain_text("Môn Một")


def test_a_late_401_does_not_sign_out_the_next_account(signed_in):
    page, _, _ = signed_in
    page.evaluate(
        """() => {
            const real = window.fetch;
            const gate = new Promise((r) => { window.__release = r; });
            window.fetch = async (url, opts) => {
                if (!String(url).includes('/api/game')) return real(url, opts);
                await gate;
                return new Response('{}', { status: 401 });
            };
            window.__work = api('/api/game').catch((err) => err.status);
        }"""
    )
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    assert page.evaluate("async () => { window.__release(); return window.__work; }") == 401
    assert page.evaluate("() => localStorage.getItem('auth_token')") == "token-of-b"


def test_a_request_of_an_earlier_sign_in_is_not_sent_with_the_new_token(signed_in):
    page, _, _ = signed_in
    code = page.evaluate(
        """async () => {
            const snap = FocusDeskSession.snapshot();
            await clearPerUserCacheAndState({ clearAuth: true });
            await signIn('token-of-b', { id: 'user-b', username: 'user-b' });
            let sent = 0;
            window.fetch = async () => { sent += 1; return new Response('{}'); };
            const code = await api('/api/subjects', { method: 'POST' }, snap).catch((err) => err.code);
            return [code, sent];
        }"""
    )
    assert code == ["SESSION_CHANGED", 0]


def test_a6_another_tab_changes_the_account(signed_in):
    page, _, _ = signed_in
    other = page.context.new_page()
    other.goto(page.url)
    other.wait_for_function("() => window.state === undefined || true")
    page.evaluate("() => { window.__first = true; }")
    other.evaluate(
        """() => {
            localStorage.setItem('auth_user', JSON.stringify({ id: 'user-b', username: 'user-b' }));
            localStorage.setItem('auth_token', 'token-of-b');
        }"""
    )
    page.wait_for_function("() => window.__first === undefined", timeout=5000)
    expect(page.locator("#page-home")).not_to_contain_text("Môn Một")
    other.close()


def test_a4_the_quick_second_subject_wins(signed_in):
    page, _, (one, two) = signed_in
    page.evaluate(HOLD, [f"/subjects/{one}/path"])
    page.evaluate("(id) => { state.activeSubjectId = id; switchTab('path'); }", one)
    page.wait_for_function("() => window.__held === 1")
    page.locator("#pathSubjectPills .subj-pill", has_text="Môn Hai").click()
    rail = page.locator("#page-path:has(#railMap) #pathActiveSubjectName")
    expect(rail).to_contain_text("Môn Hai")
    page.evaluate("() => window.__release()")
    _settle(page)
    expect(rail).to_contain_text("Môn Hai")
    expect(rail).not_to_contain_text("Môn Một")
    cached = page.evaluate("async (id) => (await FocusDeckDB.getMeta(`path_${id}`)).subject.name", two)
    assert cached == "Môn Hai"


@pytest.mark.parametrize("start", ["day", "cards", "practice"])
def test_a_late_session_does_not_open_in_the_next_account(signed_in, start):
    page, _, (one, _) = signed_in
    call, part = {
        "day": (f"launchDaySession({one}, 0)", "/sessions/start"),
        "cards": (f"startFreeFlashcards({one})", "/flashcards"),
        "practice": ("startPracticeSession()", "/api/practice"),
    }[start]
    page.evaluate(HOLD, [part])
    page.evaluate(f"() => {{ window.__work = {call}; }}")
    page.wait_for_function("() => window.__held === 1")
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    _settle(page)
    expect(page.locator("#studyModal")).to_be_hidden()
    assert page.evaluate("() => state.arena.questions.length") == 0
    assert page.evaluate(STORED, STORES) == EMPTY


def test_a5_a_mood_tapped_by_a_is_queued_for_a(signed_in):
    page, _, _ = signed_in
    page.evaluate(HOLD, ["/api/mood"])
    page.evaluate("() => { window.__work = selectMood('hyped'); }")
    page.wait_for_function("() => window.__held === 1")
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    queued = page.evaluate("async () => (await FocusDeckDB.getAll('sync_queue')).map((e) => [e.type, e.user_id])")
    assert queued == [["mood", "user-0"]]
    assert page.evaluate("() => state.today_mood") is None


@pytest.mark.parametrize("status", [None, 401, 500, 422])
@pytest.mark.parametrize("work", ["save", "delete", "from_question"])
def test_a5_a_note_of_a_is_queued_for_a(signed_in, work, status):
    page, _, _ = signed_in
    page.evaluate(
        """([work, status]) => {
            const real = window.fetch;
            const gate = new Promise((r) => { window.__release = r; });
            window.fetch = async (url, opts) => {
                if (!String(url).includes('/api/notes')) return real(url, opts);
                window.__held = 1;
                await gate;
                if (status) return new Response('{"detail":"x"}', { status });
                throw new TypeError('Failed to fetch');
            };
            if (work === 'delete') { window.__work = handleDeleteNote(1); return; }
            if (work === 'from_question') {
                const question = { id: 1, subject_id: 1, question: 'Q', options: ['a'], correct_index: 0 };
                openPracticeArena([question], 1, false);
                window.__work = saveQuestionToNote(1);
                return;
            }
            openNoteModal();
            document.getElementById('noteTitleInput').value = 'Của A';
            document.getElementById('noteContentInput').value = 'Nội dung';
            window.__work = handleSaveNote({ preventDefault() {} });
        }""",
        [work, status],
    )
    page.wait_for_function("() => window.__held === 1")
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    _settle(page)
    queued = page.evaluate("async () => (await FocusDeckDB.getAll('sync_queue')).map((e) => [e.type, e.user_id])")
    assert queued == [["note_delete" if work == "delete" else "note_upsert", "user-0"]]
    assert page.evaluate(STORED, STORES) == EMPTY


def test_a_document_of_a_subject_closed_meanwhile_is_not_listed_in_the_next_one(signed_in):
    page, _, (one, two) = signed_in
    page.evaluate(HOLD, [f"/subjects/{one}/documents"])
    page.evaluate("(id) => { window.__work = openSubjectDetail(id); }", one)
    page.wait_for_function("() => window.__held === 1")
    page.evaluate("(id) => openSubjectDetail(id)", two)
    shown = page.locator("#detailDocList").inner_text()
    page.evaluate("async () => { window.__release(); await window.__work; }")
    _settle(page)
    assert page.locator("#detailDocList").inner_text() == shown


def test_files_left_when_the_account_changes_are_queued_for_their_owner(signed_in):
    page, _, (one, _) = signed_in
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(STARTED_HERE)
    page.set_input_files("#detailFileUpload", [
        {"name": f"{n}.md", "mimeType": "text/markdown", "buffer": b"# Bai\n\nNoi dung."} for n in ("a", "b")
    ])
    page.evaluate(HOLD, ["/api/uploads"])
    page.evaluate("() => { window.__work = handleUploadMoreDocs(); }")
    page.wait_for_function("() => window.__held === 1")
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    queued = page.evaluate("async () => (await FocusDeckDB.getAll('upload_queue')).map((u) => [u.filename, u.user_id])")
    assert ["b.md", "user-0"] in queued and all(user == "user-0" for _, user in queued)
    assert page.evaluate("() => Object.keys(activeUploadJobs).length") == 0


def test_a_second_tap_on_retry_sends_nothing(signed_in):
    page, _, (one, _) = signed_in
    page.evaluate(HOLD, ["/api/uploads"])
    page.evaluate(
        """(id) => {
            activeUploadJobs.old = { id: 'old', filename: 'a.md', file: new File(['# A'], 'a.md'), subjectId: id, status: 'failed' };
            window.__work = Promise.all([handleRetryUploadJob('old'), handleRetryUploadJob('old')]);
        }""",
        one,
    )
    page.wait_for_function("() => window.__held >= 1")
    _settle(page)
    assert page.evaluate("() => window.__held") == 1
    page.evaluate("async () => { window.__release(); await window.__work; }")


def test_the_chapter_chosen_last_is_shown(signed_in):
    page, _, (one, _) = signed_in
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(HOLD, ["chapter=Cu"])
    page.evaluate("() => { handleDetailChapterChange('Cu'); }")
    page.wait_for_function("() => window.__held === 1")
    page.evaluate("() => { handleDetailChapterChange(''); }")
    expect(page.locator("#detailQuestionGroups")).not_to_contain_text("Đang tải")
    shown = page.locator("#detailQuestionGroups").inner_text()
    page.evaluate("() => window.__release()")
    _settle(page)
    assert page.locator("#detailQuestionGroups").inner_text() == shown


def test_nothing_of_the_last_account_stays_on_any_page(signed_in):
    page, _, (one, _) = signed_in
    page.evaluate(
        """async (id) => {
            await api('/api/notes', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ subject_id: id, title: 'Bí mật A', content_md: 'Riêng của A' }) });
            await switchTab('notes');
            state.activeSubjectId = id;
            await switchTab('path');
            await openSubjectDetail(id);
            openNoteModal();
            document.getElementById('noteTitleInput').value = 'Bí mật A';
            document.getElementById('subjectSearchInput').value = 'Bí mật A';
            state.game = { ...state.game, streak: 7, days: [{ date: '2026-01-01', count: 5 }] };
            renderProgressHero(state.progress, false);
            renderYearHeatmap();
        }""",
        one,
    )
    labels = "() => ['progressFireBtn', 'activityHeatmap'].map((id) => document.getElementById(id).getAttribute('aria-label'))"
    streak_label, year_label = page.evaluate(labels)
    assert "7" in streak_label and "5 câu" in year_label
    everything = """() => document.body.textContent +
        [...document.querySelectorAll('input, textarea')].map((el) => el.value).join(' ')"""
    before = page.evaluate(everything)
    assert "Bí mật A" in before and "Môn Một" in before
    page.evaluate(SIGN_OUT)
    assert page.evaluate(labels) == ["Ngọn lửa chuỗi 0 ngày", "Cả năm qua"]
    page.evaluate(SIGN_IN_B)
    after = page.evaluate(everything)
    assert [text for text in ("Bí mật A", "Riêng của A", "Môn Một", "Môn Hai") if text in after] == []
    expect(page.locator("#page-home")).to_have_class("page active")
    assert page.locator(".modal-backdrop:not(.hidden)").count() == 0


def test_a_warning_is_shown_under_its_own_subject(signed_in):
    page, _, (one, two) = signed_in
    page.evaluate(
        """async ([one, two]) => {
            const real = window.fetch;
            window.fetch = async (url, opts) => String(url).includes('/api/jobs?')
                ? new Response(JSON.stringify([{ id: 'j1', status: 'ready', progress: 1, result: { warnings: ['Cảnh báo'] } }]),
                    { headers: { 'Content-Type': 'application/json' } })
                : real(url, opts);
            await openSubjectDetail(two);
            activeUploadJobs.j1 = { id: 'j1', filename: 'mot.md', subjectId: one, status: 'processing' };
            await startUploadPolling();
        }""",
        [one, two],
    )
    warnings = page.locator("#detailUploadWarnings")
    expect(warnings).to_be_hidden()
    page.evaluate("(id) => openSubjectDetail(id)", one)
    expect(warnings).to_contain_text("mot.md")


def test_an_older_refresh_that_ends_last_does_not_undo_a_newer_one(signed_in):
    """A sync refreshes the home screen; a subject added meanwhile must not vanish when that older reply comes in."""
    page, _, _ = signed_in
    _settle(page)
    page.evaluate("() => { FocusDeckSync.sync = async () => {}; }")
    page.evaluate(HOLD, ["/api/subjects"])
    page.evaluate("() => { window.__old = refreshAll(); }")
    page.wait_for_function("() => window.__held === 1")
    shown = page.evaluate("""async () => {
        window.fetch = window.__realFetch;
        await api('/api/subjects', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: 'Môn Ba', icon: '📘', color: '#10B981' }) });
        await refreshAll();
        const before = state.subjects.length;
        window.__release();
        await window.__old;
        return [before, state.subjects.length, document.querySelectorAll('#subjectGrid .subject-tile').length,
            (await FocusDeckDB.getAll('subjects')).length];
    }""")
    assert shown == [3, 3, 3, 3]


def test_an_older_refresh_is_still_used_when_the_newer_one_fails(signed_in):
    page, _, _ = signed_in
    _settle(page)
    page.evaluate("() => { FocusDeckSync.sync = async () => {}; }")
    page.evaluate(HOLD, ["/api/subjects"])
    page.evaluate("() => { window.__old = refreshAll(); }")
    page.wait_for_function("() => window.__held === 1")
    assert page.evaluate("""async () => {
        window.fetch = async () => { throw new TypeError('Failed to fetch'); };
        await refreshAll().catch(() => {});
        window.fetch = window.__realFetch;
        state.subjects = [];
        window.__release();
        await window.__old;
        return state.subjects.length;
    }""") == 2


def test_one_failed_request_does_not_take_level_and_streak_off_the_screen(signed_in):
    """Only /api/game and /api/progress fail. What the screen shows stays, it does not fall back to level 1."""
    page, _, _ = signed_in
    _settle(page)  # the refresh after the first sync has drawn its numbers
    page.evaluate("""() => {
        state.game = { exp: 450, level: 4, exp_into_level: 150, exp_for_next: 300, streak: 7, longest_streak: 7, at_risk: false };
        state.progress = { activity_14d: [{ date: '2026-01-01', count: 3 }] };
    }""")
    page.route("**/api/game", lambda route: route.abort())
    page.route("**/api/progress", lambda route: route.fulfill(status=503, json={"detail": "busy"}))
    page.evaluate("() => refreshAll()")
    assert page.locator("#homeLevelNum").inner_text() == "4"
    assert page.locator("#sidebarStreakCount").inner_text() == "7"
    assert page.evaluate("() => state.progress.activity_14d.length") == 1


def test_a_sync_never_sends_with_the_next_token(signed_in):
    """The sign-in changes between any two steps of a running sync."""
    page, _, _ = signed_in
    sent = page.evaluate(
        """async () => {
            const sent = [];
            const real = FocusDeckDB.getOwnedCursor.bind(FocusDeckDB);
            FocusDeckDB.getOwnedCursor = async (owner) => {
                const cursor = await real(owner);
                localStorage.setItem('auth_token', 'token-of-b');
                return cursor;
            };
            window.fetch = async (url, opts) => {
                sent.push([String(url), opts.headers.Authorization]);
                return new Response('{}');
            };
            await FocusDeckSync.sync();
            return sent;
        }"""
    )
    assert [url for url, token in sent if token == "Bearer token-of-b"] == []


def test_the_sync_badge_counts_only_the_signed_in_account(signed_in):
    page, _, _ = signed_in
    page.evaluate(
        """() => {
            const gate = new Promise((r) => { window.__release = r; });
            const real = FocusDeckDB.getPendingUploads;
            FocusDeckDB.getPendingUploads = async () => { FocusDeckDB.getPendingUploads = real; await gate; return [1, 2, 3]; };
            window.__work = FocusDeckSync.updateStatusUI();
        }"""
    )
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    shown = page.evaluate(
        """async () => {
            await FocusDeckSync.updateStatusUI();
            window.__release();
            await window.__work;
            return document.getElementById('syncStatusText').textContent;
        }"""
    )
    assert shown == "Đã đồng bộ"


def test_files_of_a_new_subject_are_queued_for_their_owner(signed_in):
    page, _, _ = signed_in
    page.evaluate("() => openAddSubjectModal()")
    page.fill("#subjName", "Môn Ba")
    page.set_input_files("#subjInitFiles", [
        {"name": f"{n}.md", "mimeType": "text/markdown", "buffer": b"# Bai\n\nNoi dung."} for n in ("a", "b")
    ])
    page.evaluate(HOLD, ["/uploads"])
    page.evaluate("() => { window.__work = handleCreateSubject({ preventDefault() {} }); }")
    page.wait_for_function("() => window.__held === 1")
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    queued = page.evaluate("async () => (await FocusDeckDB.getAll('upload_queue')).map((u) => [u.filename, u.user_id])")
    assert queued == [["b.md", "user-0"]]


@pytest.mark.parametrize("flow", ["new_subject", "retry", "more"])
def test_a_file_that_fails_after_the_change_is_queued_for_its_owner(signed_in, flow):
    page, _, (one, _) = signed_in
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(
        """([flow, id]) => {
            const real = window.fetch;
            const gate = new Promise((r) => { window.__release = r; });
            window.fetch = async (url, opts) => {
                const sends = opts?.body instanceof FormData;
                if (!sends) return real(url, opts);
                window.__held = 1;
                await gate;
                return new Response('{"detail":"x"}', { status: 500 });
            };
            const files = (input) => {
                const data = new DataTransfer();
                ['a.md', 'b.md'].forEach((name) => data.items.add(new File(['# Bai'], name)));
                document.getElementById(input).files = data.files;
            };
            if (flow === 'new_subject') {
                openAddSubjectModal();
                document.getElementById('subjName').value = 'Môn Ba';
                files('subjInitFiles');
                window.__work = handleCreateSubject({ preventDefault() {} });
            } else if (flow === 'more') {
                files('detailFileUpload');
                window.__work = handleUploadMoreDocs();
            } else {
                activeUploadJobs.old = { id: 'old', filename: 'a.md', file: new File(['# A'], 'a.md'), subjectId: id, status: 'failed' };
                window.__work = handleRetryUploadJob('old');
            }
        }""",
        [flow, one],
    )
    page.wait_for_function("() => window.__held === 1")
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    queued = page.evaluate("async () => (await FocusDeckDB.getAll('upload_queue')).map((u) => [u.filename, u.user_id])")
    assert sorted(queued) == [[name, "user-0"] for name in (["a.md"] if flow == "retry" else ["a.md", "b.md"])]


def test_an_account_change_while_hashing_a_retry_keeps_the_file(signed_in):
    page, _, (one, _) = signed_in
    page.evaluate(
        """(id) => {
            const real = computeFileSHA256;
            const gate = new Promise((r) => { window.__release = r; });
            computeFileSHA256 = async (f) => { await gate; return real(f); };
            activeUploadJobs.old = { id: 'old', filename: 'a.md', file: new File(['# A'], 'a.md'), subjectId: id, status: 'failed' };
            window.__work = handleRetryUploadJob('old');
        }""",
        one,
    )
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    queued = page.evaluate("async () => (await FocusDeckDB.getAll('upload_queue')).map((u) => [u.filename, u.user_id])")
    assert queued == [["a.md", "user-0"]]


def test_no_step_of_a_deletion_runs_for_the_next_account(signed_in):
    page, _, (one, _) = signed_in
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(
        """() => {
            window.__urls = [];
            const real = window.fetch;
            window.fetch = async (url, opts) => { window.__urls.push(String(url)); return real(url, opts); };
        }"""
    )
    page.evaluate(HOLD, [f"/subjects/{one}/documents"])
    page.evaluate("() => { window.__work = handleDeleteDoc(1); }")
    page.wait_for_function("() => window.__held === 1")
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    page.evaluate("async () => { window.__urls = []; window.__release(); await window.__work; }")
    assert [url for url in page.evaluate("() => window.__urls") if f"/subjects/{one}/" in url] == []


def test_a_mood_tapped_by_a_does_not_start_a_day_for_b(signed_in):
    page, _, (one, _) = signed_in
    page.evaluate(
        """async (id) => {
            state._pendingStartSubjectId = id;
            window.__started = 0;
            const real = window.fetch;
            window.fetch = async (url, opts) => { if (String(url).includes('/sessions/start')) window.__started += 1; return real(url, opts); };
            await selectMood('normal');
        }""",
        one,
    )
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    _settle(page)
    assert page.evaluate("() => window.__started") == 0


def test_sign_out_puts_the_whole_state_back(signed_in):
    page, _, (one, _) = signed_in
    fresh = page.evaluate("() => JSON.stringify({ ...freshState(), arena: 0 })")
    page.evaluate("(id) => launchDaySession(id, 0, 'quiz')", one)
    expect(page.locator("#studyModal")).to_be_visible()
    page.evaluate("() => { window.__arena = state.arena; }")
    page.evaluate(HOLD_STORE, "sync_queue")
    page.evaluate("() => { window.__work = submitQuizChoice(0, 'sure', false); }")
    page.wait_for_function("() => window.__txHeld === true")
    # Clearing the store waits for the held save, so the sign-out ends after it.
    page.evaluate(f"() => {{ window.__out = ({SIGN_OUT})(); }}")
    assert page.evaluate("() => JSON.stringify({ ...state, arena: 0 })") == fresh
    assert page.evaluate("() => [state.arena === window.__arena, state.arena.questions.length]") == [False, 0]
    before = page.evaluate("() => JSON.stringify(state)")
    page.evaluate("async () => { window.__releaseTx(); await window.__work; await window.__out; }")
    _settle(page)
    assert page.evaluate("() => JSON.stringify(state)") == before
    queued = page.evaluate("async () => (await FocusDeckDB.getAll('sync_queue')).map((e) => [e.type, e.user_id])")
    assert queued == [["answer", "user-0"]]


@pytest.mark.parametrize("leave", ["pill", "tab", "detail", "path"])
@pytest.mark.parametrize("start", ["day", "cards", "practice"])
def test_a_lesson_that_loads_late_does_not_open_over_another_choice(signed_in, start, leave):
    page, _, (one, two) = signed_in
    call, part = {
        "day": (f"launchDaySession({one}, 0)", "/sessions/start"),
        "cards": (f"startFreeFlashcards({one})", "/flashcards"),
        "practice": ("startPracticeSession()", "/api/practice"),
    }[start]
    page.evaluate("async (id) => { state.activeSubjectId = id; await switchTab('path'); }", one)
    page.evaluate(HOLD, [part])
    page.evaluate(f"() => {{ window.__work = {call}; }}")
    page.wait_for_function("() => window.__held === 1")
    if leave == "pill":
        page.locator("#pathSubjectPills .subj-pill", has_text="Môn Hai").click()
    else:
        page.evaluate(
            {"tab": "() => switchTab('home')", "detail": f"() => openSubjectDetail({two})",
             "path": f"() => openSubjectPathDirect({two})"}[leave]
        )
    page.evaluate("async () => { window.__release(); await window.__work; }")
    _settle(page)
    expect(page.locator("#studyModal")).to_be_hidden()
    expect(page.locator("#practiceHint")).to_be_hidden()


def test_a_start_that_waits_for_a_mood_is_dropped_when_the_user_goes_elsewhere(signed_in):
    page, _, (one, two) = signed_in
    page.evaluate("(id) => { state.today_mood = null; startSubjectStudyFlow(id); }", one)
    page.evaluate("async (id) => { closeModal('moodModal'); await openSubjectDetail(id); await selectMood('normal'); }", two)
    _settle(page)
    expect(page.locator("#studyModal")).to_be_hidden()


@pytest.mark.parametrize("cached", [0, 1])
def test_notes_of_another_subject_do_not_stay_when_offline(signed_in, cached):
    page, _, (one, two) = signed_in
    page.evaluate(
        """async ([one, two, cached]) => {
            await switchTab('notes');
            const note = (id, subject_id, title) => ({ id, subject_id, title, content_md: 'x', created_at: '2026-01-01', updated_at: '2026-01-01' });
            await FocusDeckDB.saveNotes([note(1, one, 'Của Một'), ...(cached ? [note(2, two, 'Của Hai')] : [])]);
            window.fetch = async () => { throw new TypeError('Failed to fetch'); };
            notesState().filterId = String(one); await loadNotes();
        }""",
        [one, two, cached],
    )
    notes = page.locator("#notesList")
    expect(notes).to_contain_text("Của Một")
    page.evaluate("async (two) => { notesState().filterId = String(two); await loadNotes(); }", two)
    expect(notes).not_to_contain_text("Của Một")
    if cached:
        expect(notes).to_contain_text("Của Hai")
    else:
        expect(notes.locator(".gc-o:not(.gc-moi)")).to_have_count(0)
        expect(notes).to_contain_text("Ghi chú mới")


def test_finishing_work_of_one_subject_leaves_the_dialog_of_another_alone(signed_in):
    page, _, (one, two) = signed_in
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(STARTED_HERE)
    page.set_input_files("#detailFileUpload", [{"name": "a.md", "mimeType": "text/markdown", "buffer": b"# Bai\n\nNoi dung."}])
    page.evaluate(HOLD, ["/api/uploads", f"/api/subjects/{one}"])
    page.evaluate("() => { window.__upload = handleUploadMoreDocs(); window.__delete = handleDeleteCurrentSubject(); }")
    page.wait_for_function("() => window.__held === 2")
    page.evaluate("(id) => openSubjectDetail(id)", two)
    page.evaluate(STARTED_HERE)
    page.set_input_files("#detailFileUpload", [{"name": "b.md", "mimeType": "text/markdown", "buffer": b"# Bai\n\nNoi dung."}])
    page.evaluate("async () => { window.__release(); await Promise.all([window.__upload, window.__delete]); }")
    expect(page.locator("#subjectDetailModal")).to_be_visible()
    assert page.evaluate("() => [...document.getElementById('detailFileUpload').files].map((f) => f.name)") == ["b.md"]


def test_a_slow_note_does_not_close_the_next_one(signed_in):
    page, _, _ = signed_in
    page.evaluate(HOLD, ["/api/notes"])
    page.evaluate(
        """() => {
            openNoteModal();
            document.getElementById('noteTitleInput').value = 'Một';
            document.getElementById('noteContentInput').value = 'x';
            window.__work = handleSaveNote({ preventDefault() {} });
        }"""
    )
    page.wait_for_function("() => window.__held === 1")
    page.evaluate("() => { closeModal('noteModal'); openNoteModal(); document.getElementById('noteTitleInput').value = 'Hai'; }")
    page.evaluate("async () => { window.__release(); await window.__work; }")
    expect(page.locator("#noteModal")).to_be_visible()
    assert page.evaluate("() => document.getElementById('noteTitleInput').value") == "Hai"


def test_a_slow_new_subject_does_not_replace_a_later_choice(signed_in):
    page, _, (_, two) = signed_in
    page.evaluate("() => openAddSubjectModal()")
    page.fill("#subjName", "Môn Ba")
    page.evaluate(
        """() => {
            const real = window.fetch;
            const gate = new Promise((r) => { window.__release = r; });
            window.fetch = async (url, opts) => {
                const res = await real(url, opts);
                if (opts?.method === 'POST' && String(url).endsWith('/api/subjects')) { window.__held = 1; await gate; }
                return res;
            };
            window.__work = handleCreateSubject({ preventDefault() {} });
        }"""
    )
    page.wait_for_function("() => window.__held === 1")
    page.evaluate("async (id) => { closeModal('addSubjectModal'); await openSubjectPathDirect(id); }", two)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    assert page.evaluate("() => state.activeSubjectId") == two


def test_sign_out_while_queueing_offline_files_leaves_the_button_usable(signed_in):
    page, _, (one, _) = signed_in
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(STARTED_HERE)
    page.set_input_files("#detailFileUpload", [{"name": "a.md", "mimeType": "text/markdown", "buffer": b"# Bai\n\nNoi dung."}])
    page.context.set_offline(True)
    page.evaluate(
        """() => {
            const real = computeFileSHA256;
            const gate = new Promise((r) => { window.__release = r; });
            computeFileSHA256 = async (f) => { await gate; return real(f); };
            window.__work = handleUploadMoreDocs();
        }"""
    )
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    expect(page.locator("#uploadDocBtn")).to_be_enabled()
    queued = page.evaluate("async () => (await FocusDeckDB.getAll('upload_queue')).map((u) => [u.filename, u.user_id])")
    assert queued == [["a.md", "user-0"]]


def test_a_refresh_keeps_the_subject_chosen_in_an_open_note(signed_in):
    page, _, _ = signed_in
    page.evaluate("() => openNoteModal()")
    order = page.evaluate("() => [...document.getElementById('noteSubjectSelect').options].map((o) => o.value)")
    page.locator("#noteSubjectSelect").select_option(order[-1])
    page.evaluate("() => refreshAll()")
    assert page.locator("#noteSubjectSelect").input_value() == order[-1]


FILE_A = {"name": "a.md", "mimeType": "text/markdown", "buffer": b"# Bai\n\nNoi dung."}
QUEUED = "async () => (await FocusDeckDB.getAll('upload_queue')).map((u) => [u.filename, u.user_id])"
OTHER_TAB_SIGNS_IN_B = """() => {
    localStorage.setItem('auth_user', JSON.stringify({ id: 'user-b', username: 'user-b' }));
    localStorage.setItem('auth_token', 'token-of-b');
}"""


@pytest.fixture
def other_tab(signed_in):
    page, _, _ = signed_in
    other = page.context.new_page()
    other.goto(page.url)
    page.evaluate("() => { window.__first = true; }")
    yield other
    other.close()


def test_another_tab_changes_the_account_while_files_are_being_queued(signed_in, other_tab):
    page, _, (one, _) = signed_in
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(STARTED_HERE)
    page.set_input_files("#detailFileUpload", [FILE_A])
    page.evaluate(
        """() => {
            Object.defineProperty(navigator, 'onLine', { get: () => false });
            const real = computeFileSHA256;
            const gate = new Promise((r) => { window.__release = r; });
            computeFileSHA256 = async (f) => { await gate; return real(f); };
            handleUploadMoreDocs();
        }"""
    )
    other_tab.evaluate(OTHER_TAB_SIGNS_IN_B)
    expect(page.locator("#subjectGrid")).to_be_hidden()
    expect(page.locator("#subjectDetailModal")).to_be_hidden()
    assert page.evaluate("() => window.__first"), "reloaded before the file was stored"
    page.evaluate("() => window.__release()")
    page.wait_for_function("() => window.__first === undefined")
    page.wait_for_function("() => window.FocusDeckDB")
    assert page.evaluate(QUEUED) == [["a.md", "user-0"]]


@pytest.mark.parametrize("work", ["file", "note"])
def test_another_tab_changes_the_account_while_a_request_hangs(signed_in, other_tab, work):
    page, _, (one, _) = signed_in
    asked = []
    page.route("**/api/uploads" if work == "file" else "**/api/notes", lambda route: asked.append(route))
    if work == "file":
        page.evaluate("(id) => openSubjectDetail(id)", one)
        page.evaluate(STARTED_HERE)
        page.set_input_files("#detailFileUpload", [FILE_A])
        page.evaluate("() => { handleUploadMoreDocs(); }")
    else:
        page.evaluate("() => openNoteModal()")
        page.fill("#noteTitleInput", "Của A")
        page.fill("#noteContentInput", "Nội dung")
        page.evaluate("() => { handleSaveNote({ preventDefault() {} }); }")
    page.wait_for_timeout(300)
    assert len(asked) == 1
    other_tab.evaluate(OTHER_TAB_SIGNS_IN_B)
    page.wait_for_function("() => window.__first === undefined", timeout=10000)
    page.wait_for_function("() => window.FocusDeckDB")
    if work == "file":
        assert page.evaluate(QUEUED) == [["a.md", "user-0"]]
    else:
        assert page.evaluate(
            "async () => (await FocusDeckDB.getAll('sync_queue')).filter((e) => e.type === 'note_upsert').map((e) => [e.payload.title, e.user_id])"
        ) == [["Của A", "user-0"]]


def test_documents_of_the_last_subject_are_gone_before_the_next_ones_are_read(signed_in):
    page, _, (one, two) = signed_in
    page.evaluate("(id) => openSubjectDetail(id)", one)
    expect(page.locator("#detailDocList .doc-item")).to_have_count(1)
    page.evaluate("() => closeModal('subjectDetailModal')")
    page.evaluate(
        """(id) => {
            const real = FocusDeckDB.getDocuments.bind(FocusDeckDB);
            const gate = new Promise((r) => { window.__release = r; });
            FocusDeckDB.getDocuments = async (subject) => { await gate; return real(subject); };
            window.__work = openSubjectDetail(id);
            window.__left = document.querySelectorAll('#detailDocList button, #detailQuestionGroups .chapter-group-card').length;
        }""", two)
    assert page.evaluate("() => window.__left") == 0
    expect(page.locator("#detailDocList .doc-item")).to_have_count(0)
    page.evaluate("async () => { window.__release(); await window.__work; }")
    expect(page.locator("#detailDocList .doc-item")).to_have_count(1)


@pytest.mark.parametrize(("button", "path", "start"), [
    ("uploadDocBtn", "**/api/uploads", "handleUploadMoreDocs()"),
    ("createSubjectSubmitBtn", "**/api/subjects", "handleCreateSubject({ preventDefault() {} })"),
    ("accountChangePwdBtn", "**/api/auth/change-password", "handleChangePassword({ preventDefault() {} })"),
])
def test_a_request_that_hangs_leaves_the_button_usable_for_the_next_account(signed_in, button, path, start):
    page, _, (one, _) = signed_in
    before = page.locator(f"#{button}").text_content()
    asked = []
    page.route(path, lambda route: asked.append(route) if route.request.method == "POST" else route.continue_())
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(STARTED_HERE)
    page.set_input_files("#detailFileUpload", [FILE_A])
    page.evaluate("""() => { document.getElementById('subjName').value = 'Môn Ba';
        for (const id of ['accountOldPassword', 'accountNewPassword', 'accountConfirmPassword']) document.getElementById(id).value = 'mat-khau-dai'; }""")
    page.evaluate(f"() => {{ window.__work = {start}; }}")
    page.wait_for_timeout(300)
    assert len(asked) == 1 and page.locator(f"#{button}").is_disabled()
    page.evaluate(SIGN_OUT)
    page.evaluate(SIGN_IN_B)
    assert page.evaluate("(id) => [document.getElementById(id).disabled, document.getElementById(id).textContent]", button) == [False, before]
    # B starts the same work: the late end of A's must not free the button under it.
    page.evaluate("(id) => { document.getElementById(id).disabled = true; }", button)
    asked[0].abort()
    page.evaluate("async () => { await window.__work; }")
    assert page.locator(f"#{button}").is_disabled()
