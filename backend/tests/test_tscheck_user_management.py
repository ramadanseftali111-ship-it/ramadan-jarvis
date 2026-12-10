"""Criterion: User management for admins (API-level checks).

Admin can create a user and disable/enable others; disabling revokes that user's active
session (401) and blocks login; admin cannot disable self (API 400); operators cannot
list/manage users (403, covered by test_tscheck_security_feed.py's operator check and
test_security_phase2.py's operator-cannot-manage test).
"""

import uuid

import httpx

from .conftest import api_url, login_headers


def test_admin_cannot_disable_self(client):
    r = client.get("/auth/me")
    assert r.status_code == 200, r.text
    self_id = r.json()["user"]["id"]

    r = client.patch(f"/users/{self_id}", json={"disabled": True})
    assert r.status_code == 400, r.text


def test_admin_create_and_toggle_user(client):
    uname = f"tscheck-usermgmt-{uuid.uuid4().hex[:8]}"
    pw = "Yeni-Sifre-2026-ccc"

    r = client.post("/users", json={"username": uname, "display_name": "TSCheck Toggle",
                                     "password": pw, "role": "operator"})
    assert r.status_code == 201, r.text
    user_id = r.json()["id"]

    # user shows up in the admin listing
    r = client.get("/users")
    assert r.status_code == 200, r.text
    assert any(u["id"] == user_id for u in r.json()), "created user missing from GET /users"

    # log the new user in, keep the session
    headers = login_headers(uname, pw)

    # admin disables the user
    r = client.patch(f"/users/{user_id}", json={"disabled": True})
    assert r.status_code == 200, r.text
    assert r.json()["disabled"] is True

    # that user's active session is now 401
    with httpx.Client(base_url=api_url(), timeout=30.0, headers=headers) as disabled_client:
        r = disabled_client.get("/auth/me")
        assert r.status_code == 401, r.text

    # login is blocked while disabled
    r = httpx.post(api_url("/auth/login"), json={"username": uname, "password": pw}, timeout=30.0)
    assert r.status_code == 401, r.text

    # admin re-enables the user
    r = client.patch(f"/users/{user_id}", json={"disabled": False})
    assert r.status_code == 200, r.text
    assert r.json()["disabled"] is False

    # login works again
    r = httpx.post(api_url("/auth/login"), json={"username": uname, "password": pw}, timeout=30.0)
    assert r.status_code == 200, r.text
