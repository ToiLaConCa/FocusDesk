"""Fish, 24/12: every tab fills in again when it opens, also when the open one is tapped, without a jerk."""
from contextlib import contextmanager
from datetime import date

import pytest
from playwright.sync_api import expect, sync_playwright
from test_ui2_progress import _auth_token, _open_page, _seed_progress_db

from tests.e2e.isolated_server import IsolatedServer

# What moves on each page, and the numbers that count up.
FILLS = {
    "home": ([".home-sidebar .box", ".home-tools > *", ".subject-tile", ".tile-bar i", "#homeExpBarFill"], ["#sidebarStreakCount"]),
    "path": (
        [".rail-aside-left .rail-box", ".rail-aside-right .rail-box", "#railExpBarFill", ".rail-node", "#railCart"],
        ["#railCountNum", "#pathStreakCount"],
    ),
    "notes": ([".stats-hero", ".stats-row", ".stats-bar i", "#progressDue7d i", "#activityHeatmap"], ["#progressStreakDays"]),
}
# Notes every element that starts to move and every text a number shows, frame by frame. What it says after the last callback of
# a frame is what is painted: a number the page writes between two frames is never seen, the count puts its own back first.
WATCH = """(numbers) => {
    const seen = window.__seen = { moved: new Set(), frames: numbers.map(() => new Map()) };
    seen.texts = () => seen.frames.map((frames) => [...frames.values()].filter((text, i, all) => text !== all[i - 1]));
    const animate = window.__animate ??= Element.prototype.animate, nextFrame = window.__nextFrame ??= window.requestAnimationFrame;
    Element.prototype.animate = function (...a) { seen.moved.add(this); return animate.apply(this, a); };
    window.requestAnimationFrame = (step) => nextFrame((t) => {
        step(t);
        numbers.forEach((n, i) => seen.frames[i].set(t, document.querySelector(n).textContent));
    });
    (function look() { if (window.__seen === seen) requestAnimationFrame(look); })();
}"""


@contextmanager
def app(width=1280, height=800, reduced="no-preference", **launch):
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        first = _seed_progress_db(srv.tmp_dir, date.today())[0]
        browser = p.chromium.launch(headless=True, **launch)
        try:
            ctx, page, errors = _open_page(browser, srv.url, token, width, height, reduced_motion=reduced)
            page.evaluate("(id) => { state.activeSubjectId = id; }", first)
            yield page
            ctx.close()
            assert errors == []
        finally:
            browser.close()


def _filled(page, numbers):
    """The numbers at rest."""
    page.wait_for_timeout(1500)
    return [page.locator(n).inner_text() for n in numbers]


@pytest.mark.parametrize("width, height", [(1280, 800), (390, 844)])
@pytest.mark.parametrize("tab", FILLS)
def test_a_tab_fills_in_when_opened_and_when_tapped_again(tab, width, height):
    moving, numbers = FILLS[tab]
    with app(width, height) as page:
        page.click(f'.nav-item[data-tab="{"notes" if tab != "notes" else "home"}"]')
        page.wait_for_timeout(1200)
        for how in ("opened", "tapped again", "tapped once more"):
            page.evaluate("() => { window.scrollTo(0, 300); document.getElementById('railMid').scrollTop = 0; }")
            page.evaluate(WATCH, numbers)
            page.click(f'.nav-item[data-tab="{tab}"]')
            rest = _filled(page, numbers)
            still, shown = page.evaluate("""(moving) => [
                moving.filter((sel) => ![...document.querySelectorAll(`.page.active ${sel}`)].some((el) => window.__seen.moved.has(el))),
                window.__seen.texts(),
            ]""", moving)
            assert still == [], how
            for number, texts, end in zip(numbers, shown, rest, strict=True):
                counted = [int(t) for t in texts[len(texts) - 1 - texts[::-1].index("0"):]]
                assert int(end) > 0 and counted[-1] == int(end) and counted == sorted(counted), (how, number, texts)
            assert page.evaluate("() => scrollY") == 0, how
            if tab == "path":  # the rail goes to the station of today
                assert page.evaluate("""() => {
                    const [seen, today] = ['railMid', 'nextDayBtn'].map((id) => document.getElementById(id).getBoundingClientRect());
                    return today.top >= seen.top && today.bottom <= seen.bottom;
                }"""), how


@pytest.mark.parametrize("tab", FILLS)
def test_less_movement_shows_every_tab_at_rest(tab):
    _, numbers = FILLS[tab]
    with app(reduced="reduce") as page:
        for _ in range(2):
            page.evaluate(WATCH, numbers)
            page.click(f'.nav-item[data-tab="{tab}"]')
            _filled(page, numbers)
            assert page.evaluate("() => window.__seen.moved.size") == 0
            assert all("0" not in texts[1:] for texts in page.evaluate("() => window.__seen.texts()"))


# The next replies about the rail take `gate` ms more and give every day another number of stars.
NEWS = """async (gate) => {
    const real = window.api;
    window.api = async (path, ...rest) => {
        const res = await real(path, ...rest);
        if (!/\\/path$/.test(path)) return res;
        await new Promise((r) => setTimeout(r, gate));
        return { ...res, days: res.days.map((d) => ({ ...d, stars: (d.stars % 3) + 1 })) };
    };
}"""


def test_the_rail_stays_while_the_same_subject_loads_again():
    with app() as page:
        page.click('.nav-item[data-tab="path"]')
        expect(page.locator("#railMap")).to_be_visible()
        page.wait_for_timeout(1200)
        page.evaluate("""() => {
            const real = window.api, gate = new Promise((r) => { window.__release = r; });
            window.api = async (path, ...rest) => { const res = await real(path, ...rest); if (/\\/path$/.test(path)) await gate; return res; };
            window.__node = document.querySelector('.rail-node');
        }""")
        page.click('.nav-item[data-tab="path"]')
        # Nothing to wait for: the rail of this subject is there and fills in at once.
        assert page.evaluate("() => [window.__node.isConnected, window.__node.getAnimations().length > 0]") == [True, True]
        page.evaluate("() => { window.__playing = window.__node.getAnimations()[0]; window.__release(); }")
        page.wait_for_timeout(400)
        # The reply says the same: it does not draw the rail again, which would cut the effect off.
        assert page.evaluate("() => [window.__node.isConnected, window.__playing.playState]") == [True, "finished"]
        # News while the page is open are drawn, without a second entrance.
        page.wait_for_timeout(1000)
        page.evaluate(NEWS, 0)
        assert page.evaluate("""async () => {
            const stars = () => [...document.querySelectorAll('.rail-stars')].map((el) => el.textContent.length);
            const before = stars();
            await loadPathPage();
            const moving = [...document.querySelectorAll('.rail-node, #railCart')].flatMap((el) => el.getAnimations());
            return [window.__node.isConnected, before.length > 0 && stars().every((n, k) => n === (before[k] % 3) + 1), moving.length];
        }""") == [False, True, 0]


def test_news_that_come_while_the_rail_fills_in_do_not_cut_it_off():
    """After a lesson the reply always says something new: the rail drawn anew goes on where the old one was."""
    with app() as page:
        page.click('.nav-item[data-tab="path"]')
        expect(page.locator("#railMap")).to_be_visible()
        page.wait_for_timeout(1200)
        page.evaluate(NEWS, 300)
        over, waiting, ride = page.evaluate("""async () => {
            const first = document.querySelector('.rail-node');
            document.querySelector('.nav-item[data-tab="path"]').click();
            const late = performance.now() + 5000;
            while (first.isConnected && performance.now() < late) await new Promise((r) => requestAnimationFrame(r));
            const nodes = document.querySelectorAll('.rail-node');
            return [nodes[0].getAnimations().length, nodes[nodes.length - 1].getAnimations().length,
                document.getElementById('railCart').getAnimations()[0].effect.getComputedTiming().progress];
        }""")
        assert (over, waiting) == (0, 1) and 0.25 < ride < 1


def test_a_picked_subject_fills_in_and_its_own_name_tapped_again_too():
    with app() as page:
        page.click('.nav-item[data-tab="path"]')
        expect(page.locator("#railMap")).to_be_visible()
        for name in (page.locator(".subj-pill:not(.active)").first.inner_text(), None):
            page.wait_for_timeout(1300)
            page.evaluate(WATCH, ["#pathStreakCount"])
            (page.locator(".subj-pill", has_text=name) if name else page.locator(".subj-pill.active")).first.click()
            page.wait_for_timeout(1300)
            assert page.evaluate("""() => ['.rail-box', '#railExpBarFill', '.rail-node', '#railCart']
                .filter((sel) => ![...document.querySelectorAll(`#page-path ${sel}`)].some((el) => window.__seen.moved.has(el)))""") == [], name


@pytest.mark.parametrize("written", ["0", "3", "–", "1200", "35%"])
def test_a_number_written_while_it_counts_is_the_one_that_stays(written):
    """Also when it equals the text of that moment: the reply of the server and the sign-out write while the count runs."""
    with app() as page:
        assert page.evaluate("""async (written) => {
            const el = document.getElementById('railCountNum');
            el.textContent = '8';
            FocusDeskMotion.count(el);
            const late = performance.now() + 2000;
            const until = (ok) => new Promise((r) => { (function look() { if (ok() || performance.now() > late) r(); else requestAnimationFrame(look); })(); });
            await until(() => el.textContent === written || Number(el.textContent) >= 3);
            el.textContent = written;
            FocusDeskMotion.count(document.getElementById('pathStreakCount'));
            await new Promise((r) => setTimeout(r, 900));
            return [el.textContent, el.childElementCount];
        }""", written) == [written, 0]


def test_a_refresh_during_the_count_does_not_flash_the_end():
    """The reply writes the same number again and again while it counts: on the screen it still goes up from 0."""
    with app() as page:
        page.evaluate("switchTab('profile')")  # on Trang chủ js/warm.js writes the real number into it
        page.evaluate("() => { document.getElementById('railCountNum').textContent = '8'; }")
        page.evaluate(WATCH, ["#railCountNum"])
        page.evaluate("""() => {
            const el = document.getElementById('railCountNum');
            FocusDeskMotion.count(el, 100);
            const reply = setInterval(() => { el.textContent = '8'; }, 5);
            setTimeout(() => clearInterval(reply), 500);
        }""")
        assert _filled(page, ["#railCountNum"]) == ["8"]
        counted = [int(text) for text in page.evaluate("() => window.__seen.texts()[0]")]
        counted = counted[counted.index(0):]
        assert len(counted) > 3 and counted == sorted(counted)


@pytest.mark.parametrize("end", ["40", "72%"])
def test_a_second_count_does_not_take_a_passing_number_for_the_end(end):
    with app() as page:
        page.evaluate("switchTab('profile')")  # on Trang chủ js/warm.js writes the real number into it
        assert page.evaluate("""async (end) => {
            const el = document.getElementById('railCountNum');
            el.textContent = end;
            for (let n = 0; n < 4; n++) {
                FocusDeskMotion.count(el);
                await new Promise((r) => setTimeout(r, 150));
            }
            await new Promise((r) => setTimeout(r, 900));
            return el.textContent;
        }""", end) == end


def test_signing_out_while_the_numbers_count_shows_none_of_them():
    with app() as page:
        page.click('.nav-item[data-tab="path"]')
        expect(page.locator("#railMap")).to_be_visible()
        page.wait_for_timeout(1200)
        page.click('.nav-item[data-tab="path"]')
        page.evaluate("() => { clearPerUserCacheAndState({ clearAuth: true }); }")
        page.wait_for_timeout(1000)
        assert page.evaluate("""() => ['railCountNum', 'pathStreakCount', 'sidebarStreakCount', 'progressStreakDays']
            .map((id) => document.getElementById(id).textContent)""") == ["–", "–", "0", "0"]


@pytest.mark.parametrize("width, height", [(1280, 800), (1920, 1080)])
def test_menu_and_header_do_not_move_from_tab_to_tab(width, height):
    """With the scrollbar a laptop shows: a page without one is no wider than the others, in no frame of the switch."""
    with app(width, height, ignore_default_args=["--hide-scrollbars"]) as page:
        page.evaluate("""() => {
            window.__places = new Set();
            const parts = document.querySelectorAll('.topbar, .topbar .brand, #accountTriggerBtn, .bottom-nav-inner');
            (function look() {
                window.__places.add(JSON.stringify([...parts].map((el) => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.width]; })));
                requestAnimationFrame(look);
            })();
        }""")
        scrolls = {}
        for tab in ("profile", "home", "home", "path", "path", "notes", "notes", "profile", "home", "profile"):
            page.click(f'.nav-item[data-tab="{tab}"]')
            page.wait_for_timeout(700)
            scrolls[tab] = page.evaluate("() => document.documentElement.scrollHeight > innerHeight")
        assert scrolls["notes"] and not scrolls["profile"]
        assert page.evaluate("() => innerWidth - document.documentElement.clientWidth") > 0
        assert len(page.evaluate("() => [...window.__places]")) == 1


def test_a_fight_still_covers_the_scrollbar_and_the_page_under_it_stands_still():
    with app(ignore_default_args=["--hide-scrollbars"]) as page:
        page.click('.nav-item[data-tab="notes"]')
        page.wait_for_timeout(700)
        width = "() => { for (const el of [document.documentElement, document.body]) el.classList.toggle('boss-open'); /* as views/boss.js does */ return document.documentElement.clientWidth; }"
        assert page.evaluate(width) == 1280
        page.mouse.move(600, 400)
        page.mouse.wheel(0, 300)
        page.wait_for_timeout(200)
        assert page.evaluate("() => scrollY") == 0
        assert page.evaluate(width) < 1280
