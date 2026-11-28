"""FastAPI dependencies for query parsing and service injection."""
from __future__ import annotations
from typing import Annotated
from fastapi import HTTPException, Query
from app.schemas.common import BBox
from app.services.scene_service import SceneService
from app.services.simulation_service import SimulationService
from app.services.tile_service import TileService


def parse_bbox(
    bbox: Annotated[
        list[float] | None,
        Query(description="Four local-metre values: minX,minY,maxX,maxY"),
    ] = None
) -> BBox | None:
    """Parses and validates spatial bounding box query parameters."""
    if bbox is None:
        return None
    try:
        return BBox.from_list(bbox)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


def get_tile_service() -> TileService:
    return TileService()


def get_scene_service() -> SceneService:
    return SceneService()


def get_simulation_service() -> SimulationService:
    return SimulationService()

