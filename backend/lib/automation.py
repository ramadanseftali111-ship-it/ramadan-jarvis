"""Recurring automations: compute the next run and turn due automations into real tasks.

Triggered by the platform cron (POST /api/cron/automations, every 15 min) and lazily on reads
(/system/status is polled while the app is open), so a due plan never waits long while JARVIS is in use.
Each run is claimed atomically (compare-and-set on next_run_at), so concurrent triggers never double-create.
"""

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from lib.audit import record
from lib.auth_store import get_auth_repository
from lib.data_sqlite import AutomationSQLiteRepository
from lib.tasks_sqlite import TasksSQLiteRepository
from models.core import Task, utcnow
from models.settings import Automation, AutomationRun

logger = logging.getLogger(__name__)


def next_run(a: Automation, after: datetime) -> datetime | None:
    tz = ZoneInfo(a.timezone)
    hour, minute = (int(x) for x in a.time.split(":"))
    if a.schedule_type == "once":
        y, m, d = (int(x) for x in (a.run_date or "").split("-"))
        cand = datetime(y, m, d, hour, minute, tzinfo=tz)
        return cand.astimezone(timezone.utc) if cand > after else None
    local = after.astimezone(tz)
    for offset in range(0, 400):
        day = (local + timedelta(days=offset)).date()
        cand = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
        if cand <= after:
            continue
        if a.schedule_type == "daily" \
                or (a.schedule_type == "weekly" and day.weekday() in a.weekdays) \
                or (a.schedule_type == "monthly" and day.day == a.day_of_month):
            return cand.astimezone(timezone.utc)
    return None


async def create_task_for(a: Automation, trigger: str) -> AutomationRun:
    try:
        task = Task(title=a.task_title, description=a.task_description, priority=a.task_priority)
        TasksSQLiteRepository(get_auth_repository().runtime).create({**task.model_dump(mode="json"), "user_id": None})
        await record(actor="otomasyon", event="task.created", entity_type="task", entity_id=task.id,
                     summary=f"Görev oluşturuldu (otomasyon: {a.title}): {task.title}",
                     details={"automation_id": a.id, "priority": task.priority})
        run = AutomationRun(automation_id=a.id, automation_title=a.title, trigger=trigger, status="created",
                            task_id=task.id, task_title=task.title)
    except Exception as exc:  # recorded as a failed run instead of disappearing
        logger.exception("automation %s failed", a.id)
        run = AutomationRun(automation_id=a.id, automation_title=a.title, trigger=trigger, status="failed",
                            task_title=a.task_title, error=str(exc)[:300])
    AutomationSQLiteRepository(get_auth_repository().runtime).append_run(run.model_dump(mode="json"))
    await record(actor="otomasyon", event="automation.run", entity_type="automation", entity_id=a.id,
                 summary=f"Otomasyon çalıştı: {a.title} → {'görev eklendi' if run.status == 'created' else 'hata'}",
                 details={"trigger": trigger, "task_id": run.task_id})
    return run


async def run_due() -> int:
    now = utcnow()
    due = AutomationSQLiteRepository(get_auth_repository().runtime).list_due(now)
    created = 0
    for doc in due:
        a = Automation(**doc)
        nxt = next_run(a, now)
        claimed = AutomationSQLiteRepository(get_auth_repository().runtime).claim(
            a.id, doc["next_run_at"], nxt.isoformat(timespec="seconds") if nxt else None, now)
        if claimed:
            await create_task_for(a, "schedule")
            created += 1
    return created


async def run_due_safely() -> None:
    try:
        await run_due()
    except Exception:
        logger.exception("run_due failed")
