"""A refused request (422) says so in Vietnamese and never repeats what was sent: a password or an API key would be on the screen."""

import pytest
from fastapi.routing import APIRoute

from backend.app.auth import reset_login_attempts
from backend.app.main import app

TYPED = "chuoi nguoi dung go vao"
WITH_BODY = sorted({
    (method, route.path.format(**dict.fromkeys(route.param_convertors, 1)))
    for route in app.routes if isinstance(route, APIRoute) and route.body_field
    for method in route.methods
})


@pytest.fixture(autouse=True)
def no_blocked_sign_in():
    reset_login_attempts()
    yield
    reset_login_attempts()


def _assert_refused_without_echo(res):
    assert res.status_code == 422, res.text
    assert TYPED not in res.text
    assert set(res.json()) == {"detail", "code"}
    assert isinstance(res.json()["detail"], str) and isinstance(res.json()["code"], str)


@pytest.mark.parametrize(("method", "path", "body"), [
    ("POST", "/api/auth/setup", {"password": TYPED}),
    ("POST", "/api/auth/setup", {"username": "a", "password": [TYPED]}),
    ("POST", "/api/auth/login", {"password": TYPED}),
    ("POST", "/api/auth/login", {"username": TYPED * 3, "password": TYPED}),
    ("POST", "/api/auth/change-password", {"old": TYPED}),
    ("POST", "/api/auth/change-password", {"old": TYPED, "new": [TYPED]}),
    ("POST", "/api/auth/change-password", {"old_password": TYPED, "new_password": TYPED}),
    ("POST", "/api/auth/primary-device", {"device_id": "x", "password": {"p": TYPED}}),
    ("POST", "/api/auth/primary-device", {"device_id": TYPED, "password": TYPED}),
    ("PUT", "/api/ai-config", {"api_key": TYPED}),
    ("PUT", "/api/ai-config", {"provider": TYPED, "api_key": TYPED}),
    ("PUT", "/api/ai-config", {"provider": "gemini", "api_key": [TYPED]}),
    ("POST", "/api/ai-config/test", {"provider": TYPED, "api_key": TYPED}),
    ("POST", "/api/ai-config/test", {"api_key": {"k": TYPED}}),
])
def test_a_refused_secret_is_not_repeated(client, method, path, body):
    _assert_refused_without_echo(client.request(method, path, json=body))


@pytest.mark.parametrize(("method", "path"), WITH_BODY)
def test_no_route_repeats_a_body_it_cannot_read(client, method, path):
    _assert_refused_without_echo(client.request(method, path, json=[TYPED]))


@pytest.mark.parametrize(("content", "content_type"), [
    (f"username=a&password={TYPED}", "application/x-www-form-urlencoded"),
    (f'{{"username": "a", "password": "{TYPED}"', "application/json"),
    (f'"{TYPED}"', "application/json"),
])
def test_a_sign_in_that_is_not_json_is_not_repeated(client, content, content_type):
    _assert_refused_without_echo(client.post("/api/auth/login", content=content, headers={"Content-Type": content_type}))


def test_a_wrong_address_is_not_repeated(client):
    _assert_refused_without_echo(client.get(f"/api/subjects/{TYPED}/documents"))
    _assert_refused_without_echo(client.delete(f"/api/documents/1?subject_id={TYPED}"))
