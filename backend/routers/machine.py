"""Natural Turkish speech via OpenAI TTS (Emergent universal key) + machine hardware/storage readings."""

import os
import platform
import socket
import subprocess
import time
import logging
from collections import OrderedDict
from pathlib import Path

import psutil
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from lib.auth_store import get_auth_repository
from lib.data_sqlite import AIProvidersSQLiteRepository
from lib.llm import emergent_key, provider_key
from lib.security import require_admin, require_user
from lib.secrets_box import scrub
from lib.settings_store import get_user
from lib.tts import synthesize as synthesize_natural
from models.core import utcnow
from models.settings import DiskInfo, GpuInfo, HardwareInfo, JarvisDataUsage, StorageInfo, TtsRequest

router = APIRouter(tags=["machine"])
log = logging.getLogger(__name__)

_CACHE: "OrderedDict[tuple, bytes]" = OrderedDict()  # repeated lines (greetings) cost nothing twice
CACHE_SIZE = 128


@router.post("/tts")
async def tts(body: TtsRequest, user: dict = Depends(require_user)) -> Response:
    natural_key = emergent_key()
    use_emergent = bool(natural_key)
    voice_prefs = (await get_user(user["id"])).voice
    engine = body.engine or ("elevenlabs" if voice_prefs.engine == "elevenlabs" else "openai")
    fallback = ""
    if engine == "elevenlabs":  # external voice first; any failure falls back to the OpenAI natural voice below
        from lib.elevenlabs import synthesize
        from routers.voice_providers import eleven_key, load as load_eleven
        doc = await load_eleven()
        eleven_api_key = eleven_key(doc)
        voice_id = body.eleven_voice_id or voice_prefs.eleven_voice_id or doc.get("default_voice_id", "")
        if not eleven_api_key:
            fallback = "ElevenLabs anahtarı yok"
        elif not voice_id:
            fallback = "ElevenLabs sesi seçilmedi"
        else:
            ck = ("eleven", doc.get("model_id"), voice_id, body.text)
            audio = _CACHE.get(ck)
            try:
                if audio is None:
                    audio = await synthesize(eleven_api_key, voice_id, body.text, doc.get("model_id") or "eleven_multilingual_v2")
                    _CACHE[ck] = audio
                    if len(_CACHE) > CACHE_SIZE:
                        _CACHE.popitem(last=False)
                return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store", "X-Tts-Engine": "elevenlabs", "X-Tts-Voice": voice_id})
            except Exception as exc:
                fallback = scrub(str(exc), eleven_api_key)[:160]
    if not natural_key:
        provider = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_slug("openai")
        if provider and provider.get("enabled", True):
            natural_key = provider_key(provider) or ""
    if not natural_key:
        detail = "Doğal ses için EMERGENT_LLM_KEY veya Yapay Zekâ ayarlarındaki OpenAI API anahtarı gerekli. Alternatif olarak Ses ayarlarından Tarayıcı sesi seçin."
        if fallback:
            detail = f"ElevenLabs üretimi başarısız ({fallback}); doğal ses fallback'i için Emergent veya OpenAI API anahtarı gerekli."
        raise HTTPException(status_code=503, detail=detail)
    voice, model = body.voice or voice_prefs.openai_voice, body.model or voice_prefs.tts_model
    speed = round(body.speed if body.speed is not None else voice_prefs.rate, 2)
    cache_key = (model, voice, speed, body.text)
    audio = _CACHE.get(cache_key)
    if audio is None:
        try:
            audio = await synthesize_natural(natural_key, text=body.text, model=model, voice=voice, speed=speed, emergent=use_emergent)
        except ImportError as exc:
            log.error("TTS runtime dependency is unavailable: %s", scrub(str(exc), natural_key)[:200])
            raise HTTPException(status_code=503, detail="Doğal ses motoru bu kurulumda bulunamadı. Uygulamayı güncelleyin veya Tarayıcı sesi seçin.") from None
        except Exception as exc:
            detail = scrub(str(exc), natural_key)[:200]
            log.error("OpenAI TTS synthesis failed: %s", detail or type(exc).__name__)
            raise HTTPException(status_code=502, detail=f"Doğal ses üretilemedi: {detail or type(exc).__name__}") from None
        if not isinstance(audio, bytes) or len(audio) < 100:
            log.error("OpenAI TTS returned an empty or invalid audio payload")
            raise HTTPException(status_code=502, detail="Ses servisi boş veya geçersiz ses verisi döndürdü.")
        _CACHE[cache_key] = audio
        if len(_CACHE) > CACHE_SIZE:
            _CACHE.popitem(last=False)
    headers = {"Cache-Control": "no-store", "X-Tts-Engine": "openai", "X-Tts-Voice": voice}
    if fallback:
        headers["X-Tts-Fallback"] = quote(fallback)  # URL-encoded (Turkish text is not latin-1)
    return Response(content=audio, media_type="audio/mpeg", headers=headers)


# ---------------- hardware ----------------
def _read(path: str) -> str:
    try:
        return Path(path).read_text().strip()
    except Exception:
        return ""


def _cpu_model() -> str:
    for line in _read("/proc/cpuinfo").splitlines():
        if line.lower().startswith(("model name", "hardware", "processor\t: ")) and ":" in line:
            value = line.split(":", 1)[1].strip()
            if value and not value.isdigit():
                return value
    try:
        out = subprocess.run(["lscpu"], capture_output=True, text=True, timeout=3).stdout
        for line in out.splitlines():
            if line.startswith("Model name:"):
                return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return platform.processor() or "bilinmiyor"


def _gpus() -> tuple[list[GpuInfo], str]:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=4)
        if out.returncode == 0 and out.stdout.strip():
            gpus = []
            for row in out.stdout.strip().splitlines():
                name, mem, driver = [x.strip() for x in row.split(",")]
                gpus.append(GpuInfo(name=name, memory_total=int(float(mem)) * 1024 * 1024, driver=driver))
            return gpus, "NVIDIA sürücüsü üzerinden okundu"
    except Exception:
        pass
    if Path("/dev/dri").exists():
        return [GpuInfo(name="DRM grafik aygıtı (/dev/dri)")], "Ayrıntılı GPU bilgisi için sürücü aracı bulunamadı"
    return [], "Bu sunucuda GPU bulunmuyor (yalnızca işlemci ile çalışıyor)"


def _cgroup_cpu() -> float | None:
    raw = _read("/sys/fs/cgroup/cpu.max").split()
    if len(raw) == 2 and raw[0] != "max":
        return round(int(raw[0]) / int(raw[1]), 2)
    return None


def _cgroup_int(path: str) -> int | None:
    raw = _read(path)
    return int(raw) if raw.isdigit() else None


def _os_name() -> str:
    for line in _read("/etc/os-release").splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip('"')
    name = f"{platform.system()} {platform.release()}"
    if platform.system() == "Windows":
        # platform.release() reports "10" on Windows 11 too; the build number is authoritative.
        try:
            build = int(platform.version().split(".")[-1])
            name = f"Windows {'11' if build >= 22000 else '10'} (build {build})"
        except (ValueError, IndexError):
            pass
    return name


def _hardware() -> HardwareInfo:
    vm = psutil.virtual_memory()
    freq = psutil.cpu_freq()
    gpus, gpu_note = _gpus()
    try:
        # os.getloadavg exists on Unix; psutil emulates it on Windows.
        load = [round(x, 2) for x in (os.getloadavg() if hasattr(os, "getloadavg") else psutil.getloadavg())]
    except (OSError, AttributeError):
        load = []
    if os.environ.get("KUBERNETES_SERVICE_HOST") or Path("/var/run/secrets/kubernetes.io").exists():
        runtime = "Bulut konteyneri (Kubernetes)"
    elif Path("/.dockerenv").exists() or _cgroup_int("/sys/fs/cgroup/memory.max") is not None:
        runtime = "Konteyner (bulut / sanal sunucu)"
    else:
        runtime = f"Yerel {platform.system()} bilgisayar"
    return HardwareInfo(
        runtime=runtime, hostname=socket.gethostname(), os_name=_os_name(), kernel=platform.release(), arch=platform.machine(),
        python=platform.python_version(), cpu_model=_cpu_model(), cpu_physical=psutil.cpu_count(logical=False),
        cpu_logical=psutil.cpu_count(logical=True) or 0, cpu_freq_mhz=round(freq.current, 1) if freq and freq.current else None,
        cpu_percent=psutil.cpu_percent(interval=0.4), load_avg=load, cpu_limit_cores=_cgroup_cpu(),
        ram_total=vm.total, ram_used=vm.total - vm.available, ram_available=vm.available, ram_percent=vm.percent,
        container_memory_limit=_cgroup_int("/sys/fs/cgroup/memory.max"), container_memory_used=_cgroup_int("/sys/fs/cgroup/memory.current"),
        gpus=gpus, gpu_note=gpu_note, uptime_seconds=int(time.time() - psutil.boot_time()), read_at=utcnow())


@router.get("/machine/hardware", response_model=HardwareInfo, dependencies=[Depends(require_admin)])
async def hardware() -> HardwareInfo:
    return await run_in_threadpool(_hardware)


@router.get("/machine/usage")
async def usage(user: dict = Depends(require_user)) -> dict:
    """Lightweight live CPU/RAM sample for the UI indicator (no disk/GPU probing).
    cpu_percent is non-blocking (first call may be 0.0 until psutil has a baseline)."""
    vm = psutil.virtual_memory()
    return {"cpu_percent": psutil.cpu_percent(interval=None), "ram_percent": vm.percent,
            "ram_used": vm.total - vm.available, "ram_total": vm.total, "read_at": utcnow()}


# ---------------- storage ----------------
REAL_FS = {"ext4", "ext3", "xfs", "btrfs", "zfs", "ntfs", "apfs", "hfs", "vfat", "exfat", "f2fs", "overlay"}


def _disks() -> list[DiskInfo]:
    out: list[DiskInfo] = []
    seen: set[tuple] = set()
    mounts = [p for p in psutil.disk_partitions(all=True) if p.fstype.lower() in REAL_FS
              and not p.mountpoint.startswith(("/proc", "/sys", "/dev", "/etc", "/run"))]
    for p in mounts:
        try:
            u = psutil.disk_usage(p.mountpoint)
        except Exception:
            continue
        sig = (u.total, u.used)
        if sig in seen or u.total == 0:
            continue
        seen.add(sig)
        out.append(DiskInfo(mount=p.mountpoint, device=p.device, fstype=p.fstype, total=u.total, used=u.used, free=u.free, percent=u.percent))
    return sorted(out, key=lambda d: (d.mount != "/", d.mount))


@router.get("/machine/storage", response_model=StorageInfo, dependencies=[Depends(require_admin)])
async def storage() -> StorageInfo:
    disks = await run_in_threadpool(_disks)
    from lib.apk_sqlite import APKSQLiteRepository
    from lib.auth_store import get_auth_repository
    from lib.core_sqlite import ChatSQLiteRepository
    from lib.data_sqlite import MemorySQLiteRepository
    apk_repo = APKSQLiteRepository(get_auth_repository().runtime)
    apks = apk_repo.list(10000)
    stats = apk_repo.storage_stats()
    jarvis = JarvisDataUsage(
        db_data_bytes=int(stats.get("dataSize", 0)), db_storage_bytes=int(stats.get("storageSize", 0)),
        db_index_bytes=int(stats.get("indexSize", 0)), collections=int(stats.get("collections", 0)),
        apk_count=len(apks), apk_bytes=sum(int(apk.get("size", 0)) for apk in apks),
        memory_entries=MemorySQLiteRepository(get_auth_repository().runtime).count_all(),
        chat_messages=ChatSQLiteRepository(get_auth_repository().runtime).count_all())
    return StorageInfo(disks=disks, jarvis=jarvis, read_at=utcnow())


from lib.capabilities import capability, static  # noqa: E402


@capability("voice_reply", "Sesli yanıt (doğal ses)", "Ses", "Cevapları doğal insan sesiyle okuma", module="machine")
async def _cap_tts(user: dict) -> tuple[str, str]:
    v = (await get_user(user["id"])).voice
    if not v.voice_reply:
        return "passive", "Ses Ayarları'nda kapalı"
    if v.engine == "browser":
        return "active", "tarayıcı sesi"
    return ("active", f"{v.engine} · {v.openai_voice}") if emergent_key() else ("disconnected", "Emergent anahtarı yok")


static("voice_input", "Sesli komut (mikrofon)", "Ses", "Mikrofonla konuşarak komut verme; sürekli dinlemede 'Jarvis' uyandırma kelimesi", module="machine",
       status="active", detail="Chrome/Edge tarayıcıda çalışır")
static("server_hw", "Sunucu donanım ve disk bilgisi", "Sistem", "İşlemci, bellek, disk durumunu okuma", module="machine", status="active", detail="", admin_only=True)
