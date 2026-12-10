"""Criterion: Active-session counter only counts usable sessions.

GET /api/security/events -> counts_24h.active_sessions counts sessions with
expires_at > now AND last_seen_at within SESSION_IDLE_MINUTES (default 30).
A session whose last_seen_at is older than the idle window must not be counted,
even though it has not expired yet.
"""

import os
import uuid
from datetime import datetime, timedelta, timezone

import pymongo

from .conftest import api_url, login_headers

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
DB_NAME = os.environ.get("DB_NAME", "app")
IDLE_MINUTES = int(os.environ.get("SESSION_IDLE_MINUTES", "30"))


def _mongo_db():
    return pymongo.MongoClient(MONGO_URL)[DB_NAME]


def test_stale_session_not_counted_as_active(client):
    uname = f"tscheck-activesess-{uuid.uuid4().hex[:8]}"
    r = client.post("/users", json={"username": uname, "display_name": "TSCheck ActiveSess",
                                     "password": "Yeni-Sifre-2026-as", "role": "operator"})
    assert r.status_code == 201, r.text
    user_id = r.json()["id"]

    try:
        # create a fresh session for this throwaway user -> it's usable right now
        login_headers(uname, "Yeni-Sifre-2026-as")

        db = _mongo_db()
        session_doc = db.sessions.find_one({"user_id": user_id}, sort=[("created_at", -1)])
        assert session_doc is not None, "freshly created session must exist in db.sessions"
        session_id = session_doc["id"]
        assert session_doc["expires_at"] > datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)

        # baseline: fresh session counted
        r = client.get("/security/events")
        assert r.status_code == 200, r.text
        baseline_active = r.json()["counts_24h"]["active_sessions"]
        assert baseline_active >= 1

        # push last_seen_at beyond the idle window, but keep expires_at in the future
        stale_last_seen = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=IDLE_MINUTES + 5)
        future_expiry = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=1)
        res = db.sessions.update_one(
            {"id": session_id},
            {"$set": {"last_seen_at": stale_last_seen, "expires_at": future_expiry}},
        )
        assert res.modified_count == 1

        # parallel tests log in/out concurrently: compare the API with a DB count taken in the same instant
        def usable() -> int:
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            return db.sessions.count_documents({"expires_at": {"$gt": now},
                                                "last_seen_at": {"$gt": now - timedelta(minutes=IDLE_MINUTES)}})
        assert db.sessions.count_documents({"id": session_id, "last_seen_at": {"$gt": stale_last_seen}}) == 0
        for _ in range(10):
            before = usable()
            r = client.get("/security/events")
            assert r.status_code == 200, r.text
            if usable() == before:
                assert r.json()["counts_24h"]["active_sessions"] == before, "idle-expired session must not be counted"
                break
        else:
            raise AssertionError("session count never stable long enough to compare")

        # the session is indeed still unexpired by expires_at alone, confirming the
        # drop is due to the idle (last_seen_at) rule, not plain expiry
        assert db.sessions.find_one({"id": session_id})["expires_at"] > datetime.now(timezone.utc).replace(tzinfo=None)
    finally:
        # no DELETE /users endpoint exists; disable the throwaway account instead
        client.patch(f"/users/{user_id}", json={"disabled": True})
