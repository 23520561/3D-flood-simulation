"""3D Scene and urban terrain footprint endpoints."""
from typing import Annotated
from fastapi import APIRouter, Depends, Query
from app.api.deps import parse_bbox, get_scene_service, get_simulation_service
from app.schemas.common import BBox
from app.schemas.scene import SceneResponse
from app.schemas.simulation import Building3DMetricsResponse
from app.services.scene_service import SceneService
from app.services.simulation_service import SimulationService

router = APIRouter(tags=["Scene"])


@router.get("/scene", response_model=SceneResponse)
def get_scene(
    bbox: BBox | None = Depends(parse_bbox),
    scene_service: SceneService = Depends(get_scene_service),
) -> SceneResponse:
    """Returns urban scene geometry, terrain cells, structures, and drainage network."""
    return scene_service.get_scene(bbox)


@router.get("/scene/buildings/metrics", response_model=Building3DMetricsResponse)
def get_building_3d_metrics(
    bbox: BBox | None = Depends(parse_bbox),
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    simulation_service: SimulationService = Depends(get_simulation_service),
) -> Building3DMetricsResponse:
    """Returns paginated SFCGAL 3D building analytics (limit<=500, offset>=0).
    Not used by frontend picking/damage styling; requires mv_building_3d_metrics on complex geometries to avoid 5s timeout.
    """
    return simulation_service.get_building_3d_metrics(bbox, limit=limit, offset=offset)


