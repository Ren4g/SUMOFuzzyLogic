# Fuzzy V3 — Cập nhật định kỳ mỗi 5 giây

## Mục tiêu & điểm khác biệt so với V2

- **Vấn đề ở V1/V2 ("Ảo giác thời điểm đo"):** Chỉ đọc hàng chờ đúng 1 lần duy nhất tại thời điểm mở pha xanh (`t = 0`), khiến pha xanh bị kéo dài tới ~48–50s ngay cả trên kịch bản cân bằng tải cao (`K03`).
- **Giải pháp ở V3:** Kế thừa hoàn toàn lõi mờ của V2 (thang `[0, 60]`, `Low=[0, 0, 12]`, `Medium=[0, 12, 28]`, `High=[12, 28, 60, 60]`, chuẩn hóa cặp `normalize_queues`, `ACTIVITY_QUEUE = 12`, giới hạn `[10s, 60s]`), nhưng thực hiện qua `PeriodicFuzzyPhaseController` để **đo lại hàng chờ cảm biến (`L = 80 m`) và cập nhật thời gian xanh còn lại mỗi `5.0` giây** (`remaining = max(0.0, target_green - elapsed)`).

## Cách sử dụng

1. **Chạy đơn lẻ bằng CLI (`control/run_sumo.py`):**
   ```powershell
   python control/run_sumo.py --scenario scenarios_v2/K03_canbang_50_50_satnguong --mode fuzzy_v3 --nogui --seed 1
   ```

2. **Chạy qua GUI (`control/launcher.py`):**
   ```powershell
   python control/launcher.py
   ```
   Chọn chế độ **Điều khiển fuzzy V3 (mỗi 5s)**.

3. **Chạy benchmark & ablation (`evaluation/run_controller_experiments.py`):**
   ```powershell
   python -m evaluation.run_controller_experiments `
     --scenarios scenarios_v2/K01_canbang_50_50_thua scenarios_v2/K03_canbang_50_50_satnguong scenarios_v2/K05_lechvua_70_30_vua scenarios_v2/K07_lechmanh_85_15_satnguong scenarios_v2/K09_daochieu_70_30_vua scenarios_v2/K11_dotbien_trucchinh_70_30_vua `
     --seeds 1 2 3 `
     --strategies fixed proportional fuzzy_v1 fuzzy_v2 fuzzy_v3 v3_no_normalization v3_no_empty_minimum `
     --sensor-length 80 `
     --workers 8 `
     --output-dir results/train_pilot_v3
   ```

4. **Chạy unit test V3:**
   ```powershell
   python -m fuzzy.fuzzy_v3.test_fuzzy
   ```

## Tuning `decision_interval_seconds` cho V3

Các bước dưới đây chỉ tìm chu kỳ cập nhật cho V3. Mặc định hệ thống thử các giá trị `2, 3, 5, 8, 10` giây trên các kịch bản TRAIN và tuning seeds trong `scenario_manifest.json`.

1. **Chạy tuning** từ thư mục gốc repository:
   ```powershell
   python -m evaluation.tune_v3
   ```
   Có thể chọn tập chu kỳ khác, số worker và chiều dài cảm biến:
   ```powershell
   python -m evaluation.tune_v3 --intervals 2 3 5 8 10 --workers 8 --sensor-length 80
   ```

2. **Xem chu kỳ tốt nhất** sau khi tuning hoàn tất:
   ```powershell
   Get-Content results/tuning_v3/tuning.json | ConvertFrom-Json |
     Select-Object selected_interval_seconds, selected_mean_avg_delay_time_loss
   ```
   `selected_interval_seconds` là chu kỳ được chọn theo `mean_avg_delay_time_loss` thấp nhất. Bảng so sánh các chu kỳ nằm trong `results/tuning_v3/summary.csv`; dữ liệu từng lượt chạy nằm trong `results/tuning_v3/runs.csv`.

3. **Chạy lại thí nghiệm với chu kỳ đã chọn** bằng cờ `--v3-decision-interval`. Thay `2.0` bằng giá trị `selected_interval_seconds` vừa xem:

   ```powershell
   python -m evaluation.run_controller_experiments `
     --scenarios scenarios_v2/K01_canbang_50_50_thua scenarios_v2/K03_canbang_50_50_satnguong scenarios_v2/K05_lechvua_70_30_vua scenarios_v2/K07_lechmanh_85_15_satnguong scenarios_v2/K09_daochieu_70_30_vua scenarios_v2/K11_dotbien_trucchinh_70_30_vua `
     --seeds 1 2 3 `
     --strategies fixed proportional fuzzy_v1 fuzzy_v2 fuzzy_v3 v3_no_normalization v3_no_empty_minimum `
     --sensor-length 80 `
     --v3-decision-interval 2.0 `
     --workers 8 `
     --output-dir results/train_pilot_v3
   ```
   Cờ này chỉ ghi đè chu kỳ của các chiến lược V3 trong lượt chạy đó; mặc định gốc của controller không bị thay đổi.

## Xuất biểu đồ so sánh kết quả (`plot_experiment_results.py`)

Sau khi chạy thực nghiệm và có file `runs.csv`, sử dụng `evaluation/plot_experiment_results.py` 

```powershell
# Xuất biểu đồ cho tập TRAIN
python -m evaluation.plot_experiment_results --input-dir results/train_v3_tuned

