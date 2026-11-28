# FloodLab 3D — IE402 Urban Flood Digital Twin (Bellinge, Odense)

Monorepo đồ án **IE402 — Hệ thống thông tin địa lý 3 chiều**, mô phỏng ngập lụt đô thị 3D/4D đa kịch bản tại khu vực **Bellinge, Odense, Đan Mạch** (`EPSG:25832` / cao độ `DVR90`) với **CesiumJS**, **OGC 3D Tiles (CityGML LOD0/LOD1/LOD2)**, **FastAPI**, **PostgreSQL/PostGIS/SFCGAL**, và **PySWMM**.

---

## 1. Cấu trúc thư mục

```text
.
├── demo/                         # Ứng dụng WebGIS 3D (Layer 1 Frontend + Layer 2 FastAPI & 3D Tiles)
│   ├── backend/                  # FastAPI REST API, PostGIS/Demo repo, OGC 3D Tiles (tiles/buildings/)
│   ├── frontend/                 # CesiumJS 3D viewer, Batched Primitives, 2.5D TIN, Drainage & UI
│   └── README.md                 # Tài liệu chi tiết riêng cho app WebGIS
├── process_script/               # Pipeline xử lý GIS, sinh 2.5D TIN & chạy thủy lực 1D–2D PySWMM
├── references_and_requirements/  # Đề cương môn học (IE402.pdf) & slide bài giảng (Chương 1–8)
├── database/                     # [Gitignored - Tải riêng] Schema SQL, dumps 8 kịch bản & spatial views (~86 MB)
├── source_data/                  # [Gitignored - Tải riêng] Dữ liệu thô LiDAR DSM/DTM, OSM & SWMM (~9.6 GB)
└── processed_data/               # [Gitignored] Dữ liệu trung gian (.gpkg, .vrt) sinh bởi process_script/
```

---

## 2. Tải dữ liệu ngoài Git (`database/` & `source_data/`)

Hai thư mục dung lượng lớn được loại khỏi Git (`.gitignore`) và lưu trữ riêng trên TeraBox. Tải về và đặt trực tiếp tại **thư mục gốc của repo**:

| Thư mục | Dung lượng | Mục đích | Link tải |
| :--- | :---: | :--- | :--- |
| **`database/`** | ~86 MB | Schema PostGIS/SFCGAL, dữ liệu tĩnh (`urban_structure`, `terrain_tin`), kết quả PySWMM 8 kịch bản (`T=2y..T=1000y`), script liên kết V3D và 7 spatial views | [Tải `database` (TeraBox)](https://1024terabox.com/s/1TVNYb7YoXX37B59qz70dQA) |
| **`source_data/`** | ~9.6 GB | Dữ liệu thô LiDAR DSM/DTM, lưới mưa & mô hình SWMM gốc, bản đồ OSM *(chỉ cần tải nếu muốn chạy lại `process_script/`)* | [Tải `source_data` (TeraBox)](https://1024terabox.com/s/1aEbDXPtiU_-KBzLTQ-iC_Q) |

> **Lưu ý cho thành viên nhóm:**
> - Nếu chỉ phát triển **Frontend / Backend** và dùng **CSDL dùng chung** (hoặc chế độ Demo offline), bạn **không cần** tải `source_data/` (9.6 GB) — chỉ cần xin file `demo/backend/.env` riêng từ nhóm (không commit `.env` lên Git).
> - Nếu tự dựng **PostgreSQL/PostGIS cục bộ**, chỉ cần tải **`database/`**.

---

## 3. Hướng dẫn chạy nhanh ứng dụng (`demo/`)

Chi tiết đầy đủ xem thêm tại [demo/README.md](./demo/README.md).

### Bước 1: Chạy Backend API + OGC 3D Tiles

**macOS / Linux:**
```bash
cd demo/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Điền DATABASE_URL (hoặc để trống để chạy Demo Mode)
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**Windows (PowerShell):**
```powershell
cd demo\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # Điền DATABASE_URL (hoặc để trống để chạy Demo Mode)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Swagger UI: **http://127.0.0.1:8000/api/docs**

### Bước 2: Chạy Frontend Static Server

Mở một terminal khác tại thư mục gốc:
```bash
cd demo/frontend
python3 -m http.server 5500   # Trên Windows dùng: python -m http.server 5500
```
Truy cập **http://127.0.0.1:5500**.

---

## 4. Nạp cơ sở dữ liệu PostGIS / SFCGAL (tùy chọn)

Sau khi tải thư mục `database/` về gốc repo, chạy lần lượt các file SQL theo **đúng thứ tự** sau (chi tiết trong `database/README.md`):

```bash
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/schema.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/insert_static_data.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/insert_terrain_tin.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/insert_simulation_results.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/populate_v3d_links.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/spatial_views.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/check_temporal_array_length.sql
```

*(Tùy chọn tăng tốc endpoint `/api/v1/scene/buildings/metrics`)*: chạy thêm [demo/backend/docs/migrations/001_mv_building_3d_metrics.sql](./demo/backend/docs/migrations/001_mv_building_3d_metrics.sql).

---

## 5. Kiểm thử tự động (Tests)

**Backend unit tests (chạy offline với Demo mode):**
```bash
cd demo/backend
python3 -m unittest discover -s tests -v   # Windows: .\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

**Backend integration tests (với PostGIS thật):**
```bash
# macOS / Linux
RUN_INTEGRATION_TESTS=1 python3 -m unittest discover -s tests -v

# Windows PowerShell
$env:RUN_INTEGRATION_TESTS = "1"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

**Frontend JS unit tests (Node.js 20+):**
```bash
node --test demo/frontend/tests/frontend.test.mjs
```

---

## 6. Quy ước làm việc nhóm (Git & Bảo mật)

- **Tuyệt đối không commit** `demo/backend/.env`, `source_data/`, `database/` hay `.DS_Store`.
- Luôn tạo nhánh mới cho từng phần việc (`feat/...`, `fix/...`, `docs/...`) và mở Pull Request vào nhánh chính thay vì push trực tiếp.
- Nếu chạy lại pipeline xử lý dữ liệu trong `process_script/`, cài môi trường riêng từ `process_script/requirements.txt` (hoặc dùng `process_script/Dockerfile`) và đảm bảo đã tải `source_data/`.
