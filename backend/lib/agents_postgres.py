"""PostgreSQL repositories for Windows agents and plugin manifests.

Separate from SQLite implementation. Not wired into app startup.
"""

from __future__ import annotations

import json
from typing import Any

from lib.postgres_runtime import PostgresRuntime


def _row_dict(row: Any) -> dict | None:
    if row is None:
        return None
    if isinstance(row, dict):
        return dict(row)
    return dict(row)


class AgentsPostgresRepository:
    def __init__(self, runtime: PostgresRuntime) -> None:
        self.runtime = runtime

    def create_enrollment(self, enrollment: dict) -> None:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO agent_enrollments(id,label,code_hash,used,used_at,agent_id,created_by,created_at,expires_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (enrollment["id"], enrollment["label"], enrollment["code_hash"], 0, None, None,
                     enrollment["created_by"], self._text(enrollment["created_at"]), self._text(enrollment["expires_at"])),
                )

    def claim_enrollment(self, code_hash: str, now: str) -> dict | None:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "SELECT id,label,code_hash,used,used_at,agent_id,created_by,created_at,expires_at "
                    "FROM agent_enrollments WHERE code_hash=%s AND used=0 AND expires_at>%s",
                    (code_hash, now),
                )
                row = _row_dict(cur.fetchone())
                if not row:
                    return None
                cur.execute("UPDATE agent_enrollments SET used=1,used_at=%s WHERE id=%s", (now, row["id"]))
                return row

    def bind_agent(self, enrollment_id: str, agent_id: str) -> None:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("UPDATE agent_enrollments SET agent_id=%s WHERE id=%s", (agent_id, enrollment_id))

    def create_agent(self, agent: dict) -> None:
        values = {
            "registered_at": agent["registered_at"], "last_heartbeat_at": agent.get("last_heartbeat_at"),
            "revoked_at": agent.get("revoked_at"),
        }
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO agents(id,name,hostname,os_version,agent_version,registered_at,last_heartbeat_at,heartbeat_count,control_enabled,revoked,revoked_at,token_hash,enrollment_id,hub_last_poll_at,expires_at) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (agent["id"], agent["name"], agent["hostname"], agent["os_version"], agent["agent_version"],
                     self._text(values["registered_at"]), self._text(values["last_heartbeat_at"]), agent["heartbeat_count"],
                     int(agent["control_enabled"]), int(agent.get("revoked", False)), self._text(values["revoked_at"]),
                     agent["token_hash"], agent["enrollment_id"], None, agent.get("expires_at")),
                )

    def get_agent(self, agent_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM agents WHERE id=%s", (agent_id,))
                row = _row_dict(cur.fetchone())
        return self._agent(row) if row else None

    def list_agents(self, limit: int = 200) -> list[dict]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM agents ORDER BY registered_at DESC LIMIT %s", (limit,))
                rows = cur.fetchall()
        return [self._agent(row) for row in rows]

    def heartbeat(self, agent_id: str, at: str, agent_version: str | None) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                if agent_version:
                    cur.execute(
                        "UPDATE agents SET last_heartbeat_at=%s,heartbeat_count=heartbeat_count+1,agent_version=%s WHERE id=%s",
                        (at, agent_version, agent_id),
                    )
                else:
                    cur.execute(
                        "UPDATE agents SET last_heartbeat_at=%s,heartbeat_count=heartbeat_count+1 WHERE id=%s",
                        (at, agent_id),
                    )
                return cur.rowcount == 1

    def revoke(self, agent_id: str, at: str) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("UPDATE agents SET revoked=1,revoked_at=%s,token_hash='' WHERE id=%s", (at, agent_id))
                return cur.rowcount == 1

    def rotate_token(self, agent_id: str, token_hash: str, expires_at: str | None = None) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("UPDATE agents SET token_hash=%s, expires_at=%s WHERE id=%s", (token_hash, expires_at, agent_id))
                return cur.rowcount == 1

    def renew_token(self, agent_id: str, old_hash: str, new_hash: str, expires_at: str) -> bool:
        """Atomic compare-and-swap: only the holder of the current token can renew it."""
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "UPDATE agents SET token_hash=%s, expires_at=%s WHERE id=%s AND token_hash=%s",
                    (new_hash, expires_at, agent_id, old_hash),
                )
                return cur.rowcount == 1

    def count(self) -> int:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT count(*) AS count FROM agents")
                row = _row_dict(cur.fetchone())
        return int(row["count"])

    def count_online(self, cutoff) -> int:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "SELECT count(*) AS count FROM agents WHERE last_heartbeat_at>=%s",
                    (self._text(cutoff),),
                )
                row = _row_dict(cur.fetchone())
        return int(row["count"])

    def list_hub_online(self, cutoff, limit: int = 20) -> list[dict]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "SELECT * FROM agents WHERE last_heartbeat_at>=%s AND COALESCE(revoked,0)<>1 LIMIT %s",
                    (self._text(cutoff), limit),
                )
                rows = cur.fetchall()
        return [self._agent(row) for row in rows]

    @staticmethod
    def _text(value) -> str | None:
        if value is None:
            return None
        if hasattr(value, "isoformat"):
            return value.isoformat(timespec="seconds")
        return str(value)

    @staticmethod
    def _agent(row) -> dict:
        doc = dict(row)
        for key in ("registered_at", "last_heartbeat_at", "revoked_at", "hub_last_poll_at"):
            value = doc.get(key)
            if isinstance(value, str) and value:
                doc[key] = value
        doc["control_enabled"] = bool(doc.get("control_enabled"))
        doc["revoked"] = bool(doc.get("revoked"))
        doc["heartbeat_count"] = int(doc.get("heartbeat_count") or 0)
        return doc


class PluginsPostgresRepository:
    def __init__(self, runtime: PostgresRuntime) -> None:
        self.runtime = runtime

    def create(self, plugin: dict) -> None:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO plugins(id,slug,name,version,description,category,capabilities,enabled,connection_status,created_at,updated_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (plugin["id"], plugin["slug"], plugin["name"], plugin["version"], plugin["description"], plugin["category"],
                     json.dumps(plugin["capabilities"], ensure_ascii=False), int(plugin["enabled"]), plugin["connection_status"],
                     self._text(plugin["created_at"]), self._text(plugin["updated_at"])),
                )

    def get_by_id(self, plugin_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM plugins WHERE id=%s", (plugin_id,))
                row = _row_dict(cur.fetchone())
        return self._plugin(row) if row else None

    def get_by_slug(self, slug: str) -> dict | None:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM plugins WHERE slug=%s", (slug,))
                row = _row_dict(cur.fetchone())
        return self._plugin(row) if row else None

    def list(self, limit: int = 500) -> list[dict]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM plugins ORDER BY created_at DESC LIMIT %s", (limit,))
                rows = cur.fetchall()
        return [self._plugin(row) for row in rows]

    def set_enabled(self, plugin_id: str, enabled: bool, updated_at: str) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("UPDATE plugins SET enabled=%s,updated_at=%s WHERE id=%s", (int(enabled), updated_at, plugin_id))
                return cur.rowcount == 1

    def set_capabilities(self, plugin_id: str, capabilities: list[dict], updated_at: str) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "UPDATE plugins SET capabilities=%s,updated_at=%s WHERE id=%s",
                    (json.dumps(capabilities, ensure_ascii=False), updated_at, plugin_id),
                )
                return cur.rowcount == 1

    def delete(self, plugin_id: str) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("DELETE FROM plugins WHERE id=%s", (plugin_id,))
                return cur.rowcount == 1

    @staticmethod
    def _text(value) -> str:
        return value.isoformat(timespec="seconds") if hasattr(value, "isoformat") else str(value)

    @staticmethod
    def _plugin(row) -> dict:
        doc = dict(row)
        doc["enabled"] = bool(doc["enabled"])
        doc["capabilities"] = json.loads(doc["capabilities"] or "[]")
        return doc
