"""Instance meta model. Mirrored by hand in frontend/src/lib/auth.ts (AppMeta)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AppMeta(BaseModel):
    app: str
    version: str
    api_version: int
    mode: Literal["cloud", "desktop"]
    instance_id: str
    platform: str
    server_time: datetime


class HealthStatus(BaseModel):
    """Cheap readiness probe (no auth, no heavy work)."""

    status: Literal["ok", "degraded"]
    app: str
    version: str
    api_version: int
    database: Literal["ok", "error"]
    server_time: datetime
