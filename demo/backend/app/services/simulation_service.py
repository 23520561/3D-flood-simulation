"""Service managing flood simulation timesteps and water state calculations."""
from __future__ import annotations
import logging
import threading
import time
from typing import Any
from fastapi import HTTPException
from app.core.database import configured
from app.repositories import postgis_repo, demo_repo
from app.schemas.common import BBox
from app.services import extreme_scenarios
from app.services.scene_service import SceneService

log = logging.getLogger("uvicorn.error")

_SCENARIOS_CACHE_TTL_SEC = 600.0
_scenarios_cache: tuple[float, list[dict[str, Any]]] | None = None
_scenarios_cache_lock = threading.Lock()


class SimulationService:
    def __init__(self, scene_service: SceneService | None = None):
        self.scene_service = scene_service or SceneService()

    def _should_use_extreme_fallback(self, scenario_id: str) -> bool:
        """Uses extreme_scenarios extrapolation only if scenario_id is not stored as a real SWMM run in PostGIS."""
        if not extreme_scenarios.is_extreme_scenario(scenario_id):
            return False
        scenarios_list = self.list_scenarios().get("scenarios", [])
        for sc in scenarios_list:
            if sc.get("id") == scenario_id:
                return bool(sc.get("is_extrapolated", False))
        return True

    def list_scenarios(self) -> dict[str, Any]:
        """Returns all available scenarios in database (cached 10m), falling back to demo scenarios."""
        global _scenarios_cache
        if configured():
            now = time.monotonic()
            with _scenarios_cache_lock:
                if _scenarios_cache and (now - _scenarios_cache[0]) < _SCENARIOS_CACHE_TTL_SEC:
                    return {"scenarios": list(_scenarios_cache[1])}
            try:
                db_scenarios = postgis_repo.read_scenarios()
                if db_scenarios:
                    db_ids = {s.get("id") for s in db_scenarios}
                    if extreme_scenarios.BASE_SCENARIO_ID in db_ids:
                        missing_ext_ids = [
                            sid for sid in extreme_scenarios.EXTREME_CONFIGS
                            if sid not in db_ids
                        ]
                        if missing_ext_ids:
                            missing_ext = [
                                item for item in extreme_scenarios.list_extreme_scenario_items()
                                if item["id"] in missing_ext_ids
                            ]
                            db_scenarios = [*db_scenarios, *missing_ext]
                    with _scenarios_cache_lock:
                        _scenarios_cache = (time.monotonic(), list(db_scenarios))
                    return {"scenarios": db_scenarios}
            except Exception as e:
                log.warning("Cannot read scenarios from database: %s", e)

        # Fallback to demo scenarios
        demo_list = [
            {
                "id": s["id"],
                "name": s["name"],
                "subtitle": s["subtitle"],
                "return_period": 10 if "MODERATE" in s["id"] else (50 if "HEAVY" in s["id"] else 100),
                "tide_regime": "Normal" if "TIDE" not in s["id"] else "High Tide",
                "total_steps": s.get("max_step", 24) + 1,
                "dt_seconds": 600,
                "start_time": "2012-06-29 04:00:00",
                "description": s["subtitle"],
                "peak_step": 12,
                "is_demo": True,
                "is_extrapolated": False,
            }
            for s in demo_repo.SCENARIOS
        ]
        return {"scenarios": demo_list}

    def _ensure_known_scenario(self, scenario_id: str) -> None:
        if scenario_id == "NO_SCENARIO":
            return
        if scenario_id.startswith("DEMO_"):
            valid_demo = {s["id"] for s in demo_repo.SCENARIOS}
            if scenario_id not in valid_demo:
                raise HTTPException(status_code=404, detail=f"Unknown demo scenario '{scenario_id}'")
            return
        if configured():
            known_ids = {s.get("id") for s in self.list_scenarios().get("scenarios", [])}
            if known_ids and scenario_id not in known_ids:
                raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found")

    def get_timesteps(self, scenario_id: str) -> dict[str, Any]:
        """Returns available timesteps for a given scenario."""
        self._ensure_known_scenario(scenario_id)
        if scenario_id.startswith("DEMO_"):
            return {
                "scenario_id": scenario_id,
                "timesteps": [{"step": i, "minute": i * 10} for i in range(25)],
            }
        if not configured():
            return {"scenario_id": scenario_id, "timesteps": []}
        try:
            if self._should_use_extreme_fallback(scenario_id):
                steps = extreme_scenarios.get_extreme_timesteps(scenario_id)
            else:
                steps = postgis_repo.read_scenario_steps(scenario_id)
            return {"scenario_id": scenario_id, "timesteps": steps}
        except Exception as e:
            log.warning("Cannot read simulation timesteps: %s", e)
            raise HTTPException(status_code=503, detail="Cannot read simulation timesteps")

    def get_water_state(self, scenario_id: str, step: int = 0, bbox: BBox | None = None) -> dict[str, Any]:
        """Calculates or reads water depth and flood velocity for a timestep and viewport."""
        self._ensure_known_scenario(scenario_id)
        if scenario_id.startswith("DEMO_"):
            valid_scenarios = {s["id"] for s in demo_repo.SCENARIOS}
            if scenario_id not in valid_scenarios:
                raise HTTPException(status_code=404, detail="Unknown demo scenario")

            selected_cells: set[str] | None = None
            if bbox is not None:
                xmin, ymin, xmax, ymax = bbox.as_tuple()
                demo_scene_data = demo_repo.get_demo_scene()
                selected_cells = {
                    c["id"] for c in demo_scene_data["cells"]
                    if c["x"] < xmax and c["x"] + c["width"] > xmin and c["z"] < ymax and c["z"] + c["depth"] > ymin
                }
            return demo_repo.get_demo_state(scenario_id, step, selected_cells)

        if scenario_id == "NO_SCENARIO":
            return {
                "scenario_id": scenario_id,
                "step": step,
                "minutes": 0,
                "source": "no-data",
                "cells": [],
                "stats": {"max_depth": 0.0, "average_depth": 0.0, "flooded_cells": 0, "flooded_area_m2": 0.0},
            }

        if not configured():
            raise HTTPException(status_code=503, detail="DATABASE_URL is not configured")

        try:
            bb_tuple = bbox.as_tuple() if bbox else None
            if self._should_use_extreme_fallback(scenario_id):
                selected_cell_ids: list[str] | None = None
                if bbox is not None:
                    real_scene = self.scene_service.get_scene(bbox)
                    selected_cell_ids = [c["id"] for c in real_scene.get("cells", [])] if real_scene else []
                return extreme_scenarios.get_extreme_water_state(scenario_id, step, selected_cell_ids)
            return postgis_repo.read_water_state(scenario_id, step, bbox=bb_tuple)
        except HTTPException:
            raise
        except Exception as e:
            log.warning("Error reading water data from PostGIS: %s", e)
            raise HTTPException(status_code=503, detail="Cannot read water data from PostGIS")

    def get_pipe_flow_state(self, scenario_id: str, step: int = 0, bbox: BBox | None = None) -> dict[str, Any]:
        """Reads pipe flow rates and capacity ratios for the specified scenario timestep."""
        self._ensure_known_scenario(scenario_id)
        if scenario_id.startswith("DEMO_") or scenario_id == "NO_SCENARIO":
            return {
                "scenario_id": scenario_id,
                "step": step,
                "source": "demo-mock",
                "conduits": [],
                "stats": {
                    "total_pipes": 0,
                    "surcharged_pipes": 0,
                    "flow_surcharged_pipes": 0,
                    "backwater_full_pipes": 0,
                    "max_capacity_ratio": 0.0,
                    "max_flow_rate": 0.0,
                },
            }

        if not configured():
            raise HTTPException(status_code=503, detail="DATABASE_URL is not configured")

        try:
            bb_tuple = bbox.as_tuple() if bbox else None
            if self._should_use_extreme_fallback(scenario_id):
                selected_conduit_ids: list[str] | None = None
                if bbox is not None:
                    real_scene, _ = self.scene_service._try_real_scene(bbox)
                    selected_conduit_ids = [c["id"] for c in real_scene.get("conduits", [])] if real_scene else []
                return extreme_scenarios.get_extreme_pipe_flow_state(scenario_id, step, selected_conduit_ids)
            return postgis_repo.read_conduit_flow_state(scenario_id, step, bbox=bb_tuple)
        except HTTPException:
            raise
        except Exception as e:
            log.warning("Error reading pipe flow data from PostGIS: %s", e)
            raise HTTPException(status_code=503, detail="Cannot read pipe flow data from PostGIS")

    def get_building_damage_state(self, scenario_id: str, step: int = 0, bbox: BBox | None = None) -> dict[str, Any]:
        """Reads building submersion depth and damage index for the specified scenario timestep."""
        self._ensure_known_scenario(scenario_id)
        if scenario_id.startswith("DEMO_") or scenario_id == "NO_SCENARIO":
            return {
                "scenario_id": scenario_id,
                "step": step,
                "source": "demo-mock",
                "structures": [],
                "stats": {
                    "total_structures_evaluated": 0,
                    "submerged_structures": 0,
                    "average_damage_index": 0.0,
                    "max_submerged_depth": 0.0,
                    "critical_facilities_at_risk": 0,
                },
            }

        if not configured():
            raise HTTPException(status_code=503, detail="DATABASE_URL is not configured")

        try:
            bb_tuple = bbox.as_tuple() if bbox else None
            if self._should_use_extreme_fallback(scenario_id):
                selected_structure_ids: list[str] | None = None
                if bbox is not None:
                    real_scene, _ = self.scene_service._try_real_scene(bbox)
                    selected_structure_ids = [s["id"] for s in real_scene.get("buildings", [])] if real_scene else []
                return extreme_scenarios.get_extreme_building_damage_state(scenario_id, step, selected_structure_ids)
            return postgis_repo.read_structural_loss_state(scenario_id, step, bbox=bb_tuple)
        except HTTPException:
            raise
        except Exception as e:
            log.warning("Error reading building damage data from PostGIS: %s", e)
            raise HTTPException(status_code=503, detail="Cannot read building damage data from PostGIS")

    def get_node_flow_state(self, scenario_id: str, step: int = 0, bbox: BBox | None = None) -> dict[str, Any]:
        """Reads drainage node / manhole head, surcharge and inflow for the specified scenario timestep."""
        self._ensure_known_scenario(scenario_id)
        if scenario_id.startswith("DEMO_") or scenario_id == "NO_SCENARIO":
            return {
                "scenario_id": scenario_id,
                "step": step,
                "source": "demo-mock",
                "nodes": [],
                "stats": {
                    "total_nodes": 0,
                    "surcharged_nodes": 0,
                    "max_head": 0.0,
                    "max_surcharge": 0.0,
                    "max_inflow": 0.0,
                },
            }

        if not configured():
            raise HTTPException(status_code=503, detail="DATABASE_URL is not configured")

        try:
            bb_tuple = bbox.as_tuple() if bbox else None
            if self._should_use_extreme_fallback(scenario_id):
                selected_node_ids: list[str] | None = None
                if bbox is not None:
                    real_scene, _ = self.scene_service._try_real_scene(bbox)
                    selected_node_ids = [n["id"] for n in real_scene.get("nodes", [])] if real_scene else []
                return extreme_scenarios.get_extreme_node_flow_state(scenario_id, step, selected_node_ids)
            return postgis_repo.read_node_flow_state(scenario_id, step, bbox=bb_tuple)
        except HTTPException:
            raise
        except Exception as e:
            log.warning("Error reading node flow data from PostGIS: %s", e)
            raise HTTPException(status_code=503, detail="Cannot read node flow data from PostGIS")

    def get_building_3d_metrics(
        self,
        bbox: BBox | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Reads 3D building volume and SFCGAL orientation metrics."""
        if not configured():
            return {
                "source": "demo-mock",
                "buildings": [],
                "stats": {
                    "total_buildings": 0,
                    "closed_solids": 0,
                    "valid_outward_solids": 0,
                    "total_footprint_area_m2": 0.0,
                    "total_solid_volume_m3": 0.0,
                },
            }
        try:
            bb_tuple = bbox.as_tuple() if bbox else None
            return postgis_repo.read_building_3d_metrics(bb_tuple, limit=limit, offset=offset)
        except HTTPException:
            raise
        except Exception as e:
            log.warning("Error reading 3D building metrics from PostGIS: %s", e)
            raise HTTPException(status_code=503, detail="Cannot read 3D building metrics from PostGIS")

    def get_basin_flood_summary(self, scenario_id: str, bbox: BBox | None = None) -> dict[str, Any]:
        """Reads basin-level flood cell, building, and water volume summaries."""
        if scenario_id.startswith("DEMO_") or scenario_id == "NO_SCENARIO":
            return {"scenario_id": scenario_id, "source": "demo-mock", "basins": []}
        if not configured():
            raise HTTPException(status_code=503, detail="DATABASE_URL is not configured")
        try:
            bb_tuple = bbox.as_tuple() if bbox else None
            if self._should_use_extreme_fallback(scenario_id):
                res = postgis_repo.read_basin_flood_summary(extreme_scenarios.BASE_SCENARIO_ID, bb_tuple)
                res["scenario_id"] = scenario_id
                res["source"] = "postgis-extrapolated" if res.get("basins") else res.get("source", "no-data")
                return res
            return postgis_repo.read_basin_flood_summary(scenario_id, bb_tuple)
        except HTTPException:
            raise
        except Exception as e:
            log.warning("Error reading basin flood summary from PostGIS: %s", e)
            raise HTTPException(status_code=503, detail="Cannot read basin flood summary from PostGIS")

    def get_conduit_building_proximity(
        self,
        scenario_id: str,
        buffer_m: float = 5.0,
        only_surcharged: bool = False,
        bbox: BBox | None = None,
    ) -> dict[str, Any]:
        """Evaluates 3D conduit-to-building proximity and intersection corridors."""
        if scenario_id.startswith("DEMO_") or scenario_id == "NO_SCENARIO":
            return {
                "scenario_id": scenario_id,
                "source": "demo-mock",
                "pairs": [],
                "stats": {
                    "buffer_m": buffer_m,
                    "total_pairs": 0,
                    "unique_structures": 0,
                    "surcharged_pairs": 0,
                    "direct_3d_intersections": 0,
                },
            }
        if not configured():
            raise HTTPException(status_code=503, detail="DATABASE_URL is not configured")
        try:
            bb_tuple = bbox.as_tuple() if bbox else None
            if self._should_use_extreme_fallback(scenario_id):
                res = postgis_repo.read_conduit_building_proximity(extreme_scenarios.BASE_SCENARIO_ID, buffer_m, only_surcharged, bb_tuple)
                res["scenario_id"] = scenario_id
                res["source"] = "postgis-extrapolated" if res.get("pairs") else res.get("source", "no-data")
                return res
            return postgis_repo.read_conduit_building_proximity(scenario_id, buffer_m, only_surcharged, bb_tuple)
        except HTTPException:
            raise
        except Exception as e:
            log.warning("Error reading conduit proximity analysis from PostGIS: %s", e)
            raise HTTPException(status_code=503, detail="Cannot read conduit proximity analysis from PostGIS")

    def get_flood_buffer_exposure(
        self,
        scenario_id: str,
        buffer_m: float = 10.0,
        depth_threshold: float = 0.10,
        bbox: BBox | None = None,
    ) -> dict[str, Any]:
        """Evaluates structures falling inside an ST_Buffer hazard zone around flooded cells."""
        if scenario_id.startswith("DEMO_") or scenario_id == "NO_SCENARIO":
            return {
                "scenario_id": scenario_id,
                "source": "demo-mock",
                "structures": [],
                "stats": {
                    "buffer_m": buffer_m,
                    "depth_threshold_m": depth_threshold,
                    "total_exposed_structures": 0,
                    "directly_flooded_structures": 0,
                    "buffer_only_risk_structures": 0,
                },
            }
        if not configured():
            raise HTTPException(status_code=503, detail="DATABASE_URL is not configured")
        try:
            bb_tuple = bbox.as_tuple() if bbox else None
            if self._should_use_extreme_fallback(scenario_id):
                res = postgis_repo.read_flood_buffer_exposure(extreme_scenarios.BASE_SCENARIO_ID, buffer_m, depth_threshold, bb_tuple)
                res["scenario_id"] = scenario_id
                res["source"] = "postgis-extrapolated" if res.get("structures") else res.get("source", "no-data")
                return res
            return postgis_repo.read_flood_buffer_exposure(scenario_id, buffer_m, depth_threshold, bb_tuple)
        except HTTPException:
            raise
        except Exception as e:
            log.warning("Error reading flood buffer exposure from PostGIS: %s", e)
            raise HTTPException(status_code=503, detail="Cannot read flood buffer exposure from PostGIS")



