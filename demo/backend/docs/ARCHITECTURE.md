# FloodLab 3D — Kiến trúc hệ thống

```mermaid
flowchart TB
  subgraph Client["Layer 1: CesiumJS WebGIS (frontend/)"]
    UI["UI & Timeline Controller (abort + non-overlapping loop)"]
    TILES["Cesium3DTileset (Adaptive Quadtree LOD0/LOD1/LOD2)"]
    PRIM["Batched Primitives: Solid Terrain / Slope / Flood Water"]
    DRAIN["Drainage Entities (Nodes & Conduits)"]
    UI --> TILES
    UI --> PRIM
    UI --> DRAIN
  end

  subgraph Server["Layer 2: FastAPI + 3D Tiles (backend/)"]
    API["REST API (/api & /api/v1)"]
    STATIC["Static /tiles/*.b3dm + tileset.json (Cache-Control 1h)"]
    SVC["SceneService (60s TTL cache) & SimulationService"]
    REPO["postgis_repo (read-only) / demo_repo (fallback)"]
    API --> SVC --> REPO
  end

  subgraph DB["Layer 3: PostgreSQL / PostGIS (EPSG:25832)"]
    PG[("elevation_cell, urban_structure, drainage_*, sim_*_series")]
  end

  Client <-->|"HTTP JSON / b3dm"| Server
  REPO <-->|"Parameterized SQL + SET TRANSACTION READ ONLY + SET LOCAL statement_timeout"| PG
```

## Nguyên tắc thiết kế chính

1. **Hệ tọa độ & Georeferencing:** Toàn bộ hình học gốc dùng UTM Zone 32N (**EPSG:25832**, gốc SW Bellinge `579400, 6131700` → WGS84 `55.325259, 10.251414`). `tiler.py` đóng gói `.b3dm` theo hệ Z-Up cục bộ kèm ma trận chuyển `ENU -> WGS84 ECEF` trong `tileset.json`.
2. **Adaptive Quadtree 3D Tiles:** `tiler.py` tự động chia nhỏ các quadrant có hơn 350 công trình (tối đa độ sâu 4) thành cặp `LOD1`/`LOD2` để tránh tải tile quá nặng (~12 MB) khi camera phóng gần.
3. **Batching phía Client:** Địa hình (`terrain.js`), độ dốc (`slope.js`) và mặt nước (`water.js`) đều gom các ô thành `Cesium.Primitive` phân dải màu thay vì tạo hàng nghìn `Entity` riêng lẻ.
4. **An toàn kết nối & Transaction Read-Only:** Mọi kết nối từ `ConnectionPool` đều thực thi `SET TRANSACTION READ ONLY` và `SET LOCAL statement_timeout` (có hiệu lực ngay cả qua Supabase Supavisor Pooler). `read_scene()` tái sử dụng cùng 1 cursor để tránh lồng kết nối gây cạn pool.
5. **Tối ưu truy vấn nặng:** `read_building_3d_metrics()` ưu tiên đọc `mv_building_3d_metrics` (nếu DBA đã tạo từ `docs/migrations/001_mv_building_3d_metrics.sql`) hoặc giới hạn bằng `WITH target AS MATERIALIZED (... LIMIT/OFFSET)` trước khi join `v_building_3d_metrics`.
6. **Kịch bản cực đoan ngoại suy (`T=250y–1000y`):** Xem chi tiết công thức, giả định và giới hạn miễn trừ tại [`EXTREME_SCENARIOS.md`](./EXTREME_SCENARIOS.md).
