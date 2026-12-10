"""RAMADAN J.A.R.V.I.S. desktop core.

Started by the Windows app (desktop/src-tauri). Runs, on this PC only:
  1. a private MongoDB (bundled mongod.exe, data in %LOCALAPPDATA%\\com.ramadan.jarvis\\db, small cache for low-end PCs)
  2. the SAME FastAPI backend as the cloud deployment (JARVIS_MODE=desktop), bound to 127.0.0.1
  3. the built holographic UI from the same origin, so every relative /api call keeps working

Development run (no Windows needed):
  python desktop/core/jarvis_core.py --port 8790 --data-dir /tmp/jarvis-desktop \\
      --mongod "$(which mongod)" --frontend frontend/dist
"""

import argparse
import logging
import os
import socket
import subprocess
import sys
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
    p.add_argument("--mongod", type=Path, help="bundled mongod executable")
    p.add_argument("--mongo-url", help="use an already running MongoDB instead of starting mongod")
    p.add_argument("--cache-gb", default="0.25", help="MongoDB WiredTiger cache (0.25 = light, low-end friendly)")
    p.add_argument("--parent-pid", type=int, help="exit when this process (the desktop app) disappears")
    p.add_argument("--watch-stdin", action="store_true", help="'shutdown' line or closed stdin stops the core")
    return p.parse_args(argv)


def setup_logging(logs: Path) -> None:
    handler = RotatingFileHandler(logs / "core.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stderr is not None:
        root.addHandler(logging.StreamHandler())


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------- Windows process hygiene ----------
def kill_on_close_job(proc: subprocess.Popen):
    """Windows: put mongod in a job object that dies with this process, so it can never be orphaned."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("Read", "Write", "Other", "ReadBytes", "WriteBytes", "OtherBytes")]

    class EXTENDED(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k32.CreateJobObjectW(None, None)
    info = EXTENDED()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))  # JobObjectExtendedLimitInformation
    k32.AssignProcessToJobObject(job, int(proc._handle))  # type: ignore[attr-defined]
    return job  # keep the handle alive for the lifetime of the core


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


# ---------- MongoDB ----------
def start_mongod(mongod: Path, data: Path, cache_gb: str) -> tuple[subprocess.Popen, str]:
    if not mongod or not mongod.is_file():
        raise SystemExit(f"mongod bulunamadı: {mongod}")
    port = free_port()
    cmd = [str(mongod), "--dbpath", str(data / "db"), "--bind_ip", "127.0.0.1", "--port", str(port),
           "--wiredTigerCacheSizeGB", cache_gb, "--logpath", str(data / "logs" / "mongod.log"), "--logappend", "--quiet"]
    # own session/no console: Ctrl+C or a group signal reaches the core first, which then stops mongod in order
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0, start_new_session=os.name != "nt")
    log.info("mongod başlatıldı (pid %s, port %s)", proc.pid, port)
    return proc, f"mongodb://127.0.0.1:{port}/?serverSelectionTimeoutMS=5000"


def wait_for_mongo(url: str, proc: subprocess.Popen | None, timeout: float = 60) -> None:
    from pymongo import MongoClient
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            raise SystemExit(f"mongod kapandı (kod {proc.returncode}); ayrıntı: logs/mongod.log")
        try:
            MongoClient(url, serverSelectionTimeoutMS=500).admin.command("ping")
            return
        except Exception:  # noqa: BLE001 - not up yet
            time.sleep(0.3)
    raise SystemExit("MongoDB zamanında hazır olmadı")


def stop_mongod(proc: subprocess.Popen | None, url: str) -> None:
    if proc is None or proc.poll() is not None:
        return
    from pymongo import MongoClient
    try:
        MongoClient(url, serverSelectionTimeoutMS=2000).admin.command("shutdown")  # clean flush to disk
    except Exception:  # noqa: BLE001 - the connection drops while mongod shuts down
        pass
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.info("mongod durduruldu")


# ---------- main ----------
def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    data = args.data_dir.resolve()
    for sub in ("db", "logs", "backups"):
        (data / sub).mkdir(parents=True, exist_ok=True)
    setup_logging(data / "logs")

    mongod_proc = None
    if args.mongo_url:
        mongo_url = args.mongo_url
    else:
        mongod_proc, mongo_url = start_mongod(args.mongod, data, args.cache_gb)
    _job = kill_on_close_job(mongod_proc) if mongod_proc else None  # noqa: F841 - must stay referenced
    try:
        wait_for_mongo(mongo_url, mongod_proc)
        origin = f"http://127.0.0.1:{args.port}"
        # Set before the backend is imported: lib/db.py reads them at import, load_dotenv never overrides them.
        os.environ.update({
            "JARVIS_MODE": "desktop", "JARVIS_TRUST_PROXY": "false", "JARVIS_DATA_DIR": str(data),
            "MONGO_URL": mongo_url, "DB_NAME": "jarvis", "CORS_ORIGINS": f"{origin},http://localhost:{args.port}",
            "ADMIN_USERNAME": "", "ADMIN_PASSWORD": "",  # desktop never seeds an admin: first-run setup screen does
        })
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
    finally:
        stop_mongod(mongod_proc, mongo_url)


if __name__ == "__main__":
    main()
