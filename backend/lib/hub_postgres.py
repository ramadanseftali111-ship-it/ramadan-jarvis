"""PostgreSQL repository for Hub state, queues and audit-like activity records.

Separate from SQLite implementation. Not wired into app startup."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from typing import Any

from lib.postgres_runtime import PostgresRuntime


class HubPostgresRepository:
    def __init__(self, runtime: PostgresRuntime) -> None:
        self.runtime = runtime

    @staticmethod
    def _dt(value) -> str:
        if value is None:
            return ""
        if hasattr(value, "isoformat"):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.isoformat(timespec="seconds")
        return str(value)

    def get_connection(self, slug: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM hub_connections WHERE platform_slug=%s", (slug,)).fetchone()
        doc = self._json_row(row, ("config", "secret_masks", "granted_scopes")) if row else None
        if doc is not None:
            gs = doc.get("granted_scopes")
            if isinstance(gs, str):
                try:
                    gs = json.loads(gs)
                except Exception:
                    gs = []
            doc["granted_scopes"] = gs if isinstance(gs, list) else []
        return doc

    def upsert_connection(self, slug: str, values: dict) -> None:
        current = self.get_connection(slug) or {}
        merged = dict(current)
        merged.update(values)
        now = self._dt(datetime.now(timezone.utc))
        granted_scopes = merged.get("granted_scopes", [])
        if isinstance(granted_scopes, str):
            try:
                granted_scopes = json.loads(granted_scopes)
            except Exception:
                granted_scopes = []
        if not isinstance(granted_scopes, list):
            granted_scopes = []
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO hub_connections(platform_slug,config,secret_masks,creds_enc,status,last_error,status_note,updated_at,created_at,webhook_token_enc,browser_allowed,oauth_connected,granted_scopes,method,last_tested_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT(platform_slug) DO UPDATE SET config=excluded.config,secret_masks=excluded.secret_masks,creds_enc=excluded.creds_enc,status=excluded.status,last_error=excluded.last_error,status_note=excluded.status_note,updated_at=excluded.updated_at,webhook_token_enc=excluded.webhook_token_enc,browser_allowed=excluded.browser_allowed,oauth_connected=excluded.oauth_connected,granted_scopes=excluded.granted_scopes,method=excluded.method,last_tested_at=excluded.last_tested_at",
                (slug, json.dumps(merged.get("config", {}), ensure_ascii=False), json.dumps(merged.get("secret_masks", {}), ensure_ascii=False),
                 merged.get("creds_enc"), merged.get("status", "test_mode"), merged.get("last_error", ""), merged.get("status_note", ""),
                 self._dt(merged.get("updated_at", now)), self._dt(merged.get("created_at", now)), merged.get("webhook_token_enc"),
                 int(bool(merged.get("browser_allowed"))) if merged.get("browser_allowed") is not None else None,
                 int(bool(merged.get("oauth_connected"))) if merged.get("oauth_connected") is not None else None,
                 json.dumps(granted_scopes, ensure_ascii=False), merged.get("method", ""),
                 self._dt(merged.get("last_tested_at", ""))),
            )

    def create_oauth_state(self, state_hash: str, slug: str, redirect_uri: str, actor: str, created_at: datetime, expires_at: datetime) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO hub_oauth_states(state_hash,slug,redirect_uri,actor,created_at,expires_at) VALUES(%s,%s,%s,%s,%s,%s)",
                               (state_hash, slug, redirect_uri, actor, self._dt(created_at), self._dt(expires_at)))

    def claim_oauth_state(self, state_hash: str, now: datetime) -> dict | None:
        with self.runtime.immediate_transaction() as connection:
            row = connection.execute("SELECT * FROM hub_oauth_states WHERE state_hash=%s AND expires_at>%s", (state_hash, self._dt(now))).fetchone()
            if row:
                connection.execute("DELETE FROM hub_oauth_states WHERE state_hash=%s", (state_hash,))
                return dict(row)
        return None

    def delete_connection(self, slug: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM hub_connections WHERE platform_slug=%s", (slug,))
            return cursor.rowcount == 1

    def ensure_hub_agent(self, slug: str, values: dict) -> dict:
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO hub_agents(slug,name,enabled,state,instructions,permissions,schedule,stats,created_at,updated_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(slug) DO NOTHING",
                (slug, values.get("name", slug), int(values.get("enabled", True)), values.get("state", "idle"),
                 values.get("instructions", ""), json.dumps(values.get("permissions", {}), ensure_ascii=False),
                 json.dumps(values.get("schedule", {}), ensure_ascii=False), json.dumps(values.get("stats", {}), ensure_ascii=False),
                 self._dt(values.get("created_at", datetime.now(timezone.utc))), self._dt(values.get("updated_at", datetime.now(timezone.utc)))),
            )
            row = connection.execute("SELECT * FROM hub_agents WHERE slug=%s", (slug,)).fetchone()
        return self._json_row(row, ("permissions", "schedule", "stats"))

    def get_hub_agent(self, slug: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM hub_agents WHERE slug=%s", (slug,)).fetchone()
        return self._json_row(row, ("permissions", "schedule", "stats")) if row else None

    def list_hub_agents(self) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM hub_agents").fetchall()
        return [self._json_row(row, ("permissions", "schedule", "stats")) for row in rows]

    def agent_queue_counts(self, slug: str) -> tuple[int, int]:
        with self.runtime.connect() as connection:
            queued = connection.execute(
                "SELECT count(*) AS count FROM hub_tasks WHERE agent_slug=%s AND status IN ('queued','running')", (slug,)
            ).fetchone()["count"]
            pending = connection.execute(
                "SELECT count(*) AS count FROM hub_approvals WHERE agent_slug=%s AND status='pending'", (slug,)
            ).fetchone()["count"]
        return int(queued), int(pending)

    def customer_summary_counts(self, since: datetime) -> tuple[int, int]:
        with self.runtime.connect() as connection:
            questions = connection.execute(
                "SELECT count(*) AS count FROM hub_tasks WHERE agent_slug=%s AND op=%s AND created_at>=%s",
                ("crm", "customer.answer_order_question", self._dt(since)),
            ).fetchone()["count"]
            pending = connection.execute(
                "SELECT count(*) AS count FROM hub_approvals WHERE op=%s AND status=%s", ("messages.reply", "pending")
            ).fetchone()["count"]
        return int(questions), int(pending)

    def upsert_task(self, task: dict) -> bool:
        with self.runtime.immediate_transaction() as connection:
            if task.get("active_key"):
                existing = connection.execute("SELECT id FROM hub_tasks WHERE active_key=%s", (task["active_key"],)).fetchone()
                if existing:
                    return False
            self._insert_task(connection, task)
            return True

    def enqueue_task(self, task: dict, approval: dict | None = None) -> dict | None:
        with self.runtime.immediate_transaction() as connection:
            if task.get("active_key"):
                existing = connection.execute("SELECT * FROM hub_tasks WHERE active_key=%s", (task["active_key"],)).fetchone()
                if existing:
                    return self._json_row(existing, ("input", "result"))
            self._insert_task(connection, task)
            if approval is not None:
                connection.execute(
                    "INSERT INTO hub_approvals(id,task_id,agent_slug,op,title,summary,risk,payload,data_mode,status,"
                    "created_at,expires_at,decided_by,decided_at,note) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (approval["id"], approval["task_id"], approval["agent_slug"], approval["op"], approval["title"],
                     approval["summary"], approval["risk"], json.dumps(approval["payload"], ensure_ascii=False),
                     approval["data_mode"], approval["status"], self._dt(approval["created_at"]),
                     self._dt(approval["expires_at"]), approval["decided_by"],
                     self._dt(approval["decided_at"]) if approval["decided_at"] else None, approval["note"]),
                )
        return None

    def _insert_task(self, connection, task: dict) -> None:
        connection.execute(
            "INSERT INTO hub_tasks(id,agent_slug,op,op_name,input,status,progress,progress_note,method,environment,data_mode,result,error,requires_approval,approved,approval_id,parent_id,run_id,origin,created_by,attempts,active_key,desktop_agent_id,created_at,started_at,finished_at,duration_ms) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            tuple(self._task_value(task, key) for key in (
                "id", "agent_slug", "op", "op_name", "input", "status", "progress", "progress_note", "method", "environment", "data_mode",
                "result", "error", "requires_approval", "approved", "approval_id", "parent_id", "run_id", "origin", "created_by",
                "attempts", "active_key", "desktop_agent_id", "created_at", "started_at", "finished_at", "duration_ms",
            )),
        )

    def get_task(self, task_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM hub_tasks WHERE id=%s", (task_id,)).fetchone()
        return self._json_row(row, ("input", "result")) if row else None

    def list_tasks(self, agent: str | None = None, status: str | None = None, run_id: str | None = None, limit: int = 50) -> list[dict]:
        clauses, values = [], []
        if agent:
            clauses.append("agent_slug=%s")
            values.append(agent)
        if status:
            clauses.append("status IN (" + ",".join("%s" for _ in status.split(",")) + ")")
            values.extend(status.split(","))
        if run_id:
            clauses.append("run_id=%s")
            values.append(run_id)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM hub_tasks" + where + " ORDER BY created_at DESC LIMIT %s", (*values, limit)).fetchall()
        return [self._json_row(row, ("input", "result")) for row in rows]

    def claim_cloud_task(self, now: datetime) -> dict | None:
        with self.runtime.immediate_transaction() as connection:
            row = connection.execute(
                "SELECT id FROM hub_tasks WHERE status='queued' AND environment='cloud' "
                "AND NOT EXISTS (SELECT 1 FROM hub_agents WHERE hub_agents.slug=hub_tasks.agent_slug "
                "AND (state='stopped' OR enabled=0)) ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            row = connection.execute(
                "UPDATE hub_tasks SET status='running',started_at=%s,progress=5,progress_note='Başladı', "
                "attempts=COALESCE(attempts,0)+1 WHERE id=%s AND status='queued' RETURNING *",
                (self._dt(now), row["id"]),
            ).fetchone()
        if row is None:
            return None
        task = self._json_row(row, ("input", "result"))
        task["started_at"] = datetime.fromisoformat(task["started_at"])
        return task

    def recover_cloud_tasks(self, now: datetime) -> list[dict]:
        failures = []
        with self.runtime.immediate_transaction() as connection:
            rows = connection.execute(
                "SELECT * FROM hub_tasks WHERE status='running' AND environment='cloud'"
            ).fetchall()
            for row in rows:
                task = dict(row)
                if (task["attempts"] or 0) < 3:
                    connection.execute(
                        "UPDATE hub_tasks SET status='queued',progress_note=%s WHERE id=%s AND status='running'",
                        ("Yeniden kuyruğa alındı (sunucu yeniden başladı)", task["id"]),
                    )
                    continue
                error = "Sunucu yeniden başladı; 3 denemede tamamlanamadı"
                started = datetime.fromisoformat(task["started_at"]) if task["started_at"] else now
                if started.tzinfo is None:
                    started = started.replace(tzinfo=timezone.utc)
                duration = int((now - started).total_seconds() * 1000)
                connection.execute(
                    "UPDATE hub_tasks SET status='failed',result=NULL,error=%s,finished_at=%s,duration_ms=%s,active_key=NULL "
                    "WHERE id=%s AND status='running'",
                    (error, self._dt(now), duration, task["id"]),
                )
                agent = connection.execute("SELECT state,stats FROM hub_agents WHERE slug=%s", (task["agent_slug"],)).fetchone()
                if agent is not None:
                    stats = json.loads(agent["stats"] or "{}")
                    total = stats.get("tasks_total", 0) + 1
                    stats.update(tasks_total=total, failed=stats.get("failed", 0) + 1,
                                 avg_ms=int((stats.get("avg_ms", 0) * (total - 1) + duration) / total),
                                 last_run_at=self._dt(now), last_error=error[:300])
                    state = "stopped" if agent["state"] == "stopped" else "error"
                    connection.execute("UPDATE hub_agents SET state=%s,stats=%s WHERE slug=%s",
                                       (state, json.dumps(stats, ensure_ascii=False), task["agent_slug"]))
                failures.append(task)
            connection.execute("UPDATE hub_agents SET state='idle' WHERE state='running'")
        return failures

    def expire_approvals(self, now: datetime) -> int:
        with self.runtime.immediate_transaction() as connection:
            rows = connection.execute(
                "SELECT id,task_id FROM hub_approvals WHERE status='pending' AND expires_at<=%s", (self._dt(now),)
            ).fetchall()
            for row in rows:
                connection.execute("UPDATE hub_approvals SET status='expired' WHERE id=%s AND status='pending'", (row["id"],))
                connection.execute(
                    "UPDATE hub_tasks SET status='cancelled',error=%s,finished_at=%s,active_key=NULL WHERE id=%s",
                    ("Onay süresi doldu", self._dt(now), row["task_id"]),
                )
        return len(rows)

    def decide_approval(self, approval_id: str, decision: str, actor: str, note: str,
                        now: datetime) -> tuple[str, dict | None]:
        with self.runtime.immediate_transaction() as connection:
            row = connection.execute("SELECT * FROM hub_approvals WHERE id=%s", (approval_id,)).fetchone()
            if row is None:
                return "missing", None
            expires_at = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")) if row["expires_at"] else None
            if expires_at is not None and expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if row["status"] != "pending" or expires_at is None or expires_at <= now.astimezone(timezone.utc):
                return "conflict", None
            connection.execute(
                "UPDATE hub_approvals SET status=%s,decided_by=%s,decided_at=%s,note=%s WHERE id=%s",
                (decision, actor, self._dt(now), note, approval_id),
            )
            if decision == "approved":
                connection.execute("UPDATE hub_tasks SET status='queued',approved=1 WHERE id=%s AND status='awaiting_approval'",
                                   (row["task_id"],))
            else:
                connection.execute(
                    "UPDATE hub_tasks SET status='rejected',error=%s,finished_at=%s,active_key=NULL WHERE id=%s",
                    (note or "Kullanıcı reddetti", self._dt(now), row["task_id"]),
                )
            updated = connection.execute("SELECT * FROM hub_approvals WHERE id=%s", (approval_id,)).fetchone()
        return "decided", self._json_row(updated, ("payload",))

    def count_failed_since(self, since: datetime) -> int:
        with self.runtime.connect() as connection:
            return int(connection.execute(
                "SELECT count(*) AS count FROM hub_tasks WHERE status='failed' AND finished_at>=%s", (self._dt(since),)
            ).fetchone()["count"])

    def health_counts(self) -> dict:
        with self.runtime.connect() as connection:
            ag = connection.execute("SELECT enabled,state FROM hub_agents").fetchall()
            queue_depth = connection.execute("SELECT count(*) AS count FROM hub_tasks WHERE status='queued'").fetchone()["count"]
            running = connection.execute("SELECT count(*) AS count FROM hub_tasks WHERE status='running'").fetchone()["count"]
            pending = connection.execute("SELECT count(*) AS count FROM hub_approvals WHERE status='pending'").fetchone()["count"]
        return {"agents": [dict(row) for row in ag], "queue_depth": int(queue_depth), "running": int(running), "pending": int(pending)}

    def environment_counts(self, environment: str, now: datetime) -> tuple[dict, dict | None]:
        with self.runtime.connect() as connection:
            counts = {}
            for status in ("queued", "running", "failed", "succeeded"):
                counts[status] = connection.execute(
                    "SELECT count(*) AS count FROM hub_tasks WHERE environment=%s AND status=%s", (environment, status)
                ).fetchone()["count"]
            row = connection.execute(
                "SELECT error,finished_at FROM hub_tasks WHERE environment=%s AND status='failed' ORDER BY finished_at DESC LIMIT 1",
                (environment,),
            ).fetchone()
        return {key: int(value) for key, value in counts.items()}, dict(row) if row else None

    def list_runs(self, limit: int) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM hub_runs ORDER BY created_at DESC LIMIT %s", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def claim_desktop_task(self, agent_id: str, stopped_slugs: list[str], now: datetime) -> dict | None:
        with self.runtime.immediate_transaction() as connection:
            placeholders = ",".join("%s" for _ in stopped_slugs)
            exclusion = f" AND agent_slug NOT IN ({placeholders})" if stopped_slugs else ""
            row = connection.execute(
                "SELECT id FROM hub_tasks WHERE status='queued' AND environment='desktop'" + exclusion + " ORDER BY created_at ASC LIMIT 1",
                tuple(stopped_slugs),
            ).fetchone()
            if row is None:
                return None
            row = connection.execute(
                "UPDATE hub_tasks SET status='running',started_at=%s,progress=10,progress_note='Ajan çalıştırıyor',desktop_agent_id=%s,attempts=COALESCE(attempts,0)+1 "
                "WHERE id=%s AND status='queued' RETURNING *",
                (self._dt(now), agent_id, row["id"]),
            ).fetchone()
        if row is None:
            return None
        task = self._json_row(row, ("input", "result"))
        if task.get("started_at"):
            task["started_at"] = datetime.fromisoformat(task["started_at"])
        return task

    def update_desktop_progress(self, task_id: str, agent_id: str, progress: int, note: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE hub_tasks SET progress=%s,progress_note=%s WHERE id=%s AND desktop_agent_id=%s AND status='running'",
                (progress, note, task_id, agent_id),
            )
            return cursor.rowcount == 1

    def get_desktop_task(self, task_id: str, agent_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM hub_tasks WHERE id=%s AND desktop_agent_id=%s AND status='running'", (task_id, agent_id)).fetchone()
        if not row:
            return None
        task = self._json_row(row, ("input", "result"))
        if task.get("started_at"):
            try:
                task["started_at"] = datetime.fromisoformat(task["started_at"])
            except ValueError:
                pass
        return task

    def update_hub_agent(self, slug: str, values: dict) -> bool:
        allowed = {"enabled", "state", "instructions", "permissions", "stats", "schedule", "schedule.every_minutes", "schedule.ops", "schedule.enabled", "schedule.next_run_at"}
        changes = {key: value for key, value in values.items() if key in allowed}
        if not changes:
            return True
        with self.runtime.immediate_transaction() as connection:
            row = connection.execute("SELECT schedule,permissions,stats FROM hub_agents WHERE slug=%s", (slug,)).fetchone()
            if row is None:
                return False
            schedule = json.loads(row["schedule"] or "{}")
            permissions = json.loads(row["permissions"] or "{}")
            stats = json.loads(row["stats"] or "{}")
            for key, value in changes.items():
                if key == "schedule.every_minutes":
                    schedule["every_minutes"] = value
                elif key == "schedule.ops":
                    schedule["ops"] = value
                elif key == "schedule.enabled":
                    schedule["enabled"] = value
                elif key == "schedule.next_run_at":
                    schedule["next_run_at"] = self._dt(value)
                elif key == "permissions":
                    permissions.update(value)
                elif key == "stats":
                    stats.update(value)
                elif key == "schedule":
                    schedule.update(value)
            assignments = []
            parameters = []
            for key, value in changes.items():
                if key.startswith("schedule."):
                    continue
                if key == "enabled":
                    assignments.append("enabled=%s")
                    parameters.append(int(value))
                elif key == "state":
                    assignments.append("state=%s")
                    parameters.append(value)
                elif key == "instructions":
                    assignments.append("instructions=%s")
                    parameters.append(value)
                elif key == "permissions":
                    assignments.append("permissions=%s")
                    parameters.append(json.dumps(permissions, ensure_ascii=False))
                elif key == "stats":
                    assignments.append("stats=%s")
                    parameters.append(json.dumps(stats, ensure_ascii=False))
            if any(key.startswith("schedule.") or key == "schedule" for key in changes):
                assignments.append("schedule=%s")
                parameters.append(json.dumps(schedule, ensure_ascii=False))
            if not assignments:
                return True
            parameters.append(slug)
            cursor = connection.execute("UPDATE hub_agents SET " + ",".join(assignments) + " WHERE slug=%s", parameters)
            return cursor.rowcount == 1

    def restart_agent_tasks(self, slug: str) -> int:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE hub_tasks SET status='queued',progress=0,progress_note='Ajan yeniden başlatıldı',started_at=NULL "
                "WHERE agent_slug=%s AND status='running' AND environment='cloud'",
                (slug,),
            )
            return cursor.rowcount

    def claim_due_schedules(self, now: datetime) -> list[dict]:
        claimed = []
        with self.runtime.immediate_transaction() as connection:
            rows = connection.execute(
                "SELECT slug,schedule FROM hub_agents WHERE enabled=1 AND (state IS NULL OR state<>'stopped')"
            ).fetchall()
            for row in rows:
                schedule = json.loads(row["schedule"] or "{}")
                if not schedule.get("enabled"):
                    continue
                next_run = schedule.get("next_run_at")
                if next_run:
                    due_at = datetime.fromisoformat(next_run.replace("Z", "+00:00"))
                    if due_at.tzinfo is None:
                        due_at = due_at.replace(tzinfo=timezone.utc)
                    if due_at > now:
                        continue
                claimed.append({"slug": row["slug"], "schedule": dict(schedule)})
                schedule["next_run_at"] = self._dt(now + timedelta(minutes=schedule.get("every_minutes", 60)))
                connection.execute("UPDATE hub_agents SET schedule=%s WHERE slug=%s",
                                   (json.dumps(schedule, ensure_ascii=False), row["slug"]))
        return claimed

    def set_agent_running(self, slug: str) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("UPDATE hub_agents SET state='running' WHERE slug=%s AND state<>'stopped'", (slug,))

    def finish_task(self, task: dict, final: str, result: dict | None, error: str,
                    method: str, now: datetime, duration: int) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "UPDATE hub_tasks SET status=%s,result=%s,error=%s,finished_at=%s,duration_ms=%s,progress=%s,method=%s,active_key=NULL WHERE id=%s",
                (final, json.dumps(result, ensure_ascii=False) if result is not None else None, error[:600],
                 self._dt(now), duration, 100 if final == "succeeded" else task.get("progress", 0),
                 method or task.get("method", ""), task["id"]),
            )
            agent = connection.execute("SELECT state,stats FROM hub_agents WHERE slug=%s", (task["agent_slug"],)).fetchone()
            if agent is None:
                return
            stats = json.loads(agent["stats"] or "{}")
            total = stats.get("tasks_total", 0) + 1
            stats.update(tasks_total=total, succeeded=stats.get("succeeded", 0) + (final == "succeeded"),
                         failed=stats.get("failed", 0) + (final == "failed"),
                         avg_ms=int((stats.get("avg_ms", 0) * (total - 1) + duration) / total),
                         last_run_at=self._dt(now), last_error=error[:300] if error else stats.get("last_error", ""))
            state = "stopped" if agent["state"] == "stopped" else "error" if final == "failed" else "idle"
            connection.execute("UPDATE hub_agents SET state=%s,stats=%s WHERE slug=%s",
                               (state, json.dumps(stats, ensure_ascii=False), task["agent_slug"]))

    def update_task(self, task_id: str, values: dict) -> dict | None:
        allowed = {"status", "progress", "progress_note", "result", "error", "finished_at", "started_at", "duration_ms", "approved", "active_key", "environment", "method"}
        changes = {key: value for key, value in values.items() if key in allowed}
        if not changes:
            return self.get_task(task_id)
        assignments = []
        parameters = []
        for key, value in changes.items():
            assignments.append(f"{key}=%s")
            parameters.append(self._dt(value) if key in {"started_at", "finished_at"} else (json.dumps(value, ensure_ascii=False) if key == "result" else value))
        parameters.append(task_id)
        with self.runtime.immediate_transaction() as connection:
            connection.execute("UPDATE hub_tasks SET " + ",".join(assignments) + " WHERE id=%s", parameters)
            row = connection.execute("SELECT * FROM hub_tasks WHERE id=%s", (task_id,)).fetchone()
        return self._json_row(row, ("input", "result")) if row else None

    def cancel_active_tasks(self, slug: str, now: datetime) -> int:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE hub_tasks SET status='cancelled',error='Bağlantı kesildi',finished_at=%s WHERE agent_slug=%s AND status IN ('queued','awaiting_approval')",
                (self._dt(now), slug),
            )
            connection.execute("UPDATE hub_tasks SET active_key=NULL WHERE agent_slug=%s AND status='cancelled'", (slug,))
            return cursor.rowcount

    def insert_events(self, events: list[dict]) -> None:
        with self.runtime.immediate_transaction() as connection:
            with connection.cursor() as cur:
                cur.executemany(
                    "INSERT INTO hub_events(id,platform_slug,topic,verified,payload_preview,task_ids,received_at,message,processed,body_hash) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    [(e["id"], e["platform_slug"], e["topic"], int(e.get("verified", False)), e.get("payload_preview", ""), json.dumps(e.get("task_ids", [])),
                      self._dt(e.get("received_at") or datetime.now(timezone.utc)), json.dumps(e.get("message", {}), ensure_ascii=False),
                      int(e.get("processed", False)), e.get("body_hash", ""))
                     for e in events],
                )

    def set_event_task_ids(self, event_ids: list[str], task_ids: list[str]) -> int:
        if not event_ids:
            return 0
        placeholders = ",".join("%s" for _ in event_ids)
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                f"UPDATE hub_events SET task_ids=%s WHERE id IN ({placeholders})",
                (json.dumps(task_ids, ensure_ascii=False), *event_ids),
            )
            return cursor.rowcount

    def list_events(self, slug: str | None, limit: int) -> list[dict]:
        with self.runtime.connect() as connection:
            if slug:
                rows = connection.execute("SELECT * FROM hub_events WHERE platform_slug=%s ORDER BY received_at DESC LIMIT %s", (slug, limit)).fetchall()
            else:
                rows = connection.execute("SELECT * FROM hub_events ORDER BY received_at DESC LIMIT %s", (limit,)).fetchall()
        result = []
        for row in rows:
            doc = dict(row)
            doc["task_ids"] = json.loads(doc["task_ids"] or "[]")
            doc["message"] = json.loads(doc["message"] or "{}")
            doc["verified"] = bool(doc["verified"])
            doc["processed"] = bool(doc["processed"])
            result.append(doc)
        return result

    def append_activity(self, table: str, entry: dict) -> None:
        if table not in {"hub_activity", "hub_errors"}:
            raise ValueError("unsupported Hub log table")
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                f"INSERT INTO {table}(id,agent_slug,platform_slug,task_id,level,event,message,at,sensitive) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (entry["id"], entry["agent_slug"], entry["platform_slug"], entry["task_id"], entry["level"], entry["event"], entry["message"], self._dt(entry["at"]), int(entry["sensitive"])),
            )

    def cancel_task(self, task_id: str, error: str, now: datetime) -> dict | None:
        with self.runtime.immediate_transaction() as connection:
            row = connection.execute("SELECT * FROM hub_tasks WHERE id=%s AND status IN ('queued','awaiting_approval')", (task_id,)).fetchone()
            if row is None:
                return None
            connection.execute("UPDATE hub_tasks SET status='cancelled',error=%s,finished_at=%s,active_key=NULL WHERE id=%s",
                               (error, self._dt(now), task_id))
            return self._json_row(row, ("input", "result"))

    def reject_task_approvals(self, task_id: str, note: str, now: datetime) -> int:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE hub_approvals SET status='rejected',note=%s,decided_at=%s WHERE task_id=%s AND status='pending'",
                                        (note, self._dt(now), task_id))
            return cursor.rowcount

    def list_approvals(self, status: str, limit: int) -> list[dict]:
        with self.runtime.connect() as connection:
            if status == "all":
                rows = connection.execute("SELECT * FROM hub_approvals ORDER BY created_at DESC LIMIT %s", (limit,)).fetchall()
            else:
                rows = connection.execute("SELECT * FROM hub_approvals WHERE status=%s ORDER BY created_at DESC LIMIT %s", (status, limit)).fetchall()
        result = []
        for row in rows:
            doc = dict(row)
            doc["payload"] = json.loads(doc["payload"] or "{}")
            result.append(doc)
        return result

    def list_activity(self, agent: str | None, level: str | None, limit: int) -> list[dict]:
        clauses, values = [], []
        if agent:
            clauses.extend(("(agent_slug=%s OR platform_slug=%s)", "(agent_slug=%s OR platform_slug=%s)"))
            values.extend((agent, agent, agent, agent))
        if level:
            clauses.append("level=%s")
            values.append(level)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM hub_activity" + where + " ORDER BY at DESC LIMIT %s", (*values, limit)).fetchall()
        return [dict(row) for row in rows]

    def list_errors(self, agent: str | None, limit: int) -> list[dict]:
        with self.runtime.connect() as connection:
            if agent:
                rows = connection.execute("SELECT * FROM hub_errors WHERE agent_slug=%s OR platform_slug=%s ORDER BY at DESC LIMIT %s", (agent, agent, limit)).fetchall()
            else:
                rows = connection.execute("SELECT * FROM hub_errors ORDER BY at DESC LIMIT %s", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def list_handoffs(self, limit: int) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM hub_messages ORDER BY at DESC LIMIT %s", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def list_agent_memory(self, slug: str, limit: int) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM hub_agent_memory WHERE agent_slug=%s ORDER BY created_at DESC LIMIT %s", (slug, limit)).fetchall()
        return [dict(row) for row in rows]

    def clear_agent_memory(self, slug: str) -> int:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM hub_agent_memory WHERE agent_slug=%s", (slug,))
            return cursor.rowcount

    def append_message(self, entry: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO hub_messages(id,from_agent,to_agent,kind,task_id,child_task_id,summary,at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                               (entry["id"], entry["from_agent"], entry["to_agent"], entry["kind"], entry["task_id"], entry["child_task_id"], entry["summary"], self._dt(entry["at"])))

    def append_agent_memory(self, entry: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO hub_agent_memory(id,agent_slug,kind,content,task_id,created_at) VALUES(%s,%s,%s,%s,%s,%s)",
                               (entry["id"], entry["agent_slug"], entry["kind"], entry["content"], entry["task_id"], self._dt(entry["created_at"])))

    def recent_agent_memory(self, slug: str, limit: int) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT content FROM hub_agent_memory WHERE agent_slug=%s ORDER BY created_at DESC LIMIT %s", (slug, limit)).fetchall()
        return [dict(row) for row in rows]

    def list_unprocessed_events(self, slug: str, limit: int = 50) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM hub_events WHERE platform_slug=%s AND topic='message' AND processed=0 ORDER BY received_at ASC LIMIT %s", (slug, limit)).fetchall()
        result = []
        for row in rows:
            doc = dict(row)
            doc["message"] = json.loads(doc["message"] or "{}")
            doc["processed"] = bool(doc["processed"])
            result.append(doc)
        return result

    def mark_event_processed(self, event_id: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE hub_events SET processed=1 WHERE id=%s", (event_id,))
            return cursor.rowcount == 1

    def append_hub_run(self, run: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO hub_runs(id,message,planner,plan,task_ids,created_by,status,summary,created_at,finished_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                               (run["id"], run["message"], run["planner"], json.dumps(run["plan"], ensure_ascii=False), json.dumps(run["task_ids"], ensure_ascii=False), run["created_by"], run["status"], run["summary"], self._dt(run["created_at"]), self._dt(run.get("finished_at"))))

    def update_hub_run(self, run_id: str, status: str, summary: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE hub_runs SET status=%s,summary=%s,finished_at=%s WHERE id=%s", (status, summary, self._dt(datetime.now(timezone.utc)), run_id))
            return cursor.rowcount == 1

    def reserve_webhook_keys(self, keys: list[str], now: datetime, expires_at: datetime) -> bool:
        with self.runtime.immediate_transaction() as connection:
            try:
                with connection.transaction():
                    with connection.cursor() as cur:
                        cur.executemany("INSERT INTO hub_webhook_seen(key,seen_at,expires_at) VALUES(%s,%s,%s)", [(key, self._dt(now), self._dt(expires_at)) for key in keys])
                return True
            except Exception:
                return False

    def wait_for_tasks(self, task_ids: list[str], seconds: int) -> list[dict]:
        if not task_ids:
            return []
        placeholders = ",".join("%s" for _ in task_ids)
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM hub_tasks WHERE id IN (" + placeholders + ")", tuple(task_ids)).fetchall()
        return [self._json_row(row, ("input", "result")) for row in rows]

    def wait_for_children(self, task_ids: list[str]) -> list[dict]:
        if not task_ids:
            return []
        placeholders = ",".join("%s" for _ in task_ids)
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM hub_tasks WHERE parent_id IN (" + placeholders + ")", tuple(task_ids)).fetchall()
        return [self._json_row(row, ("input", "result")) for row in rows]

    def set_connection_status_note(self, slug: str, note: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE hub_connections SET status_note=%s WHERE platform_slug=%s", (note, slug))
            return cursor.rowcount == 1

    def _task_value(self, task: dict, key: str):
        value = task.get(key)
        if key in {"created_at", "started_at", "finished_at"}:
            return self._dt(value) if value is not None else None
        if key in {"input", "result"}:
            return json.dumps(value, ensure_ascii=False) if value is not None else None
        if key in {"requires_approval", "approved", "attempts", "progress"}:
            return value if value is not None else 0
        return value

    @staticmethod
    def _json_row(row, fields: tuple[str, ...]) -> dict:
        doc = dict(row)
        for field in fields:
            if field in doc:
                try:
                    doc[field] = json.loads(doc[field]) if doc[field] is not None else None
                except (TypeError, json.JSONDecodeError):
                    pass
        return doc
