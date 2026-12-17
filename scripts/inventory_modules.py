"""Informational module inventory for RAMADAN J.A.R.V.I.S.

Read-only tooling: it parses the backend sources with the standard library and
writes docs/modules.json and docs/MODULES.md. The inventory is a descriptive
snapshot for navigation and coverage review.

It is NOT a module-count target and NOT a change-control gate: adding, removing
or renaming a module does not violate an architectural requirement. Refresh the
snapshot when the tree changes.

Scope of the snapshot:
  backend/lib/*.py          (excluding __init__.py)
  backend/lib/hub/*.py
  backend/routers/*.py      (excluding __init__.py)
  backend/models/*.py       (excluding __init__.py)

Usage:
  python scripts/inventory_modules.py --write
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
BASELINE = ROOT / "docs" / "modules.json"
MARKDOWN = ROOT / "docs" / "MODULES.md"

SKIP = {"__init__.py"}


def head_sha() -> str:
    try:
        import subprocess

        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def module_files() -> list[Path]:
    files: list[Path] = []
    files += sorted(p for p in (BACKEND / "lib").glob("*.py") if p.name not in SKIP)
    files += sorted(p for p in (BACKEND / "lib" / "hub").glob("*.py") if p.name not in SKIP)
    files += sorted(p for p in (BACKEND / "routers").glob("*.py") if p.name not in SKIP)
    files += sorted(p for p in (BACKEND / "models").glob("*.py") if p.name not in SKIP)
    return files


def layer_of(path: Path) -> str:
    rel = path.relative_to(BACKEND).as_posix()
    if rel.startswith("lib/hub/"):
        return "lib/hub"
    if rel.startswith("lib/"):
        return "lib"
    if rel.startswith("routers/"):
        return "router"
    if rel.startswith("models/"):
        return "model"
    raise ValueError(rel)


def module_name(path: Path) -> str:
    rel = path.relative_to(BACKEND).with_suffix("").as_posix()
    return rel.replace("/", ".")


def parse_module(path: Path) -> dict:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    doc = ast.get_docstring(tree) or ""
    summary = doc.strip().splitlines()[0].strip() if doc.strip() else ""

    classes: list[str] = []
    functions: list[str] = []
    endpoints: list[str] = []
    prefixes: list[str] = []

    for node in tree.body:
        if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            classes.append(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            functions.append(node.name)

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            if name == "APIRouter":
                for kw in node.keywords:
                    if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        prefixes.append(kw.value.value)
            if name in {"get", "post", "put", "patch", "delete"} and node.args:
                parent = getattr(fn, "value", None)
                parent_name = getattr(parent, "id", "")
                call_args = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                if parent_name in {"router", "api_router", "public_router", "desktop_router", "cron_router"} and call_args:
                    endpoints.append(f"{name.upper()} {call_args[0]}")

    return {
        "path": path.relative_to(ROOT).as_posix(),
        "module": module_name(path),
        "layer": layer_of(path),
        "summary": summary,
        "classes": classes,
        "functions": functions,
        "prefixes": sorted(set(prefixes)),
        "endpoints": sorted(set(endpoints)),
    }


def imported_targets(path: Path) -> set[str]:
    targets: set[str] = set()
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        return targets
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in {"lib", "models", "routers"}:
                targets.add(node.module)
                for alias in node.names:
                    targets.add(f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in {"lib", "models", "routers"}:
                    targets.add(alias.name)
    return targets


def test_map(modules: list[dict], test_dir: Path) -> dict[str, list[str]]:
    mapping: dict[str, set[str]] = {m["module"]: set() for m in modules}
    if not test_dir.is_dir():
        return {}
    for test in sorted(test_dir.glob("test_*.py")):
        text = test.read_text(encoding="utf-8", errors="replace")
        targets = imported_targets(test)
        for target in targets:
            for module in mapping:
                if target == module or target.startswith(module + "."):
                    mapping[module].add(test.relative_to(ROOT).as_posix())
        endpoint_text = " ".join(text.split())
        for mod in modules:
            if mod["layer"] != "router":
                continue
            for ep in mod["endpoints"]:
                path = ep.split(" ", 1)[1].strip("/")
                if path and f"/{path}" in endpoint_text:
                    mapping[mod["module"]].add(test.relative_to(ROOT).as_posix())
    return {k: sorted(v) for k, v in mapping.items()}


def build() -> dict:
    files = module_files()
    modules = [parse_module(p) for p in files]
    tests = test_map(modules, BACKEND / "tests")

    by_module = {m["module"]: m for m in modules}
    for m in modules:
        m["tests"] = tests.get(m["module"], [])
        m["required_by"] = []

    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        for target in imported_targets(path):
            base = target.split(".")
            for i in range(len(base), 1, -1):
                candidate = ".".join(base[:i])
                if candidate in by_module and by_module[candidate]["path"] != rel:
                    by_module[candidate]["required_by"].append(rel)
                    break

    for m in modules:
        m["required_by"] = sorted(set(m["required_by"]))

    return {
        "generated_from": f"main@{head_sha()}",
        "module_count": len(modules),
        "note": "Descriptive inventory only; the count is not a target or an architectural requirement.",
        "layers": {layer: sum(1 for m in modules if m["layer"] == layer) for layer in ("lib", "lib/hub", "router", "model")},
        "modules": modules,
    }


def write_markdown(data: dict) -> None:
    layers = data["layers"]
    lines = [
        "# MERIS — Module Inventory (informational snapshot)",
        "",
        f"Generated from `main@{data['generated_from'].split('@')[-1]}` by `scripts/inventory_modules.py`.",
        "",
        f"**Modules observed:** {data['module_count']}",
        f"**Layers:** lib {layers['lib']} · lib/hub {layers['lib/hub']} · routers {layers['router']} · models {layers['model']}",
        "",
        "This is a descriptive snapshot for navigation and coverage review. The module",
        "count is **not** a target, requirement or change-control gate; modules may be",
        "added, removed or renamed as the product evolves. Refresh the snapshot with",
        "`python scripts/inventory_modules.py --write` when convenient.",
        "",
        "| # | Module | Layer | Summary | Public API | Tests |",
        "|---:|---|---|---|---|---|",
    ]
    for i, m in enumerate(data["modules"], start=1):
        public = len(m["classes"]) + len(m["functions"])
        tests = ", ".join(Path(t).name for t in m["tests"]) or "—"
        summary = (m["summary"] or "—").replace("|", "\\|")
        if len(summary) > 110:
            summary = summary[:107] + "..."
        lines.append(f"| {i} | `{m['path']}` | {m['layer']} | {summary} | {public} | {tests} |")

    lines += [
        "",
        "## Machine-readable snapshot",
        "",
        "`docs/modules.json` holds the same data plus public symbol names, endpoints,",
        "reverse dependencies (`required_by`) and test mappings.",
    ]
    MARKDOWN.parent.mkdir(parents=True, exist_ok=True)
    MARKDOWN.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="MERIS informational module inventory")
    parser.add_argument("--write", action="store_true", help="write docs/modules.json and docs/MODULES.md")
    args = parser.parse_args()
    if not args.write:
        parser.print_help()
        return 2

    data = build()
    BASELINE.parent.mkdir(parents=True, exist_ok=True)
    BASELINE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_markdown(data)
    print(f"WROTE {BASELINE.relative_to(ROOT)} ({data['module_count']} modules)")
    print(f"WROTE {MARKDOWN.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
