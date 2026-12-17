# PyInstaller spec for the desktop core (one folder, console subsystem; the app hides the window).
# Build:  pyinstaller --noconfirm desktop/core/jarvis-core.spec   (run from the repo root)
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve().parents[1]
BACKEND = ROOT / "backend"


def backend_modules():
    mods = ["server"]
    for pkg_name in ("lib", "models", "routers"):
        mods.append(pkg_name)
        for path in (BACKEND / pkg_name).rglob("*.py"):
            parts = path.relative_to(BACKEND).with_suffix("").parts
            if parts[-1] == "__init__":
                parts = parts[:-1]
            mods.append(".".join(parts))
    return mods


a = Analysis(
    [str(ROOT / "desktop" / "core" / "jarvis_core.py")],
    pathex=[str(BACKEND)],
    # tiktoken discovers namespace plugins with pkgutil; keep the plugin source on disk.
    datas=collect_data_files("tzdata") + collect_data_files("litellm") + collect_data_files("tiktoken_ext", include_py_files=True, excludes=["**/__pycache__"]) + copy_metadata("litellm") + copy_metadata("openai") + [(str(ROOT / "architecture" / "sqlite_validation" / "source_schema.sql"), "architecture/sqlite_validation")],  # Windows has no IANA time-zone database for zoneinfo
    hiddenimports=backend_modules() + collect_submodules("uvicorn") + collect_submodules("httpx") + collect_submodules("cryptography") + collect_submodules("litellm", filter=lambda name: name != "litellm.proxy" and not name.startswith("litellm.proxy.")) + ["argon2", "_argon2_cffi_bindings", "tzdata", "multipart", "psutil", "tiktoken_ext.openai_public"],
    excludes=["pandas", "numpy", "pytest", "tkinter", "tests", "boto3", "botocore"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="jarvis-core", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="jarvis-core", upx=False)
