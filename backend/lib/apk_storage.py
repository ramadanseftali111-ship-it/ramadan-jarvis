"""Central APK file-storage path policy.

Single source of truth for APK binary storage location.

Priority:
1) JARVIS_APK_FILES_DIR (explicit override)
2) database_path parent / files / apks (SQLite/backward-compatible layout)
3) JARVIS_DATA_DIR / files / apks (explicit data root)
4) default_sqlite_path() parent / files / apks (stable fallback; no CWD)

No automatic file moves/deletes are performed here.
"""

from __future__ import annotations

import os
from pathlib import Path


def resolve_apk_files_dir(*, database_path: str | os.PathLike[str] | Path | None = None) -> Path:
    explicit = os.environ.get("JARVIS_APK_FILES_DIR")
    if explicit and explicit.strip():
        return Path(explicit.strip()).expanduser()

    # Backward compat: existing SQLite installs store APK files next to the DB.
    if database_path is not None:
        return Path(database_path).expanduser().parent / "files" / "apks"

    data_dir = os.environ.get("JARVIS_DATA_DIR")
    if data_dir and data_dir.strip():
        return Path(data_dir.strip()).expanduser() / "files" / "apks"

    # Stable fallback (never CWD). Aligns with default local data layout.
    from lib.sqlite_runtime import default_sqlite_path

    return default_sqlite_path().parent / "files" / "apks"
