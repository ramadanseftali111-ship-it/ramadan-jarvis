"""Desktop-only wiring, applied by desktop/core/jarvis_core.py before the server starts.

Never imported by the cloud deployment. Keeps server.py untouched: the API stays on api_router,
the built React app is served from the same 127.0.0.1 origin so relative /api calls keep working.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

LOOPBACK_HOSTS = ["127.0.0.1", "localhost"]


def restrict_hosts(app: FastAPI) -> None:
    """Blocks DNS-rebinding: a web page whose domain resolves to 127.0.0.1 still sends its own Host header."""
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOOPBACK_HOSTS)


def attach_frontend(app: FastAPI, dist: Path) -> None:
    dist = dist.resolve()
    index = dist / "index.html"
    if not index.is_file():
        raise FileNotFoundError(f"frontend build not found: {index}")
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Bulunamadı")
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
