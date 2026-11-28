# IE402 Đồ án Requirements & Grading Criteria

Extracted from `references_and_requirements/IE402.pdf` and `references_and_requirements/IE402_Chuong1.pptx` (Slides 8–12).

---

## 1. Course Learning Outcomes (Chuẩn đầu ra môn học — CĐRMH)

Every Đồ án (assessment component **A4** in `IE402.pdf`, mapped to all 6 CLOs) must demonstrate:

| CLO | Description | What to verify in the project |
|---|---|---|
| **G1.1** | Understand basic concepts of GIS, models, data models, and 2D/3D GIS data models | Clear distinction between spatial vs. attribute data, 2D vs. 2.5D vs. 3D, vector vs. raster, dimension, orientation, and topology. |
| **G1.2** | Understand criteria to classify 3D GIS systems | Explicit classification of the chosen data model(s) using the 6 classification criteria (Ch. 2). |
| **G2.1** | Apply classification criteria to 3D GIS systems | Justified selection among 2D, 2.5D (TIN), B-Rep (`SSM`/`UDM`/`SUDM`/`3D FDS`), CSG, 3D Array/Voxel/Octree, or Hybrid (`V3D`, `TEN`, etc.). |
| **G2.2** | Understand and analyze how a 3D GIS system operates | Sound 3-tier / WebGIS 3D architecture, spatial DBMS usage, spatial indexing, and data flow between storage, processing, and 3D rendering. |
| **G2.3** | Apply knowledge to model 3D GIS data | Concrete 3-level data modeling (Conceptual ER/UML -> Logical schema -> Physical Spatial DBMS tables/types) for the project domain. |
| **G3.1** | Apply models to build and design a concrete application | Working end-to-end 3D GIS application implementing querying, spatial analysis, and visualization for a real-world problem. |

---

## 2. Required Đồ án Deliverables & Functional Scope

From `IE402_Chuong1.pptx` (Slides 11–12), note the distinction between **Seminar** (research & solution design) and **Đồ án cuối kỳ** (full implementation):

### Required Submission Artifacts (Slide 11)
1. **Source code** (working implementation)
2. **File báo cáo** (written report)
3. **File thuyết trình** (presentation slides)
4. **Video demo** (demonstration recording)

### Required System Components for Đồ án cuối kỳ (Slide 12)
> *"Còn đồ án cuối kỳ mới yêu cầu nhóm xây dựng hoàn chỉnh: CSDL + mô hình 3D + chức năng truy vấn + phân tích không gian + giao diện + demo + báo cáo."*

1. **CSDL (Database)**: Spatial + attribute database implemented in a Spatial DBMS (e.g., PostgreSQL/PostGIS, Oracle Spatial), with geometry, attributes, topology (explicit or dynamically queried), and metadata (SRID, LOD, source).
2. **Mô hình 3D (3D Model)**: Proper 3D modeling of real-world entities (and terrain/subsurface/time if applicable), grounded in course models (`TIN`, `B-Rep`, `CSG`, `3D Array/Voxel`, `V3D`, `LOD`).
3. **Chức năng truy vấn (Querying)**: Spatial, attribute, and cross-layer queries using OGC `ST_*` functions and spatial indexes (`R-Tree` / `GiST`).
4. **Phân tích không gian (Spatial Analysis)**: Functions that derive **new spatial knowledge** (not just basic filtering/rendering), such as Buffer, Overlay (`Intersection`, `Union`, `Difference`, `Clip`), Network analysis, Surface/Terrain analysis, or 3D volumetric/visibility/shadow/flood/collision analysis.
5. **Giao diện (User Interface)**: Interactive 3D visualization (e.g., WebGIS 3D with CesiumJS/Three.js/deck.gl or Desktop GIS) enabling navigation, layer control, inspection, querying, and analysis display.
6. **Demo & Báo cáo (Demo & Report/Slides)**: Problem statement (why 2D GIS is insufficient), survey/comparison of candidate models, data model & architecture design, implementation results, and critical evaluation (pros, limitations, deployment feasibility).

*(Note on assessment weights: `IE402.pdf` p. 6 lists A2 Midterm 20%, A3 Labs 30%, A4 Đồ án 50%; `IE402_Chuong1.pptx` Slide 11 lists A1 Attendance 10%, A2 Đồ án 20%, A3 Labs 20%, A4 Final Exam 50%. Check course announcements for current semester weights, while designing to meet the full A4 Rubric below.)*

---

## 3. Rubric A4 — Đồ án cuối kỳ (`IE402.pdf`, p. 7)

| Criterion | Giỏi (9–10đ) | Khá (7–8đ) | TB (6–7đ) | Yếu (4–5đ) | Kém (<3đ) |
|---|---|---|---|---|---|
| **Nội dung** | Nội dung đầy đủ, chính xác. **Có so sánh, đối chiếu. Lập luận và số liệu rõ ràng.** | Nội dung đầy đủ, chính xác. Có so sánh, đối chiếu. | Nội dung đúng và đầy đủ khoảng 50%. | Nội dung đúng và đầy đủ khoảng 20%. | Nội dung sơ sài. |
| **Trình bày (slide và báo cáo giấy)** | **Bố cục rõ ràng, mạch lạc. Minh hoạ đầy đủ và trực quan.** | Bố cục rõ ràng, mạch lạc. | Bố cục đáp ứng 50% tiêu chí rõ ràng và mạch lạc. | Bố cục sơ sài. | Sai định dạng và bố cục của báo cáo. |

### Key Takeaways for "Giỏi (9–10đ)" Alignment
- **Do not just build code**: You must explicitly **compare and contrast** candidate 3D models and DBMS/architecture options using the course's criteria (Ch. 2 & Ch. 6), backed by **clear arguments and concrete figures/measurements** (row counts, storage/performance, accuracy, LOD trade-offs, analysis metrics).
- **Visualizations matter**: Include ER/UML diagrams, 3-tier/WebGIS architecture diagrams, topology/model schemas, and clear 3D visual outputs with legends, assumptions, and limitations.
