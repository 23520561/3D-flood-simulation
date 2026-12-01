"""Extrapolated extreme flood scenarios (T=250y, T=500y, T=1000y) derived from PostGIS T=100y baseline
via bounded max-heap priority-flood over the 81,400-cell DEM grid and multi-cell geom_lod0 building overlaps.
"""
from __future__ import annotations
import copy
import heapq
import logging
import threading
from typing import Any
from app.core.database import configured, get_connection
from app.repositories import postgis_repo

log = logging.getLogger("uvicorn.error")

BASE_SCENARIO_ID = "BELLINGE_STORM_100YR"

EXTREME_CONFIGS: dict[str, dict[str, Any]] = {
    "BELLINGE_STORM_250YR": {
        "id": "BELLINGE_STORM_250YR",
        "name": "T=250y (Mưa cực đoan)",
        "return_period": 250,
        "tide_regime": "Triều cao (+0,4m)",
        "subtitle": "Ngoại suy thủy văn từ T=100y (×3,40 mưa 2012) · Lan truyền priority-flood vùng trũng",
        "depth_scale": 1.65,
        "wse_boost": 0.40,
        "max_hops": 2,
        "drop_per_hop": 0.14,
        "pipe_scale": 1.28,
        "node_scale": 1.35,
        "peak_step": 29,
    },
    "BELLINGE_STORM_500YR": {
        "id": "BELLINGE_STORM_500YR",
        "name": "T=500y (Siêu bão)",
        "return_period": 500,
        "tide_regime": "Nước dâng (+0,8m)",
        "subtitle": "Ngoại suy thủy văn từ T=100y (×4,20 mưa 2012) · Ngập sâu khu dân cư",
        "depth_scale": 2.25,
        "wse_boost": 0.80,
        "max_hops": 2,
        "drop_per_hop": 0.10,
        "pipe_scale": 1.55,
        "node_scale": 1.70,
        "peak_step": 29,
    },
    "BELLINGE_STORM_1000YR": {
        "id": "BELLINGE_STORM_1000YR",
        "name": "T=1000y (Đại hồng thủy)",
        "return_period": 1000,
        "tide_regime": "Triều cường cực đại (+1,3m)",
        "subtitle": "Ngoại suy thủy văn từ T=100y (×5,20 mưa 2012) · Ngập diện rộng thảm họa",
        "depth_scale": 3.00,
        "wse_boost": 1.30,
        "max_hops": 3,
        "drop_per_hop": 0.08,
        "pipe_scale": 1.90,
        "node_scale": 2.15,
        "peak_step": 29,
    },
}

_baseline_lock = threading.Lock()
_baseline_cache: dict[str, Any] | None = None

_STATE_CACHE_MAX = 240
_state_cache_lock = threading.Lock()
_water_cache: dict[tuple[str, int], dict[str, Any]] = {}
_damage_cache: dict[tuple[str, int], dict[str, Any]] = {}
_pipe_cache: dict[tuple[str, int], dict[str, Any]] = {}
_node_cache: dict[tuple[str, int], dict[str, Any]] = {}

compute_damage_index = postgis_repo.compute_damage_index


def _cache_get(cache: dict[tuple[str, int], dict[str, Any]], key: tuple[str, int]) -> dict[str, Any] | None:
    with _state_cache_lock:
        val = cache.get(key)
        return dict(val) if val is not None else None


def _cache_set(cache: dict[tuple[str, int], dict[str, Any]], key: tuple[str, int], val: dict[str, Any]) -> None:
    with _state_cache_lock:
        if len(cache) >= _STATE_CACHE_MAX:
            oldest = next(iter(cache))
            cache.pop(oldest, None)
        cache[key] = dict(val)


def clear_extreme_cache() -> None:
    """Clears cached T=100y baseline topology and per-step state caches."""
    global _baseline_cache
    with _baseline_lock:
        _baseline_cache = None
    with _state_cache_lock:
        _water_cache.clear()
        _damage_cache.clear()
        _pipe_cache.clear()
        _node_cache.clear()


def is_extreme_scenario(scenario_id: str) -> bool:
    return scenario_id in EXTREME_CONFIGS


def list_extreme_scenario_items() -> list[dict[str, Any]]:
    """Returns metadata items for T=250y, T=500y, T=1000y ordered by return period."""
    dyn_peaks: dict[str, int] = {}
    if configured():
        dyn_peaks = dict(_load_baseline().get("scenario_peak_steps") or {})
    else:
        with _baseline_lock:
            if _baseline_cache is not None:
                dyn_peaks = dict(_baseline_cache.get("scenario_peak_steps") or {})

    items = []
    for cfg in sorted(EXTREME_CONFIGS.values(), key=lambda c: c["return_period"]):
        items.append({
            "id": cfg["id"],
            "name": cfg["name"],
            "subtitle": cfg["subtitle"],
            "return_period": cfg["return_period"],
            "tide_regime": cfg["tide_regime"],
            "total_steps": 60,
            "dt_seconds": 60,
            "start_time": "2012-06-29 04:00:00",
            "description": cfg["subtitle"],
            "peak_step": dyn_peaks.get(cfg["id"], cfg["peak_step"]),
            "is_demo": False,
            "is_extrapolated": True,
        })
    return items


def _run_priority_flood(
    grid: dict[tuple[int, int], dict[str, Any]],
    core_cells: dict[str, dict[str, Any]],
    cfg: dict[str, Any],
    idx: int,
    hydro: float,
) -> dict[str, tuple[float, float, float]]:
    """Bounded max-heap priority-flood over regular 20m DEM grid.

    Returns dict mapping cell_id -> (depth, wse, area_m2) for wet cells (depth > 0.005 m).
    Non-volume-conserving illustrative terrain spread constrained by max_hops, drop_per_hop,
    and local seed depth attenuation so hillside seeds cannot flood valleys to metres-deep bathtubs.
    """
    max_hops = int(cfg["max_hops"])
    drop = float(cfg["drop_per_hop"])
    dscale = float(cfg["depth_scale"])
    boost = float(cfg["wse_boost"]) * hydro

    pq: list[tuple[float, int, float, int, int]] = []
    best_wse: dict[tuple[int, int], float] = {}
    best_depth: dict[tuple[int, int], float] = {}

    for c in core_cells.values():
        depths = c["depths"]
        d100 = depths[idx] if idx < len(depths) else 0.0
        if d100 <= 0.005:
            continue
        k = (c["gx"], c["gy"])
        d = round(min(4.8, d100 * dscale + boost), 3)
        if d <= 0.005:
            continue
        wse = c["z_ground"] + d
        best_wse[k] = wse
        best_depth[k] = d
        heapq.heappush(pq, (-wse, 0, d, k[0], k[1]))

    while pq:
        neg_wse, hops, seed_d, gx, gy = heapq.heappop(pq)
        wse = -neg_wse
        if hops >= max_hops:
            continue
        if wse < best_wse.get((gx, gy), -1e9) - 1e-6:
            continue

        nhops = hops + 1
        nwse = wse - drop
        atten = max(0.15, 1.0 - nhops / (max_hops + 1.5))
        max_local_d = min(4.2, seed_d * atten + 0.10)

        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nk = (gx + dx, gy + dy)
            nb = grid.get(nk)
            if nb is None:
                continue
            nz = nb["z_ground"]
            raw_d = nwse - nz
            if raw_d <= 0.005:
                continue
            clamped_d = min(raw_d, max_local_d)
            eff_wse = nz + clamped_d
            if eff_wse > best_wse.get(nk, -1e9) + 1e-4:
                best_wse[nk] = eff_wse
                best_depth[nk] = round(clamped_d, 3)
                heapq.heappush(pq, (-eff_wse, nhops, seed_d, nk[0], nk[1]))

    out: dict[str, tuple[float, float, float]] = {}
    for k, d in best_depth.items():
        if d <= 0.005:
            continue
        cell = grid[k]
        out[cell["cell_id"]] = (d, round(cell["z_ground"] + d, 3), cell["area_m2"])
    return out


def _load_baseline() -> dict[str, Any]:
    """Loads full 81.4k DEM grid, BELLINGE_STORM_100YR series, reachable spread cells, and multi-cell geom_lod0 overlaps."""
    global _baseline_cache
    with _baseline_lock:
        if _baseline_cache is not None:
            return _baseline_cache
        _baseline_cache = _load_baseline_unlocked()
        return _baseline_cache


def _load_baseline_unlocked() -> dict[str, Any]:
    if not configured():
        return {
            "grid": {},
            "core_cells": {},
            "expanded_cells": [],
            "buildings": [],
            "base_losses": {},
            "hydro_factor": [0.0] * 60,
            "scenario_peak_steps": {sid: cfg["peak_step"] for sid, cfg in EXTREME_CONFIGS.items()},
        }

    with get_connection() as con, con.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = 15000")
        if not postgis_repo.table_exists(cur, "sim_cell_series") or not postgis_repo.table_exists(cur, "elevation_cell"):
            return {
                "grid": {},
                "core_cells": {},
                "expanded_cells": [],
                "buildings": [],
                "base_losses": {},
                "hydro_factor": [0.0] * 60,
                "scenario_peak_steps": {sid: cfg["peak_step"] for sid, cfg in EXTREME_CONFIGS.items()},
            }

        cur.execute(
            """
            SELECT cell_id::text AS cell_id,
                   z_ground,
                   ST_Area(geom) AS area_m2,
                   ST_XMin(geom) AS x1, ST_YMin(geom) AS y1,
                   ST_XMax(geom) AS x2, ST_YMax(geom) AS y2
            FROM elevation_cell
            """
        )
        raw_cells = cur.fetchall()
        origin_x = min((float(r["x1"]) for r in raw_cells), default=0.0)
        origin_y = min((float(r["y1"]) for r in raw_cells), default=0.0)

        grid: dict[tuple[int, int], dict[str, Any]] = {}
        cell_by_id: dict[str, dict[str, Any]] = {}
        for r in raw_cells:
            x1 = float(r["x1"])
            y1 = float(r["y1"])
            gx = int(round((x1 - origin_x) / 20.0))
            gy = int(round((y1 - origin_y) / 20.0))
            rec = {
                "cell_id": r["cell_id"],
                "z_ground": float(r["z_ground"] or 0.0),
                "area_m2": float(r["area_m2"] or 400.0),
                "x1": x1,
                "y1": y1,
                "x2": float(r["x2"]),
                "y2": float(r["y2"]),
                "gx": gx,
                "gy": gy,
            }
            grid[(gx, gy)] = rec
            cell_by_id[r["cell_id"]] = rec

        cur.execute(
            """
            SELECT cell_id::text AS cell_id, depths
            FROM sim_cell_series
            WHERE scenario_id = %s
            """,
            (BASE_SCENARIO_ID,),
        )
        core_cells: dict[str, dict[str, Any]] = {}
        max_len = 60
        step_peaks: list[float] = []
        step_wet_counts: list[int] = []

        for r in cur.fetchall():
            cid = r["cell_id"]
            grid_cell = cell_by_id.get(cid)
            if not grid_cell:
                continue
            depths = [float(d or 0.0) for d in (r["depths"] or [])]
            if depths:
                max_len = max(max_len, len(depths))
                if len(step_peaks) < len(depths):
                    delta = len(depths) - len(step_peaks)
                    step_peaks.extend([0.0] * delta)
                    step_wet_counts.extend([0] * delta)
                for idx, val in enumerate(depths):
                    if val > step_peaks[idx]:
                        step_peaks[idx] = val
                    if val >= 0.10:
                        step_wet_counts[idx] += 1
            core_cells[cid] = {
                "cell_id": cid,
                "z_ground": grid_cell["z_ground"],
                "depths": depths,
                "area_m2": grid_cell["area_m2"],
                "gx": grid_cell["gx"],
                "gy": grid_cell["gy"],
            }

        global_peak = max(step_peaks, default=1.0) or 1.0
        hydro_factor = [round(p / global_peak, 4) for p in step_peaks] if step_peaks else [0.0] * max_len

        base_peak_idx = (
            max(range(len(step_peaks)), key=lambda i: (step_wet_counts[i], step_peaks[i]))
            if step_peaks
            else 29
        )

        # Dynamically determine peak_step for each extreme scenario across top candidate steps
        candidate_indices = sorted(
            range(len(step_peaks)),
            key=lambda i: (step_wet_counts[i], step_peaks[i]),
            reverse=True,
        )[:6] or [base_peak_idx]

        scenario_peak_steps: dict[str, int] = {}
        max_reachable_ids: set[str] = set()
        for sid, cfg in EXTREME_CONFIGS.items():
            best_idx = base_peak_idx
            best_score = (-1, -1.0)
            for idx in candidate_indices:
                hydro = hydro_factor[idx] if idx < len(hydro_factor) else 0.0
                flooded = _run_priority_flood(grid, core_cells, cfg, idx, hydro)
                wet_cnt = sum(1 for d, _, _ in flooded.values() if d >= 0.10)
                sum_d = sum(d for d, _, _ in flooded.values())
                score = (wet_cnt, sum_d)
                if score > best_score:
                    best_score = score
                    best_idx = idx
                max_reachable_ids.update(flooded.keys())
            scenario_peak_steps[sid] = best_idx

        # Also ensure all core T=100y cells remain reachable
        max_reachable_ids.update(core_cells.keys())
        expanded_cells = [
            cell_by_id[cid]
            for cid in max_reachable_ids
            if cid in cell_by_id and cid not in core_cells
        ]

        # Precompute multi-cell footprint overlaps (>= 15% coverage or primary cell_id)
        # only against reachable cells, using existing geom_lod0 + GIST indexes.
        buildings_map: dict[str, dict[str, Any]] = {}
        reachable_list = list(max_reachable_ids)
        if reachable_list and postgis_repo.table_exists(cur, "urban_structure"):
            fp_expr = (
                "us.geom_lod0"
                if postgis_repo.column_exists(cur, "urban_structure", "geom_lod0")
                else "ST_Force2D(ST_GeometryN(us.geom, 1))"
            )
            cur.execute(
                f"""
                WITH target_cells AS (
                    SELECT cell_id, geom, z_ground
                    FROM elevation_cell
                    WHERE cell_id::text = ANY(%s)
                )
                SELECT us.structure_id, us.cell_id::text AS primary_cell_id, us.usage_category,
                       us.base_elevation,
                       tc.cell_id::text AS overlap_cell_id,
                       tc.z_ground AS overlap_z,
                       ROUND((ST_Area(ST_Intersection(tc.geom, {fp_expr})) / GREATEST(ST_Area({fp_expr}), 0.1))::numeric, 3) AS coverage
                FROM target_cells tc
                JOIN urban_structure us ON tc.geom && {fp_expr} AND ST_Intersects(tc.geom, {fp_expr})
                """,
                (reachable_list,),
            )
            for r in cur.fetchall():
                sid = str(r["structure_id"])
                cov = float(r["coverage"] or 0.0)
                ov_cid = r["overlap_cell_id"]
                prim_cid = r["primary_cell_id"]
                if cov < 0.15 and ov_cid != prim_cid:
                    continue
                b = buildings_map.get(sid)
                if b is None:
                    b = {
                        "structure_id": sid,
                        "cell_id": prim_cid,
                        "usage_category": r["usage_category"],
                        "base_elevation": float(r["base_elevation"] or 0.0),
                        "overlaps": [],
                    }
                    buildings_map[sid] = b
                b["overlaps"].append((ov_cid, cov))

            # Also include buildings whose primary cell_id is reachable even if geometry misses it
            cur.execute(
                "SELECT structure_id, cell_id::text, usage_category, base_elevation "
                "FROM urban_structure WHERE cell_id::text = ANY(%s)",
                (reachable_list,),
            )
            for r in cur.fetchall():
                sid = str(r["structure_id"])
                if sid not in buildings_map:
                    buildings_map[sid] = {
                        "structure_id": sid,
                        "cell_id": r["cell_id"],
                        "usage_category": r["usage_category"],
                        "base_elevation": float(r["base_elevation"] or 0.0),
                        "overlaps": [(r["cell_id"], 1.0)],
                    }

        base_losses: dict[str, list[float]] = {}
        if postgis_repo.table_exists(cur, "sim_structure_loss"):
            cur.execute(
                "SELECT structure_id, submerged_depths FROM sim_structure_loss WHERE scenario_id = %s",
                (BASE_SCENARIO_ID,),
            )
            for r in cur.fetchall():
                base_losses[str(r["structure_id"])] = [float(x or 0.0) for x in (r["submerged_depths"] or [])]

        return {
            "grid": grid,
            "core_cells": core_cells,
            "expanded_cells": expanded_cells,
            "buildings": list(buildings_map.values()),
            "base_losses": base_losses,
            "hydro_factor": hydro_factor,
            "scenario_peak_steps": scenario_peak_steps,
        }


def get_expanded_cells_for_scene(
    origin_x: float,
    origin_y: float,
    existing_cell_ids: set[str],
    bbox: tuple[float, float, float, float] | None = None,
) -> list[dict[str, Any]]:
    """Returns extra priority-flood-reachable DEM cells formatted for /api/scene."""
    baseline = _load_baseline()
    expanded: list[dict[str, Any]] = []
    for n in baseline["expanded_cells"]:
        cid = n["cell_id"]
        if cid in existing_cell_ids:
            continue
        x = round(n["x1"] - origin_x, 2)
        z = round(n["y1"] - origin_y, 2)
        w = round(n["x2"] - n["x1"], 2)
        d = round(n["y2"] - n["y1"], 2)
        if bbox is not None:
            bx1, by1, bx2, by2 = bbox
            if not (x < bx2 and x + w > bx1 and z < by2 and z + d > by1):
                continue
        expanded.append({
            "id": cid,
            "x": x,
            "z": z,
            "width": w,
            "depth": d,
            "ground": n["z_ground"],
        })
    return expanded


def get_extreme_timesteps(scenario_id: str) -> list[dict[str, Any]]:
    if not is_extreme_scenario(scenario_id):
        return []
    return postgis_repo.read_scenario_steps(BASE_SCENARIO_ID)


def get_extreme_water_state(
    scenario_id: str,
    step: int,
    requested_cell_ids: list[str] | None = None,
) -> dict[str, Any]:
    cache_key = (scenario_id, int(step))
    cached = _cache_get(_water_cache, cache_key) if requested_cell_ids is None else None
    if cached is not None:
        return cached

    cfg = EXTREME_CONFIGS[scenario_id]
    baseline = _load_baseline()
    hydro_arr = baseline["hydro_factor"]
    idx = max(0, min(len(hydro_arr) - 1, int(step) - 1)) if hydro_arr else 0
    hydro = hydro_arr[idx] if hydro_arr else 0.0

    flooded_map = _run_priority_flood(baseline["grid"], baseline["core_cells"], cfg, idx, hydro)
    req_set = set(requested_cell_ids) if requested_cell_ids is not None else None

    states: list[dict[str, Any]] = []
    wet_count = 0
    flooded_area = 0.0
    flood_volume = 0.0

    for cid, (depth, wse, area) in flooded_map.items():
        if req_set is not None and cid not in req_set:
            continue
        if depth >= 0.10:
            wet_count += 1
            flooded_area += area
        flood_volume += area * depth
        states.append({
            "cell_id": cid,
            "depth": depth,
            "water_surface_z": wse,
            "velocity_u": 0.0,
            "velocity_v": 0.0,
        })

    result = {
        "scenario_id": scenario_id,
        "step": step,
        "minutes": max(0, int(step) - 1),
        "source": "postgis-extrapolated" if states else "no-data",
        "cells": states,
        "stats": {
            "max_depth": round(max((s["depth"] for s in states), default=0.0), 3),
            "average_depth": round(sum(s["depth"] for s in states) / max(1, len(states)), 3),
            "flooded_cells": wet_count,
            "flooded_area_m2": round(flooded_area, 2),
            "flood_volume_m3": round(flood_volume, 2),
        },
    }
    if requested_cell_ids is None:
        _cache_set(_water_cache, cache_key, result)
    return result


def get_extreme_building_damage_state(
    scenario_id: str,
    step: int,
    requested_structure_ids: list[str] | None = None,
) -> dict[str, Any]:
    cache_key = (scenario_id, int(step))
    if requested_structure_ids is None:
        cached = _cache_get(_damage_cache, cache_key)
        if cached is not None:
            return cached

    cfg = EXTREME_CONFIGS[scenario_id]
    baseline = _load_baseline()
    water = get_extreme_water_state(scenario_id, step)
    cell_water = {c["cell_id"]: (c["depth"], c["water_surface_z"]) for c in water["cells"]}
    req_set = set(requested_structure_ids) if requested_structure_ids is not None else None
    hydro_arr = baseline["hydro_factor"]
    idx = max(0, min(int(step) - 1, len(hydro_arr) - 1)) if hydro_arr else 0

    structures: list[dict[str, Any]] = []
    for b in baseline["buildings"]:
        sid = b["structure_id"]
        if req_set is not None and sid not in req_set:
            continue

        base_elev = b["base_elevation"]
        sub_from_cells = 0.0
        best_wse = None
        for ov_cid, _cov in b.get("overlaps", [(b["cell_id"], 1.0)]):
            cw = cell_water.get(ov_cid)
            if not cw:
                continue
            cell_d, wse = cw
            # Clamp WSE - base_elevation by cell_depth + 0.30 to prevent slope exaggeration
            sub_c = min(max(0.0, float(wse) - base_elev), float(cell_d) + 0.30)
            if sub_c > sub_from_cells:
                sub_from_cells = sub_c
                best_wse = float(wse)

        base_loss_arr = baseline["base_losses"].get(sid)
        sub_from_100yr = (
            (base_loss_arr[idx] * cfg["depth_scale"])
            if (base_loss_arr and idx < len(base_loss_arr))
            else 0.0
        )
        submerged_depth = round(min(4.0, max(sub_from_cells, sub_from_100yr)), 3)
        if submerged_depth <= 0.005:
            continue
        damage_index = compute_damage_index(submerged_depth)
        structures.append({
            "structure_id": sid,
            "usage_category": b["usage_category"],
            "submerged_depth": submerged_depth,
            "damage_index": damage_index,
            "base_elevation": round(base_elev, 2),
            "water_surface_z": round(best_wse if best_wse is not None else (base_elev + submerged_depth), 2),
            "cell_id": b["cell_id"],
        })

    avg_damage = sum(s["damage_index"] for s in structures) / max(1, len(structures))
    max_depth = max((s["submerged_depth"] for s in structures), default=0.0)
    critical_count = sum(
        1 for s in structures
        if s.get("usage_category") in ("HOSPITAL", "PUBLIC", "COMMERCIAL")
    )

    result = {
        "scenario_id": scenario_id,
        "step": step,
        "timestep_id": step,
        "source": "postgis-extrapolated" if structures else "no-data",
        "structures": structures,
        "stats": {
            "total_structures_evaluated": len(baseline["buildings"]),
            "submerged_structures": len(structures),
            "average_damage_index": round(avg_damage, 3),
            "max_submerged_depth": round(max_depth, 3),
            "critical_facilities_at_risk": critical_count,
        },
    }
    if requested_structure_ids is None:
        _cache_set(_damage_cache, cache_key, result)
    return result


def get_extreme_pipe_flow_state(
    scenario_id: str,
    step: int,
    requested_conduit_ids: list[str] | None = None,
) -> dict[str, Any]:
    cache_key = (scenario_id, int(step))
    if requested_conduit_ids is None:
        cached = _cache_get(_pipe_cache, cache_key)
        if cached is not None:
            return cached

    cfg = EXTREME_CONFIGS[scenario_id]
    base = postgis_repo.read_conduit_flow_state(BASE_SCENARIO_ID, step, requested_conduit_ids)
    scale = cfg["pipe_scale"]
    conduits = []
    for c in base.get("conduits", []):
        diam = float(c.get("diameter") or 0.5)
        ratio = round(float(c["capacity_ratio"]) * scale, 3)
        flow = round(float(c["flow_rate"]) * scale, 3)
        depth = round(min(diam, float(c["depth"]) * min(1.5, scale)), 3)
        vel = round(float(c["velocity"]) * min(1.4, scale), 2)
        status_info = postgis_repo.classify_conduit_state(flow, depth, ratio, diam)
        conduits.append({
            "conduit_id": c["conduit_id"],
            "flow_rate": flow,
            "depth": depth,
            "capacity_ratio": ratio,
            "velocity": vel,
            **status_info,
        })

    flow_sur_count = sum(1 for c in conduits if c["is_flow_surcharged"])
    backwater_count = sum(1 for c in conduits if c["is_full_backwater"])
    surcharged_count = flow_sur_count + backwater_count
    result = {
        "scenario_id": scenario_id,
        "step": step,
        "timestep_id": step,
        "source": "postgis-extrapolated" if conduits else "no-data",
        "conduits": conduits,
        "stats": {
            "total_pipes": len(conduits),
            "surcharged_pipes": surcharged_count,
            "flow_surcharged_pipes": flow_sur_count,
            "backwater_full_pipes": backwater_count,
            "max_capacity_ratio": round(max((c["capacity_ratio"] for c in conduits), default=0.0), 3),
            "max_flow_rate": round(max((c["flow_rate"] for c in conduits), default=0.0), 3),
        },
    }
    if requested_conduit_ids is None:
        _cache_set(_pipe_cache, cache_key, result)
    return result


def get_extreme_node_flow_state(
    scenario_id: str,
    step: int,
    requested_node_ids: list[str] | None = None,
) -> dict[str, Any]:
    cache_key = (scenario_id, int(step))
    if requested_node_ids is None:
        cached = _cache_get(_node_cache, cache_key)
        if cached is not None:
            return cached

    cfg = EXTREME_CONFIGS[scenario_id]
    base = postgis_repo.read_node_flow_state(BASE_SCENARIO_ID, step, requested_node_ids)
    scale = cfg["node_scale"]
    nodes = []
    for n in base.get("nodes", []):
        base_sur = float(n["surcharge"] or 0.0)
        inflow = round(float(n["inflow"] or 0.0) * scale, 3)
        surcharge = round(base_sur * scale + (0.18 * (scale - 1.0) if inflow > 0.08 else 0.0), 3)
        head = round(float(n["head"] or 0.0) + max(0.0, surcharge - base_sur), 3)
        nodes.append({
            "node_id": n["node_id"],
            "head": head,
            "surcharge": surcharge,
            "inflow": inflow,
            "is_surcharged": surcharge > 0.0,
        })

    surcharged_count = sum(1 for n in nodes if n["is_surcharged"])
    result = {
        "scenario_id": scenario_id,
        "step": step,
        "timestep_id": step,
        "source": "postgis-extrapolated" if nodes else "no-data",
        "nodes": nodes,
        "stats": {
            "total_nodes": len(nodes),
            "surcharged_nodes": surcharged_count,
            "max_head": round(max((n["head"] for n in nodes), default=0.0), 3),
            "max_surcharge": round(max((n["surcharge"] for n in nodes), default=0.0), 3),
            "max_inflow": round(max((n["inflow"] for n in nodes), default=0.0), 3),
        },
    }
    if requested_node_ids is None:
        _cache_set(_node_cache, cache_key, result)
    return result
