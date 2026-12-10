"""Assistant-driven settings management + system diagnostics. TS mirror: frontend/src/lib/assistant.ts."""

from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from models.core import Doc, new_id, utcnow

OpLevel = Literal["personal", "system", "critical"]
CheckStatus = Literal["ok", "failing", "connection_error", "not_configured", "not_implemented", "untestable"]


class AssistantCommand(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class SettingOp(BaseModel):
    key: str
    value: Any = None
    label: str = ""
    level: OpLevel = "personal"


class AppliedChange(BaseModel):
    key: str
    label: str
    value_text: str
    ok: bool
    verified: bool
    error: str = ""


class PendingAction(Doc):
    id: str = Field(default_factory=new_id)
    user_id: str
    summary: str
    level: OpLevel
    ops: list[SettingOp]
    status: Literal["pending", "applied", "cancelled", "expired", "failed"] = "pending"
    source: Literal["command", "diagnostics"] = "command"
    result: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime = Field(default_factory=lambda: utcnow() + timedelta(minutes=15))


class AssistantResult(BaseModel):
    handled: bool
    reply: str = ""
    applied: list[AppliedChange] = Field(default_factory=list)
    pending: PendingAction | None = None
    refused: list[str] = Field(default_factory=list)
    report_id: str | None = None


class CheckResult(BaseModel):
    id: str
    area: str
    name: str
    status: CheckStatus
    detail: str = ""
    cause: str = ""
    fix: str = ""
    section: str = ""  # Settings Center category id
    repaired: bool = False
    repair_note: str = ""


class DiagnosticReport(Doc):
    id: str = Field(default_factory=new_id)
    actor: str
    results: list[CheckResult]
    counts: dict[str, int]
    repairs: int
    pending: list[PendingAction] = Field(default_factory=list)
    summary: str
    duration_ms: int
    created_at: datetime = Field(default_factory=utcnow)
