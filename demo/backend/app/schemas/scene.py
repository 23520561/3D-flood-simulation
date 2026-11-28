"""Schemas for urban 3D scene, buildings, terrain, and drainage networks."""
from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field


class OriginUtm(BaseModel):
    x: float
    y: float
    epsg: int = 25832


class ExtentModel(BaseModel):
    width: float
    height: float


class CellModel(BaseModel):
    id: str
    x: float
    z: float
    width: float
    depth: float
    ground: float


class TerrainGridModel(BaseModel):
    cols: int
    rows: int
    cell_w: float
    cell_h: float
    origin_x: float = 0.0
    origin_z: float = 0.0
    heights: list[float | None] = Field(default_factory=list)


class TerrainTinModel(BaseModel):
    vertices: list[float] = Field(default_factory=list)
    triangles: list[int] = Field(default_factory=list)


class BuildingModel(BaseModel):
    id: int | str
    cell_id: str | None = None
    usage: str = "RESIDENTIAL"
    base: float = 0.0
    height: float
    x: float
    z: float
    width: float
    depth: float
    roof_type: str | None = None
    height_source: str | None = None
    eave_height: float | None = None
    ridge_height: float | None = None


class DrainageNodeModel(BaseModel):
    id: str
    type: str
    x: float
    z: float
    elevation: float
    z_rim: float | None = None
    z_invert: float | None = None


class DrainageConduitModel(BaseModel):
    id: str
    start_node_id: str
    end_node_id: str
    length: float
    diameter: float
    width: float | None = None
    roughness_n: float | None = None
    shape: str = "CIRCULAR"
    points: list[list[float]] = Field(default_factory=list)


class ScenarioItemModel(BaseModel):
    id: str
    name: str
    subtitle: str
    return_period: int | None = None
    tide_regime: str | None = None
    total_steps: int | None = None
    peak_step: int | None = None
    is_demo: bool = False
    is_extrapolated: bool = False


class SceneResponse(BaseModel):
    mode: str = "demo"
    origin_utm: OriginUtm
    extent: ExtentModel
    cells: list[CellModel] = Field(default_factory=list)
    terrain_grid: TerrainGridModel | None = None
    terrain_tin: TerrainTinModel | None = None
    buildings: list[BuildingModel] = Field(default_factory=list)
    nodes: list[DrainageNodeModel] = Field(default_factory=list)
    conduits: list[DrainageConduitModel] = Field(default_factory=list)
    roads: list[Any] = Field(default_factory=list)
    scenarios: list[ScenarioItemModel] = Field(default_factory=list)
    max_step: int = 24
    step_minutes: int = 10
    notice: str = ""
    tileset_url: str | None = None

