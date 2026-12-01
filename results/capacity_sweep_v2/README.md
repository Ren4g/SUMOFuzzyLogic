# Quét sức chứa và kiểm định bộ kịch bản v2 (`results/capacity_sweep_v2/`)

Thư mục này lưu toàn bộ dữ liệu Bước 1 (quét sức chứa cho 3 kiểu chia hướng), Bước 2 (kiểm định các mức tải), Bước A (nâng Sát ngưỡng lên 100% và đổi tên kịch bản), Bước B (kiểm tra trần cảm biến `L = 80 m`), và Bước C (phân bố hàng chờ trên tập TRAIN).

## Danh sách tệp chính

- `thresholds.json`, `thresholds.csv`: Ngưỡng nội suy tuyến tính của 3 kiểu chia (`50/50`, `70/30`, `85/15`) theo quy tắc `1,75 × mean timeLoss` ở mức `30%`, với Sát ngưỡng đã cập nhật thành `100%` ngưỡng ở Bước A.
- `runs_50_50.csv`, `runs_70_30.csv`, `runs_85_15.csv`, `runs_all.csv`: Dữ liệu thô từng lượt chạy (`12 mức × 10 seed = 120 lượt/kiểu`), ghi đầy đủ `loaded_vehicles`, `departed_vehicles`, `mean_delay_seconds` (`timeLoss`), `mean_depart_delay_seconds`, `max_depart_delay_seconds`, `max_vehicle_waiting_seconds`, `uninserted_at_end`, `waiting_to_insert_at_3600`, `max_waiting_to_insert`, `sim_time_seconds`.
- `summary_50_50.csv`, `summary_70_30.csv`, `summary_85_15.csv`, `summary_all.csv`: Tổng hợp trung bình và độ lệch chuẩn qua 10 seed (`1..10`).
- `delay_vs_demand_50_50.{png,svg}`, `delay_vs_demand_70_30.{png,svg}`, `delay_vs_demand_85_15.{png,svg}`, `delay_vs_demand_comparison.{png,svg}`: Biểu đồ độ trễ `timeLoss` ± SD, ngưỡng nội suy và `departDelay`.
- `load_levels_validation.csv`: Kiểm định mức tải `40%`, `70%`, `90%`, `95%`, `100%`, `120%` qua 10 seed (`1..10`).
- `check1_generation_5seeds.csv`: Kiểm tra sinh xe Bước A trên 5 seed (`101..105`).
- `fixed_baseline_seed101.csv`, `fixed_baseline_runs_101_110.csv`, `fixed_baseline_summary_101_110.csv`: Mốc đèn cố định (30/3/2 s) cho 13 kịch bản sau Bước A.
- `step_b_sensor_ceiling.csv`: Kiểm tra trần cảm biến trên `K03`, `K07`, `K13` với `L = 80, 120, 160 m`.
- `step_c_train_queue_distribution.csv`: Phân bố hàng chờ cảm biến (`L = 80 m`) trên 6 kịch bản TRAIN (`seed 1..3`) với `fixed` và `proportional`.
- `REPORT.md`: Báo cáo ngắn tổng hợp kết quả Bước A, B, C và các giả định.
