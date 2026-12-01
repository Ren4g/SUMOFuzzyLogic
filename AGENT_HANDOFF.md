# Bàn giao hệ thống SUMO Fuzzy Traffic

Tài liệu này tóm tắt kiến trúc và trạng thái repo để agent tiếp theo có thể tiếp tục công việc mà không phải suy luận từ các hội thoại trước. Đọc thêm `README.md` để biết lệnh khởi chạy nhanh và `rule.md` nếu sửa tài liệu HTML/sơ đồ.

## 1. Mục tiêu và phạm vi

Đây là dự án mô phỏng điều khiển đèn giao thông bằng SUMO. Code Python dùng TraCI để đọc trạng thái đèn, số xe dừng theo nhóm làn và thay đổi thời lượng pha xanh. Có ba chế độ chạy chính: giữ chương trình SUMO (`observe`), đặt xanh cố định (`fixed`) và điều khiển bằng fuzzy V1 (`fuzzy`).

V2 hiện có trong mã và được đánh giá qua runner thí nghiệm, nhưng **chưa được nối thành chế độ chạy trực tiếp trong `control/run_sumo.py`**. Controller runtime hiện import fuzzy V1.

## 2. Sơ đồ luồng

```mermaid
flowchart LR
    A[SUMO network and routes] --> B[SUMO simulation]
    B --> C[TraCI reads signal and lane queues]
    C --> D[Controller selects green duration]
    D --> B
    B --> E[Tripinfo and run metrics]
    E --> F[CSV summaries and charts]
```

## 3. Cấu trúc repo

| Đường dẫn | Vai trò |
|---|---|
| `sumo/<scenario>/` | Mạng `.net.xml`, luồng/tuyến xe `.rou.xml`, cấu hình `.sumocfg` và đôi khi có trip files. |
| `control/run_sumo.py` | CLI chạy mô phỏng thường ngày; chọn `observe`, `fixed`, `fuzzy`. |
| `control/launcher.py` | GUI Tkinter để chọn kịch bản, chế độ, seed và tùy chọn chạy. |
| `control/fuzzy_phase_controller.py` | Adapter TraCI: phát hiện hai pha xanh chính, gom làn theo hướng, đọc hàng chờ và gọi fuzzy. |
| `control/read_traffic.py` | Các hàm đọc trạng thái đèn/hàng chờ dùng cho log và hiển thị. |
| `control/control_traffic_light.py` | In chương trình tín hiệu và cấu hình thời lượng cố định. |
| `fuzzy/v1/fuzzy_controller.py` | Bộ luật mờ baseline V1, 9 luật Mamdani. |
| `fuzzy/fuzzy_v2/fuzzy_controller.py` | V2: giữ lõi 9 luật, thêm chuẩn hóa cặp, hiệu chỉnh activity và đầu vào chờ tùy chọn. |
| `evaluation/run_controller_experiments.py` | So sánh fixed, proportional, V1, V2 và hai ablation; bước 1 giây. |
| `evaluation/run_capacity_sweep.py` | Sweep lưu lượng ngẫu nhiên cho `4huong3lan` dưới đèn cố định. |
| `results/experiment_V1vsV2/` | Kết quả so sánh cũ; queue metric được tạo trước khi mở rộng vùng đo và được đánh dấu không dùng để so sánh. |
| `results/capacity_sweep_4huong3lan/` | 120 lượt sweep, tóm tắt, cấu hình, route XML sinh ra và biểu đồ. |
| `architecture.html` | Tài liệu HTML kiến trúc đã tạo trước đây. |
| `rule.md` | Checklist UTF-8 và bố cục Mermaid để tránh lỗi tài liệu/sơ đồ cũ. |

## 4. Luồng điều khiển đèn

1. `run_sumo.py` tìm đúng một `.sumocfg` trong thư mục kịch bản và khởi chạy SUMO bằng TraCI.
2. Với `fixed`, `set_fixed_timing()` sửa thời gian hai pha xanh chính và các pha vàng/đỏ. Với `observe`, chương trình tín hiệu ban đầu của SUMO được giữ nguyên.
3. Với `fuzzy`, `FuzzyPhaseController` lấy chương trình tín hiệu và các controlled links từ SUMO. Nó tìm hai pha có số link xanh lớn nhất bằng nhau; các pha rẽ riêng không được fuzzy điều khiển.
4. Khi pha thay đổi, nếu pha mới là một trong hai pha xanh chính, controller đọc hai tổng hàng chờ, gọi hàm fuzzy với `(own_queue, other_queue)`, kẹp thời lượng 10–60 giây rồi gọi TraCI `setPhaseDuration()`.
5. Controller được gọi trước bước đầu tiên và sau mỗi `simulationStep()`, nhưng chỉ quyết định lại khi phát hiện một pha mới. Nó không liên tục tính lại thời lượng khi pha xanh đang chạy.

`own_queue` là hướng đang được cấp xanh; `other_queue` là hướng đối diện còn lại. Pha xanh NS/EW không nên được suy ra chỉ từ thứ tự nhóm nếu chưa kiểm tra mapping trong mạng cụ thể.

## 5. Cách lấy hàng chờ

- Không dùng `LaneAreaDetector` trong runtime hiện tại.
- Controller dùng `traci.lane.getLastStepHaltingNumber(lane_id)` và cộng số xe đang dừng trên các làn của mỗi nhóm pha.
- Nhóm làn ban đầu được suy ra từ controlled links của pha xanh. Nếu làn điều khiển dài dưới 50 m, `_extend_short_approaches()` lần ngược kết nối làn để thêm các làn thượng nguồn; quá trình dừng khi chạm làn dài ít nhất 50 m hoặc không còn predecessor.
- Cách mở rộng này xử lý mạng 3 làn có đoạn nối cuối khoảng 10,8 m trước đường dẫn dài khoảng 266 m. Ngưỡng 50 m là heuristic cấu trúc, không phải cấu hình phổ quát; khi thêm mạng mới cần kiểm tra topology và tránh đi ngược qua nút giao trước đó.
- Experiment runner dùng `controller.groups` đã mở rộng, đăng ký `LAST_STEP_VEHICLE_HALTING_NUMBER` và lấy mẫu mỗi giây. Vì vậy cùng cách đo được dùng cho tín hiệu điều khiển và chỉ số `max_direction_queue`.
- `max_direction_queue` là số xe dừng lớn nhất của một nhóm tại một thời điểm được lấy mẫu, không phải số xe đồng thời chạy trên cả đường.

### Giới hạn thang đầu vào

Hàng chờ thô từ TraCI có thể vượt 40. V1 chặn riêng từng hướng tại 40. V2 chuẩn hóa đồng thời cả cặp về thang 0–40 để giữ tương quan giữa hai hướng. Vì vậy log/CSV có thể có số hàng chờ lớn hơn 40 trong khi lõi Mamdani chỉ thấy giá trị đã chặn hoặc chuẩn hóa.

## 6. Hệ mờ V1 và V2

### V1

- Hai đầu vào: tổng xe dừng hai hướng.
- Miền fuzzy mỗi đầu vào: 0–40 xe; đầu ra xanh: 10–60 giây.
- Tập đầu vào `Low=[0,0,20]`, `Medium=[0,20,40]`, `High=[20,40,40]` theo hàm tam giác.
- Tập đầu ra: `Short=[10,10,35]`, `Medium=[10,35,60]`, `Long=[35,60,60]`.
- 9 luật: `Low/Low→Medium`, `Low/Medium→Short`, `Low/High→Short`; `Medium/Low→Long`, `Medium/Medium→Medium`, `Medium/High→Short`; `High/Low→Long`, `High/Medium→Long`, `High/High→Medium`.
- Dùng AND min và giải mờ centroid.

### V2

V2 giữ nguyên 9 luật và membership functions. Thay đổi chính nằm ngoài lõi Mamdani:

1. Chuẩn hóa cặp đầu vào bằng `scale = 40 / max(40, own, other)` để không cắt riêng hai hướng.
2. Giảm xanh theo hoạt động của hướng đang xét: `green = 10 + min(own / 20, 1) * (raw_green - 10)`.
3. Khi `own == 0`, trả về 10 giây.
4. Tùy chọn `own_wait`/`other_wait`: cộng `10 * (min(own_wait/60,1) - min(other_wait/60,1))`, bỏ `other_wait` nếu hướng kia không có xe; cuối cùng kẹp 10–60 giây.
5. Cache tối đa 4096 đầu ra của lõi Mamdani.

Hai giá trị thời gian chờ không tự đo dữ liệu. Runtime controller chỉ gọi fuzzy với hai hàng chờ, vì vậy V2 runtime (nếu được nối mà không đổi adapter) sẽ nhận mặc định `own_wait=other_wait=0`; hiệu chỉnh chờ không có tác dụng. Muốn dùng chúng, adapter/controller phải theo dõi thời gian chờ liên tục hoặc lấy giá trị phù hợp từ TraCI và truyền vào.

## 7. Kịch bản và loại xe

Trong `sumo/4huong3lan/routes.rou.xml`, 12 flow đang khai báo cùng `vType` là `car`, với tỷ lệ rẽ gồm thẳng, trái, phải từ bốn hướng. Các kịch bản khác phải được kiểm tra riêng; không mặc định chúng đều chỉ có một loại xe.

## 8. Chạy hệ thống

SUMO phải được cài và biến `SUMO_HOME` phải trỏ đến thư mục cài đặt có `tools/`.

```powershell
python -m pip install -r requirements.txt
python control/run_sumo.py --scenario 4huong3lan --mode observe --nogui --seed 1
python control/run_sumo.py --scenario 4huong3lan --mode fixed --green 30 --yellow 3 --nogui --seed 1
python control/run_sumo.py --scenario 4huong3lan --mode fuzzy --nogui --seed 1
```

Lưu ý khác biệt độ phân giải: `control/run_sumo.py` hiện đặt `STEP_LENGTH = 0.1`, trong khi `evaluation/run_controller_experiments.py` và `evaluation/run_capacity_sweep.py` dùng 1 giây. Không trộn trực tiếp metric giữa hai pipeline mà không nêu khác biệt này. Kết quả thường ngày được ghi dưới `results/`; evaluation có CSV riêng.

## 9. Thí nghiệm và dữ liệu hiện có

### So sánh controller V1/V2

Runner có sáu chiến lược: `fixed`, `proportional`, `fuzzy_v1`, `fuzzy_v2`, `v2_no_normalization`, `v2_no_empty_minimum`. Mặc định seed 1–10, step 1 giây, xanh fixed 30 giây, vàng 3 giây, đỏ toàn phần 2 giây, giới hạn 15.000 giây.

Mặc định dữ liệu ở `results/experiment_V1vsV2/`. Các file hiện tại chứa kết quả cũ trước khi queue lane groups được mở rộng. README tại thư mục đó cảnh báo `max_direction_queue` cũ không đại diện toàn bộ đường dẫn. Runner tiếp tục và bỏ qua lượt đã hoàn tất; để tạo bộ kết quả sạch theo queue metric mới, dùng `--output-dir` mới, không ghi đè hoặc gộp mù với CSV cũ.

### Sweep tìm ngưỡng lưu lượng

`evaluation/run_capacity_sweep.py` dùng `4huong3lan`, đèn fixed 30/3/2 giây và các mức 30%–250% lưu lượng gốc, 10 seed/mức. Mỗi flow được đổi từ `vehsPerHour` sang `period="exp(rate_per_second)"`, trong đó `rate_per_second = scaled_vehsPerHour / 3600`; SUMO dùng seed để lấy thời điểm đến Poisson. Không nhầm `exp(rate)` với `exp(mean_headway)`.

Kết quả hiện có: 120/120 lượt hoàn thành. Độ trễ trung bình tăng chậm đến khoảng 150–170% lưu lượng gốc rồi tăng mạnh trong khoảng 170–190%. README sweep tạm lấy 180% làm điểm chuyển tiếp cho đèn fixed của kịch bản này. Nhãn thưa/vừa/sát ngưỡng/quá tải đang là nhãn đề xuất dựa trên ngưỡng mô phỏng, không phải tiêu chuẩn đã được hiệu chuẩn cho hệ thống giao thông thực.

Artifacts: `results/capacity_sweep_4huong3lan/runs.csv`, `summary.csv`, `experiment.json`, `delay_vs_demand.png`, `delay_vs_demand.svg` và `README.md`.

## 10. Quy tắc làm việc cho agent tiếp theo

- Giữ tài liệu tiếng Việt bằng UTF-8. Nếu vẽ biểu đồ, kiểm tra font có đủ glyph tiếng Việt và mở ảnh đầu ra để kiểm tra nhãn.
- Giữ kết quả thí nghiệm cũ để truy vết; khi metric hoặc cấu hình thay đổi, xuất thư mục/version mới và ghi đầy đủ metadata.
- Khi chỉnh detector/queue aggregation, dùng cùng một nguồn dữ liệu cho controller và experiment metric; kiểm tra các mạng có topology khác nhau.
- Phân biệt rõ fuzzy V1 baseline, fuzzy V2 source và policy/adapter thực sự được gọi trong từng đường chạy.
- Không mô tả tham số tùy chọn như đang hoạt động nếu caller không truyền chúng.
- Các số liệu hiện tại chỉ là kết quả mô phỏng SUMO; khi báo cáo cần kèm kịch bản, seed, step-length, cấu hình tín hiệu và định nghĩa metric.
- Trước khi chạy sweep tốn thời gian, xác nhận đúng mức tải, seed, strategy và output directory; script capacity sweep sẽ tiếp tục các cặp mức tải/seed còn thiếu trong output hiện tại.
