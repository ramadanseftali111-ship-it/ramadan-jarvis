"""SQLite repositories for Windows agents and plugin manifests."""

from __future__ import annotations

import json

from lib.sqlite_runtime import SQLiteRuntime


class AgentsSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def create_enrollment(self, enrollment: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO agent_enrollments(id,label,code_hash,used,used_at,agent_id,created_by,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (enrollment["id"], enrollment["label"], enrollment["code_hash"], 0, None, None,
                 enrollment["created_by"], self._text(enrollment["created_at"]), self._text(enrollment["expires_at"])),
            )

    def claim_enrollment(self, code_hash: str, now: str) -> dict | None:
        with self.runtime.immediate_transaction() as connection:
            row = connection.execute(
                "SELECT id,label,code_hash,used,used_at,agent_id,created_by,created_at,expires_at "
                "FROM agent_enrollments WHERE code_hash=? AND used=0 AND expires_at>?",
                (code_hash, now),
            ).fetchone()
            if not row:
                return None
            connection.execute("UPDATE agent_enrollments SET used=1,used_at=? WHERE id=?", (now, row["id"]))
            return dict(row)

    def bind_agent(self, enrollment_id: str, agent_id: str) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("UPDATE agent_enrollments SET agent_id=? WHERE id=?", (agent_id, enrollment_id))

    def create_agent(self, agent: dict) -> None:
        values = {
            "registered_at": agent["registered_at"], "last_heartbeat_at": agent.get("last_heartbeat_at"),
            "revoked_at": agent.get("revoked_at"),
        }
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO agents(id,name,hostname,os_version,agent_version,registered_at,last_heartbeat_at,heartbeat_count,control_enabled,revoked,revoked_at,token_hash,enrollment_id,hub_last_poll_at,expires_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (agent["id"], agent["name"], agent["hostname"], agent["os_version"], agent["agent_version"],
                 self._text(values["registered_at"]), self._text(values["last_heartbeat_at"]), agent["heartbeat_count"],
                 int(agent["control_enabled"]), int(agent.get("revoked", False)), self._text(values["revoked_at"]),
                 agent["token_hash"], agent["enrollment_id"], None, agent.get("expires_at")),
            )

    def get_agent(self, agent_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
        return self._agent(row) if row else None

    def list_agents(self, limit: int = 200) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM agents ORDER BY registered_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._agent(row) for row in rows]

    def heartbeat(self, agent_id: str, at: str, agent_version: str | None) -> bool:
        with self.runtime.immediate_transaction() as connection:
            if agent_version:
                cursor = connection.execute(
                    "UPDATE agents SET last_heartbeat_at=?,heartbeat_count=heartbeat_count+1,agent_version=? WHERE id=?",
                    (at, agent_version, agent_id),
                )
            else:
                cursor = connection.execute(
                    "UPDATE agents SET last_heartbeat_at=?,heartbeat_count=heartbeat_count+1 WHERE id=?",
                    (at, agent_id),
                )
            return cursor.rowcount == 1

    def revoke(self, agent_id: str, at: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE agents SET revoked=1,revoked_at=?,token_hash='' WHERE id=?", (at, agent_id))
            return cursor.rowcount == 1

    def rotate_token(self, agent_id: str, token_hash: str, expires_at: str | None = None) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE agents SET token_hash=?, expires_at=? WHERE id=?", (token_hash, expires_at, agent_id))
            return cursor.rowcount == 1

    def renew_token(self, agent_id: str, old_hash: str, new_hash: str, expires_at: str) -> bool:
        """Atomic compare-and-swap: only the holder of the current token can renew it."""
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE agents SET token_hash=?, expires_at=? WHERE id=? AND token_hash=?",
                (new_hash, expires_at, agent_id, old_hash),
            )
            return cursor.rowcount == 1

    def count(self) -> int:
        with self.runtime.connect() as connection:
            return int(connection.execute("SELECT count(*) FROM agents").fetchone()[0])

    def count_online(self, cutoff) -> int:
        with self.runtime.connect() as connection:
            return int(connection.execute(
                "SELECT count(*) FROM agents WHERE last_heartbeat_at>=?", (self._text(cutoff),)
            ).fetchone()[0])

    def list_hub_online(self, cutoff, limit: int = 20) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM agents WHERE last_heartbeat_at>=? AND COALESCE(revoked,0)<>1 LIMIT ?",
                (self._text(cutoff), limit),
            ).fetchall()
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


class PluginsSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def create(self, plugin: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO plugins(id,slug,name,version,description,category,capabilities,enabled,connection_status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (plugin["id"], plugin["slug"], plugin["name"], plugin["version"], plugin["description"], plugin["category"],
                 json.dumps(plugin["capabilities"], ensure_ascii=False), int(plugin["enabled"]), plugin["connection_status"],
                 self._text(plugin["created_at"]), self._text(plugin["updated_at"])),
            )

    def get_by_id(self, plugin_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM plugins WHERE id=?", (plugin_id,)).fetchone()
        return self._plugin(row) if row else None

    def get_by_slug(self, slug: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM plugins WHERE slug=?", (slug,)).fetchone()
        return self._plugin(row) if row else None

    def list(self, limit: int = 500) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM plugins ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._plugin(row) for row in rows]

    def set_enabled(self, plugin_id: str, enabled: bool, updated_at: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE plugins SET enabled=?,updated_at=? WHERE id=?", (int(enabled), updated_at, plugin_id))
            return cursor.rowcount == 1

    def set_capabilities(self, plugin_id: str, capabilities: list[dict], updated_at: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE plugins SET capabilities=?,updated_at=? WHERE id=?",
                                        (json.dumps(capabilities, ensure_ascii=False), updated_at, plugin_id))
            return cursor.rowcount == 1

    def delete(self, plugin_id: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM plugins WHERE id=?", (plugin_id,))
            return cursor.rowcount == 1

    @staticmethod
    def _text(value) -> str:
        return value.isoformat(timespec="seconds") if hasattr(value, "isoformat") else str(value)

    @staticmethod
    def _plugin(row) -> dict:
        doc = dict(row)
        doc["enabled"] = bool(doc["enabled"])
        doc["capabilities"] = json.loads(doc["capabilities"] or "[]")
        return doc
