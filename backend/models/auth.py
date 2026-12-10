"""Auth models. Mirrored by hand in frontend/src/lib/auth.ts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["admin", "operator"]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class UserPublic(BaseModel):
    id: str
    username: str
    display_name: str
    role: Role
    disabled: bool = False
    created_at: datetime
    must_change_password: bool = False  # set at login when the stored password is below the policy minimum


class SessionInfo(BaseModel):
    user: UserPublic
    expires_at: datetime
    idle_timeout_minutes: int


class UserCreate(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9_.-]{3,32}$")
    display_name: str = Field(default="", max_length=80)
    password: str = Field(min_length=12, max_length=256)
    role: Role = "operator"


class UserDisabledUpdate(BaseModel):
    disabled: bool


class SetupStatus(BaseModel):
    needs_setup: bool
    mode: Literal["cloud", "desktop"]


class SetupRequest(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9_.-]{3,32}$")
    display_name: str = Field(default="", max_length=80)
    password: str = Field(min_length=12, max_length=256)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class EnrollmentCreate(BaseModel):
    label: str = Field(default="", max_length=80)


class EnrollmentCode(BaseModel):
    id: str
    label: str
    code: str  # shown exactly once; only its sha256 is stored
    expires_at: datetime


class AgentTokenRotated(BaseModel):
    agent_id: str
    agent_token: str  # shown exactly once
