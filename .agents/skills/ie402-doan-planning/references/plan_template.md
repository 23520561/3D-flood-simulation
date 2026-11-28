# IE402 Đồ án Plan Template

Use this structure when producing a plan with the `ie402-doan-planning` skill.

---

## 1. Goal & Scope
- **Objective**: `<What is being designed or changed>`
- **In-Scope Files / Layers**: `<Database / Processing Scripts / Backend API / Frontend 3D UI / Docs & Slides>`
- **Current Baseline**: `<Brief factual summary of existing files/tables/endpoints observed>`

## 2. IE402 Theory & Design Decisions (Gates 1–4)
- **CRS & Elevation Semantics (Ch. 1, 8)**: `<Projected SRID in meters (e.g., EPSG:25832); DTM/DSM/subsurface distinction>`
- **3D / 4D Data Model Choice (Ch. 2–6)**:
  - Chosen model(s): `<e.g., V3D hybrid: PolygonZ grid/TIN + LOD1 PolyhedralSurfaceZ B-Rep + LineStringZ Network + Snapshot time-series>`
  - Trade-off & selection rationale (6 Ch.2 criteria / 8 Ch.6 criteria): `<Why this fits entities, queries, and resources; any documented MVP trade-offs>`
  - Topology & orientation invariants: `<Closure, outward normals, node-edge matching, cross-layer FKs>`
- **3-Level Modeling & Architecture Placement (Ch. 7)**:
  - Conceptual -> Logical -> Physical mapping: `<Entities -> tables/types -> GiST indexes / SFCGAL>`
  - Tier placement & OGC standards: `<Data / Business API / Presentation; bbox or 3D Tiles loading; ST_* functions>`
- **Spatial Analysis Design — if applicable (Ch. 8)**:
  - Distinguish Query vs. Analysis vs. Modeling.
  - 6-Step Workflow mapping: `<1. Criteria -> 2. Prep -> 3. Buffer/Overlay/3D ops -> 4. Execution -> 5. Validation/sensitivity -> 6. Output & limitations>`

## 3. Đồ án Checklist Impact Matrix
Map the planned work to [checklist_template.md](../../ie402-doan-alignment/references/checklist_template.md):

| Checklist ID | Requirement | Current Status | Target Status After Plan | How This Plan Satisfies It |
|---|---|---|---|---|
| `e.g., 2.3` | Topology & Orientation Integrity | `MISALIGNED` | `PASS` | `<Specific fix>` |
| `e.g., 5.3` | 6-Step Spatial Analysis | `PARTIAL` | `PASS` | `<Specific analysis pipeline>` |

## 4. Ordered Implementation Tasks
Break work into concrete, verifiable steps (with exact target file paths):

1. **Task 1 — `<Title>`** (`<target file(s)>`)
   - Changes: `<Exact schema/code/query/UI changes>`
   - Theory constraint: `<e.g., enforce projected SRID, outward face winding, GIST index>`
2. **Task 2 — `<Title>`** (`<target file(s)>`)
   - ...

## 5. Verification & Rubric A4 Readiness Checks
- **Technical / Spatial Invariant Checks**: `<Exact SQL queries, ST_IsValid/ST_Volume/orientation checks, API/UI tests>`
- **Sensitivity / Sanity Validation (Ch. 8 Step 5)**: `<Parameter variations or ground-truth checks>`
- **Rubric A4 Artifacts (Ch. 1, Syllabus)**: `<Quantitative metrics, comparison tables, ER/architecture diagrams, or demo steps to capture for report/slides>`
