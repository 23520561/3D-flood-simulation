"""FastAPI app: Layer 2 REST API + OGC 3D Tiles server."""
from __future__ import annotations
import logging
import sys
import threading
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.core.database import configured, init_db_pool, close_db_pool
from app.api.v1.router import api_v1_router
from app.services.scene_service import SceneService

log = logging.getLogger("uvicorn.error")


def _warm_scene_cache() -> None:
    """Pre-warms the scene cache in a background thread so initial browser loads hit RAM."""
    try:
        SceneService().get_scene()
        log.info("Background scene cache warm-up completed.")
    except Exception as exc:
        log.warning("Background scene cache warm-up skipped: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: initialize database pool and warm read-only scene cache in background
    init_db_pool()
    if configured() and "unittest" not in sys.modules:
        threading.Thread(target=_warm_scene_cache, name="scene-warmup", daemon=True).start()
    yield
    # Shutdown: close active connection pool
    close_db_pool()


app = FastAPI(
    title=settings.title,
    version=settings.version,
    description=settings.description,
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
)

app.add_middleware(GZipMiddleware, minimum_size=1000)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_tiles_cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/tiles/") and response.status_code == 200:
        if request.url.path.endswith("tileset.json"):
            response.headers["Cache-Control"] = "no-cache"
        else:
            response.headers.setdefault("Cache-Control", "public, max-age=3600")
    return response


# Ensure tiles directory exists before mounting static files (safe in Docker/fresh clones)
settings.tiles_dir.mkdir(parents=True, exist_ok=True)
app.mount("/tiles", StaticFiles(directory=settings.tiles_dir), name="tiles")

# API v1 routes & backward-compatible /api alias for existing frontend
app.include_router(api_v1_router, prefix=settings.api_v1_prefix)
app.include_router(api_v1_router, prefix="/api")


@app.get("/", include_in_schema=False)
def index():
    return "Ok"
