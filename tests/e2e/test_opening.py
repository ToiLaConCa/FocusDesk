"""The way into the installed app (CONTRACT C31, C35): film, name, PIN, recovery code, first subject, and the greeting of the day."""

import base64
import re
import sqlite3
from datetime import date, timedelta

import pytest
from desktop_app import data_of
from material import material
from playwright.sync_api import expect
from test_desktop_app import _start

CALM = {"film": True, "reduced_motion": "reduce"}
GONE = "() => !document.querySelector('body > .desk-host')"


def _press(page):
    """The film, and the first press that wakes the flame."""
    page.locator("#intro").wait_for()
    page.keyboard.press("Enter")


def _name(page, name="An"):
    page.locator("#name").fill(name)
    page.keyboard.press("Enter")
    page.locator(".keys").wait_for()


def _type(page, digits, submit=False):
    page.locator(".keys").wait_for()
    page.keyboard.type(digits)
    if submit:
        page.keyboard.press("Enter")


def _with_pin(home, pin="2468"):
    """A person with a PIN and one subject, and the recovery code."""
    with _start(home) as (page, call):
        call("POST", "/api/desktop/name", {"name": "An"})
        code = call("POST", "/api/desktop/pin", {"pin": pin})[1]["recovery"]
        call("POST", "/api/subjects", {"name": "Sinh học"})
    return code


def _studied(home, *days_ago):
    with sqlite3.connect(data_of(home) / "moodlearn.db") as conn:
        for ago in days_ago:
            day = (date.today() - timedelta(days=ago)).isoformat()
            conn.execute("INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour, created_at, amount)"
                         " VALUES (?, 'user-0', 1, 'quiz', 1, ?, 10, ?, 1)", (f"e{ago}", day, f"{day} 10:00:00"))


def _without_pin(home, *days_ago):
    with _start(home) as (page, call):
        call("POST", "/api/desktop/name", {"name": "An"})
        call("POST", "/api/desktop/pin/skip")
        call("POST", "/api/subjects", {"name": "Sinh học"})
        _studied(home, *days_ago)


def test_the_first_start_from_the_film_to_day_one(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home, **CALM) as (page, call):
        assert page.evaluate("() => [...document.body.children].every((el) => el.inert || el.matches('.desk-host, #toast, script'))")
        _press(page)
        page.locator("#name").fill("   ")
        page.keyboard.press("Enter")
        expect(page.locator("#name")).to_be_visible()
        assert call("GET", "/api/desktop")[1]["user"] is None
        _name(page)
        expect(page.locator("#panel")).to_contain_text("PIN khoá app, chưa mã hoá tệp dữ liệu")
        _type(page, "2468", submit=True)
        page.wait_for_timeout(300)
        _type(page, "2469")
        expect(page.locator("#panel")).to_contain_text("Hai lần chưa giống nhau")
        assert call("GET", "/api/desktop")[1]["pin"] == "new"
        _type(page, "24681", submit=True)
        page.wait_for_timeout(300)
        _type(page, "24681")
        ticket = page.locator("#mave")
        expect(ticket).to_be_visible()
        code = re.sub(r"\W", "", ticket.inner_text())
        assert len(code) == 16
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Xong").click()
        expect(ticket).to_be_visible()  # not before the person says it is kept
        page.locator(".nho").click()
        page.get_by_role("button", name="Xong").click()
        page.locator("#tourDialog").get_by_role("button", name="Bỏ qua").click()
        page.locator("#subj").fill("Sinh học")
        kept = page.evaluate("""async () => {
            const databases = await Promise.all((await indexedDB.databases()).map(({ name }) => new Promise((resolve) => {
                indexedDB.open(name).onsuccess = async ({ target: { result: db } }) => {
                    const rows = await Promise.all([...db.objectStoreNames].map((store) => new Promise((done) => {
                        db.transaction(store).objectStore(store).getAll().onsuccess = (e) => done(e.target.result);
                    })));
                    db.close();
                    resolve(rows);
                };
            })));
            return JSON.stringify([{ ...localStorage }, { ...sessionStorage }, databases, document.querySelector('body > .desk-host').shadowRoot.innerHTML]);
        }""")
        assert code not in re.sub(r"\W", "", kept) and "24681" not in kept
        page.get_by_role("button", name="Tạo môn").click()
        page.locator("#file").set_input_files({"name": "a.exe", "mimeType": "text/plain", "buffer": b"x"})
        expect(page.locator("#pickf")).to_be_visible()
        assert call("GET", "/api/jobs")[1] == []
        page.locator("#file").set_input_files(str(material()))
        page.get_by_role("button", name="Vào ngày 1").click(timeout=60000)
        page.wait_for_function(GONE)
        assert page.evaluate("() => [...document.body.children].some((el) => el.inert)") is False
        assert page.evaluate("() => state.subjects.map((s) => s.name)") == ["Sinh học"]
        assert call("GET", "/api/desktop")[1] | {"reset_command": "", "wait": 0} == {
            "desktop": True, "user": {"id": "user-0", "name": "An"}, "pin": "on", "digits": 5, "locked": False, "wait": 0, "restart": False, "reset_command": ""}


def test_behind_the_pin_nothing_is_asked_for_and_the_code_opens_when_it_is_forgotten(tmp_path):
    home = tmp_path / "du-lieu"
    code = _with_pin(home)
    with _start(home, **CALM) as (page, call):
        asked = []
        page.on("request", lambda request: asked.append(request.url.split("/", 3)[3]) if "/api/" in request.url else None)
        _press(page)
        for _ in range(5):
            page.wait_for_function("() => { const s = document.querySelector('body > .desk-host').shadowRoot; return s.querySelector('.keys') && !s.querySelector('.coal.on'); }")
            _type(page, "1111")
            page.wait_for_timeout(700)
        expect(page.locator("#panel")).to_contain_text("Sai 5 lần")
        assert call("GET", "/api/desktop")[1]["wait"] > 0
        assert set(asked) == {"api/desktop/unlock"} and len(asked) == 5
        assert page.evaluate("() => state.bootstrap") is None
        page.get_by_role("button", name="Quên PIN?").click()
        page.locator("#panel input").fill("AAAA-AAAA-AAAA-AAAA")
        page.get_by_role("button", name="Đặt PIN mới").click()
        page.wait_for_timeout(500)
        page.locator("#panel input").fill(code.lower())
        page.get_by_role("button", name="Đặt PIN mới").click()
        _type(page, "1357", submit=True)
        page.wait_for_timeout(300)
        _type(page, "1357")
        expect(page.locator("#mave")).to_be_visible()
        assert re.sub(r"\W", "", page.locator("#mave").inner_text()) != re.sub(r"\W", "", code)
        page.locator(".nho").click()
        page.get_by_role("button", name="Xong").click()
        page.wait_for_function("() => state.bootstrap && state.subjects.length === 1")
    with _start(home, **CALM) as (page, _):
        _press(page)
        _type(page, "1357")
        page.wait_for_function("() => state.bootstrap")


def test_the_page_loaded_again_shows_no_film_and_a_locked_app_asks_for_the_pin(tmp_path):
    home = tmp_path / "du-lieu"
    _with_pin(home)
    with _start(home, **CALM) as (page, _):
        _press(page)
        _type(page, "2468")
        page.locator("#skip").click()
        page.wait_for_function(GONE)
        page.reload()
        page.wait_for_function("() => state.bootstrap && state.subjects.length === 1")
        assert page.evaluate(GONE)
        page.evaluate("async () => { await fetch('/api/desktop/lock', { method: 'POST' }); api('/api/bootstrap').catch(() => {}); }")
        page.locator(".keys").wait_for()
        assert page.evaluate("() => state.bootstrap") is None
        assert page.locator("#intro").is_hidden()


@pytest.mark.parametrize(("days", "said"), [((1, 2, 3), "An"), ((), "An"), ((4, 5), "3 ngày rồi")])
def test_a_new_day_is_greeted_once_and_the_mood_goes_to_the_server(tmp_path, days, said):
    home = tmp_path / "du-lieu"
    _without_pin(home, *days)
    with _start(home, **CALM) as (page, call):
        _press(page)
        if "ngày" in said:
            expect(page.locator("#bub")).to_contain_text(said)
            page.get_by_role("button", name="Thắp lại").click()
        page.get_by_role("button", name=re.compile("Mệt mỏi")).click(timeout=15000)
        page.wait_for_function(GONE)
        page.wait_for_function("async () => (await api('/api/bootstrap')).today_mood === 'tired'")
        assert page.evaluate("() => [...document.querySelectorAll('#moodModal:not(.hidden)')].length") == 0
    with _start(home, **CALM) as (page, _):
        _press(page)
        page.wait_for_function("() => !document.querySelector('body > .desk-host') && state.bootstrap")


def test_behind_the_pin_somebody_without_a_course_finds_the_desk_on_the_first_page(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home) as (_, call):
        call("POST", "/api/desktop/name", {"name": "An"})
        call("POST", "/api/desktop/pin", {"pin": "2468"})
    with _start(home, **CALM) as (page, _):
        _press(page)
        _type(page, "2468")
        page.wait_for_timeout(3000)
        if page.locator("body > .desk-host #skip").is_visible():
            page.locator("body > .desk-host #skip").click()
        page.wait_for_function(GONE, timeout=15000)
        expect(page.locator("#page-home > .desk-host")).to_have_count(1)
        assert not page.evaluate("document.documentElement.classList.contains('desk-open')")


def test_a_greeting_gone_past_is_not_given_again(tmp_path):
    home = tmp_path / "du-lieu"
    _without_pin(home, 1)
    with _start(home, **CALM) as (page, _):
        _press(page)
        page.get_by_role("button", name=re.compile("Mệt mỏi")).wait_for(timeout=15000)
        page.keyboard.press("Escape")
        page.wait_for_function(GONE)
        assert page.evaluate("async () => (await api('/api/bootstrap')).today_mood") is None
        assert not page.evaluate("document.documentElement.classList.contains('desk-open')")
    with _start(home, **CALM) as (page, _):
        _press(page)
        page.wait_for_function("() => !document.querySelector('body > .desk-host') && state.bootstrap")


def test_a_broken_lock_file_and_a_backup_that_waits(tmp_path):
    home = tmp_path / "du-lieu"
    _with_pin(home)
    pin = home / "accounts" / "user-0" / "pin.json"
    kept = pin.read_text()
    pin.write_text("{")
    with _start(home, **CALM) as (page, _):
        expect(page.locator("#panel")).to_contain_text("--dat-lai-pin")
        assert page.evaluate("() => state.bootstrap") is None
    pin.write_text(kept)
    with _start(home) as (page, call):
        call("POST", "/api/desktop/unlock", {"pin": "2468"})
        assert call("POST", "/api/desktop/restore", call("GET", "/api/desktop/backup")[1])[0] == 200
        page.reload()
        expect(page.locator("#panel")).to_contain_text("Mở lại app là xong")
        page.keyboard.press("Escape")
        expect(page.locator("#panel")).to_be_visible()
        with page.expect_request("**/__dong"):
            page.get_by_role("button", name="Đóng app").click()


LISTEN = """() => { window.heard = []; document.addEventListener('DOMContentLoaded', () => {
    const [say, answer] = [AM.loi, AM.dap];
    AM.loi = (text) => { heard.push(text); say(text); };
    AM.dap = (k) => { if (k) heard.push(k); answer(k); };
}); }"""


def test_the_flame_is_heard_when_touched_and_not_when_it_catches_fire(tmp_path):
    with _start(tmp_path / "du-lieu", **CALM) as (page, _):
        page.add_init_script(f"({LISTEN})()")
        page.evaluate("() => sessionStorage.clear()")
        page.reload()
        _press(page)
        page.locator("#name").wait_for()
        page.wait_for_function("() => heard.length > 0")
        assert page.evaluate("() => heard") == ["Ấm quá, cảm ơn!  Mình gọi bạn là gì?"] or "wow" not in page.evaluate("() => heard")
        page.locator("#flame").click()
        page.wait_for_function("() => heard.at(-1) === 'vui'")


def test_whoever_turned_the_sound_off_has_a_silent_film(tmp_path):
    home = tmp_path / "du-lieu"
    _with_pin(home)
    with sqlite3.connect(data_of(home) / "moodlearn.db") as conn:
        conn.execute("INSERT INTO user_settings (user_id, sound_on) VALUES ('user-0', 0) ON CONFLICT (user_id) DO UPDATE SET sound_on = 0")
    with _start(home, **CALM) as (page, _):
        assert page.evaluate("() => AM.tat") is True


@pytest.mark.parametrize("size", [(1280, 655), (954, 655), (390, 780)])
def test_every_card_fits_the_window(tmp_path, size):
    fits = """() => { const s = document.querySelector('body > .desk-host').shadowRoot; const r = s.querySelector('#panel').getBoundingClientRect();
        return r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight + 1 && r.top >= 0 && r.width >= 300; }"""
    with _start(tmp_path / "du-lieu", size, **CALM) as (page, _):
        _press(page)
        page.locator("#name").wait_for()
        assert page.evaluate(fits)
        _name(page)
        assert page.evaluate(fits)
        page.get_by_role("button", name="Bỏ qua, không dùng PIN").click()
        page.locator("#tourDialog").get_by_role("button", name="Bỏ qua").click()
        page.locator("#subj").wait_for()
        assert page.evaluate(fits)


def _colours(page):
    """Every colour on the screen now, without anything waiting for the page to be ready."""
    from io import BytesIO

    from PIL import Image

    shot = page.context.new_cdp_session(page).send("Page.captureScreenshot", {"format": "png"})["data"]
    return {c for _, c in Image.open(BytesIO(base64.b64decode(shot))).convert("RGB").getcolors(1 << 24)}


DARK = {(3, 6, 13)}


@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_nothing_is_seen_before_the_film(tmp_path, motion):
    """Fish saw an empty Trang chủ and then the window and the shelf without their styles."""
    with _start(tmp_path / "du-lieu", film=True, reduced_motion=motion) as (page, _):
        held = []
        page.route("**/css/desk.css", lambda route: held.append(route))
        page.evaluate("sessionStorage.clear()")
        page.reload(wait_until="commit")
        for _ in range(200):
            assert _colours(page) <= DARK | {(255, 255, 255)} if not page.evaluate("!!document.body") else _colours(page) == DARK
            if held:
                break
        page.wait_for_function("document.querySelector('body > .desk-host')")
        for _ in range(4):
            page.wait_for_timeout(100)
            assert _colours(page) == DARK
        held[0].continue_()
        expect(page.locator("#intro")).to_be_attached()
        page.wait_for_function("!document.documentElement.classList.contains('starting')")
        assert page.evaluate("getComputedStyle(document.querySelector('.desk-host').shadowRoot.querySelector('#logo')).opacity") == "0"


def test_the_page_loaded_again_stays_dark_until_the_app_is_drawn(tmp_path):
    _without_pin(tmp_path / "du-lieu", 0)
    with _start(tmp_path / "du-lieu") as (page, _):
        expect(page.locator("html.starting")).to_have_count(0)
        held = []
        page.route("**/api/bootstrap*", lambda route: held.append(route))
        page.reload(wait_until="commit")
        for _ in range(100):
            page.wait_for_timeout(30)
            if held:
                break
        assert held and _colours(page) == DARK
        [route.continue_() for route in held]
        page.unroute("**/api/bootstrap*")
        expect(page.locator("html.starting")).to_have_count(0)
        assert _colours(page) != DARK


def test_the_dark_goes_by_itself_when_the_app_does_not_start(tmp_path):
    _without_pin(tmp_path / "du-lieu", 0)
    with _start(tmp_path / "du-lieu") as (page, _):
        page.evaluate("document.documentElement.classList.add('starting')")
        cover = "Math.round(getComputedStyle(document.body, '::after').opacity)"
        assert page.evaluate(cover) == 1
        page.evaluate("document.getAnimations().find((a) => a.animationName === 'uncover').finish()")
        assert page.evaluate(cover) == 0


@pytest.mark.parametrize("size", [(1280, 655), (390, 844)])
def test_the_letters_of_the_film_land_on_the_logo(tmp_path, size):
    """The big name shrinks onto the approved logo: every letter on the same letter, so nothing jumps when one becomes the other."""
    with _start(tmp_path / "du-lieu", film=True, size=size) as (page, _):
        page.locator("#intro").wait_for(state="attached")
        page.evaluate("""() => {
            const B = document.querySelector('.desk-host').shadowRoot.querySelector('.body');
            new MutationObserver(() => {
                const ten = B.querySelector('#ten');
                if (!ten.hidden || window.__at) return;
                ten.hidden = false;
                const box = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.right, r.bottom]; };
                window.__at = [...ten.querySelectorAll('span')].map(box);
                window.__logo = B.querySelector('#logo').getBoundingClientRect().toJSON();
                ten.hidden = true;
            }).observe(B, { subtree: true, attributes: true, attributeFilter: ['hidden'] });
        }""")
        page.keyboard.press("Enter")
        page.wait_for_function("window.__at", timeout=30000)
        at, logo = page.evaluate("[window.__at, window.__logo]")
        k = logo["width"] / 967
        assert abs(logo["width"] / logo["height"] - 967 / 176) < 0.2
        for (left, right, bottom), (x, w) in zip(at, [(190, 70), (264, 84), (352, 77), (433, 83), (520, 68), (610, 93), (707, 80), (791, 68), (863, 78)], strict=True):
            assert abs(left - logo["x"] - x * k) < 1 and abs(right - left - w * k) < 1 and abs(bottom - logo["y"] - 164 * k) < 1
