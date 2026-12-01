#!/usr/bin/env python3
"""
Adaptive 2.5D LiDAR Terrain TIN Generator (True V3D Hybrid Terrain Layer)
Derives a crack-free global Delaunay 2.5D TIN from 0.4 m DHYMRAIN GeoTIFF tiles,
validates RMSE against the 20 m uniform grid, and partitions triangles into
500 m x 500 m PostGIS TINZ tiles (15 x 9 = 135 tiles over Bellinge BBOX).

Output:
  - database/insert_terrain_tin.sql
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt
from scipy.spatial import Delaunay

WORKSPACE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = WORKSPACE_DIR.parent
DEM_DIR = PROJECT_ROOT / "source_data/6_Digital Height model (rain)"
OUTPUT_SQL = PROJECT_ROOT / "database/insert_terrain_tin.sql"

SRID = 25832
CRS_NAME = "ETRS89 / UTM Zone 32N"
VERTICAL_DATUM = "DVR90"

BBOX = (579400.0, 6131700.0, 586800.0, 6136100.0)  # min_x, min_y, max_x, max_y (7,400 x 4,400 m)
TILE_SIZE = 500.0
_DEM_TILE_CACHE: dict[tuple[int, int], np.ndarray | None] = {}


def _load_dem_tile(tx_i: int, ty_i: int) -> np.ndarray | None:
    """Loads, fills -0.15 hydro-void sentinels, and caches a 1 km DHYMRAIN GeoTIFF tile as float32."""
    key = (tx_i, ty_i)
    if key in _DEM_TILE_CACHE:
        return _DEM_TILE_CACHE[key]
    folder = "DHYM-rain_613_58_TIF_UTM32-ETRS89" if tx_i >= 580 else "DHYM-rain_613_57_TIF_UTM32-ETRS89"
    tif_path = DEM_DIR / folder / f"DHYMRAIN_1km_{ty_i}_{tx_i}.tif"
    arr = None
    if tif_path.exists():
        try:
            arr = np.asarray(Image.open(tif_path), dtype=np.float32).copy()
            # Inpaint DHYM-rain -0.15 culvert/void sentinels and NoData from nearest valid terrain neighbor
            invalid = (~np.isfinite(arr)) | (arr <= -0.10)
            if np.any(invalid) and not np.all(invalid):
                _, nearest_idx = distance_transform_edt(invalid, return_distances=True, return_indices=True)
                arr[invalid] = arr[nearest_idx[0][invalid], nearest_idx[1][invalid]]
        except Exception:
            arr = None
    _DEM_TILE_CACHE[key] = arr
    return arr


def sample_dem_points_vectorized(xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Samples 0.4 m DHYMRAIN GeoTIFF elevations in vectorized cached 1 km tile batches."""
    zs = np.full(xs.shape[0], np.nan, dtype=np.float64)
    txs = np.floor(xs / 1000.0).astype(np.int32)
    tys = np.floor(ys / 1000.0).astype(np.int32)

    # Clamp exact max boundary points into the adjacent 1 km tile
    max_x, max_y = BBOX[2], BBOX[3]
    txs = np.where(xs >= max_x, int((max_x - 0.1) // 1000.0), txs)
    tys = np.where(ys >= max_y, int((max_y - 0.1) // 1000.0), tys)

    unique_tiles = np.unique(np.column_stack((txs, tys)), axis=0)

    for tx, ty in unique_tiles:
        arr = _load_dem_tile(int(tx), int(ty))
        if arr is None:
            continue

        tx_i, ty_i = int(tx), int(ty)
        mask = (txs == tx_i) & (tys == ty_i)
        cols = np.clip(np.floor((xs[mask] - tx_i * 1000.0) / 0.4).astype(np.int32), 0, arr.shape[1] - 1)
        rows = np.clip(np.floor(((ty_i + 1) * 1000.0 - ys[mask]) / 0.4).astype(np.int32), 0, arr.shape[0] - 1)
        vals = arr[rows, cols].astype(np.float64)
        vals = np.where(np.isfinite(vals) & (vals > -9000.0), vals, np.nan)
        zs[mask] = vals

    valid = np.isfinite(zs)
    if not np.all(valid):
        zs[~valid] = float(np.nanmedian(zs)) if np.any(valid) else 25.0
    return zs


def _interp_tin(tri: Delaunay, pts_z: np.ndarray, qx: np.ndarray, qy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized barycentric interpolation over a 2D Delaunay triangulation."""
    q_pts = np.column_stack((qx, qy))
    simp_idx = tri.find_simplex(q_pts)
    inside = simp_idx >= 0
    s_idx = simp_idx[inside]
    t = tri.transform[s_idx]
    delta = q_pts[inside] - t[:, 2, :]
    bary = np.einsum("ijk,ik->ij", t[:, :2, :], delta)
    w = np.column_stack((bary, 1.0 - bary.sum(axis=1)))
    z_tin = np.sum(w * pts_z[tri.simplices[s_idx]], axis=1)
    return z_tin, inside


def build_bilinear_grid_interpolator(res: float = 20.0):
    """Builds a vectorized bilinear interpolator matching the 20 m elevation_cell mesh."""
    min_x, min_y, max_x, max_y = BBOX
    gx = np.arange(min_x + res * 0.5, max_x, res)
    gy = np.arange(min_y + res * 0.5, max_y, res)
    gxx, gyy = np.meshgrid(gx, gy, indexing="ij")
    gz = sample_dem_points_vectorized(gxx.ravel(), gyy.ravel()).reshape(len(gx), len(gy))

    def eval_bilinear(qx: np.ndarray, qy: np.ndarray) -> np.ndarray:
        fx = np.clip((qx - (min_x + res * 0.5)) / res, 0.0, len(gx) - 1.000001)
        fy = np.clip((qy - (min_y + res * 0.5)) / res, 0.0, len(gy) - 1.000001)
        ix = np.floor(fx).astype(np.int32)
        iy = np.floor(fy).astype(np.int32)
        tx = fx - ix
        ty = fy - iy
        return (
            gz[ix, iy] * (1.0 - tx) * (1.0 - ty)
            + gz[ix + 1, iy] * tx * (1.0 - ty)
            + gz[ix + 1, iy + 1] * tx * ty
            + gz[ix, iy + 1] * (1.0 - tx) * ty
        )

    return eval_bilinear


def build_adaptive_tin(
    base_step: float = 25.0,
    fine_step: float = 5.0,
    threshold_m: float = 0.25,
    max_adaptive_pts: int = 65000,
):
    """Samples hierarchical DEM points (base skeleton + stratified max-relief breaklines) and builds global CCW Delaunay TIN."""
    min_x, min_y, max_x, max_y = BBOX

    # 1. Base skeleton grid + 20 m perimeter boundary points so TIN fills exact BBOX
    bx = np.unique(np.append(np.arange(min_x, max_x, base_step), max_x))
    by = np.unique(np.append(np.arange(min_y, max_y, base_step), max_y))
    bxx, byy = np.meshgrid(bx, by, indexing="ij")
    base_x = bxx.ravel()
    base_y = byy.ravel()

    edge_x = np.arange(min_x, max_x + 0.1, 20.0)
    edge_y = np.arange(min_y, max_y + 0.1, 20.0)
    perim_x = np.concatenate([edge_x, edge_x, np.full_like(edge_y, min_x), np.full_like(edge_y, max_x)])
    perim_y = np.concatenate([np.full_like(edge_x, min_y), np.full_like(edge_x, max_y), edge_y, edge_y])

    all_base_xy = np.vstack([np.column_stack((base_x, base_y)), np.column_stack((perim_x, perim_y))])
    all_base_xy = np.unique(np.round(all_base_xy, 2), axis=0)
    base_z = np.round(sample_dem_points_vectorized(all_base_xy[:, 0], all_base_xy[:, 1]), 2)
    base_tri = Delaunay(all_base_xy)

    # 2. Adaptive fine scan measured against the base TIN, keeping peak relief point per 10 m block
    eval_20m = build_bilinear_grid_interpolator(20.0)
    fx = np.arange(min_x + fine_step * 0.5, max_x, fine_step)
    fy = np.arange(min_y + fine_step * 0.5, max_y, fine_step)
    fxx, fyy = np.meshgrid(fx, fy, indexing="ij")
    cand_x = fxx.ravel()
    cand_y = fyy.ravel()
    cand_z = sample_dem_points_vectorized(cand_x, cand_y)

    z_base_pred, inside = _interp_tin(base_tri, base_z, cand_x, cand_y)
    cand_err = np.zeros_like(cand_z)
    cand_err[inside] = np.abs(cand_z[inside] - z_base_pred)

    # Stratify per 20 m block so steep zones don't exhaust budget on one feature
    block_size = 20.0
    keep_mask = cand_err >= threshold_m
    hi_idx = np.flatnonzero(keep_mask)
    if len(hi_idx) > 0:
        bx_idx = np.floor((cand_x[hi_idx] - min_x) / block_size).astype(np.int64)
        by_idx = np.floor((cand_y[hi_idx] - min_y) / block_size).astype(np.int64)
        block_keys = bx_idx * 10000 + by_idx
        order = np.lexsort((-cand_err[hi_idx], block_keys))
        sorted_hi = hi_idx[order]
        _, first_in_block = np.unique(block_keys[order], return_index=True)
        sel_idx = sorted_hi[first_in_block]
        if len(sel_idx) > max_adaptive_pts:
            top = np.argpartition(cand_err[sel_idx], -max_adaptive_pts)[-max_adaptive_pts:]
            sel_idx = sel_idx[top]
        adapt_xy = np.column_stack((cand_x[sel_idx], cand_y[sel_idx]))
        adapt_z = cand_z[sel_idx]
    else:
        adapt_xy = np.empty((0, 2), dtype=np.float64)
        adapt_z = np.empty((0,), dtype=np.float64)

    pts_xy = np.vstack([all_base_xy, np.round(adapt_xy, 2)])
    pts_z = np.concatenate([base_z, adapt_z])

    # Deduplicate XY coordinates keeping first exact LiDAR Z
    _, uniq_idx = np.unique(pts_xy, axis=0, return_index=True)
    uniq_idx.sort()
    pts_xy = pts_xy[uniq_idx]
    pts_z = np.round(pts_z[uniq_idx], 2)

    # 3. Global 2D Delaunay triangulation + enforce CCW upward winding
    tri = Delaunay(pts_xy)
    simplices = tri.simplices.copy()

    p0 = pts_xy[simplices[:, 0]]
    p1 = pts_xy[simplices[:, 1]]
    p2 = pts_xy[simplices[:, 2]]
    area2 = (p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (p2[:, 0] - p0[:, 0])

    # Drop degenerate slivers and flip CW triangles to CCW (upward +Z normal)
    valid_tri = np.abs(area2) > 1e-3
    simplices = simplices[valid_tri]
    area2 = area2[valid_tri]
    cw_mask = area2 < 0
    simplices[cw_mask, 1], simplices[cw_mask, 2] = simplices[cw_mask, 2].copy(), simplices[cw_mask, 1].copy()

    return pts_xy, pts_z, simplices, tri, eval_20m


def evaluate_rmse(pts_xy: np.ndarray, pts_z: np.ndarray, tri: Delaunay, eval_20m, sample_n: int = 20000):
    """Evaluates RMSE / P95 / Max error against independent 0.4 m LiDAR checkpoints."""
    rng = np.random.default_rng(42)
    min_x, min_y, max_x, max_y = BBOX
    qx = rng.uniform(min_x + 1.0, max_x - 1.0, sample_n)
    qy = rng.uniform(min_y + 1.0, max_y - 1.0, sample_n)
    qz_true = sample_dem_points_vectorized(qx, qy)

    # 20 m uniform bilinear error
    err_20m = np.abs(eval_20m(qx, qy) - qz_true)

    # Adaptive TIN barycentric interpolation
    z_tin, inside = _interp_tin(tri, pts_z, qx, qy)
    err_tin = np.abs(z_tin - qz_true[inside])

    return {
        "grid20_rmse": float(np.sqrt(np.mean(err_20m ** 2))),
        "grid20_p95": float(np.percentile(err_20m, 95)),
        "grid20_max": float(np.max(err_20m)),
        "tin_rmse": float(np.sqrt(np.mean(err_tin ** 2))),
        "tin_p95": float(np.percentile(err_tin, 95)),
        "tin_max": float(np.max(err_tin)),
    }


def write_tin_sql(pts_xy: np.ndarray, pts_z: np.ndarray, simplices: np.ndarray, threshold_m: float) -> dict:
    """Partitions global triangles into 500 m x 500 m tiles and writes database/insert_terrain_tin.sql."""
    min_x, min_y, max_x, max_y = BBOX
    nx_tiles = int(np.ceil((max_x - min_x) / TILE_SIZE))
    ny_tiles = int(np.ceil((max_y - min_y) / TILE_SIZE))

    # Centroids assign every global triangle uniquely to one 500 m tile
    tri_cx = (pts_xy[simplices[:, 0], 0] + pts_xy[simplices[:, 1], 0] + pts_xy[simplices[:, 2], 0]) / 3.0
    tri_cy = (pts_xy[simplices[:, 0], 1] + pts_xy[simplices[:, 1], 1] + pts_xy[simplices[:, 2], 1]) / 3.0
    tile_ix = np.clip(np.floor((tri_cx - min_x) / TILE_SIZE).astype(np.int32), 0, nx_tiles - 1)
    tile_iy = np.clip(np.floor((tri_cy - min_y) / TILE_SIZE).astype(np.int32), 0, ny_tiles - 1)

    tiles_written = 0
    with open(OUTPUT_SQL, "w", encoding="utf-8") as out:
        out.write("-- ============================================================================\n")
        out.write("-- Bellinge Adaptive 2.5D LiDAR Terrain TIN Tiles (500 m x 500 m TINZ)\n")
        out.write(f"-- Target CRS: EPSG:{SRID} ({CRS_NAME}, {VERTICAL_DATUM})\n")
        out.write(f"-- Points: {len(pts_xy)} | Triangles: {len(simplices)} | Relief threshold: {threshold_m:.2f} m\n")
        out.write("-- ============================================================================\n\n")
        out.write("BEGIN;\n\n")
        out.write("DELETE FROM terrain_tin;\n\n")

        batch: list[str] = []
        for ix in range(nx_tiles):
            for iy in range(ny_tiles):
                mask = (tile_ix == ix) & (tile_iy == iy)
                t_simps = simplices[mask]
                if len(t_simps) == 0:
                    continue

                tx0 = min_x + ix * TILE_SIZE
                ty0 = min_y + iy * TILE_SIZE
                tx1 = min(max_x, tx0 + TILE_SIZE)
                ty1 = min(max_y, ty0 + TILE_SIZE)
                tile_id = f"TIN_{ix:02d}_{iy:02d}"

                uniq_v = np.unique(t_simps)
                z_vals = pts_z[uniq_v]
                min_z = float(np.min(z_vals))
                max_z = float(np.max(z_vals))

                # Build PostGIS TIN Z (((x0 y0 z0, x1 y1 z1, x2 y2 z2, x0 y0 z0)), ...)
                tri_wkts = []
                for a, b, c in t_simps:
                    xa, ya, za = pts_xy[a, 0], pts_xy[a, 1], pts_z[a]
                    xb, yb, zb = pts_xy[b, 0], pts_xy[b, 1], pts_z[b]
                    xc, yc, zc = pts_xy[c, 0], pts_xy[c, 1], pts_z[c]
                    tri_wkts.append(
                        f"(({xa:.2f} {ya:.2f} {za:.2f}, {xb:.2f} {yb:.2f} {zb:.2f}, "
                        f"{xc:.2f} {yc:.2f} {zc:.2f}, {xa:.2f} {ya:.2f} {za:.2f}))"
                    )
                tin_wkt = "TIN Z (" + ", ".join(tri_wkts) + ")"
                batch.append(
                    f"('{tile_id}', {tx0:.1f}, {ty0:.1f}, {tx1:.1f}, {ty1:.1f}, "
                    f"{len(uniq_v)}, {len(t_simps)}, {min_z:.2f}, {max_z:.2f}, "
                    f"ST_GeomFromText('{tin_wkt}', {SRID}))"
                )
                tiles_written += 1

                if len(batch) >= 10:
                    out.write(
                        "INSERT INTO terrain_tin "
                        "(tile_id, bbox_xmin, bbox_ymin, bbox_xmax, bbox_ymax, "
                        "vertex_count, triangle_count, min_z, max_z, geom) VALUES\n"
                    )
                    out.write(",\n".join(batch) + ";\n\n")
                    batch = []

        if batch:
            out.write(
                "INSERT INTO terrain_tin "
                "(tile_id, bbox_xmin, bbox_ymin, bbox_xmax, bbox_ymax, "
                "vertex_count, triangle_count, min_z, max_z, geom) VALUES\n"
            )
            out.write(",\n".join(batch) + ";\n\n")

        import_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out.write(
            "INSERT INTO dataset_metadata "
            "(dataset_key, target_table, srid, crs_name, vertical_datum, lod_level, cell_resolution_m, data_sources, import_date, notes) VALUES\n"
            f"('bellinge_terrain_tin', 'terrain_tin', {SRID}, '{CRS_NAME}', '{VERTICAL_DATUM}', '2.5D-TIN', 0.4, "
            "'SDFE DHM/Nedbor 0.4m LiDAR DEM -> adaptive Delaunay 2.5D TINZ (build_terrain_tin.py)', "
            f"'{import_ts}', '{tiles_written} tiles (500x500 m), {len(pts_xy)} vertices, {len(simplices)} CCW triangles, relief threshold {threshold_m:.2f} m')\n"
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

    return {"tiles": tiles_written, "vertices": len(pts_xy), "triangles": len(simplices)}


def main():
    parser = argparse.ArgumentParser(description="Build adaptive 2.5D TIN terrain SQL for PostGIS.")
    parser.add_argument("--base-step", type=float, default=25.0, help="Base skeleton spacing in meters (default: 25.0)")
    parser.add_argument("--fine-step", type=float, default=5.0, help="Adaptive scan spacing in meters (default: 5.0)")
    parser.add_argument("--threshold", type=float, default=0.25, help="Relief threshold in meters (default: 0.25)")
    parser.add_argument("--max-adaptive", type=int, default=65000, help="Max adaptive points added (default: 65000)")
    parser.add_argument("--benchmark", action="store_true", help="Run 0.30 m vs 0.15 m sensitivity benchmark")
    args = parser.parse_args()

    if args.benchmark:
        for th in (0.30, 0.25, 0.15):
            pxy, pz, simps, tri, eval20 = build_adaptive_tin(args.base_step, args.fine_step, th, args.max_adaptive)
            stats = evaluate_rmse(pxy, pz, tri, eval20)
            print(
                f"[Sensitivity threshold={th:.2f}m] verts={len(pxy)} tris={len(simps)} | "
                f"20mGrid RMSE={stats['grid20_rmse']:.3f}m (P95={stats['grid20_p95']:.3f}m, Max={stats['grid20_max']:.3f}m) | "
                f"TIN RMSE={stats['tin_rmse']:.3f}m (P95={stats['tin_p95']:.3f}m, Max={stats['tin_max']:.3f}m)"
            )
            if abs(th - args.threshold) < 1e-6:
                chosen = (pxy, pz, simps, stats)
    else:
        chosen = None

    if chosen is None:
        pxy, pz, simps, tri, eval20 = build_adaptive_tin(args.base_step, args.fine_step, args.threshold, args.max_adaptive)
        stats = evaluate_rmse(pxy, pz, tri, eval20)
    else:
        pxy, pz, simps, stats = chosen
    res = write_tin_sql(pxy, pz, simps, args.threshold)
    print(
        f"[SUCCESS] {OUTPUT_SQL} ({OUTPUT_SQL.stat().st_size / (1024 * 1024):.2f} MB) | "
        f"tiles={res['tiles']}, vertices={res['vertices']}, triangles={res['triangles']} | "
        f"20mGrid RMSE={stats['grid20_rmse']:.3f}m vs TIN RMSE={stats['tin_rmse']:.3f}m"
    )


if __name__ == "__main__":
    main()
