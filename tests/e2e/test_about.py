"""The sheet "Giới thiệu" of the installed app: opened from its drawer, all of it plain text."""

import pytest
from playwright.sync_api import expect
from test_desktop_app import _a_subject_with_questions, _say_the_name, _start


@pytest.mark.parametrize("size", [(1280, 655), (954, 655), (390, 844)])
def test_about_is_a_drawer_of_the_corner(size, tmp_path):
    with _start(tmp_path / "<b>du-lieu", size, reduced_motion="reduce") as (page, _):
        _say_the_name(page)
        page.evaluate("() => switchTab('profile')")
        page.locator("[data-to=gioithieu]").click()
        sheet = page.locator("#giay")
        expect(sheet.locator("#gt")).to_have_text("Giới thiệu & Pháp lý")
        expect(sheet.locator("#ban")).to_have_text("Phiên bản Beta 1.0.0 (số kỹ thuật 1.0.0)")
        expect(sheet.locator("#them p").nth(1)).to_contain_text("Mã nguồn: ")
        expect(sheet).to_contain_text("chỉ lưu trên máy này")
        expect(sheet.locator("#them code")).to_have_text(str(tmp_path / "<b>du-lieu"))
        assert sheet.locator("b").count() == 0
        expect(sheet.locator("#them summary")).to_have_text(["Chính sách quyền riêng tư, toàn văn", "Giấy phép của FocusDesk", "Ghi nhận bản quyền (NOTICE)", "Nguồn dữ liệu từ", "Viet74K-GPL2"])
        expect(sheet).to_contain_text("GPL-3.0")
        expect(sheet).to_contain_text("Copyright (C) 2026 ToiLaConCa")
        for nth, text in enumerate(("không yêu cầu email hay mật khẩu", "GNU GENERAL PUBLIC LICENSE", "OpenSSL 4.0.3", "Hồ Ngọc Đức")):
            sheet.locator("#them summary").nth(nth).click()
            expect(sheet.locator("#them pre").nth(nth)).to_contain_text(text)
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
        box = sheet.bounding_box()
        assert box["y"] >= 0 and box["y"] + box["height"] <= size[1]
        page.keyboard.press("Escape")
        expect(sheet).to_be_hidden()


def test_a_short_subject_name_has_no_scroll_bar(tmp_path):
    """The bar shows in the window of the app; the test browser hides all of them."""
    with _start(tmp_path / "x") as (page, _):
        _say_the_name(page)
        for name in ("Sinh", "Ngữ văn ỹ g"):
            page.evaluate("""async (name) => {
                const subject = await api('/api/subjects', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) });
                await refreshAll();
                openSubjectDetail(subject.id);
            }""", name)
            expect(page.locator("#detailName")).to_have_text(name)
            assert page.evaluate("() => { const box = document.getElementById('detailName').parentElement; return box.scrollHeight - box.clientHeight; }") == 0
            page.evaluate("() => closeModal('subjectDetailModal')")


def test_a_window_put_beside_another_one_keeps_the_week_in_its_card(tmp_path):
    with _start(tmp_path / "x", (939, 1000)) as (page, _):
        _say_the_name(page)
        _a_subject_with_questions(page)
        expect(page.locator("#streakWeekDays .day-circle")).to_have_count(7)
        for width, day in ((939, None), (1280, 28)):
            page.set_viewport_size({"width": width, "height": 1000})
            assert page.evaluate("() => { const box = document.getElementById('streakWeekDays'); return box.scrollWidth - box.clientWidth; }") == 0
            size = page.locator("#streakWeekDays .day-flame-wrap").first.bounding_box()
            assert abs(size["width"] - size["height"]) < 0.5 and (day is None or size["width"] == day)


def test_the_day_map_stays_readable_beside_another_window(tmp_path):
    with _start(tmp_path / "x", (939, 1000)) as (page, _):
        _say_the_name(page)
        _a_subject_with_questions(page)
        page.evaluate("async () => { await refreshAll(); switchTab('path'); }")
        expect(page.locator("#railMap .rail-node").first).to_be_visible()
        page.evaluate("() => Promise.all(document.getElementById('page-path').getAnimations({ subtree: true }).filter((a) => a.effect.getTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {})))")
        assert page.locator("#railMid").bounding_box()["width"] > 400
        centres = page.evaluate("""() => [...document.querySelectorAll('#railMap .rail-node')].map((node) => {
            const box = node.getBoundingClientRect();
            return [box.x + box.width / 2, box.y + box.height / 2, box.width];
        })""")
        assert len(centres) > 10
        for (x1, y1, w1), (x2, y2, w2) in zip(centres, centres[1:], strict=False):
            assert ((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5 > (w1 + w2) / 2 * 0.85  # beside each other, not one on the other
