"""Simulation scenario timesteps and water depth state endpoints."""
from typing import Annotated
from fastapi import APIRouter, Depends, Query
from app.api.deps import parse_bbox, get_simulation_service
from app.schemas.common import BBox
from app.schemas.simulation import (
    ScenarioListResponse,
    TimestepsResponse,
    SimulationStateResponse,
    ConduitFlowResponse,
    StructuralLossResponse,
    DrainageNodeFlowResponse,
    BasinFloodSummaryResponse,
    ConduitProximityResponse,
    FloodBufferExposureResponse,
)
from app.services.simulation_service import SimulationService

router = APIRouter(tags=["Simulation"])


@router.get("/scenarios", response_model=ScenarioListResponse)
def get_scenarios(
    simulation_service: SimulationService = Depends(get_simulation_service),
) -> ScenarioListResponse:
    """Returns all available flood simulation scenarios with metadata."""
    return simulation_service.list_scenarios()


@router.get("/scenarios/{scenario_id}/timesteps", response_model=TimestepsResponse)
def get_scenario_timesteps(
    scenario_id: str,
    simulation_service: SimulationService = Depends(get_simulation_service),
) -> TimestepsResponse:
    """Returns available simulation timesteps for the specified scenario."""
    return simulation_service.get_timesteps(scenario_id)


@router.get("/state", response_model=SimulationStateResponse)
def get_simulation_state(
    scenario_id: str,
    step: Annotated[int, Query(ge=0, le=100000)] = 0,
    bbox: BBox | None = Depends(parse_bbox),
    simulation_service: SimulationService = Depends(get_simulation_service),
) -> SimulationStateResponse:
    """Returns flood water depth and velocity field for a scenario timestep."""
    return simulation_service.get_water_state(scenario_id, step, bbox)


@router.get("/scenarios/{scenario_id}/pipes", response_model=ConduitFlowResponse)
def get_pipe_flow_state(
    scenario_id: str,
    step: Annotated[int, Query(ge=0, le=100000)] = 0,
    bbox: BBox | None = Depends(parse_bbox),
    simulation_service: SimulationService = Depends(get_simulation_service),
) -> ConduitFlowResponse:
    """Returns subsurface conduit flow rates and surcharge indicators for a timestep."""
    return simulation_service.get_pipe_flow_state(scenario_id, step, bbox)


@router.get("/scenarios/{scenario_id}/damage", response_model=StructuralLossResponse)
def get_building_damage_state(
    scenario_id: str,
    step: Annotated[int, Query(ge=0, le=100000)] = 0,
    bbox: BBox | None = Depends(parse_bbox),
    simulation_service: SimulationService = Depends(get_simulation_service),
) -> StructuralLossResponse:
    """Returns structural building inundation depths and vulnerability damage scores."""
    return simulation_service.get_building_damage_state(scenario_id, step, bbox)


@router.get("/scenarios/{scenario_id}/nodes", response_model=DrainageNodeFlowResponse)
def get_node_flow_state(
    scenario_id: str,
    step: Annotated[int, Query(ge=0, le=100000)] = 0,
    bbox: BBox | None = Depends(parse_bbox),
    simulation_service: SimulationService = Depends(get_simulation_service),
) -> DrainageNodeFlowResponse:
    """Returns manhole surcharge, water head, and surface inflow for a timestep."""
    return simulation_service.get_node_flow_state(scenario_id, step, bbox)


@router.get("/scenarios/{scenario_id}/basins", response_model=BasinFloodSummaryResponse)
def get_basin_flood_summary(
    scenario_id: str,
    bbox: BBox | None = Depends(parse_bbox),
    simulation_service: SimulationService = Depends(get_simulation_service),
) -> BasinFloodSummaryResponse:
    """Returns basin-level flooded cell counts, water volume, and impacted buildings."""
    return simulation_service.get_basin_flood_summary(scenario_id, bbox)


@router.get("/scenarios/{scenario_id}/analysis/conduit-proximity", response_model=ConduitProximityResponse)
def get_conduit_building_proximity(
    scenario_id: str,
    buffer_m: Annotated[float, Query(ge=0.5, le=50.0)] = 5.0,
    only_surcharged: bool = False,
    bbox: BBox | None = Depends(parse_bbox),
    simulation_service: SimulationService = Depends(get_simulation_service),
) -> ConduitProximityResponse:
    """Analyzes 3D conduit-to-building proximity and extruded buffer intersection corridors."""
    return simulation_service.get_conduit_building_proximity(scenario_id, buffer_m, only_surcharged, bbox)


@router.get("/scenarios/{scenario_id}/analysis/flood-buffer", response_model=FloodBufferExposureResponse)
def get_flood_buffer_exposure(
    scenario_id: str,
    buffer_m: Annotated[float, Query(ge=1.0, le=100.0)] = 10.0,
    depth_threshold: Annotated[float, Query(ge=0.01, le=5.0)] = 0.10,
    bbox: BBox | None = Depends(parse_bbox),
    simulation_service: SimulationService = Depends(get_simulation_service),
) -> FloodBufferExposureResponse:
    """Analyzes buildings intersecting an ST_Buffer hazard zone around flooded cells."""
    return simulation_service.get_flood_buffer_exposure(scenario_id, buffer_m, depth_threshold, bbox)



