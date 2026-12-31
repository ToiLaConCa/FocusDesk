"""Change the password in a real browser against the real server; a refused request never puts what was typed on the screen."""

import json
import urllib.error

import pytest
from playwright.sync_api import expect, sync_playwright
from test_study_session import IsolatedServer, _api_json, _open_authenticated_page

OLD, NEW = "mat-khau-cu-0123", "mat-khau-moi-4567"
WRONG = "go-nham-mat-khau-89"


def _sign_in(url, password):
    """Token of a new sign-in, or the status the server refused it with."""
    try:
        return _api_json(f"{url}/api/auth/login", method="POST", body={"username": "user-0", "password": password})["token"]
    except urllib.error.HTTPError as err:
        return err.code


def _still_signed_in(url, token):
    try:
        return bool(_api_json(f"{url}/api/auth/me", token=token))
    except urllib.error.HTTPError as err:
        assert err.code == 401
        return False


@pytest.fixture
def account():
    """(page, address, token of this device); the page shows the account sheet with the password form open."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token = _api_json(f"{srv.url}/api/auth/setup", method="POST", body={"username": "user-0", "password": OLD})["token"]
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        page.evaluate("() => openAccountModal()")
        page.locator("#changePasswordDetails summary").click()
        try:
            yield page, srv.url, token
        finally:
            context.close()
            browser.close()


def _change(page, old, new):
    page.fill("#accountOldPassword", old)
    page.fill("#accountNewPassword", new)
    page.fill("#accountConfirmPassword", new)
    page.click("#accountChangePwdBtn")


def _assert_not_on_screen(page, *secrets):
    shown = page.evaluate("() => document.body.innerText + document.getElementById('toast').textContent")
    assert not [secret for secret in secrets if secret in shown]
    assert "{" not in page.locator("#toast").text_content()


def test_the_new_password_works_the_old_one_does_not_and_other_devices_are_signed_out(account):
    page, url, token = account
    other_device = _sign_in(url, OLD)
    assert _still_signed_in(url, other_device)

    _change(page, OLD, NEW)

    expect(page.locator("#toast")).to_contain_text("Đổi mật khẩu thành công")
    assert _sign_in(url, OLD) == 401
    assert not _still_signed_in(url, other_device)
    assert _still_signed_in(url, token)
    expect(page.locator("#authModal")).to_be_hidden()

    page.locator("#accountModal").get_by_role("button", name="Đăng xuất").click()
    page.locator("#confirmYes").click()
    expect(page.locator("#authModal")).to_be_visible()
    for password, signed_in in ((OLD, False), (NEW, True)):
        page.fill("#authUsernameInput", "user-0")
        page.fill("#authPasswordInput", password)
        page.click("#authLoginBtn")
        expect(page.locator("#toast")).to_contain_text("Đăng nhập thành công" if signed_in else "không chính xác")
        assert page.evaluate("() => localStorage.getItem('auth_token') !== null") is signed_in


def test_a_wrong_current_password_says_so_and_keeps_this_device_signed_in(account):
    page, url, token = account
    _change(page, WRONG, NEW)
    expect(page.locator("#toast")).to_contain_text("Mật khẩu hiện tại không đúng")
    page.wait_for_timeout(300)
    assert page.evaluate("() => localStorage.getItem('auth_token')") == token
    expect(page.locator("#accountModal")).to_be_visible()
    expect(page.locator("#authModal")).to_be_hidden()
    assert isinstance(_sign_in(url, OLD), str) and _sign_in(url, NEW) == 401


def test_the_same_password_again_is_refused_and_signs_nobody_out(account):
    page, url, _ = account
    other_device = _sign_in(url, OLD)
    _change(page, OLD, OLD)
    expect(page.locator("#toast")).to_have_text("Đổi mật khẩu thất bại: Mật khẩu mới phải khác mật khẩu hiện tại.")
    assert _still_signed_in(url, other_device)


@pytest.mark.parametrize("sent", [{"old": OLD}, {"old_password": OLD, "new_password": NEW}, [OLD, NEW]], ids=["missing", "renamed", "list"])
def test_a_password_the_server_cannot_read_is_not_printed(account, sent):
    """The real server refuses the damaged request with 422."""
    page, url, _ = account
    replies = []
    page.on("response", lambda res: replies.append(res) if "change-password" in res.url else None)
    page.route("**/api/auth/change-password", lambda route: route.continue_(post_data=json.dumps(sent)))
    _change(page, OLD, NEW)
    expect(page.locator("#toast")).to_contain_text("Đổi mật khẩu thất bại")
    assert [res.status for res in replies] == [422]
    assert OLD not in replies[0].text() and NEW not in replies[0].text()
    _assert_not_on_screen(page, OLD, NEW)
    assert isinstance(_sign_in(url, OLD), str)


def test_an_error_that_is_a_list_is_not_printed(account):
    """A server of an earlier version repeats the request in its answer."""
    page, _, _ = account
    echo = [{"type": "missing", "loc": ["body", "new_password"], "msg": "Field required", "input": {"old": OLD, "new": NEW}}]
    page.route("**/api/auth/change-password", lambda route: route.fulfill(status=422, json={"detail": echo}))
    _change(page, OLD, NEW)
    expect(page.locator("#toast")).to_contain_text("Đổi mật khẩu thất bại")
    _assert_not_on_screen(page, OLD, NEW)


def test_upload_texts_do_not_promise_a_cloud(account):
    """Files are stored on this machine only."""
    page, _, _ = account
    expect(page.locator("#uploadDocBtn")).to_have_text("Thêm tài liệu")
    assert "cloud" not in page.evaluate("() => document.documentElement.textContent").lower()
