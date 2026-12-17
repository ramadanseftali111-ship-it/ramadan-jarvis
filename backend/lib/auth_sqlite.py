"""Standalone SQLite repository for auth data.

This module does not replace or import the MongoDB auth implementation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import sqlite3
from typing import Literal, NamedTuple
import uuid

from lib.sqlite_runtime import SQLiteRuntime


class SessionValidation(NamedTuple):
    """Expired results retain session id and user_id for the security layer's audit event."""

    status: Literal["valid", "expired", "user_missing", "user_disabled", "session_missing"]
    session: dict | None
    user: dict | None


class AuthSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    @staticmethod
    def _utc_datetime(value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @classmethod
    def _utc_text(cls, value: datetime) -> str:
        return cls._utc_datetime(value).isoformat(timespec="seconds")

    def needs_first_admin(self) -> bool:
        with self.runtime.connect() as connection:
            row = connection.execute(
                "SELECT NOT EXISTS(SELECT 1 FROM users WHERE role='admin') "
                "AND NOT EXISTS(SELECT 1 FROM instance WHERE _id='self' AND setup_done=1)"
            ).fetchone()
        return bool(row[0])

    def ensure_instance_id(self) -> str:
        instance_id = str(uuid.uuid4())
        timestamp = self._utc_text(datetime.now(timezone.utc))
        with self.runtime.immediate_transaction() as connection:
            row = connection.execute(
                "INSERT INTO instance(_id,instance_id,created_at,setup_done) VALUES('self',?,?,0) "
                "ON CONFLICT(_id) DO UPDATE SET "
                "instance_id=COALESCE(instance.instance_id,excluded.instance_id), "
                "created_at=COALESCE(instance.created_at,excluded.created_at) RETURNING instance_id",
                (instance_id, timestamp),
            ).fetchone()
        return row[0]

    def create_first_admin(
        self,
        *,
        username: str,
        display_name: str,
        password_hash: str,
        created_at: datetime | None = None,
        user_id: str | None = None,
    ) -> dict | None:
        """Atomically create the first admin once; return None if setup is closed."""
        normalized_username = username.strip().lower()
        if not normalized_username:
            raise ValueError("username is required")
        if not password_hash:
            raise ValueError("password_hash is required")
        timestamp = self._utc_text(created_at or datetime.now(timezone.utc))
        record = {
            "id": user_id or str(uuid.uuid4()),
            "username": normalized_username,
            "display_name": display_name or normalized_username,
            "password_hash": password_hash,
            "role": "admin",
            "disabled": 0,
            "must_change_password": 0,
            "created_at": timestamp,
        }
        with self.runtime.immediate_transaction() as connection:
            if connection.execute("SELECT 1 FROM users WHERE role='admin' LIMIT 1").fetchone():
                return None
            claimed = connection.execute(
                "INSERT INTO instance(_id,setup_done,setup_at) VALUES('self',1,?) "
                "ON CONFLICT(_id) DO UPDATE SET setup_done=1,setup_at=excluded.setup_at "
                "WHERE COALESCE(instance.setup_done,0)<>1 RETURNING _id",
                (timestamp,),
            ).fetchone()
            if not claimed:
                return None
            connection.execute(
                "INSERT INTO users(id,username,display_name,password_hash,role,disabled,must_change_password,created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                tuple(record[key] for key in (
                    "id", "username", "display_name", "password_hash", "role", "disabled",
                    "must_change_password", "created_at",
                )),
            )
        return record

    def create_user(
        self,
        *,
        username: str,
        display_name: str,
        password_hash: str,
        role: str = "operator",
        disabled: bool = False,
        must_change_password: bool = False,
        created_at: datetime | None = None,
        user_id: str | None = None,
    ) -> dict:
        normalized_username = username.strip().lower()
        if not normalized_username:
            raise ValueError("username is required")
        if not password_hash:
            raise ValueError("password_hash is required")

        record = {
            "id": user_id or str(uuid.uuid4()),
            "username": normalized_username,
            "display_name": display_name or normalized_username,
            "password_hash": password_hash,
            "role": role,
            "disabled": 1 if disabled else 0,
            "must_change_password": 1 if must_change_password else 0,
            "created_at": self._utc_text(created_at or datetime.now(timezone.utc)),
        }

        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO users(id,username,display_name,password_hash,role,disabled,must_change_password,created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (
                    record["id"], record["username"], record["display_name"], record["password_hash"],
                    record["role"], record["disabled"], record["must_change_password"], record["created_at"],
                ),
            )
        return self.find_user_by_id(record["id"] ) or record

    def find_user_by_id(self, user_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute(
                "SELECT id,username,display_name,password_hash,role,disabled,must_change_password,created_at "
                "FROM users WHERE id=?",
                (user_id,),
            ).fetchone()
        return dict(row) if row else None

    def find_user_by_username(self, username: str) -> dict | None:
        normalized_username = username.strip().lower()
        if not normalized_username:
            return None
        with self.runtime.connect() as connection:
            row = connection.execute(
                "SELECT id,username,display_name,password_hash,role,disabled,must_change_password,created_at "
                "FROM users WHERE username=?",
                (normalized_username,),
            ).fetchone()
        return dict(row) if row else None

    def list_users(self) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute(
                "SELECT id,username,display_name,password_hash,role,disabled,must_change_password,created_at "
                "FROM users ORDER BY created_at ASC"
            ).fetchall()
        return [dict(row) for row in rows]

    def update_password(self, user_id: str, password_hash: str, must_change_password: bool = False) -> bool:
        if not password_hash:
            raise ValueError("password_hash is required")
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE users SET password_hash=?,must_change_password=? WHERE id=?",
                (password_hash, 1 if must_change_password else 0, user_id),
            )
            return cursor.rowcount == 1

    def set_must_change_password(self, user_id: str, required: bool) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE users SET must_change_password=? WHERE id=?",
                (1 if required else 0, user_id),
            )
            return cursor.rowcount == 1

    def update_display_name(self, user_id: str, display_name: str, updated_at: datetime) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE users SET display_name=?,updated_at=? WHERE id=?",
                (display_name, self._utc_text(updated_at), user_id),
            )
            return cursor.rowcount == 1

    def update_password_and_revoke_sessions(
        self,
        user_id: str,
        password_hash: str,
        except_session_id: str | None = None,
        must_change_password: bool = False,
    ) -> bool:
        if not password_hash:
            raise ValueError("password_hash is required")
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE users SET password_hash=?,must_change_password=? WHERE id=?",
                (password_hash, 1 if must_change_password else 0, user_id),
            )
            if cursor.rowcount != 1:
                return False
            if except_session_id:
                connection.execute(
                    "DELETE FROM sessions WHERE user_id=? AND id<>?",
                    (user_id, except_session_id),
                )
            else:
                connection.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            return True

    def set_disabled(self, user_id: str, disabled: bool) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE users SET disabled=? WHERE id=?",
                (1 if disabled else 0, user_id),
            )
            if cursor.rowcount != 1:
                return False
            if disabled:
                connection.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            return True

    def set_role(self, user_id: str, role: str) -> bool:
        """Change a role; refuses to demote the last enabled admin."""
        if role not in ("admin", "operator"):
            raise ValueError("invalid role")
        with self.runtime.immediate_transaction() as connection:
            row = connection.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone()
            if row is None:
                return False
            if row["role"] == "admin" and role != "admin":
                remaining = connection.execute(
                    "SELECT count(*) FROM users WHERE role='admin' AND disabled=0 AND id<>?", (user_id,)
                ).fetchone()[0]
                if remaining == 0:
                    raise ValueError("last admin")
            cursor = connection.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))
            return cursor.rowcount == 1

    def create_session(
        self,
        *,
        token_hash: str,
        csrf: str,
        user_id: str,
        expires_at: datetime,
        ip: str = "",
        user_agent: str = "",
        session_id: str | None = None,
        created_at: datetime | None = None,
    ) -> dict:
        if not token_hash:
            raise ValueError("token_hash is required")
        if not csrf:
            raise ValueError("csrf is required")

        now = self._utc_datetime(created_at or datetime.now(timezone.utc))
        normalized_expiry = self._utc_datetime(expires_at)
        record = {
            "id": session_id or str(uuid.uuid4()),
            "token_hash": token_hash,
            "csrf": csrf,
            "user_id": user_id,
            "created_at": now.isoformat(timespec="seconds"),
            "last_seen_at": now.isoformat(timespec="seconds"),
            "expires_at": normalized_expiry.isoformat(timespec="seconds"),
            "ip": ip,
            "user_agent": user_agent,
        }

        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO sessions(id,token_hash,csrf,user_id,created_at,last_seen_at,expires_at,ip,user_agent) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    record["id"], record["token_hash"], record["csrf"], record["user_id"],
                    record["created_at"], record["last_seen_at"], record["expires_at"],
                    record["ip"], record["user_agent"],
                ),
            )
        return record

    def find_session_by_token_hash(self, token_hash: str) -> dict | None:
        if not token_hash:
            return None
        with self.runtime.connect() as connection:
            row = connection.execute(
                "SELECT id,token_hash,csrf,user_id,created_at,last_seen_at,expires_at,ip,user_agent "
                "FROM sessions WHERE token_hash=?",
                (token_hash,),
            ).fetchone()
        return dict(row) if row else None

    def find_session_by_id(self, session_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute(
                "SELECT id,token_hash,csrf,user_id,created_at,last_seen_at,expires_at,ip,user_agent "
                "FROM sessions WHERE id=?",
                (session_id,),
            ).fetchone()
        return dict(row) if row else None

    def touch_session(self, session_id: str, last_seen_at: datetime) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE sessions SET last_seen_at=? WHERE id=?",
                (self._utc_text(last_seen_at), session_id),
            )
            return cursor.rowcount == 1

    def delete_session(self, session_id: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM sessions WHERE id=?", (session_id,))
            return cursor.rowcount == 1

    def delete_sessions_for_user(self, user_id: str, except_session_id: str | None = None) -> int:
        with self.runtime.immediate_transaction() as connection:
            if except_session_id:
                cursor = connection.execute(
                    "DELETE FROM sessions WHERE user_id=? AND id<>?",
                    (user_id, except_session_id),
                )
            else:
                cursor = connection.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            return cursor.rowcount

    def delete_expired_sessions(self, now: datetime) -> int:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE expires_at<=?",
                (self._utc_text(now),),
            )
            return cursor.rowcount

    @staticmethod
    def _parse_datetime(value: str) -> datetime:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)

    def find_usable_session(
        self,
        token_hash: str,
        now: datetime,
        idle_minutes: int,
    ) -> dict | None:
        result = self.validate_session(token_hash, now, idle_minutes)
        return result.session if result.status == "valid" else None

    def validate_session(
        self,
        token_hash: str,
        now: datetime,
        idle_minutes: int,
    ) -> SessionValidation:
        """Return the validation outcome and session identity for expiry audit events."""
        if idle_minutes < 0:
            raise ValueError("idle_minutes must be non-negative")
        if not token_hash:
            return SessionValidation("session_missing", None, None)

        with self.runtime.immediate_transaction() as connection:
            row = connection.execute(
                "SELECT id,token_hash,csrf,user_id,created_at,last_seen_at,expires_at,ip,user_agent "
                "FROM sessions WHERE token_hash=?",
                (token_hash,),
            ).fetchone()
            if not row:
                return SessionValidation("session_missing", None, None)

            session = dict(row)
            now = self._utc_datetime(now)
            expires_at = self._parse_datetime(session["expires_at"])
            last_seen_at = self._parse_datetime(session["last_seen_at"])

            idle_expired = last_seen_at + timedelta(minutes=idle_minutes) <= now
            absolute_expired = expires_at <= now
            if idle_expired or absolute_expired:
                connection.execute("DELETE FROM sessions WHERE id=?", (session["id"],))
                return SessionValidation("expired", session, None)

            user_row = connection.execute(
                "SELECT id,username,display_name,password_hash,role,disabled,must_change_password,created_at "
                "FROM users WHERE id=?", (session["user_id"],),
            ).fetchone()
            if user_row is None:
                connection.execute("DELETE FROM sessions WHERE id=?", (session["id"],))
                return SessionValidation("user_missing", session, None)
            user = dict(user_row)
            if user["disabled"]:
                connection.execute("DELETE FROM sessions WHERE id=?", (session["id"],))
                return SessionValidation("user_disabled", session, user)

            connection.execute(
                "UPDATE sessions SET last_seen_at=? WHERE id=?",
                (self._utc_text(now), session["id"]),
            )
            session["last_seen_at"] = self._utc_text(now)
            return SessionValidation("valid", session, user)

    def count_active_sessions(self, now: datetime, idle_minutes: int) -> int:
        """Count sessions inside both time windows without deleting any records."""
        if idle_minutes < 0:
            raise ValueError("idle_minutes must be non-negative")
        now = self._utc_datetime(now)
        cutoff = now - timedelta(minutes=idle_minutes)
        with self.runtime.connect() as connection:
            row = connection.execute(
                "SELECT count(*) FROM sessions WHERE expires_at>? AND last_seen_at>?",
                (now.isoformat(timespec="microseconds"), cutoff.isoformat(timespec="microseconds")),
            ).fetchone()
        return int(row[0])

    def delete_idle_or_expired_sessions(
        self,
        now: datetime,
        idle_minutes: int,
    ) -> int:
        if idle_minutes < 0:
            raise ValueError("idle_minutes must be non-negative")
        now = self._utc_datetime(now)

        cutoff = now - timedelta(minutes=idle_minutes)
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE expires_at<=? OR last_seen_at<=?",
                (self._utc_text(now), self._utc_text(cutoff)),
            )
            return cursor.rowcount

    def note_login_failure(self, username: str, ip: str, at: datetime | None = None) -> dict:
        record = {
            "username": username.strip().lower(),
            "ip": ip,
            "at": self._utc_text(at or datetime.now(timezone.utc)),
        }
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO login_attempts(username,ip,at) VALUES(?,?,?)",
                (record["username"], record["ip"], record["at"]),
            )
            record["id"] = cursor.lastrowid
        return record

    def clear_login_failures(self, username: str) -> int:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "DELETE FROM login_attempts WHERE username=?",
                (username.strip().lower(),),
            )
            return cursor.rowcount

    def count_login_failures(self, username: str, ip: str, since: datetime) -> dict[str, int]:
        since_text = self._utc_text(since)
        normalized_username = username.strip().lower()
        with self.runtime.connect() as connection:
            user_count = connection.execute(
                "SELECT count(*) FROM login_attempts WHERE username=? AND at>=?",
                (normalized_username, since_text),
            ).fetchone()[0]
            ip_count = connection.execute(
                "SELECT count(*) FROM login_attempts WHERE ip=? AND at>=?",
                (ip, since_text),
            ).fetchone()[0]
        return {"by_username": int(user_count), "by_ip": int(ip_count)}

    def purge_login_attempts_before(self, cutoff: datetime) -> int:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "DELETE FROM login_attempts WHERE at<=?",
                (self._utc_text(cutoff),),
            )
            return cursor.rowcount

    def cleanup_expired_auth(self, now: datetime, idle_minutes: int = 30) -> dict[str, int]:
        if idle_minutes < 0:
            raise ValueError("idle_minutes must be non-negative")
        now = self._utc_datetime(now)
        return {
            "sessions": self.delete_idle_or_expired_sessions(now, idle_minutes),
            "login_attempts": self.purge_login_attempts_before(now - timedelta(hours=1)),
        }
