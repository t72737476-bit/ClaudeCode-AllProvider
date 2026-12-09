"""Application entrypoint and single-instance launcher."""

from __future__ import annotations

import asyncio
import fcntl
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from . import __version__
from .admin import router as admin_router
from .config import config_dir, load_config
from .events import events
from .routes import router as v1_router
from .state import state
from .usage import usage

WEB_DIST_ENV = "POCKETCLAUDE_WEB_DIST"


def web_dist() -> Path:
    override = os.environ.get(WEB_DIST_ENV)
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / "web" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    state.start()
    yield
    await state.stop()
    usage.flush()


def create_app() -> FastAPI:
    app = FastAPI(title="PocketClaude", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.include_router(v1_router)
    app.include_router(admin_router)
    return app


app = create_app()


@app.middleware("http")
async def log_requests(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/v1/") or response.status_code >= 400:
        print(f"[proxy] {request.method} {path}{request.url.query and '?' + request.url.query} -> {response.status_code}",
              flush=True)
    return response


@app.get("/healthz")
async def healthz_root():
    cfg = load_config()
    return {"status": "ok", "service": "pocketclaude", "version": __version__,
            "config_version": cfg.get("config_version", 1)}


@app.get("/admin/{path:path}")
@app.head("/admin/{path:path}")
async def admin_spa(path: str):
    base = web_dist()
    candidate = (base / path).resolve()
    if path and candidate.is_file() and str(candidate).startswith(str(base.resolve())):
        return FileResponse(candidate)
    index = base / "index.html"
    if index.is_file():
        return FileResponse(index)
    return JSONResponse(status_code=503, content={"detail": "Admin UI build missing. Run `npm run build` in server/web."})


@app.get("/admin")
@app.head("/admin")
async def admin_index():
    return await admin_spa("")


@app.get("/logos/{name}")
async def logos(name: str):
    candidate = (web_dist().parent / "public" / "logos" / name).resolve()
    if candidate.suffix == ".svg" and candidate.is_file() and str(candidate).startswith(str((web_dist().parent / "public" / "logos").resolve())):
        return FileResponse(candidate, media_type="image/svg+xml")
    return JSONResponse(status_code=404, content={"detail": "not found"})


@app.api_route("/api/hello", methods=["GET", "HEAD"])
async def api_hello():
    return JSONResponse(content={})


@app.api_route("/", methods=["GET", "HEAD"])
async def root():
    index = web_dist() / "index.html"
    if index.is_file():
        return FileResponse(index)
    return JSONResponse(content={"status": "ok", "service": "pocketclaude", "version": __version__})


@app.api_route("/{path:path}", methods=["GET", "HEAD"])
async def web_static(path: str):
    base = web_dist().resolve()
    candidate = (base / path).resolve()
    if candidate.is_file() and str(candidate).startswith(str(base)):
        return FileResponse(candidate)
    return JSONResponse(status_code=404, content={"detail": "not found"})


@app.api_route("/{path:path}", methods=["POST", "PUT", "PATCH", "DELETE"])
async def web_static_write(path: str):
    return JSONResponse(status_code=404, content={"detail": "not found"})


@app.api_route("/{path:path}", methods=["OPTIONS"])
async def web_static_options(path: str):
    from fastapi import Response

    return Response(status_code=204)


def acquire_lock() -> int:
    lock_path = config_dir() / "server.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("PocketClaude server already running (lock held).", file=sys.stderr)
        sys.exit(3)
    os.write(handle, str(os.getpid()).encode())
    return handle


def main() -> None:
    import uvicorn

    cfg = load_config()
    cfg_dir = config_dir()
    cfg_dir.mkdir(parents=True, exist_ok=True)
    acquire_lock()
    host = os.environ.get("POCKETCLAUDE_HOST", cfg.get("host", "127.0.0.1"))
    port = int(os.environ.get("POCKETCLAUDE_PORT", cfg.get("port", 8082)))
    events.add(f"server starting on {host}:{port} v{__version__}")
    uvicorn.run(app, host=host, port=port, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
