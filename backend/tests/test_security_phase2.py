"""Phase 2 security regression tests (auth, roles, CSRF, origin, brute force, agent credentials)."""
import uuid

import httpx

from tests.conftest import api_url, login_headers

EVIL = {"Origin": "https://evil.example"}


def test_anonymous_cannot_manage(anon_client):
    assert anon_client.get("/tasks").status_code == 401
    assert anon_client.post("/tasks", json={"title": "x"}).status_code == 401
    assert anon_client.post("/actions/x/decision", json={"decision": "approved"}).status_code == 401
    assert anon_client.post("/plugins", json={"slug": "abc", "name": "A", "version": "0.1.0"}).status_code == 401
    assert anon_client.post("/agents/enrollments", json={}).status_code == 401


def test_wrong_password_rejected(anon_client):
    assert anon_client.post("/auth/login", json={"username": "ramazan", "password": "definitely-wrong"}).status_code == 401


def test_foreign_origin_blocked(anon_client, admin_headers):
    assert anon_client.post("/auth/login", json={"username": "a", "password": "b"}, headers=EVIL).status_code == 403
    assert httpx.get(api_url("/tasks"), headers={**admin_headers, **EVIL}).status_code == 403


def test_csrf_required(admin_headers):
    no_csrf = {"Cookie": admin_headers["Cookie"]}
    assert httpx.post(api_url("/tasks"), json={"title": "csrf"}, headers=no_csrf).status_code == 403
    r = httpx.post(api_url("/tasks"), json={"title": "TEST_csrf_ok"}, headers=admin_headers)
    assert r.status_code == 201


def test_operator_cannot_approve_or_manage(client):
    name = f"op{uuid.uuid4().hex[:8]}"
    assert client.post("/users", json={"username": name, "password": "Operator-Pass-2026!", "role": "operator"}).status_code == 201
    op = login_headers(name, "Operator-Pass-2026!")
    assert httpx.post(api_url("/tasks"), json={"title": "TEST_operator_task"}, headers=op).status_code == 201
    assert httpx.post(api_url("/actions/any/decision"), json={"decision": "approved"}, headers=op).status_code == 403
    assert httpx.post(api_url("/plugins"), json={"slug": "op-x", "name": "X", "version": "0.1.0"}, headers=op).status_code == 403
    assert httpx.get(api_url("/users"), headers=op).status_code == 403


def test_logout_revokes_session():
    from tests.conftest import _ENV
    h = login_headers(_ENV["ADMIN_USERNAME"], _ENV["ADMIN_PASSWORD"])
    assert httpx.post(api_url("/auth/logout"), headers=h).status_code == 204
    assert httpx.get(api_url("/tasks"), headers=h).status_code == 401


def test_brute_force_lockout():
    user = f"ghost{uuid.uuid4().hex[:6]}"
    codes = [httpx.post(api_url("/auth/login"), json={"username": user, "password": "bad"}).status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429


def test_agent_credentials_single_use_and_revocable(client):
    code = client.post("/agents/enrollments", json={"label": "TEST"}).json()["code"]
    r = httpx.post(api_url("/agents/register"), json={"name": "TEST-PC", "hostname": "T"}, headers={"X-Enrollment-Key": code})
    assert r.status_code == 201
    agent_id, token = r.json()["agent"]["id"], r.json()["agent_token"]
    assert httpx.post(api_url("/agents/register"), json={"name": "X", "hostname": "Y"}, headers={"X-Enrollment-Key": code}).status_code == 401
    assert httpx.post(api_url(f"/agents/{agent_id}/heartbeat"), json={}, headers={"X-Agent-Token": token}).status_code == 200
    assert client.post(f"/agents/{agent_id}/revoke").status_code == 200
    assert httpx.post(api_url(f"/agents/{agent_id}/heartbeat"), json={}, headers={"X-Agent-Token": token}).status_code == 401
