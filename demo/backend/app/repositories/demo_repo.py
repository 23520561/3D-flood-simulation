"""Deterministic synthetic 200m × 200m urban basin data store."""
from __future__ import annotations
import math
import random
from typing import Any

WIDTH = 200
CELL_SIZE = 10
COLS = ROWS = WIDTH // CELL_SIZE

SCENARIOS = [
    {"id": "DEMO_RAIN_MODERATE", "name": "Moderate Rain", "subtitle": "Synthetic urban rainfall scenario", "intensity": 0.72, "tide": 0.03, "duration_minutes": 240, "max_step": 24, "is_demo": True},
    {"id": "DEMO_RAIN_HEAVY", "name": "Heavy Downpour", "subtitle": "High-intensity storm event", "intensity": 1.42, "tide": 0.06, "duration_minutes": 240, "max_step": 24, "is_demo": True},
    {"id": "DEMO_RAIN_TIDE", "name": "Rain + Surge Tide", "subtitle": "Conjugate extreme rainfall and tidal surge", "intensity": 1.17, "tide": 0.52, "duration_minutes": 240, "max_step": 24, "is_demo": True},
]


def ground_at(x: float, z: float) -> float:
    """Calculates ground elevation at local coordinate (x, z)."""
    return round(0.18 + 0.72 * (x / 200) + 0.17 * math.sin(z * 0.038) - 0.16 * math.exp(-((x - 182) / 28) ** 2), 3)


def get_demo_scene() -> dict[str, Any]:
    """Generates synthetic urban scene with terrain, buildings, and drainage inlets."""
    cells = []
    for iz in range(ROWS):
        for ix in range(COLS):
            x, z = ix * CELL_SIZE, iz * CELL_SIZE
            cells.append({
                "id": f"C{iz:02d}-{ix:02d}", "x": x, "z": z,
                "width": CELL_SIZE, "depth": CELL_SIZE,
                "ground": ground_at(x + 5, z + 5),
            })

    rng = random.Random(17)
    buildings = []
    roads = [40, 80, 120, 160]
    for row in range(5):
        for col in range(5):
            bx, bz = col * 40 + 5, row * 40 + 5
            if col == 4:  # open green space by the drainage canal
                continue
            for k in range(rng.choice([2, 3, 4])):
                w = rng.choice([9, 11, 13])
                d = rng.choice([9, 11, 13])
                xx = bx + (k % 2) * 16 + rng.randint(0, 2)
                zz = bz + (k // 2) * 16 + rng.randint(0, 2)
                if xx + w > bx + 31 or zz + d > bz + 31:
                    continue
                h = rng.choice([6, 9, 12, 16, 20, 26, 32])
                if row == 2 and col == 2 and k == 0:
                    h = 39
                usage = rng.choices(["RESIDENTIAL", "COMMERCIAL", "INDUSTRIAL", "HOSPITAL"], weights=[68, 23, 6, 3])[0]
                cx, cz = xx + w / 2, zz + d / 2
                buildings.append({
                    "id": f"B-{row+1}{col+1}-{k+1:02d}", "x": xx, "z": zz,
                    "width": w, "depth": d, "height": h, "base": ground_at(cx, cz),
                    "usage": usage, "cell_id": f"C{int(cz // 10):02d}-{int(cx // 10):02d}",
                })

    nodes = []
    for z in [20, 60, 100, 140, 180]:
        for x in [40, 80, 120, 160]:
            nodes.append({"id": f"N-{x}-{z}", "x": x, "z": z, "type": "INLET", "elevation": 0.0})

    return {
        "mode": "demo",
        "origin_utm": {"x": 685000.0, "y": 1190000.0, "epsg": 32648},
        "extent": {"width": float(WIDTH), "height": float(WIDTH)},
        "cells": cells,
        "terrain_grid": {
            "cols": COLS,
            "rows": ROWS,
            "cell_w": float(CELL_SIZE),
            "cell_h": float(CELL_SIZE),
            "origin_x": 0.0,
            "origin_z": 0.0,
            "heights": [c["ground"] for c in cells],
        },
        "buildings": buildings, "nodes": nodes, "conduits": [],
        "roads": roads, "scenarios": SCENARIOS,
        "max_step": 24, "step_minutes": 10,
        "notice": "Synthetic demo data and water depths for UI preview only; not a real flood forecast.",
    }


def get_demo_state(scenario_id: str, step: int, cell_ids: set[str] | None = None) -> dict[str, Any]:
    """Generates synthetic flood water state for a given scenario and timestep."""
    scenario = next((s for s in SCENARIOS if s["id"] == scenario_id), SCENARIOS[1])
    step = max(0, min(int(step), 24))
    progress = step / 24
    hydrograph = (math.sin(math.pi * (progress ** 0.8)) ** 1.15) if progress else 0.0
    states = []
    for iz in range(ROWS):
        for ix in range(COLS):
            cell_id = f"C{iz:02d}-{ix:02d}"
            if cell_ids is not None and cell_id not in cell_ids:
                continue
            x, z = ix * CELL_SIZE + 5, iz * CELL_SIZE + 5
            terrain = ground_at(x, z)
            depression = 0.20 * math.exp(-((x - 69) / 34) ** 2 - ((z - 136) / 39) ** 2)
            drainage = 0.13 * math.exp(-((x - 154) / 27) ** 2)
            ripple = 0.045 * math.sin(x * .09 + z * .06)
            depth = max(0, (scenario["intensity"] * hydrograph * 0.72 + scenario["tide"] * progress)
                        - terrain - drainage + depression + ripple)
            depth = round(min(2.3, depth), 3)
            states.append({
                "cell_id": cell_id, "depth": depth,
                "water_surface_z": round(terrain + depth, 3),
                "velocity_u": round(0.06 * hydrograph, 3), "velocity_v": 0.0,
            })
    inundated = sum(1 for row in states if row["depth"] >= .10)
    return {
        "scenario_id": scenario["id"], "step": step, "minutes": step * 10,
        "source": "synthetic", "cells": states,
        "stats": {
            "max_depth": max((s["depth"] for s in states), default=0.0),
            "average_depth": round(sum(s["depth"] for s in states) / max(1, len(states)), 3),
            "flooded_cells": inundated,
            "flooded_area_m2": float(inundated * 100),
        },
    }

