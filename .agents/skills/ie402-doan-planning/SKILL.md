---
name: ie402-doan-planning
description: >-
  Theory-grounded planning skill for the IE402 (GIS 3D) Đồ án. Use whenever
  planning new features, database changes, data-processing pipelines, spatial
  analysis workflows, backend APIs, 3D frontend modules, or reports/slides so
  every design decision and task plan explicitly aligns with
  `references_and_requirements/` base theory and the Đồ án checklist.
---

# IE402 Đồ án Planning Skill

Create implementation, architecture, and deliverable plans that are **explicitly grounded in IE402 GIS 3D theory** (`references_and_requirements/`) and **verified against the Đồ án requirements checklist** before any code or report edits begin.

## Reference Base (Load Before Planning)

Read the shared IE402 references (distilled from `references_and_requirements/IE402.pdf` and `IE402_Chuong1..8.pptx`) and the planning template:

1. [Base Theory (Chapters 1–8)](../ie402-doan-alignment/references/base_theory_ie402.md) — Core GIS 3D concepts, 6 classification criteria, 2D/2.5D/B-Rep/CSG/3D Array/Hybrid `V3D`/LOD models, 8 comparison criteria, 4D temporal models, 3-level DB modeling, 3-tier/WebGIS 3D architecture, OGC/Spatial DBMS/`ST_*` functions, and 6-step spatial analysis (`Buffer` & `Overlay`).
2. [Đồ án Requirements & Rubric A4](../ie402-doan-alignment/references/doan_requirements.md) — CLOs `G1.1`–`G3.1`, required components (`CSDL`, `3D model`, `spatial query`, `spatial analysis`, `UI`, `demo`, `report/slides`), and Rubric A4 criteria.
3. [Đồ án Alignment Checklist](../ie402-doan-alignment/references/checklist_template.md) — 7-domain checklist to target and verify during planning.
4. [IE402 Plan Template](./references/plan_template.md) — Structured output template for plans.

*(If a specialized topic in `references_and_requirements/` needs deeper verification—e.g., exact slide exercises or syllabus wording—inspect the original files in `references_and_requirements/` directly.)*

## Planning Workflow

### Step 1: Scope the Goal & Identify Affected Checklist Items
1. Identify what is being planned (whole project roadmap, DB schema update, ETL script, spatial analysis feature, API endpoint, 3D UI module, or report/slides).
2. Inspect the current codebase/files in the target area first so the plan builds on actual tables, scripts, endpoints, and constraints—never assumptions.
3. Select all applicable items from [checklist_template.md](../ie402-doan-alignment/references/checklist_template.md) (e.g., `1.3` CRS, `2.2`–`2.4` 3D Model/Topology/LOD, `3.1`–`3.3` 4D Temporal, `4.1`–`4.5` Spatial DBMS/OGC/Indexes, `5.1`–`5.3` Spatial Query & Analysis, `6.1`–`6.4` WebGIS 3D Architecture, `7.1`–`7.3` Rubric A4).

### Step 2: Run the 5 IE402 Theory Design Gates
Before proposing tasks or file edits, validate the design against these mandatory gates:

1. **Gate 1 — Core GIS & CRS Integrity (Ch. 1 & Ch. 8)**:
   - Does the plan keep spatial geometry, descriptive attributes, topology, and metadata cleanly separated?
   - Are all metric calculations (distance, area, volume, `ST_Buffer`) explicitly planned on a **projected CRS in meters** (e.g., `EPSG:25832` or project UTM), never geographic degrees?
   - Are terrain (`DTM`/`DEM`), structures (`DSM`/`B-Rep`), and subsurface (`z < ground`) elevations kept distinct?
2. **Gate 2 — 3-Level Modeling & 3D Representation Choice (Ch. 2–6, Ch. 7)**:
   - Follow **Conceptual -> Logical -> Physical** design order (avoid ad-hoc table/JSON hacks).
   - Justify the chosen model(s) (`TIN`, `B-Rep` [`SSM`/`UDM`/`SUDM`/`3D FDS`], `CSG`, `3D Array/Voxel/Octree`, `V3D` Hybrid) using the **6 classification criteria** (Ch. 2), **8 comparison criteria & 3 trade-offs** (Ch. 6), and **CityGML LOD0–LOD4**.
   - Plan explicit **topology & orientation invariants**: closed 2-manifold solids with consistent outward normals, valid node–edge network connectivity, and populated cross-layer `V3D` links (`basin_id`, `cell_id`, etc.).
   - If time-varying (`4D`), specify **Snapshot vs. Space-Time Composite vs. Event-based** and separate `valid time` vs. `transaction time`.
3. **Gate 3 — Spatial DBMS, Indexing & WebGIS 3D Architecture (Ch. 7)**:
   - Assign responsibilities cleanly across **3 tiers**: Presentation (`CesiumJS`/`Three.js`/`deck.gl`), Business/Application (REST/WMS/WFS/3D Tiles, LOD switching), and Data (`PostgreSQL/PostGIS` + `SFCGAL`).
   - Require `USING GIST` (R-Tree) indexes on spatial columns and **view-dependent loading** (`bbox` / camera frustum / `3D Tiles`) instead of full-scene transfers.
4. **Gate 4 — Query vs. Spatial Analysis Rigor (Ch. 8)**:
   - Ensure the feature goes beyond passive rendering/filtering (`Query`) to **Spatial Analysis** (producing new spatial knowledge) or **Modeling** where required.
   - Structure analysis plans around the **6-step Spatial Analysis Workflow**: (1) Quantitative problem definition -> (2) Data prep/CRS/topology cleaning -> (3) Method selection (`Buffer` in meters, `Overlay` [`Intersection`, `Union`, `Difference`, `Clip`], Network, or 3D ops) -> (4) Execution -> (5) Ground-truth & **sensitivity validation** -> (6) Clear visual presentation with assumptions/limitations.
5. **Gate 5 — Rubric A4 & Evidence Planning (Syllabus & Ch. 1)**:
   - For any project milestone, plan what **comparative evaluations**, **quantitative metrics** (counts, areas, volumes, latency, storage), and **visual diagrams/screenshots** will be produced for the report, slides, and demo.

### Step 3: Draft the Actionable Plan
Use [plan_template.md](./references/plan_template.md) to write a concrete, ordered implementation plan containing:
- **Goal & Scope**
- **IE402 Theory & Model Rationale** (referencing the relevant chapters/criteria)
- **Checklist Impact Matrix** (which checklist IDs will be satisfied or improved, from what status to `PASS`)
- **Step-by-Step Tasks** (exact files, schema/API/UI changes, and spatial invariants)
- **Verification & Sensitivity Checks** (exact SQL/test/visual checks confirming alignment after implementation)

### Step 4: Present & Confirm
- Keep plans concise, concrete, and directly tied to workspace paths and IE402 theory.
- Flag any architectural trade-offs or MVP shortcuts explicitly (e.g., LOD1 block extrusion vs. LOD2 `SurfaceType`, or Three.js direct mesh vs. OGC `3D Tiles`) so they are documented transparently as known limitations per Rubric A4 and Ch. 8 Step 6.
