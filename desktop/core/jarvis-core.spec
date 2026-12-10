# PyInstaller spec for the desktop core (one folder, console subsystem; the app hides the window).
# Build:  pyinstaller --noconfirm desktop/core/jarvis-core.spec   (run from the repo root)
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
BACKEND = ROOT / "backend"


def backend_modules():
    """Every backend module by file name (importing them at build time would need a database)."""
    mods = ["server"]
    for pkg in ("lib", "models", "routers"):
        mods.append(pkg)
        mods += [f"{pkg}.{p.stem}" for p in (BACKEND / pkg).glob("*.py") if p.stem != "__init__"]
    return mods


a = Analysis(
    [str(ROOT / "desktop" / "core" / "jarvis_core.py")],
    pathex=[str(BACKEND)],
    datas=collect_data_files("tzdata"),  # Windows has no IANA time-zone database for zoneinfo
    hiddenimports=backend_modules() + collect_submodules("uvicorn") + ["argon2", "_argon2_cffi_bindings", "tzdata"],
    excludes=["pandas", "numpy", "emergentintegrations", "pytest", "tkinter", "tests"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="jarvis-core", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="jarvis-core", upx=False)
