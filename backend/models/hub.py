"""Uygulama Merkezi + Uzman Ajanlar (App Hub) models.

Every model here has a hand-written TS mirror in frontend/src/lib/hub.ts — change both together.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from models.core import Doc, new_id, utcnow

Method = Literal["api", "oauth", "rest", "webhook", "url", "browser", "desktop", "internal"]
ConnStatus = Literal["test_mode", "connected", "error", "needs_user", "configured"]
OpKind = Literal["read", "draft", "write"]
Risk = Literal["low", "medium", "high", "critical"]
AgentState = Literal["idle", "running", "stopped", "error", "disabled"]
TaskStatus = Literal["queued", "running", "awaiting_approval", "succeeded", "failed", "cancelled", "rejected"]
DataMode = Literal["live", "test", "internal", "none"]
LiveSupport = Literal["real", "partial", "none", "internal"]


# ---------- catalog (static, from lib/hub/catalog.py) ----------
class CredField(BaseModel):
    key: str
    label: str
    secret: bool = False
    required: bool = True
    placeholder: str = ""


class OpDef(BaseModel):
    key: str
    name: str
    kind: OpKind
    risk: Risk = "low"
    approval: bool = False
    live: bool = False  # a real API/browser implementation exists for this op
    schedulable: bool = False
    admin_only: bool = False  # computed: writes + PII/file/panel ops are admin-only (least privilege)
    desc: str = ""


class MethodState(BaseModel):
    method: Method
    available: bool
    note: str = ""


class PlatformCard(BaseModel):
    slug: str
    name: str
    category: str
    icon: str
    color: str
    methods: list[Method]
    auth: str
    live_support: LiveSupport
    live_note: str
    platform_limits: str
    docs_url: str = ""
    agent_slug: str | None = None
    agent_state: AgentState | None = None
    agent_enabled: bool = False
    status: ConnStatus
    status_note: str = ""
    last_tested_at: datetime | None = None


class PlatformDetail(PlatformCard):
    fields: list[CredField]
    config: dict[str, str] = Field(default_factory=dict)  # non-secret values as saved
    secret_masks: dict[str, str] = Field(default_factory=dict)  # field → mask (plaintext never returned)
    granted_scopes: list[str] = Field(default_factory=list)
    oauth_ready: bool = False
    oauth_connected: bool = False
    webhook_url: str = ""
    browser_allowed: bool = False
    method_states: list[MethodState] = Field(default_factory=list)
    ops: list[OpDef] = Field(default_factory=list)


class ConnectionUpdate(BaseModel):
    values: dict[str, str] = Field(default_factory=dict)  # field key → value; empty string keeps a stored secret
    clear: list[str] = Field(default_factory=list, max_length=20)
    browser_allowed: bool | None = None


class ConnectionTestResult(BaseModel):
    ok: bool
    status: ConnStatus
    message: str
    method: str = ""
    granted_scopes: list[str] = Field(default_factory=list)


class OAuthStart(BaseModel):
    authorize_url: str


# ---------- agents ----------
class AgentSchedule(BaseModel):
    enabled: bool = False
    every_minutes: int = Field(default=60, ge=15, le=1440)
    ops: list[str] = Field(default_factory=list, max_length=10)
    next_run_at: datetime | None = None


class AgentStats(BaseModel):
    tasks_total: int = 0
    succeeded: int = 0
    failed: int = 0
    avg_ms: int = 0
    last_run_at: datetime | None = None
    last_error: str = ""


class AgentView(Doc):
    slug: str
    name: str
    platform_slug: str
    category: str
    expertise: str
    instructions: str
    enabled: bool
    state: AgentState
    permissions: dict[str, bool]
    schedule: AgentSchedule
    stats: AgentStats
    handoff_to: list[str]
    ops: list[OpDef]
    data_mode: DataMode
    queued: int = 0
    pending_approvals: int = 0


class AgentUpdate(BaseModel):
    enabled: bool | None = None
    instructions: str | None = Field(default=None, max_length=3000)
    permissions: dict[str, bool] | None = None
    schedule_enabled: bool | None = None
    every_minutes: int | None = Field(default=None, ge=15, le=1440)
    schedule_ops: list[str] | None = Field(default=None, max_length=10)


class AgentControl(BaseModel):
    action: Literal["stop", "start", "restart"]


class AgentMemoryEntry(Doc):
    id: str = Field(default_factory=new_id)
    agent_slug: str
    kind: Literal["result", "note", "handoff"] = "result"
    content: str
    task_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


# ---------- tasks ----------
class HubTaskCreate(BaseModel):
    agent_slug: str = Field(min_length=1, max_length=40)
    op: str = Field(min_length=1, max_length=60)
    input: dict[str, Any] = Field(default_factory=dict)


class HubTask(Doc):
    id: str = Field(default_factory=new_id)
    agent_slug: str
    op: str
    op_name: str = ""
    input: dict[str, Any] = Field(default_factory=dict)
    status: TaskStatus = "queued"
    progress: int = 0
    progress_note: str = ""
    method: str = ""
    environment: Literal["cloud", "desktop"] = "cloud"
    data_mode: DataMode = "none"
    result: dict[str, Any] | None = None
    error: str = ""
    requires_approval: bool = False
    approved: bool = False
    approval_id: str | None = None
    parent_id: str | None = None
    run_id: str | None = None
    origin: Literal["user", "jarvis", "schedule", "webhook", "handoff"] = "user"
    created_by: str = ""
    attempts: int = 0
    created_at: datetime = Field(default_factory=utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None


class Approval(Doc):
    id: str = Field(default_factory=new_id)
    task_id: str
    agent_slug: str
    op: str
    title: str
    summary: str
    risk: Risk
    payload: dict[str, Any] = Field(default_factory=dict)
    data_mode: DataMode = "test"
    status: Literal["pending", "approved", "rejected", "expired"] = "pending"
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    decided_by: str = ""
    decided_at: datetime | None = None
    note: str = ""


class ApprovalDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=300)


class ActivityEntry(Doc):
    id: str = Field(default_factory=new_id)
    agent_slug: str = ""
    platform_slug: str = ""
    task_id: str | None = None
    level: Literal["info", "warn", "error"] = "info"
    event: str
    message: str
    at: datetime = Field(default_factory=utcnow)


class HandoffEntry(Doc):
    id: str = Field(default_factory=new_id)
    from_agent: str
    to_agent: str
    kind: Literal["handoff", "request", "response"]
    task_id: str | None = None
    child_task_id: str | None = None
    summary: str
    at: datetime = Field(default_factory=utcnow)


class WebhookEvent(Doc):
    id: str = Field(default_factory=new_id)
    platform_slug: str
    topic: str = ""
    verified: bool = False
    payload_preview: str = ""
    task_ids: list[str] = Field(default_factory=list)
    received_at: datetime = Field(default_factory=utcnow)


# ---------- orchestrator (main JARVIS) ----------
class OrchestrateRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    wait_seconds: int = Field(default=25, ge=0, le=40)


class PlanStep(BaseModel):
    agent_slug: str
    op: str
    input: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""


class HubRun(Doc):
    id: str = Field(default_factory=new_id)
    message: str
    planner: Literal["ai", "rules"] = "rules"
    plan: list[PlanStep] = Field(default_factory=list)
    task_ids: list[str] = Field(default_factory=list)
    status: Literal["running", "done", "partial"] = "running"
    summary: str = ""
    created_by: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class OrchestrateReply(BaseModel):
    handled: bool
    reply: str
    run: HubRun | None = None
    tasks: list[HubTask] = Field(default_factory=list)


class HubHealth(BaseModel):
    worker_alive: bool
    worker_heartbeat_at: datetime | None = None
    browser_engine: Literal["ready", "missing"]
    queue_depth: int
    running: int
    awaiting_approval: int
    failed_24h: int
    agents_total: int
    agents_enabled: int
    agents_error: int
    connections_live: int
    connections_test: int
    connections_error: int


# ---------- production security readiness (GET /hub/security-check, admin) ----------
class WebhookSecretState(BaseModel):
    slug: str
    name: str
    webhook_url_created: bool
    secret_set: bool
    state: Literal["ready", "blocked", "not_configured"]  # blocked = URL exists but no secret → every event refused


class HubSecurityCheck(BaseModel):
    netguard_test_allow_env: bool  # HUB_NETGUARD_TEST_ALLOW present in the server environment
    netguard_test_allow_effective: bool  # always False outside pytest (fail-closed)
    browser_engine: Literal["ready", "missing"]
    webhooks: list[WebhookSecretState]
