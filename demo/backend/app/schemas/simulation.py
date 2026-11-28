"""Schemas for simulation scenarios, timesteps, and water depth states."""
from __future__ import annotations
from pydantic import BaseModel, Field


class ScenarioDetailModel(BaseModel):
    id: str
    name: str
    subtitle: str
    return_period: int | None = None
    tide_regime: str | None = None
    total_steps: int = 60
    dt_seconds: int = 60
    start_time: str | None = None
    description: str | None = None
    peak_step: int | None = None
    is_demo: bool = False
    is_extrapolated: bool = False


class ScenarioListResponse(BaseModel):
    scenarios: list[ScenarioDetailModel] = Field(default_factory=list)


class TimestepModel(BaseModel):

    step: int
    minute: int | None = None
    timestep_id: int | None = None
    sim_time: str | None = None


class TimestepsResponse(BaseModel):
    scenario_id: str
    timesteps: list[TimestepModel] = Field(default_factory=list)


class CellWaterStateModel(BaseModel):
    cell_id: str
    depth: float
    water_surface_z: float | None = None
    velocity_u: float | None = 0.0
    velocity_v: float | None = 0.0


class FloodStatsModel(BaseModel):
    max_depth: float = 0.0
    average_depth: float = 0.0
    flooded_cells: int = 0
    flooded_area_m2: float | None = None
    flood_volume_m3: float | None = None


class SimulationStateResponse(BaseModel):
    scenario_id: str
    step: int
    minutes: int = 0
    source: str = "no-data"
    cells: list[CellWaterStateModel] = Field(default_factory=list)
    stats: FloodStatsModel = Field(default_factory=FloodStatsModel)


class ConduitFlowStateModel(BaseModel):
    conduit_id: str
    flow_rate: float
    depth: float
    capacity_ratio: float
    velocity: float
    diameter: float | None = None
    fill_ratio: float = 0.0
    is_surcharged: bool = False
    is_flow_surcharged: bool = False
    is_full_backwater: bool = False
    pipe_status: str = "NORMAL"


class PipeFlowStatsModel(BaseModel):
    total_pipes: int = 0
    surcharged_pipes: int = 0
    flow_surcharged_pipes: int = 0
    backwater_full_pipes: int = 0
    max_capacity_ratio: float = 0.0
    max_flow_rate: float = 0.0


class ConduitFlowResponse(BaseModel):
    scenario_id: str
    step: int
    timestep_id: int | None = None
    source: str = "no-data"
    conduits: list[ConduitFlowStateModel] = Field(default_factory=list)
    stats: PipeFlowStatsModel = Field(default_factory=PipeFlowStatsModel)


class StructuralLossModel(BaseModel):
    structure_id: str
    usage_category: str | None = None
    submerged_depth: float
    damage_index: float
    base_elevation: float | None = None
    water_surface_z: float | None = None
    cell_id: str | None = None



class DamageStatsModel(BaseModel):
    total_structures_evaluated: int = 0
    submerged_structures: int = 0
    average_damage_index: float = 0.0
    max_submerged_depth: float = 0.0
    critical_facilities_at_risk: int = 0


class StructuralLossResponse(BaseModel):
    scenario_id: str
    step: int
    timestep_id: int | None = None
    source: str = "no-data"
    structures: list[StructuralLossModel] = Field(default_factory=list)
    stats: DamageStatsModel = Field(default_factory=DamageStatsModel)


class DrainageNodeStateModel(BaseModel):
    node_id: str
    head: float
    surcharge: float
    inflow: float
    is_surcharged: bool = False


class DrainageNodeStatsModel(BaseModel):
    total_nodes: int = 0
    surcharged_nodes: int = 0
    max_head: float = 0.0
    max_surcharge: float = 0.0
    max_inflow: float = 0.0


class DrainageNodeFlowResponse(BaseModel):
    scenario_id: str
    step: int
    timestep_id: int | None = None
    source: str = "no-data"
    nodes: list[DrainageNodeStateModel] = Field(default_factory=list)
    stats: DrainageNodeStatsModel = Field(default_factory=DrainageNodeStatsModel)


class BasinFloodSummaryItem(BaseModel):
    basin_id: str
    basin_name: str
    basin_area_m2: float = 0.0
    total_buildings: int = 0
    flooded_cell_count: int = 0
    flooded_area_m2: float = 0.0
    flood_water_volume_m3: float = 0.0
    max_cell_depth_m: float = 0.0
    flooded_building_count: int = 0
    critical_buildings_at_risk: int = 0
    max_submerged_depth_m: float = 0.0
    avg_damage_index: float = 0.0


class BasinFloodSummaryResponse(BaseModel):
    scenario_id: str
    source: str = "no-data"
    basins: list[BasinFloodSummaryItem] = Field(default_factory=list)


class ConduitProximityItem(BaseModel):
    conduit_id: str
    start_node_id: str
    end_node_id: str
    shape_type: str | None = None
    diameter_m: float | None = None
    max_capacity_ratio: float | None = None
    is_surcharged: bool = False
    structure_id: str
    usage_category: str | None = None
    distance_2d_m: float
    distance_3d_m: float
    direct_3d_intersects: bool = False
    corridor_3d_intersects: bool = False


class ConduitProximityStats(BaseModel):
    buffer_m: float
    total_pairs: int = 0
    unique_structures: int = 0
    surcharged_pairs: int = 0
    direct_3d_intersections: int = 0


class ConduitProximityResponse(BaseModel):
    scenario_id: str
    source: str = "no-data"
    pairs: list[ConduitProximityItem] = Field(default_factory=list)
    stats: ConduitProximityStats


class FloodBufferExposureItem(BaseModel):
    structure_id: str
    cell_id: str | None = None
    usage_category: str | None = None
    base_elevation: float
    nearest_flood_distance_m: float
    max_nearby_flood_depth_m: float
    max_submerged_depth_m: float = 0.0
    max_damage_index: float = 0.0
    is_directly_flooded: bool = False
    exposure_tier: str


class FloodBufferExposureStats(BaseModel):
    buffer_m: float
    depth_threshold_m: float
    total_exposed_structures: int = 0
    directly_flooded_structures: int = 0
    buffer_only_risk_structures: int = 0


class FloodBufferExposureResponse(BaseModel):
    scenario_id: str
    source: str = "no-data"
    structures: list[FloodBufferExposureItem] = Field(default_factory=list)
    stats: FloodBufferExposureStats


class Building3DMetricsItem(BaseModel):
    structure_id: str
    cell_id: str | None = None
    usage_category: str | None = None
    base_elevation: float
    height: float
    eave_height: float | None = None
    ridge_height: float | None = None
    roof_type: str | None = None
    height_source: str | None = None
    footprint_area_m2: float
    surface_area_3d_m2: float | None = None
    lod1_volume_m3: float | None = None
    solid_volume_m3: float | None = None
    is_closed_solid: bool = True
    has_valid_outward_orientation: bool = True


class Building3DMetricsStats(BaseModel):
    total_buildings: int = 0
    total_matching_buildings: int = 0
    limit: int = 50
    offset: int = 0
    closed_solids: int = 0
    valid_outward_solids: int = 0
    total_footprint_area_m2: float = 0.0
    total_lod1_volume_m3: float = 0.0
    total_solid_volume_m3: float = 0.0


class Building3DMetricsResponse(BaseModel):
    source: str = "no-data"
    buildings: list[Building3DMetricsItem] = Field(default_factory=list)
    stats: Building3DMetricsStats = Field(default_factory=Building3DMetricsStats)



