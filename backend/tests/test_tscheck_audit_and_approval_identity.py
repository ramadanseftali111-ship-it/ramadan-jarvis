"""Covers: security events land in GET /api/audit, and admin approval decided_by
is taken from the authenticated session (not a spoofed body.approver)."""
import uuid

import httpx

from tests.conftest import api_url


def test_security_events_recorded_in_audit(admin_headers, anon_client):
    # Generate distinct security events so the audit trail has fresh rows to assert on.
    httpx.post(api_url("/auth/login"), json={"username": "ramazan", "password": "bad-pass"})  # auth.login_failed
    httpx.get(api_url("/tasks"), headers={**admin_headers, "Origin": "https://evil.example"})  # security.origin_rejected
    httpx.post(api_url("/tasks"), json={"title": "x"}, headers={"Cookie": admin_headers["Cookie"]})  # security.csrf_rejected

    r = httpx.get(api_url("/audit"), headers=admin_headers)
    assert r.status_code == 200, r.text
    items = r.json()
    events = {e.get("event") for e in items}
    assert any("login_failed" in e for e in events), events
    assert any("origin_rejected" in e for e in events), events
    assert any("csrf_rejected" in e for e in events), events
    assert any("login_succeeded" in e for e in events), events


def test_admin_decision_identity_cannot_be_spoofed(admin_headers, client):
    enroll = client.post("/agents/enrollments", json={"label": f"tscheck-identity-{uuid.uuid4().hex[:6]}"})
    assert enroll.status_code == 201
    code = enroll.json()["code"]
    reg = httpx.post(
        api_url("/agents/register"),
        json={"name": f"tscheck-agent-{uuid.uuid4().hex[:6]}", "hostname": "H"},
        headers={"X-Enrollment-Key": code},
    )
    assert reg.status_code == 201
    agent_id = reg.json()["agent"]["id"]

    title = f"tscheck-approval-identity-{uuid.uuid4().hex[:8]}"
    task = client.post("/tasks", json={"title": title})
    assert task.status_code == 201

    action = client.post(
        "/actions",
        json={
            "task_id": task.json()["id"],
            "agent_id": agent_id,
            "kind": "fs.read",
            "payload": {},
            "target": "/tmp/tscheck",
            "reason": "tscheck identity test",
        },
    )
    assert action.status_code == 201, action.text
    action_id = action.json()["id"]

    decided = client.post(
        f"/actions/{action_id}/decision",
        json={"decision": "approved", "approver": "someone-else"},
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["decided_by"] == "ramazan"
