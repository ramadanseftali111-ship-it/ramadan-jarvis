"""Criterion: Live security feed API is admin-only.

GET /api/security/events -> 401 without session, 403 for an operator, 200 for admin
with counts_24h {failed_logins, lockouts, denied, csrf_rejected, origin_rejected,
agent_rejected, active_sessions}, events (newest first) and threat_events list.
"""

import uuid

import httpx

from .conftest import api_url, login_headers


def test_security_events_requires_admin(client, anon_client):
    # anonymous -> 401
    r = anon_client.get("/security/events")
    assert r.status_code == 401, r.text

    # operator -> 403
    uname = f"tscheck-secfeed-op-{uuid.uuid4().hex[:8]}"
    r = client.post("/users", json={"username": uname, "display_name": "TSCheck Op",
                                     "password": "Yeni-Sifre-2026-op", "role": "operator"})
    assert r.status_code == 201, r.text
    op_headers = login_headers(uname, "Yeni-Sifre-2026-op")
    with httpx.Client(base_url=api_url(), timeout=30.0, headers=op_headers) as op_client:
        r = op_client.get("/security/events")
        assert r.status_code == 403, r.text

    # admin -> 200 with expected shape
    r = client.get("/security/events")
    assert r.status_code == 200, r.text
    body = r.json()
    counts = body["counts_24h"]
    for key in ("failed_logins", "lockouts", "denied", "csrf_rejected", "origin_rejected",
                "agent_rejected", "active_sessions"):
        assert key in counts, f"missing {key} in counts_24h: {counts}"
        assert isinstance(counts[key], int)
    assert isinstance(body["events"], list)
    assert isinstance(body["threat_events"], list)
    timestamps = [e["timestamp"] for e in body["events"]]
    assert timestamps == sorted(timestamps, reverse=True), "events must be newest first"
