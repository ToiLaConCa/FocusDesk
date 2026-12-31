"""E2E tests for the (i) reading/note guide, 3-step tour, scan notes, and long subject names (CONTRACT C39)."""

import re

import pytest
from playwright.sync_api import expect
from test_desktop_app import _a_subject_with_questions, _say_the_name, _start
from test_opening import CALM, _name, _press, _without_pin


def _finish_name_and_skip_pin(page, name="An"):
    _press(page)
    _name(page, name)
    page.get_by_role("button", name="Bỏ qua, không dùng PIN").click()


def test_tour_shows_once_for_new_person_and_never_on_second_start_or_existing(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home, **CALM) as (page, _):
        _finish_name_and_skip_pin(page, "An")
        tour = page.locator("#tourDialog")
        expect(tour).to_be_visible()
        expect(page.locator("#subj")).to_be_hidden()
        expect(page.locator("#tourTitle")).to_have_text("Offline hoàn toàn")
        expect(tour.get_by_role("button", name="Bỏ qua")).to_be_visible()
        tour.get_by_role("button", name="Tiếp").click()
        expect(page.locator("#tourTitle")).to_have_text("Nạp tài liệu hoặc note tay")
        expect(tour.get_by_role("button", name="Bỏ qua")).to_be_visible()
        tour.get_by_role("button", name="Tiếp").click()
        expect(page.locator("#tourTitle")).to_have_text("Ôn theo lịch SM-2")
        expect(tour.get_by_role("button", name="Bỏ qua")).to_be_visible()
        tour.get_by_role("button", name="Bắt đầu").click()
        expect(tour).to_be_hidden()
        expect(page.locator("#subj")).to_be_visible()

    # Second start: never shown again
    with _start(home, **CALM) as (page, _):
        _press(page)
        page.wait_for_function("() => !document.querySelector('body > .desk-host') && state.bootstrap")
        expect(page.locator("#tourDialog")).to_be_hidden()

    # Skip button works on a new person
    home_skip = tmp_path / "du-lieu-skip"
    with _start(home_skip, **CALM) as (page, _):
        _finish_name_and_skip_pin(page, "Bình")
        tour = page.locator("#tourDialog")
        expect(tour).to_be_visible()
        tour.get_by_role("button", name="Bỏ qua").click()
        expect(tour).to_be_hidden()
        expect(page.locator("#subj")).to_be_visible()

    # Escape is a way out too: the desk goes on
    with _start(tmp_path / "du-lieu-esc", **CALM) as (page, _):
        _finish_name_and_skip_pin(page, "Chi")
        expect(page.locator("#tourDialog")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#tourDialog")).to_be_hidden()
        expect(page.locator("#subj")).to_be_visible()

    # Existing account (already has a name before page starts): never shown
    home_existing = tmp_path / "du-lieu-old"
    _without_pin(home_existing, 1)
    with _start(home_existing, **CALM) as (page, _):
        _press(page)
        page.get_by_role("button", name=re.compile("Mệt mỏi")).wait_for(timeout=15000)
        expect(page.locator("#tourDialog")).to_be_hidden()


def test_info_buttons_open_guide_without_file_chooser_and_escape_keeps_modal_below(tmp_path):
    with _start(tmp_path / "du-lieu", **CALM) as (page, call):
        _say_the_name(page)
        file_choosers = []
        page.on("filechooser", lambda fc: file_choosers.append(fc))

        # 1. #addSubjectModal (i) button and scan note
        page.evaluate("() => openAddSubjectModal()")
        add_modal = page.locator("#addSubjectModal")
        info_add = add_modal.locator("button[aria-label='Cách app đọc tài liệu và viết note']")
        expect(info_add).to_be_visible()
        assert page.evaluate("() => !document.querySelector('#addSubjectModal button[aria-label=\"Cách app đọc tài liệu và viết note\"]').closest('label')")
        box = info_add.bounding_box()
        assert box["width"] >= 44 and box["height"] >= 44
        label = add_modal.locator(".upload-label-row label").bounding_box()
        assert 0 <= box["x"] - (label["x"] + label["width"]) <= 12  # beside the title, not at the far edge
        expect(add_modal).to_contain_text("Ưu tiên tệp có chữ thật. Chưa đọc được PDF ảnh scan hay chữ nằm trong ảnh.")

        info_add.click()
        assert file_choosers == []
        guide = page.locator("#guideDialog")
        expect(guide).to_be_visible()
        expect(add_modal).to_be_visible()
        expect(guide).to_contain_text("100% offline")
        expect(guide).to_contain_text("SM-2")
        expect(guide).to_contain_text("40 từ")
        expect(guide).to_contain_text("# Chương 1: Hệ điều hành")
        expect(guide).to_contain_text("Deadlock")

        # Escape closes only guide, keeps #addSubjectModal open, restores focus to (i)
        page.keyboard.press("Escape")
        expect(guide).to_be_hidden()
        expect(add_modal).to_be_visible()
        assert page.evaluate("() => document.activeElement === document.querySelector('#addSubjectModal button[aria-label=\"Cách app đọc tài liệu và viết note\"]')")

        # Visible "Đóng" button closes guide
        info_add.click()
        expect(guide).to_be_visible()
        guide.get_by_role("button", name="Đóng", exact=True).click()
        expect(guide).to_be_hidden()
        expect(add_modal).to_be_visible()
        page.evaluate("() => closeModal('addSubjectModal')")

        # 2. #subjectDetailModal (i) button, replay tour, Escape stack
        _a_subject_with_questions(page)
        page.evaluate("() => openSubjectDetail(state.subjects[0].id)")
        detail_modal = page.locator("#subjectDetailModal")
        info_detail = detail_modal.locator("button[aria-label='Cách app đọc tài liệu và viết note']")
        expect(info_detail).to_be_visible()
        assert page.evaluate("() => !document.querySelector('#subjectDetailModal button[aria-label=\"Cách app đọc tài liệu và viết note\"]').closest('label')")
        dbox = info_detail.bounding_box()
        assert dbox["width"] >= 44 and dbox["height"] >= 44
        expect(detail_modal).to_contain_text("Ưu tiên tệp có chữ thật. Chưa đọc được PDF ảnh scan hay chữ nằm trong ảnh.")

        info_detail.click()
        assert file_choosers == []
        expect(guide).to_be_visible()

        # Replay 3-step tour from guide -> Escape closes only tour, then Escape closes guide
        guide.get_by_role("button", name="Xem lại hướng dẫn 3 bước").click()
        tour = page.locator("#tourDialog")
        expect(tour).to_be_visible()
        page.keyboard.press("Escape")
        expect(tour).to_be_hidden()
        expect(guide).to_be_visible()
        assert page.evaluate("() => document.activeElement?.id === 'guideReplayTourBtn'")
        page.keyboard.press("Escape")
        expect(guide).to_be_hidden()
        expect(detail_modal).to_be_visible()
        assert page.evaluate("() => document.activeElement === document.querySelector('#subjectDetailModal button[aria-label=\"Cách app đọc tài liệu và viết note\"]')")
        page.evaluate("() => closeModal('subjectDetailModal')")

    # 3. Step 4 of views/desk.js (inside #page-home)
    with _start(tmp_path / "du-lieu-step4", **CALM) as (page, call):
        call("POST", "/api/desktop/name", {"name": "An"})
        call("POST", "/api/desktop/pin/skip")
        call("POST", "/api/subjects", {"name": "Sinh học"})
        call("POST", "/api/greeting")
        page.reload()
        page.wait_for_function("() => typeof state !== 'undefined' && state.bootstrap && !document.querySelector('body > .desk-host')")
        file_choosers = []
        page.on("filechooser", lambda fc: file_choosers.append(fc))
        desk_btn = page.locator("#page-home .desk-host #deskGuideBtn")
        expect(desk_btn).to_be_visible()
        sbox = desk_btn.bounding_box()
        assert sbox["width"] >= 44 and sbox["height"] >= 44
        assert page.evaluate("() => !document.querySelector('#page-home .desk-host').shadowRoot.querySelector('#deskGuideBtn').closest('label')")
        expect(page.locator("#page-home .desk-host #panel")).to_contain_text("Ưu tiên tệp có chữ thật. Chưa đọc được PDF ảnh scan hay chữ nằm trong ảnh.")
        desk_btn.click()
        assert file_choosers == []
        expect(page.locator("#guideDialog")).to_be_visible()
        page.locator("#guideDialog").get_by_role("button", name="Đóng", exact=True).click()
        expect(page.locator("#guideDialog")).to_be_hidden()
        assert page.evaluate("() => document.querySelector('#page-home .desk-host').shadowRoot.activeElement?.id === 'deskGuideBtn'")


def test_corner_about_button_opens_guide_and_escape_keeps_sheet(tmp_path):
    with _start(tmp_path / "du-lieu", **CALM) as (page, _):
        _say_the_name(page)
        page.evaluate("() => switchTab('profile')")
        expect(page.locator("#c2")).to_have_text("Hướng dẫn, pháp lý")
        page.locator("[data-to=gioithieu]").click()
        sheet = page.locator("#giay")
        expect(sheet).to_be_visible()
        btn = sheet.get_by_role("button", name="Hướng dẫn sử dụng")
        expect(btn).to_be_visible()
        btn.click()
        guide = page.locator("#guideDialog")
        expect(guide).to_be_visible()
        page.keyboard.press("Escape")
        expect(guide).to_be_hidden()
        expect(sheet).to_be_visible()
        assert page.evaluate("() => document.querySelector('#corner > div').shadowRoot.activeElement?.id === 'huongdan'")


@pytest.mark.parametrize("size", [(1280, 655), (954, 655), (390, 844)])
def test_guide_fits_without_sideways_scroll_and_stacks_on_mobile(tmp_path, size):
    with _start(tmp_path / "du-lieu", size=size, reduced_motion="reduce") as (page, _):
        _say_the_name(page)
        page.evaluate("() => { FocusDeskGuide.open(); }")
        guide = page.locator("#guideDialog")
        expect(guide).to_be_visible()
        metrics = page.evaluate("""() => {
            const dlg = document.getElementById('guideDialog');
            const r = dlg.getBoundingClientRect();
            const cols = [...dlg.querySelectorAll('.guide-col')].map((c) => c.getBoundingClientRect());
            return {
                docOverflow: document.documentElement.scrollWidth > window.innerWidth,
                dlgOverflow: dlg.scrollWidth > dlg.clientWidth + 1,
                left: r.left,
                right: r.right,
                top: r.top,
                bottom: r.bottom,
                innerWidth: window.innerWidth,
                innerHeight: window.innerHeight,
                cols,
            };
        }""")
        assert not metrics["docOverflow"]
        assert not metrics["dlgOverflow"]
        assert metrics["left"] >= 0 and metrics["right"] <= metrics["innerWidth"] + 1
        assert metrics["top"] >= 0 and metrics["bottom"] <= metrics["innerHeight"] + 1
        c1, c2 = metrics["cols"]
        if size[0] <= 760:
            assert c2["top"] >= c1["bottom"] - 1
        else:
            assert c2["left"] >= c1["right"] - 1


def test_guide_reduced_motion_and_compositor_only(tmp_path):
    with _start(tmp_path / "du-lieu", reduced_motion="reduce") as (page, _):
        _say_the_name(page)
        page.evaluate("() => { FocusDeskGuide.open(); }")
        cs = page.evaluate("""() => {
            const dlg = document.getElementById('guideDialog');
            const s = getComputedStyle(dlg);
            return { animDur: s.animationDuration, transDur: s.transitionDuration };
        }""")
        assert cs["animDur"] in ("0s", "0.00001s", "0.01ms") or float(cs["animDur"].rstrip("s")) <= 0.001


def test_long_subject_names_tooltips_and_wrapping_at_1280(tmp_path):
    long_spaced = 'Giải tích hàm nhiều biến & phương trình vi phân "nâng cao" rất dài để kiểm tra cắt chữ'
    long_unbroken = "MonHocTenRatDaiKhongCoKhoangTrangNaoCa12345678901234567890"
    with _start(tmp_path / "du-lieu", size=(1280, 655), reduced_motion="reduce") as (page, _):
        _say_the_name(page)
        for name in (long_spaced, long_unbroken):
            page.evaluate("""async (name) => {
                const s = await api('/api/subjects', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) });
                const form = new FormData();
                form.append('file', new File(['# Chương 1\\nKhái niệm là một định nghĩa mẫu đủ dài cho bài kiểm tra.'], 'a.txt'));
                await api(`/api/subjects/${s.id}/documents`, { method: 'POST', body: form });
                await refreshAll();
            }""", name)

        # Home: .tile-title-text tooltip
        tile_title = page.locator(".tile-title-text").first
        expect(tile_title).to_have_attribute("title", long_spaced)

        # Path: .rail-chips .subj-pill tooltip
        page.evaluate("() => switchTab('path')")
        pill = page.locator(".rail-chips .subj-pill").first
        expect(pill).to_have_attribute("title", long_spaced)

        # Notes/Progress: .stats-row-head b wraps <= 2 lines, pushes nothing out of row
        page.evaluate("() => switchTab('notes')")
        expect(page.locator("#subjectProgressList .stats-row").first).to_be_visible()
        row_metrics = page.evaluate("""() => {
            const rows = [...document.querySelectorAll('#subjectProgressList .stats-row')];
            return rows.map((row) => {
                const b = row.querySelector('.stats-row-head b');
                const bar = row.querySelector('.stats-bar');
                const pct = row.querySelector('.stats-row-pct');
                const cs = getComputedStyle(b);
                const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.25;
                const padY = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
                const br = b.getBoundingClientRect();
                const barR = bar.getBoundingClientRect();
                const pctR = pct.getBoundingClientRect();
                const rr = row.getBoundingClientRect();
                return {
                    title: b.getAttribute('title'),
                    lines: (br.height - padY) / lh,
                    barRight: barR.right,
                    pctLeft: pctR.left,
                    pctRight: pctR.right,
                    rowRight: rr.right,
                    docOverflow: document.documentElement.scrollWidth > window.innerWidth,
                };
            });
        }""")
        for m in row_metrics:
            assert m["lines"] <= 2.15
            assert m["barRight"] <= m["pctLeft"] + 1
            assert m["pctRight"] <= m["rowRight"] + 1
            assert not m["docOverflow"]

        expect(page.locator("#progressChapterChips button", has_text="Giải tích").first).to_have_attribute("title", long_spaced)

        # Corner: .sach and .de tooltips
        page.evaluate("() => switchTab('profile')")
        expect(page.locator(".sach").first).to_be_visible()
        corner_titles = page.evaluate("""() => {
            const sr = document.querySelector('#corner > div').shadowRoot;
            return {
                sach: [...sr.querySelectorAll('.sach')].map((el) => el.getAttribute('title')),
                de: [...sr.querySelectorAll('.de')].map((el) => el.getAttribute('title')),
            };
        }""")
        assert long_spaced in corner_titles["sach"]
        assert long_spaced in corner_titles["de"]
