# Bộ điều khiển fuzzy

Các phiên bản được tách riêng để dễ so sánh:

- `v1/`: bộ Mamdani gốc, đang được runner sử dụng.
- `fuzzy_v2/`: bản cải tiến độc lập, chưa được nối vào `control/run_sumo.py`.

V1 giữ bộ luật Mamdani trong `v1/fuzzy_controller.py`:

```python
fuzzy_green_time(own_queue, opposing_queue) -> green_seconds
```

Đầu vào là hàng xe chờ trong vùng cảm biến mặc định `L = 80 m` ở hướng đang xét và hướng đối diện (miền `[0, 60]`: `Ít=[0,0,12]`, `Vừa=[0,12,28]`, `Đông=[12,28,60,60]`); đầu ra nằm trong khoảng 10–60 giây. Adapter trong `control/fuzzy_phase_controller.py` ánh xạ hai pha chính về các làn vào. Pha rẽ riêng giữ thời lượng cấu hình trong SUMO.

Chạy mô phỏng fuzzy từ thư mục gốc:

```powershell
python -m pip install -r requirements.txt
python control/run_sumo.py --scenario 4huong3lan --mode fuzzy --nogui
```

Module fuzzy chỉ tính thời lượng xanh. `control/` phụ trách kết nối SUMO và chuyển pha. Adapter hiện cần đúng hai pha xanh chính có độ ưu tiên ngang nhau.
