"""RAMADAN J.A.R.V.I.S. desktop core.

Starts the FastAPI backend and built UI on loopback with a per-user SQLite database.
Development: python desktop/core/jarvis_core.py --port 8790 --data-dir /tmp/jarvis-desktop --frontend frontend/dist
"""

import argparse
import logging
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
SOURCE_BACKEND = Path(__file__).resolve().parents[2] / "backend"
CREATE_NO_WINDOW = 0x08000000
log = logging.getLogger("jarvis.core")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="jarvis-core")
    p.add_argument("--port", type=int, default=8790, help="HTTP port on 127.0.0.1 (the app picks a free one)")
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--frontend", type=Path, required=True, help="built UI folder (frontend/dist)")
    p.add_argument("--parent-pid", type=int, help="exit when this process (the desktop app) disappears")
    p.add_argument("--watch-stdin", action="store_true", help="'shutdown' line or closed stdin stops the core")
    p.add_argument("--app-version", default=None, help="version reported by /api/meta (passed by the desktop shell)")
    return p.parse_args(argv)


def setup_logging(logs: Path) -> None:
    handler = RotatingFileHandler(logs / "core.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stderr is not None:
        root.addHandler(logging.StreamHandler())


def ensure_encryption_key(data: Path) -> str:
    from cryptography.fernet import Fernet, InvalidToken

    config = data / "config"
    config.mkdir(parents=True, exist_ok=True)
    key_file = config / "secrets.key"
    configured_key = os.environ.get("SETTINGS_ENCRYPTION_KEY")
    if configured_key is not None and configured_key != configured_key.strip():
        raise ValueError("SETTINGS_ENCRYPTION_KEY basinda veya sonunda bosluk iceriyor")

    encrypted_values = []
    database = data / "db" / "jarvis.sqlite3"
    if database.exists():
        try:
            with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True) as connection:
                tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                for table, column in (("ai_providers", "api_key_enc"), ("voice_providers", "api_key_enc"),
                                      ("hub_connections", "creds_enc"), ("hub_connections", "webhook_token_enc")):
                    if table in tables:
                        columns = {row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')}
                        if column not in columns:
                            raise sqlite3.DatabaseError(f"Eksik sutun: {table}.{column}")
                        encrypted_values.extend(row[0] for row in connection.execute(
                            f'SELECT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL AND "{column}" != ?', ("",)))
        except sqlite3.Error as error:
            raise RuntimeError("Sifreli veriler dogrulanamadi; veritabani kontrol edilmeli") from error

    def validate(key: str) -> None:
        try:
            box = Fernet(key.encode("ascii"))
            for value in encrypted_values:
                box.decrypt(value.encode("ascii") if isinstance(value, str) else value)
        except (ValueError, TypeError, UnicodeError, InvalidToken) as error:
            raise ValueError("Sifreleme anahtari gecersiz veya mevcut sifreli verilerle uyumsuz") from error

    if configured_key is not None:
        validate(configured_key)
    if key_file.exists():
        try:
            key = key_file.read_text(encoding="ascii").strip()
        except (UnicodeDecodeError, OSError) as error:
            raise ValueError("Sifreleme anahtar dosyasi okunamiyor veya bozuk") from error
        validate(key)
        if configured_key is not None and configured_key != key:
            raise ValueError("SETTINGS_ENCRYPTION_KEY kayitli anahtarla eslesmiyor")
        return key
    if configured_key is None and encrypted_values:
        raise ValueError("Sifreli veriler var; orijinal SETTINGS_ENCRYPTION_KEY veya secrets.key gerekli")

    key = configured_key if configured_key is not None else Fernet.generate_key().decode("ascii")
    validate(key)
    descriptor, temporary = tempfile.mkstemp(prefix=".secrets-", dir=config)
    try:
        with os.fdopen(descriptor, "w", encoding="ascii") as output:
            output.write(key)
            output.flush()
            os.fsync(output.fileno())
        try:
            os.link(temporary, key_file)
        except FileExistsError:
            try:
                existing_key = key_file.read_text(encoding="ascii").strip()
            except (UnicodeDecodeError, OSError) as error:
                raise ValueError("Sifreleme anahtar dosyasi okunamiyor veya bozuk") from error
            validate(existing_key)
            if configured_key is not None and configured_key != existing_key:
                raise ValueError("SETTINGS_ENCRYPTION_KEY kayitli anahtarla eslesmiyor")
            key = existing_key
    finally:
        os.unlink(temporary)
    return key


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def parent_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes
        k32 = ctypes.WinDLL("kernel32")
        k32.OpenProcess.restype = ctypes.c_void_p
        handle = k32.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            return k32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0x102  # WAIT_TIMEOUT = still running
        finally:
            k32.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


# ---------- main ----------
def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    data = args.data_dir.resolve()
    for sub in ("db", "logs", "backups", "config"):
        (data / sub).mkdir(parents=True, exist_ok=True)
    setup_logging(data / "logs")
    if not FROZEN and "SETTINGS_ENCRYPTION_KEY" not in os.environ and not (data / "config" / "secrets.key").exists():
        from dotenv import dotenv_values
        legacy_key = dotenv_values(SOURCE_BACKEND / ".env").get("SETTINGS_ENCRYPTION_KEY")
        if legacy_key is not None:
            os.environ["SETTINGS_ENCRYPTION_KEY"] = legacy_key
    try:
        encryption_key = ensure_encryption_key(data)
    except Exception:
        log.exception("Masaustu sifreleme anahtari hazirlanamadi")
        raise

    try:
        origin = f"http://127.0.0.1:{args.port}"
        # Set before the backend is imported; load_dotenv never overrides these runtime values.
        os.environ.update({
            "JARVIS_MODE": "desktop", "JARVIS_TRUST_PROXY": "false", "JARVIS_DATA_DIR": str(data),
            "JARVIS_SQLITE_PATH": str(data / "db" / "jarvis.sqlite3"),
            "SETTINGS_ENCRYPTION_KEY": encryption_key,
            "CORS_ORIGINS": f"{origin},http://localhost:{args.port}",
            "ADMIN_USERNAME": "", "ADMIN_PASSWORD": "",  # desktop never seeds an admin: first-run setup screen does
        })
        if args.app_version:
            os.environ["JARVIS_APP_VERSION"] = args.app_version
        if not FROZEN:
            sys.path.insert(0, str(SOURCE_BACKEND))

        import uvicorn
        from server import app
        from lib.desktop import attach_frontend, restrict_hosts

        restrict_hosts(app)
        attach_frontend(app, args.frontend)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, log_config=None,
                                               access_log=False, lifespan="on"))

        def stop(reason: str) -> None:
            log.info("kapatılıyor: %s", reason)
            server.should_exit = True

        if args.watch_stdin and sys.stdin is not None:
            def watch_stdin() -> None:
                for line in sys.stdin:
                    if line.strip() == "shutdown":
                        break
                stop("uygulama kapatma isteği")
            threading.Thread(target=watch_stdin, daemon=True).start()
        if args.parent_pid:
            def watch_parent() -> None:
                while parent_alive(args.parent_pid):
                    time.sleep(2)
                stop("masaüstü uygulaması kapandı")
            threading.Thread(target=watch_parent, daemon=True).start()

        log.info("JARVIS çekirdeği hazırlanıyor: %s", origin)
        server.run()
    except Exception:
        log.exception("Masaustu cekirdek baslatilamadi")
        raise
    finally:
        log.info("SQLite çekirdeği durduruldu")


if __name__ == "__main__":
    main()
