"""Service coordinating 3D urban scene data, fallback handling, and spatial bounds."""
from __future__ import annotations
import copy
import logging
import threading
import time
from typing import Any
from app.core.database import configured
from app.repositories import postgis_repo, demo_repo
from app.schemas.common import BBox
from app.services import extreme_scenarios
from app.services.tile_service import TileService

log = logging.getLogger("uvicorn.error")

_SCENE_CACHE_TTL_SEC = 600.0
_SCENE_CACHE_MAX_ENTRIES = 16
_scene_cache: dict[tuple[bool, tuple[float, float, float, float] | None], tuple[float, dict[str, Any]]] = {}
_scene_cache_lock = threading.Lock()


def clear_scene_cache() -> None:
    """Clears the in-memory scene TTL cache."""
    with _scene_cache_lock:
        _scene_cache.clear()


class SceneService:
    def __init__(self, tile_service: TileService | None = None):
        self.tile_service = tile_service or TileService()

    def _try_real_scene(self, bbox: BBox | None) -> tuple[dict[str, Any] | None, str | None]:
        if not configured():
            return None, None
        try:
            bb_tuple = bbox.as_tuple() if bbox else None
            value = postgis_repo.read_scene(bb_tuple)
            return value, None if value else "Database missing elevation_cell: running in synthetic simulation mode."
        except Exception as e:
            # Never log credentials or connection string; keep diagnostic generic.
            log.warning("PostGIS unavailable (%s). Using synthetic scene.", type(e).__name__)
            return None, "Unable to connect or query PostGIS; serving synthetic demo data."

    def _filter_demo(self, scene: dict[str, Any], bbox: BBox | None) -> dict[str, Any]:
        if bbox is None:
            return scene
        xmin, ymin, xmax, ymax = bbox.as_tuple()
        scene["cells"] = [
            c for c in scene["cells"]
            if c["x"] < xmax and c["x"] + c["width"] > xmin and c["z"] < ymax and c["z"] + c["depth"] > ymin
        ]
        scene["terrain_grid"] = None
        scene["buildings"] = [
            b for b in scene["buildings"]
            if b["x"] < xmax and b["x"] + b["width"] > xmin and b["z"] < ymax and b["z"] + b["depth"] > ymin
        ]
        scene["nodes"] = [
            n for n in scene["nodes"]
            if xmin <= n["x"] <= xmax and ymin <= n["z"] <= ymax
        ]
        return scene

    def get_scene(self, bbox: BBox | None = None) -> dict[str, Any]:
        """Fetches scene from PostGIS or falls back gracefully to synthetic demo (with 600s TTL cache)."""
        bb_tuple = bbox.as_tuple() if bbox else None
        cache_key = (configured(), bb_tuple)
        now = time.monotonic()

        with _scene_cache_lock:
            cached = _scene_cache.get(cache_key)
            if cached and (now - cached[0]) < _SCENE_CACHE_TTL_SEC:
                # Shallow copy is safe: routes only mutate top-level tileset_url
                scene_data = dict(cached[1])
                tileset_url = self.tile_service.get_tileset_url()
                if tileset_url:
                    scene_data["tileset_url"] = tileset_url
                else:
                    scene_data.pop("tileset_url", None)
                return scene_data

        real, warning = self._try_real_scene(bbox)
        if real:
            scene_data = real
            existing_sc_ids = {s.get("id") for s in scene_data.get("scenarios", [])}
            has_100yr = extreme_scenarios.BASE_SCENARIO_ID in existing_sc_ids
            missing_ext_ids = [
                sid for sid in extreme_scenarios.EXTREME_CONFIGS
                if sid not in existing_sc_ids
            ]
            if has_100yr and missing_ext_ids:
                missing_extreme = [
                    item for item in extreme_scenarios.list_extreme_scenario_items()
                    if item["id"] in missing_ext_ids
                ]
                try:
                    origin = scene_data.get("origin_utm") or {}
                    existing_ids = {c["id"] for c in scene_data.get("cells", [])}
                    extra_cells = extreme_scenarios.get_expanded_cells_for_scene(
                        float(origin.get("x", 0.0)),
                        float(origin.get("y", 0.0)),
                        existing_ids,
                        bb_tuple,
                    )
                    if extra_cells:
                        scene_data["cells"].extend(extra_cells)
                except Exception as exc:
                    log.warning("Could not load expanded extreme-scenario cells: %s", exc)
                # Populate fallback metadata only for extreme scenarios missing from DB
                scene_data["scenarios"].extend(missing_extreme)
        else:
            scene_data = self._filter_demo(demo_repo.get_demo_scene(), bbox)
            if warning:
                scene_data["notice"] = (scene_data.get("notice", "") + " " + warning).strip()

        with _scene_cache_lock:
            if len(_scene_cache) >= _SCENE_CACHE_MAX_ENTRIES:
                oldest_key = min(_scene_cache.items(), key=lambda item: item[1][0])[0]
                _scene_cache.pop(oldest_key, None)
            _scene_cache[cache_key] = (now, dict(scene_data))

        # Check for 3D tiles streaming availability
        tileset_url = self.tile_service.get_tileset_url()
        if tileset_url:
            scene_data = dict(scene_data)
            scene_data["tileset_url"] = tileset_url

        return scene_data
