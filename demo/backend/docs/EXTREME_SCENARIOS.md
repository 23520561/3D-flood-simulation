# Phương pháp ngoại suy kịch bản cực đoan (`T=250y`, `T=500y`, `T=1000y`)

> **Tuyên bố miễn trừ (Disclaimer):** Các kịch bản `T=250y`, `T=500y`, `T=1000y` là **kịch bản ngoại suy minh họa trực quan theo địa hình** dựa trên nền mô phỏng SWMM `BELLINGE_STORM_100YR`. Đây **không phải** kết quả chạy mô hình thủy lực 1D–2D SWMM hay phân tích tần suất thống kê cực trị (Gumbel/GEV), và **không được sử dụng** cho mục đích thiết kế công trình, quy hoạch phòng chống thiên tai hoặc cảnh báo vận hành.
>
> **Giả định không bảo toàn thể tích (Non-Volume-Conserving):** Thuật toán priority-flood có chặn cục bộ mở rộng vùng ngập miễn là ô lân cận có cao độ thấp hơn mực nước suy hao tại ô nguồn và nằm trong số bước lan tối đa (`max_hops`). Thuật toán **không giải phương trình cân bằng thể tích nước (SWE)** mà khống chế hiệu ứng "bồn tắm" trên toàn lưu vực bằng suy hao theo bước (`drop_per_hop`) và trần độ sâu cục bộ.

---

## 1. Dữ liệu đầu vào (PostGIS · Read-only)

- **Kịch bản nền:** `BELLINGE_STORM_100YR` trong `sim_cell_series`, `sim_structure_loss`, `sim_conduit_series`, `sim_node_series` (60 bước thời gian, `dt = 60s`).
- **Địa hình:** Toàn bộ `81.400` ô `elevation_cell` (lưới `20 × 20 m`, cao độ `z_ground`, `EPSG:25832`).
- **Công trình:** `urban_structure` (`structure_id`, `cell_id`, footprint 2D `geom_lod0` với GIST index `idx_urban_structure_geom_lod0`, `usage_category`, `base_elevation`).

---

## 2. Công thức nội suy & lan truyền Priority-Flood có chặn cục bộ

Với mỗi kịch bản cực đoan, hệ số tham số được cấu hình trong [`extreme_scenarios.py`](../../app/services/extreme_scenarios.py):

| Kịch bản | `depth_scale` | `wse_boost` (m) | `max_hops` (×20 m) | `drop_per_hop` (m/ô) | `pipe_scale` | `node_scale` |
|---|---:|---:|---:|---:|---:|---:|
| `BELLINGE_STORM_250YR` | `1.65` | `+0.40` | `2` (40 m) | `0.14` | `1.28` | `1.35` |
| `BELLINGE_STORM_500YR` | `2.25` | `+0.80` | `2` (40 m) | `0.10` | `1.55` | `1.70` |
| `BELLINGE_STORM_1000YR` | `3.00` | `+1.30` | `3` (60 m) | `0.08` | `1.90` | `2.15` |

### a) Ô lõi (`BELLINGE_STORM_100YR`)
Gọi $h(t) = \frac{\max_c d_{100}(c, t)}{\max_{c,t} d_{100}(c, t)} \in [0, 1]$ là đường quá trình lũ chuẩn hóa tại bước $t$. Với ô có $d_{100}(c, t) > 0.005\text{ m}$:

$$d_{\text{seed}}(c, t) = \min\big(4.8,\ d_{100}(c, t)\cdot \text{depth\_scale} + \text{wse\_boost}\cdot h(t)\big)$$

$$\text{WSE}_{\text{seed}}(c, t) = z_{\text{ground}}(c) + d_{\text{seed}}(c, t)$$

### b) Lan truyền Max-Heap Priority-Flood có chặn cục bộ (`_run_priority_flood`)
1. Đẩy toàn bộ các ô lõi ướt vào max-heap sắp theo $\text{WSE}$ giảm dần (`hops = 0`) — đảm bảo nước luôn xét mực nước cao nhất lan ra trước, không tạo "lỗ khô bàn cờ" giữa vùng ngập.
2. Khi mở rộng từ một ô sang 4 ô kề `(±1, 0), (0, ±1)` ở bước `nhops = hops + 1 <= max_hops`:
   - Mực nước suy hao: $\text{WSE}' = \text{WSE} - \text{drop\_per\_hop}$.
   - Hệ số suy giảm độ sâu cục bộ theo bước: $\text{atten} = \max\big(0.15,\ 1 - \frac{\text{nhops}}{\text{max\_hops} + 1.5}\big)$.
   - Trần độ sâu cục bộ gắn với ô nguồn: $d_{\text{cap}} = \min(4.2,\ d_{\text{seed}} \cdot \text{atten} + 0.10)$.
   - Độ sâu mới: $d_{\text{ext}}(n) = \min(\text{WSE}' - z_{\text{ground}}(n),\ d_{\text{cap}})$ nếu $\text{WSE}' - z_{\text{ground}}(n) > 0.005\text{ m}$.
3. **`peak_step` động:** Sau khi chạy priority-flood trên các bước ứng viên đỉnh thủy văn, hệ thống chọn lại `peak_step` cho từng kịch bản cực đại để nút `⚡ Đỉnh lũ` và mở kịch bản mặc định nhảy đúng thời điểm ngập lớn nhất.

### c) Đánh giá ngập công trình đa ô (`geom_lod0`, ngưỡng phủ $\ge 15\%$, kẹp sai số sườn dốc)
- Đánh giá mọi ô giao cắt có tỷ lệ phủ $\text{Area}(c \cap \text{geom\_lod0}) / \text{Area}(\text{geom\_lod0}) \ge 15\%$ hoặc là ô gán `cell_id` chính của công trình (áp dụng đồng bộ cho cả kịch bản chuẩn `postgis_repo` lẫn ngoại suy `extreme_scenarios`).
- Với mỗi ô ướt giao cắt, độ sâu ngập nền được kẹp để tránh phóng đại khi nhà nằm trên ô dốc lớn (`z_ground` khác biệt mạnh với `base_elevation`):

$$d_{\text{sub}}(c) = \min\big(4.0,\ \max(0,\ \text{WSE}(c, t) - z_{\text{base}}),\ d_{\text{cell}}(c, t) + 0.30\big)$$

- Đường cong thiệt hại `compute_damage_index(d_sub)`:
  - $0 < d_{\text{sub}} \le 0.30\text{ m}$: $\text{DI} \in (0.05, 0.20]$ (Mức Vàng — ngập nhẹ)
  - $0.30 < d_{\text{sub}} \le 1.00\text{ m}$: $\text{DI} \in (0.20, 0.55]$ (Mức Cam/Đỏ — hư hại trung bình đến cao)
  - $d_{\text{sub}} > 1.00\text{ m}$: $\text{DI} \in (0.55, 0.95]$ (Mức Đỏ — hư hại nặng)

### d) Phân loại 3 trạng thái cống thoát nước (`classify_conduit_state`)
Áp dụng thống nhất cho cả kịch bản SWMM chuẩn và ngoại suy:
1. **`FLOW_SURCHARGED`** (Quá tải lưu lượng, đỏ): `capacity_ratio >= 1.0`.
2. **`FULL_BACKWATER`** (Đầy kín / dềnh áp, đỏ thẫm): `capacity_ratio < 1.0` nhưng `depth / diameter >= 0.95` (nguy cơ tràn hố ga dù lưu lượng $Q$ bị nghẽn thấp).
3. **`NEAR_FULL`** (Sắp đầy, cam): `0.75 <= max(capacity_ratio, depth / diameter) < ngưỡng trên`, còn lại là **`NORMAL`** (xanh lá).

---

## 3. Chiến lược Cache

- `_baseline_cache`: Tải và lưu một lần duy nhất lưới `81.400` ô `elevation_cell`, chuỗi `T=100y`, các ô lan truyền tối đa, `scenario_peak_steps` và bảng ánh xạ công trình đa ô `geom_lod0`.
- `_water_cache`, `_damage_cache`, `_pipe_cache`, `_node_cache`: Lưu kết quả theo `(scenario_id, step)` (tối đa 240 mục/cache) để kéo timeline và chuyển kịch bản mượt ở mức mili-giây.
