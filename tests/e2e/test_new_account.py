"""The installed app with nothing to study yet: every tab says what is missing, and one button leads to the desk on Trang chủ."""

import pytest
from desktop_app import data_of
from playwright.sync_api import expect
from test_desktop_app import _start
from test_opening import _studied

IN = "() => typeof state !== 'undefined' && state.bootstrap && !document.querySelector('body > .desk-host')"
FEW = "\n\n".join(f"Khái niệm {k} là thành phần thứ {k} của hệ thống sinh học trong cơ thể." for k in range(1, 9))


def _in(page, call, subject=None):
    call("POST", "/api/desktop/name", {"name": "An"})
    call("POST", "/api/desktop/pin/skip")
    if subject:
        call("POST", "/api/subjects", {"name": subject})
    call("POST", "/api/greeting")
    page.reload()
    page.wait_for_function(IN)


@pytest.mark.parametrize("size", [(1280, 655), (954, 655), (390, 844)])
def test_every_tab_leads_to_the_first_course(tmp_path, size):
    with _start(tmp_path / "du-lieu", size, reduced_motion="reduce") as (page, call):
        _in(page, call)
        expect(page.locator("#page-home #subj")).to_be_visible()
        expect(page.locator("#panel header small")).to_be_hidden()
        assert page.evaluate("() => { const p = document.querySelector('#page-home > .desk-host').shadowRoot.querySelector('#panel'); return p.scrollWidth <= p.clientWidth; }")
        for tab, scene in (("path", "#newSign"), ("notes", "#newNotes")):
            page.locator(f".bottom-nav [data-tab={tab}]").click()
            expect(page.locator(scene)).to_be_visible()
            assert page.locator("#page-home > .desk-host").count() == 0, "a desk nobody sees does not burn"
            shown = page.locator("body").inner_text()
            assert not [bad for bad in ("DAY 0", "0/0", "Chưa có dữ liệu", "Day 0") if bad in shown], shown
            page.wait_for_function("() => document.documentElement.scrollWidth <= innerWidth", timeout=3000)  # the page has slid in
            if tab == "path":
                page.locator("#railMap #nextDayBtn").click()
                assert page.locator("#railPop").count() == 0
            page.locator(scene).get_by_role("button", name="Thêm môn đầu tiên").click()
            expect(page.locator("#page-home #subj")).to_be_visible()


def test_from_the_desk_to_the_first_questions(tmp_path):
    with _start(tmp_path / "du-lieu", reduced_motion="reduce") as (page, call):
        _in(page, call)
        page.locator("#subj").fill("Sinh học")
        page.keyboard.press("Enter")
        page.locator("#page-home input[type=file]").wait_for(state="attached")
        assert call("GET", "/api/subjects")[1][0]["name"] == "Sinh học"
        page.evaluate("() => switchTab('path')")
        expect(page.locator("#newSign button")).to_have_text("Thêm tài liệu đầu tiên")
        page.evaluate("() => switchTab('home')")
        page.locator("#page-home input[type=file]").set_input_files({"name": "a.txt", "mimeType": "text/plain", "buffer": FEW.encode()})
        page.wait_for_function("async () => (await api('/api/subjects'))[0].question_count > 0", timeout=20000)
        page.evaluate("() => switchTab('path')")
        expect(page.locator("#newSign")).to_be_hidden()
        page.evaluate("() => switchTab('home')")
        expect(page.locator("#subjectGrid")).to_contain_text("Sinh học")
        assert page.locator(".desk-host").count() == 0


def test_somebody_who_studied_keeps_the_calendar_and_the_notes(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home, reduced_motion="reduce") as (page, call):
        call("POST", "/api/desktop/name", {"name": "An"})
        call("POST", "/api/subjects", {"name": "Cũ"})
        assert data_of(home).is_dir()
        _studied(home, 1, 2)
        _in(page, call)
        page.evaluate("() => switchTab('notes')")
        expect(page.locator("#activityHeatmap")).to_be_visible()
        expect(page.locator("#newNotes")).to_be_hidden()
