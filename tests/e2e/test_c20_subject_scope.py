"""Browser tests for C20 subject-scope leaks and DELETE /api/documents/{id}?subject_id=."""

import pytest
from playwright.sync_api import expect, sync_playwright
from test_account_scope import HOLD, STARTED_HERE, signed_in  # noqa: F401
from test_study_session import (
    SAMPLE_DOC_A,
    IsolatedServer,
    _open_authenticated_page,
    _seed_user_and_subjects,
)


def test_delete_document_sends_button_subject_even_if_another_subject_opens(signed_in):  # noqa: F811
    page, _, (one, two) = signed_in
    page.evaluate(
        """(id) => {
            window.__deleteUrls = [];
            const real = window.fetch;
            window.fetch = async (url, opts) => {
                if (opts && opts.method === 'DELETE' && String(url).includes('/api/documents/')) {
                    window.__deleteUrls.push(String(url));
                }
                return real(url, opts);
            };
            return openSubjectDetail(id);
        }""",
        one,
    )
    expect(page.locator("#detailDocList .btn-danger-outline")).to_have_count(1)
    page.evaluate("(two) => { window.askConfirm = async () => { openSubjectDetail(two); return true; }; }", two)
    page.locator("#detailDocList button", has_text="Xóa").click()
    page.wait_for_function("() => window.__deleteUrls.length === 1")
    sent_url = page.evaluate("() => window.__deleteUrls[0]")
    assert f"subject_id={one}" in sent_url
    assert f"subject_id={two}" not in sent_url
    expect(page.locator("#detailName")).to_have_text("Môn Hai")
    expect(page.locator("#detailDocList .btn-danger-outline")).to_have_count(1)


@pytest.mark.parametrize("online", [True, False])
def test_notes_filter_empties_list_same_tick_before_idb_and_drops_old_subject(signed_in, online):  # noqa: F811
    page, _, (one, two) = signed_in
    page.evaluate(
        """async ([one, two, online]) => {
            const note = (id, subject_id, subject_name, title) => ({
                id, subject_id, subject_name, title, content_md: 'body',
                created_at: '2026-01-01', updated_at: '2026-01-01'
            });
            const n1 = note(101, one, 'Môn Một', 'Note của Một');
            const n2 = note(102, two, 'Môn Hai', 'Note của Hai');
            await FocusDeckDB.saveNotes([n1, n2]);
            if (online) {
                const real = window.fetch;
                window.fetch = async (url, opts) => {
                    if (String(url).includes('/api/notes')) {
                        const subj = new URL(url, location.origin).searchParams.get('subject_id');
                        const data = Number(subj) === one ? [n1] : Number(subj) === two ? [n2] : [n1, n2];
                        return new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } });
                    }
                    return real(url, opts);
                };
            } else {
                window.fetch = async () => { throw new TypeError('Failed to fetch'); };
            }
            await switchTab('notes');
            notesState().filterId = String(one);
            await loadNotes();
        }""",
        [one, two, online],
    )
    notes_list = page.locator("#notesList")
    expect(notes_list).to_contain_text("Note của Một")
    expect(notes_list.locator(".gc-o:not(.gc-moi)")).to_have_count(1)

    # Hold back IndexedDB.getNotes and change filter -> list and sheets must vanish in the same tick.
    same_tick = page.evaluate(
        """(two) => {
            const realGetNotes = FocusDeckDB.getNotes.bind(FocusDeckDB);
            window.__idbGates = [];
            FocusDeckDB.getNotes = (subjId) => new Promise((resolve) => {
                window.__idbGates.push(() => realGetNotes(subjId).then(resolve));
            });
            document.querySelector(`#gcLoc button[data-subject-id="${two}"]`).click();
            return {
                cards: document.querySelectorAll('#notesList .gc-o:not(.gc-moi)').length,
                buttons: document.querySelectorAll('#notesList button').length,
                text: document.getElementById('notesList').innerText,
            };
        }""",
        two,
    )
    assert same_tick["cards"] == 0
    assert same_tick["buttons"] == 0
    assert "Note của Một" not in same_tick["text"]

    page.evaluate("() => { while (window.__idbGates.length) window.__idbGates.shift()(); }")
    expect(notes_list).to_contain_text("Note của Hai")
    expect(notes_list).not_to_contain_text("Note của Một")


@pytest.mark.parametrize("online", [True, False])
def test_notes_old_subject_never_comes_back_on_a_b_a_race(signed_in, online):  # noqa: F811
    page, _, (one, two) = signed_in
    page.evaluate(
        """async ([one, two, online]) => {
            const note = (id, subject_id, subject_name, title) => ({
                id, subject_id, subject_name, title, content_md: 'body',
                created_at: '2026-01-01', updated_at: '2026-01-01'
            });
            await FocusDeckDB.saveNotes([
                note(201, one, 'Môn Một', 'Mới của Một'),
                note(202, two, 'Môn Hai', 'Của Hai'),
            ]);
            let firstCall = false, firstFetch = false;  // armed once the page is open
            FocusDeckDB.getNotes = async (subjId) => {
                if (!online && firstCall && subjId === one) {
                    firstCall = false;
                    await new Promise((r) => { window.__releaseOldOneIdb = r; });
                    return [note(201, one, 'Môn Một', 'Cũ của Một')];
                }
                if (subjId === one) return [note(201, one, 'Môn Một', 'Mới của Một')];
                if (subjId === two) return [note(202, two, 'Môn Hai', 'Của Hai')];
                return [];
            };
            if (online) {
                const real = window.fetch;
                window.fetch = async (url, opts) => {
                    if (String(url).includes('/api/notes')) {
                        const subj = Number(new URL(url, location.origin).searchParams.get('subject_id'));
                        if (firstFetch && subj === one) {
                            firstFetch = false;
                            await new Promise((r) => { window.__releaseOldOneNet = r; });
                            return new Response(JSON.stringify([note(201, one, 'Môn Một', 'Cũ của Một')]), {
                                status: 200, headers: { 'Content-Type': 'application/json' },
                            });
                        }
                        const data = subj === one
                            ? [note(201, one, 'Môn Một', 'Mới của Một')]
                            : [note(202, two, 'Môn Hai', 'Của Hai')];
                        return new Response(JSON.stringify(data), {
                            status: 200, headers: { 'Content-Type': 'application/json' },
                        });
                    }
                    return real(url, opts);
                };
            } else {
                window.fetch = async () => { throw new TypeError('Failed to fetch'); };
            }
            await switchTab('notes');
            firstCall = firstFetch = true;
            notesState().filterId = String(one);
            window.__oldOne = loadNotes();
            while (!window.__releaseOldOneIdb && !window.__releaseOldOneNet) await new Promise((r) => setTimeout(r, 5));
            notesState().filterId = String(two);
            await loadNotes();
            notesState().filterId = String(one);
            await loadNotes();
        }""",
        [one, two, online],
    )
    notes_list = page.locator("#notesList")
    expect(notes_list).to_contain_text("Mới của Một")
    page.evaluate(
        """async () => {
            if (window.__releaseOldOneIdb) window.__releaseOldOneIdb();
            if (window.__releaseOldOneNet) window.__releaseOldOneNet();
            await window.__oldOne;
        }"""
    )
    page.wait_for_timeout(200)
    expect(notes_list).to_contain_text("Mới của Một")
    expect(notes_list).not_to_contain_text("Cũ của Một")


def test_new_note_starts_with_notes_filter_subject(signed_in):  # noqa: F811
    page, _, (one, two) = signed_in
    page.evaluate(
        """async ([one, two]) => {
            state.activeSubjectId = one;
            await switchTab('notes');
            document.querySelector('#gcLoc button[data-subject-id=""]').click();
            openNoteModal();
        }""",
        [one, two],
    )
    assert page.locator("#noteSubjectSelect").input_value() == str(one)
    page.evaluate("() => closeModal('noteModal')")

    page.evaluate(
        """(two) => {
            document.querySelector(`#gcLoc button[data-subject-id="${two}"]`).click();
            openNoteModal();
        }""",
        two,
    )
    assert page.locator("#noteSubjectSelect").input_value() == str(two)


def test_dialog_switch_clears_picker_and_enables_upload_button_while_a_runs(signed_in):  # noqa: F811
    page, _, (one, two) = signed_in
    # Case 1: chosen but not uploaded in A -> gone in B
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(STARTED_HERE)
    page.set_input_files("#detailFileUpload", [{"name": "a.md", "mimeType": "text/markdown", "buffer": b"# A\n\nText."}])
    assert page.evaluate("() => [...document.getElementById('detailFileUpload').files].map((f) => f.name)") == ["a.md"]
    page.evaluate("(id) => openSubjectDetail(id)", two)
    assert page.evaluate("() => [...document.getElementById('detailFileUpload').files].map((f) => f.name)") == []
    expect(page.locator("#uploadDocBtn")).to_be_enabled()

    # Case 2: while A's upload still runs, B's picker is empty and upload button is enabled
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(STARTED_HERE)
    page.set_input_files("#detailFileUpload", [{"name": "a.md", "mimeType": "text/markdown", "buffer": b"# A\n\nText."}])
    page.evaluate(HOLD, ["/api/uploads"])
    page.evaluate("() => { window.__uploadA = handleUploadMoreDocs(); }")
    page.wait_for_function("() => window.__held === 1")
    expect(page.locator("#uploadDocBtn")).to_be_disabled()

    page.evaluate("(id) => openSubjectDetail(id)", two)
    assert page.evaluate("() => [...document.getElementById('detailFileUpload').files].map((f) => f.name)") == []
    expect(page.locator("#uploadDocBtn")).to_be_enabled()

    page.evaluate("async () => { window.__release(); await window.__uploadA; }")
    expect(page.locator("#uploadDocBtn")).to_be_enabled()


def test_upload_button_is_free_while_the_first_progress_request_never_ends(signed_in):  # noqa: F811
    page, _, (one, _two) = signed_in
    page.evaluate("(id) => openSubjectDetail(id)", one)
    page.evaluate(STARTED_HERE)
    page.set_input_files("#detailFileUpload", [{"name": "b.md", "mimeType": "text/markdown", "buffer": b"# B\n\nOther text."}])
    page.evaluate("""() => {
        FocusDeckSync.sync = async () => {}; // It asks for the jobs too: only the upload's own requests count here.
        const real = window.fetch;
        window.__asked = 0;
        window.fetch = (url, opts) => String(url).includes('/api/jobs?') && ++window.__asked === 1
            ? new Promise((_, fail) => opts.signal.addEventListener('abort', () => fail(opts.signal.reason)))
            : real(url, opts);
    }""")
    page.locator("#uploadDocBtn").click()
    page.wait_for_function("() => window.__asked === 1")
    expect(page.locator("#uploadDocBtn")).to_be_enabled(timeout=1000)
    page.wait_for_timeout(2600)
    assert page.evaluate("() => window.__asked") == 1, "a second request was sent while the first one was open"
    # The first request ends by itself, the next one brings the result.
    page.wait_for_function(
        "() => { const all = Object.values(activeUploadJobs); return all.length === 1 && all[0].status === 'ready'; }", timeout=9000)


def test_path_old_reply_after_a_b_a_writes_neither_screen_nor_idb():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(
            srv.url, [("Môn Một", SAMPLE_DOC_A, 2), ("Môn Hai", SAMPLE_DOC_A, 2)]
        )
        first, second = seeded[0]["id"], seeded[1]["id"]
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        page.wait_for_function("() => state.subjects.length === 2")
        try:
            page.evaluate(
                """(first) => {
                    const real = window.fetch;
                    let held = false;
                    let n = 0;
                    const gate = new Promise((r) => { window.__release = r; });
                    window.fetch = async (url, opts) => {
                        const isFirst = !held && String(url).includes(`/subjects/${first}/path`);
                        if (isFirst) held = true;
                        const res = await real(url, opts);
                        if (!String(url).includes(`/subjects/${first}/path`)) return res;
                        const data = await res.json();
                        if (isFirst) {
                            window.__held = true;
                            await gate;
                            data.correct = 999;
                            data.answers = 1000;
                        } else {
                            n += 1;
                            data.correct = 110 + n;
                            data.answers = 1000;
                        }
                        return new Response(JSON.stringify(data), {
                            status: 200, headers: { 'Content-Type': 'application/json' },
                        });
                    };
                    state.activeSubjectId = first;
                    switchTab('path');
                }""",
                first,
            )
            page.wait_for_function("() => window.__held === true")
            page.evaluate("(id) => selectPathSubject(id)", second)
            expect(page.locator("#pathActiveSubjectName")).to_contain_text("Môn Hai")
            page.evaluate("(id) => selectPathSubject(id)", first)
            expect(page.locator("#pathActiveSubjectName")).to_contain_text("Môn Một")
            expect(page.locator("#railDonutCount")).to_have_text("111 câu")

            page.evaluate("() => window.__release()")
            page.wait_for_timeout(400)

            expect(page.locator("#railDonutCount")).to_have_text("111 câu")
            cached_correct = page.evaluate(
                "async (id) => (await FocusDeckDB.getMeta(`path_${id}`, null))?.correct",
                first,
            )
            assert cached_correct == 111
        finally:
            context.close()
            browser.close()
