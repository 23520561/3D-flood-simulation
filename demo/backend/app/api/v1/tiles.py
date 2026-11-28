"""OGC 3D Tiles status and generation endpoints."""
from fastapi import APIRouter, BackgroundTasks, Depends
from app.api.deps import get_tile_service
from app.services.tile_service import TileService

router = APIRouter(prefix="/tiles", tags=["3D Tiles"])


@router.get("/status")
def get_tiles_status(
    tile_service: TileService = Depends(get_tile_service),
) -> dict:
    """Returns whether 3D tiles are ready, missing, or currently being generated."""
    return tile_service.get_status()


@router.post("/generate", status_code=202)
def trigger_tile_generation(
    background_tasks: BackgroundTasks,
    tile_service: TileService = Depends(get_tile_service),
) -> dict:
    """Triggers asynchronous OGC 3D Tiles generation in a background worker."""
    status = tile_service.get_status()
    if status["generating"]:
        return {"status": "in_progress", "message": "Tile generation is already running in background."}

    background_tasks.add_task(tile_service.generate_tiles_task)
    return {"status": "accepted", "message": "3D tiles generation started in background."}

