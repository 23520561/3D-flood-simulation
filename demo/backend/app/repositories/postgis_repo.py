"""PostGIS repository: Read-only spatial and temporal queries (EPSG:25832)."""
from __future__ import annotations
import json
import logging
import math
import re
from typing import Any
from app.core.database import get_connection

log = logging.getLogger("uvicorn.error")

_TIN_TRI_RE = re.compile(r"\(\(([^()]+)\)\)")


def _read_terrain_tin(
    cur,
    clip: tuple[float, float, float, float],
    origin_x: float,
    origin_y: float,
) -> dict[str, Any] | None:
    """Queries tiled TINZ geometries in clip envelope and packs indexed vertices/triangles."""
    if not table_exists(cur, "terrain_tin"):
        return None

    cur.execute(
        "SELECT ST_AsText(geom) AS wkt "
        "FROM terrain_tin "
        "WHERE geom && ST_MakeEnvelope(%s,%s,%s,%s,25832)",
        clip,
    )
    rows = cur.fetchall()
    if not rows:
        return None

    vertices: list[float] = []
    triangles: list[int] = []
    vert_map: dict[tuple[float, float, float], int] = {}

    for row in rows:
        wkt = row.get("wkt") if isinstance(row, dict) else row[0]
        if not wkt:
            continue
        for match in _TIN_TRI_RE.finditer(wkt):
            raw_pts = [p.strip().split() for p in match.group(1).split(",")]
            if len(raw_pts) < 3:
                continue
            tri_idx: list[int] = []
            valid = True
            for pt in raw_pts[:3]:
                if len(pt) < 3:
                    valid = False
                    break
                key = (
                    round(float(pt[0]) - origin_x, 2),
                    round(float(pt[1]) - origin_y, 2),
                    round(float(pt[2]), 2),
                )
                idx = vert_map.get(key)
                if idx is None:
                    idx = len(vertices) // 3
                    vert_map[key] = idx
                    vertices.extend(key)
                tri_idx.append(idx)
            if valid and len(set(tri_idx)) == 3:
                triangles.extend(tri_idx)

    if not triangles:
        return None
    return {"vertices": vertices, "triangles": triangles}


def table_exists(cur, name: str) -> bool:
    """Checks if a table exists in public schema."""
    cur.execute("SELECT to_regclass(%s) IS NOT NULL AS present", (f"public.{name}",))
    return bool(cur.fetchone()["present"])


def column_exists(cur, table_name: str, column_name: str) -> bool:
    """Checks if a column exists on a public table."""
    cur.execute(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name=%s AND column_name=%s LIMIT 1",
        (table_name, column_name),
    )
    return cur.fetchone() is not None


def compute_damage_index(submerged_depth: float) -> float:
    """Computes normalized structural vulnerability index [0..0.95] from submerged depth (m)."""
    d = float(submerged_depth or 0.0)
    if d <= 0.0:
        return 0.0
    if d <= 0.30:
        return round(0.05 + 0.15 * (d / 0.30), 3)
    if d <= 1.00:
        return round(0.20 + 0.35 * ((d - 0.30) / 0.70), 3)
    return round(min(0.95, 0.55 + 0.40 * ((d - 1.00) / 1.50)), 3)


def classify_conduit_state(
    flow_rate: float,
    depth: float,
    capacity_ratio: float,
    diameter: float | None = 0.5,
) -> dict[str, Any]:
    """Classifies pipe flow state into NORMAL, NEAR_FULL, FULL_BACKWATER (depth >= 95% D), or FLOW_SURCHARGED (cap >= 1.0)."""
    diam = float(diameter or 0.5)
    c_depth = float(depth or 0.0)
    cap = round(float(capacity_ratio or 0.0), 3)
    fill_ratio = round(min(1.5, c_depth / max(0.05, diam)), 3)
    is_flow_surcharged = cap >= 1.0
    is_full_backwater = (not is_flow_surcharged) and (fill_ratio >= 0.95)
    is_surcharged = is_flow_surcharged or is_full_backwater
    if is_flow_surcharged:
        pipe_status = "FLOW_SURCHARGED"
    elif is_full_backwater:
        pipe_status = "FULL_BACKWATER"
    elif cap >= 0.75 or fill_ratio >= 0.75:
        pipe_status = "NEAR_FULL"
    else:
        pipe_status = "NORMAL"

    return {
        "diameter": round(diam, 3),
        "fill_ratio": fill_ratio,
        "is_surcharged": is_surcharged,
        "is_flow_surcharged": is_flow_surcharged,
        "is_full_backwater": is_full_backwater,
        "pipe_status": pipe_status,
    }


def clip_bbox(extent: tuple[float, float, float, float], bbox: tuple[float, float, float, float] | None) -> tuple[float, float, float, float]:
    """Clips local extent to requested bbox."""
    if bbox is None:
        return extent
    x1, y1, x2, y2 = bbox
    return (
        max(extent[0], x1 + extent[0]),
        max(extent[1], y1 + extent[1]),
        min(extent[2], x2 + extent[0]),
        min(extent[3], y2 + extent[1]),
    )


def _read_scenarios_cur(cur) -> list[dict[str, Any]]:
    """Reads all simulation scenarios from sim_scenario using an existing cursor."""
    if not table_exists(cur, "sim_scenario"):
        return []

    # Check existing columns in sim_scenario for backward/forward compatibility
    cur.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name='sim_scenario'"
    )
    cols = {r["column_name"] for r in cur.fetchall()}

    step_stats: dict[str, dict[str, int]] = {}
    if table_exists(cur, "sim_timestep"):
        cur.execute(
            "SELECT scenario_id, COUNT(DISTINCT step_number) AS n, "
            "       EXTRACT(EPOCH FROM (MAX(sim_time) - MIN(sim_time))) AS span_s "
            "FROM sim_timestep GROUP BY scenario_id"
        )
        for r in cur.fetchall():
            n = int(r["n"] or 0)
            span_s = float(r["span_s"] or 0.0)
            dt_s = round(span_s / (n - 1)) if n > 1 and span_s > 0 else 60
            step_stats[r["scenario_id"]] = {"n": n, "dt_s": max(1, dt_s)}

    peak_steps: dict[str, int] = {}
    if table_exists(cur, "sim_cell_series"):
        cur.execute(
            """
            WITH per_step AS (
                SELECT cs.scenario_id,
                       s.idx AS step_idx,
                       COUNT(*) FILTER (WHERE cs.depths[s.idx] >= 0.10) AS wet_10,
                       MAX(cs.depths[s.idx]) AS max_d,
                       SUM(cs.depths[s.idx]) AS sum_d
                FROM sim_cell_series cs
                CROSS JOIN LATERAL generate_series(1, COALESCE(array_length(cs.depths, 1), 0)) AS s(idx)
                GROUP BY cs.scenario_id, s.idx
            )
            SELECT DISTINCT ON (scenario_id)
                scenario_id, step_idx
            FROM per_step
            ORDER BY scenario_id, wet_10 DESC, max_d DESC, sum_d DESC, step_idx ASC
            """
        )
        for r in cur.fetchall():
            peak_steps[r["scenario_id"]] = max(0, int(r["step_idx"] or 1) - 1)

    total_steps_expr = "total_steps" if "total_steps" in cols else "NULL AS total_steps"
    dt_seconds_expr = "dt_seconds" if "dt_seconds" in cols else "NULL AS dt_seconds"
    start_time_expr = (
        "to_char(start_time, 'YYYY-MM-DD HH24:MI:SS') AS start_time"
        if "start_time" in cols
        else "NULL AS start_time"
    )

    cur.execute(
        f"SELECT scenario_id AS id, return_period, tide_regime, {total_steps_expr}, {dt_seconds_expr}, "
        f"{start_time_expr}, description "
        f"FROM sim_scenario ORDER BY return_period ASC, scenario_id ASC LIMIT 100"
    )
    _SCENARIO_LABELS = {
        "BELLINGE_HIST_2013_W": ("T=2y (Light Storm 2013)", "Free Outfall"),
        "BELLINGE_HIST_2021_E": ("T=5y (Moderate Storm 2021)", "Free Outfall"),
        "BELLINGE_HIST_2012": ("T=10y (Heavy Cloudburst 2012)", "Free Outfall"),
        "BELLINGE_STORM_25YR": ("T=25y (Design Storm)", "Free Outfall"),
        "BELLINGE_STORM_100YR": ("T=100y (Extreme Cloudburst)", "Free Outfall"),
        "BELLINGE_STORM_250YR": ("T=250y (Extreme Storm)", "Free Outfall"),
        "BELLINGE_STORM_500YR": ("T=500y (Superstorm Cloudburst)", "Free Outfall"),
        "BELLINGE_STORM_1000YR": ("T=1000y (Catastrophic Cloudburst)", "Free Outfall"),
    }

    scenarios = []
    for r in cur.fetchall():
        rp = r["return_period"]
        tide = r["tide_regime"]
        label_pair = _SCENARIO_LABELS.get(r["id"])
        name = label_pair[0] if label_pair else (f"T={rp}y ({tide})" if rp else r["id"])
        tide_display = label_pair[1] if label_pair else tide
        ts_info = step_stats.get(r["id"], {})
        tot = int(r["total_steps"] or ts_info.get("n") or 60)
        dt = int(r["dt_seconds"] or ts_info.get("dt_s") or 60)
        peak_step = peak_steps.get(r["id"], max(0, tot // 2))
        subtitle = r["description"] or f"Return period: {rp} yr · Tide: {tide_display} · {tot} steps ({dt}s)"
        scenarios.append({
            "id": r["id"],
            "name": name,
            "subtitle": subtitle,
            "return_period": rp,
            "tide_regime": tide_display,
            "total_steps": tot,
            "dt_seconds": dt,
            "start_time": r["start_time"],
            "description": r["description"],
            "peak_step": peak_step,
            "is_demo": False,
            "is_extrapolated": False,
        })
    return scenarios


def read_scenarios() -> list[dict[str, Any]]:
    """Reads all simulation scenarios from sim_scenario table."""
    with get_connection() as con, con.cursor() as cur:
        return _read_scenarios_cur(cur)


def _resolve_clip(
    cur,
    bbox: tuple[float, float, float, float] | None,
) -> tuple[tuple[float, float, float, float], tuple[float, float, float, float]] | None:
    """Computes full elevation_cell UTM extent and clips an optional local-meter bbox."""
    if not table_exists(cur, "elevation_cell"):
        return None
    cur.execute(
        "SELECT min(ST_XMin(geom)) AS x1, min(ST_YMin(geom)) AS y1, "
        "max(ST_XMax(geom)) AS x2, max(ST_YMax(geom)) AS y2 FROM elevation_cell"
    )
    b = cur.fetchone()
    if not b or b["x1"] is None:
        return None
    extent = (float(b["x1"]), float(b["y1"]), float(b["x2"]), float(b["y2"]))
    return extent, clip_bbox(extent, bbox)


def read_scene(bbox: tuple[float, float, float, float] | None = None) -> dict[str, Any] | None:
    """Reads scene from PostGIS. Returns None if required tables are not populated."""
    with get_connection() as con, con.cursor() as cur:
        if not table_exists(cur, "elevation_cell") or not table_exists(cur, "urban_structure"):
            return None
        cur.execute("SELECT count(*) AS n FROM elevation_cell")
        if cur.fetchone()["n"] == 0:
            return None

        resolved = _resolve_clip(cur, bbox)
        if resolved is None:
            return None
        extent, clip = resolved
        origin_x, origin_y = extent[:2]

        cells = []
        terrain_grid = None
        terrain_tin = None
        buildings = []
        nodes = []
        conduits = []

        if not (clip[0] > clip[2] or clip[1] > clip[3]):
            envelope = "ST_MakeEnvelope(%s,%s,%s,%s,25832)"
            if table_exists(cur, "sim_cell_series"):
                cur.execute(
                    f"SELECT ec.cell_id::text AS id, ec.z_ground AS ground, "
                    f"ST_XMin(ec.geom) AS x1, ST_YMin(ec.geom) AS y1, ST_XMax(ec.geom) AS x2, ST_YMax(ec.geom) AS y2 "
                    f"FROM elevation_cell ec "
                    f"WHERE ec.geom && {envelope} "
                    f"  AND EXISTS (SELECT 1 FROM sim_cell_series scs WHERE scs.cell_id = ec.cell_id AND scs.max_depth > 0) "
                    f"ORDER BY ec.cell_id ASC "
                    f"LIMIT 25000",
                    clip,
                )
                cell_rows = cur.fetchall()
            elif table_exists(cur, "cell_water_state"):
                cur.execute(
                    f"SELECT ec.cell_id::text AS id, ec.z_ground AS ground, "
                    f"ST_XMin(ec.geom) AS x1, ST_YMin(ec.geom) AS y1, ST_XMax(ec.geom) AS x2, ST_YMax(ec.geom) AS y2 "
                    f"FROM elevation_cell ec "
                    f"WHERE ec.geom && {envelope} "
                    f"  AND EXISTS (SELECT 1 FROM cell_water_state cws WHERE cws.cell_id = ec.cell_id AND cws.water_depth > 0) "
                    f"ORDER BY ec.cell_id ASC "
                    f"LIMIT 25000",
                    clip,
                )
                cell_rows = cur.fetchall()
                if not cell_rows:
                    cur.execute(
                        f"SELECT cell_id::text AS id, z_ground AS ground, "
                        f"ST_XMin(geom) AS x1, ST_YMin(geom) AS y1, ST_XMax(geom) AS x2, ST_YMax(geom) AS y2 "
                        f"FROM elevation_cell WHERE geom && {envelope} "
                        f"ORDER BY cell_id ASC LIMIT 10000",
                        clip,
                    )
                    cell_rows = cur.fetchall()
            else:
                cur.execute(
                    f"SELECT cell_id::text AS id, z_ground AS ground, "
                    f"ST_XMin(geom) AS x1, ST_YMin(geom) AS y1, ST_XMax(geom) AS x2, ST_YMax(geom) AS y2 "
                    f"FROM elevation_cell WHERE geom && {envelope} "
                    f"ORDER BY cell_id ASC LIMIT 10000",
                    clip,
                )
                cell_rows = cur.fetchall()

            cells = [
                {
                    "id": r["id"],
                    "x": round(float(r["x1"]) - origin_x, 2),
                    "z": round(float(r["y1"]) - origin_y, 2),
                    "width": round(float(r["x2"]) - float(r["x1"]), 2),
                    "depth": round(float(r["y2"]) - float(r["y1"]), 2),
                    "ground": float(r["ground"]),
                }
                for r in cell_rows
            ]

            terrain_tin = _read_terrain_tin(cur, clip, origin_x, origin_y)

            # Compact continuous terrain heightmap fallback covering the clipped extent when terrain_tin is absent
            if terrain_tin is None:
                clip_w = max(1.0, clip[2] - clip[0])
                clip_h = max(1.0, clip[3] - clip[1])
                raw_w = cells[0]["width"] if cells and cells[0]["width"] > 0 else 0.0
                raw_h = cells[0]["depth"] if cells and cells[0]["depth"] > 0 else 0.0
                if raw_w <= 0 or raw_h <= 0:
                    cur.execute(
                        f"SELECT ST_XMax(geom) - ST_XMin(geom) AS w, ST_YMax(geom) - ST_YMin(geom) AS h "
                        f"FROM elevation_cell WHERE geom && {envelope} LIMIT 1",
                        clip,
                    )
                    sample_cell = cur.fetchone()
                    raw_w = float(sample_cell["w"]) if sample_cell and sample_cell["w"] else 20.0
                    raw_h = float(sample_cell["h"]) if sample_cell and sample_cell["h"] else 20.0
                stride = 1
                while (clip_w / (raw_w * stride)) * (clip_h / (raw_h * stride)) > 30000:
                    stride += 1
                grid_w = round(raw_w * stride, 2)
                grid_h = round(raw_h * stride, 2)
                cols = max(1, math.ceil(clip_w / grid_w))
                rows = max(1, math.ceil(clip_h / grid_h))

                cur.execute(
                    f"SELECT "
                    f"  FLOOR((((ST_XMin(geom) + ST_XMax(geom)) * 0.5) - %s) / %s)::int AS col, "
                    f"  FLOOR((((ST_YMin(geom) + ST_YMax(geom)) * 0.5) - %s) / %s)::int AS row, "
                    f"  ROUND(AVG(z_ground)::numeric, 2) AS z "
                    f"FROM elevation_cell "
                    f"WHERE geom && {envelope} "
                    f"GROUP BY 1, 2",
                    (clip[0], grid_w, clip[1], grid_h, *clip),
                )
                heights: list[float | None] = [None] * (cols * rows)
                for r in cur.fetchall():
                    c_idx, r_idx = int(r["col"]), int(r["row"])
                    if 0 <= c_idx < cols and 0 <= r_idx < rows and r["z"] is not None:
                        heights[r_idx * cols + c_idx] = float(r["z"])

                terrain_grid = {
                    "cols": cols,
                    "rows": rows,
                    "cell_w": grid_w,
                    "cell_h": grid_h,
                    "origin_x": round(clip[0] - origin_x, 2),
                    "origin_z": round(clip[1] - origin_y, 2),
                    "heights": heights,
                }

            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='urban_structure'"
            )
            us_cols = {r["column_name"] for r in cur.fetchall()}
            extra_us_cols = [
                c if c in us_cols else f"NULL AS {c}"
                for c in ("roof_type", "height_source", "eave_height", "ridge_height")
            ]
            cur.execute(
                f"SELECT structure_id AS id, cell_id::text, usage_category AS usage, "
                f"base_elevation AS base, height, ST_XMin(geom) AS x1, ST_YMin(geom) AS y1, "
                f"ST_XMax(geom) AS x2, ST_YMax(geom) AS y2, {', '.join(extra_us_cols)} "
                f"FROM urban_structure "
                f"WHERE geom && {envelope} LIMIT 5000",
                clip,
            )
            buildings = [
                {
                    "id": r["id"],
                    "cell_id": r["cell_id"],
                    "usage": r["usage"],
                    "base": float(r["base"]),
                    "height": float(r["height"]),
                    "x": round(float(r["x1"]) - origin_x, 2),
                    "z": round(float(r["y1"]) - origin_y, 2),
                    "width": round(float(r["x2"]) - float(r["x1"]), 2),
                    "depth": round(float(r["y2"]) - float(r["y1"]), 2),
                    "roof_type": r["roof_type"],
                    "height_source": r["height_source"],
                    "eave_height": float(r["eave_height"]) if r["eave_height"] is not None else None,
                    "ridge_height": float(r["ridge_height"]) if r["ridge_height"] is not None else None,
                }
                for r in cur.fetchall()
            ]

            if table_exists(cur, "drainage_node"):
                cur.execute(
                    f"SELECT node_id AS id, node_type AS type, ST_X(geom) AS x, ST_Y(geom) AS y, "
                    f"ST_Z(geom) AS z, z_rim, z_invert "
                    f"FROM drainage_node WHERE geom && {envelope} LIMIT 2000",
                    clip,
                )
                nodes = [
                    {
                        "id": r["id"],
                        "type": r["type"],
                        "x": round(float(r["x"]) - origin_x, 2),
                        "z": round(float(r["y"]) - origin_y, 2),
                        "elevation": round(float(r["z"] or r["z_rim"] or 0), 2),
                        "z_rim": round(float(r["z_rim"] or r["z"] or 0), 2),
                        "z_invert": round(float(r["z_invert"] or 0), 2),
                    }
                    for r in cur.fetchall()
                ]

            if table_exists(cur, "drainage_conduit"):
                cur.execute(
                    f"SELECT c.conduit_id AS id, c.start_node_id, c.end_node_id, "
                    f"c.length, c.roughness_n, s.shape_type, s.dimension_1, s.dimension_2, "
                    f"ST_AsGeoJSON(c.geom) AS geom_geojson "
                    f"FROM drainage_conduit c "
                    f"LEFT JOIN conduit_section s ON c.section_id = s.section_id "
                    f"WHERE c.geom && {envelope} LIMIT 2000",
                    clip,
                )
                for r in cur.fetchall():
                    coords = json.loads(r["geom_geojson"])["coordinates"]
                    local_pts = [
                        [round(p[0] - origin_x, 2), round(p[1] - origin_y, 2), round(p[2], 2) if len(p) > 2 else 0]
                        for p in coords
                    ]
                    conduits.append({
                        "id": r["id"],
                        "start_node_id": r["start_node_id"],
                        "end_node_id": r["end_node_id"],
                        "length": float(r["length"] or 0),
                        "diameter": float(r["dimension_1"] or 0.5),
                        "width": float(r["dimension_2"]) if r["dimension_2"] is not None else None,
                        "roughness_n": round(float(r["roughness_n"]), 4) if r["roughness_n"] is not None else None,
                        "shape": r["shape_type"] or "CIRCULAR",
                        "points": local_pts,
                    })

        scenarios = _read_scenarios_cur(cur)
        if not scenarios:
            scenarios = [{
                "id": "NO_SCENARIO",
                "name": "No Scenarios Available",
                "subtitle": "Please populate data into sim_scenario table",
                "is_demo": False,
            }]
            max_step = 24
            step_minutes = 10
        else:
            first_sc = scenarios[0]
            max_step = max(0, int(first_sc.get("total_steps") or 25) - 1)
            step_minutes = max(1, round(int(first_sc.get("dt_seconds") or 600) / 60))

        return {
            "mode": "database",
            "origin_utm": {"x": origin_x, "y": origin_y, "epsg": 25832},
            "extent": {"width": round(extent[2] - extent[0], 2), "height": round(extent[3] - extent[1], 2)},
            "cells": cells,
            "terrain_grid": terrain_grid,
            "terrain_tin": terrain_tin,
            "buildings": buildings,
            "nodes": nodes,
            "conduits": conduits,
            "roads": [],
            "scenarios": scenarios,
            "max_step": max_step,
            "step_minutes": step_minutes,
            "notice": "3D building footprints and hydrodynamic time-series queried directly from PostGIS.",
        }


def read_scenario_steps(scenario_id: str) -> list[dict[str, Any]]:
    """Reads available timesteps for a specific simulation scenario."""
    with get_connection() as con, con.cursor() as cur:
        # 1. Prefer sim_timestep if populated
        if table_exists(cur, "sim_timestep"):
            has_id_col = True
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='sim_timestep' AND column_name='timestep_id'"
            )
            if not cur.fetchone():
                has_id_col = False

            id_clause = "timestep_id" if has_id_col else "step_number AS timestep_id"
            cur.execute(
                f"SELECT DISTINCT ON (step_number) step_number, {id_clause}, to_char(sim_time, 'YYYY-MM-DD HH24:MI:SS') AS sim_time "
                f"FROM sim_timestep WHERE scenario_id=%s ORDER BY step_number, {id_clause} LIMIT 1000",
                (scenario_id,),
            )
            rows = cur.fetchall()
            if rows:
                return [
                    {"step": int(r["step_number"]), "timestep_id": int(r["timestep_id"]), "minute": int(r["step_number"]) - 1, "sim_time": r["sim_time"]}
                    for r in rows
                ]

        # 2. Derive dynamically from sim_scenario (array-based simulation schema)
        if table_exists(cur, "sim_scenario"):
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='sim_scenario'"
            )
            sc_cols = {r["column_name"] for r in cur.fetchall()}
            total_steps_expr = "total_steps" if "total_steps" in sc_cols else "60 AS total_steps"
            dt_seconds_expr = "dt_seconds" if "dt_seconds" in sc_cols else "60 AS dt_seconds"
            start_time_expr = "start_time" if "start_time" in sc_cols else "NULL AS start_time"
            cur.execute(
                f"SELECT {total_steps_expr}, {dt_seconds_expr}, {start_time_expr} "
                f"FROM sim_scenario WHERE scenario_id=%s LIMIT 1",
                (scenario_id,),
            )
            sc = cur.fetchone()
            if sc:
                total_steps = int(sc.get("total_steps") or 60)
                dt_seconds = int(sc.get("dt_seconds") or 60)
                start_time = sc.get("start_time")
                steps = []
                for step_idx in range(total_steps):
                    sim_time_str = None
                    if start_time is not None:
                        from datetime import timedelta
                        t = start_time + timedelta(seconds=step_idx * dt_seconds)
                        sim_time_str = t.strftime("%Y-%m-%d %H:%M:%S")
                    steps.append({
                        "step": step_idx,
                        "timestep_id": step_idx,
                        "minute": (step_idx * dt_seconds) // 60,
                        "sim_time": sim_time_str,
                    })
                return steps

        return []


def _resolve_array_index(cur, scenario_id: str, step: int) -> int:
    """Converts scenario step_number to 1-based PostgreSQL array index."""
    if table_exists(cur, "sim_timestep"):
        cur.execute(
            "SELECT MIN(step_number) AS min_step FROM sim_timestep WHERE scenario_id=%s",
            (scenario_id,),
        )
        row = cur.fetchone()
        if row and row["min_step"] is not None:
            return max(1, (step - int(row["min_step"])) + 1)
    return max(1, step + 1)


def _resolve_step_meta(cur, scenario_id: str, step: int) -> tuple[int, int, int]:
    """Resolves (1-based array index, real timestep_id, elapsed minute) for a scenario step."""
    min_step = 0
    timestep_id = step
    minute = max(0, step)
    dt_seconds = 60

    if table_exists(cur, "sim_scenario"):
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name='sim_scenario' AND column_name='dt_seconds'"
        )
        if cur.fetchone():
            cur.execute("SELECT dt_seconds FROM sim_scenario WHERE scenario_id=%s LIMIT 1", (scenario_id,))
            sc = cur.fetchone()
            if sc and sc["dt_seconds"]:
                dt_seconds = int(sc["dt_seconds"])

    if table_exists(cur, "sim_timestep"):
        cur.execute(
            "SELECT MIN(step_number) AS min_step, MIN(sim_time) AS min_time "
            "FROM sim_timestep WHERE scenario_id=%s",
            (scenario_id,),
        )
        agg = cur.fetchone()
        if agg and agg["min_step"] is not None:
            min_step = int(agg["min_step"])
            lookup_step = max(min_step, int(step))
            arr_idx = max(1, (lookup_step - min_step) + 1)
            cur.execute(
                "SELECT timestep_id, sim_time FROM sim_timestep "
                "WHERE scenario_id=%s AND step_number=%s LIMIT 1",
                (scenario_id, lookup_step),
            )
            rec = cur.fetchone()
            if rec:
                if rec["timestep_id"] is not None:
                    timestep_id = int(rec["timestep_id"])
                if rec["sim_time"] is not None and agg["min_time"] is not None:
                    minute = max(0, round((rec["sim_time"] - agg["min_time"]).total_seconds() / 60.0))
                else:
                    minute = max(0, round((arr_idx - 1) * (dt_seconds / 60.0)))
            else:
                minute = max(0, round((arr_idx - 1) * (dt_seconds / 60.0)))
            return arr_idx, timestep_id, minute

    arr_idx = max(1, step + 1)
    minute = max(0, round((arr_idx - 1) * (dt_seconds / 60.0)))
    return arr_idx, timestep_id, minute


def _bbox_clip_clause(
    cur,
    bbox: tuple[float, float, float, float] | None,
    geom_expr: str,
) -> tuple[bool, str, list[float]]:
    """Resolves an optional local-meter bbox into an SRID 25832 spatial index predicate."""
    if bbox is None:
        return True, "", []
    resolved = _resolve_clip(cur, bbox)
    if resolved is None:
        return False, "", []
    _, clip = resolved
    if clip[0] > clip[2] or clip[1] > clip[3]:
        return False, "", []
    return True, f"AND {geom_expr} && ST_MakeEnvelope(%s, %s, %s, %s, 25832) ", list(clip)


def _conduit_wetted_area(shape_type: str | None, d1: float | None, d2: float | None, depth: float) -> float:
    """Approximates wetted cross-sectional area (m^2) for velocity calculation."""
    if depth <= 0.001:
        return 0.0
    height = float(d1 or 0.5)
    if height <= 0:
        return 0.0
    shape = (shape_type or "CIRCULAR").upper()
    if shape in ("BOX", "OPEN_CHANNEL", "TRAPEZOIDAL"):
        width = float(d2 or height)
        h = depth if shape == "OPEN_CHANNEL" else min(depth, height)
        return max(0.0, width * h)

    # CIRCULAR / EGG approximation using circular segment
    r = height / 2.0
    h = min(depth, height)
    cos_arg = max(-1.0, min(1.0, (r - h) / r))
    theta = 2.0 * math.acos(cos_arg)
    return max(0.0, 0.5 * r * r * (theta - math.sin(theta)))


def read_water_state(
    scenario_id: str,
    step: int,
    requested_cell_ids: list[str] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
) -> dict[str, Any]:
    """Reads water state for a scenario timestep, supporting both array-based sim_cell_series and legacy cell_water_state."""
    with get_connection() as con, con.cursor() as cur:
        # Check if new array-based series table exists
        if table_exists(cur, "sim_cell_series"):
            arr_idx, _, minute = _resolve_step_meta(cur, scenario_id, step)
            ok, bbox_sql, bbox_params = _bbox_clip_clause(cur, bbox, "ec.geom")
            if not ok:
                return {
                    "scenario_id": scenario_id,
                    "step": step,
                    "minutes": minute,
                    "source": "no-data",
                    "cells": [],
                    "stats": {"max_depth": 0.0, "average_depth": 0.0, "flooded_cells": 0, "flooded_area_m2": 0.0, "flood_volume_m3": 0.0},
                }
            query = (
                f"SELECT cs.cell_id::text, "
                f"       ROUND((cs.depths[%s])::numeric, 3) AS depth, "
                f"       ROUND((ec.z_ground + cs.depths[%s])::numeric, 3) AS water_surface_z, "
                f"       ST_Area(ec.geom) AS cell_area_m2 "
                f"FROM sim_cell_series cs "
                f"JOIN elevation_cell ec ON cs.cell_id = ec.cell_id "
                f"WHERE cs.scenario_id = %s AND array_length(cs.depths, 1) >= %s "
                f"{bbox_sql}"
            )
            params: list[Any] = [arr_idx, arr_idx, scenario_id, arr_idx, *bbox_params]
            if requested_cell_ids is not None:
                query += "AND cs.cell_id::text = ANY(%s) "
                params.append(requested_cell_ids)
            query += "AND cs.depths[%s] > 0.001 ORDER BY cs.cell_id ASC LIMIT 25000"
            params.append(arr_idx)

            cur.execute(query, tuple(params))
            rows = cur.fetchall()
            states = [
                {
                    "cell_id": r["cell_id"],
                    "depth": float(r["depth"] or 0.0),
                    "water_surface_z": float(r["water_surface_z"] or 0.0),
                    "velocity_u": 0.0,
                    "velocity_v": 0.0,
                }
                for r in rows
            ]
            wet = sum(1 for r in states if r["depth"] >= 0.10)
            flooded_area_m2 = round(
                sum(float(r["cell_area_m2"] or 0.0) for r in rows if float(r["depth"] or 0.0) >= 0.10),
                2,
            )
            flood_volume_m3 = round(
                sum(float(r["cell_area_m2"] or 0.0) * float(r["depth"] or 0.0) for r in rows),
                2,
            )
            return {
                "scenario_id": scenario_id,
                "step": step,
                "minutes": minute,
                "source": "postgis" if states else "no-data",
                "cells": states,
                "stats": {
                    "max_depth": round(max((r["depth"] for r in states), default=0.0), 3),
                    "average_depth": round(sum(r["depth"] for r in states) / max(1, len(states)), 3),
                    "flooded_cells": wet,
                    "flooded_area_m2": flooded_area_m2,
                    "flood_volume_m3": flood_volume_m3,
                },
            }

        # Fallback to legacy cell_water_state table if present
        if table_exists(cur, "cell_water_state"):
            cur.execute(
                "SELECT timestep_id FROM sim_timestep WHERE scenario_id=%s AND step_number=%s LIMIT 1",
                (scenario_id, step),
            )
            rec = cur.fetchone()
            if rec is None:
                return {
                    "scenario_id": scenario_id,
                    "step": step,
                    "minutes": 0,
                    "source": "no-data",
                    "cells": [],
                    "stats": {"max_depth": 0.0, "average_depth": 0.0, "flooded_cells": 0, "flooded_area_m2": 0.0},
                }
            timestep_id = rec["timestep_id"]
            if requested_cell_ids is None:
                cur.execute(
                    "SELECT cell_id::text, water_depth AS depth, water_surface_z, velocity_u, velocity_v "
                    "FROM cell_water_state WHERE timestep_id=%s LIMIT 2000",
                    (timestep_id,),
                )
            else:
                cur.execute(
                    "SELECT cell_id::text, water_depth AS depth, water_surface_z, velocity_u, velocity_v "
                    "FROM cell_water_state WHERE timestep_id=%s AND cell_id::text = ANY(%s) LIMIT 2000",
                    (timestep_id, requested_cell_ids),
                )
            states = [
                {
                    "cell_id": r["cell_id"],
                    "depth": float(r["depth"]),
                    "water_surface_z": float(r["water_surface_z"]),
                    "velocity_u": float(r["velocity_u"] or 0),
                    "velocity_v": float(r["velocity_v"] or 0),
                }
                for r in cur.fetchall()
            ]
            wet = sum(1 for r in states if r["depth"] >= 0.10)
            return {
                "scenario_id": scenario_id,
                "step": step,
                "minutes": 0,
                "source": "postgis" if states else "no-data",
                "cells": states,
                "stats": {
                    "max_depth": round(max((r["depth"] for r in states), default=0.0), 3),
                    "average_depth": round(sum(r["depth"] for r in states) / max(1, len(states)), 3),
                    "flooded_cells": wet,
                    "flooded_area_m2": None,
                },
            }

        return {
            "scenario_id": scenario_id,
            "step": step,
            "minutes": 0,
            "source": "no-table",
            "cells": [],
            "stats": {"max_depth": 0.0, "average_depth": 0.0, "flooded_cells": 0, "flooded_area_m2": 0.0},
        }


def read_conduit_flow_state(
    scenario_id: str,
    step: int,
    requested_conduit_ids: list[str] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
) -> dict[str, Any]:
    """Reads flow state and surcharge status for conduits at a given scenario step."""
    with get_connection() as con, con.cursor() as cur:
        # Check if new array-based series table exists
        if table_exists(cur, "sim_conduit_series"):
            arr_idx, timestep_id, _ = _resolve_step_meta(cur, scenario_id, step)
            ok, bbox_sql, bbox_params = _bbox_clip_clause(cur, bbox, "dc.geom")
            if not ok:
                return {
                    "scenario_id": scenario_id,
                    "step": step,
                    "timestep_id": timestep_id,
                    "source": "no-data",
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
            query = (
                f"SELECT cs.conduit_id, "
                f"       ROUND((cs.flows[%s])::numeric, 3) AS flow_rate, "
                f"       ROUND((cs.depths[%s])::numeric, 3) AS depth, "
                f"       ROUND((cs.capacity_ratios[%s])::numeric, 3) AS capacity_ratio, "
                f"       s.shape_type, s.dimension_1, s.dimension_2 "
                f"FROM sim_conduit_series cs "
                f"LEFT JOIN drainage_conduit dc ON cs.conduit_id = dc.conduit_id "
                f"LEFT JOIN conduit_section s ON dc.section_id = s.section_id "
                f"WHERE cs.scenario_id = %s AND array_length(cs.flows, 1) >= %s "
                f"{bbox_sql}"
            )
            params: list[Any] = [arr_idx, arr_idx, arr_idx, scenario_id, arr_idx, *bbox_params]
            if requested_conduit_ids is not None:
                query += "AND cs.conduit_id = ANY(%s) "
                params.append(requested_conduit_ids)
            query += "LIMIT 5000"

            cur.execute(query, tuple(params))
            conduits = []
            for r in cur.fetchall():
                q_flow = float(r["flow_rate"] or 0.0)
                c_depth = float(r["depth"] or 0.0)
                c_cap = float(r["capacity_ratio"] or 0.0)
                diam = float(r["dimension_1"] or 0.5)
                area = _conduit_wetted_area(r["shape_type"], r["dimension_1"], r["dimension_2"], c_depth)
                vel = round(abs(q_flow) / area, 2) if area > 1e-6 else 0.0
                status_info = classify_conduit_state(q_flow, c_depth, c_cap, diam)
                conduits.append({
                    "conduit_id": r["conduit_id"],
                    "flow_rate": round(q_flow, 3),
                    "depth": round(c_depth, 3),
                    "capacity_ratio": round(c_cap, 3),
                    "velocity": vel,
                    **status_info,
                })

            flow_sur_count = sum(1 for c in conduits if c["is_flow_surcharged"])
            backwater_count = sum(1 for c in conduits if c["is_full_backwater"])
            surcharged_count = flow_sur_count + backwater_count
            max_ratio = round(max((c["capacity_ratio"] for c in conduits), default=0.0), 3)
            max_flow = round(max((abs(c["flow_rate"]) for c in conduits), default=0.0), 3)

            return {
                "scenario_id": scenario_id,
                "step": step,
                "timestep_id": timestep_id,
                "source": "postgis" if conduits else "no-data",
                "conduits": conduits,
                "stats": {
                    "total_pipes": len(conduits),
                    "surcharged_pipes": surcharged_count,
                    "flow_surcharged_pipes": flow_sur_count,
                    "backwater_full_pipes": backwater_count,
                    "max_capacity_ratio": max_ratio,
                    "max_flow_rate": max_flow,
                },
            }

        # Fallback to legacy conduit_flow_state
        if not table_exists(cur, "conduit_flow_state"):
            return {
                "scenario_id": scenario_id,
                "step": step,
                "source": "no-table",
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

        cur.execute(
            "SELECT timestep_id FROM sim_timestep WHERE scenario_id=%s AND step_number=%s LIMIT 1",
            (scenario_id, step),
        )
        rec = cur.fetchone()
        if rec is None:
            return {
                "scenario_id": scenario_id,
                "step": step,
                "source": "no-data",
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
        timestep_id = rec["timestep_id"]

        if requested_conduit_ids is None:
            cur.execute(
                "SELECT conduit_id, flow_rate, depth, capacity_ratio, velocity "
                "FROM conduit_flow_state WHERE timestep_id=%s LIMIT 5000",
                (timestep_id,),
            )
        else:
            cur.execute(
                "SELECT conduit_id, flow_rate, depth, capacity_ratio, velocity "
                "FROM conduit_flow_state WHERE timestep_id=%s AND conduit_id = ANY(%s) LIMIT 5000",
                (timestep_id, requested_conduit_ids),
            )

        conduits = []
        for r in cur.fetchall():
            q_flow = float(r["flow_rate"] or 0.0)
            c_depth = float(r["depth"] or 0.0)
            c_cap = float(r["capacity_ratio"] or 0.0)
            status_info = classify_conduit_state(q_flow, c_depth, c_cap, 0.5)
            conduits.append({
                "conduit_id": r["conduit_id"],
                "flow_rate": round(q_flow, 3),
                "depth": round(c_depth, 3),
                "capacity_ratio": round(c_cap, 3),
                "velocity": round(float(r["velocity"] or 0.0), 3),
                **status_info,
            })

        flow_sur_count = sum(1 for c in conduits if c["is_flow_surcharged"])
        backwater_count = sum(1 for c in conduits if c["is_full_backwater"])
        surcharged_count = flow_sur_count + backwater_count
        max_ratio = round(max((c["capacity_ratio"] for c in conduits), default=0.0), 3)
        max_flow = round(max((abs(c["flow_rate"]) for c in conduits), default=0.0), 3)

        return {
            "scenario_id": scenario_id,
            "step": step,
            "timestep_id": timestep_id,
            "source": "postgis" if conduits else "no-data",
            "conduits": conduits,
            "stats": {
                "total_pipes": len(conduits),
                "surcharged_pipes": surcharged_count,
                "flow_surcharged_pipes": flow_sur_count,
                "backwater_full_pipes": backwater_count,
                "max_capacity_ratio": max_ratio,
                "max_flow_rate": max_flow,
            },
        }


def read_structural_loss_state(
    scenario_id: str,
    step: int,
    requested_structure_ids: list[str] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
) -> dict[str, Any]:
    """Reads building submersion depth and damage index at a given scenario step."""
    with get_connection() as con, con.cursor() as cur:
        # Check if new array-based series table exists
        if table_exists(cur, "sim_structure_loss"):
            arr_idx, timestep_id, _ = _resolve_step_meta(cur, scenario_id, step)
            ok, bbox_sql, bbox_params = _bbox_clip_clause(cur, bbox, "us.geom")
            if not ok:
                return {
                    "scenario_id": scenario_id,
                    "step": step,
                    "timestep_id": timestep_id,
                    "source": "no-data",
                    "structures": [],
                    "stats": {
                        "total_structures_evaluated": 0,
                        "submerged_structures": 0,
                        "average_damage_index": 0.0,
                        "max_submerged_depth": 0.0,
                        "critical_facilities_at_risk": 0,
                    },
                }
            query = (
                f"SELECT sl.structure_id, us.cell_id::text AS cell_id, us.usage_category, "
                f"       ROUND((sl.submerged_depths[%s])::numeric, 3) AS submerged_depth, "
                f"       ROUND((sl.damage_indices[%s])::numeric, 3) AS damage_index, "
                f"       ROUND(us.base_elevation::numeric, 2) AS base_elevation, "
                f"       ROUND((us.base_elevation + sl.submerged_depths[%s])::numeric, 2) AS water_surface_z "
                f"FROM sim_structure_loss sl "
                f"LEFT JOIN urban_structure us ON sl.structure_id = us.structure_id "
                f"WHERE sl.scenario_id = %s AND array_length(sl.submerged_depths, 1) >= %s "
                f"{bbox_sql}"
            )
            params: list[Any] = [arr_idx, arr_idx, arr_idx, scenario_id, arr_idx, *bbox_params]
            if requested_structure_ids is not None:
                query += "AND sl.structure_id = ANY(%s) "
                params.append(requested_structure_ids)
            query += "LIMIT 5000"

            cur.execute(query, tuple(params))
            by_structure: dict[str, dict[str, Any]] = {}
            for r in cur.fetchall():
                sub_d = round(float(r["submerged_depth"] or 0.0), 3)
                by_structure[r["structure_id"]] = {
                    "structure_id": r["structure_id"],
                    "cell_id": r["cell_id"],
                    "usage_category": r["usage_category"],
                    "submerged_depth": sub_d,
                    "damage_index": round(float(r["damage_index"] or 0.0), 3),
                    "base_elevation": float(r["base_elevation"]) if r["base_elevation"] is not None else None,
                    "water_surface_z": float(r["water_surface_z"]) if r["water_surface_z"] is not None and sub_d > 0 else None,
                }

            # Evaluate multi-cell footprint overlap (coverage >= 15% or primary cell_id) against wet cells
            # with slope clamp min(WSE - base_elevation, cell_depth + 0.30) to handle steep 20m cells cleanly.
            if table_exists(cur, "sim_cell_series") and table_exists(cur, "elevation_cell") and table_exists(cur, "urban_structure"):
                fp_expr = "us.geom_lod0" if column_exists(cur, "urban_structure", "geom_lod0") else "ST_Force2D(ST_GeometryN(us.geom, 1))"
                ov_query = (
                    f"WITH wet_cells AS ( "
                    f"    SELECT ec.cell_id, ec.geom, ec.z_ground, (cs.depths[%s])::real AS cell_depth "
                    f"    FROM sim_cell_series cs "
                    f"    JOIN elevation_cell ec ON cs.cell_id = ec.cell_id "
                    f"    WHERE cs.scenario_id = %s AND array_length(cs.depths, 1) >= %s AND cs.depths[%s] > 0.005 "
                    f") "
                    f"SELECT us.structure_id, us.cell_id::text, wc.cell_id::text AS wet_cell_id, us.usage_category, us.base_elevation, "
                    f"       wc.cell_depth, wc.z_ground, "
                    f"       ROUND((ST_Area(ST_Intersection(wc.geom, {fp_expr})) / GREATEST(ST_Area({fp_expr}), 0.1))::numeric, 3) AS coverage "
                    f"FROM wet_cells wc "
                    f"JOIN urban_structure us ON wc.geom && {fp_expr} AND ST_Intersects(wc.geom, {fp_expr}) "
                    f"WHERE 1=1 {bbox_sql}"
                )
                ov_params: list[Any] = [arr_idx, scenario_id, arr_idx, arr_idx, *bbox_params]
                if requested_structure_ids is not None:
                    ov_query += "AND us.structure_id = ANY(%s) "
                    ov_params.append(requested_structure_ids)
                cur.execute(ov_query, tuple(ov_params))
                for r in cur.fetchall():
                    cov = float(r["coverage"] or 0.0)
                    sid = r["structure_id"]
                    cell_d = float(r["cell_depth"] or 0.0)
                    wse = float(r["z_ground"] or 0.0) + cell_d
                    base_elev = float(r["base_elevation"] or 0.0)
                    if cov < 0.15 and r["wet_cell_id"] != r["cell_id"]:
                        # Skip edge sliver unless this cell is the structure's assigned cell
                        continue
                    sub_c = round(min(4.0, max(0.0, wse - base_elev), cell_d + 0.30), 3)
                    if sub_c <= 0.005:
                        continue
                    usage_cat = r["usage_category"]
                    vuln_mult = 1.5 if usage_cat == "HOSPITAL" else (1.2 if usage_cat == "COMMERCIAL" else 1.0)
                    dmg_idx = round(min(1.0, compute_damage_index(sub_c) * vuln_mult), 3)
                    prev = by_structure.get(sid)
                    if prev is None or sub_c > prev["submerged_depth"]:
                        by_structure[sid] = {
                            "structure_id": sid,
                            "usage_category": usage_cat,
                            "submerged_depth": sub_c,
                            "damage_index": dmg_idx,
                            "base_elevation": round(base_elev, 2),
                            "water_surface_z": round(wse, 2),
                            "cell_id": r["cell_id"],
                        }

            structures = list(by_structure.values())

            submerged = [s for s in structures if s["submerged_depth"] > 0.0]
            avg_damage = sum(s["damage_index"] for s in submerged) / max(1, len(submerged))
            max_depth = max((s["submerged_depth"] for s in structures), default=0.0)
            critical_count = sum(
                1 for s in submerged
                if s.get("usage_category") in ("HOSPITAL", "PUBLIC", "COMMERCIAL")
            )

            return {
                "scenario_id": scenario_id,
                "step": step,
                "timestep_id": timestep_id,
                "source": "postgis" if structures else "no-data",
                "structures": structures,
                "stats": {
                    "total_structures_evaluated": len(structures),
                    "submerged_structures": len(submerged),
                    "average_damage_index": round(avg_damage, 3),
                    "max_submerged_depth": round(max_depth, 3),
                    "critical_facilities_at_risk": critical_count,
                },
            }

        # Fallback to legacy structural_loss table
        if not table_exists(cur, "structural_loss"):
            return {
                "scenario_id": scenario_id,
                "step": step,
                "source": "no-table",
                "structures": [],
                "stats": {
                    "total_structures_evaluated": 0,
                    "submerged_structures": 0,
                    "average_damage_index": 0.0,
                    "max_submerged_depth": 0.0,
                    "critical_facilities_at_risk": 0,
                },
            }

        cur.execute(
            "SELECT timestep_id FROM sim_timestep WHERE scenario_id=%s AND step_number=%s LIMIT 1",
            (scenario_id, step),
        )
        rec = cur.fetchone()
        if rec is None:
            return {
                "scenario_id": scenario_id,
                "step": step,
                "source": "no-data",
                "structures": [],
                "stats": {
                    "total_structures_evaluated": 0,
                    "submerged_structures": 0,
                    "average_damage_index": 0.0,
                    "max_submerged_depth": 0.0,
                    "critical_facilities_at_risk": 0,
                },
            }
        timestep_id = rec["timestep_id"]

        query = (
            "SELECT sl.structure_id, us.usage_category, sl.submerged_depth, sl.damage_index "
            "FROM structural_loss sl "
            "LEFT JOIN urban_structure us ON sl.structure_id = us.structure_id "
            "WHERE sl.timestep_id = %s "
        )
        params: list[Any] = [timestep_id]
        if requested_structure_ids is not None:
            query += "AND sl.structure_id = ANY(%s) "
            params.append(requested_structure_ids)
        query += "LIMIT 5000"

        cur.execute(query, tuple(params))
        structures = [
            {
                "structure_id": r["structure_id"],
                "usage_category": r["usage_category"],
                "submerged_depth": round(float(r["submerged_depth"] or 0.0), 3),
                "damage_index": round(float(r["damage_index"] or 0.0), 3),
            }
            for r in cur.fetchall()
        ]

        submerged = [s for s in structures if s["submerged_depth"] > 0.0]
        avg_damage = sum(s["damage_index"] for s in structures) / max(1, len(structures))
        max_depth = max((s["submerged_depth"] for s in structures), default=0.0)
        critical_count = sum(
            1 for s in submerged
            if s.get("usage_category") in ("HOSPITAL", "PUBLIC", "COMMERCIAL")
        )

        return {
            "scenario_id": scenario_id,
            "step": step,
            "timestep_id": timestep_id,
            "source": "postgis" if structures else "no-data",
            "structures": structures,
            "stats": {
                "total_structures_evaluated": len(structures),
                "submerged_structures": len(submerged),
                "average_damage_index": round(avg_damage, 3),
                "max_submerged_depth": round(max_depth, 3),
                "critical_facilities_at_risk": critical_count,
            },
        }


def read_node_flow_state(
    scenario_id: str,
    step: int,
    requested_node_ids: list[str] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
) -> dict[str, Any]:
    """Reads manhole/junction surcharge, head and inflow at a given scenario step."""
    with get_connection() as con, con.cursor() as cur:
        if not table_exists(cur, "sim_node_series"):
            return {
                "scenario_id": scenario_id,
                "step": step,
                "source": "no-table",
                "nodes": [],
                "stats": {
                    "total_nodes": 0,
                    "surcharged_nodes": 0,
                    "max_head": 0.0,
                    "max_surcharge": 0.0,
                    "max_inflow": 0.0,
                },
            }

        arr_idx, timestep_id, _ = _resolve_step_meta(cur, scenario_id, step)
        ok, bbox_sql, bbox_params = _bbox_clip_clause(cur, bbox, "dn.geom")
        if not ok:
            return {
                "scenario_id": scenario_id,
                "step": step,
                "timestep_id": timestep_id,
                "source": "no-data",
                "nodes": [],
                "stats": {
                    "total_nodes": 0,
                    "surcharged_nodes": 0,
                    "max_head": 0.0,
                    "max_surcharge": 0.0,
                    "max_inflow": 0.0,
                },
            }
        join_sql = "JOIN drainage_node dn ON sns.node_id = dn.node_id " if bbox_sql else ""
        query = (
            f"SELECT sns.node_id, "
            f"       ROUND((sns.heads[%s])::numeric, 3) AS head, "
            f"       ROUND((sns.surcharges[%s])::numeric, 3) AS surcharge, "
            f"       ROUND((sns.inflows[%s])::numeric, 3) AS inflow "
            f"FROM sim_node_series AS sns "
            f"{join_sql}"
            f"WHERE sns.scenario_id = %s AND array_length(sns.heads, 1) >= %s "
            f"{bbox_sql}"
        )
        params: list[Any] = [arr_idx, arr_idx, arr_idx, scenario_id, arr_idx, *bbox_params]
        if requested_node_ids is not None:
            query += "AND sns.node_id = ANY(%s) "
            params.append(requested_node_ids)
        query += "ORDER BY sns.node_id ASC LIMIT 5000"

        cur.execute(query, tuple(params))
        nodes = [
            {
                "node_id": r["node_id"],
                "head": round(float(r["head"] or 0.0), 3),
                "surcharge": round(float(r["surcharge"] or 0.0), 3),
                "inflow": round(float(r["inflow"] or 0.0), 3),
                "is_surcharged": float(r["surcharge"] or 0.0) > 0.0,
            }
            for r in cur.fetchall()
        ]

        surcharged_count = sum(1 for n in nodes if n["is_surcharged"])
        max_head = round(max((n["head"] for n in nodes), default=0.0), 3)
        max_surcharge = round(max((n["surcharge"] for n in nodes), default=0.0), 3)
        max_inflow = round(max((n["inflow"] for n in nodes), default=0.0), 3)

        return {
            "scenario_id": scenario_id,
            "step": step,
            "timestep_id": timestep_id,
            "source": "postgis" if nodes else "no-data",
            "nodes": nodes,
            "stats": {
                "total_nodes": len(nodes),
                "surcharged_nodes": surcharged_count,
                "max_head": max_head,
                "max_surcharge": max_surcharge,
                "max_inflow": max_inflow,
            },
        }


def _empty_building_3d_metrics(
    source: str,
    limit: int,
    offset: int,
    total_matching: int = 0,
) -> dict[str, Any]:
    return {
        "source": source,
        "buildings": [],
        "stats": {
            "total_buildings": 0,
            "total_matching_buildings": total_matching,
            "limit": limit,
            "offset": offset,
            "closed_solids": 0,
            "valid_outward_solids": 0,
            "total_footprint_area_m2": 0.0,
            "total_lod1_volume_m3": 0.0,
            "total_solid_volume_m3": 0.0,
        },
    }


def _polyhedral_surface_metrics(
    faces_geojson: list[dict[str, Any]] | None,
) -> tuple[float | None, float | None]:
    """Computes exact 3D surface area (Newell) and signed solid volume (Gauss Divergence)."""
    if not faces_geojson:
        return None, None
    ox = oy = oz = None
    for face in faces_geojson:
        coords = face.get("coordinates") if isinstance(face, dict) else None
        if coords and coords[0]:
            ox, oy, oz = coords[0][0][0], coords[0][0][1], coords[0][0][2]
            break
    if ox is None:
        return None, None

    total_area = 0.0
    vol6 = 0.0
    for face in faces_geojson:
        coords = face.get("coordinates") if isinstance(face, dict) else None
        if not coords:
            continue
        for r_idx, ring in enumerate(coords):
            n = len(ring) - 1
            if n < 3:
                continue
            cx = cy = cz = 0.0
            p0x, p0y, p0z = ring[0][0] - ox, ring[0][1] - oy, ring[0][2] - oz
            for i in range(n):
                ax, ay, az = ring[i][0] - ox, ring[i][1] - oy, ring[i][2] - oz
                bx, by, bz = ring[i + 1][0] - ox, ring[i + 1][1] - oy, ring[i + 1][2] - oz
                cx += ay * bz - az * by
                cy += az * bx - ax * bz
                cz += ax * by - ay * bx
            face_area = 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)
            total_area += face_area if r_idx == 0 else -face_area
            vol6 += p0x * cx + p0y * cy + p0z * cz
    return round(total_area, 2), round(vol6 / 6.0, 2)


def read_building_3d_metrics(
    bbox: tuple[float, float, float, float] | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Reads paginated SFCGAL 3D building volume, 3D surface area, and orientation checks."""
    safe_limit = max(1, min(int(limit), 500))
    safe_offset = max(0, int(offset))

    with get_connection() as con, con.cursor() as cur:
        has_mv = table_exists(cur, "mv_building_3d_metrics")
        has_view = table_exists(cur, "v_building_3d_metrics")
        if not has_mv and not has_view:
            return _empty_building_3d_metrics("no-view", safe_limit, safe_offset)

        target_rel = "mv_building_3d_metrics" if has_mv else "v_building_3d_metrics"
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name=%s",
            (target_rel,),
        )
        rel_cols = {r["column_name"] for r in cur.fetchall()}

        clip: tuple[float, float, float, float] | None = None
        where_clause = ""
        where_params: list[Any] = []
        if bbox is not None:
            resolved = _resolve_clip(cur, bbox)
            if resolved is None:
                return _empty_building_3d_metrics("no-data", safe_limit, safe_offset)
            _, clip = resolved
            if clip[0] > clip[2] or clip[1] > clip[3]:
                return _empty_building_3d_metrics("no-data", safe_limit, safe_offset)
            where_clause = "WHERE geom && ST_MakeEnvelope(%s, %s, %s, %s, 25832) "
            where_params.extend(clip)

        count_rel = "mv_building_3d_metrics" if has_mv else "urban_structure"
        cur.execute(f"SELECT COUNT(*) AS n FROM {count_rel} {where_clause}", tuple(where_params))
        total_matching = int(cur.fetchone()["n"] or 0)
        if total_matching == 0 or safe_offset >= total_matching:
            return _empty_building_3d_metrics("no-data", safe_limit, safe_offset, total_matching=total_matching)

        opt_cols = [
            (c if c in rel_cols else f"NULL AS {c}")
            for c in ("eave_height", "ridge_height", "roof_type", "height_source", "lod1_volume_m3")
        ]
        params: list[Any] = list(where_params)
        params.extend([safe_limit, safe_offset])

        if has_mv:
            query = (
                f"SELECT structure_id, cell_id::text, usage_category, base_elevation, height, "
                f"       {', '.join(opt_cols)}, "
                f"       footprint_area_m2, surface_area_3d_m2, solid_volume_m3, "
                f"       is_closed_solid, has_valid_outward_orientation, "
                f"       NULL::json AS faces_geojson "
                f"FROM mv_building_3d_metrics {where_clause}"
                f"ORDER BY structure_id ASC LIMIT %s OFFSET %s"
            )
        else:
            cur.execute("SET LOCAL statement_timeout = 15000")
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='urban_structure'"
            )
            us_cols = {r["column_name"] for r in cur.fetchall()}
            opt_us_cols = [
                (f"t.{c}" if c in us_cols else f"NULL AS {c}")
                for c in ("eave_height", "ridge_height", "roof_type", "height_source")
            ]
            fp_expr = (
                "COALESCE(ST_Area(ST_Force2D(t.geom_lod0)), ST_Area(ST_Force2D(t.geom)))"
                if "geom_lod0" in us_cols
                else "ST_Area(ST_Force2D(t.geom))"
            )
            query = (
                f"WITH target AS MATERIALIZED ("
                f"    SELECT * FROM urban_structure "
                f"    {where_clause}"
                f"    ORDER BY structure_id ASC LIMIT %s OFFSET %s"
                f") "
                f"SELECT t.structure_id, t.cell_id::text, t.usage_category, t.base_elevation, t.height, "
                f"       {', '.join(opt_us_cols)}, "
                f"       ROUND({fp_expr}::numeric, 2) AS footprint_area_m2, "
                f"       NULL::numeric AS surface_area_3d_m2, "
                f"       ROUND((({fp_expr}) * t.height)::numeric, 2) AS lod1_volume_m3, "
                f"       NULL::numeric AS solid_volume_m3, "
                f"       ST_IsClosed(t.geom) AS is_closed_solid, "
                f"       NULL::boolean AS has_valid_outward_orientation, "
                f"       (SELECT json_agg(ST_AsGeoJSON(d.geom)::json) FROM ST_Dump(t.geom) d) AS faces_geojson "
                f"FROM target t "
                f"ORDER BY t.structure_id ASC"
            )

        cur.execute(query, tuple(params))
        buildings = []
        for r in cur.fetchall():
            is_closed = bool(r["is_closed_solid"])
            if has_mv:
                surface_area_3d = float(r["surface_area_3d_m2"]) if r["surface_area_3d_m2"] is not None else None
                solid_volume = float(r["solid_volume_m3"]) if r["solid_volume_m3"] is not None else None
                has_valid_outward = bool(r["has_valid_outward_orientation"])
            else:
                area_3d, signed_vol = _polyhedral_surface_metrics(r.get("faces_geojson"))
                surface_area_3d = area_3d
                solid_volume = signed_vol if (is_closed and signed_vol is not None) else None
                has_valid_outward = bool(is_closed and signed_vol is not None and signed_vol > 0)

            buildings.append(
                {
                    "structure_id": r["structure_id"],
                    "cell_id": r["cell_id"],
                    "usage_category": r["usage_category"],
                    "base_elevation": float(r["base_elevation"]),
                    "height": float(r["height"]),
                    "eave_height": float(r["eave_height"]) if r["eave_height"] is not None else None,
                    "ridge_height": float(r["ridge_height"]) if r["ridge_height"] is not None else None,
                    "roof_type": r["roof_type"],
                    "height_source": r["height_source"],
                    "footprint_area_m2": float(r["footprint_area_m2"] or 0.0),
                    "surface_area_3d_m2": surface_area_3d,
                    "lod1_volume_m3": float(r["lod1_volume_m3"]) if r["lod1_volume_m3"] is not None else None,
                    "solid_volume_m3": solid_volume,
                    "is_closed_solid": is_closed,
                    "has_valid_outward_orientation": has_valid_outward,
                }
            )
        return {
            "source": "postgis" if buildings else "no-data",
            "buildings": buildings,
            "stats": {
                "total_buildings": len(buildings),
                "total_matching_buildings": total_matching,
                "limit": safe_limit,
                "offset": safe_offset,
                "closed_solids": sum(1 for b in buildings if b["is_closed_solid"]),
                "valid_outward_solids": sum(1 for b in buildings if b["has_valid_outward_orientation"]),
                "total_footprint_area_m2": round(sum(b["footprint_area_m2"] for b in buildings), 2),
                "total_lod1_volume_m3": round(sum(b["lod1_volume_m3"] or 0.0 for b in buildings), 2),
                "total_solid_volume_m3": round(sum(b["solid_volume_m3"] or 0.0 for b in buildings), 2),
            },
        }


def read_basin_flood_summary(scenario_id: str, bbox: tuple[float, float, float, float] | None = None) -> dict[str, Any]:
    """Reads basin-level flooded cell/building counts and flood water volume from v_basin_flood_summary."""
    with get_connection() as con, con.cursor() as cur:
        if not table_exists(cur, "v_basin_flood_summary"):
            return {"scenario_id": scenario_id, "source": "no-view", "basins": []}

        query = (
            "SELECT v.basin_id, v.basin_name, v.basin_area_m2, v.total_buildings, "
            "       v.flooded_cell_count, v.flooded_area_m2, v.flood_water_volume_m3, "
            "       v.max_cell_depth_m, v.flooded_building_count, v.critical_buildings_at_risk, "
            "       v.max_submerged_depth_m, v.avg_damage_index "
            "FROM v_basin_flood_summary AS v "
        )
        params: list[Any] = []
        where_clauses = ["v.scenario_id = %s"]
        params.append(scenario_id)

        if bbox is not None:
            resolved = _resolve_clip(cur, bbox)
            if resolved is None:
                return {"scenario_id": scenario_id, "source": "no-data", "basins": []}
            _, clip = resolved
            if clip[0] > clip[2] or clip[1] > clip[3]:
                return {"scenario_id": scenario_id, "source": "no-data", "basins": []}
            query += "JOIN drainage_basin AS db ON v.basin_id = db.basin_id "
            where_clauses.append("db.geom && ST_MakeEnvelope(%s, %s, %s, %s, 25832)")
            params.extend(clip)

        query += "WHERE " + " AND ".join(where_clauses)
        query += " ORDER BY v.flooded_building_count DESC, v.flood_water_volume_m3 DESC LIMIT 1000"

        cur.execute(query, tuple(params))
        basins = [
            {
                "basin_id": r["basin_id"],
                "basin_name": r["basin_name"],
                "basin_area_m2": float(r["basin_area_m2"] or 0.0),
                "total_buildings": int(r["total_buildings"] or 0),
                "flooded_cell_count": int(r["flooded_cell_count"] or 0),
                "flooded_area_m2": float(r["flooded_area_m2"] or 0.0),
                "flood_water_volume_m3": float(r["flood_water_volume_m3"] or 0.0),
                "max_cell_depth_m": float(r["max_cell_depth_m"] or 0.0),
                "flooded_building_count": int(r["flooded_building_count"] or 0),
                "critical_buildings_at_risk": int(r["critical_buildings_at_risk"] or 0),
                "max_submerged_depth_m": float(r["max_submerged_depth_m"] or 0.0),
                "avg_damage_index": float(r["avg_damage_index"] or 0.0),
            }
            for r in cur.fetchall()
        ]
        return {
            "scenario_id": scenario_id,
            "source": "postgis" if basins else "no-data",
            "basins": basins,
        }


def read_conduit_building_proximity(
    scenario_id: str,
    buffer_m: float = 5.0,
    only_surcharged: bool = False,
    bbox: tuple[float, float, float, float] | None = None,
) -> dict[str, Any]:
    """Finds 3D conduit-to-building proximity pairs using ST_Buffer, ST_Extrude, ST_3DIntersects, and ST_3DDistance."""
    with get_connection() as con, con.cursor() as cur:
        if not table_exists(cur, "drainage_conduit") or not table_exists(cur, "urban_structure"):
            return {
                "scenario_id": scenario_id,
                "source": "no-table",
                "pairs": [],
                "stats": {
                    "buffer_m": buffer_m,
                    "total_pairs": 0,
                    "unique_structures": 0,
                    "surcharged_pairs": 0,
                    "direct_3d_intersections": 0,
                },
            }

        has_series = table_exists(cur, "sim_conduit_series")
        fp_expr = "us.geom_lod0" if column_exists(cur, "urban_structure", "geom_lod0") else "ST_Force2D(ST_GeometryN(us.geom, 1))"
        where_clauses = [
            f"dc.geom && ST_Expand({fp_expr}, %s)",
            f"ST_DWithin(ST_Force2D(dc.geom), {fp_expr}, %s)",
        ]
        params: list[Any] = [buffer_m, buffer_m, buffer_m, buffer_m, buffer_m]
        if has_series:
            series_join = (
                "LEFT JOIN sim_conduit_series AS scs "
                "ON scs.conduit_id = dc.conduit_id AND scs.scenario_id = %s "
            )
            series_cols = "scs.max_capacity_ratio"
            params = [buffer_m, buffer_m, buffer_m, scenario_id, buffer_m, buffer_m]
            if only_surcharged:
                where_clauses.append("COALESCE(scs.max_capacity_ratio, 0.0) >= 1.0")
        else:
            series_join = ""
            series_cols = "NULL::real AS max_capacity_ratio"

        if bbox is not None:
            resolved = _resolve_clip(cur, bbox)
            if resolved is None:
                return {
                    "scenario_id": scenario_id,
                    "source": "no-data",
                    "pairs": [],
                    "stats": {
                        "buffer_m": buffer_m,
                        "total_pairs": 0,
                        "unique_structures": 0,
                        "surcharged_pairs": 0,
                        "direct_3d_intersections": 0,
                    },
                }
            _, clip = resolved
            if clip[0] > clip[2] or clip[1] > clip[3]:
                return {
                    "scenario_id": scenario_id,
                    "source": "no-data",
                    "pairs": [],
                    "stats": {
                        "buffer_m": buffer_m,
                        "total_pairs": 0,
                        "unique_structures": 0,
                        "surcharged_pairs": 0,
                        "direct_3d_intersections": 0,
                    },
                }
            where_clauses.append(f"{fp_expr} && ST_MakeEnvelope(%s, %s, %s, %s, 25832)")
            params.extend(clip)

        query = (
            f"SELECT dc.conduit_id, dc.start_node_id, dc.end_node_id, "
            f"       cs.shape_type, cs.dimension_1 AS diameter_m, {series_cols}, "
            f"       us.structure_id, us.usage_category, "
            f"       ROUND(ST_Distance({fp_expr}, ST_Force2D(dc.geom))::numeric, 3) AS distance_2d_m, "
            f"       ROUND(ST_3DDistance(us.geom, dc.geom)::numeric, 3) AS distance_3d_m, "
            f"       ST_3DIntersects(us.geom, dc.geom) AS direct_3d_intersects, "
            f"       ST_3DIntersects( "
            f"           us.geom, "
            f"           ST_Translate( "
            f"               ST_Extrude( "
            f"                   ST_Buffer(ST_Force2D(dc.geom), %s, 'quad_segs=4'), "
            f"                   0, 0, GREATEST(1.0, (ST_ZMax(dc.geom) - ST_ZMin(dc.geom)) + (2.0 * %s)) "
            f"               ), "
            f"               0, 0, ST_ZMin(dc.geom) - %s "
            f"           ) "
            f"       ) AS corridor_3d_intersects "
            f"FROM drainage_conduit AS dc "
            f"LEFT JOIN conduit_section AS cs ON dc.section_id = cs.section_id "
            f"{series_join}"
            f"JOIN urban_structure AS us ON {' AND '.join(where_clauses)} "
            f"ORDER BY distance_3d_m ASC, dc.conduit_id ASC "
            f"LIMIT 2000"
        )
        cur.execute(query, tuple(params))
        pairs = []
        for r in cur.fetchall():
            cap = float(r["max_capacity_ratio"]) if r["max_capacity_ratio"] is not None else None
            pairs.append({
                "conduit_id": r["conduit_id"],
                "start_node_id": r["start_node_id"],
                "end_node_id": r["end_node_id"],
                "shape_type": r["shape_type"],
                "diameter_m": float(r["diameter_m"]) if r["diameter_m"] is not None else None,
                "max_capacity_ratio": round(cap, 3) if cap is not None else None,
                "is_surcharged": (cap or 0.0) >= 1.0,
                "structure_id": r["structure_id"],
                "usage_category": r["usage_category"],
                "distance_2d_m": float(r["distance_2d_m"] or 0.0),
                "distance_3d_m": float(r["distance_3d_m"] or 0.0),
                "direct_3d_intersects": bool(r["direct_3d_intersects"]),
                "corridor_3d_intersects": bool(r["corridor_3d_intersects"]),
            })

        return {
            "scenario_id": scenario_id,
            "source": "postgis" if pairs else "no-data",
            "pairs": pairs,
            "stats": {
                "buffer_m": buffer_m,
                "total_pairs": len(pairs),
                "unique_structures": len({p["structure_id"] for p in pairs}),
                "surcharged_pairs": sum(1 for p in pairs if p["is_surcharged"]),
                "direct_3d_intersections": sum(1 for p in pairs if p["direct_3d_intersects"]),
            },
        }


def read_flood_buffer_exposure(
    scenario_id: str,
    buffer_m: float = 10.0,
    depth_threshold: float = 0.10,
    bbox: tuple[float, float, float, float] | None = None,
) -> dict[str, Any]:
    """Identifies structures intersecting an ST_Buffer hazard zone around flooded elevation cells."""
    with get_connection() as con, con.cursor() as cur:
        if not table_exists(cur, "sim_cell_series") or not table_exists(cur, "urban_structure"):
            return {
                "scenario_id": scenario_id,
                "source": "no-table",
                "structures": [],
                "stats": {
                    "buffer_m": buffer_m,
                    "depth_threshold_m": depth_threshold,
                    "total_exposed_structures": 0,
                    "directly_flooded_structures": 0,
                    "buffer_only_risk_structures": 0,
                },
            }

        fp_expr = "us.geom_lod0" if column_exists(cur, "urban_structure", "geom_lod0") else "ST_Force2D(ST_GeometryN(us.geom, 1))"
        params: list[Any] = [buffer_m, buffer_m, scenario_id, depth_threshold]
        bbox_clause = ""
        if bbox is not None:
            resolved = _resolve_clip(cur, bbox)
            if resolved is None:
                return {
                    "scenario_id": scenario_id,
                    "source": "no-data",
                    "structures": [],
                    "stats": {
                        "buffer_m": buffer_m,
                        "depth_threshold_m": depth_threshold,
                        "total_exposed_structures": 0,
                        "directly_flooded_structures": 0,
                        "buffer_only_risk_structures": 0,
                    },
                }
            _, clip = resolved
            if clip[0] > clip[2] or clip[1] > clip[3]:
                return {
                    "scenario_id": scenario_id,
                    "source": "no-data",
                    "structures": [],
                    "stats": {
                        "buffer_m": buffer_m,
                        "depth_threshold_m": depth_threshold,
                        "total_exposed_structures": 0,
                        "directly_flooded_structures": 0,
                        "buffer_only_risk_structures": 0,
                    },
                }
            bbox_clause = f"AND {fp_expr} && ST_MakeEnvelope(%s, %s, %s, %s, 25832) "
            params.extend(clip)

        query = (
            f"SELECT us.structure_id, us.cell_id::text, us.usage_category, us.base_elevation, "
            f"       ROUND(MIN(ST_Distance({fp_expr}, ST_Force2D(ec.geom)))::numeric, 2) AS nearest_flood_distance_m, "
            f"       ROUND(MAX(scs.max_depth)::numeric, 3) AS max_nearby_flood_depth_m, "
            f"       COALESCE(MAX(sl.max_submerged_depth), 0.0) AS max_submerged_depth_m, "
            f"       COALESCE(MAX(sl.max_damage_index), 0.0) AS max_damage_index "
            f"FROM sim_cell_series AS scs "
            f"JOIN elevation_cell AS ec ON scs.cell_id = ec.cell_id "
            f"JOIN urban_structure AS us "
            f"  ON {fp_expr} && ST_Expand(ec.geom, %s) "
            f" AND ST_Intersects({fp_expr}, ST_Buffer(ST_Force2D(ec.geom), %s, 'quad_segs=4')) "
            f"LEFT JOIN sim_structure_loss AS sl "
            f"  ON sl.scenario_id = scs.scenario_id AND sl.structure_id = us.structure_id "
            f"WHERE scs.scenario_id = %s AND scs.max_depth >= %s "
            f"{bbox_clause}"
            f"GROUP BY us.structure_id, us.cell_id, us.usage_category, us.base_elevation "
            f"ORDER BY max_submerged_depth_m DESC, nearest_flood_distance_m ASC, us.structure_id ASC "
            f"LIMIT 2000"
        )
        cur.execute(query, tuple(params))
        structures = []
        for r in cur.fetchall():
            sub_depth = float(r["max_submerged_depth_m"] or 0.0)
            is_direct = sub_depth > 0.0
            structures.append({
                "structure_id": r["structure_id"],
                "cell_id": r["cell_id"],
                "usage_category": r["usage_category"],
                "base_elevation": float(r["base_elevation"]),
                "nearest_flood_distance_m": float(r["nearest_flood_distance_m"] or 0.0),
                "max_nearby_flood_depth_m": float(r["max_nearby_flood_depth_m"] or 0.0),
                "max_submerged_depth_m": round(sub_depth, 3),
                "max_damage_index": round(float(r["max_damage_index"] or 0.0), 3),
                "is_directly_flooded": is_direct,
                "exposure_tier": "DIRECT_FLOOD" if is_direct else f"BUFFER_{int(round(buffer_m))}M_RISK",
            })

        direct_cnt = sum(1 for s in structures if s["is_directly_flooded"])
        return {
            "scenario_id": scenario_id,
            "source": "postgis" if structures else "no-data",
            "structures": structures,
            "stats": {
                "buffer_m": buffer_m,
                "depth_threshold_m": depth_threshold,
                "total_exposed_structures": len(structures),
                "directly_flooded_structures": direct_cnt,
                "buffer_only_risk_structures": len(structures) - direct_cnt,
            },
        }



