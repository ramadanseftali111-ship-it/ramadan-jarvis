"""Single source of truth for what each role may use.

Route-level checks (require_admin / require_user) stay authoritative; this
matrix powers UI gating and the admin overview so the two never drift apart.
"""

from __future__ import annotations

ROLE_FEATURES: dict[str, frozenset[str]] = {
    "admin": frozenset({
        "tasks", "memory", "chat", "assistant", "settings", "users", "security", "plugins", "agents",
        "hub", "backups", "machine", "system", "audit", "ai_providers", "automations", "apks", "voice",
        "capabilities", "permissions",
    }),
    "operator": frozenset({
        "tasks", "memory", "chat", "assistant", "settings", "plugins", "agents", "hub", "machine",
        "system", "automations", "apks", "voice", "capabilities",
    }),
}


def features_for(role: str) -> frozenset[str]:
    return ROLE_FEATURES.get(role, frozenset())


def can(role: str, feature: str) -> bool:
    return feature in features_for(role)
