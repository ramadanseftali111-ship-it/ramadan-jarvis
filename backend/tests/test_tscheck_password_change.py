"""Criterion: Password change from the holographic UI (API-level checks).

Wrong current password -> 400. Valid change -> 204, other sessions of that user get 401,
old password rejected at login, new password works. Operates only on a throwaway admin
created via POST /api/users; never touches the seeded account.
"""

import uuid

import httpx

from .conftest import api_url, login_headers


def test_password_change_flow(client):
    uname = f"tscheck-pwchange-{uuid.uuid4().hex[:8]}"
    old_pw = "Yeni-Sifre-2026-aaa"
    new_pw = "Yeni-Sifre-2026-bbb"

    r = client.post("/users", json={"username": uname, "display_name": "TSCheck PW",
                                     "password": old_pw, "role": "admin"})
    assert r.status_code == 201, r.text

    # session A (will change password) and session B (should be revoked)
    headers_a = login_headers(uname, old_pw)
    headers_b = login_headers(uname, old_pw)

    with httpx.Client(base_url=api_url(), timeout=30.0, headers=headers_a) as client_a:
        # wrong current password -> 400
        r = client_a.post("/auth/password", json={"current_password": "totally-wrong-pw",
                                                    "new_password": new_pw})
        assert r.status_code == 400, r.text

        # valid change -> 204
        r = client_a.post("/auth/password", json={"current_password": old_pw, "new_password": new_pw})
        assert r.status_code == 204, r.text

    # other session (B) is now revoked
    with httpx.Client(base_url=api_url(), timeout=30.0, headers=headers_b) as client_b:
        r = client_b.get("/auth/me")
        assert r.status_code == 401, r.text

    # old password rejected at login
    r = httpx.post(api_url("/auth/login"), json={"username": uname, "password": old_pw}, timeout=30.0)
    assert r.status_code == 401, r.text

    # new password works
    r = httpx.post(api_url("/auth/login"), json={"username": uname, "password": new_pw}, timeout=30.0)
    assert r.status_code == 200, r.text
