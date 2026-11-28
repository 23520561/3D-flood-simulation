# FloodLab 3D — Backend API & OGC 3D Tiles Server

FastAPI backend cung cấp REST API thủy lực / không gian (`EPSG:25832`) và phục vụ tĩnh **OGC 3D Tiles** (`tileset.json` + `.b3dm`).

## Cấu trúc thư mục

```text
backend/
├── app/
│   ├── api/
│   │   ├── deps.py                 # Query parsing (bbox) & DI
│   │   └── v1/
│   │       ├── health.py           # GET /api/v1/health
│   │       ├── scene.py            # GET /api/v1/scene, /scene/buildings/metrics
│   │       ├── scenarios.py        # GET /api/v1/scenarios, /state, /pipes, /damage, /nodes, /basins, /analysis/*
│   │       └── tiles.py            # GET /api/v1/tiles/status, POST /api/v1/tiles/generate
│   ├── cli/generate_tiles.py       # CLI sinh OGC 3D Tiles
│   ├── core/
│   │   ├── config.py               # Settings, CORS spec guard, env vars
│   │   └── database.py             # psycopg3 ConnectionPool + READ ONLY + SET LOCAL statement_timeout
│   ├── repositories/
│   │   ├── demo_repo.py            # Synthetic 200x200m fallback scene
│   │   └── postgis_repo.py         # Read-only PostGIS queries (terrain_tin, sim_*_series, SQL bbox pushdown)
│   ├── schemas/                    # Pydantic v2 models
│   ├── services/                   # SceneService (600s TTL cache), SimulationService, TileService, extreme_scenarios fallback
│   ├── main.py                     # FastAPI app, GZip, CORS, Cache-Control /tiles, mount StaticFiles
│   └── tiler.py                    # Adaptive Quadtree glTF 2.0 / b3dm generator (WGS84 ellipsoidal Z-Up -> ECEF)
├── docs/
│   ├── ARCHITECTURE.md
│   └── migrations/001_mv_building_3d_metrics.sql
├── tests/test_api.py
├── Dockerfile
├── requirements.txt
└── setup_db.py
```

| `GET /api/v1/scene` | Fetch 3D scene (`terrain_tin` + `terrain_grid` fallback, buildings, flooded cells, drainage network, `tileset_url` with `?v=<mtime>`) |
| `GET /api/v1/scene/buildings/metrics` | Thống kê hình học SFCGAL có phân trang (`limit=50` mặc định, tối đa `500`, `offset=0`). Chỉ phục vụ phân tích (không dùng cho picking/highlight trên frontend); khuyến nghị tạo `mv_building_3d_metrics` khi truy vấn DB thật |
| `GET /api/v1/tiles/status` | Kiểm tra trạng thái OGC 3D Tiles |
| `POST /api/v1/tiles/generate` | Sinh lại OGC 3D Tiles ở background |

## Biến môi trường (`.env`)

| Biến | Mặc định | Mô tả |
|---|---|---|
| `DATABASE_URL` | `""` | Chuỗi kết nối PostgreSQL / Supabase Session Pooler (để trống = Demo mode) |
| `DB_CONNECT_TIMEOUT` | `4` | Timeout kết nối (giây) |
| `DB_STATEMENT_TIMEOUT_MS` | `5000` | Timeout truy vấn (`SET LOCAL statement_timeout`, mili-giây) |
| `CORS_ORIGINS` | `*` | Danh sách origin phân tách bằng dấu phẩy; `allow_credentials` tự tắt khi chứa `*` |

## Chạy server & sinh 3D Tiles

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m app.cli.generate_tiles
```

## Kiểm thử

```powershell
# Unit tests (offline)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Integration tests (DB thật)
$env:RUN_INTEGRATION_TESTS = "1"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
