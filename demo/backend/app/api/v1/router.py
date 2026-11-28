"""Master API v1 router consolidating all sub-domain routers."""
from fastapi import APIRouter
from app.api.v1.health import router as health_router
from app.api.v1.scene import router as scene_router
from app.api.v1.scenarios import router as scenarios_router
from app.api.v1.tiles import router as tiles_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(scene_router)
api_v1_router.include_router(scenarios_router)
api_v1_router.include_router(tiles_router)

