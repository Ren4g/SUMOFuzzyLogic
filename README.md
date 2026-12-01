
```powershell
python -m pip install -r requirements.txt
```

Chạy GUI launcher:

```powershell
python control/launcher.py
```

Chạy thẳng bằng cmd:

```powershell
python control/run_sumo.py --scenario 4huong3lan --mode fuzzy --nogui --seed 1
python control/run_sumo.py --scenario 4huong2lan --mode fixed --green 30 --yellow 3 --nogui --seed 1
```

Có 3 chế độ: `observe` (mặc định), `fixed` (sửa tgian đè cố định), and `fuzzy`(luật mờ). mỗi run sẽ đc lưu kết quả vào `results/evaluation/`.

Dựng CSV so sánh với bảng:

```powershell
python -m evaluation.report_results
python -m evaluation.report_results --scenario 4huong3lan
python -m evaluation.report_results --scenario 4huong3lan --seed 1
```

Ghi chú cảm biến hàng chờ (v2): bộ điều khiển đọc số xe dừng trong vùng cảm biến dài mặc định **`L = 80 m`** tính từ vạch dừng (`--sensor-length 80`); chỉ số đánh giá `max_direction_queue` vẫn đo trên toàn bộ đường dẫn vào nút giao. Bộ kịch bản v2 đã khóa nằm trong [sumo/scenarios_v2/README.md](sumo/scenarios_v2/README.md) và [scenario_manifest.json](scenario_manifest.json).
1