# Bộ kịch bản đánh giá v2 (`sumo/scenarios_v2/`)

Bộ 13 kịch bản đánh giá (`K01`–`K13`) xây dựng trên mạng 4 hướng 3 làn ([intersection2.net.xml](intersection2.net.xml), sao chép nguyên vẹn từ `sumo/4huong3lan/intersection2.net.xml`), phân tách sẵn tập **TRAIN** (6 kịch bản), **TEST** (6 kịch bản) và **STRESS** (1 kịch bản).

## Danh sách tệp kịch bản

| Mã | Tên tệp (`.rou.xml` / `.sumocfg`) | Vai trò | Mô tả |
|---|---|---|---|
| `K01` | `K01_canbang_50_50_thua` | TRAIN | Cân bằng 50/50, Thưa (40% ngưỡng) |
| `K02` | `K02_canbang_50_50_vua` | TEST | Cân bằng 50/50, Vừa (70% ngưỡng) |
| `K03` | `K03_canbang_50_50_satnguong` | TRAIN | Cân bằng 50/50, Sát ngưỡng (100% ngưỡng) |
| `K04` | `K04_lechvua_70_30_thua` | TEST | Lệch vừa 70/30, Thưa (40% ngưỡng) |
| `K05` | `K05_lechvua_70_30_vua` | TRAIN | Lệch vừa 70/30, Vừa (70% ngưỡng) |
| `K06` | `K06_lechvua_70_30_satnguong` | TEST | Lệch vừa 70/30, Sát ngưỡng (100% ngưỡng) |
| `K07` | `K07_lechmanh_85_15_satnguong` | TRAIN | Lệch mạnh 85/15, Sát ngưỡng (100% ngưỡng) |
| `K08` | `K08_lechmanh_85_15_vua` | TEST | Lệch mạnh 85/15, Vừa (70% ngưỡng) |
| `K09` | `K09_daochieu_70_30_vua` | TRAIN | Đảo chiều 70/30 → 30/70 tại 1800s, Vừa |
| `K10` | `K10_daochieu_85_15_satnguong` | TEST | Đảo chiều 85/15 → 15/85 tại 1800s, Sát ngưỡng (100%) |
| `K11` | `K11_dotbien_trucchinh_70_30_vua` | TRAIN | Nền 70/30 Vừa; đột biến `bottom0A0` (1200–2100s) đạt 95% ngưỡng |
| `K12` | `K12_dotbien_trucphu_70_30_vua` | TEST | Nền 70/30 Vừa; đột biến `left0A0` (1500–2400s) đạt 95% ngưỡng |
| `K13` | `K13_lechvua_70_30_quatai` | STRESS | Lệch vừa 70/30, Quá tải (120% ngưỡng) |

## Quy ước sinh lưu lượng và cảm biến

- **Mức gốc quét sức chứa**: `2.000 xe/giờ`.
- **Trục mặc định**: Trục chính là Bắc–Nam (`bottom0A0`, `top0A0`), trục phụ là Đông–Tây (`left0A0`, `right0A0`).
- **Tỷ lệ rẽ trên mọi hướng vào**: `70%` đi thẳng, `15%` rẽ trái, `15%` rẽ phải (`departLane="best"`), mọi xe là xe con (`car`, mỗi xe đếm là `1`).
- **Quá trình đến**: Poisson với `period="exp(rate_per_second)"`, phát xe trong `[0, 3600]` giây, bước mô phỏng `1,0` giây, tối đa `15.000` giây.
- **Cảm biến hàng chờ bộ điều khiển**: Hàm `count_halting_vehicles()` đếm xe dừng (`speed < 0,1 m/s`) trong vùng cảm biến mặc định **`L = 80 m`** tính từ vạch dừng (`--sensor-length 80`); chỉ số đánh giá `max_direction_queue` dùng cùng hàm nhưng đếm trên toàn bộ đoạn đường dẫn (`zone_length_meters=None`).
- **Đèn cố định tham chiếu**: `set_fixed_timing(tls_id, green=30, yellow=3, all_red=2)`.

## Quy định seed và khóa bộ kịch bản

- **Tuning (chỉ dùng tập TRAIN)**: seed `1, 2, 3`.
- **Đánh giá cuối (toàn bộ 13 kịch bản, tập TEST chỉ chạy 1 lần ở cuối)**: seed `101..110`.
- **Stress (`K13`)**: báo cáo riêng, không gộp vào điểm trung bình.
- Bộ kịch bản được khóa với SHA-256 trong [scenario_manifest.json](../../scenario_manifest.json).

## Tái tạo từ đầu

```powershell
python -m evaluation.run_capacity_sweep_v2
python -m evaluation.build_scenarios_v2
python -m evaluation.verify_scenarios_v2
```

## Khảo sát nhỏ trên tập TRAIN (seed 1–3, 4 chiến lược, L = 80 m)

```powershell
python -m evaluation.run_controller_experiments `
  --scenarios scenarios_v2/K01_canbang_50_50_thua scenarios_v2/K03_canbang_50_50_satnguong scenarios_v2/K05_lechvua_70_30_vua scenarios_v2/K07_lechmanh_85_15_satnguong scenarios_v2/K09_daochieu_70_30_vua scenarios_v2/K11_dotbien_trucchinh_70_30_vua `
  --seeds 1 2 3 `
  --strategies fixed proportional fuzzy_v1 fuzzy_v2 `
  --sensor-length 80 `
  --workers 8 `
  --output-dir results/train_pilot_v2
```

> Lưu ý: Không chạy `fuzzy_v1`, `fuzzy_v2` hay ablation trên các kịch bản TEST (`K02`, `K04`, `K06`, `K08`, `K10`, `K12`) trong giai đoạn tinh chỉnh; tập TEST chỉ chạy một lần ở cuối đồ án với `seed 101..110`.

