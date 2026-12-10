"""Persistent Phase-1 models: tasks, agents, safe actions, audit events, plugins, system status.

Every model here has a hand-written TS mirror in frontend/src/lib/ops.ts — change both together.
"""

import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class Doc(BaseModel):
    """Base for models read back from Mongo: motor returns naive UTC datetimes, normalise them to aware."""

    @field_validator("*", mode="after")
    @classmethod
    def _aware_utc(cls, value: Any) -> Any:
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


# ---------- Tasks ----------
TaskStatus = Literal["todo", "in_progress", "done", "cancelled"]
TaskPriority = Literal["low", "medium", "high"]
PRIORITY_TR = {"low": "düşük", "medium": "orta", "high": "yüksek"}


DUE_DATE = r"^\d{4}-\d{2}-\d{2}$"  # calendar date (YYYY-MM-DD); "today"/"overdue" anchor on server date (lib/dates.py)


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    priority: TaskPriority = "medium"
    due_date: str | None = Field(default=None, pattern=DUE_DATE)


class TaskUpdate(BaseModel):
    """Partial edit; send only the fields to change. `clear_due_date` removes the due date."""
    title: str | None = Field(default=None, min_length=1, max_length=200)
    priority: TaskPriority | None = None
    due_date: str | None = Field(default=None, pattern=DUE_DATE)
    clear_due_date: bool = False


class TaskStatusUpdate(BaseModel):
    status: TaskStatus


class Task(Doc):
    id: str = Field(default_factory=new_id)
    title: str
    description: str = ""
    priority: TaskPriority = "medium"
    due_date: str | None = None
    status: TaskStatus = "todo"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# ---------- Windows agents (registry + heartbeat only; no remote control in Phase 1) ----------
AgentStatus = Literal["online", "offline", "never_seen"]


class AgentRegister(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    hostname: str = Field(min_length=1, max_length=255)
    os_version: str = Field(default="", max_length=120)
    agent_version: str = Field(default="0.1.0", max_length=40)


class AgentHeartbeat(BaseModel):
    agent_version: str | None = Field(default=None, max_length=40)


class Agent(Doc):
    id: str = Field(default_factory=new_id)
    name: str
    hostname: str
    os_version: str = ""
    agent_version: str = "0.1.0"
    registered_at: datetime = Field(default_factory=utcnow)
    last_heartbeat_at: datetime | None = None
    heartbeat_count: int = 0
    control_enabled: bool = False  # Phase 1: computer control is disabled for every agent
    revoked: bool = False  # revoked agents can no longer heartbeat; credentials are wiped
    revoked_at: datetime | None = None


class AgentView(Agent):
    status: AgentStatus
    seconds_since_heartbeat: int | None = None


class AgentRegistration(BaseModel):
    agent: AgentView
    agent_token: str  # returned exactly once to the registering agent; only its hash is stored


# ---------- Safe actions + user approval ----------
ActionKind = Literal["fs.read", "fs.write", "fs.delete", "process.start", "process.stop", "browser.navigate"]
RiskLevel = Literal["low", "medium", "high", "critical"]
ActionStatus = Literal["pending_approval", "approved", "rejected", "expired"]


class ActionCreate(BaseModel):
    agent_id: str = Field(min_length=1)
    kind: ActionKind
    target: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=500)
    requested_by: str = Field(default="dashboard", min_length=1, max_length=100)


class ActionDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    approver: str = Field(default="", max_length=100)  # ignored: the signed-in admin is recorded instead
    confirm_target: str = Field(default="", max_length=500)
    note: str = Field(default="", max_length=500)


class SafeAction(Doc):
    id: str = Field(default_factory=new_id)
    agent_id: str
    agent_name: str
    kind: ActionKind
    risk: RiskLevel
    target: str
    reason: str
    requested_by: str
    status: ActionStatus = "pending_approval"
    requires_target_confirmation: bool
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    decided_at: datetime | None = None
    decided_by: str | None = None
    decision_note: str = ""
    execution_status: Literal["not_executed"] = "not_executed"  # Phase 1: nothing is dispatched to an agent


# ---------- Audit ----------
class AuditEvent(Doc):
    id: str = Field(default_factory=new_id)
    timestamp: datetime = Field(default_factory=utcnow)
    actor: str
    event: str
    entity_type: str
    entity_id: str
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


# ---------- Plugin registry ----------
SLUG_PATTERN = r"^[a-z0-9][a-z0-9_.-]{1,63}$"


class CapabilityIn(BaseModel):
    key: str = Field(pattern=SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=300)
    risk: RiskLevel = "low"
    requires_approval: bool = True


class Capability(CapabilityIn):
    pass


class PluginCreate(BaseModel):
    slug: str = Field(pattern=SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=100)
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    description: str = Field(default="", max_length=500)
    category: str = Field(default="general", min_length=1, max_length=40)
    capabilities: list[CapabilityIn] = Field(default_factory=list)


class PluginEnabledUpdate(BaseModel):
    enabled: bool


class Plugin(Doc):
    id: str = Field(default_factory=new_id)
    slug: str
    name: str
    version: str
    description: str = ""
    category: str = "general"
    capabilities: list[Capability] = Field(default_factory=list)
    enabled: bool = False
    connection_status: Literal["not_connected"] = "not_connected"  # no live third-party connection in Phase 1
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class CapabilityListing(Capability):
    plugin_id: str
    plugin_slug: str
    plugin_name: str
    plugin_enabled: bool


# ---------- System status (computed from the database on every request) ----------
class ExternalService(BaseModel):
    key: str
    name: str
    state: Literal["not_connected", "connected"]
    note: str


class SystemStatus(Doc):
    server_time: datetime
    today: str
    database: Literal["connected", "error"]
    tasks_total: int
    tasks_open: int
    tasks_done: int
    agents_total: int
    agents_online: int
    actions_pending: int
    plugins_total: int
    plugins_enabled: int
    capabilities_total: int
    audit_total: int
    computer_control_enabled: bool
    external_services: list[ExternalService]
