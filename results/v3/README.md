# Fuzzy V3 — cập nhật định kỳ, tuning chu kỳ và tối ưu GA

## 1. Mục tiêu và thuật toán

V3 kế thừa lõi Mamdani của V2 và đánh giá lại hàng chờ trong pha xanh theo chu kỳ. Mỗi lần ra quyết định, bộ điều khiển đọc cảm biến dài mặc định 80 m, tính thời gian xanh mục tiêu rồi dùng thời gian còn lại `max(0.0, target_green - elapsed)`.

Các hằng số lõi kế thừa từ `fuzzy/fuzzy_v2/fuzzy_controller.py`:

- Miền hàng chờ: `[0, 60]`.
- Hàm thuộc đầu vào: `Low=[0, 0, 12]`, `Medium=[0, 12, 28]`, `High=[12, 28, 60, 60]`.
- `ACTIVITY_QUEUE = 12`.
- Giới hạn xanh: `[10, 60]` giây.
- Chu kỳ mặc định của V3: `5.0` giây; các benchmark cuối và GA trong quy trình này dùng `2.0` giây.

V3 dùng chuẩn hóa cặp hàng chờ `normalize_queues` của V2. GA chỉ tối ưu tham số membership; script GA hiện cố định sensor length 80 m và decision interval 2.0 s.

## 2. Kết quả và kịch bản

Sáu thư mục giai đoạn có trong `results/v3/`:

| Thư mục | Nội dung |
| --- | --- |
| `01_train_v3_default_5s` | Benchmark TRAIN, chu kỳ mặc định 5.0 s |
| `02_tune_v3_decision_interval` | Grid search chu kỳ; chứa `runs.csv`, `summary.csv`, `tuning.json` sau khi chạy |
| `03_train_v3_decision_interval_2s` | Benchmark TRAIN với chu kỳ 2.0 s |
| `04_optimize_v3_ga_membership` | Kết quả GA, gồm `best_params.json` |
| `05_benchmark_train_final` | Benchmark tổng hợp TRAIN |
| `06_benchmark_test_final` | Benchmark TEST và STRESS (K13) |

Tất cả các tên dưới đây tương ứng với file `.sumocfg` có thật trong `sumo/scenarios_v2/`.

TRAIN (6): `K01_canbang_50_50_thua`, `K03_canbang_50_50_satnguong`, `K05_lechvua_70_30_vua`, `K07_lechmanh_85_15_satnguong`, `K09_daochieu_70_30_vua`, `K11_dotbien_trucchinh_70_30_vua`.

TEST (6): `K02_canbang_50_50_vua`, `K04_lechvua_70_30_thua`, `K06_lechvua_70_30_satnguong`, `K08_lechmanh_85_15_vua`, `K10_daochieu_85_15_satnguong`, `K12_dotbien_trucphu_70_30_vua`. STRESS (1): `K13_lechvua_70_30_quatai`. Đây là phân vai theo `scenario_manifest.json`; cả 13 file `.sumocfg` đều tồn tại.

Đường dẫn truyền cho `--scenarios` là đường dẫn tương đối từ thư mục gốc repository, nhưng `run_controller_experiments` tự tìm cấu hình bên dưới `sumo/`. Không có thư mục `scenarios_v2/` ở thư mục gốc.

## 3. Chuẩn bị môi trường

Thực hiện lệnh từ thư mục gốc repository. Cài thư viện Python theo `requirements.txt` và cài SUMO riêng; benchmark cần `sumo` chạy được, còn `control/run_sumo.py` cần biến môi trường `SUMO_HOME` trỏ tới thư mục cài SUMO (chứa thư mục `tools`).

```powershell
python -m pip install -r requirements.txt
python -c "import os, sys; sys.path.insert(0, os.path.join(os.environ['SUMO_HOME'], 'tools')); import sumolib, traci; print('SUMO tools import OK')"
```

Nếu lệnh import SUMO tools lỗi, cấu hình `SUMO_HOME` theo máy trước khi chạy mô phỏng. Không chạy đồng thời nhiều bản benchmark vào cùng một output directory.

## 4. Chạy đơn lẻ và kiểm tra nhanh

```powershell
python control/run_sumo.py --scenario sumo/scenarios_v2/K03_canbang_50_50_satnguong.sumocfg --mode fuzzy_v3 --nogui --seed 1
python control/launcher.py
python -m fuzzy.fuzzy_v3.test_fuzzy
```

`control/run_sumo.py` chấp nhận `--scenario`, `--mode` (`observe`, `fixed`, `fuzzy`, `fuzzy_v3`), `--seed`, `--sensor-length` và `--nogui`. Launcher là GUI, không có bộ cờ CLI riêng để chọn mode; chọn “Điều khiển fuzzy V3” trong cửa sổ.

## 5. Chạy lại sáu giai đoạn

Chạy từ thư mục gốc repository. Các ví dụ benchmark dùng 8 worker; giảm số này nếu máy thiếu tài nguyên. `run_controller_experiments.py` tiếp tục từ `runs.csv`: các dòng có `status=completed` sẽ bị bỏ qua ở lần chạy sau. Muốn chạy sạch, dùng output directory mới cho từng bước (và đổi đường dẫn `--ga-params-file` ở Bước 5–6 để trỏ tới kết quả GA tương ứng); giữ nguyên thư mục hiện tại sẽ cho phép resume và bảo toàn kết quả trước đó. Sau mỗi lần chạy, kiểm tra `experiment.json` để xác nhận scenarios, seeds, strategies, sensor length, interval và file tham số GA đúng như dự định. Tên chiến lược hợp lệ đầy đủ theo parser `run_controller_experiments.py` là:

`fixed`, `proportional`, `fuzzy_v1`, `fuzzy_v2`, `v2_no_normalization`, `v2_no_empty_minimum`, `fuzzy_v3`, `fuzzy_v3_ga`, `v3_no_normalization`, `v3_no_empty_minimum`.

### Bước 1: TRAIN với cấu hình V3 mặc định 5.0 s

```powershell
python -m evaluation.run_controller_experiments `
  --scenarios K01_canbang_50_50_thua K03_canbang_50_50_satnguong K05_lechvua_70_30_vua K07_lechmanh_85_15_satnguong K09_daochieu_70_30_vua K11_dotbien_trucchinh_70_30_vua `
  --seeds 1 2 3 `
  --strategies fixed proportional fuzzy_v1 fuzzy_v2 fuzzy_v3 v3_no_normalization v3_no_empty_minimum `
  --sensor-length 80 `
  --v3-decision-interval 5.0 `
  --workers 8 `
  --output-dir results/v3/01_train_v3_default_5s
```

Kỳ vọng Bước 1: tối đa 6 kịch bản × 3 seed × 7 chiến lược = 126 dòng trong `runs.csv`. Xem cột `status`; xử lý mọi dòng `failed` trước khi so sánh. Mỗi thư mục benchmark cũng có `summary.csv` và `experiment.json`.

### Bước 2: Grid search chu kỳ quyết định

`evaluation.tune_v3` lấy kịch bản và tuning seeds từ `scenario_manifest.json`; không nhận `--scenarios` hay `--seeds`. Mặc định output là `results/tuning_v3`, vì vậy truyền `--output-dir` để lưu đúng vào cây `results/v3/`.

```powershell
python -m evaluation.tune_v3 --intervals 2 3 5 8 10 --workers 8 --sensor-length 80 --output-dir results/v3/02_tune_v3_decision_interval
```

Kết quả gồm `runs.csv`, `summary.csv` và `tuning.json`. Đọc lựa chọn và metric bằng:

```powershell
Get-Content results/v3/02_tune_v3_decision_interval/tuning.json | ConvertFrom-Json |
  Select-Object selected_interval_seconds, selected_mean_avg_delay_time_loss
```

Với 6 TRAIN × 3 tuning seeds × 5 intervals, kỳ vọng tối đa 90 dòng chạy. Kiểm tra `runs.csv` có đủ các interval và trạng thái `completed`; `summary.csv` có số lượt và metric trung bình theo interval. Giá trị được chọn phụ thuộc dữ liệu chạy; không mặc định khẳng định kết quả là 2.0 s. Quy trình Bước 3–6 bên dưới được cấu hình cho chu kỳ 2.0 s, vì tuner GA hiện chỉ chấp nhận 2.0 s. Nếu `tuning.json` chọn giá trị khác, dừng trước Bước 3 và điều chỉnh thiết kế/code GA trước khi tiếp tục; không ghi kết quả đó như thể GA đã tối ưu tại chu kỳ được chọn.



### Bước 3: TRAIN với chu kỳ 2.0 s

```powershell
python -m evaluation.run_controller_experiments `
  --scenarios K01_canbang_50_50_thua K03_canbang_50_50_satnguong K05_lechvua_70_30_vua K07_lechmanh_85_15_satnguong K09_daochieu_70_30_vua K11_dotbien_trucchinh_70_30_vua `
  --seeds 1 2 3 `
  --strategies fixed proportional fuzzy_v1 fuzzy_v2 fuzzy_v3 v3_no_normalization v3_no_empty_minimum `
  --sensor-length 80 `
  --v3-decision-interval 2.0 `
  --workers 8 `
  --output-dir results/v3/03_train_v3_decision_interval_2s
```

Kỳ vọng Bước 3: tối đa 126 dòng chạy; kiểm tra `runs.csv`, `summary.csv` và `experiment.json` như Bước 1.

### Bước 4: Tối ưu membership bằng GA

Module chính xác là `evaluation.tune_fuzzy_ga` (file `evaluation/tune_fuzzy_ga.py`), không phải `evaluation.optimize_v3_ga`. Script nhận `--v3-decision-interval`, `--workers` và `--output-dir`, nhưng không nhận `--sensor-length`. Chu kỳ bắt buộc là 2.0 s; sensor length được cố định nội bộ ở 80 m. Có thể chỉ định seeds, kích thước quần thể và số thế hệ:

```powershell
python -m evaluation.tune_fuzzy_ga `
  --seeds 1 2 3 `
  --pop-size 15 `
  --generations 20 `
  --v3-decision-interval 2.0 `
  --workers 8 `
  --output-dir results/v3/04_optimize_v3_ga_membership
```

Script ghi `best_params.json`, `checkpoint.json` và `history.csv`. `history.csv` có một dòng cho mỗi thế hệ; với mặc định 20 thế hệ, kỳ vọng 20 dòng dữ liệu. `best_params.json` phải chứa `fitness_avg_delay_time_loss`, `v3_decision_interval: 2.0` và `sensor_length: 80.0`. `--resume` tiếp tục từ checkpoint nếu cần. Lần chạy GA đầy đủ có thể tốn nhiều thời gian vì đánh giá nhiều cá thể trên toàn bộ TRAIN/seeds.

### Bước 5: Benchmark cuối trên TRAIN

```powershell
python -m evaluation.run_controller_experiments `
  --scenarios K01_canbang_50_50_thua K03_canbang_50_50_satnguong K05_lechvua_70_30_vua K07_lechmanh_85_15_satnguong K09_daochieu_70_30_vua K11_dotbien_trucchinh_70_30_vua `
  --seeds 1 2 3 `
  --strategies fixed proportional fuzzy_v1 fuzzy_v2 fuzzy_v3 fuzzy_v3_ga `
  --ga-params-file results/v3/04_optimize_v3_ga_membership/best_params.json `
  --sensor-length 80 `
  --v3-decision-interval 2.0 `
  --workers 8 `
  --output-dir results/v3/05_benchmark_train_final
```

Kỳ vọng Bước 5: tối đa 6 × 3 × 6 = 108 dòng chạy. Kiểm tra trạng thái hoàn tất trước khi vẽ biểu đồ.

### Bước 6: Benchmark cuối trên TEST và STRESS

```powershell
python -m evaluation.run_controller_experiments `
  --scenarios K02_canbang_50_50_vua K04_lechvua_70_30_thua K06_lechvua_70_30_satnguong K08_lechmanh_85_15_vua K10_daochieu_85_15_satnguong K12_dotbien_trucphu_70_30_vua K13_lechvua_70_30_quatai `
  --seeds 101 102 103 104 105 106 107 108 109 110 `
  --strategies fixed proportional fuzzy_v1 fuzzy_v2 fuzzy_v3 fuzzy_v3_ga `
  --ga-params-file results/v3/04_optimize_v3_ga_membership/best_params.json `
  --sensor-length 80 `
  --v3-decision-interval 2.0 `
  --workers 8 `
  --output-dir results/v3/06_benchmark_test_final
```

## 6. Vẽ biểu đồ

`evaluation.plot_experiment_results` yêu cầu `--input-dir` trỏ tới thư mục có `runs.csv`. Mặc định biểu đồ được ghi vào `<input-dir>/charts`; có thể đổi bằng `--output-dir`. Script tạo các biểu đồ phù hợp với các chiến lược có mặt trong CSV (4 biểu đồ khi có `fuzzy_v3_ga`).

```powershell
python -m evaluation.plot_experiment_results --input-dir results/v3/05_benchmark_train_final
python -m evaluation.plot_experiment_results --input-dir results/v3/06_benchmark_test_final
```






