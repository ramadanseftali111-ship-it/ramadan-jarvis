"""Common database runtime contract for SQLite/PostgreSQL backends.

Phase 5.22: interface only. SQLite remains default and active.
PostgreSQL runtime exists but repository/app wiring is not enabled.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class DatabaseRuntime(Protocol):
    """Minimal runtime contract shared by backend runtimes.

    Notes:
    - `transaction()` is the common name for a write-safe transactional context.
      SQLiteRuntime keeps `immediate_transaction()` for backward compatibility.
    - `connect()` returns a backend-native connection object.
    - Repositories are still SQLite-specific until migrated; this contract only
      standardizes lifecycle/health/transaction entry points.
    """

    def connect(self) -> AbstractContextManager[Any]: ...

    def transaction(self) -> AbstractContextManager[Any]: ...

    def health_check(self) -> dict[str, Any]: ...

    def close(self) -> None: ...
