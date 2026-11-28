# IE402 Đồ án Alignment Checklist Template

Use this structure when reporting alignment for a target range (whole project or specific modules/files). Mark each item `[PASS]`, `[PARTIAL]`, `[MISALIGNED]`, `[MISSING]`, or `[N/A]` with exact file/line evidence and theory references.

---

## Audit Metadata
- **Target Range**: `<path(s) or "Whole Project">`
- **In-Scope Layers**: `<Data / DB / Processing Scripts / Backend API / Frontend 3D UI / Report & Slides>`
- **Summary Counts**: `PASS: X | PARTIAL: X | MISALIGNED: X | MISSING: X | N/A: X`

---

## 1. Problem Framing & Core GIS Concepts (Ch. 1, CLO G1.1)
- [ ] **1.1 3D Necessity Justification**: Clearly articulates why 2D `(x, y)` is insufficient and why 3D `(x, y, z)` (and/or `4D` `+t`) is required (multi-level heights, subsurface infrastructure, volumetric/flood/shadow/visibility analysis).
- [ ] **1.2 Spatial vs. Attribute Separation**: Spatial geometry and descriptive attributes are cleanly modeled and linked.
- [ ] **1.3 Coordinate Reference System (CRS / SRID) Consistency**: Explicit, consistent projected CRS (meters, e.g., UTM) for metric calculations; geographic CRS (degrees) is never used directly for distance/area/buffer computations.
- [ ] **1.4 Elevation Semantics (DEM/DTM/DSM)**: Terrain (`DTM`/`DEM`) vs. surface structures (`DSM`/buildings) vs. subsurface (`z < ground`) are clearly distinguished.

## 2. 3D Data Modeling & Theory Justification (Ch. 2–6, CLOs G1.2, G2.1, G2.3)
- [ ] **2.1 Classification & Model Selection Rationale**: Chosen model(s) are explicitly justified via the **6 classification criteria** (Ch. 2), **8 comparison criteria** (Ch. 6), **3 core trade-offs**, and **4-step selection process**.
- [ ] **2.2 Appropriate Representation per Entity Type**:
  - Terrain/continuous fields use `TIN` (2.5D) or `Raster/DEM` / `Voxel/3D Array` (when volumetric interior matters).
  - Discrete 3D structures use `B-Rep` (`SSM`/`UDM`/`SUDM`/`3D FDS` via `PolyhedralSurfaceZ`/`Solid`) or `CSG` (or Hybrid `CSG -> B-Rep`), rather than flattening 3D structures to unvalidated 2D polygons.
  - Utility/drainage/transport networks use `3D Network` (`Nodes` + `Edges` with `z` & flow/weight attributes).
  - Multi-domain urban projects follow a **Hybrid (`V3D`-like)** integration sharing a common `(x, y, z)` CRS and cross-layer foreign keys/topology.
- [ ] **2.3 Topology & Orientation Integrity**:
  - Topological relationships (**Adjacency**, **Containment**, **Connectivity**) are preserved or queryable without redundant boundary errors, gaps, or overlaps.
  - 3D B-Rep solids/faces respect closure and consistent surface normal **orientation** (no inside-out faces or unclosed shells if computing volumes).
- [ ] **2.4 Semantic Typing & LOD (CityGML)**:
  - Surface/object semantics are represented where needed (e.g., `SurfaceType`: Wall/Roof/Ground, usage categories).
  - Level of Detail (`LOD0`–`LOD4`) is explicitly defined; multi-resolution or LOD switching is used (or documented as a limitation) when rendering large scenes.

## 3. Temporal / 4D Modeling — If Time-Varying (Ch. 6, CLOs G2.1, G2.3)
- [ ] **3.1 Temporal Strategy Chosen**: Explicitly implements and justifies **Snapshot**, **Space-Time Composite**, or **Event-based** modeling suited to data density (e.g., Snapshot/array timesteps for continuous flood simulation; Event-based for urban construction/land-use changes).
- [ ] **3.2 Time Semantics (`Valid` vs. `Transaction` Time)**: Distinguishes simulation/real-world timestamps (`valid time`) from database ingestion timestamps (`created_at` / `transaction time`).
- [ ] **3.3 Temporal Querying & Redundancy Control**: Supports reconstructing state at time `t` without excessive duplication of static geometry.

## 4. Database Design, Spatial DBMS & OGC Standards (Ch. 7, CLOs G2.2, G2.3)
- [ ] **4.1 3-Level Data Modeling Traceability**: Conceptual (ER/UML) -> Logical (tables, PK/FK, abstract types) -> Physical (Spatial DBMS DDL) alignment is clear and consistent.
- [ ] **4.2 Four Data Components Present**: Geometry, Attributes, Topology (explicit tables or FK + spatial predicates), and **Metadata** (SRID, scenario/source metadata, LOD/resolution).
- [ ] **4.3 Suitable Spatial DBMS & OGC Geometry Types**: Uses a true 3D-capable Spatial DBMS (e.g., `PostgreSQL/PostGIS` + `SFCGAL` or `Oracle Spatial`) with standard OGC types (`PointZ`, `LineStringZ`, `PolygonZ`, `PolyhedralSurfaceZ`, `TIN`, `Solid`).
- [ ] **4.4 Spatial Indexing**: Geometry columns have spatial indexes (`R-Tree` / `USING GIST (...)`) to avoid full-table scans on bbox/spatial queries.
- [ ] **4.5 OGC Exchange & Service Standards**: Adheres where applicable to `Simple Features` (WKT/WKB), `CityGML`, `3D Tiles` (`tileset.json`/b3dm), `IndoorGML`, or `WMS`/`WFS`/`W3DS`.

## 5. Spatial Querying & Spatial Analysis (Ch. 7–8, CLOs G2.2, G3.1)
- [ ] **5.1 True Spatial Queries (`ST_*`)**: Queries leverage Spatial DBMS functions across the 4 groups (**Relationship**: `ST_Intersects`/`ST_3DIntersects`/`ST_Within`/`ST_DWithin`; **Measurement**: `ST_Distance`/`ST_Area`/`ST_Volume`; **Processing**: `ST_Buffer`/`ST_Intersection`/`ST_Union`/`ST_Difference`; **Accessor**: `ST_X/Y/Z`), rather than doing naive brute-force math or dropping geometry.
- [ ] **5.2 Query vs. Analysis vs. Modeling Distinction**: System goes beyond mere data listing/rendering to produce **new spatial knowledge** (analysis/modeling).
- [ ] **5.3 6-Step Spatial Analysis Workflow**:
  - Data preparation enforces unified SRID, clean geometry, and consistent units.
  - Analysis applies appropriate methods (**Buffer** in meters, **Overlay** `Intersection`/`Union`/`Difference`/`Clip`, **Network**, **Surface**, or **3D volumetric/flood/shadow/collision**).
  - Results undergo **validation / sensitivity checks** and are presented with assumptions/limitations.

## 6. System Architecture & 3D Visualization UI (Ch. 7, CLOs G2.2, G3.1)
- [ ] **6.1 3-Tier / WebGIS 3D Separation**: Clean separation of Presentation (3D WebGL/CesiumJS/Three.js), Business/Application (REST/OGC API, processing, LOD/tiling), and Data (Spatial DBMS) layers.
- [ ] **6.2 View-Dependent Data Loading**: Uses bounding box (`bbox`), frustum culling, or `3D Tiles` streaming to transfer only visible data rather than loading an entire city/scene unconditionally.
- [ ] **6.3 Faithful 3D Geometry Rendering**: Renders true 3D forms (`PolyhedralSurfaceZ`/meshes/terrain/network conduits/water surface) rather than collapsing geometry to rough 2D bounding boxes (flag MVP simplifications as `PARTIAL`).
- [ ] **6.4 Interactive GIS Controls**: Supports 3D camera navigation, layer toggles, object picking/inspection (spatial + attributes), and query/analysis/time controls.

## 7. Đồ án Deliverables & Rubric A4 Readiness (Syllabus & Ch. 1, CLOs G1.1–G3.1)
- [ ] **7.1 Complete Deliverable Set**: Source code, written report (`báo cáo`), presentation (`slides`), and demo video are present/accounted for.
- [ ] **7.2 Comparative Analysis & Quantitative Rigor (Rubric A4 "Giỏi")**: Report/docs explicitly compare candidate models/architectures with clear arguments and quantitative figures (storage savings, query speedups, impacted counts/volumes, accuracy).
- [ ] **7.3 Presentation & Visual Quality (Rubric A4 "Giỏi")**: Logical structure, complete visual diagrams (ER, architecture, model comparisons), and clear 3D visual outputs with legends.
