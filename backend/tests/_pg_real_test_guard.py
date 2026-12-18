import os
from urllib.parse import urlparse


_CONFIRM_ENV = "MERIS_PG_TEST_CONFIRM"
_CONFIRM_VALUE = "I_UNDERSTAND_THIS_IS_ISOLATED_TEST_DB"
_PROD_MARKERS = ("prod", "production", "live", "primary", "master", "main")
_SAFE_MARKERS = ("test", "testing", "isolated", "localhost", "127.0.0.1", "::1", "dev", "ci")


def _fail(msg: str) -> None:
    # Never include DATABASE_URL or credentials.
    raise RuntimeError(f"Real PostgreSQL test blocked: {msg}")


def require_isolated_pg_test_target() -> str:
    """Safety guard for real PostgreSQL tests.

    - Requires explicit confirmation env.
    - Rejects obvious production markers.
    - Rejects targets that cannot be safely identified as isolated/test.
    - Never prints or returns secret DSN values to logs.
    """
    dsn = os.environ.get("DATABASE_URL", "")
    if not dsn:
        _fail("DATABASE_URL is not set")

    confirm = os.environ.get(_CONFIRM_ENV, "")
    if confirm != _CONFIRM_VALUE:
        _fail(f"{_CONFIRM_ENV} is missing or invalid; explicit isolated-test confirmation required")

    lower = dsn.lower()
    for marker in _PROD_MARKERS:
        if marker in lower:
            _fail("target appears unsafe/production-like; isolated test database required")

    # Require at least one isolation marker so unknown/prod-like targets fail closed.
    if not any(marker in lower for marker in _SAFE_MARKERS):
        _fail("target cannot be verified as isolated/test (missing test/localhost/dev marker)")

    # Basic parse sanity (no secrets emitted)
    try:
        parsed = urlparse(dsn)
    except Exception:
        _fail("DATABASE_URL could not be parsed safely")
    if parsed.scheme not in {"postgres", "postgresql"}:
        _fail("DATABASE_URL scheme is not PostgreSQL")
    if not parsed.path or parsed.path == "/":
        _fail("DATABASE_URL database name is missing")

    return "ok"
