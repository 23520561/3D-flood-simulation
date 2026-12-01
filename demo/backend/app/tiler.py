"""Module to generate multi-level OGC 3D Tiles (tileset.json + b3dm payload) for CesiumJS.

Standard GIS Z-Up convention:
  X: East (m)
  Y: North (m)
  Z: Up / Height (m)
"""
from __future__ import annotations
import json
import math
import os
import re
import struct
from pathlib import Path
from typing import Any
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

from app import db, demo
TILES_DIR = ROOT / "tiles" / "buildings"

# South-West Origin of Unified Bellinge Study Area (EPSG:25832 X=579400, Y=6131700 -> WGS84)
BELLINGE_LAT_DEG = 55.325259
BELLINGE_LON_DEG = 10.251414
BELLINGE_HEIGHT = 0.0

USAGE_COLORS = {
    "RESIDENTIAL": (0.76, 0.70, 0.61),
    "COMMERCIAL": (0.56, 0.67, 0.73),
    "INDUSTRIAL": (0.45, 0.55, 0.61),
    "HOSPITAL": (0.78, 0.66, 0.55),
}
ROOF_COLOR = (0.31, 0.39, 0.44)
ROOF_COLOR_SLOPED = (0.58, 0.36, 0.28)


def _east_north_up_to_fixed_frame(lat_deg: float, lon_deg: float, height: float = 0.0) -> list[float]:
    """Calculates standard 4x4 column-major matrix converting local ENU (Z-Up) to WGS84 ECEF.
    Local convention:
      Axis 0 (X): East
      Axis 1 (Y): North
      Axis 2 (Z): Up
    """
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)

    a = 6378137.0
    e2 = 0.00669437999014
    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    sin_lon = math.sin(lon)
    cos_lon = math.cos(lon)

    n = a / math.sqrt(1.0 - e2 * sin_lat * sin_lat)
    x = (n + height) * cos_lat * cos_lon
    y = (n + height) * cos_lat * sin_lon
    z = (n * (1.0 - e2) + height) * sin_lat

    east = [-sin_lon, cos_lon, 0.0]
    north = [-sin_lat * cos_lon, -sin_lat * sin_lon, cos_lat]
    up = [cos_lat * cos_lon, cos_lat * sin_lon, sin_lat]

    # Standard ENU to ECEF (Column-major):
    # Col 0: East (Local +X)
    # Col 1: North (Local +Y)
    # Col 2: Up (Local +Z)
    # Col 3: Origin in ECEF
    matrix = [
        east[0], east[1], east[2], 0.0,
        north[0], north[1], north[2], 0.0,
        up[0], up[1], up[2], 0.0,
        x, y, z, 1.0,
    ]
    return [round(v, 6) for v in matrix]


_WGS84_A = 6378137.0
_WGS84_E2 = 0.00669437999014


def _enu_basis(lat_deg: float, lon_deg: float, height: float = 0.0):
    """Returns (origin_ecef, east, north, up) vectors on WGS84 ellipsoid."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    sin_lon, cos_lon = math.sin(lon), math.cos(lon)
    n = _WGS84_A / math.sqrt(1.0 - _WGS84_E2 * sin_lat * sin_lat)
    ox = (n + height) * cos_lat * cos_lon
    oy = (n + height) * cos_lat * sin_lon
    oz = (n * (1.0 - _WGS84_E2) + height) * sin_lat
    east = (-sin_lon, cos_lon, 0.0)
    north = (-sin_lat * cos_lon, -sin_lat * sin_lon, cos_lat)
    up = (cos_lat * cos_lon, cos_lat * sin_lon, sin_lat)
    return (ox, oy, oz), east, north, up


_ROOT_ORIGIN_ECEF, _ROOT_EAST, _ROOT_NORTH, _ROOT_UP = _enu_basis(
    BELLINGE_LAT_DEG, BELLINGE_LON_DEG, BELLINGE_HEIGHT
)


def _local_to_wgs84(lx: float, ly: float) -> tuple[float, float]:
    """Matches frontend utils.js localToWgs84 using exact WGS84 ellipsoidal radii."""
    lat0 = math.radians(BELLINGE_LAT_DEG)
    sin_lat0 = math.sin(lat0)
    w0 = math.sqrt(1.0 - _WGS84_E2 * sin_lat0 * sin_lat0)
    m0 = (_WGS84_A * (1.0 - _WGS84_E2)) / (w0 * w0 * w0)

    d_lat = ly / m0
    lat_mid = lat0 + 0.5 * d_lat
    sin_mid = math.sin(lat_mid)
    n_mid = _WGS84_A / math.sqrt(1.0 - _WGS84_E2 * sin_mid * sin_mid)
    d_lon = lx / (n_mid * math.cos(lat_mid))

    return BELLINGE_LAT_DEG + math.degrees(d_lat), BELLINGE_LON_DEG + math.degrees(d_lon)


def _local_to_root_enu(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
    """Converts local (East, North, Elevation) onto curved WGS84 ECEF, then back into root ENU."""
    lat_deg, lon_deg = _local_to_wgs84(lx, ly)
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    sin_lon, cos_lon = math.sin(lon), math.cos(lon)
    n = _WGS84_A / math.sqrt(1.0 - _WGS84_E2 * sin_lat * sin_lat)
    px = (n + lz) * cos_lat * cos_lon - _ROOT_ORIGIN_ECEF[0]
    py = (n + lz) * cos_lat * sin_lon - _ROOT_ORIGIN_ECEF[1]
    pz = (n * (1.0 - _WGS84_E2) + lz) * sin_lat - _ROOT_ORIGIN_ECEF[2]

    ex = px * _ROOT_EAST[0] + py * _ROOT_EAST[1] + pz * _ROOT_EAST[2]
    ny = px * _ROOT_NORTH[0] + py * _ROOT_NORTH[1] + pz * _ROOT_NORTH[2]
    uz = px * _ROOT_UP[0] + py * _ROOT_UP[1] + pz * _ROOT_UP[2]
    return ex, ny, uz


def _project_vertices_to_root_enu(verts: list[float]) -> list[float]:
    """Reprojects a flat [x, y, z, ...] local vertex buffer to match curved WGS84 ellipsoidal heights."""
    out: list[float] = []
    for i in range(0, len(verts), 3):
        ex, ny, uz = _local_to_root_enu(verts[i], verts[i + 1], verts[i + 2])
        out.extend([ex, ny, uz])
    return out


def _create_cube_mesh_z_up(x: float, y: float, z: float, w: float, d: float, h: float, base_vertex_index: int):
    """Generates 3D box vertices, normals, and triangle indices in Z-UP coordinate system:
      X: [x, x + w] (East)
      Y: [y, y + d] (North)
      Z: [z, z + h] (Up / Height)
    """
    x0, x1 = x, x + w
    y0, y1 = y, y + d
    z0, z1 = z, z + h

    vertices = [
        # Top (+Z face, Roof)
        x0, y0, z1,  x1, y0, z1,  x1, y1, z1,  x0, y1, z1,
        # Bottom (-Z face, Ground)
        x0, y1, z0,  x1, y1, z0,  x1, y0, z0,  x0, y0, z0,
        # Front (-Y face, South)
        x0, y0, z0,  x1, y0, z0,  x1, y0, z1,  x0, y0, z1,
        # Back (+Y face, North)
        x1, y1, z0,  x0, y1, z0,  x0, y1, z1,  x1, y1, z1,
        # Left (-X face, West)
        x0, y1, z0,  x0, y0, z0,  x0, y0, z1,  x0, y1, z1,
        # Right (+X face, East)
        x1, y0, z0,  x1, y1, z0,  x1, y1, z1,  x1, y0, z1,
    ]

    normals = [
        # Top (+Z)
        0, 0, 1,   0, 0, 1,   0, 0, 1,   0, 0, 1,
        # Bottom (-Z)
        0, 0, -1,  0, 0, -1,  0, 0, -1,  0, 0, -1,
        # Front (-Y)
        0, -1, 0,  0, -1, 0,  0, -1, 0,  0, -1, 0,
        # Back (+Y)
        0, 1, 0,   0, 1, 0,   0, 1, 0,   0, 1, 0,
        # Left (-X)
        -1, 0, 0, -1, 0, 0, -1, 0, 0, -1, 0, 0,
        # Right (+X)
        1, 0, 0,   1, 0, 0,   1, 0, 0,   1, 0, 0,
    ]

    indices = []
    for face in range(6):
        idx = base_vertex_index + face * 4
        indices.extend([idx, idx + 1, idx + 2, idx, idx + 2, idx + 3])

    return vertices, normals, indices


def _parse_polyhedral_wkt(wkt: str, origin_x: float, origin_y: float) -> list[list[tuple[float, float, float]]]:
    """Parses a PostGIS POLYHEDRALSURFACE Z WKT string into local ENU Z-up face rings."""
    faces: list[list[tuple[float, float, float]]] = []
    for raw_ring in re.findall(r"\(\(([^()]+)\)\)", wkt or ""):
        pts: list[tuple[float, float, float]] = []
        for token in raw_ring.split(","):
            parts = token.strip().split()
            if len(parts) < 3:
                continue
            pt = (float(parts[0]) - origin_x, float(parts[1]) - origin_y, float(parts[2]))
            if not pts or (abs(pt[0] - pts[-1][0]) > 1e-6 or abs(pt[1] - pts[-1][1]) > 1e-6 or abs(pt[2] - pts[-1][2]) > 1e-6):
                pts.append(pt)
        if len(pts) > 1 and (abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6 and abs(pts[0][2] - pts[-1][2]) < 1e-6):
            pts.pop()
        if len(pts) >= 3:
            faces.append(pts)
    return faces


def _newell_normal(pts: list[tuple[float, float, float]]) -> tuple[float, float, float] | None:
    nx = ny = nz = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1, z1 = pts[i]
        x2, y2, z2 = pts[(i + 1) % n]
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    mag = math.sqrt(nx * nx + ny * ny + nz * nz)
    if mag < 1e-9:
        return None
    return (nx / mag, ny / mag, nz / mag)


def _point_in_poly_2d(px: float, py: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _point_in_tri_2d(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> bool:
    def sign(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1 = sign(p, a, b)
    d2 = sign(p, b, c)
    d3 = sign(p, c, a)
    has_neg = (d1 < -1e-9) or (d2 < -1e-9) or (d3 < -1e-9)
    has_pos = (d1 > 1e-9) or (d2 > 1e-9) or (d3 > 1e-9)
    return not (has_neg and has_pos)


def _triangulate_polygon_2d(pts_2d: list[tuple[float, float]]) -> list[tuple[int, int, int]]:
    """Ear-clipping triangulation for arbitrary simple 2D polygons (convex or concave)."""
    n = len(pts_2d)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]

    area2 = sum(
        pts_2d[i][0] * pts_2d[(i + 1) % n][1] - pts_2d[(i + 1) % n][0] * pts_2d[i][1]
        for i in range(n)
    )
    order = list(range(n))
    if area2 < 0:
        order.reverse()

    tris: list[tuple[int, int, int]] = []
    guard = n * n + 10
    while len(order) > 3 and guard > 0:
        guard -= 1
        clipped = False
        m = len(order)
        for i in range(m):
            i0 = order[(i - 1) % m]
            i1 = order[i]
            i2 = order[(i + 1) % m]
            a, b, c = pts_2d[i0], pts_2d[i1], pts_2d[i2]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-9:
                continue
            if any(
                idx not in (i0, i1, i2) and _point_in_tri_2d(pts_2d[idx], a, b, c)
                for idx in order
            ):
                continue
            tris.append((i0, i1, i2))
            order.pop(i)
            clipped = True
            break
        if not clipped:
            break

    if len(order) >= 3:
        for i in range(1, len(order) - 1):
            tris.append((order[0], order[i], order[i + 1]))
    return tris


def _parse_multipolygon_2d_at_z(wkt: str, origin_x: float, origin_y: float, base_z: float) -> list[list[tuple[float, float, float]]]:
    """Parses a 2D POLYGON/MULTIPOLYGON WKT exterior ring into a flat LOD0 footprint ring at base_z."""
    if not wkt:
        return []
    # Extract outer rings (first ring of each polygon inside MULTIPOLYGON or POLYGON)
    faces: list[list[tuple[float, float, float]]] = []
    for raw_ring in re.findall(r"\(\(([^()]+)\)", wkt):
        pts: list[tuple[float, float, float]] = []
        for token in raw_ring.split(","):
            parts = token.strip().split()
            if len(parts) < 2:
                continue
            pt = (float(parts[0]) - origin_x, float(parts[1]) - origin_y, base_z)
            if not pts or (abs(pt[0] - pts[-1][0]) > 1e-6 or abs(pt[1] - pts[-1][1]) > 1e-6):
                pts.append(pt)
        if len(pts) > 1 and (abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6):
            pts.pop()
        if len(pts) >= 3:
            faces.append(pts)
    return faces


def _build_lod0_footprint_mesh(
    faces_2d: list[list[tuple[float, float, float]]],
    fill_color: tuple[float, float, float],
    base_vertex_index: int,
):
    """Triangulates 2D CityGML LOD0 ground footprints (flat triangles with +Z normal)."""
    vertices: list[float] = []
    normals: list[float] = []
    colors: list[float] = []
    indices: list[int] = []
    v_idx = base_vertex_index

    for fpts in faces_2d:
        pts_2d = [(p[0], p[1]) for p in fpts]
        tris = _triangulate_polygon_2d(pts_2d)
        if not tris:
            continue
        for p in fpts:
            vertices.extend([p[0], p[1], p[2]])
            normals.extend([0.0, 0.0, 1.0])
            colors.extend([fill_color[0], fill_color[1], fill_color[2], 1.0])
        for i0, i1, i2 in tris:
            a, b, c = fpts[i0], fpts[i1], fpts[i2]
            cz = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cz < 0:
                indices.extend([v_idx + i0, v_idx + i2, v_idx + i1])
            else:
                indices.extend([v_idx + i0, v_idx + i1, v_idx + i2])
        v_idx += len(fpts)

    return vertices, normals, colors, indices, v_idx - base_vertex_index


def _build_polyhedral_mesh(
    faces: list[list[tuple[float, float, float]]],
    base_z: float,
    h: float,
    wall_color: tuple[float, float, float],
    roof_color: tuple[float, float, float],
    base_vertex_index: int,
    lod_level: int,
):
    """Triangulates a 3D PolyhedralSurface into vertices, outward normals, vertex colors, and indices."""
    vertices: list[float] = []
    normals: list[float] = []
    colors: list[float] = []
    indices: list[int] = []
    v_idx = base_vertex_index

    # Collect 2D base rings for outward wall-normal verification
    base_rings: list[list[tuple[float, float]]] = []
    for fpts in faces:
        nrm = _newell_normal(fpts)
        if nrm and abs(nrm[2]) > 0.7:
            avg_z = sum(p[2] for p in fpts) / len(fpts)
            if avg_z <= base_z + h * 0.5:
                base_rings.append([(p[0], p[1]) for p in fpts])

    for fpts in faces:
        nrm = _newell_normal(fpts)
        if not nrm:
            continue
        nx, ny, nz = nrm
        avg_z = sum(p[2] for p in fpts) / len(fpts)
        is_base = (avg_z <= base_z + 0.10) and (nz < -0.5)
        is_roof = (not is_base) and (abs(nz) > 0.15)

        if is_roof and nz < 0:
            nx, ny, nz = -nx, -ny, -nz
        elif is_base and nz > 0:
            nx, ny, nz = -nx, -ny, -nz
        elif not is_roof and not is_base and base_rings:
            mx = sum(p[0] for p in fpts) / len(fpts) + nx * 0.08
            my = sum(p[1] for p in fpts) / len(fpts) + ny * 0.08
            if any(_point_in_poly_2d(mx, my, ring) for ring in base_rings):
                nx, ny, nz = -nx, -ny, -nz

        # Build local orthonormal basis (U, V) in the face plane
        ax, ay, az = (1.0, 0.0, 0.0) if abs(nx) < 0.9 else (0.0, 1.0, 0.0)
        ux = ay * nz - az * ny
        uy = az * nx - ax * nz
        uz = ax * ny - ay * nx
        umag = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
        ux, uy, uz = ux / umag, uy / umag, uz / umag
        vx = ny * uz - nz * uy
        vy = nz * ux - nx * uz
        vz = nx * uy - ny * ux

        p0 = fpts[0]
        pts_2d = [
            ((p[0] - p0[0]) * ux + (p[1] - p0[1]) * uy + (p[2] - p0[2]) * uz,
             (p[0] - p0[0]) * vx + (p[1] - p0[1]) * vy + (p[2] - p0[2]) * vz)
            for p in fpts
        ]
        tris = _triangulate_polygon_2d(pts_2d)
        if not tris:
            continue

        if is_roof and lod_level >= 2:
            face_col = ROOF_COLOR_SLOPED
        elif is_roof and lod_level >= 1:
            face_col = roof_color
        else:
            face_col = wall_color
        for p in fpts:
            vertices.extend([p[0], p[1], p[2]])
            normals.extend([nx, ny, nz])
            colors.extend([face_col[0], face_col[1], face_col[2], 1.0])

        for i0, i1, i2 in tris:
            a, b, c = fpts[i0], fpts[i1], fpts[i2]
            e1 = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
            e2 = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
            cx = e1[1] * e2[2] - e1[2] * e2[1]
            cy = e1[2] * e2[0] - e1[0] * e2[2]
            cz = e1[0] * e2[1] - e1[1] * e2[0]
            if (cx * nx + cy * ny + cz * nz) < 0:
                indices.extend([v_idx + i0, v_idx + i2, v_idx + i1])
            else:
                indices.extend([v_idx + i0, v_idx + i1, v_idx + i2])

        v_idx += len(fpts)

    return vertices, normals, colors, indices, v_idx - base_vertex_index


def _fetch_all_multi_lod_buildings() -> tuple[list[dict[str, Any]], float, float]:
    """Queries all multi-LOD urban_structure rows directly from PostGIS (no 3,000-row cap)."""
    if not db.configured():
        return [], 0.0, 0.0
    with db.get_connection() as con, con.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = 60000")
        cur.execute("SELECT to_regclass('public.urban_structure') IS NOT NULL AS present")
        if not bool(cur.fetchone()["present"]):
            return [], 0.0, 0.0

        origin_x, origin_y = 579400.0, 6131700.0
        cur.execute("SELECT to_regclass('public.elevation_cell') IS NOT NULL AS present")
        if bool(cur.fetchone()["present"]):
            cur.execute("SELECT min(ST_XMin(geom)) AS x1, min(ST_YMin(geom)) AS y1 FROM elevation_cell")
            ext = cur.fetchone()
            if ext and ext["x1"] is not None:
                origin_x, origin_y = float(ext["x1"]), float(ext["y1"])

        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'urban_structure'"
        )
        cols = {r["column_name"] for r in cur.fetchall()}

        lod0_expr = (
            "ST_AsText(COALESCE(geom_lod0, ST_Multi(ST_Force2D(ST_GeometryN(geom, 1))))) AS wkt_lod0"
            if "geom_lod0" in cols
            else "ST_AsText(ST_Multi(ST_Force2D(ST_GeometryN(geom, 1)))) AS wkt_lod0"
        )
        lod1_expr = (
            "ST_AsText(COALESCE(geom_lod1, geom)) AS wkt_lod1"
            if "geom_lod1" in cols
            else "ST_AsText(geom) AS wkt_lod1"
        )

        roof_expr = "roof_type" if "roof_type" in cols else "'FLAT' AS roof_type"
        src_expr = "height_source" if "height_source" in cols else "'DEFAULT' AS height_source"

        cur.execute(
            f"SELECT structure_id AS id, cell_id::text, usage_category AS usage, "
            f"base_elevation AS base, height, {roof_expr}, {src_expr}, "
            f"ST_XMin(geom) AS x1, ST_YMin(geom) AS y1, ST_XMax(geom) AS x2, ST_YMax(geom) AS y2, "
            f"{lod0_expr}, {lod1_expr}, ST_AsText(geom) AS wkt_lod2 "
            f"FROM urban_structure ORDER BY structure_id ASC"
        )

        buildings: list[dict[str, Any]] = []
        for r in cur.fetchall():
            base_z = float(r["base"])
            faces_lod0 = _parse_multipolygon_2d_at_z(r["wkt_lod0"], origin_x, origin_y, base_z + 0.15)
            faces_lod1 = _parse_polyhedral_wkt(r["wkt_lod1"], origin_x, origin_y)
            faces_lod2 = _parse_polyhedral_wkt(r["wkt_lod2"], origin_x, origin_y)
            buildings.append({
                "id": str(r["id"]),
                "cell_id": r["cell_id"],
                "usage": r["usage"] or "RESIDENTIAL",
                "base": base_z,
                "height": float(r["height"]),
                "roof_type": r["roof_type"] or "FLAT",
                "height_source": r["height_source"] or "DEFAULT",
                "x": round(float(r["x1"]) - origin_x, 2),
                "z": round(float(r["y1"]) - origin_y, 2),
                "width": round(float(r["x2"]) - float(r["x1"]), 2),
                "depth": round(float(r["y2"]) - float(r["y1"]), 2),
                "faces_lod0": faces_lod0,
                "faces_lod1": faces_lod1,
                "faces_lod2": faces_lod2,
            })
        return buildings, origin_x, origin_y


def _build_glb(items: list[dict[str, Any]], lod_level: int = 2) -> bytes:
    """Builds a binary glTF 2.0 (GLB) with building geometry styled according to LOD in Z-Up."""
    all_vertices: list[float] = []
    all_normals: list[float] = []
    all_colors: list[float] = []
    all_indices: list[int] = []
    all_batch_ids: list[float] = []

    v_count = 0
    min_pos = [float("inf"), float("inf"), float("inf")]
    max_pos = [float("-inf"), float("-inf"), float("-inf")]

    for b_idx, b in enumerate(items):
        x = float(b["x"])
        # Note: in GIS, Y is North (depth), Z is height (base elevation)
        y = float(b["z"])
        base_z = float(b.get("base", 0.0))
        w = float(b["width"])
        d = float(b["depth"])
        h = float(b["height"])
        usage = b.get("usage", "RESIDENTIAL")
        base_color = USAGE_COLORS.get(usage, (0.76, 0.70, 0.61))
        faces = b.get("faces_lod2") if lod_level >= 2 else (b.get("faces_lod1") if lod_level == 1 else b.get("faces_lod0"))
        if faces is None:
            faces = b.get("faces")

        if lod_level == 0 and faces:
            verts, norms, cols, inds, added_v = _build_lod0_footprint_mesh(faces, base_color, v_count)
            if added_v > 0:
                all_vertices.extend(verts)
                all_normals.extend(norms)
                all_colors.extend(cols)
                all_indices.extend(inds)
                all_batch_ids.extend([float(b_idx)] * added_v)
                for i in range(0, len(verts), 3):
                    min_pos[0] = min(min_pos[0], verts[i])
                    min_pos[1] = min(min_pos[1], verts[i + 1])
                    min_pos[2] = min(min_pos[2], verts[i + 2])
                    max_pos[0] = max(max_pos[0], verts[i])
                    max_pos[1] = max(max_pos[1], verts[i + 1])
                    max_pos[2] = max(max_pos[2], verts[i + 2])
                v_count += added_v
                continue

        if lod_level >= 1 and faces:
            verts, norms, cols, inds, added_v = _build_polyhedral_mesh(
                faces, base_z, h, base_color, ROOF_COLOR, v_count, lod_level
            )
            if added_v > 0:
                all_vertices.extend(verts)
                all_normals.extend(norms)
                all_colors.extend(cols)
                all_indices.extend(inds)
                all_batch_ids.extend([float(b_idx)] * added_v)
                for i in range(0, len(verts), 3):
                    min_pos[0] = min(min_pos[0], verts[i])
                    min_pos[1] = min(min_pos[1], verts[i + 1])
                    min_pos[2] = min(min_pos[2], verts[i + 2])
                    max_pos[0] = max(max_pos[0], verts[i])
                    max_pos[1] = max(max_pos[1], verts[i + 1])
                    max_pos[2] = max(max_pos[2], verts[i + 2])
                v_count += added_v
                continue

        # Fallback: rectangular geometry (used in synthetic demo mode)
        if lod_level == 0:
            footprint_z = base_z + 0.15
            verts = [
                x, y, footprint_z,
                x + w, y, footprint_z,
                x + w, y + d, footprint_z,
                x, y + d, footprint_z,
            ]
            norms = [0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1]
            inds = [v_count, v_count + 1, v_count + 2, v_count, v_count + 2, v_count + 3]
            all_vertices.extend(verts)
            all_normals.extend(norms)
            all_indices.extend(inds)
            for _ in range(4):
                all_colors.extend([base_color[0], base_color[1], base_color[2], 1.0])
                all_batch_ids.append(float(b_idx))
            min_pos[0] = min(min_pos[0], x)
            min_pos[1] = min(min_pos[1], y)
            min_pos[2] = min(min_pos[2], footprint_z)
            max_pos[0] = max(max_pos[0], x + w)
            max_pos[1] = max(max_pos[1], y + d)
            max_pos[2] = max(max_pos[2], footprint_z)
            v_count += 4
            continue

        verts, norms, inds = _create_cube_mesh_z_up(x, y, base_z, w, d, h, v_count)
        all_vertices.extend(verts)
        all_normals.extend(norms)
        all_indices.extend(inds)

        for v_i in range(24):
            col = ROOF_COLOR if (lod_level >= 1 and v_i < 4) else base_color
            all_colors.extend([col[0], col[1], col[2], 1.0])
            all_batch_ids.append(float(b_idx))

        min_pos[0] = min(min_pos[0], x)
        min_pos[1] = min(min_pos[1], y)
        min_pos[2] = min(min_pos[2], base_z)
        max_pos[0] = max(max_pos[0], x + w)
        max_pos[1] = max(max_pos[1], y + d)
        max_pos[2] = max(max_pos[2], base_z + h)
        v_count += 24

        # For LOD 1 & LOD 2 boxes: Add roof parapet / edge trim
        if lod_level >= 1 and w > 2 and d > 2:
            trim_h = 0.35 if lod_level == 1 else 0.5
            trim_z = base_z + h
            t_verts, t_norms, t_inds = _create_cube_mesh_z_up(x - 0.15, y - 0.15, trim_z, w + 0.3, d + 0.3, trim_h, v_count)
            all_vertices.extend(t_verts)
            all_normals.extend(t_norms)
            all_indices.extend(t_inds)
            trim_color = (0.37, 0.54, 0.58)
            for _ in range(24):
                all_colors.extend([trim_color[0], trim_color[1], trim_color[2], 1.0])
                all_batch_ids.append(float(b_idx))
            max_pos[2] = max(max_pos[2], trim_z + trim_h)
            v_count += 24

        # For LOD 2 boxes: Add rooftop mechanical room
        if lod_level >= 2 and w > 4 and d > 4 and h > 6:
            core_w, core_d, core_h = w * 0.45, d * 0.45, 1.2
            core_x = x + (w - core_w) / 2
            core_y = y + (d - core_d) / 2
            core_z = base_z + h + 0.35
            c_verts, c_norms, c_inds = _create_cube_mesh_z_up(core_x, core_y, core_z, core_w, core_d, core_h, v_count)
            all_vertices.extend(c_verts)
            all_normals.extend(c_norms)
            all_indices.extend(c_inds)
            core_color = (0.13, 0.24, 0.29)
            for _ in range(24):
                all_colors.extend([core_color[0], core_color[1], core_color[2], 1.0])
                all_batch_ids.append(float(b_idx))
            max_pos[2] = max(max_pos[2], core_z + core_h)
            v_count += 24

    if all_vertices:
        all_vertices = _project_vertices_to_root_enu(all_vertices)
        min_pos = [min(all_vertices[0::3]), min(all_vertices[1::3]), min(all_vertices[2::3])]
        max_pos = [max(all_vertices[0::3]), max(all_vertices[1::3]), max(all_vertices[2::3])]
    else:
        min_pos = [0, 0, 0]
        max_pos = [0, 0, 0]

    pos_bytes = struct.pack(f"<{len(all_vertices)}f", *all_vertices)
    norm_bytes = struct.pack(f"<{len(all_normals)}f", *all_normals)
    col_bytes = struct.pack(f"<{len(all_colors)}f", *all_colors)
    batch_bytes = struct.pack(f"<{len(all_batch_ids)}f", *all_batch_ids)

    if v_count > 65535:
        idx_format = f"<{len(all_indices)}I"
        idx_component_type = 5125
    else:
        idx_format = f"<{len(all_indices)}H"
        idx_component_type = 5123
    idx_bytes = struct.pack(idx_format, *all_indices)

    def pad4(data: bytes) -> bytes:
        padding = (4 - (len(data) % 4)) % 4
        return data + b"\x00" * padding

    p_pos = pad4(pos_bytes)
    p_norm = pad4(norm_bytes)
    p_col = pad4(col_bytes)
    p_batch = pad4(batch_bytes)
    p_idx = pad4(idx_bytes)

    total_bin = p_pos + p_norm + p_col + p_batch + p_idx

    offset_pos = 0
    offset_norm = len(p_pos)
    offset_col = offset_norm + len(p_norm)
    offset_batch = offset_col + len(p_col)
    offset_idx = offset_batch + len(p_batch)

    # glTF specification is Y-UP. When a b3dm is loaded in 3D Tiles (Z-UP),
    # Cesium applies an implicit rotation [1,0,0, 0,0,1, 0,-1,0] to convert glTF Y-up to 3D Tiles Z-up.
    # To neutralize this and keep our mesh exactly upright in ENU:
    gltf_dict = {
        "asset": {"version": "2.0", "generator": "FloodLab 3D Z-Up Tiler for CesiumJS"},
        "scenes": [{"nodes": [0]}],
        "nodes": [
            {
                "mesh": 0,
                # Rotation: [1, 0, 0, 0,  0, 0, -1, 0,  0, 1, 0, 0,  0, 0, 0, 1]
                # counteracts Cesium's internal b3dm y-to-z rotation
                "matrix": [
                    1.0, 0.0, 0.0, 0.0,
                    0.0, 0.0, -1.0, 0.0,
                    0.0, 1.0, 0.0, 0.0,
                    0.0, 0.0, 0.0, 1.0,
                ]
            }
        ],
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": 0,
                            "NORMAL": 1,
                            "COLOR_0": 2,
                            "_BATCHID": 3,
                        },
                        "indices": 4,
                        "material": 0,
                        "mode": 4,
                    }
                ]
            }
        ],
        "materials": [
            {
                "pbrMetallicRoughness": {
                    "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                    "metallicFactor": 0.05,
                    "roughnessFactor": 0.75,
                },
                "doubleSided": True,
            }
        ],
        "accessors": [
            {
                "bufferView": 0,
                "byteOffset": 0,
                "componentType": 5126,
                "count": v_count,
                "type": "VEC3",
                "max": max_pos,
                "min": min_pos,
            },
            {
                "bufferView": 1,
                "byteOffset": 0,
                "componentType": 5126,
                "count": v_count,
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "byteOffset": 0,
                "componentType": 5126,
                "count": v_count,
                "type": "VEC4",
            },
            {
                "bufferView": 3,
                "byteOffset": 0,
                "componentType": 5126,
                "count": v_count,
                "type": "SCALAR",
                "min": [0.0],
                "max": [float(max(0, len(items) - 1))],
            },
            {
                "bufferView": 4,
                "byteOffset": 0,
                "componentType": idx_component_type,
                "count": len(all_indices),
                "type": "SCALAR",
            },
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": offset_pos, "byteLength": len(pos_bytes), "target": 34962},
            {"buffer": 0, "byteOffset": offset_norm, "byteLength": len(norm_bytes), "target": 34962},
            {"buffer": 0, "byteOffset": offset_col, "byteLength": len(col_bytes), "target": 34962},
            {"buffer": 0, "byteOffset": offset_batch, "byteLength": len(batch_bytes), "target": 34962},
            {"buffer": 0, "byteOffset": offset_idx, "byteLength": len(idx_bytes), "target": 34963},
        ],
        "buffers": [{"byteLength": len(total_bin)}],
    }

    json_str = json.dumps(gltf_dict, separators=(",", ":"))
    json_bytes = json_str.encode("utf-8")
    # glTF 2.0 chunk 0 (JSON) MUST be padded with trailing spaces (0x20), NOT null bytes
    json_pad_len = (4 - (len(json_bytes) % 4)) % 4
    json_padded = json_bytes + b" " * json_pad_len

    glb_header_len = 12
    chunk0_header_len = 8
    chunk1_header_len = 8
    total_len = glb_header_len + chunk0_header_len + len(json_padded) + chunk1_header_len + len(total_bin)

    glb = bytearray()
    glb.extend(struct.pack("<4sII", b"glTF", 2, total_len))
    glb.extend(struct.pack("<II", len(json_padded), 0x4E4F534A))
    glb.extend(json_padded)
    glb.extend(struct.pack("<II", len(total_bin), 0x004E4942))
    glb.extend(total_bin)

    return bytes(glb)


def _build_b3dm(items: list[dict[str, Any]], lod_level: int = 2) -> bytes:
    """Packages b3dm with Feature Table & Batch Table."""
    glb_bytes = _build_glb(items, lod_level)

    feature_table_dict = {"BATCH_LENGTH": len(items)}
    ft_json = json.dumps(feature_table_dict, separators=(",", ":")).encode("utf-8")
    ft_pad = (8 - (len(ft_json) % 8)) % 8
    ft_json += b" " * ft_pad

    batch_table_dict = {
        "id": [str(b.get("id", i)) for i, b in enumerate(items)],
        "cell_id": [str(b.get("cell_id", "")) for b in items],
        "usage": [str(b.get("usage", "RESIDENTIAL")) for b in items],
        "height": [float(b.get("height", 0)) for b in items],
        "base": [float(b.get("base", 0)) for b in items],
        "roof_type": [str(b.get("roof_type", "FLAT")) for b in items],
        "height_source": [str(b.get("height_source", "DEFAULT")) for b in items],
    }
    bt_json = json.dumps(batch_table_dict, separators=(",", ":")).encode("utf-8")
    bt_pad = (8 - (len(bt_json) % 8)) % 8
    bt_json += b" " * bt_pad

    header_len = 28
    total_byte_length = header_len + len(ft_json) + 0 + len(bt_json) + 0 + len(glb_bytes)

    header = struct.pack(
        "<4sIIIIII",
        b"b3dm",
        1,
        total_byte_length,
        len(ft_json),
        0,
        len(bt_json),
        0,
    )

    return header + ft_json + bt_json + glb_bytes


def _make_bounding_box_z_up(items: list[dict[str, Any]]) -> list[float]:
    """Calculates [center_x, center_y, center_z, hx, 0, 0, 0, hy, 0, 0, 0, hz] in root ENU."""
    if not items:
        return [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]
    min_x = min(b["x"] for b in items)
    max_x = max(b["x"] + b["width"] for b in items)
    min_y = min(b["z"] for b in items)
    max_y = max(b["z"] + b["depth"] for b in items)
    min_z = min(b.get("base", 0) for b in items)
    max_z = max(b.get("base", 0) + max(b.get("ridge_height") or b["height"], b["height"]) for b in items)

    corners = [
        _local_to_root_enu(px, py, pz)
        for px in (min_x, max_x)
        for py in (min_y, max_y)
        for pz in (min_z, max_z)
    ]
    cxs = [c[0] for c in corners]
    cys = [c[1] for c in corners]
    czs = [c[2] for c in corners]

    cx = (min(cxs) + max(cxs)) / 2.0
    cy = (min(cys) + max(cys)) / 2.0
    cz = (min(czs) + max(czs)) / 2.0
    hx = (max(cxs) - min(cxs)) / 2.0 + 0.5
    hy = (max(cys) - min(cys)) / 2.0 + 0.5
    hz = (max(czs) - min(czs)) / 2.0 + 0.5

    return [
        round(cx, 3), round(cy, 3), round(cz, 3),
        round(hx, 3), 0, 0,
        0, round(hy, 3), 0,
        0, 0, round(hz, 3),
    ]


def _build_quadtree_tiles(
    items: list[dict[str, Any]],
    prefix: str,
    out_path: Path,
    depth: int = 0,
    max_items: int = 350,
    max_depth: int = 4,
    tile_stats: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Recursively builds adaptive quadtree nodes with LOD1 -> LOD2 leaf b3dm pairs."""
    node_box = _make_bounding_box_z_up(items)

    def _emit_leaf() -> dict[str, Any]:
        lod1_b3dm = _build_b3dm(items, lod_level=1)
        lod1_filename = f"{prefix}_lod1.b3dm"
        (out_path / lod1_filename).write_bytes(lod1_b3dm)

        lod2_b3dm = _build_b3dm(items, lod_level=2)
        lod2_filename = f"{prefix}_lod2.b3dm"
        (out_path / lod2_filename).write_bytes(lod2_b3dm)

        if tile_stats is not None:
            tile_stats["leaf_pairs"] += 1
            tile_stats["max_leaf_buildings"] = max(tile_stats["max_leaf_buildings"], len(items))

        return {
            "boundingVolume": {"box": node_box},
            "geometricError": 5.5,
            "refine": "REPLACE",
            "content": {"uri": lod1_filename},
            "children": [
                {
                    "boundingVolume": {"box": node_box},
                    "geometricError": 0.0,
                    "refine": "REPLACE",
                    "content": {"uri": lod2_filename},
                }
            ],
        }

    if len(items) <= max_items or depth >= max_depth:
        return _emit_leaf()

    min_bx = min(b["x"] for b in items)
    max_bx = max(b["x"] + b["width"] for b in items)
    min_by = min(b["z"] for b in items)
    max_by = max(b["z"] + b["depth"] for b in items)
    mid_x = (min_bx + max_bx) / 2.0
    mid_y = (min_by + max_by) / 2.0

    quads: dict[str, list[dict[str, Any]]] = {"00": [], "10": [], "01": [], "11": []}
    for b in items:
        cx = b["x"] + b["width"] / 2.0
        cy = b["z"] + b["depth"] / 2.0
        qx = 1 if cx >= mid_x else 0
        qy = 1 if cy >= mid_y else 0
        quads[f"{qx}{qy}"].append(b)

    non_empty = [(suffix, q_items) for suffix, q_items in quads.items() if q_items]
    if len(non_empty) <= 1:
        return _emit_leaf()

    children = [
        _build_quadtree_tiles(
            q_items,
            f"{prefix}{suffix}",
            out_path,
            depth=depth + 1,
            max_items=max_items,
            max_depth=max_depth,
            tile_stats=tile_stats,
        )
        for suffix, q_items in non_empty
    ]

    return {
        "boundingVolume": {"box": node_box},
        "geometricError": round(max(7.5, 16.0 / (depth + 1)), 2),
        "refine": "REPLACE",
        "children": children,
    }


def generate_3d_tiles(output_dir: Path | str | None = None) -> dict[str, Any]:
    """Generates adaptive quadtree Z-Up OGC 3D tiles with ECEF georeferenced transform for CesiumJS."""
    out_path = Path(output_dir) if output_dir else TILES_DIR
    out_path.mkdir(parents=True, exist_ok=True)

    # Remove stale .b3dm files from prior runs before writing new adaptive tiles
    for old_tile in out_path.glob("*.b3dm"):
        old_tile.unlink(missing_ok=True)

    buildings: list[dict[str, Any]] = []

    if db.configured():
        try:
            buildings, _, _ = _fetch_all_multi_lod_buildings()
        except Exception as exc:
            print(f"[tiler] DB fetch failed ({type(exc).__name__}: {exc}); falling back to demo.", flush=True)
            buildings = []

    if not buildings:
        demo_data = demo.demo_scene()
        buildings = demo_data["buildings"]

    # --- 1. LOD 0: Global Batched Mesh (2D Ground Footprints) ---
    lod0_b3dm = _build_b3dm(buildings, lod_level=0)
    (out_path / "lod0_root.b3dm").write_bytes(lod0_b3dm)
    root_box = _make_bounding_box_z_up(buildings)

    # --- 2. LOD 1 & LOD 2: Adaptive Quadtree Spatial Partitioning ---
    min_bx = min(b["x"] for b in buildings)
    max_bx = max(b["x"] + b["width"] for b in buildings)
    min_by = min(b["z"] for b in buildings)
    max_by = max(b["z"] + b["depth"] for b in buildings)
    mid_x_split = (min_bx + max_bx) / 2.0
    mid_y_split = (min_by + max_by) / 2.0

    quadrants: dict[str, list[dict[str, Any]]] = {
        "q00": [], "q10": [], "q01": [], "q11": [],
    }

    for b in buildings:
        bx = b["x"] + b["width"] / 2.0
        by = b["z"] + b["depth"] / 2.0
        qx = 1 if bx >= mid_x_split else 0
        qy = 1 if by >= mid_y_split else 0
        quadrants[f"q{qx}{qy}"].append(b)

    tile_stats = {"leaf_pairs": 0, "max_leaf_buildings": 0}
    lod_children = [
        _build_quadtree_tiles(
            q_buildings,
            q_name,
            out_path,
            depth=0,
            max_items=350,
            max_depth=4,
            tile_stats=tile_stats,
        )
        for q_name, q_buildings in quadrants.items()
        if q_buildings
    ]

    # Standard ENU (Z-Up) to ECEF transform matrix
    transform_matrix = _east_north_up_to_fixed_frame(BELLINGE_LAT_DEG, BELLINGE_LON_DEG, BELLINGE_HEIGHT)

    tileset = {
        "asset": {
            "version": "1.0",
            "tilesetVersion": "3.2.0",
            "generator": "FloodLab 3D Z-Up Adaptive Quadtree Tiler for CesiumJS",
        },
        "geometricError": 64.0,
        "root": {
            "transform": transform_matrix,
            "boundingVolume": {"box": root_box},
            "geometricError": 24.0,
            "refine": "REPLACE",
            "content": {"uri": "lod0_root.b3dm"},
            "children": lod_children,
        },
    }

    tileset_file = out_path / "tileset.json"
    tileset_file.write_text(json.dumps(tileset, indent=2), encoding="utf-8")

    return {
        "status": "ok",
        "tileset_path": str(tileset_file),
        "total_buildings": len(buildings),
        "leaf_pairs": tile_stats["leaf_pairs"],
        "max_leaf_buildings": tile_stats["max_leaf_buildings"],
        "transform": "Bellinge (Z-Up to WGS84 ECEF)",
        "lod_levels": ["LOD0 (Global Batched)", "Adaptive Quadtree LOD1", "Adaptive Quadtree LOD2"],
    }


if __name__ == "__main__":
    res = generate_3d_tiles()
    print("Cesium Z-Up 3D Tiles Generation Complete:", res)
