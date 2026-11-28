---
name: ie402-doan-alignment
description: >-
  Generate and evaluate an IE402 (GIS 3D) Đồ án alignment checklist against the
  course requirements and base theory in `references_and_requirements/`. Use when
  auditing the whole project or a specific range of code, SQL schemas, scripts,
  APIs, frontend modules, or reports/slides to verify alignment with IE402 theory
  and Đồ án rubric criteria.
---

# IE402 Đồ án Alignment Checker

Audit a target scope (the whole workspace, a subdirectory, specific source/SQL files, or documentation/slides) against the IE402 (*Hệ thống Thông tin Địa lý 3 chiều*) Đồ án requirements and Chapter 1–8 base theory from `references_and_requirements/`.

## When to Use

- The user wants a **requirements checklist** for the IE402 Đồ án grounded in `references_and_requirements/`.
- The user wants to **check alignment** of a code range (e.g., `database/`, `process_script/`, `backend/`, `frontend/`, specific files, or the entire project) against IE402 GIS 3D theory and Đồ án deliverables.

## Reference Files (Load as Needed)

1. [Đồ án Requirements & Rubric](./references/doan_requirements.md) — Course Learning Outcomes (`G1.1`–`G3.1`), required Đồ án components (CSDL, 3D model, queries, spatial analysis, UI, demo, report/slides), and A4 grading rubric.
2. [IE402 Base Theory (Chapters 1–8)](./references/base_theory_ie402.md) — Core concepts, 6 classification criteria, 2D/2.5D/B-Rep/CSG/3D Array/Hybrid V3D/LOD models, 8 comparison criteria, 4D temporal models, 3-level DB design, 3-tier/WebGIS 3D architecture, OGC/Spatial DBMS/`ST_*` functions, and 6-step spatial analysis (Buffer & Overlay).
3. [Checklist Template](./references/checklist_template.md) — Standard 7-domain checklist structure and evaluation criteria.

## Workflow

### Step 1: Define the Target Range & Applicable Domains
1. Clarify which files or directories are in the requested range:
   - **Whole project**: audit all layers (source/processed data scripts, SQL schema & inserts, backend API/DB access, frontend 3D UI, and docs/reports).
   - **Focused range** (e.g., `database/schema.sql`, `process_script/`, `backend/`, `frontend/`): inspect all files in that range and mark non-applicable domains as `N/A (out of scope)` instead of failing them unfairly.
2. Read the relevant reference files from `./references/` before evaluating. If checking a narrow range (e.g., SQL schema only), prioritize the matching sections in `base_theory_ie402.md` (e.g., Ch. 3–7).

### Step 2: Inspect the Target Code & Artifacts
Collect concrete, verifiable evidence from the files in scope:
- **Spatial representation & CRS**: coordinates `(x, y)` vs `(x, y, z)`, SRID consistency, DEM/DTM/DSM usage, vector vs raster vs TIN vs B-Rep (`PolyhedralSurfaceZ`, `Solid`, `Vertex/Edge/Face/Body`) vs CSG vs Voxel/`3D Array` vs Hybrid (`V3D`: TIN + B-Rep/UDM + Network 3D).
- **Topology & Geometry validity**: explicit vs implicit topology, `Node–Arc–Polygon` / `Vertex–Edge–Face–Body`, `Start/End` nodes, `Left/Right` or `Inner/Outer` references, closure/Euler checks, gap/overlap handling, `SurfaceType` semantics (if UDM/SUDM).
- **LOD & Multi-resolution**: CityGML LOD0–LOD4 representation, LOD switching or 3D Tiles tiling vs single-LOD approximations.
- **Temporal (4D) modeling** (if time-varying): `valid time` vs `transaction time`, Snapshot vs Space-Time Composite vs Event-based representation.
- **Database & Spatial GIS**: 3-level design traceability (Conceptual -> Logical -> Physical), 4 data components (geometry, attributes, topology, metadata), OGC types, spatial indexes (`GiST` / `R-Tree`), and in-DB `ST_*` spatial queries vs application-side geometry hacks.
- **Architecture & WebGIS 3D**: 3-tier separation (Presentation / Business / Data), view-dependent loading (`bbox` / frustum / 3D Tiles), REST/WMS/WFS/W3DS endpoints.
- **Spatial Analysis**: Distinction between simple *query* vs *analysis* (creating new spatial knowledge) vs *modeling*, adherence to the 6-step workflow, Buffer (on projected CRS in meters, 2D/3D) and Overlay (`Intersection`, `Union`, `Difference`, `Clip`), or 3D analyses (volume, visibility, flood/shadow, collision).
- **Documentation & Comparison**: Explicit justification of model choice (6 criteria / 8 criteria / 3 trade-offs / 4-step selection), quantitative metrics, visual clarity, and Đồ án deliverables (`slides`, `video demo`, `source code`, `report`).

### Step 3: Score Alignment & Cite Evidence
Evaluate every checklist item using one of five statuses:
- `PASS`: Fully implemented/documented and aligned with IE402 theory.
- `PARTIAL`: Present in simplified/MVP form or missing theoretical rigor (e.g., bounding-box extrusion instead of true `PolyhedralSurfaceZ` rendering, missing `GiST` index, query without true spatial analysis, missing model comparison).
- `MISALIGNED`: Violates IE402 theory (e.g., computing distance/buffer in geographic degrees instead of projected meters, mixed SRIDs without transform, misclassifying 2.5D TIN as true 3D solid).
- `MISSING`: Required for the target scope/Đồ án and absent.
- `N/A`: Outside the requested range (explain briefly why).

For every non-`N/A` item, cite **exact file paths, line numbers, table/function names, and observed behavior** alongside the **exact IE402 chapter/slide theory** it satisfies or violates.

### Step 4: Output the Checklist Report
1. Produce a concise summary table by domain (`PASS` / `PARTIAL` / `MISALIGNED` / `MISSING` / `N/A` counts) and an overall readiness assessment against Rubric A4.
2. Output the populated checklist following [checklist_template.md](./references/checklist_template.md).
3. End with a prioritized **Remediation Plan** (Critical Gaps -> Theoretical Rigor Improvements -> Rubric A4 Polish) tailored strictly to the inspected scope.
4. Only write the checklist to a file in the workspace if the user explicitly asks to save/export it; otherwise return it directly in the response (or as an artifact for very large whole-project audits).
