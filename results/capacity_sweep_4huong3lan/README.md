# Quét sức chứa — 4 hướng, 3 làn

## Thiết lập

- Giữ nguyên 12 luồng và tỷ lệ rẽ của `sumo/4huong3lan/routes.rou.xml`; nhân tốc độ từng luồng theo mức phần trăm.
- Dùng đèn cố định: xanh chính 30 giây, vàng 3 giây, đỏ toàn phần 2 giây.
- Xe đến theo quá trình Poisson (`period="exp(rate)"`) với seed 1–10. Vì vậy số xe phát sinh và thời điểm đến thay đổi giữa các seed.
- Bước mô phỏng 1 giây. Nhu cầu phát sinh trong 3.600 giây; mô phỏng tiếp tục cho xe hoàn tất, tối đa 15.000 giây.
- Độ trễ là trung bình `timeLoss` của các xe hoàn tất trong một lượt. Độ lệch chuẩn trên biểu đồ là giữa 10 lượt seed.

## Kết quả và cách đọc

Độ trễ tăng chậm đến khoảng 150–170% lưu lượng gốc, rồi tăng nhanh trong vùng 170–190%: từ 30,94 giây ở 170% lên 46,01 giây ở 190%, và 67,99 giây ở 210%. Dùng khoảng 180% lưu lượng gốc làm **ước lượng điểm chuyển tiếp** cho cấu hình đèn cố định này; đây là ngưỡng vận hành của kịch bản đang mô phỏng, không phải sức chứa vật lý phổ quát.

Nếu lấy 180% làm 100% ngưỡng tham chiếu, có thể gán nhãn ban đầu như sau:

| Nhãn | Tỷ lệ so với ngưỡng ước lượng | Tỷ lệ so với lưu lượng gốc | Mức đã đo gần nhất |
|---|---:|---:|---:|
| Thưa | khoảng 40% | khoảng 70% | 70%: trễ 22,44 giây |
| Vừa | khoảng 70% | khoảng 130% | 130%: trễ 25,11 giây |
| Sát ngưỡng | khoảng 90% | khoảng 160–170% | 170%: trễ 30,94 giây |
| Quá tải | khoảng 120% | khoảng 210–220% | 210%: trễ 67,99 giây |

Các mức 160%, 220% là quy đổi từ ngưỡng 180%; không phải điểm đã chạy riêng. Kịch bản này dùng thời gian xanh cố định, nên ngưỡng có thể dịch chuyển khi đổi cách điều khiển, mạng, loại xe hoặc thời gian mô phỏng.

## Tệp

- `delay_vs_demand.png` và `delay_vs_demand.svg`: đường độ trễ trung bình theo lưu lượng; vùng màu là khoảng tăng dốc 170–190%.
- `summary.csv`: trung bình và độ phân tán theo mức lưu lượng.
- `runs.csv`: kết quả từng seed; cả 120 lượt đều hoàn tất.
- `experiment.json`: tham số chạy.
- `routes_*pct_random.rou.xml`: luồng xe Poisson theo từng mức tải.

Chạy lại hoặc bổ sung mức tải bằng `python -m evaluation.run_capacity_sweep`. Script giữ lại các lượt đã hoàn tất và chỉ chạy những cặp mức tải/seed còn thiếu.
