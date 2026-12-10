"""Shared Mongo handle — import `client`/`db` from here (server.py, routers, seed.py)."""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ASCENDING, DESCENDING, IndexModel

load_dotenv(Path(__file__).parent.parent / ".env")

mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ["DB_NAME"]]

logger = logging.getLogger(__name__)

# One entry per collection: every field a route filters, sorts, or dedupes on. Applied by ensure_indexes() at startup.
INDEXES: dict[str, list[IndexModel]] = {
    "status_checks": [IndexModel([("timestamp", DESCENDING)], name="timestamp_desc")],
    "tasks": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created"),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
    ],
    "agents": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("registered_at", DESCENDING)], name="registered_desc"),
        IndexModel([("last_heartbeat_at", DESCENDING)], name="heartbeat_desc"),
    ],
    "actions": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created"),
        IndexModel([("status", ASCENDING), ("expires_at", ASCENDING)], name="status_expires"),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
    ],
    "audit_events": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("timestamp", DESCENDING)], name="timestamp_desc"),
        IndexModel([("entity_type", ASCENDING), ("entity_id", ASCENDING), ("timestamp", DESCENDING)], name="entity_timestamp"),
    ],
    "users": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("username", ASCENDING)], name="username", unique=True)],
    "sessions": [
        IndexModel([("token_hash", ASCENDING)], name="token_hash", unique=True),
        IndexModel([("user_id", ASCENDING)], name="user_id"),
        IndexModel([("expires_at", ASCENDING)], name="expires_ttl", expireAfterSeconds=0),
    ],
    "login_attempts": [
        IndexModel([("username", ASCENDING), ("at", DESCENDING)], name="user_at"),
        IndexModel([("ip", ASCENDING), ("at", DESCENDING)], name="ip_at"),
        IndexModel([("at", ASCENDING)], name="at_ttl", expireAfterSeconds=3600),
    ],
    "agent_enrollments": [
        IndexModel([("code_hash", ASCENDING)], name="code_hash", unique=True),
        IndexModel([("expires_at", ASCENDING)], name="expires_ttl", expireAfterSeconds=7 * 24 * 3600),
    ],
    "plugins": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("slug", ASCENDING)], name="slug", unique=True),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
    ],
    "user_settings": [IndexModel([("user_id", ASCENDING)], name="user_id", unique=True)],
    "ai_providers": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("slug", ASCENDING)], name="slug", unique=True)],
    "memory_entries": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING), ("kind", ASCENDING), ("created_at", DESCENDING)], name="user_kind_created"),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
    ],
    "ai_agents": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("created_at", ASCENDING)], name="created")],
    "automations": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("enabled", ASCENDING), ("next_run_at", ASCENDING)], name="enabled_next"),
        IndexModel([("created_at", ASCENDING)], name="created"),
    ],
    "automation_runs": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("run_at", DESCENDING)], name="run_at_desc")],
    "cron_runs": [IndexModel([("run_id", ASCENDING)], name="run_id", unique=True), IndexModel([("at", ASCENDING)], name="at_ttl", expireAfterSeconds=7 * 24 * 3600)],
    "chat_messages": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created")],
    "assistant_pending": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("user_id", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)], name="user_status")],
    "diagnostic_runs": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("created_at", DESCENDING)], name="created_desc")],
    "apks": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("sha256", ASCENDING)], name="sha256"), IndexModel([("uploaded_at", DESCENDING)], name="uploaded_desc")],
    "hub_connections": [IndexModel([("platform_slug", ASCENDING)], name="platform", unique=True)],
    "hub_agents": [IndexModel([("slug", ASCENDING)], name="slug", unique=True)],
    "hub_tasks": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("active_key", ASCENDING)], name="active_key_unique", unique=True, partialFilterExpression={"active_key": {"$type": "string"}}),
        IndexModel([("status", ASCENDING), ("environment", ASCENDING), ("created_at", ASCENDING)], name="claim"),
        IndexModel([("agent_slug", ASCENDING), ("created_at", DESCENDING)], name="agent_created"),
        IndexModel([("parent_id", ASCENDING)], name="parent"), IndexModel([("run_id", ASCENDING)], name="run"),
    ],
    "hub_approvals": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created")],
    "hub_activity": [IndexModel([("at", DESCENDING)], name="at_desc"), IndexModel([("agent_slug", ASCENDING), ("at", DESCENDING)], name="agent_at"),
                     IndexModel([("at", ASCENDING)], name="at_ttl", expireAfterSeconds=60 * 24 * 3600)],
    "hub_errors": [IndexModel([("at", DESCENDING)], name="at_desc"), IndexModel([("agent_slug", ASCENDING), ("at", DESCENDING)], name="agent_at")],
    "hub_messages": [IndexModel([("at", DESCENDING)], name="at_desc")],
    "hub_events": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("platform_slug", ASCENDING), ("topic", ASCENDING), ("processed", ASCENDING)], name="inbox"),
                   IndexModel([("received_at", DESCENDING)], name="received_desc")],
    # live model tracking (lib/model_tracker.py): one row per AI request, provider-reported model; kept 90 days
    "model_usage": [IndexModel([("source", ASCENDING), ("at", DESCENDING)], name="source_at"), IndexModel([("at", ASCENDING)], name="at_ttl_90d", expireAfterSeconds=90 * 86400)],
    # atomic webhook replay guard (lib/hub/webhook_guard.py): one row per platform body hash / event id, expires_at = seen + 7 days
    "hub_webhook_seen": [IndexModel([("key", ASCENDING)], name="key", unique=True), IndexModel([("expires_at", ASCENDING)], name="expires_ttl", expireAfterSeconds=0)],
    "hub_agent_memory": [IndexModel([("agent_slug", ASCENDING), ("created_at", DESCENDING)], name="agent_created")],
    "hub_runs": [IndexModel([("id", ASCENDING)], name="id", unique=True), IndexModel([("created_at", DESCENDING)], name="created_desc")],
    "hub_oauth_states": [IndexModel([("state_hash", ASCENDING)], name="state", unique=True), IndexModel([("expires_at", ASCENDING)], name="expires_ttl", expireAfterSeconds=0)],
}


async def ensure_indexes() -> None:
    for collection, models in INDEXES.items():
        for model in models:  # one at a time so a bad spec skips only itself
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:  # never block boot on an index; the log line names what to fix
                logger.error("ensure_indexes(%s.%s): %s", collection, model.document["name"], exc)
