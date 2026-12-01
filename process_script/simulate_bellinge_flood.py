#!/usr/bin/env python3
"""
Bellinge 1D-2D Coupled Hydrodynamic Flood Simulation Engine (PySWMM + LiDAR DEM)
Couples:
  1. 1D EPA SWMM 5 Dynamic Wave Engine (pyswmm on BellingeSWMM_v021_nopervious.inp +
     observed rain gauges rg5425/rg5427 from rg_bellinge_Jun2010_Aug2021.dat)
  2. 2D Vectorized Overland Diffusive Wave Routing on 0.4 m -> 20 m DHYMRAIN LiDAR DEM
     with pervious soil infiltration and 2D->1D inlet grate recapture
  3. 3D Building Inundation & Vulnerability Loss (USACE depth-damage curves)
Outputs:
  - database/insert_simulation_results.sql (batched PostgreSQL arrays matching schema.sql)
"""
from __future__ import annotations

import math
import os
import re
import sqlite3
import struct
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from PIL import Image
from pyswmm import Links, Nodes, Simulation, Subcatchments

WORKSPACE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = WORKSPACE_DIR.parent
SWMM_INP = PROJECT_ROOT / "source_data/12513428/7_SWMM/BellingeSWMM_v021_nopervious.inp"
RAIN_DAT = PROJECT_ROOT / "source_data/12513428/7_SWMM/rg_bellinge_Jun2010_Aug2021.dat"
BUILDINGS_GPKG = PROJECT_ROOT / "processed_data/bellinge_buildings.pgkg.gpkg"
DEM_DIR = PROJECT_ROOT / "source_data/6_Digital Height model (rain)"
OUTPUT_SQL = PROJECT_ROOT / "database/insert_simulation_results.sql"

SRID = 25832
CRS_NAME = "ETRS89 / UTM Zone 32N"
VERTICAL_DATUM = "DVR90"

# Option C Hybrid Scenarios: 3 Real Unmodified Observed Events (1.0x) + 2 Scaled Extreme Cloudbursts
SCENARIOS = [
    {
        "id": "BELLINGE_HIST_2013_W",
        "return_period": 2,
        "tide_regime": "FREE_OUTFALL",
        "scf": 1.00,
        "start_dt": datetime(2013, 8, 12, 9, 15, 0),
        "description": "2013-08-12 Observed West Storm (SWMM DYNWAVE · rg5425 132 mm/h, 1.0x)",
    },
    {
        "id": "BELLINGE_HIST_2021_E",
        "return_period": 5,
        "tide_regime": "FREE_OUTFALL",
        "scf": 1.00,
        "start_dt": datetime(2021, 8, 9, 11, 50, 0),
        "description": "2021-08-09 Observed East Cloudburst (SWMM DYNWAVE · rg5427 204 mm/h, 1.0x)",
    },
    {
        "id": "BELLINGE_HIST_2012",
        "return_period": 10,
        "tide_regime": "FREE_OUTFALL",
        "scf": 1.00,
        "start_dt": datetime(2012, 6, 29, 6, 0, 0),
        "description": "2012-06-29 Observed Basin Cloudburst (SWMM DYNWAVE · rg5425/rg5427 1.0x)",
    },
    {
        "id": "BELLINGE_STORM_25YR",
        "return_period": 25,
        "tide_regime": "FREE_OUTFALL",
        "scf": 1.75,
        "start_dt": datetime(2012, 6, 29, 6, 0, 0),
        "description": "25-Year Design Cloudburst (SWMM DYNWAVE · 2012-06-29 Event x1.75)",
    },
    {
        "id": "BELLINGE_STORM_100YR",
        "return_period": 100,
        "tide_regime": "FREE_OUTFALL",
        "scf": 2.60,
        "start_dt": datetime(2012, 6, 29, 6, 0, 0),
        "description": "100-Year Extreme Cloudburst (SWMM DYNWAVE · 2012-06-29 Event x2.60)",
    },
    {
        "id": "BELLINGE_STORM_250YR",
        "return_period": 250,
        "tide_regime": "FREE_OUTFALL",
        "scf": 3.40,
        "start_dt": datetime(2012, 6, 29, 6, 0, 0),
        "description": "250-Year Extreme Cloudburst (SWMM DYNWAVE · 2012-06-29 Event x3.40)",
    },
    {
        "id": "BELLINGE_STORM_500YR",
        "return_period": 500,
        "tide_regime": "FREE_OUTFALL",
        "scf": 4.20,
        "start_dt": datetime(2012, 6, 29, 6, 0, 0),
        "description": "500-Year Superstorm Cloudburst (SWMM DYNWAVE · 2012-06-29 Event x4.20)",
    },
    {
        "id": "BELLINGE_STORM_1000YR",
        "return_period": 1000,
        "tide_regime": "FREE_OUTFALL",
        "scf": 5.20,
        "start_dt": datetime(2012, 6, 29, 6, 0, 0),
        "description": "1000-Year Catastrophic Cloudburst (SWMM DYNWAVE · 2012-06-29 Event x5.20)",
    },
]

WARMUP_MINUTES = 30
TOTAL_STEPS = 60
DT_SECONDS = 60

# Overland 20 m DEM grid covering unified Bellinge study area (32.56 km^2)
GRID_RES = 20.0
BBOX = (579400.0, 6131700.0, 586800.0, 6136100.0)  # min_x, min_y, max_x, max_y
INFIL_RATE_MM_H = 10.0  # Matches elevation_cell.infiltration_rate (mm/h)


def to_pg_array(arr: list[float], precision: int = 3) -> str:
    """Converts a numeric list to a PostgreSQL array literal."""
    return "'{" + ",".join(f"{v:.{precision}f}" for v in arr) + "}'"


class SqlBatchWriter:
    """Buffers multi-row PostgreSQL INSERT statements and flushes in fixed batches."""

    def __init__(self, file_handle, batch_size: int = 500):
        self.file = file_handle
        self.batch_size = batch_size
        self.buffers: dict[str, list[str]] = defaultdict(list)
        self.headers: dict[str, tuple[str, str]] = {}

    def register_table(self, table_name: str, columns: str, on_conflict: str = "") -> None:
        self.headers[table_name] = (columns, on_conflict)

    def add_row(self, table_name: str, value_str: str) -> None:
        self.buffers[table_name].append(value_str)
        if len(self.buffers[table_name]) >= self.batch_size:
            self.flush_table(table_name)

    def flush_table(self, table_name: str) -> None:
        rows = self.buffers[table_name]
        if not rows:
            return
        cols, on_conflict = self.headers[table_name]
        conflict_str = f" {on_conflict}" if on_conflict else ""
        self.file.write(f"INSERT INTO {table_name} ({cols}) VALUES\n")
        self.file.write(",\n".join(rows))
        self.file.write(f"{conflict_str};\n\n")
        self.buffers[table_name] = []

    def flush_all(self) -> None:
        for table_name in list(self.buffers.keys()):
            self.flush_table(table_name)


_tif_cache: dict[Path, np.ndarray | None] = {}


def get_elevation_at(x: float, y: float) -> float:
    """Samples 0.4 m DHYMRAIN LiDAR DEM ground elevation (DVR90 meters) at UTM (x, y)."""
    tx = int(x // 1000)
    ty = int(y // 1000)
    folder = "DHYM-rain_613_58_TIF_UTM32-ETRS89" if tx >= 580 else "DHYM-rain_613_57_TIF_UTM32-ETRS89"
    tif_path = DEM_DIR / folder / f"DHYMRAIN_1km_{ty}_{tx}.tif"
    if tif_path not in _tif_cache:
        try:
            _tif_cache[tif_path] = np.array(Image.open(tif_path)) if tif_path.exists() else None
        except Exception:
            _tif_cache[tif_path] = None
    arr = _tif_cache[tif_path]
    if arr is None:
        return 25.0
    col = int((x - tx * 1000) / 0.4)
    row = int(((ty + 1) * 1000 - y) / 0.4)
    if 0 <= row < arr.shape[0] and 0 <= col < arr.shape[1]:
        val = float(arr[row, col])
        if not math.isnan(val) and val > -9000:
            return val
    return 25.0


def parse_static_swmm_metadata() -> tuple[
    dict[str, tuple[float, float]],
    list[str],
    dict[str, float],
]:
    """Reads node coordinates, conduit IDs, and Manning full-pipe capacities (m^3/s) from SWMM .inp."""
    coords: dict[str, tuple[float, float]] = {}
    node_elevs: dict[str, float] = {}
    conduits: dict[str, tuple[str, str, float, float]] = {}
    conduit_ids: list[str] = []
    sections: dict[str, tuple[str, float, float]] = {}

    cur = None
    with open(SWMM_INP, "r", encoding="latin-1") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith(";"):
                continue
            if line.startswith("[") and line.endswith("]"):
                cur = line
                continue
            toks = line.split()
            if not toks:
                continue
            if cur == "[COORDINATES]" and len(toks) >= 3:
                coords[toks[0]] = (float(toks[1]), float(toks[2]))
            elif cur in ("[JUNCTIONS]", "[STORAGE]", "[OUTFALLS]") and len(toks) >= 2:
                node_elevs[toks[0]] = float(toks[1])
            elif cur == "[CONDUITS]" and len(toks) >= 5:
                cid = toks[0]
                conduits[cid] = (toks[1], toks[2], max(5.0, float(toks[3])), max(0.008, float(toks[4])))
                conduit_ids.append(cid)
            elif cur == "[XSECTIONS]" and len(toks) >= 3:
                shape = toks[1]
                try:
                    d1 = float(toks[2])
                except ValueError:
                    d1 = 0.5
                try:
                    d2 = float(toks[3]) if len(toks) > 3 else 0.0
                except ValueError:
                    d2 = d1 * 0.67 if shape == "CUSTOM" else d1
                sections[toks[0]] = (shape, d1, d2)

    pipe_qcap: dict[str, float] = {}
    for cid, (u, v, length, roughness) in conduits.items():
        zu = node_elevs.get(u, 25.0)
        zv = node_elevs.get(v, 24.5)
        slope = max(0.0005, abs(zu - zv) / length)
        shape, d1, d2 = sections.get(cid, ("CIRCULAR", 0.5, 0.0))
        if shape in ("RECT_CLOSED", "RECT_OPEN"):
            w = d2 if d2 > 0 else d1
            area = max(0.01, w * d1)
            perim = 2.0 * w + (2.0 * d1 if shape == "RECT_CLOSED" else d1)
            r_hyd = area / max(0.05, perim)
        elif shape == "CUSTOM":
            w = d2 if d2 > 0 else d1 * 0.67
            area = max(0.01, math.pi * (w * 0.5) * (d1 * 0.5))
            r_hyd = max(0.02, 0.22 * d1)
        else:
            area = max(0.01, math.pi * (d1 * 0.5) ** 2)
            r_hyd = max(0.02, d1 / 4.0)
        pipe_qcap[cid] = max(0.01, (1.0 / roughness) * area * (r_hyd ** (2.0 / 3.0)) * math.sqrt(slope))

    return coords, conduit_ids, pipe_qcap


def load_dem_and_buildings(coords: dict[str, tuple[float, float]]):
    """Builds the 20 m overland DEM grid, maps drainage nodes to cells, and indexes buildings."""
    min_x, min_y, max_x, max_y = BBOX
    nx = int((max_x - min_x) / GRID_RES)
    ny = int((max_y - min_y) / GRID_RES)

    elev_matrix = np.zeros((nx, ny), dtype=np.float32)
    cell_id_grid = np.zeros((nx, ny), dtype=np.int32)
    cells: list[tuple[int, float, float, float]] = []

    cid = 1
    for i in range(nx):
        x = min_x + i * GRID_RES
        for j in range(ny):
            y = min_y + j * GRID_RES
            z = get_elevation_at(x + GRID_RES * 0.5, y + GRID_RES * 0.5)
            elev_matrix[i, j] = z
            cell_id_grid[i, j] = cid
            cells.append((cid, x, y, z))
            cid += 1

    node_to_cell: dict[str, tuple[int, int]] = {}
    for nid, (nx_pos, ny_pos) in coords.items():
        if min_x <= nx_pos < max_x and min_y <= ny_pos < max_y:
            node_to_cell[nid] = (
                int((nx_pos - min_x) / GRID_RES),
                int((ny_pos - min_y) / GRID_RES),
            )

    bld_records = []
    conn = sqlite3.connect(str(BUILDINGS_GPKG))
    cur = conn.cursor()
    cur.execute(
        "SELECT fid, geom, amenity, building, shop, office FROM map__multipolygons WHERE building IS NOT NULL;"
    )
    for fid, blob, amenity, building, shop, office in cur.fetchall():
        flags = blob[3]
        if ((flags >> 1) & 0x07) not in (1, 2, 3, 4):
            continue
        minx, maxx, miny, maxy = struct.unpack("<dddd", blob[8:40])
        bx, by = (minx + maxx) * 0.5, (miny + maxy) * 0.5
        if not (min_x <= bx < max_x and min_y <= by < max_y):
            continue
        am_s = str(amenity or "").lower()
        b_s = str(building or "").lower()
        if "hospital" in am_s or "clinic" in am_s or "hospital" in b_s:
            usage = "HOSPITAL"
        elif am_s in ("school", "university", "kindergarten", "police", "fire_station", "townhall"):
            usage = "PUBLIC"
        elif shop or office or b_s in ("commercial", "retail", "office", "supermarket", "bank"):
            usage = "COMMERCIAL"
        elif b_s in ("industrial", "warehouse", "manufacture"):
            usage = "INDUSTRIAL"
        else:
            usage = "RESIDENTIAL"

        bld_records.append({
            "id": f"bld_{fid}",
            "usage": usage,
            "base_z": get_elevation_at(bx, by),
            "ci": int((bx - min_x) / GRID_RES),
            "cj": int((by - min_y) / GRID_RES),
        })
    conn.close()

    return nx, ny, elev_matrix, cell_id_grid, cells, node_to_cell, bld_records


_RAIN_LOOKUP: dict[tuple[str, int, int, int, int, int], float] | None = None


def _get_rain_lookup() -> dict[tuple[str, int, int, int, int, int], float]:
    """Indexes observed 1-minute rain gauge records from rg_bellinge_Jun2010_Aug2021.dat for scenario dates."""
    global _RAIN_LOOKUP
    if _RAIN_LOOKUP is not None:
        return _RAIN_LOOKUP

    target_dates = {(s["start_dt"].year, s["start_dt"].month, s["start_dt"].day) for s in SCENARIOS}
    lookup: dict[tuple[str, int, int, int, int, int], float] = {}
    with open(RAIN_DAT, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            p = line.split()
            if len(p) < 7 or p[0] not in ("rg5425", "rg5427"):
                continue
            ymd = (int(p[1]), int(p[2]), int(p[3]))
            if ymd in target_dates:
                lookup[(p[0], ymd[0], ymd[1], ymd[2], int(p[4]), int(p[5]))] = float(p[6])
    _RAIN_LOOKUP = lookup
    return _RAIN_LOOKUP


def build_scenario_inp(start_dt: datetime, scf: float) -> str:
    """Patches BellingeSWMM_v021_nopervious.inp with dense 1-min [TIMESERIES] from the .dat file."""
    lookup = _get_rain_lookup()
    warmup_dt = start_dt - timedelta(minutes=WARMUP_MINUTES)
    end_dt = start_dt + timedelta(minutes=TOTAL_STEPS + 5)
    date_str = start_dt.strftime("%m/%d/%Y")

    text = SWMM_INP.read_text(encoding="latin-1")
    text = re.sub(r"^START_DATE\s+.*$", f"START_DATE           {date_str}", text, flags=re.M)
    text = re.sub(r"^START_TIME\s+.*$", f"START_TIME           {warmup_dt.strftime('%H:%M:%S')}", text, flags=re.M)
    text = re.sub(r"^REPORT_START_DATE\s+.*$", f"REPORT_START_DATE    {date_str}", text, flags=re.M)
    text = re.sub(r"^REPORT_START_TIME\s+.*$", f"REPORT_START_TIME    {start_dt.strftime('%H:%M:%S')}", text, flags=re.M)
    text = re.sub(r"^END_DATE\s+.*$", f"END_DATE             {end_dt.strftime('%m/%d/%Y')}", text, flags=re.M)
    text = re.sub(r"^END_TIME\s+.*$", f"END_TIME             {end_dt.strftime('%H:%M:%S')}", text, flags=re.M)

    for rg_id in ("rg5425", "rg5427"):
        text = re.sub(
            rf"^{rg_id}\s+VOLUME\s+00:01\s+\S+\s+FILE\s+.*$",
            f"{rg_id:<16} VOLUME    00:01    1.0      TIMESERIES {rg_id}_ts",
            text,
            flags=re.M,
        )

    # Emit dense 1-minute values (explicit 0.0 during dry minutes to prevent SWMM interpolation)
    ts_lines = ["\n[TIMESERIES]"]
    t_cur = warmup_dt - timedelta(minutes=5)
    ts_steps = []
    while t_cur <= end_dt:
        ts_steps.append(t_cur)
        t_cur += timedelta(minutes=1)

    for rg_id in ("rg5425", "rg5427"):
        for dt_pt in ts_steps:
            val = lookup.get((rg_id, dt_pt.year, dt_pt.month, dt_pt.day, dt_pt.hour, dt_pt.minute), 0.0)
            ts_lines.append(f"{rg_id}_ts        {dt_pt.strftime('%m/%d/%Y %H:%M')}   {val * scf:.5f}")

    text = text.replace("[CURVES]", "\n".join(ts_lines) + "\n\n[CURVES]", 1)
    return text


def route_2d_overland(
    elev_matrix: np.ndarray,
    water_depth: np.ndarray,
    dt_step_s: float = 60.0,
    substeps: int = 20,
) -> np.ndarray:
    """Vectorized 2D diffusive-wave routing across 20 m DEM cells with open domain outflow."""
    w = water_depth.copy()
    dt_sub = dt_step_s / substeps
    # Courant-safe diffusive conductance coefficient for 20 m grid (Manning n=0.035 scaled)
    coeff = min(0.24, 0.045 * math.sqrt(dt_sub))

    for _ in range(substeps):
        if np.max(w) < 0.002:
            break
        h = elev_matrix + w
        hi = h[1:-1, 1:-1]
        wi = w[1:-1, 1:-1]

        dh_w = np.maximum(0.0, hi - h[:-2, 1:-1])
        dh_e = np.maximum(0.0, hi - h[2:, 1:-1])
        dh_s = np.maximum(0.0, hi - h[1:-1, :-2])
        dh_n = np.maximum(0.0, hi - h[1:-1, 2:])
        tot_dh = dh_w + dh_e + dh_s + dh_n

        out_total = np.where((wi > 0.002) & (tot_dh > 0.001), np.minimum(wi * 0.45, tot_dh * coeff), 0.0)
        denom = np.where(tot_dh > 1e-9, tot_dh, 1.0)
        flux_w = out_total * (dh_w / denom)
        flux_e = out_total * (dh_e / denom)
        flux_s = out_total * (dh_s / denom)
        flux_n = out_total * (dh_n / denom)

        w[1:-1, 1:-1] -= out_total
        w[:-2, 1:-1] += flux_w
        w[2:, 1:-1] += flux_e
        w[1:-1, :-2] += flux_s
        w[1:-1, 2:] += flux_n

        # Free perimeter drainage at study-area edges
        w[0, :] *= 0.85
        w[-1, :] *= 0.85
        w[:, 0] *= 0.85
        w[:, -1] *= 0.85
        w = np.maximum(0.0, w)

    return w


def run_single_scenario(
    scen: dict,
    nx: int,
    ny: int,
    elev_matrix: np.ndarray,
    cell_id_grid: np.ndarray,
    node_to_cell: dict[str, tuple[int, int]],
    conduit_ids: list[str],
    pipe_qcap: dict[str, float],
    bld_records: list[dict],
):
    """Executes one scenario using PySWMM DYNWAVE coupled with 2D overland routing."""
    scen_id = scen["id"]
    scf = scen["scf"]
    print(f"\n=======================================================")
    print(f" PySWMM Coupled Run: {scen_id} (SCF={scf:.2f})")
    print(f" {scen['description']}")
    print(f"=======================================================")

    conduit_id_set = set(conduit_ids)
    node_heads: dict[str, list[float]] = defaultdict(list)
    node_surcharges: dict[str, list[float]] = defaultdict(list)
    node_inflows: dict[str, list[float]] = defaultdict(list)

    conduit_flows: dict[str, list[float]] = defaultdict(list)
    conduit_depths: dict[str, list[float]] = defaultdict(list)
    conduit_caps: dict[str, list[float]] = defaultdict(list)

    cell_depths: dict[int, list[float]] = defaultdict(lambda: [0.0] * TOTAL_STEPS)
    cell_max_depth: dict[int, float] = defaultdict(float)
    cell_peak_time: dict[int, int] = defaultdict(int)

    bld_submerged: dict[str, list[float]] = defaultdict(lambda: [0.0] * TOTAL_STEPS)
    bld_damage: dict[str, list[float]] = defaultdict(lambda: [0.0] * TOTAL_STEPS)
    bld_max_sub: dict[str, float] = defaultdict(float)
    bld_max_dmg: dict[str, float] = defaultdict(float)

    water_depth_grid = np.zeros((nx, ny), dtype=np.float32)
    cell_area = GRID_RES * GRID_RES
    infil_step_m = (INFIL_RATE_MM_H / 1000.0) * (DT_SECONDS / 3600.0)

    start_dt = scen["start_dt"]
    inp_content = build_scenario_inp(start_dt, scf)
    recorded = 0

    with tempfile.TemporaryDirectory() as tmpdir:
        inp_path = Path(tmpdir) / f"{scen_id}.inp"
        inp_path.write_text(inp_content, encoding="latin-1")

        with Simulation(str(inp_path)) as sim:
            node_objs = list(Nodes(sim))
            link_objs = [l for l in Links(sim) if l.linkid in conduit_id_set]
            sub_objs = list(Subcatchments(sim))
            sim.step_advance(DT_SECONDS)

            for _ in sim:
                if sim.current_time < start_dt:
                    continue
                if recorded >= TOTAL_STEPS:
                    break

                step_idx = recorded
                recorded += 1

                # 1. Sample 1D SWMM node heads, inflows & flooding spills -> 2D surface
                surcharging_count = 0
                inlets_draining = []
                for n in node_objs:
                    nid = n.nodeid
                    head = float(n.head)
                    flood = max(0.0, float(n.flooding))
                    inflow = max(0.0, float(n.total_inflow))

                    node_heads[nid].append(round(head, 3))
                    node_surcharges[nid].append(round(flood, 3))
                    node_inflows[nid].append(round(inflow, 3))

                    if nid in node_to_cell:
                        ci, cj = node_to_cell[nid]
                        if flood > 0.0:
                            surcharging_count += 1
                            water_depth_grid[ci, cj] += (flood * DT_SECONDS) / cell_area
                        elif not n.is_outfall and float(n.depth) < max(0.2, float(n.full_depth) * 0.85):
                            inlets_draining.append((ci, cj, float(n.full_depth) - float(n.depth)))

                # 2. Sample 1D SWMM conduit flows, depths & Manning capacity ratios
                for l in link_objs:
                    cid = l.linkid
                    flow = abs(float(l.flow))
                    depth = max(0.0, float(l.depth))
                    cap_ratio = flow / pipe_qcap[cid]
                    conduit_flows[cid].append(round(flow, 3))
                    conduit_depths[cid].append(round(depth, 3))
                    conduit_caps[cid].append(round(cap_ratio, 2))

                # 3. 2D Overland Routing + Pervious Infiltration + 2D->1D Grate Recapture
                max_rain_mm_h = max((float(s.rainfall) for s in sub_objs), default=0.0)
                if max_rain_mm_h > INFIL_RATE_MM_H:
                    # Excess local pluvial ponding beyond soil infiltration capacity (fraction on paved low spots)
                    excess_m = ((max_rain_mm_h - INFIL_RATE_MM_H) / 1000.0) * (DT_SECONDS / 3600.0) * 0.15
                    water_depth_grid += excess_m

                water_depth_grid = route_2d_overland(elev_matrix, water_depth_grid, DT_SECONDS, substeps=20)

                # Pervious infiltration sink & 2D->1D catchbasin recapture once pipe head recedes
                water_depth_grid = np.maximum(0.0, water_depth_grid - infil_step_m * 0.65)
                for ci, cj, head_room in inlets_draining:
                    d_surf = float(water_depth_grid[ci, cj])
                    if d_surf > 0.002:
                        # Weir/orifice grate capture up to ~0.10 m^3/s scaled by available depth & pipe headroom
                        q_cap_inlet = min(0.12, 0.06 * math.sqrt(max(0.05, head_room)) * (d_surf / (d_surf + 0.05)))
                        drain_m = min(d_surf, (q_cap_inlet * DT_SECONDS) / cell_area)
                        water_depth_grid[ci, cj] = max(0.0, d_surf - drain_m)

                # 4. Record wet cells (>= 0.03 m)
                wet_mask = water_depth_grid >= 0.03
                wet_i, wet_j = np.where(wet_mask)
                wet_cells = int(len(wet_i))
                for idx_k in range(wet_cells):
                    ii, jj = int(wet_i[idx_k]), int(wet_j[idx_k])
                    d = round(float(water_depth_grid[ii, jj]), 3)
                    cid_val = int(cell_id_grid[ii, jj])
                    cell_depths[cid_val][step_idx] = d
                    if d > cell_max_depth[cid_val]:
                        cell_max_depth[cid_val] = d
                        cell_peak_time[cid_val] = step_idx + 1

                # 5. Building structural inundation & USACE damage index
                flooded_buildings = 0
                for b in bld_records:
                    ci, cj = b["ci"], b["cj"]
                    c_depth = float(water_depth_grid[ci, cj])
                    if c_depth >= 0.05:
                        water_surf = float(elev_matrix[ci, cj]) + c_depth
                        submerged = max(0.0, water_surf - b["base_z"])
                        if submerged >= 0.02:
                            flooded_buildings += 1
                            factor = 1.5 if b["usage"] == "HOSPITAL" else (1.2 if b["usage"] == "COMMERCIAL" else 1.0)
                            dmg = min(1.0, 0.25 * (submerged ** 0.65) * factor)
                            bid = b["id"]
                            bld_submerged[bid][step_idx] = round(submerged, 3)
                            bld_damage[bid][step_idx] = round(dmg, 3)
                            if submerged > bld_max_sub[bid]:
                                bld_max_sub[bid] = round(submerged, 3)
                                bld_max_dmg[bid] = round(dmg, 3)

                if step_idx in (0, 15, 22, 25, 35, 45, TOTAL_STEPS - 1):
                    print(
                        f"  Step {step_idx + 1:02d}/{TOTAL_STEPS} ({sim.current_time.strftime('%H:%M')}) | "
                        f"MaxRain: {max_rain_mm_h:5.1f} mm/h | "
                        f"Surcharging: {surcharging_count:3d} | "
                        f"WetCells: {wet_cells:4d} | "
                        f"MaxDepth: {float(np.max(water_depth_grid)):4.2f} m | "
                        f"DmgBldgs: {flooded_buildings:3d}"
                    )

        print(
            f"  SWMM Continuity Error: runoff={sim.runoff_error:.2f}% "
            f"routing={sim.flow_routing_error:.2f}% (steps={recorded})"
        )

    return (
        node_heads, node_surcharges, node_inflows,
        conduit_flows, conduit_depths, conduit_caps,
        cell_depths, cell_max_depth, cell_peak_time,
        bld_submerged, bld_damage, bld_max_sub, bld_max_dmg,
    )


def run_simulation() -> None:
    coords, conduit_ids, pipe_qcap = parse_static_swmm_metadata()
    print(f"Loaded SWMM metadata: {len(coords)} node coords, {len(conduit_ids)} conduits.")

    nx, ny, elev_matrix, cell_id_grid, cells, node_to_cell, bld_records = load_dem_and_buildings(coords)
    print(f"Loaded {nx}x{ny} = {len(cells)} 20 m DEM cells (elev {np.min(elev_matrix):.2f}..{np.max(elev_matrix):.2f} m)")
    print(f"Mapped {len(node_to_cell)} drainage nodes and {len(bld_records)} buildings to 20 m grid.")

    scen_ids_sql = ", ".join(f"'{s['id']}'" for s in SCENARIOS)

    with open(OUTPUT_SQL, "w", encoding="utf-8") as out:
        out.write("-- ============================================================================\n")
        out.write("-- Bellinge Multi-Scenario 1D-2D Coupled Flood Hydrodynamic Results (PySWMM)\n")
        out.write(f"-- Target CRS: EPSG:{SRID} ({VERTICAL_DATUM})\n")
        out.write("-- Model: BellingeSWMM_v021_nopervious.inp + rg_bellinge_Jun2010_Aug2021.dat\n")
        out.write("-- ============================================================================\n\n")
        out.write("BEGIN;\n\n")
        out.write(
            "DELETE FROM sim_scenario WHERE scenario_id IN ('BELLINGE_STORM_2YR', 'BELLINGE_STORM_5YR', 'BELLINGE_STORM_10YR');\n"
            f"DELETE FROM sim_structure_loss WHERE scenario_id IN ({scen_ids_sql});\n"
            f"DELETE FROM sim_cell_series WHERE scenario_id IN ({scen_ids_sql});\n"
            f"DELETE FROM sim_conduit_series WHERE scenario_id IN ({scen_ids_sql});\n"
            f"DELETE FROM sim_node_series WHERE scenario_id IN ({scen_ids_sql});\n\n"
        )

        batcher = SqlBatchWriter(out, batch_size=500)
        batcher.register_table(
            "elevation_cell",
            "cell_id, z_ground, surface_roughness, infiltration_rate, geom",
            on_conflict="ON CONFLICT (cell_id) DO NOTHING",
        )
        batcher.register_table(
            "sim_node_series",
            "scenario_id, node_id, max_head, peak_surcharge, heads, surcharges, inflows",
            on_conflict=(
                "ON CONFLICT (scenario_id, node_id) DO UPDATE SET "
                "max_head = EXCLUDED.max_head, peak_surcharge = EXCLUDED.peak_surcharge, "
                "heads = EXCLUDED.heads, surcharges = EXCLUDED.surcharges, inflows = EXCLUDED.inflows"
            ),
        )
        batcher.register_table(
            "sim_conduit_series",
            "scenario_id, conduit_id, max_flow, max_capacity_ratio, flows, depths, capacity_ratios",
            on_conflict=(
                "ON CONFLICT (scenario_id, conduit_id) DO UPDATE SET "
                "max_flow = EXCLUDED.max_flow, max_capacity_ratio = EXCLUDED.max_capacity_ratio, "
                "flows = EXCLUDED.flows, depths = EXCLUDED.depths, capacity_ratios = EXCLUDED.capacity_ratios"
            ),
        )
        batcher.register_table(
            "sim_cell_series",
            "scenario_id, cell_id, max_depth, time_to_peak, depths",
            on_conflict=(
                "ON CONFLICT (scenario_id, cell_id) DO UPDATE SET "
                "max_depth = EXCLUDED.max_depth, time_to_peak = EXCLUDED.time_to_peak, depths = EXCLUDED.depths"
            ),
        )
        batcher.register_table(
            "sim_structure_loss",
            "scenario_id, structure_id, max_submerged_depth, max_damage_index, submerged_depths, damage_indices",
            on_conflict=(
                "ON CONFLICT (scenario_id, structure_id) DO UPDATE SET "
                "max_submerged_depth = EXCLUDED.max_submerged_depth, max_damage_index = EXCLUDED.max_damage_index, "
                "submerged_depths = EXCLUDED.submerged_depths, damage_indices = EXCLUDED.damage_indices"
            ),
        )

        for cid_val, cx, cy, cz in cells:
            poly_wkt = (
                f"POLYGON Z (({cx:.2f} {cy:.2f} {cz:.2f}, {cx+GRID_RES:.2f} {cy:.2f} {cz:.2f}, "
                f"{cx+GRID_RES:.2f} {cy+GRID_RES:.2f} {cz:.2f}, {cx:.2f} {cy+GRID_RES:.2f} {cz:.2f}, "
                f"{cx:.2f} {cy:.2f} {cz:.2f}))"
            )
            batcher.add_row(
                "elevation_cell",
                f"({cid_val}, {cz:.2f}, 0.035, {INFIL_RATE_MM_H:.1f}, ST_GeomFromText('{poly_wkt}', {SRID}))",
            )
        batcher.flush_table("elevation_cell")

        for scen_idx, scen in enumerate(SCENARIOS, start=1):
            scen_id = scen["id"]
            desc_esc = scen["description"].replace("'", "''")
            out.write(
                f"INSERT INTO sim_scenario (scenario_id, return_period, tide_regime, description) "
                f"VALUES ('{scen_id}', {scen['return_period']}, '{scen['tide_regime']}', '{desc_esc}') "
                f"ON CONFLICT (scenario_id) DO UPDATE SET return_period = EXCLUDED.return_period, "
                f"tide_regime = EXCLUDED.tide_regime, description = EXCLUDED.description;\n\n"
            )

            out.write("INSERT INTO sim_timestep (timestep_id, scenario_id, step_number, sim_time) VALUES\n")
            ts_rows = []
            scen_start_dt = scen["start_dt"]
            for s in range(TOTAL_STEPS):
                s_time = scen_start_dt + timedelta(seconds=s * DT_SECONDS)
                s_num = s + 1
                ts_id = scen_idx * 100 + s_num
                ts_rows.append(f"({ts_id}, '{scen_id}', {s_num}, '{s_time.strftime('%Y-%m-%d %H:%M:%S')}')")
            out.write(
                ",\n".join(ts_rows)
                + "\nON CONFLICT (timestep_id) DO UPDATE SET scenario_id = EXCLUDED.scenario_id, "
                "step_number = EXCLUDED.step_number, sim_time = EXCLUDED.sim_time;\n\n"
            )

            (
                node_heads, node_surcharges, node_inflows,
                conduit_flows, conduit_depths, conduit_caps,
                cell_depths, cell_max_depth, cell_peak_time,
                bld_submerged, bld_damage, bld_max_sub, bld_max_dmg,
            ) = run_single_scenario(
                scen, nx, ny, elev_matrix, cell_id_grid, node_to_cell, conduit_ids, pipe_qcap, bld_records
            )

            for nid, h_arr in node_heads.items():
                s_arr = node_surcharges[nid]
                q_arr = node_inflows[nid]
                batcher.add_row(
                    "sim_node_series",
                    f"('{scen_id}', '{nid}', {max(h_arr):.3f}, {max(s_arr):.3f}, "
                    f"{to_pg_array(h_arr, 3)}, {to_pg_array(s_arr, 3)}, {to_pg_array(q_arr, 3)})",
                )
            batcher.flush_table("sim_node_series")

            for cid, f_arr in conduit_flows.items():
                d_arr = conduit_depths[cid]
                c_arr = conduit_caps[cid]
                batcher.add_row(
                    "sim_conduit_series",
                    f"('{scen_id}', '{cid}', {max(f_arr):.3f}, {max(c_arr):.2f}, "
                    f"{to_pg_array(f_arr, 3)}, {to_pg_array(d_arr, 3)}, {to_pg_array(c_arr, 2)})",
                )
            batcher.flush_table("sim_conduit_series")

            for cid_val, depths in cell_depths.items():
                batcher.add_row(
                    "sim_cell_series",
                    f"('{scen_id}', {cid_val}, {cell_max_depth[cid_val]:.3f}, {cell_peak_time[cid_val]}, {to_pg_array(depths, 3)})",
                )
            batcher.flush_table("sim_cell_series")

            for bid, sub_arr in bld_submerged.items():
                batcher.add_row(
                    "sim_structure_loss",
                    f"('{scen_id}', '{bid}', {bld_max_sub[bid]:.3f}, {bld_max_dmg[bid]:.3f}, "
                    f"{to_pg_array(sub_arr, 3)}, {to_pg_array(bld_damage[bid], 3)})",
                )
            batcher.flush_table("sim_structure_loss")
            print(
                f"  [DONE] {scen_id}: {len(node_heads)} nodes, {len(conduit_flows)} pipes, "
                f"{len(cell_depths)} wet cells, {len(bld_submerged)} damaged buildings."
            )

        batcher.flush_all()

        import_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out.write(
            "INSERT INTO dataset_metadata "
            "(dataset_key, target_table, srid, crs_name, vertical_datum, lod_level, cell_resolution_m, data_sources, import_date, notes) VALUES\n"
            f"('bellinge_overland_dem_grid', 'elevation_cell', {SRID}, '{CRS_NAME}', '{VERTICAL_DATUM}', '2.5D-GRID', {GRID_RES:.1f}, "
            "'SDFE DHM/Nedbor 0.4m LiDAR DEM (Jan 2020) resampled to 20m overland mesh', "
            f"'{import_ts}', '{len(cells)} PolygonZ cells ({nx}x{ny} grid over BBOX {BBOX})'),\n"
            f"('bellinge_flood_timeseries', 'sim_node_series, sim_conduit_series, sim_cell_series, sim_structure_loss', {SRID}, '{CRS_NAME}', '{VERTICAL_DATUM}', '4D-SNAPSHOT', {GRID_RES:.1f}, "
            "'PySWMM EPA SWMM 5 DYNWAVE (BellingeSWMM_v021_nopervious.inp + rg_bellinge_Jun2010_Aug2021.dat) coupled with 2D LiDAR DEM', "
            f"'{import_ts}', '{len(SCENARIOS)} hybrid scenarios (2013-08-12 W, 2021-08-09 E, 2012-06-29 1.0x/1.75x/2.60x/3.40x/4.20x/5.20x), {TOTAL_STEPS} steps/scenario (dt={DT_SECONDS}s)')\n"
            "ON CONFLICT (dataset_key) DO UPDATE SET\n"
            "  target_table = EXCLUDED.target_table,\n"
            "  srid = EXCLUDED.srid,\n"
            "  crs_name = EXCLUDED.crs_name,\n"
            "  vertical_datum = EXCLUDED.vertical_datum,\n"
            "  lod_level = EXCLUDED.lod_level,\n"
            "  cell_resolution_m = EXCLUDED.cell_resolution_m,\n"
            "  data_sources = EXCLUDED.data_sources,\n"
            "  import_date = EXCLUDED.import_date,\n"
            "  notes = EXCLUDED.notes;\n\n"
        )
        out.write("COMMIT;\n")

    print(f"\n[SUCCESS] PySWMM simulation completed -> {OUTPUT_SQL}")
    print(f"File size: {OUTPUT_SQL.stat().st_size / (1024 * 1024):.2f} MB")


if __name__ == "__main__":
    run_simulation()
