"""Góc học, the tab "Cá nhân" of the installed app (CONTRACT C35 to C38): real numbers, and every drawer does what it says."""

import base64
import io
import re
import sqlite3
import zipfile
from pathlib import Path

from desktop_app import data_of
from playwright.sync_api import expect
from test_desktop_app import _a_subject_with_questions, _say_the_name, _start
from test_opening import _studied

PIXEL = "() => { const c = document.createElement('canvas'); c.width = 300; c.height = 400; c.getContext('2d').fillRect(0, 0, 200, 200); return c.toDataURL('image/png').split(',')[1]; }"
IN = "() => typeof state !== 'undefined' && state.bootstrap && !document.querySelector('body > .desk-host')"


def _corner(page, call, subject=True, *days_ago, home=None):
    """A person without a PIN stands in the corner. The greeting of the day has been given."""
    call("POST", "/api/desktop/name", {"name": "An"})
    call("POST", "/api/desktop/pin/skip")
    if subject:
        call("POST", "/api/subjects", {"name": "<b>Sinh</b>"})
        _studied(home, *days_ago)
    call("POST", "/api/greeting")
    page.reload()
    page.wait_for_function(IN)
    page.evaluate("() => switchTab('profile')")
    expect(page.locator("#ten")).to_have_text("An")


def test_a_new_person_sees_no_invented_number(tmp_path):
    with _start(tmp_path / "du-lieu", reduced_motion="reduce") as (page, call):
        _corner(page, call, subject=False)
        expect(page.locator(".trongthe")).to_be_visible()
        expect(page.locator("#corner dl")).to_be_hidden()
        page.get_by_role("button", name="Thêm môn đầu tiên").click()
        expect(page.locator("#page-home #subj")).to_be_visible()


def test_the_numbers_are_those_of_the_server(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home, reduced_motion="reduce") as (page, call):
        _corner(page, call, True, 0, 1, 2, 5, home=home)
        game, usage = call("GET", "/api/game")[1], call("GET", "/api/usage")[1]
        expect(page.locator("#corner [data-n=chuoi]")).to_have_text(str(game["streak"]))
        expect(page.locator("#corner [data-n=lam]")).to_have_text("4")
        expect(page.locator("#cap")).to_have_text(f"Cấp {game['level']}")
        expect(page.locator("#tep")).to_have_text(f"{usage['subjects']} môn, {usage['documents']} tài liệu")
        expect(page.locator(".sach b")).to_have_text("<b>Sinh</b>")
        expect(page.locator("#dau")).to_have_class("dau roi")
        page.locator(".cau").first.click()
        expect(page.locator("#say")).to_contain_text("boss phụ môn <b>Sinh</b>")


def test_lessons_mood_and_sound_are_kept(tmp_path):
    with _start(tmp_path / "du-lieu", reduced_motion="reduce") as (page, call):
        _corner(page, call, home=tmp_path / "du-lieu")
        page.locator("#settingsTriggerBtn").click()
        page.locator("#cau").fill("6")
        page.get_by_role("button", name="Lưu", exact=True).click()
        expect(page.locator("#c1")).to_have_text("6 câu mỗi bài")
        assert call("GET", "/api/bootstrap")[1]["lesson_size"] == 6
        page.locator("[data-to=tam]").click()
        expect(page.locator(".mat3 small")).to_have_text(["4 câu", "6 câu", "8 câu"])
        page.locator(".mat3 button").nth(2).click()
        expect(page.locator("#c3")).to_have_text("Hăng hái")
        page.wait_for_function("async () => (await api('/api/bootstrap')).today_mood === 'hyped'")
        page.locator("[data-to=amthanh]").click()
        page.locator("#tonhac").fill("80")
        page.locator("#tonhac").dispatch_event("change")
        page.wait_for_function("async () => (await api('/api/bootstrap')).music_volume === 0.8")
        page.route("**/api/settings", lambda route: route.fulfill(status=500, body="{}"))
        page.locator("#dai").click()
        expect(page.locator("#hint")).to_contain_text("Chưa lưu được")
        expect(page.locator("#dai")).to_have_attribute("aria-checked", "true")


def test_a_sheet_waits_for_its_answer_when_another_tab_is_opened(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home, reduced_motion="reduce") as (page, call):
        _corner(page, call, home=home)
        held = []
        page.route("**/api/settings", lambda route: held.append(route))
        page.locator("[data-to=hoc]").click()
        page.get_by_role("button", name="Lưu", exact=True).click()
        page.wait_for_timeout(300)
        page.evaluate("() => switchTab('home')")
        page.wait_for_timeout(300)
        held[0].fulfill(status=507, json={"detail": "x", "code": "NO_SPACE"})
        page.wait_for_timeout(300)
        page.unroute("**/api/settings")
        page.evaluate("() => switchTab('profile')")
        expect(page.locator("#hint")).to_have_attribute("role", "alert")
        page.keyboard.press("Escape")
        expect(page.locator("#giay")).to_be_hidden()


def test_the_pin_is_set_changed_locked_and_taken_off(tmp_path):
    with _start(tmp_path / "du-lieu", reduced_motion="reduce") as (page, call):
        _corner(page, call, home=tmp_path / "du-lieu")
        page.locator("#xoay1").click()
        page.locator("#pinb").click()
        page.locator("#p1").fill("2468")
        page.locator("#p2").fill("2468")
        page.keyboard.press("Enter")
        page.locator("#mave span").first.wait_for()
        code = "-".join(page.locator("#mave span").all_text_contents())
        assert len(code) == 19
        page.keyboard.press("Escape")
        page.evaluate("async () => { await switchTab('home'); await switchTab('profile'); }")
        expect(page.locator("#mave")).to_be_visible()
        assert page.evaluate("(code) => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]).includes(code)", code) is False
        page.locator(".cat1").click()
        page.get_by_role("button", name="Xong").click()
        expect(page.locator("#giay")).to_be_hidden()
        assert code not in page.evaluate("() => document.querySelector('#corner > div').shadowRoot.innerHTML")
        page.locator("#pinb").click()
        page.locator("#pc").fill("1111")
        page.locator("#tatpin").click()
        expect(page.locator("#hint")).to_have_text("Mã đang dùng không đúng, còn 4 lần.")
        assert call("GET", "/api/desktop")[1]["pin"] == "on"
        page.keyboard.press("Escape")
        page.locator("#khoaapp button").click()
        page.locator(".keys").wait_for()
        assert call("GET", "/api/subjects")[0] == 423
        page.keyboard.type("2468")
        page.wait_for_function(IN)
        page.evaluate("() => switchTab('profile')")
        page.locator("#xoay1").click()
        page.locator("#pinb").click()
        page.locator("#pc").fill("2468")
        page.locator("#tatpin").click()
        expect(page.locator("#pinn")).to_have_text("Đang tắt")
        assert call("GET", "/api/desktop")[1]["pin"] == "off"


def test_a_photo_and_a_backup(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home, reduced_motion="reduce") as (page, call):
        _corner(page, call, home=home)
        page.locator("#anhb").click()
        page.locator("#tepanh").set_input_files({"name": "a.png", "mimeType": "image/png", "buffer": base64.b64decode(page.evaluate(PIXEL))})
        page.get_by_role("button", name="Dán vào thẻ").click()
        expect(page.locator("#topAvatarPhoto")).to_be_visible()
        assert call("GET", "/api/profile/photo")[1][:3] == b"\xff\xd8\xff"
        page.locator("#xoay1").click()
        page.get_by_role("button", name="Mở sao lưu").click()
        with page.expect_download() as got:
            page.get_by_role("button", name="Xuất bản sao lưu").click()
        saved = tmp_path / "sao-luu.zip"
        got.value.save_as(saved)
        assert got.value.suggested_filename.endswith(".zip") and "moodlearn.db" in zipfile.ZipFile(io.BytesIO(saved.read_bytes())).namelist()
        expect(page.locator("#giay")).to_be_hidden()
        for content, seen in ((b"PK hong", "#hint.bad"), (saved.read_bytes(), "text=Mở lại app là xong")):
            page.get_by_role("button", name="Mở sao lưu").click()
            page.locator("#tepsl").set_input_files({"name": "cu.zip", "mimeType": "application/zip", "buffer": content})
            page.get_by_role("button", name="Nhập", exact=True).click()
            page.locator(seen).wait_for()
            page.keyboard.press("Escape")
        expect(page.locator("#giay")).to_be_visible()
        with sqlite3.connect(data_of(home) / "moodlearn.db") as conn:
            assert conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] == 1


def test_a_boss_just_beaten_lands_on_the_shelf_once(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home) as (page, call):
        _corner(page, call, True, 1, 2, home=home)
        page.evaluate("() => switchTab('home')")
        with sqlite3.connect(data_of(home) / "moodlearn.db") as conn:
            conn.execute("INSERT INTO boss_battles (user_id, subject_id, number, attempt, kind, questions, spares, hp, hearts, cards, started_on, finished_on, result, stars, score, bonus_exp)"
                         " VALUES ('user-0', 1, 1, 1, 'minor', '[]', '[]', 80, 5, '[]', '2026-12-10', '2026-12-10', 'won', 3, 3000, 60)")
        page.evaluate("() => { FocusDeskProfilePage.bossWon(1, 15); switchTab('profile'); }")
        globe = page.locator(".cau").first
        expect(globe).to_contain_text("Ngày 15")
        page.wait_for_function("() => document.querySelector('#corner > div').shadowRoot.querySelector('.cau').getAnimations({ subtree: true }).length > 0", timeout=4000)
        expect(page.locator("#corner")).to_contain_text("Đã hạ 1 boss")


def test_later_begins_the_lesson_and_asks_no_more_today(tmp_path):
    with _start(tmp_path / "du-lieu", reduced_motion="reduce") as (page, call):
        _say_the_name(page)
        _a_subject_with_questions(page)
        page.evaluate("async () => { state.today_mood = null; startSubjectStudyFlow(state.subjects[0].id); }")
        page.get_by_role("button", name="Để sau, vào học").click()
        expect(page.locator("#studyModal")).to_be_visible()
        expect(page.locator("#moodModal")).to_be_hidden()
        assert page.evaluate("() => state.today_mood") is None
        page.evaluate("async () => { await switchTab('home'); state.today_mood = null; startSubjectStudyFlow(state.subjects[0].id); }")
        expect(page.locator("#studyModal")).to_be_visible()
        expect(page.locator("#moodModal")).to_be_hidden()


def test_erasing_everything_wants_a_tick_and_the_pin(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home, reduced_motion="reduce") as (page, call):
        _corner(page, call, home=home)
        call("POST", "/api/desktop/pin", {"pin": "2468"})
        page.reload()
        page.wait_for_function(IN)
        page.evaluate("() => switchTab('profile')")
        page.locator("#xoay1").click()
        page.get_by_role("button", name="Mở sao lưu").click()
        page.get_by_role("button", name="Xóa toàn bộ dữ liệu").click()
        erase = page.get_by_role("button", name="Xóa và đóng app")
        page.locator("#px").fill("1111")
        erase.click()
        expect(page.locator("#hint")).to_contain_text("Chưa xóa gì")
        page.locator("#giay .cat1").click()
        erase.click()
        expect(page.locator("#hint")).to_contain_text("không đúng")
        assert call("GET", "/api/subjects")[0] == 200 and not (home / "xoa.json").exists()
        page.locator("#px").fill("2468")
        erase.click()
        expect(page.locator("#hint")).to_contain_text("Đóng cửa sổ này")
        assert (home / "xoa.json").exists()


def test_the_corner_is_drawn_once_unseen_before_the_first_visit(tmp_path):
    with _start(tmp_path / "du-lieu") as (page, call):
        page.add_init_script("""document.addEventListener('DOMContentLoaded', () => new MutationObserver(() => {
            const el = document.getElementById('page-profile'), style = getComputedStyle(el);
            if (!el.classList.contains('is-warming')) return;
            const shown = [...el.querySelector('#corner > div').shadowRoot.querySelectorAll('#khung > *, #tuong, #toi')].filter((x) => getComputedStyle(x).visibility === 'visible').length;
            (window.__warmed ??= []).push([shown > 0 && shown < 9, Number(style.opacity) < 0.01, style.pointerEvents, el.inert]);
        }).observe(document.getElementById('page-profile'), { attributes: true, attributeFilter: ['class'] }))""")
        call("POST", "/api/desktop/name", {"name": "An"})
        call("POST", "/api/desktop/pin/skip")
        call("POST", "/api/greeting")
        page.reload()
        page.wait_for_function(IN)
        _a_subject_with_questions(page)
        page.reload()
        page.wait_for_function("window.__warmed?.length === 6 && !document.querySelector('.is-warming')", timeout=20000)
        assert page.evaluate("window.__warmed") == [[True, True, "none", True]] * 6
        expect(page.locator("#page-profile")).to_be_hidden()
        assert page.evaluate("document.getElementById('page-profile').inert") is False
        assert page.evaluate("document.querySelector('#corner > div').shadowRoot.querySelectorAll('[style*=visibility]').length") == 0


def test_nothing_on_the_whole_page_asks_has():
    """A number that counts up would restyle every element on every frame (measured 26/12: 478 ms of style work for one tab)."""
    css = (Path(__file__).resolve().parents[2] / "frontend/css/style.css").read_text(encoding="utf-8")
    assert re.findall(r"(?:^|[\s,}])(?:html|body|:root)[^\s,{>~+]*:has\(", css) == []
