"""PostgreSQL APK metadata repository; large binaries stay on local filesystem.

Separate from SQLite implementation. Not wired into app startup.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from lib.apk_storage import resolve_apk_files_dir
from lib.postgres_runtime import PostgresRuntime


def _row_dict(row: Any) -> dict | None:
    if row is None:
        return None
    return dict(row) if not isinstance(row, dict) else dict(row)


class APKPostgresRepository:
    def __init__(self, runtime: PostgresRuntime) -> None:
        self.runtime = runtime
        # No database_path for postgres; resolver uses explicit env / JARVIS_DATA_DIR / stable default (no CWD).
        self.files_dir = resolve_apk_files_dir(database_path=None)
        self.files_dir.mkdir(parents=True, exist_ok=True)

    def create(self, apk: dict) -> None:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO apks(id,filename,size,sha256,valid_apk,package_name,version_name,version_code,min_sdk,label,notes,device_status,uploaded_by,uploaded_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (apk["id"], apk["filename"], apk["size"], apk["sha256"], int(apk.get("valid_apk", True)), apk.get("package_name", ""), apk.get("version_name", ""), apk.get("version_code", ""), apk.get("min_sdk", ""), apk.get("label", ""), apk.get("notes", ""), apk.get("device_status", "not_connected"), apk["uploaded_by"], apk["uploaded_at"]),
                )

    def get(self, apk_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM apks WHERE id=%s", (apk_id,))
                row = _row_dict(cur.fetchone())
        return row

    def get_by_sha256(self, digest: str) -> dict | None:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM apks WHERE sha256=%s", (digest,))
                row = _row_dict(cur.fetchone())
        return row

    def storage_stats(self) -> dict:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT count(*) AS count FROM apks")
                apk_count = int(_row_dict(cur.fetchone())["count"])
                cur.execute("SELECT count(*) AS count FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")
                table_count = int(_row_dict(cur.fetchone())["count"])
                try:
                    cur.execute("SELECT pg_database_size(current_database()) AS size")
                    db_size = int(_row_dict(cur.fetchone())["size"])
                except Exception:
                    db_size = 0
        return {"dataSize": db_size, "storageSize": db_size, "indexSize": 0, "collections": table_count, "apk_count": apk_count}

    def list(self, limit: int = 200) -> list[dict]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM apks ORDER BY uploaded_at DESC LIMIT %s", (limit,))
                rows = cur.fetchall()
        return [_row_dict(row) for row in rows]

    def update(self, apk_id: str, changes: dict) -> bool:
        allowed = {"filename", "size", "sha256", "valid_apk", "package_name", "version_name", "version_code", "min_sdk", "label", "notes", "device_status", "uploaded_by", "uploaded_at"}
        changes = {key: value for key, value in changes.items() if key in allowed}
        if not changes:
            return False
        assignments, values = [], []
        for key, value in changes.items():
            assignments.append(f"{key}=%s")
            values.append(int(value) if key == "valid_apk" else value)
        values.append(apk_id)
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("UPDATE apks SET " + ",".join(assignments) + " WHERE id=%s", values)
                return cur.rowcount == 1

    def delete(self, apk_id: str) -> bool:
        apk = self.get(apk_id)
        if not apk:
            return False
        path = self.file_path(apk_id)
        if path.exists():
            path.unlink()
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("DELETE FROM apks WHERE id=%s", (apk_id,))
                return cur.rowcount == 1

    def file_path(self, apk_id: str) -> Path:
        return self.files_dir / f"{apk_id}.apk"
