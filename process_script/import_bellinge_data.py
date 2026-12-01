#!/usr/bin/env python3
"""
Bellinge Urban Drainage & Flood Simulation ETL Pipeline
Imports:
  1. Drainage Basins, Nodes, Sections, and Conduits from Bellinge SWMM (.inp)
  2. 3D Buildings from bellinge_buildings.pgkg.gpkg with DEM base elevations
Outputs:
  - insert_static_data.sql (Ready to execute in pgAdmin, DBeaver, or psql)
"""

import os
import sys
import math
import sqlite3
import struct
import numpy as np
from PIL import Image
from collections import defaultdict
from datetime import datetime, timezone

WORKSPACE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(WORKSPACE_DIR)
SWMM_INP = os.path.join(PROJECT_ROOT, "source_data/12513428/7_SWMM/BellingeSWMM_v021_nopervious.inp")
BUILDINGS_GPKG = os.path.join(PROJECT_ROOT, "processed_data/bellinge_buildings.pgkg.gpkg")
DEM_DIR = os.path.join(PROJECT_ROOT, "source_data/6_Digital Height model (rain)")
DSM_DIR = os.path.join(PROJECT_ROOT, "source_data")
OUTPUT_SQL = os.path.join(PROJECT_ROOT, "database/insert_static_data.sql")

SRID = 25832
CRS_NAME = "ETRS89 / UTM Zone 32N"
VERTICAL_DATUM = "DVR90"
DEM_SOURCE_RES_M = 0.4

# ----------------------------------------------------------------------------
# 1. LiDAR DTM & DSM Samplers (0.4 m GeoTIFF Tiles)
# ----------------------------------------------------------------------------
tif_cache = {}
dsm_cache = {}


def _load_raster_tile(cache, tif_path):
    if tif_path in cache:
        return cache[tif_path]
    if not os.path.exists(tif_path):
        cache[tif_path] = None
        return None
    try:
        cache[tif_path] = np.array(Image.open(tif_path))
    except Exception:
        cache[tif_path] = None
    return cache[tif_path]


def _get_dtm_tile(tx, ty):
    folder = "DHYM-rain_613_58_TIF_UTM32-ETRS89" if tx >= 580 else "DHYM-rain_613_57_TIF_UTM32-ETRS89"
    return _load_raster_tile(tif_cache, os.path.join(DEM_DIR, folder, f"DHYMRAIN_1km_{ty}_{tx}.tif"))


def _get_dsm_tile(tx, ty):
    folder = "DSM_613_58_TIF_UTM32-ETRS89" if tx >= 580 else "DSM_613_57_TIF_UTM32-ETRS89"
    return _load_raster_tile(dsm_cache, os.path.join(DSM_DIR, folder, f"DSM_1km_{ty}_{tx}.tif"))


def get_elevation_at(x, y):
    """Samples ground elevation Z (meters) at UTM (X, Y) from 0.4m DTM tiles."""
    tx = int(x // 1000)
    ty = int(y // 1000)
    arr = _get_dtm_tile(tx, ty)
    if arr is None:
        return 15.0  # safe fallback elevation for Bellinge
    col = int((x - tx * 1000) / 0.4)
    row = int(((ty + 1) * 1000 - y) / 0.4)
    if 0 <= row < arr.shape[0] and 0 <= col < arr.shape[1]:
        val = arr[row, col]
        if not np.isnan(val) and val > -9000:
            return float(val)
    return 15.0


def _points_in_ring_vec(px, py, ring):
    """Vectorized ray-casting point-in-polygon over flat numpy arrays px, py."""
    inside = np.zeros(len(px), dtype=bool)
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        cond_y = (y1 > py) != (y2 > py)
        denom = (y2 - y1) if abs(y2 - y1) > 1e-12 else 1e-12
        x_int = (x2 - x1) * (py - y1) / denom + x1
        inside ^= cond_y & (px < x_int)
    return inside


def _polygon_area_2d(pts):
    if len(pts) < 3:
        return 0.0
    n = len(pts)
    return abs(sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))) * 0.5


def _oriented_bbox_metrics(pts):
    """Computes PCA-aligned bounding box length/width/axes for footprint shape analysis."""
    arr = np.asarray(pts, dtype=np.float64)
    center = arr.mean(axis=0)
    rel = arr - center
    cov = np.cov(rel.T) if len(pts) >= 2 else np.eye(2)
    eigvals, eigvecs = np.linalg.eigh(cov)
    # eigvals ascending -> index 1 is major axis
    u_vec = eigvecs[:, 1]
    v_vec = eigvecs[:, 0]
    u_proj = rel @ u_vec
    v_proj = rel @ v_vec
    length = float(u_proj.max() - u_proj.min())
    width = float(v_proj.max() - v_proj.min())
    return center, u_vec, v_vec, length, width


def sample_building_lidar(ext_pts, holes, usage, osm_height, osm_roof_shape):
    """Extracts ground elevation and LiDAR nDSM (DSM - DTM) roof heights/classification."""
    xs = [p[0] for p in ext_pts]
    ys = [p[1] for p in ext_pts]
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)

    tx0, tx1 = int(math.floor(minx / 1000.0)), int(math.floor(maxx / 1000.0))
    ty0, ty1 = int(math.floor(miny / 1000.0)), int(math.floor(maxy / 1000.0))

    dsm_vals = []
    dtm_vals = []
    px_coords = []
    py_coords = []

    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            dsm = _get_dsm_tile(tx, ty)
            dtm = _get_dtm_tile(tx, ty)
            if dsm is None or dtm is None:
                continue
            x_lo = max(minx, tx * 1000.0)
            x_hi = min(maxx, (tx + 1) * 1000.0)
            y_lo = max(miny, ty * 1000.0)
            y_hi = min(maxy, (ty + 1) * 1000.0)
            c0 = max(0, int(math.floor((x_lo - tx * 1000.0) / 0.4)))
            c1 = min(dsm.shape[1], int(math.ceil((x_hi - tx * 1000.0) / 0.4)) + 1)
            r0 = max(0, int(math.floor(((ty + 1) * 1000.0 - y_hi) / 0.4)))
            r1 = min(dsm.shape[0], int(math.ceil(((ty + 1) * 1000.0 - y_lo) / 0.4)) + 1)
            if c1 <= c0 or r1 <= r0:
                continue

            cols = np.arange(c0, c1, dtype=np.float64)
            rows = np.arange(r0, r1, dtype=np.float64)
            gx = tx * 1000.0 + (cols + 0.5) * 0.4
            gy = (ty + 1) * 1000.0 - (rows + 0.5) * 0.4
            grid_x, grid_y = np.meshgrid(gx, gy)
            fx = grid_x.ravel()
            fy = grid_y.ravel()

            mask = _points_in_ring_vec(fx, fy, ext_pts)
            for hole in holes:
                if mask.any():
                    mask &= ~_points_in_ring_vec(fx, fy, hole)
            if not mask.any():
                continue

            sub_dsm = dsm[r0:r1, c0:c1].ravel()[mask]
            sub_dtm = dtm[r0:r1, c0:c1].ravel()[mask]
            valid = (~np.isnan(sub_dsm)) & (~np.isnan(sub_dtm)) & (sub_dsm > -9000) & (sub_dtm > -9000)
            if not valid.any():
                continue

            dsm_vals.append(sub_dsm[valid])
            dtm_vals.append(sub_dtm[valid])
            px_coords.append(fx[mask][valid])
            py_coords.append(fy[mask][valid])

    cx, cy = (minx + maxx) * 0.5, (miny + maxy) * 0.5
    if dtm_vals:
        all_dtm = np.concatenate(dtm_vals)
        all_dsm = np.concatenate(dsm_vals)
        all_px = np.concatenate(px_coords)
        all_py = np.concatenate(py_coords)
        base_elev = float(np.percentile(all_dtm, 25))
        ndsm = all_dsm - all_dtm
    else:
        base_elev = get_elevation_at(cx, cy)
        ndsm = np.array([], dtype=np.float64)
        all_px = np.array([], dtype=np.float64)
        all_py = np.array([], dtype=np.float64)

    bld_mask = (ndsm >= 1.8) & (ndsm <= 50.0) if len(ndsm) else np.array([], dtype=bool)
    poly_area = _polygon_area_2d(ext_pts)
    center, u_vec, v_vec, obb_len, obb_wid = _oriented_bbox_metrics(ext_pts)
    obb_area = max(1e-3, obb_len * obb_wid)

    if int(np.sum(bld_mask)) >= 4:
        b_ndsm = ndsm[bld_mask]
        b_px = all_px[bld_mask]
        b_py = all_py[bld_mask]

        # Guard against high overhanging tree spikes biasing residential ridges
        p50 = float(np.percentile(b_ndsm, 50))
        p95 = float(np.percentile(b_ndsm, 95))
        if p95 > max(12.0, p50 * 2.2):
            keep = b_ndsm <= (p50 * 1.8 + 2.0)
            if int(np.sum(keep)) >= 4:
                b_ndsm = b_ndsm[keep]
                b_px = b_px[keep]
                b_py = b_py[keep]

        eave_h = round(max(2.2, float(np.percentile(b_ndsm, 25))), 2)
        lod1_h = round(max(eave_h, float(np.percentile(b_ndsm, 60))), 2)
        ridge_h = round(max(eave_h, min(45.0, float(np.percentile(b_ndsm, 92)))), 2)
        height_source = "LIDAR_NDSM"

        dh = ridge_h - eave_h
        if osm_roof_shape in ("flat", "gabled", "hipped"):
            roof_type = osm_roof_shape.upper()
            if roof_type == "FLAT":
                eave_h = lod1_h
                ridge_h = lod1_h
            elif dh < 0.6:
                ridge_h = round(eave_h + 1.2, 2)
        elif dh < 0.75 or poly_area < 20.0:
            roof_type = "FLAT"
            eave_h = lod1_h
            ridge_h = lod1_h
        elif len(ext_pts) == 4 and (poly_area / obb_area) >= 0.85:
            u_rel = (b_px - center[0]) * u_vec[0] + (b_py - center[1]) * u_vec[1]
            half_u = max(0.5, obb_len * 0.5)
            end_mask = np.abs(u_rel) > (0.35 * obb_len)
            mid_mask = np.abs(u_rel) <= (0.25 * obb_len)
            if half_u > 2.5 and obb_len > obb_wid * 1.15 and np.sum(end_mask) >= 3 and np.sum(mid_mask) >= 3:
                end_mean = float(np.mean(b_ndsm[end_mask]))
                if end_mean < (eave_h + 0.45 * dh):
                    roof_type = "HIPPED"
                else:
                    roof_type = "GABLED"
            else:
                roof_type = "GABLED"
        else:
            roof_type = "HIPPED"
    else:
        if osm_height is not None:
            lod1_h = round(float(osm_height), 2)
            height_source = "OSM_TAG"
        else:
            defaults = {"HOSPITAL": 12.0, "PUBLIC": 8.0, "COMMERCIAL": 8.0, "INDUSTRIAL": 9.0, "RESIDENTIAL": 6.0}
            lod1_h = defaults.get(usage, 6.0)
            height_source = "DEFAULT"

        if osm_roof_shape in ("gabled", "hipped") and poly_area >= 20.0:
            roof_type = osm_roof_shape.upper()
            eave_h = round(max(2.2, lod1_h * 0.75), 2)
            ridge_h = round(max(eave_h + 1.0, lod1_h * 1.15), 2)
        else:
            roof_type = "FLAT"
            eave_h = lod1_h
            ridge_h = lod1_h

    return base_elev, lod1_h, eave_h, ridge_h, roof_type, height_source

# ----------------------------------------------------------------------------
# 2. Multi-LOD Building WKT Builders (LOD0 MultiPolygon, LOD1 & LOD2 Solids)
# ----------------------------------------------------------------------------
def unpack_polygon_rings(blob):
    flags = blob[3]
    env_ind = (flags >> 1) & 0x07
    env_size = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get(env_ind, 0)
    wkb = blob[8 + env_size:]
    poly_wkb = wkb[9:] # strip MultiPolygon header
    bo = '<' if poly_wkb[0] == 1 else '>'
    num_rings = struct.unpack(bo + 'I', poly_wkb[5:9])[0]
    rings = []
    offset = 9
    for _ in range(num_rings):
        num_pts = struct.unpack(bo + 'I', poly_wkb[offset:offset+4])[0]
        offset += 4
        pts = []
        for _ in range(num_pts):
            x, y = struct.unpack(bo + 'dd', poly_wkb[offset:offset+16])
            pts.append((x, y))
            offset += 16
        rings.append(pts)
    return rings


def _clean_ccw_ring(pts, min_dist=0.08):
    """Deduplicates near-identical vertices and returns open CCW list of rounded (x, y) tuples."""
    cleaned = []
    for x, y in pts:
        rx, ry = round(float(x), 3), round(float(y), 3)
        if not cleaned or math.hypot(rx - cleaned[-1][0], ry - cleaned[-1][1]) >= min_dist:
            cleaned.append((rx, ry))
    if len(cleaned) > 1 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) < min_dist:
        cleaned.pop()
    if len(cleaned) < 3:
        return []
    n = len(cleaned)
    area2 = sum(cleaned[i][0] * cleaned[(i + 1) % n][1] - cleaned[(i + 1) % n][0] * cleaned[i][1] for i in range(n))
    if area2 < 0:
        cleaned.reverse()
    return cleaned


def _simplify_collinear_ccw(pts, tol=0.15):
    """Removes near-collinear mid-wall vertices so near-rectangular OSM footprints become 4-gons."""
    out = list(pts)
    changed = True
    while changed and len(out) > 4:
        changed = False
        n = len(out)
        for i in range(n):
            a, b, c = out[(i - 1) % n], out[i], out[(i + 1) % n]
            dx, dy = c[0] - a[0], c[1] - a[1]
            seg = math.hypot(dx, dy)
            if seg < 1e-6:
                continue
            perp = abs((b[0] - a[0]) * dy - (b[1] - a[1]) * dx) / seg
            dot = (b[0] - a[0]) * dx + (b[1] - a[1]) * dy
            if perp <= tol and 0.0 <= dot <= seg * seg:
                out.pop(i)
                changed = True
                break
    return out


def _seg_intersects_strict(a1, a2, b1, b2):
    def ccw(p1, p2, p3):
        return (p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0])
    d1 = ccw(a1, a2, b1)
    d2 = ccw(a1, a2, b2)
    d3 = ccw(b1, b2, a1)
    d4 = ccw(b1, b2, a2)
    return (d1 * d2 < -1e-9) and (d3 * d4 < -1e-9)


def _has_self_intersection_2d(ring):
    n = len(ring)
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _seg_intersects_strict(ring[i], ring[(i + 1) % n], ring[j], ring[(j + 1) % n]):
                return True
    return False


def _pt_in_poly_2d(px, py, ring):
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if ((y1 > py) != (y2 > py)) and (px < (x2 - x1) * (py - y1) / ((y2 - y1) or 1e-12) + x1):
            inside = not inside
    return inside


def _verify_closed_positive_solid(faces_pts):
    """Verifies Euler V-E+F==2, 1:1 half-edge pairing, and positive outward signed volume."""
    from collections import Counter
    verts = set()
    edges = Counter()
    vol6 = 0.0
    for f in faces_pts:
        if len(f) < 3:
            return False
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            if a == b:
                return False
            verts.add(a)
            edges[(a, b)] += 1
        p0 = f[0]
        for i in range(1, len(f) - 1):
            p1, p2 = f[i], f[i + 1]
            ax, ay, az = p0
            bx, by, bz = p1
            cx, cy, cz = p2
            vol6 += ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)
    for (a, b), cnt in edges.items():
        if cnt != 1 or edges.get((b, a), 0) != 1:
            return False
    if (len(verts) - (len(edges) // 2) + len(faces_pts)) != 2:
        return False
    return vol6 > 0.0


def make_lod0_multipolygon_wkt(rings):
    """Constructs 2D OGC MULTIPOLYGON WKT (CCW exterior + CW holes) for CityGML LOD0."""
    ext = _clean_ccw_ring(rings[0])
    if len(ext) < 3:
        return None
    ring_strs = ['(' + ', '.join(f'{x:.3f} {y:.3f}' for x, y in (ext + [ext[0]])) + ')']
    for hole_raw in rings[1:]:
        hole = _clean_ccw_ring(hole_raw)
        if len(hole) >= 3:
            hole_cw = list(reversed(hole))
            ring_strs.append('(' + ', '.join(f'{x:.3f} {y:.3f}' for x, y in (hole_cw + [hole_cw[0]])) + ')')
    return 'MULTIPOLYGON ((' + ', '.join(ring_strs) + '))'


def _fmt_face(pts3d):
    closed = pts3d + [pts3d[0]]
    return '((' + ', '.join(f'{x:.3f} {y:.3f} {z:.3f}' for x, y, z in closed) + '))'


def _point_in_tri_2d(p, a, b, c):
    def sign(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1 = sign(p, a, b)
    d2 = sign(p, b, c)
    d3 = sign(p, c, a)
    has_neg = (d1 < -1e-9) or (d2 < -1e-9) or (d3 < -1e-9)
    has_pos = (d1 > 1e-9) or (d2 > 1e-9) or (d3 > 1e-9)
    return not (has_neg and has_pos)


def _ear_clip_ccw_2d(pts_ccw):
    """Ear-clipping triangulation of a simple CCW 2D polygon returning vertex index triples."""
    n = len(pts_ccw)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]
    order = list(range(n))
    tris = []
    guard = n * n + 20
    while len(order) > 3 and guard > 0:
        guard -= 1
        clipped = False
        m = len(order)
        for i in range(m):
            i0 = order[(i - 1) % m]
            i1 = order[i]
            i2 = order[(i + 1) % m]
            a, b, c = pts_ccw[i0], pts_ccw[i1], pts_ccw[i2]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-6:
                continue
            if any(idx not in (i0, i1, i2) and _point_in_tri_2d(pts_ccw[idx], a, b, c) for idx in order):
                continue
            tris.append((i0, i1, i2))
            order.pop(i)
            clipped = True
            break
        if not clipped:
            break
    if len(order) >= 3:
        for i in range(1, len(order) - 1):
            a, b, c = pts_ccw[order[0]], pts_ccw[order[i]], pts_ccw[order[i + 1]]
            if abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) > 1e-6:
                tris.append((order[0], order[i], order[i + 1]))
    return tris


def make_lod1_polyhedral_wkt(ext_ccw, z_base, height):
    """Constructs closed outward-facing LOD1 POLYHEDRALSURFACE Z WKT."""
    z_top = z_base + height
    faces = []
    # 1. GroundSurface (CW -> normal -Z)
    faces.append(_fmt_face([(x, y, z_base) for x, y in reversed(ext_ccw)]))
    # 2. Vertical WallSurface quads (outward normal)
    n = len(ext_ccw)
    for i in range(n):
        x1, y1 = ext_ccw[i]
        x2, y2 = ext_ccw[(i + 1) % n]
        faces.append(_fmt_face([(x1, y1, z_base), (x2, y2, z_base), (x2, y2, z_top), (x1, y1, z_top)]))
    # 3. RoofSurface (CCW -> normal +Z)
    faces.append(_fmt_face([(x, y, z_top) for x, y in ext_ccw]))
    return 'POLYHEDRALSURFACE Z (' + ', '.join(faces) + ')'


def _try_mansard_hip_faces(pts, d, z_base, z_eave, z_ridge):
    """Constructs a strictly validated inward-offset mansard/hipped solid or returns None."""
    n = len(pts)
    lines = []
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        seg_len = math.hypot(dx, dy)
        if seg_len < 0.15:
            return None
        nx, ny = -dy / seg_len, dx / seg_len
        lines.append(((x1 + nx * d, y1 + ny * d), (dx / seg_len, dy / seg_len)))

    q = []
    for i in range(n):
        pA, dA = lines[(i - 1) % n]
        pB, dB = lines[i]
        det = dA[0] * dB[1] - dA[1] * dB[0]
        if abs(det) < 0.08:
            return None
        rx, ry = pB[0] - pA[0], pB[1] - pA[1]
        t = (rx * dB[1] - ry * dB[0]) / det
        qx = round(pA[0] + t * dA[0], 3)
        qy = round(pA[1] + t * dA[1], 3)
        if math.hypot(qx - pts[i][0], qy - pts[i][1]) > 2.8 * d:
            return None
        if not _pt_in_poly_2d(qx, qy, pts):
            return None
        q.append((qx, qy))

    for i in range(n):
        if math.hypot(q[i][0] - q[(i + 1) % n][0], q[i][1] - q[(i + 1) % n][1]) < 0.15:
            return None
    if _has_self_intersection_2d(q):
        return None
    for i in range(n):
        for j in range(n):
            if _seg_intersects_strict(q[i], q[(i + 1) % n], pts[j], pts[(j + 1) % n]):
                return None
            if j not in (i, (i - 1) % n) and _seg_intersects_strict(pts[i], q[i], pts[j], pts[(j + 1) % n]):
                return None
            if j not in (i, (i - 1) % n) and _seg_intersects_strict(pts[i], q[i], q[j], q[(j + 1) % n]):
                return None

    area_p = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)) * 0.5
    area_q = sum(q[i][0] * q[(i + 1) % n][1] - q[(i + 1) % n][0] * q[i][1] for i in range(n)) * 0.5
    if area_q <= 0.12 * area_p:
        return None

    zb = round(z_base, 3)
    ze = round(z_eave, 3)
    zr = round(z_ridge, 3)
    slope_tris = []
    slope_area_2d = 0.0
    for i in range(n):
        p1, p2 = pts[i], pts[(i + 1) % n]
        q1, q2 = q[i], q[(i + 1) % n]
        if (p2[0] - p1[0]) * (q2[0] - q1[0]) + (p2[1] - p1[1]) * (q2[1] - q1[1]) <= 0:
            return None
        cA1 = (p2[0] - p1[0]) * (q2[1] - p1[1]) - (p2[1] - p1[1]) * (q2[0] - p1[0])
        cA2 = (q2[0] - p1[0]) * (q1[1] - p1[1]) - (q2[1] - p1[1]) * (q1[0] - p1[0])
        cB1 = (p2[0] - p1[0]) * (q1[1] - p1[1]) - (p2[1] - p1[1]) * (q1[0] - p1[0])
        cB2 = (q2[0] - p2[0]) * (q1[1] - p2[1]) - (q2[1] - p2[1]) * (q1[0] - p2[0])
        if cA1 > 0.01 and cA2 > 0.01 and (min(cA1, cA2) >= min(cB1, cB2) or not (cB1 > 0.01 and cB2 > 0.01)):
            slope_tris.append([(p1[0], p1[1], ze), (p2[0], p2[1], ze), (q2[0], q2[1], zr)])
            slope_tris.append([(p1[0], p1[1], ze), (q2[0], q2[1], zr), (q1[0], q1[1], zr)])
            slope_area_2d += 0.5 * (cA1 + cA2)
        elif cB1 > 0.01 and cB2 > 0.01:
            slope_tris.append([(p1[0], p1[1], ze), (p2[0], p2[1], ze), (q1[0], q1[1], zr)])
            slope_tris.append([(p2[0], p2[1], ze), (q2[0], q2[1], zr), (q1[0], q1[1], zr)])
            slope_area_2d += 0.5 * (cB1 + cB2)
        else:
            return None

    if abs((slope_area_2d + area_q) - area_p) > 0.05:
        return None

    faces_pts = [[(x, y, zb) for x, y in reversed(pts)]]
    for i in range(n):
        p1, p2 = pts[i], pts[(i + 1) % n]
        faces_pts.append([(p1[0], p1[1], zb), (p2[0], p2[1], zb), (p2[0], p2[1], ze), (p1[0], p1[1], ze)])
    faces_pts.extend(slope_tris)
    faces_pts.append([(x, y, zr) for x, y in q])
    return faces_pts if _verify_closed_positive_solid(faces_pts) else None


def make_lod2_polyhedral_wkt(ext_ccw, z_base, lod1_h, eave_h, ridge_h, roof_type):
    """Constructs closed outward-facing LOD2 POLYHEDRALSURFACE Z WKT; returns (wkt, actual_roof_type)."""
    if roof_type == "FLAT" or (ridge_h - eave_h) < 0.35:
        return make_lod1_polyhedral_wkt(ext_ccw, z_base, lod1_h), "FLAT"

    pts_work = _simplify_collinear_ccw(ext_ccw, tol=0.15)
    zb = round(z_base, 3)
    ze = round(z_base + eave_h, 3)
    zr = round(z_base + ridge_h, 3)

    if len(pts_work) == 4 and not _has_self_intersection_2d(pts_work):
        d01 = math.hypot(pts_work[1][0] - pts_work[0][0], pts_work[1][1] - pts_work[0][1])
        d12 = math.hypot(pts_work[2][0] - pts_work[1][0], pts_work[2][1] - pts_work[1][1])
        pts = pts_work if d01 >= d12 else pts_work[1:] + pts_work[:1]
        A, B, C, D = pts

        faces_pts = [[(x, y, zb) for x, y in reversed(pts)]]
        for i in range(4):
            p1, p2 = pts[i], pts[(i + 1) % 4]
            faces_pts.append([(p1[0], p1[1], zb), (p2[0], p2[1], zb), (p2[0], p2[1], ze), (p1[0], p1[1], ze)])

        if roof_type == "GABLED":
            R1 = (round((D[0] + A[0]) * 0.5, 3), round((D[1] + A[1]) * 0.5, 3), zr)
            R2 = (round((B[0] + C[0]) * 0.5, 3), round((B[1] + C[1]) * 0.5, 3), zr)
            faces_pts.extend([
                [(B[0], B[1], ze), (C[0], C[1], ze), R2],
                [(D[0], D[1], ze), (A[0], A[1], ze), R1],
                [(A[0], A[1], ze), (B[0], B[1], ze), R2],
                [(A[0], A[1], ze), R2, R1],
                [(C[0], C[1], ze), (D[0], D[1], ze), R1],
                [(C[0], C[1], ze), R1, R2],
            ])
        else:
            m1x, m1y = (D[0] + A[0]) * 0.5, (D[1] + A[1]) * 0.5
            m2x, m2y = (B[0] + C[0]) * 0.5, (B[1] + C[1]) * 0.5
            R1 = (round(m1x + 0.22 * (m2x - m1x), 3), round(m1y + 0.22 * (m2y - m1y), 3), zr)
            R2 = (round(m2x + 0.22 * (m1x - m2x), 3), round(m2y + 0.22 * (m1y - m2y), 3), zr)
            faces_pts.extend([
                [(A[0], A[1], ze), (B[0], B[1], ze), R2],
                [(A[0], A[1], ze), R2, R1],
                [(B[0], B[1], ze), (C[0], C[1], ze), R2],
                [(C[0], C[1], ze), (D[0], D[1], ze), R1],
                [(C[0], C[1], ze), R1, R2],
                [(D[0], D[1], ze), (A[0], A[1], ze), R1],
            ])

        if _verify_closed_positive_solid(faces_pts):
            return 'POLYHEDRALSURFACE Z (' + ', '.join(_fmt_face(f) for f in faces_pts) + ')', roof_type

    # Multi-vertex footprints (L/T/U shapes): safe inward-offset mansard/hipped roof or FLAT fallback
    if len(pts_work) >= 4 and not _has_self_intersection_2d(pts_work):
        n_w = len(pts_work)
        area_w = sum(pts_work[i][0] * pts_work[(i + 1) % n_w][1] - pts_work[(i + 1) % n_w][0] * pts_work[i][1] for i in range(n_w)) * 0.5
        perim_w = sum(math.hypot(pts_work[(i + 1) % n_w][0] - pts_work[i][0], pts_work[(i + 1) % n_w][1] - pts_work[i][1]) for i in range(n_w))
        thick = 2.0 * area_w / max(1.0, perim_w)
        for frac in (0.45, 0.32, 0.22, 0.15):
            d_inset = max(0.5, min(2.4, thick * frac))
            mansard_faces = _try_mansard_hip_faces(pts_work, d_inset, z_base, z_base + eave_h, z_base + ridge_h)
            if mansard_faces is not None:
                return 'POLYHEDRALSURFACE Z (' + ', '.join(_fmt_face(f) for f in mansard_faces) + ')', "HIPPED"

    return make_lod1_polyhedral_wkt(ext_ccw, z_base, lod1_h), "FLAT"

# ----------------------------------------------------------------------------
# 3. High-Performance SQL Batch Writer
# ----------------------------------------------------------------------------
class SqlBatchWriter:
    def __init__(self, file_handle, batch_size=500):
        self.file = file_handle
        self.batch_size = batch_size
        self.buffers = defaultdict(list)
        self.headers = {}

    def register_table(self, table_name, columns, on_conflict=""):
        self.headers[table_name] = (columns, on_conflict)

    def add_row(self, table_name, value_str):
        self.buffers[table_name].append(value_str)
        if len(self.buffers[table_name]) >= self.batch_size:
            self.flush_table(table_name)

    def flush_table(self, table_name):
        rows = self.buffers[table_name]
        if not rows:
            return
        cols, on_conflict = self.headers[table_name]
        conflict_str = f"\n{on_conflict}" if on_conflict else ""
        self.file.write(f"INSERT INTO {table_name} ({cols}) VALUES\n")
        self.file.write(",\n".join(rows))
        self.file.write(f"{conflict_str};\n\n")
        self.buffers[table_name] = []

    def flush_all(self):
        for table_name in list(self.buffers.keys()):
            self.flush_table(table_name)

# ----------------------------------------------------------------------------
# 4. Parse SWMM Input (.inp)
# ----------------------------------------------------------------------------
def parse_swmm():
    print(f"Reading SWMM model: {SWMM_INP}...")
    
    coords = {}        # node_id -> (x, y)
    junctions = {}     # node_id -> {elev, max_depth, aponk}
    outfalls = {}      # node_id -> elev
    storage = {}       # node_id -> {elev, max_depth}
    conduits = []      # list of conduit dicts
    sections = {}      # link_id -> {shape, d1, d2}
    vertices = defaultdict(list) # link_id -> list of (x, y)
    polygons = defaultdict(list) # basin_id -> list of (x, y)
    subcatchments = {} # basin_id -> {rain_gage, outlet, area}

    current_sec = None
    with open(SWMM_INP, "r", encoding="latin-1") as f:
        for line in f:
            l = line.strip()
            if not l or l.startswith(";"):
                continue
            if l.startswith("[") and l.endswith("]"):
                current_sec = l
                continue
            
            toks = l.split()
            if not toks:
                continue
                
            if current_sec == "[COORDINATES]":
                coords[toks[0]] = (float(toks[1]), float(toks[2]))
            elif current_sec == "[JUNCTIONS]":
                junctions[toks[0]] = {
                    "elev": float(toks[1]),
                    "max_depth": float(toks[2]),
                    "aponk": float(toks[5]) if len(toks) > 5 else 0.0
                }
            elif current_sec == "[OUTFALLS]":
                outfalls[toks[0]] = float(toks[1])
            elif current_sec == "[STORAGE]":
                storage[toks[0]] = {
                    "elev": float(toks[1]),
                    "max_depth": float(toks[2])
                }
            elif current_sec == "[CONDUITS]":
                conduits.append({
                    "id": toks[0],
                    "from": toks[1],
                    "to": toks[2],
                    "length": float(toks[3]),
                    "roughness": float(toks[4])
                })
            elif current_sec == "[XSECTIONS]":
                shape_raw = toks[1]
                d1 = float(toks[2])
                # map shape to check constraints
                if shape_raw == "CIRCULAR":
                    shape = "CIRCULAR"
                    d2 = 0.0
                elif shape_raw == "RECT_CLOSED":
                    shape = "BOX"
                    d2 = float(toks[3]) if len(toks) > 3 and toks[3].replace('.', '', 1).isdigit() else d1
                elif shape_raw == "RECT_OPEN":
                    shape = "OPEN_CHANNEL"
                    d2 = float(toks[3]) if len(toks) > 3 and toks[3].replace('.', '', 1).isdigit() else d1
                elif shape_raw == "CUSTOM" or "O-shaped" in l:
                    shape = "EGG"
                    d2 = d1 * 0.67
                else:
                    shape = "CIRCULAR"
                    d2 = 0.0
                sections[toks[0]] = {"shape": shape, "d1": d1, "d2": d2}
            elif current_sec == "[VERTICES]":
                vertices[toks[0]].append((float(toks[1]), float(toks[2])))
            elif current_sec == "[SUBCATCHMENTS]":
                subcatchments[toks[0]] = {
                    "area": float(toks[3]) if len(toks) > 3 else 0.0
                }
            elif current_sec == "[Polygons]":
                polygons[toks[0]].append((float(toks[1]), float(toks[2])))

    print(f"  Parsed {len(coords)} coordinates, {len(junctions)} junctions, {len(outfalls)} outfalls, {len(storage)} storage tanks.")
    print(f"  Parsed {len(conduits)} conduits, {len(sections)} sections, {len(polygons)} catchment polygons.")
    return coords, junctions, outfalls, storage, conduits, sections, vertices, polygons, subcatchments

# ----------------------------------------------------------------------------
# 5. Main Generator
# ----------------------------------------------------------------------------
def generate_sql():
    coords, junctions, outfalls, storage, conduits, sections, vertices, polygons, subcatchments = parse_swmm()
    
    print(f"\nWriting SQL dump to {OUTPUT_SQL}...")
    with open(OUTPUT_SQL, "w", encoding="utf-8") as out:
        out.write("-- ============================================================================\n")
        out.write("-- Bellinge Urban Drainage & Flood Simulation Static Data Dump\n")
        out.write(f"-- Target CRS: EPSG:{SRID}\n")
        out.write("-- Format: Multi-Row Batched INSERTs (500 rows/batch)\n")
        out.write("-- ============================================================================\n\n")
        out.write("BEGIN;\n\n")
        
        writer = SqlBatchWriter(out, batch_size=500)
        writer.register_table("drainage_basin", "basin_id, basin_name, geom", "ON CONFLICT (basin_id) DO NOTHING")
        writer.register_table("conduit_section", "section_id, shape_type, dimension_1, dimension_2", "ON CONFLICT (section_id) DO NOTHING")
        writer.register_table("drainage_node", "node_id, node_type, z_rim, z_invert, ponding_area, geom", "ON CONFLICT (node_id) DO NOTHING")
        writer.register_table("drainage_conduit", "conduit_id, start_node_id, end_node_id, section_id, length, roughness_n, geom", "ON CONFLICT (conduit_id) DO NOTHING")
        writer.register_table(
            "urban_structure",
            "structure_id, usage_category, base_elevation, height, eave_height, ridge_height, roof_type, height_source, geom_lod0, geom_lod1, geom",
            "ON CONFLICT (structure_id) DO UPDATE SET usage_category = EXCLUDED.usage_category, base_elevation = EXCLUDED.base_elevation, height = EXCLUDED.height, eave_height = EXCLUDED.eave_height, ridge_height = EXCLUDED.ridge_height, roof_type = EXCLUDED.roof_type, height_source = EXCLUDED.height_source, geom_lod0 = EXCLUDED.geom_lod0, geom_lod1 = EXCLUDED.geom_lod1, geom = EXCLUDED.geom",
        )
        
        # 1. Drainage Basins
        out.write("-- ----------------------------------------------------------------------------\n")
        out.write("-- 1. DRAINAGE BASINS\n")
        out.write("-- ----------------------------------------------------------------------------\n")
        basin_count = 0
        for basin_id, pts in polygons.items():
            if len(pts) < 3:
                continue
            if pts[0] != pts[-1]:
                pts.append(pts[0])
            poly_wkt = "POLYGON((" + ", ".join(f"{x:.3f} {y:.3f}" for x, y in pts) + "))"
            writer.add_row(
                "drainage_basin",
                f"('{basin_id}', 'Catchment {basin_id}', ST_GeomFromText('{poly_wkt}', {SRID}))"
            )
            basin_count += 1
        writer.flush_table("drainage_basin")
        print(f"  Generated {basin_count} drainage_basin rows in batches.")

        # 2. Conduit Sections
        out.write("-- ----------------------------------------------------------------------------\n")
        out.write("-- 2. CONDUIT SECTIONS\n")
        out.write("-- ----------------------------------------------------------------------------\n")
        for sec_id, s in sections.items():
            writer.add_row(
                "conduit_section",
                f"('{sec_id}', '{s['shape']}', {s['d1']:.4f}, {s['d2']:.4f})"
            )
        writer.flush_table("conduit_section")
        print(f"  Generated {len(sections)} conduit_section rows in batches.")

        # 3. Drainage Nodes
        out.write("-- ----------------------------------------------------------------------------\n")
        out.write("-- 3. DRAINAGE NODES\n")
        out.write("-- ----------------------------------------------------------------------------\n")
        node_z_inv = {}
        
        # Junctions
        for nid, j in junctions.items():
            if nid not in coords:
                continue
            x, y = coords[nid]
            z_inv = j["elev"]
            z_rim = z_inv + j["max_depth"]
            node_z_inv[nid] = z_inv
            writer.add_row(
                "drainage_node",
                f"('{nid}', 'MANHOLE', {z_rim:.3f}, {z_inv:.3f}, {j['aponk']:.2f}, "
                f"ST_SetSRID(ST_MakePoint({x:.3f}, {y:.3f}, {z_inv:.3f}), {SRID}))"
            )
            
        # Outfalls
        for nid, z_inv in outfalls.items():
            if nid not in coords:
                continue
            x, y = coords[nid]
            z_rim = z_inv + 1.0
            node_z_inv[nid] = z_inv
            writer.add_row(
                "drainage_node",
                f"('{nid}', 'OUTFALL', {z_rim:.3f}, {z_inv:.3f}, 0.0, "
                f"ST_SetSRID(ST_MakePoint({x:.3f}, {y:.3f}, {z_inv:.3f}), {SRID}))"
            )
            
        # Storage
        for nid, st in storage.items():
            if nid not in coords:
                continue
            x, y = coords[nid]
            z_inv = float(st["elev"])
            z_rim = z_inv + st["max_depth"]
            node_z_inv[nid] = z_inv
            writer.add_row(
                "drainage_node",
                f"('{nid}', 'STORAGE', {z_rim:.3f}, {z_inv:.3f}, 0.0, "
                f"ST_SetSRID(ST_MakePoint({x:.3f}, {y:.3f}, {z_inv:.3f}), {SRID}))"
            )
        writer.flush_table("drainage_node")
        print(f"  Generated {len(junctions) + len(outfalls) + len(storage)} drainage_node rows in batches.")

        # 4. Drainage Conduits
        out.write("-- ----------------------------------------------------------------------------\n")
        out.write("-- 4. DRAINAGE CONDUITS\n")
        out.write("-- ----------------------------------------------------------------------------\n")
        conduit_count = 0
        for c in conduits:
            cid = c["id"]
            u, v = c["from"], c["to"]
            if u not in coords or v not in coords:
                continue
            
            x1, y1 = coords[u]
            z1 = node_z_inv.get(u, 10.0)
            x2, y2 = coords[v]
            z2 = node_z_inv.get(v, 9.5)
            
            pts3d = [(x1, y1, z1)]
            mid_pts = vertices.get(cid, [])
            total_n = len(mid_pts) + 1
            for idx, (mx, my) in enumerate(mid_pts, start=1):
                frac = idx / total_n
                mz = z1 + frac * (z2 - z1)
                pts3d.append((mx, my, mz))
            pts3d.append((x2, y2, z2))
            
            line_wkt = "LINESTRING Z (" + ", ".join(f"{px:.3f} {py:.3f} {pz:.3f}" for px, py, pz in pts3d) + ")"
            sec_id = cid if cid in sections else "NULL"
            sec_val = f"'{sec_id}'" if sec_id != "NULL" else "NULL"
            
            writer.add_row(
                "drainage_conduit",
                f"('{cid}', '{u}', '{v}', {sec_val}, {c['length']:.3f}, {c['roughness']:.5f}, "
                f"ST_GeomFromText('{line_wkt}', {SRID}))"
            )
            conduit_count += 1
        writer.flush_table("drainage_conduit")
        print(f"  Generated {conduit_count} drainage_conduit rows in batches.")

        # 5. Urban Structures (Multi-LOD Buildings: LOD0 + LiDAR LOD1 + LiDAR LOD2)
        out.write("-- ----------------------------------------------------------------------------\n")
        out.write("-- 5. URBAN STRUCTURES (Multi-LOD Buildings: LOD0 + LOD1 + LOD2)\n")
        out.write("-- ----------------------------------------------------------------------------\n")

        print(f"\nProcessing buildings from {BUILDINGS_GPKG} with 0.4m DSM-DTM LiDAR...")
        gpkg_conn = sqlite3.connect(BUILDINGS_GPKG)
        gpkg_cur = gpkg_conn.cursor()
        gpkg_cur.execute(
            "SELECT fid, geom, building, amenity, shop, office, other_tags "
            "FROM map__multipolygons WHERE building IS NOT NULL;"
        )
        bld_rows = gpkg_cur.fetchall()

        bld_count = 0
        src_counts = defaultdict(int)
        roof_counts = defaultdict(int)

        for fid, blob, building, amenity, shop, office, other_tags in bld_rows:
            # 1. Determine usage category
            amenity_str = str(amenity or "").lower()
            building_str = str(building or "").lower()
            if "hospital" in amenity_str or "clinic" in amenity_str or "hospital" in building_str:
                usage = "HOSPITAL"
            elif amenity_str in ("school", "university", "kindergarten", "police", "fire_station", "townhall"):
                usage = "PUBLIC"
            elif building_str in ("commercial", "retail", "office", "supermarket", "bank") or shop or office:
                usage = "COMMERCIAL"
            elif building_str in ("industrial", "warehouse", "manufacture"):
                usage = "INDUSTRIAL"
            else:
                usage = "RESIDENTIAL"

            # 2. Extract optional OSM fallback height & roof:shape
            osm_height = None
            osm_roof_shape = None
            if other_tags:
                tag_str = str(other_tags)
                if '"height"=>"' in tag_str:
                    try:
                        osm_height = float(tag_str.split('"height"=>"')[1].split('"')[0].replace("m", "").strip())
                    except Exception:
                        pass
                elif '"building:levels"=>"' in tag_str:
                    try:
                        osm_height = float(tag_str.split('"building:levels"=>"')[1].split('"')[0]) * 3.0
                    except Exception:
                        pass
                if '"roof:shape"=>"' in tag_str:
                    osm_roof_shape = tag_str.split('"roof:shape"=>"')[1].split('"')[0].strip().lower()

            # 3. Parse polygon rings and sample LiDAR nDSM (DSM - DTM)
            rings = unpack_polygon_rings(blob)
            ext_ccw = _clean_ccw_ring(rings[0])
            if len(ext_ccw) < 3:
                continue
            holes = [h for h in (_clean_ccw_ring(r) for r in rings[1:]) if len(h) >= 3]

            base_elev, lod1_h, eave_h, ridge_h, roof_type, height_source = sample_building_lidar(
                ext_ccw, holes, usage, osm_height, osm_roof_shape
            )

            lod0_wkt = make_lod0_multipolygon_wkt(rings)
            lod1_wkt = make_lod1_polyhedral_wkt(ext_ccw, base_elev, lod1_h)
            lod2_wkt, roof_type = make_lod2_polyhedral_wkt(ext_ccw, base_elev, lod1_h, eave_h, ridge_h, roof_type)
            if roof_type == "FLAT":
                eave_h = lod1_h
                ridge_h = lod1_h

            struct_id = f"bld_{fid}"
            writer.add_row(
                "urban_structure",
                f"('{struct_id}', '{usage}', {base_elev:.2f}, {lod1_h:.2f}, {eave_h:.2f}, {ridge_h:.2f}, "
                f"'{roof_type}', '{height_source}', "
                f"ST_GeomFromText('{lod0_wkt}', {SRID}), "
                f"ST_GeomFromText('{lod1_wkt}', {SRID}), "
                f"ST_GeomFromText('{lod2_wkt}', {SRID}))"
            )
            bld_count += 1
            src_counts[height_source] += 1
            roof_counts[roof_type] += 1
            if bld_count % 1000 == 0:
                print(f"  Processed {bld_count}/{len(bld_rows)} buildings...")

        writer.flush_all()
        print(f"  Generated {bld_count} urban_structure rows in batches.")
        print(f"  Height sources: {dict(src_counts)}")
        print(f"  Roof types: {dict(roof_counts)}")

        # 6. Dataset Provenance Metadata (IE402 Ch. 7)
        import_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        src_summary = ", ".join(f"{k}={v}" for k, v in sorted(src_counts.items()))
        roof_summary = ", ".join(f"{k}={v}" for k, v in sorted(roof_counts.items()))
        out.write("-- ----------------------------------------------------------------------------\n")
        out.write("-- 6. DATASET PROVENANCE METADATA\n")
        out.write("-- ----------------------------------------------------------------------------\n")
        out.write(
            "INSERT INTO dataset_metadata "
            "(dataset_key, target_table, srid, crs_name, vertical_datum, lod_level, cell_resolution_m, data_sources, import_date, notes) VALUES\n"
            f"('bellinge_catchments', 'drainage_basin', {SRID}, '{CRS_NAME}', '{VERTICAL_DATUM}', '2D-POLYGON', NULL, "
            "'DTU/VandCenterSyd Bellinge SWMM v021 (doi:10.11583/DTU.c.5029124) [Polygons]', "
            f"'{import_ts}', '{basin_count} catchment boundary polygons generated by import_bellinge_data.py'),\n"
            f"('bellinge_swmm_network', 'drainage_node, drainage_conduit, conduit_section', {SRID}, '{CRS_NAME}', '{VERTICAL_DATUM}', '1D-NETWORK', NULL, "
            "'DTU/VandCenterSyd Bellinge SWMM v021 (doi:10.11583/DTU.c.5029124) [JUNCTIONS/OUTFALLS/STORAGE/CONDUITS/XSECTIONS]', "
            f"'{import_ts}', '{len(junctions) + len(outfalls) + len(storage)} nodes, {conduit_count} conduits, {len(sections)} sections (DVR90 = DNN - 0.081m)'),\n"
            f"('bellinge_buildings_lod0', 'urban_structure.geom_lod0', {SRID}, '{CRS_NAME}', '{VERTICAL_DATUM}', 'LOD0', {DEM_SOURCE_RES_M:.1f}, "
            "'OpenStreetMap (map.osm / bellinge_buildings.pgkg.gpkg)', "
            f"'{import_ts}', '{bld_count} 2D building footprints (MultiPolygon) at ground elevation'),\n"
            f"('bellinge_buildings_lod1', 'urban_structure.geom_lod1', {SRID}, '{CRS_NAME}', '{VERTICAL_DATUM}', 'LOD1', {DEM_SOURCE_RES_M:.1f}, "
            "'OpenStreetMap + SDFE DHM/Overflade 0.4m DSM - DHM/Nedbor 0.4m DTM', "
            f"'{import_ts}', '{bld_count} closed outward-oriented PolyhedralSurfaceZ blocks ({src_summary})'),\n"
            f"('bellinge_buildings_lod2', 'urban_structure.geom', {SRID}, '{CRS_NAME}', '{VERTICAL_DATUM}', 'LOD2', {DEM_SOURCE_RES_M:.1f}, "
            "'OpenStreetMap + SDFE DHM/Overflade 0.4m DSM - DHM/Nedbor 0.4m DTM', "
            f"'{import_ts}', '{bld_count} closed outward-oriented LOD2 PolyhedralSurfaceZ with sloped roofs ({roof_summary})')\n"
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

    print(f"\n[SUCCESS] Completed generation of {OUTPUT_SQL}!")
    print(f"File size: {os.path.getsize(OUTPUT_SQL) / (1024 * 1024):.2f} MB")

if __name__ == "__main__":
    generate_sql()
