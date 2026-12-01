# Báo cáo cập nhật bộ kịch bản v2, đếm hàng chờ và mốc hệ mờ

## 1. Bước A: Nâng mức "Sát ngưỡng" lên 100% ngưỡng và khóa kịch bản

- **Lý do thay đổi**: Mức 90% quá dễ với đèn cố định, nâng lên 100% trước khi chạy bất kỳ bộ điều khiển nào (ở 90% trước đó, tỷ lệ `Sát ngưỡng / Thưa` chỉ đạt `1,281×` ở `50/50` và `1,254×` ở `70/30`, chưa đạt mốc `1,30×`).
- **Ngưỡng riêng từng kiểu chia** (mức gốc `2.000 xe/giờ`, ngưỡng = nội suy `1,75 × trễ mức 30%`): `50/50` = **`4.304,3 xe/h`** (`215,22%`), `70/30` = **`3.163,8 xe/h`** (`158,19%`), `85/15` = **`2.584,3 xe/h`** (`129,22%`).

### So sánh độ trễ đèn cố định (30/3/2 s) giữa Thưa (40%) và Sát ngưỡng (100%)

| Kiểu chia | Thưa 40% (`1..10`) | Sát ngưỡng 100% (`1..10`) | Tỷ lệ (`1..10`) | Đối chiếu trên `101..110` | Kết quả (`≥ 1,30`) |
|---|---:|---:|---:|---|---|
| Cân bằng `50/50` | 22,78 ± 0,43 s | 34,70 ± 1,53 s | **1,524×** | `K03 / K01`: 37,22 / 22,94 = **1,622×** | **ĐẠT** |
| Lệch vừa `70/30` | 22,55 ± 0,67 s | 34,73 ± 4,26 s | **1,540×** | `K06 / K04`: 39,67 / 22,38 = **1,773×** | **ĐẠT** |
| Lệch mạnh `85/15` | 22,28 ± 0,64 s | 35,45 ± 3,34 s | **1,591×** | `K07` (Sát ngưỡng): 36,97 ± 6,15 s | **ĐẠT** |

### Kết quả kiểm tra 13 kịch bản đã đổi tên (Kiểm tra 1 trên `101..105`, đèn cố định `seed 101` & `101..110`)

| Mã & Tên file mới | Vai trò | Mục tiêu xe | TB 5 seed (`101–105`) | Seed `101`: Xe | Seed `101`: `timeLoss` (s) | Seed `101`: `maxWait` (s) | Seed `101`: Chưa vào cuối / @3600s | Seed `101`: Kết thúc (s) | TB 10 seed (`101–110`): `timeLoss` (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `K01_canbang_50_50_thua` | TRAIN | 1.721,7 | 1.745,8 (+1,40%) | 1.733 | 23,10 | 63,0 | 0 / 0 | 3.688 | 22,94 ± 0,45 |
| `K02_canbang_50_50_vua` | TEST | 3.013,0 | 3.047,2 (+1,13%) | 3.045 | 25,95 | 71,0 | 0 / 0 | 3.689 | 25,72 ± 0,41 |
| `K03_canbang_50_50_satnguong` | TRAIN | 4.304,3 | 4.323,6 (+0,45%) | 4.304 | 37,34 | 227,0 | 0 / 0 | 3.694 | 37,22 ± 3,47 |
| `K04_lechvua_70_30_thua` | TEST | 1.265,5 | 1.278,2 (+1,00%) | 1.257 | 21,60 | 62,0 | 0 / 0 | 3.688 | 22,38 ± 0,86 |
| `K05_lechvua_70_30_vua` | TRAIN | 2.214,7 | 2.244,6 (+1,35%) | 2.245 | 23,34 | 71,0 | 0 / 0 | 3.694 | 24,30 ± 0,37 |
| `K06_lechvua_70_30_satnguong` | TEST | 3.163,8 | 3.191,2 (+0,87%) | 3.188 | 37,58 | 255,0 | 0 / 0 | 3.739 | 39,67 ± 8,23 |
| `K07_lechmanh_85_15_satnguong` | TRAIN | 2.584,3 | 2.613,0 (+1,11%) | 2.603 | 29,51 | 145,0 | 0 / 0 | 3.669 | 36,97 ± 6,15 |
| `K08_lechmanh_85_15_vua` | TEST | 1.809,0 | 1.830,0 (+1,16%) | 1.799 | 24,68 | 77,0 | 0 / 0 | 3.687 | 25,01 ± 0,96 |
| `K09_daochieu_70_30_vua` | TRAIN | 2.214,7 | 2.243,2 (+1,29%) | 2.258 | 24,62 | 92,0 | 0 / 0 | 3.696 | 24,98 ± 0,46 |
| `K10_daochieu_85_15_satnguong` | TEST | 2.584,3 | 2.620,0 (+1,38%) | 2.612 | 30,12 | 128,0 | 0 / 0 | 3.694 | 34,84 ± 3,13 |
| `K11_dotbien_trucchinh_70_30_vua` | TRAIN | 2.412,4 | 2.441,8 (+1,22%) | 2.443 | 28,23 | 150,0 | 0 / 0 | 3.688 | 29,54 ± 2,48 |
| `K12_dotbien_trucphu_70_30_vua` | TEST | 2.412,4 | 2.442,6 (+1,25%) | 2.443 | 24,33 | 73,0 | 0 / 0 | 3.686 | 25,21 ± 0,52 |
| `K13_lechvua_70_30_quatai` | STRESS | 3.796,6 | 3.823,0 (+0,70%) | 3.818 | 80,74 | 612,0 | 0 / 14 | 3.915 | 75,82 ± 5,32 |

- **Kiểm tra `K11` và `K12`**: Tổng xe trong cửa sổ đột biến (5 seed `101–105`) là `3.844` (`K11`, `+2,32%`) và `3.875` (`K12`, `+3,14%`) so với mục tiêu `3.757,0` xe (`95%` ngưỡng `70/30` trong `900 s`), xác nhận giữ nguyên đúng tải mục tiêu.
- **Kiểm tra nào chưa đạt**: Tỷ lệ chia hướng, tỷ lệ rẽ (`69,6–70,7%` / `14,6–15,3%` / `14,4–15,3%`), biến thiên theo seed (`5/5` số riêng biệt) và trung bình 5 seed (`+0,45%..+1,40%`, trong `±5%`) đều **đạt**. Riêng ở **mức từng seed lẻ**, `seed 105` trên 3 kịch bản thấp/vừa vượt nhẹ biên `±5%` (`K01`: `+5,71%`, `K04`: `+6,28%`, `K08`: `+5,69%`) do dao động Poisson tự nhiên ($\sigma/\mu \approx 2,4\text{–}2,8\%$). Bộ kịch bản đã được khóa kèm SHA-256 trong `scenario_manifest.json`.

## 2. Bước B: Tách hàm đếm hàng chờ (`L = 80 m` cho cảm biến, toàn đoạn dẫn cho đánh giá)

- Hàm dùng chung `count_halting_vehicles(lane_segments, zone_length_meters=...)` trong `control/fuzzy_phase_controller.py`: đếm mỗi xe con là `1` (`speed < 0,1 m/s`), bỏ qua phần đường ngoài `L` mét với bộ điều khiển (`L = 80 m` mặc định) và đếm toàn bộ đường dẫn (`zone_length_meters=None`) cho `max_direction_queue`. Kiểm tra đối chiếu `L = 1.000 m` so với `None` khớp `100%` (`0` sai khác qua 483 mẫu khác 0).
- **Kiểm tra chạm trần cảm biến (`seeds 1..3`)**:

| Kịch bản & Chiến lược | `L = 80 m`: `max_sensor` / `max_full` | Bước liên tiếp giữ đỉnh (`L=80m`) | `L = 120 m` (`max_sensor`) | `L = 160 m` (`max_sensor`) | Nhận xét |
|---|---:|---:|---:|---:|---|
| `K03` `fixed` | `54 / 54` | 1 bước | `54` | `54` | **Không chạm trần** |
| `K03` `proportional` | `66 / 84` | 10 bước (17 gần đỉnh) | `73` | `78` | **Chạm trần ~66 xe** do tích hàng chờ một hướng |
| `K07` `fixed` | `52 / 57` | 10 bước | `55` | `57` | Gần đầy vùng 80m, khác biệt nhỏ (5 xe) |
| `K07` `proportional` | `55 / 56` | 6 bước | `56` | `56` | Hầu như không bị che |
| `K13` `fixed` | `68 / 114` | 14 bước (25 gần đỉnh) | `95` | `105` | **Chạm trần rõ rệt ở 68 xe** (hàng dài tới 114 xe) |
| `K13` `proportional` | `67 / 126` | 11 bước (17 gần đỉnh) | `86` | `99` | **Chạm trần rõ rệt ở 67 xe** (hàng dài tới 126 xe) |

- **Đề xuất về `L`**: Với 3 làn × 2 chiều đối diện, trần vật lý của `L = 80 m` là khoảng **`66–68 xe`**. Mức mặc định `L = 80 m` đủ phân biệt các trạng thái `K01–K12` ở `fixed`, nhưng **chạm trần tại ~66–68 xe** khi dồn hàng dài (`K03 proportional` và đặc biệt `K13`). Nếu muốn tránh chạm trần ở tải sát ngưỡng/quá tải mà vẫn giữ tính thực tế của vùng cảm biến đầu nút giao, đề xuất tăng `L` lên **`120–150 m`** (ở `120 m` sức chứa lên ~`95 xe`, ở `160 m` đạt ~`105 xe` và `K03` hầu như hết bị cắt).

## 3. Bước C: Phân bố hàng chờ cảm biến (`L = 80 m`) trên tập TRAIN và đề xuất mốc

Chạy `K01, K03, K05, K07, K09, K11` với `3 seed (1, 2, 3)`:

| Nguồn mẫu (`ALL_TRAIN`, `L = 80 m`) | Trung vị (`p50`) | `p75` | Phân vị `90` (`p90`) | Cực đại (`max`) |
|---|---:|---:|---:|---:|
| `fixed` — cả 2 đầu vào lúc chuyển pha (`n = 3.174`) | `4,0` | `10,0` | `25,0` | `47` |
| `fixed` — chỉ nhánh `own_queue` lúc nhận xanh | `9,0` | — | `31,0` | `47` |
| `fixed` — lấy mẫu mỗi `1 s` | `3,0` | — | `20,0` | `54` |
| `proportional` — cả 2 đầu vào lúc chuyển pha (`n = 2.314`) | `5,0` | `12,0` | `27,0` | `60` |
| `proportional` — chỉ nhánh `own_queue` lúc nhận xanh | `12,0` | — | `43,0` | `60` |
| `proportional` — lấy mẫu mỗi `1 s` | `4,0` | — | `22,0` | `66` |

- **Mốc cũ (`V1`/`V2`)**: Miền `[0, 40]`, `Ít = [0, 0, 20]`, `Vừa = [0, 20, 40]`, `Đông = [20, 40, 40]` (`ACTIVITY_QUEUE = 20`). Với `L = 80 m`, trung vị thực tế chỉ là `4–5 xe` (nhánh chờ `9–12 xe`), nên mốc đỉnh `Vừa = 20` và `Đông = 40` là **quá cao**: hơn 75% lượt quyết định rơi vào vùng `Ít` hoặc đầu `Vừa`.
- **Đề xuất mốc mới (chưa sửa file controller, chờ xác nhận)**:
  - **Phương án 1 (khuyến nghị, bao phủ cực đại 60 xe của TRAIN, dùng `trapmf` cho `Đông`)**: miền `[0, 60]`, **`Ít = [0, 0, 12]`**, **`Vừa = [0, 12, 28]`**, **`Đông = [12, 28, 60, 60]`** (`ACTIVITY_QUEUE = 12` cho V2). Đặt đỉnh `Vừa = 12` tại `p75` cặp đầu vào / `p50` nhánh chờ, và bão hòa `Đông = 1,0` từ `p90 ≈ 28` trở lên tới `max = 60`.
  - **Phương án 2 (giữ nguyên `trimf` đối xứng 3 điểm của V1/V2)**: miền `[0, 30]` (hoặc `[0, 32]`), **`Ít = [0, 0, 12]`**, **`Vừa = [0, 12, 30]`**, **`Đông = [12, 30, 30]`** (`ACTIVITY_QUEUE = 12`; V1 chặn tại 30, V2 chuẩn hóa cặp về `[0, 30]`).

## 4. Các giả định đã đặt ra

1. Giữ nguyên mức gốc `2.000 xe/giờ`, trục chính mặc định Bắc–Nam (`bottom0A0`, `top0A0`), trục phụ Đông–Tây (`left0A0`, `right0A0`), đột biến `K11` trên `bottom0A0` và `K12` trên `left0A0`.
2. Giữ nguyên `set_fixed_timing(green=30, yellow=3, all_red=2)` trên `intersection2.net.xml` (mạng có 8 pha gồm 2 pha xanh chính 30 s, 2 pha rẽ trái bảo vệ 6 s, 4 pha vàng 3 s).
3. Giữ `L = 80 m` trong `control/fuzzy_phase_controller.py` và chưa sửa mốc hàm thuộc trong `fuzzy/v1/fuzzy_controller.py` hay `fuzzy/fuzzy_v2/fuzzy_controller.py` trước khi bạn phê duyệt.
4. Giữ `departLane="best"` và toàn bộ xe là xe con `car` (hệ số 1), không thêm loại xe hay sublane.
