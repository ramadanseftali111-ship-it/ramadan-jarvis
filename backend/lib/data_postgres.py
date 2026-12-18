"""PostgreSQL repositories for automation, memory and AI model data.

Separate from SQLite implementation. Not wired into app startup.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from lib.postgres_runtime import PostgresRuntime


def text(value) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat(timespec="seconds")
    return str(value)


def _row_dict(row: Any) -> dict | None:
    if row is None:
        return None
    return dict(row) if not isinstance(row, dict) else dict(row)


class AutomationPostgresRepository:
    def __init__(self, runtime: PostgresRuntime) -> None:
        self.runtime = runtime

    def create(self, automation: dict) -> None:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO automations(id,title,task_title,task_description,task_priority,schedule_type,time,weekdays,day_of_month,run_date,timezone,enabled,next_run_at,last_run_at,run_count,created_by,created_at,updated_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (automation["id"], automation["title"], automation["task_title"], automation["task_description"], automation["task_priority"], automation["schedule_type"], automation["time"],
                     json.dumps(automation.get("weekdays", [])), automation.get("day_of_month"), automation.get("run_date"), automation["timezone"], int(automation["enabled"]),
                     text(automation["next_run_at"]) if automation.get("next_run_at") else None,
                     text(automation["last_run_at"]) if automation.get("last_run_at") else None,
                     automation.get("run_count", 0), automation.get("created_by", ""), text(automation["created_at"]), text(automation["updated_at"])),
                )

    def list_due(self, now: datetime) -> list[dict]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM automations WHERE enabled=1 AND next_run_at<=%s", (text(now),))
                rows = cur.fetchall()
        return [self._automation(row) for row in rows]

    def claim(self, automation_id: str, expected_next: str, next_run: str | None, now: datetime) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "UPDATE automations SET next_run_at=%s,last_run_at=%s,run_count=run_count+1,updated_at=%s WHERE id=%s AND next_run_at=%s",
                    (text(next_run) if next_run else None, text(now), text(now), automation_id, expected_next),
                )
                return cur.rowcount == 1

    def get(self, automation_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM automations WHERE id=%s", (automation_id,))
                row = _row_dict(cur.fetchone())
        return self._automation(row) if row else None

    def list(self) -> list[dict]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM automations ORDER BY created_at ASC")
                rows = cur.fetchall()
        return [self._automation(row) for row in rows]

    def replace(self, automation: dict) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "UPDATE automations SET title=%s,task_title=%s,task_description=%s,task_priority=%s,schedule_type=%s,time=%s,weekdays=%s,day_of_month=%s,run_date=%s,timezone=%s,enabled=%s,next_run_at=%s,last_run_at=%s,run_count=%s,created_by=%s,updated_at=%s WHERE id=%s",
                    (automation["title"], automation["task_title"], automation["task_description"], automation["task_priority"], automation["schedule_type"], automation["time"], json.dumps(automation.get("weekdays", [])), automation.get("day_of_month"), automation.get("run_date"), automation["timezone"], int(automation["enabled"]),
                     text(automation["next_run_at"]) if automation.get("next_run_at") else None,
                     text(automation["last_run_at"]) if automation.get("last_run_at") else None,
                     automation.get("run_count", 0), automation.get("created_by", ""), text(automation["updated_at"]), automation["id"]),
                )
                return cur.rowcount == 1

    def set_enabled(self, automation_id: str, enabled: bool, next_run: str | None, now: datetime) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("UPDATE automations SET enabled=%s,next_run_at=%s,updated_at=%s WHERE id=%s", (int(enabled), text(next_run) if next_run else None, text(now), automation_id))
                return cur.rowcount == 1

    def touch_run(self, automation_id: str, run_at: datetime) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("UPDATE automations SET last_run_at=%s,run_count=run_count+1,updated_at=%s WHERE id=%s", (text(run_at), text(run_at), automation_id))
                return cur.rowcount == 1

    def delete(self, automation_id: str) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("DELETE FROM automations WHERE id=%s", (automation_id,))
                return cur.rowcount == 1

    def count_enabled(self) -> int:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT count(*) AS count FROM automations WHERE enabled=1")
                row = _row_dict(cur.fetchone())
        return int(row["count"])

    def note_cron(self, run_id: str, at: datetime) -> bool:
        with self.runtime.transaction() as connection:
            try:
                with connection.transaction():
                    with connection.cursor() as cur:
                        cur.execute("INSERT INTO cron_runs(run_id,at) VALUES(%s,%s)", (run_id, text(at)))
                return True
            except Exception:
                return False

    def list_runs(self, limit: int = 30) -> list[dict]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM automation_runs ORDER BY run_at DESC LIMIT %s", (limit,))
                rows = cur.fetchall()
        return [_row_dict(row) for row in rows]

    def append_run(self, run: dict) -> None:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO automation_runs(id,automation_id,automation_title,run_at,trigger,status,task_id,task_title,error) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (run["id"], run["automation_id"], run["automation_title"], text(run["run_at"]), run["trigger"], run["status"], run.get("task_id"), run.get("task_title"), run.get("error")),
                )

    def _automation(self, row) -> dict:
        doc = dict(row)
        doc["enabled"] = bool(doc["enabled"])
        doc["weekdays"] = json.loads(doc["weekdays"] or "[]")
        for field in ("next_run_at", "last_run_at"):
            if doc.get(field) == "":
                doc[field] = None
        return doc


class MemoryPostgresRepository:
    def __init__(self, runtime: PostgresRuntime) -> None:
        self.runtime = runtime

    def create(self, entry: dict) -> None:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("INSERT INTO memory_entries(id,user_id,kind,content,tags,source,created_at,updated_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                               (entry["id"], entry["user_id"], entry["kind"], entry["content"], json.dumps(entry.get("tags", []), ensure_ascii=False), entry.get("source", "manual"), text(entry["created_at"]), text(entry["updated_at"])))

    def list(self, user_id: str, kind: str | None = None, limit: int = 500) -> list[dict]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                if kind:
                    cur.execute("SELECT * FROM memory_entries WHERE user_id=%s AND kind=%s ORDER BY created_at DESC LIMIT %s", (user_id, kind, limit))
                else:
                    cur.execute("SELECT * FROM memory_entries WHERE user_id=%s ORDER BY created_at DESC LIMIT %s", (user_id, limit))
                rows = cur.fetchall()
        return [self._entry(row) for row in rows]

    def get(self, entry_id: str, user_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM memory_entries WHERE id=%s AND user_id=%s", (entry_id, user_id))
                row = _row_dict(cur.fetchone())
        return self._entry(row) if row else None

    def update(self, entry_id: str, user_id: str, changes: dict, now: datetime) -> bool:
        allowed = {"kind", "content", "tags", "source"}
        changes = {key: value for key, value in changes.items() if key in allowed}
        if not changes:
            return False
        assignments, values = [], []
        for key, value in changes.items():
            assignments.append(f"{key}=%s")
            values.append(json.dumps(value, ensure_ascii=False) if key == "tags" else value)
        assignments.append("updated_at=%s")
        values.extend((text(now), entry_id, user_id))
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("UPDATE memory_entries SET " + ",".join(assignments) + " WHERE id=%s AND user_id=%s", values)
                return cur.rowcount == 1

    def delete(self, entry_id: str, user_id: str) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("DELETE FROM memory_entries WHERE id=%s AND user_id=%s", (entry_id, user_id))
                return cur.rowcount == 1

    def count_all(self) -> int:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT count(*) AS count FROM memory_entries")
                row = _row_dict(cur.fetchone())
        return int(row["count"])

    def count_by_kind(self, user_id: str) -> dict[str, int]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT kind,count(*) AS total FROM memory_entries WHERE user_id=%s GROUP BY kind", (user_id,))
                rows = cur.fetchall()
        return {_row_dict(row)["kind"]: _row_dict(row)["total"] for row in rows}

    def clear(self, user_id: str) -> int:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("DELETE FROM memory_entries WHERE user_id=%s", (user_id,))
                return cur.rowcount

    def delete_probe(self, user_id: str, probe: str) -> int:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("DELETE FROM memory_entries WHERE user_id=%s AND content LIKE %s", (user_id, f"%{probe}%"))
                return cur.rowcount

    def search(self, user_id: str, query: str, limit: int = 50) -> list[dict]:
        needle = query.lower()
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM memory_entries WHERE user_id=%s ORDER BY created_at DESC", (user_id,))
                rows = cur.fetchall()
        return [self._entry(row) for row in rows if needle in (_row_dict(row).get("content") or "").lower() or needle in (_row_dict(row).get("tags") or "").lower()][:limit]

    def search_content_terms(self, user_id: str, terms: list[str], limit: int) -> list[dict]:
        patterns = [re.compile(re.escape(term), re.IGNORECASE) for term in terms]
        matches = []
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM memory_entries WHERE user_id=%s ORDER BY created_at DESC", (user_id,))
                rows = cur.fetchall()
        for raw in rows:
            row = _row_dict(raw)
            if any(pattern.search(row.get("content") or "") for pattern in patterns):
                matches.append(self._entry(row))
                if len(matches) == limit:
                    break
        return matches

    def _entry(self, row) -> dict:
        doc = _row_dict(row)
        doc["tags"] = json.loads(doc["tags"] or "[]")
        return doc


class AIProvidersPostgresRepository:
    def __init__(self, runtime: PostgresRuntime) -> None:
        self.runtime = runtime

    def list(self) -> list[dict]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM ai_providers ORDER BY created_at DESC")
                rows = cur.fetchall()
        return [self._provider(row) for row in rows]

    def get_slug(self, slug: str) -> dict | None:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM ai_providers WHERE slug=%s", (slug,))
                row = _row_dict(cur.fetchone())
        return self._provider(row) if row else None

    def get_id(self, provider_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM ai_providers WHERE id=%s", (provider_id,))
                row = _row_dict(cur.fetchone())
        return self._provider(row) if row else None

    def update(self, provider_id: str, changes: dict) -> bool:
        allowed = {"name", "endpoint_url", "model", "models", "api_key_enc", "key_mask", "enabled", "builtin", "status", "last_tested_at", "last_latency_ms", "last_error", "updated_at"}
        changes = {key: value for key, value in changes.items() if key in allowed}
        if not changes:
            return True
        assignments, values = [], []
        for key, value in changes.items():
            assignments.append(f"{key}=%s")
            if key == "models":
                values.append(json.dumps(value, ensure_ascii=False))
            elif key == "last_tested_at" or key == "updated_at":
                values.append(text(value) if value else None)
            else:
                values.append(value)
        values.append(provider_id)
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("UPDATE ai_providers SET " + ",".join(assignments) + " WHERE id=%s", values)
                return cur.rowcount == 1

    def add_models(self, slug: str, models: list[str]) -> bool:
        provider = self.get_slug(slug)
        if not provider:
            return False
        merged = list(dict.fromkeys([*provider["models"], *models]))
        return self.update(provider["id"], {"models": merged, "updated_at": datetime.now(timezone.utc)})

    def delete(self, provider_id: str) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("DELETE FROM ai_providers WHERE id=%s", (provider_id,))
                return cur.rowcount == 1

    def upsert_seed(self, provider: dict) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT id FROM ai_providers WHERE slug=%s", (provider["slug"],))
                existing = cur.fetchone()
                if existing:
                    return False
                cur.execute(
                    "INSERT INTO ai_providers(id,slug,name,kind,endpoint_url,model,models,has_key,key_mask,api_key_enc,enabled,builtin,status,last_tested_at,last_latency_ms,last_error,created_at,updated_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (provider["id"], provider["slug"], provider["name"], provider["kind"], provider["endpoint_url"], provider["model"], json.dumps(provider.get("models", []), ensure_ascii=False),
                     int(bool(provider.get("api_key_enc"))), provider.get("key_mask", ""), provider.get("api_key_enc"), int(provider.get("enabled", True)), int(provider.get("builtin", False)), provider.get("status", "untested"),
                     text(provider["last_tested_at"]) if provider.get("last_tested_at") else None,
                     provider.get("last_latency_ms"), provider.get("last_error", ""), text(provider["created_at"]), text(provider["updated_at"])),
                )
                return True

    def _provider(self, row) -> dict:
        doc = _row_dict(row)
        doc["models"] = json.loads(doc["models"] or "[]")
        doc["enabled"] = bool(doc["enabled"])
        doc["builtin"] = bool(doc["builtin"])
        for field in ("last_tested_at", "created_at", "updated_at"):
            value = doc.get(field)
            if value:
                parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                doc[field] = parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            else:
                doc[field] = None
        return doc
