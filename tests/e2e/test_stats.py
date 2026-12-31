"""The statistics sheet and the comparison of the three schedulers (CONTRACT C32, C33)."""

from __future__ import annotations

import os
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer
from tests.e2e.test_ui2_progress import _auth_token, _open_page, _seed_progress_db

SHOTS = os.environ.get("STATS_SHOTS")
# Nothing may stick out of the sheet sideways.
WIDER = "(() => { const b = document.getElementById('numbersBody'); return b.scrollWidth - b.clientWidth; })()"


def _shot(page, name: str) -> None:
    if SHOTS:
        page.wait_for_timeout(400)
        page.screenshot(path=f"{SHOTS}/{name}.png")


def _fill(data_dir: str) -> None:
    today = date.today()
    _seed_progress_db(data_dir, today)
    with sqlite3.connect(Path(data_dir) / "moodlearn.db") as conn:
        conn.executemany(
            "INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date) VALUES (?, 'user-0', 1, 'answer', ?, ?)",
            [(f"more-{back}-{i}", int(i % 4 > 0), (today - timedelta(days=back)).isoformat()) for back in range(1, 30, 2) for i in range(4 + back % 9)],
        )
        conn.execute("UPDATE questions SET question = 'Hay sai <img src=x onerror=alert(1)>?' WHERE wrong_count = 3")
        conn.execute("UPDATE questions SET origin = 'luat', is_reported = (id = (SELECT MAX(id) FROM questions))")


@pytest.fixture(scope="module")
def desk():
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _auth_token(srv.url)
        _fill(srv.tmp_dir)
        browser = p.chromium.launch(headless=True)
        yield browser, srv, token
        browser.close()


@pytest.fixture
def opened(desk):
    browser, srv, token = desk
    contexts = []

    def start(width: int = 1280, height: int = 655, motion: str = "no-preference"):
        ctx, page, errors = _open_page(browser, srv.url, token, width, height, motion)
        contexts.append(ctx)
        page.evaluate("switchTab('notes')")
        return page, errors

    yield start
    for ctx in contexts:
        ctx.close()


def test_without_answers_it_says_so():
    with IsolatedServer() as srv, sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        _, page, errors = _open_page(browser, srv.url, _auth_token(srv.url), 1280, 655)
        page.evaluate("switchTab('notes')")
        page.get_by_role("button", name="Thống kê chi tiết").click()
        body = page.locator("#numbersBody")
        for words in ("30 ngày qua chưa có câu trả lời nào.", "Chưa có môn nào.", "Chưa có câu hay sai.", "chưa có câu nào đã ghi nhớ"):
            expect(body).to_contain_text(words)
        assert page.locator(".numbers-columns").count() == 0
        assert "NaN" not in body.inner_text() and errors == []
        browser.close()


def test_the_learner_sees_the_numbers_of_the_outline(opened):
    today = date.today()
    page, errors = opened()
    page.get_by_role("button", name="Thống kê chi tiết").click()
    body = page.locator("#numbersBody")
    expect(body.locator(".numbers-tile")).to_have_count(4)
    expect(body.locator("table")).to_contain_text("Mạng <img src=x>")
    expect(body.locator(".numbers-wrong li").first).to_contain_text("Hay sai <img src=x onerror=alert(1)>?")
    assert body.locator("img").count() == 0
    expect(body).to_contain_text("Bạn đã bỏ hoặc báo hỏng 1 câu.")
    days = body.locator(".numbers-columns").first
    expect(days.locator("li")).to_have_count(30)
    # The bar of today is as high as the numbers say, and the arrows reach every day from one stop of Tab.
    days.locator("li").last.focus()
    expect(body.locator(".numbers-tip").first).to_have_text(f"{today:%d/%m}: 12 đúng, 0 sai")
    page.keyboard.press("ArrowLeft")
    expect(body.locator(".numbers-tip").first).to_contain_text(f"{today - timedelta(days=1):%d/%m}: ")
    assert days.locator("li[tabindex='0']").count() == 1
    _shot(page, "stats-1280")
    page.keyboard.press("Escape")
    expect(page.locator("#numbersModal")).to_be_hidden()
    expect(page.get_by_role("button", name="Thống kê chi tiết")).to_be_focused()
    assert errors == []


def test_the_three_algorithms_are_compared(opened):
    page, errors = opened()
    page.get_by_role("button", name="So sánh ba thuật toán").click()
    body = page.locator("#numbersBody")
    results = body.locator("table").first
    expect(results.locator("tbody th")).to_have_text(["SM-2", "Leitner", "Lịch cố định"])
    # The mark in the table has the colour of the line in the chart.
    colours = page.evaluate("""() => ['sm2', 'leitner', 'fixed'].map((id) => [getComputedStyle(document.querySelector(`#numbersBody table .key-${id}`)).borderTopColor,
        getComputedStyle(document.querySelector(`#numbersBody polyline.line-${id}`)).stroke])""")
    assert all(key == line for key, line in colours) and len({key for key, _ in colours}) == 3
    # No word of the chart is cut off at its edge.
    assert page.evaluate("""() => { const box = document.querySelector('#numbersBody svg').getBoundingClientRect();
        return [...document.querySelectorAll('#numbersBody svg text')].every((t) => { const r = t.getBoundingClientRect(); return r.left >= box.left - 1 && r.right <= box.right + 1; }); }""")
    data = page.evaluate("api('/api/compare')")
    shown = lambda value: f"{value * 100:.1f}%".replace(".", ",")
    for case, label in zip(data["cases"], ("Mau quên", "Vừa", "Nhớ lâu", "Nhớ lâu hơn", "Nhớ rất lâu"), strict=True):
        body.get_by_role("button", name=label, exact=True).click()
        expect(body.get_by_role("button", name=label, exact=True)).to_be_focused()
        for column, key in ((2, "before"), (3, "retention")):
            expect(results.locator(f"tbody td:nth-child({column})")).to_have_text([shown(a[key]) for a in case["algorithms"]])
            best = max(case["algorithms"], key=lambda a: a[key])
            even = key == "before" and case["id"] == "fast-forget"
            expect(results.locator(f"tbody td:nth-child({column}) b")).to_have_text([] if even else [shown(best[key])])
        # The stability of a group was chosen by hand, and the screen says so.
        expect(body).to_contain_text(f"Nhóm “{label.lower()}” là giả định")
        expect(body).to_contain_text(f"S lúc đầu là {case['s0']:g} ngày".replace(".", ","))
    # What the numbers say, not what one would like: SM-2 loses with three learners of five.
    expect(body).to_contain_text("SM-2 thua Leitner về tỷ lệ nhớ ở nhóm: nhớ lâu, nhớ lâu hơn, nhớ rất lâu. Hơn ở nhóm: vừa. Ngang nhau ở nhóm: mau quên.")
    expect(body).to_contain_text("Thêm sau khi đã xem kết quả của ba nhóm đầu: nhớ lâu hơn, nhớ rất lâu.")
    # Why both are so low with the two fast groups: exp(-1/S) with S0 and with half of it.
    expect(body).to_contain_text("qua một ngày đã chỉ còn 14% và 37%")
    expect(body).to_contain_text("hôm sau chỉ còn 2% và 14%")
    body.get_by_role("button", name="Vừa", exact=True).click()
    expect(body).to_contain_text("Lịch cố định đứng đầu cột cuối vì ôn rất ít")
    expect(body).to_contain_text("Đây không phải số liệu của bạn")
    slider = body.get_by_label("Xem số của ngày")
    slider.fill("1")
    expect(body.locator(".numbers-tip")).to_contain_text("Ngày 1: SM-2")
    body.get_by_role("button", name="Vừa", exact=True).click()
    _shot(page, "compare-1280")
    body.evaluate("(b) => b.scrollTo(0, 9999)")
    _shot(page, "compare-1280-end")
    page.get_by_role("tab", name="So sánh thuật toán").press("ArrowLeft")
    expect(page.get_by_role("tab", name="Thống kê")).to_be_focused()
    expect(body.locator(".numbers-tile")).to_have_count(4)
    assert errors == []


@pytest.mark.parametrize(("width", "height"), [(1280, 655), (954, 1036), (390, 800)])
def test_both_fit_the_window(opened, width, height):
    page, errors = opened(width, height)
    for tab in ("mine", "compare"):
        page.evaluate(f"FocusDeskStats.open('{tab}')")
        expect(page.locator("#numbersBody table").first).to_be_visible()
        assert page.evaluate(WIDER) <= 0
        page.wait_for_function("document.documentElement.scrollWidth <= innerWidth", timeout=2000)  # Ghi chú has slid in
        _shot(page, f"{tab}-{width}")
    assert errors == []


def test_a_failed_request_can_be_repeated(opened):
    page, _ = opened()
    page.route("**/api/compare", lambda route: route.abort())
    page.get_by_role("button", name="So sánh ba thuật toán").click()
    expect(page.locator("#numbersBody")).to_contain_text("Chưa lấy được số liệu.")
    page.unroute("**/api/compare")
    page.get_by_role("button", name="Thử lại").click()
    expect(page.locator("#numbersBody table").first).to_be_visible()


def test_no_motion_when_the_system_asks_for_none(opened):
    page, _ = opened(motion="reduce")
    page.get_by_role("button", name="Thống kê chi tiết").click()
    bar = page.locator(".numbers-columns i").first
    expect(bar).to_be_attached()
    assert bar.evaluate("(i) => getComputedStyle(i).animationName") == "none"
