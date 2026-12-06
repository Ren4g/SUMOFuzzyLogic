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
     --strategies fixed proportional fuzzy_v1 fuzzy_v2 fuzzy_v3 v3_no_normalization v3_no_empty_minimum v3_no_activity_scaling `
     --sensor-length 80 `
     --workers 8 `
     --output-dir results/train_pilot_v3
   ```

4. **Chạy unit test V3:**
   ```powershell
   python -m fuzzy.fuzzy_v3.test_fuzzy
   ```
