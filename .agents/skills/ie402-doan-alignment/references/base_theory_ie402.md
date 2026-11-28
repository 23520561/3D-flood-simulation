# IE402 Base Theory Reference (Chapters 1–8)

Distilled directly from `IE402_Chuong1.pptx`, `IE402_Chuong1_TT.pptx`, `IE402_Chuong2.pptx`, `IE402_Chuong3.pptx`, `IE402_Chuong3_TT1.pptx`, `IE402_Chuong3_TT2.pptx`, `IE402_Chuong4.pptx`, `IE402_Chuong5.pptx`, `IE402_Chuong6.pptx`, `IE402_Chuong7.pptx`, and `IE402_Chuong8.pptx`.

---

## Chapter 1: Core Concepts (`IE402_Chuong1.pptx`, `IE402_Chuong1_TT.pptx`)

- **5 Components of a GIS**: Hardware, Software, Data (spatial + attribute), People, Procedures.
- **3 Abstraction Levels of Models**:
  - *Conceptual*: High-level entities & business relationships, tech-independent (ER/UML).
  - *Logical*: Tables, objects, relationships, geometry types (DBMS-independent).
  - *Physical*: Actual storage, DBMS types, spatial indexes, partitioning.
- **Spatial vs. Attribute Data**:
  - *Spatial*: Position, shape, size `(x, y)` in 2D or `(x, y, z)` in 3D.
  - *Attribute*: Non-spatial descriptors (name, type, floors, year, status, etc.).
- **CRS & Elevation Models**:
  - *Geographic CRS*: lat/lon in degrees (e.g., WGS84).
  - *Projected CRS*: planar in meters (e.g., UTM). **Crucial**: metric operations (distance, area, buffer) must use projected coordinates, not degrees.
  - *DEM* (Digital Elevation Model), *DTM* (bare earth terrain, excluding buildings/trees), *DSM* (surface including buildings/trees).
- **Vector (Object-based) vs. Raster (Field-based)**:
  - *Vector*: Discrete objects with exact coordinates (`Point`, `Line`, `Polygon` in 2D; `Point 3D`, `Breakline 3D`, `Surface/TIN`, `Solid/Volume` in 3D). Strong topology & sharp boundaries; poor for continuous fields.
  - *Raster*: Regular grid of cells/pixels (`Resolution`, `Cell value`, `Row/Column`, `Georeference`). Strong for continuous phenomena & cell-wise overlay; large storage at high resolution; weak sharp boundaries. Extended to 3D as **Voxel** (volumetric pixel).
- **Dimension, Orientation, Topology**:
  - *Dimension*: `0D` Point, `1D` Line, `2D` Surface/Area, `3D` Solid/Volume (+ `t` = `4D` GIS).
  - *Orientation*: Polygon winding (CW/CCW) in 2D; **surface normal** direction in 3D (critical for rendering inside vs. outside and computing valid volume).
  - *Topology*: Spatial relationships preserved under continuous transformations — **Adjacency** (kề nhau / shared boundary), **Containment** (chứa trong), **Connectivity** (liên thông via nodes). Prevents gaps, overlaps, dangling nodes; 3D topology must manage shared faces between adjacent solids and geometric validity.
- **2.5D TIN (Triangulated Irregular Network)**: Only **one** `z` per `(x, y)` (Delaunay triangulation; dense on rough terrain, sparse on flat terrain). Cannot represent caves, overhangs, arches, or multi-story interiors.
- **Network Model**: Graph of `Nodes` + weighted `Edges` (distance, time, flow, capacity) + turn restrictions; supports shortest path, service area, allocation, max-flow. Can be 2D or layered/3D (underground pipes/cables).
- **Relational vs. Object-Oriented**:
  - *Relational*: Spatial + attribute tables linked by PK/FK with a `geometry` column (`PostGIS`, `SQL Server Spatial`, `Oracle Spatial`).
  - *Object-Oriented*: Encapsulates geometry + attributes + behavior/methods + inheritance + topology rules (e.g., Geodatabase).

---

## Chapter 2: Model Classification (`IE402_Chuong2.pptx`)

### 6 Classification Criteria
1. **Storage Structure**: Field-based (Raster / Voxel / 3D Array) vs. Object-based (Vector / B-Rep / CSG).
2. **Spatial Dimension**: `2D` `(x, y)` vs. `2.5D` (single `z` per `(x, y)`) vs. `3D` (multiple `z` at same `(x, y)`).
3. **Geometry Representation**: Geometry-based (coordinates only, redundant shared borders, hard to validate) vs. Topology-based (explicit adjacency/containment/connectivity, avoids redundancy, validates integrity).
4. **Data Continuity**: Discrete (buildings, parcels, pipes) vs. Continuous (elevation, temperature, flood depth).
5. **Semantics & Detail (LOD)**: Pure geometry vs. typed semantic objects/surfaces + multi-scale Level of Detail.
6. **Storage & Query Performance**: Storage size, query/update speed, scalability, implementation complexity.

### Major Model Classes & Hybrids
- **2D** -> **2.5D (TIN)** -> **3D B-Rep** -> **3D CSG** -> **3D Voxel / 3D Array / Octree** -> **Hybrid Models** (`Vector–Raster`, `TEN`, `Simplicial Complex`, `B-Rep + CSG`, `V3D`).
- Hybrids exist because no single model handles continuous terrain + discrete multi-story buildings + subsurface networks simultaneously, though hybrids increase schema complexity and cross-layer consistency requirements.

---

## Chapter 3: 2D Models & 3D B-Rep (`IE402_Chuong3.pptx`, `Chuong3_TT1.pptx`, `Chuong3_TT2.pptx`)

### 2D Models
- **3 Components of a Complete 2D Model**: Geometry + Topology + Attributes. Without topology = **Spaghetti model** (duplicates shared boundaries, allows gaps/overlaps).
- **Geometric Objects**: `Point/Node`, `Line/Arc` (`From-node`, `To-node`, `Left-polygon`, `Right-polygon`), `Area/Polygon` (supports holes & universe polygon), and **Composite** (`Multipoint`, `Multiline`, `Multipolygon`).
- **2D Topology Structures**: `Arc-Node`, `DIME` (Dual Independent Map Encoding), `Winged-Edge`, `DCEL` (Doubly Connected Edge List with `half-edge`: `next`, `twin`, `face`, `origin`).

### 3D B-Rep (Boundary Representation)
- Extends `Node -> Arc -> Polygon` to `Vertex/Node -> Edge -> Face -> Body/Solid`.
- **Classified by**: (1) Geometry-only (e.g., raw mesh/STL) vs. Topological B-Rep; (2) Informal vs. Formal (`3D FDS`).
- **4 Representative B-Rep Models**:
  1. **3D FDS (Formal Data Structure, Molenaar 1990)**: Strict cell-complex hierarchy (`0-cell` Node, `1-cell` Edge, `2-cell` Face, `3-cell` Body). Stores **bidirectional** `boundary-of` and `co-boundary` relations (Edge has `Start-node`, `End-node`, Face list; Face has directed Edge list, `Inner-body`, `Outer-body`). Simple polyhedral solids satisfy Euler's formula $V - E + F = 2$; application-neutral, rigorous, heavy.
  2. **SSM (Simple Solid Model)**: Simplified 4-level hierarchy (`Vertex`, `Edge`, `Face`, `Solid`). Drops full bidirectional relations (Edge only stores endpoints; Face stores `SolidID` only) and has no surface semantics. Lightest topological B-Rep, but harder to validate closure.
  3. **UDM (Urban Data Model)**: 5 levels (`Vertex`, `Edge`, `Face (typed)`, `Solid`, `Complex`). Keeps full bidirectional topology and adds **semantic `SurfaceType`** on each Face (`RoofSurface`, `WallSurface`, `GroundSurface`, `ClosureSurface`) plus `Complex` grouping multiple solids. Close to CityGML; enables direct semantic queries (e.g., total `RoofSurface` area) at high storage/authoring cost.
  4. **SUDM (Simplified UDM)**: City-scale performance compromise. Keeps simplified `SurfaceType` on Face (`Wall`/`Roof`/`Ground`), drops bidirectional Face lists on Edge and makes `Complex` optional.

---

## Chapter 4: CSG & 3D Array (`IE402_Chuong4.pptx`)

- **CSG (Constructive Solid Geometry)**:
  - Builds solids via a binary **CSG Tree**: leaves = transformed **primitives** (`Box`, `Cylinder`, `Sphere`, `Cone`, `Wedge`, `Torus`); internal nodes = regularized **Boolean operations** (`Union ∪`, `Intersection ∩`, `Difference −`).
  - Very compact, parametric, guaranteed closed/valid; poor for natural irregular terrain; requires expensive **Boundary Evaluation** (CSG -> B-Rep) for rendering or face-level analysis.
- **3D Array / Voxel**:
  - Regular 3D grid `Array[i][j][k]`; world `(x, y, z)` derived from grid origin + resolution × `(i, j, k)`. Adjacency is implicit from `i±1, j±1, k±1`.
  - Halving voxel size increases voxel count by $2^3 = 8\times$ (reducing by factor $k$ increases by $k^3$). Suffers from **aliasing** at low resolution and lacks object semantics.
  - **Octree**: Recursive 8-way spatial subdivision only for mixed/boundary regions; homogeneous empty/full regions terminate early -> compresses memory at the cost of tree traversal.

---

## Chapter 5: Hybrid Models & LOD (`IE402_Chuong5.pptx`)

- **V3D (Vector 3D Hybrid Model)**: Integrates 3 specialized sub-models inside **one unified spatial DB schema** sharing a common `(x, y, z)` CRS and cross-layer link/topology tables:
  1. **Terrain Layer**: `TIN` (2.5D continuous ground).
  2. **Building/Structure Layer**: `B-Rep / UDM` (discrete structures with semantics).
  3. **Infrastructure Network Layer**: `3D Network` (underground pipes/cables/roads as 3D nodes & edges with `z`).
  - Supports cross-layer queries (e.g., *"Which underground pipes intersect building foundations?"*).
- **Other Hybrid Models**:
  - **TEN (Tetrahedral Network)**: Fills 3D space with non-overlapping tetrahedra (4 vertices, 4 triangular faces) — captures both boundary and interior volume (geology, groundwater, flood volume).
  - **Simplicial Complex**: Mathematical unification of `0-simplex` (point), `1-simplex` (edge), `2-simplex` (triangle), `3-simplex` (tetrahedron) intersecting only at shared lower-dimensional simplices.
  - **Hybrid Vector–Raster**: Vector objects overlaid on continuous Raster backgrounds (DEM, imagery).
  - **Hybrid CSG–B-Rep**: Author parametrically in CSG, convert/store as B-Rep for GIS management & fast rendering.
- **LOD (Levels of Detail — CityGML)**:
  - **LOD0**: 2D footprint + terrain (DEM/TIN).
  - **LOD1**: Extruded simple block model (flat top, average height) — good for city-wide shadow/density analysis.
  - **LOD2**: Distinct roof shapes + semantic surfaces (`RoofSurface`, `WallSurface`, `GroundSurface`) — solar/energy/shadow.
  - **LOD3**: Architectural exterior details (windows, doors, balconies) — VR/heritage.
  - **LOD4**: Full interior model (rooms, stairs, corridors, furniture) + Indoor GIS topology — indoor navigation/FM.
- **Multi-resolution & LOD Switching**: Store multiple LODs for the same object (generalization/simplification from high to low LOD while maintaining positional consistency) and switch by camera distance.

---

## Chapter 6: Model Comparison & Temporal GIS (`IE402_Chuong6.pptx`)

### 8 Comparison Criteria
1. Spatial Dimension (`2D` / `2.5D` / `3D`)
2. Representation Method (Boundary / Formula / Volumetric Grid)
3. Topology (None / Basic / Simplified / Full bidirectional)
4. Semantics (None / Neutral / Domain-typed)
5. Storage Size
6. Query & Rendering Speed (Direct vs. needs pre-processing/evaluation)
7. Volumetric Analysis Capability
8. Temporal Dimension Support

### 3 Core Trade-offs & 4-Step Model Selection Process
- **Trade-offs**: Detail <-> Performance; Semantics <-> Generality; Compact Storage <-> Fast Rendering.
- **4-Step Selection**: (1) Identify entity types (continuous vs. discrete, interior needed?); (2) Identify required queries (visual, volumetric, semantic surface, network?); (3) Identify resource constraints; (4) Match against the 8 criteria matrix.

### Temporal / 4D GIS `(x, y, z, t)`
- **Two Time Axes**: **Valid time** (when event occurred in reality) vs. **Transaction time** (when recorded in DB).
- **3 Temporal Modeling Approaches**:
  1. **Snapshot**: Store full spatial state at each discrete timestep. Simple, great for dense continuous fields (e.g., hourly flood water depth), high redundancy for static elements.
  2. **Space-Time Composite**: Partition space into minimal temporally invariant units storing attribute history. Saves space, expensive re-partitioning on geometry edits.
  3. **Event-based**: Store initial state + timestamped change events (creation, demolition, split/merge) or `start_time`/`end_time`. Most compact & traceable; requires replay/filtering to reconstruct state at time `T`.
- **Important Note**: Standard B-Rep, CSG, and 3D Array do **not** inherently include time — temporal management must be explicitly added at the DB schema level.

---

## Chapter 7: GIS Architecture & Spatial DBMS (`IE402_Chuong7.pptx`)

- **3-Level Data Modeling**: Conceptual (ER/UML) -> Logical (tables, PK/FK, abstract geometry types) -> Physical (PostGIS/Oracle DDL, `GiST`/R-Tree indexes, partitioning). Never design bottom-up from tech without conceptual modeling.
- **4 Data Components in 3D GIS**: Geometry, Attributes, Topology (stored or dynamically computed), **Metadata** (SRID/CRS, accuracy, source, update date, LOD level).
- **System Architectures**:
  - Desktop -> Client–Server -> **3-Tier Architecture** (Presentation / Business-Application / Data) -> **WebGIS 3D & Cloud/Microservices**.
  - **Typical WebGIS 3D Flow**: Browser (`CesiumJS` / `Three.js` / `deck.gl`) requests view-frustum data -> Application Server (REST/WFS/WMS API, LOD selection) -> 3D Tile Server (`OGC 3D Tiles`) + Spatial DBMS (`PostGIS`). Core principle: *transmit only what is visible in the current camera view*.
- **Spatial DBMS Comparison**:
  - `PostgreSQL + PostGIS`: Open-source, full OGC, `PolyhedralSurfaceZ`/`TIN`, `SFCGAL` for 3D ops -> top open-source choice.
  - `Oracle Spatial`: Commercial, strong `SDO_GEOMETRY` 3D solids.
  - `SQL Server Spatial` & `MongoDB`: Limited 3D solid support (mostly 2D + `z` attribute / 2D GeoJSON).
- **Spatial GIS Standards & Mechanics**:
  - **OGC Geometry Types**: `Point/PointZ`, `LineString`, `Polygon`, `PolyhedralSurface`, `TIN`, `Solid`.
  - **Spatial Indexing**: `R-Tree` using MBR (2D) / MBB (3D); in PostGIS: `CREATE INDEX ... USING GIST (geom_col);`.
  - **4 Groups of `ST_*` Functions**:
    1. *Relationship*: `ST_Intersects`, `ST_3DIntersects`, `ST_Contains`, `ST_Within`, `ST_Touches`, `ST_DWithin`.
    2. *Measurement*: `ST_Distance`, `ST_Area`, `ST_Length`, `ST_Volume`.
    3. *Processing*: `ST_Buffer`, `ST_3DBuffer`, `ST_Intersection`, `ST_Union`, `ST_Difference`.
    4. *Accessor*: `ST_X`, `ST_Y`, `ST_Z`, `ST_NumGeometries`, `ST_GeometryType`.
  - **Key OGC 3D Standards**: `Simple Features` (WKT/WKB), `CityGML`, `3D Tiles`, `IndoorGML`, `WMS` / `WFS` / `W3DS`.

---

## Chapter 8: Spatial Analysis (`IE402_Chuong8.pptx`)

- **Query vs. Analysis vs. Modeling**:
  - *Query*: Filter/retrieve existing data (*"list buildings taller than 20m"*).
  - *Analysis*: Produce **new spatial data/knowledge** dependent on location & spatial relationships (*"which buildings fall inside the 10m power-line safety corridor or flood depth > 0.3m zone?"*).
  - *Modeling*: Chain multiple analyses to simulate/forecast (*"if scenario X occurs, how many structures suffer structural loss?"*).
- **4 Question Categories**: Location & Distribution; Spatial Relationships; Trends & Change; Optimization & Decision Support.
- **6 Method Categories**: Proximity (Buffer, nearest distance, Thiessen), Overlay (`Intersection`, `Union`, `Difference`, `Clip`), Network, Surface (slope, aspect, viewshed, interpolation), Spatial Statistics (density, hotspots), **3D Specialized Analysis** (volume, shadow, 3D collision, 3D viewshed).
- **6-Step Spatial Analysis Workflow** (iterative, not strictly linear):
  1. Define problem (translate business question to quantitative spatial criteria).
  2. Prepare data (60–80% of effort: unify CRS/SRID, fix gaps/overlaps, unify units, validate attributes — *"garbage in, garbage out"*).
  3. Select methods (map criteria to Buffer/Overlay/3D ops).
  4. Execute analysis (filter early, preserve intermediate outputs).
  5. Validate results (ground-truth sanity checks, **sensitivity analysis** on parameters).
  6. Present & support decisions (clear maps/3D visuals, legends, explicit assumptions & limitations).
- **Buffer Rules**: Supports fixed, attribute-driven, multi-ring, negative, and dissolved/undissolved buffers; extends to 3D spheres/cylinders/solids (`ST_3DBuffer`). **Must be computed in a projected planar CRS (meters), never geographic degrees.**
- **Overlay Rules**: Combines geometry + attributes across layers (`Intersection`, `Union`, `Difference`, `Clip`). Requires **identical CRS and spatial extent**; Vector overlay gives exact boundaries (watch out for sliver polygons), Raster/Voxel overlay gives fast weighted multi-criteria cell algebra.
