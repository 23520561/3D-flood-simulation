# FloodLab 3D — Urban Flood Digital Twin

WebGIS 3D mô phỏng ngập lụt đô thị tại khu vực **Bellinge, Odense (EPSG:25832)** với **CesiumJS**, chuẩn **OGC 3D Tiles (CityGML LOD0/LOD1/LOD2)**, **FastAPI**, và **PostgreSQL/PostGIS (read-only)**.

> **Lưu ý:** Khi chưa cấu hình `DATABASE_URL`, ứng dụng tự động phục vụ dữ liệu giả lập (`200 × 200 m`) chỉ phục vụ trình diễn giao diện.

---

## 1. Kiến trúc tổng quan

- **Frontend (`frontend/`)**: English UI with HTML/CSS + ES6 modules (`CesiumJS 1.115.0` from CDN):
  - **OGC 3D Tiles (`tileset.js`)**: Streams CityGML multi-LOD buildings (**LOD0** footprint → **Adaptive Quadtree LOD1** flat-roof blocks → **Adaptive Quadtree LOD2** sloped-roof `PolyhedralSurfaceZ`) with WGS84 ellipsoidal curvature alignment (`tiler.py` + `utils.js`) and `AUTO / LOD0 / LOD1 / LOD2` switching.
  - **2.5D Adaptive TIN, Slope, Contours & Batched Water (`terrain.js`, `slope.js`, `water.js`)**: Renders `terrain_tin` (`TINZ` with 5 m/10 m contours, hypsometric shading, and `terrain_grid` fallback), true TIN triangle slope (`buildTinSlopeBuckets()`), batched `Cesium.Primitive` flood water, and synchronized `1×–5×` vertical exaggeration.
  - **3D Subsurface Drainage (`drainage.js`)**: Renders `drainage_node` and `drainage_conduit` with 4 pipe states (`NORMAL`, `NEAR_FULL`, `FULL_BACKWATER`, `FLOW_SURCHARGED`) and DEM ground clamping.
- **Backend (`backend/`)**: FastAPI (`api/v1` + alias `/api`):
  - Connects to PostGIS in **read-only** mode (`SET TRANSACTION READ ONLY` + `SET LOCAL statement_timeout = 5000ms`), with SQL GiST `bbox` pushdown and real PySWMM `T=2y..T=1000y` support (falling back to `extreme_scenarios.py` only if `250y/500y/1000y` are missing from DB).
  - Serves `backend/tiles` at `/tiles` with `Cache-Control: public, max-age=3600`.
  - In-memory TTL cache of **600 seconds** for `/api/scene` and `/api/v1/scenarios`.

---

## 2. Chạy cục bộ (Development)

**Yêu cầu:** Python **3.10+**, Node.js **20+** (nếu chạy test JS), trình duyệt hiện đại.

### Bước 1: Chạy Backend API + 3D Tiles server

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# (Tùy chọn) Chạy `.\.venv\Scripts\python.exe setup_db.py` để nhập DATABASE_URL
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Tài liệu Swagger UI: **http://127.0.0.1:8000/api/docs**

### Bước 2: Chạy Frontend Static Server

Do backend chỉ phục vụ API (`/api/*`) và 3D Tiles (`/tiles/*`), chạy static server cho thư mục `frontend/`:

```powershell
cd frontend
python -m http.server 5500
```

Sau đó mở **http://127.0.0.1:5500**.

> `frontend/modules/config.js` tự động trỏ `API_BASE_URL` sang `http://localhost:8000` khi chạy trên các port dev (`5500`, `3000`, `5173`, `8080`) và dùng đường dẫn tương đối (`''`) khi đứng sau reverse proxy ở production. Có thể ghi đè qua `window.__FLOODLAB_API_BASE__`.

---

## 3. Kiến trúc triển khai Production (Nginx + Uvicorn / Docker)

Trong môi trường triển khai thực tế, dùng **Nginx** để phục vụ tĩnh `frontend/` và reverse-proxy `/api` + `/tiles` sang container/service `uvicorn`:

```nginx
server {
    listen 80;
    root /var/www/floodlab/frontend;
    index index.html;

    location / {
        try_files $uri $uri/ /index.html;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:8000/api/;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location /tiles/ {
        proxy_pass http://127.0.0.1:8000/tiles/;
        expires 1h;
        add_header Cache-Control "public, max-age=3600";
    }
}
```

### Chạy Backend bằng Docker

```bash
cd backend
docker build -t floodlab-backend .
docker run -d -p 8000:8000 --env-file .env --name floodlab-api floodlab-backend
```

*(Lưu ý: `.env` không được đóng gói vào Docker image, phải truyền qua `--env-file` lúc chạy).*

---

## 4. Tạo lại OGC 3D Tiles (Adaptive Quadtree)

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli.generate_tiles
```

Script `app/tiler.py` đọc `urban_structure` từ PostGIS (hoặc dữ liệu demo nếu chưa có DB), xuất `lod0_root.b3dm` và tự động chia cây **Adaptive Quadtree** (`max_items=350`, `max_depth=4`) cho cặp `LOD1`/`LOD2` vào `backend/tiles/buildings/`.

---

## 5. Tối ưu truy vấn SFCGAL (tùy chọn trên DB)

View `v_building_3d_metrics` tính `ST_3DArea`/`ST_Volume(ST_MakeSolid(...))` trực tiếp tại runtime (~300 ms/công trình). Endpoint `GET /api/v1/scene/buildings/metrics` đã hỗ trợ phân trang (`limit`, `offset`) và `bbox`. Nếu muốn truy vấn toàn bộ nhanh tức thì, DBA có thể áp dụng file migration chỉ đọc-tạo view vật chất hóa:

- [backend/docs/migrations/001_mv_building_3d_metrics.sql](backend/docs/migrations/001_mv_building_3d_metrics.sql)

---

## 6. Kiểm thử (Tests)

```powershell
# Backend unit tests (chạy offline với demo store, < 1s)
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Backend live PostGIS integration tests (cần .env hợp lệ)
$env:RUN_INTEGRATION_TESTS = "1"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Frontend JS unit tests (Node.js 20+)
node --test frontend/tests/frontend.test.mjs
```

---

## 7. Bảo mật

- Không bao giờ commit file `.env` hoặc đưa mật khẩu thật vào `.env.example` / Docker image.
- Nếu từng để lộ `DATABASE_URL` trong lịch sử Git, cần **rotate mật khẩu DB trước**, sau đó dọn lịch sử bằng `git filter-repo` và `git push --force-with-lease`.
- Khuyến nghị tạo role PostgreSQL chỉ có quyền `SELECT` cho biến `DATABASE_URL` ở production.
