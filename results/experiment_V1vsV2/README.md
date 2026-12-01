# Thí nghiệm so sánh controller V1/V2

## Thiết kế

- Chạy toàn bộ kịch bản trong `sumo/` có đúng một tệp `.sumocfg`.
- Dùng seed 1–10 cho mỗi kịch bản; các controller trong cùng cặp kịch bản/seed dùng chung seed.
- Bước mô phỏng là 1 giây; hàng chờ cực đại được lấy mẫu mỗi bước (mỗi giây). Chạy headless đến khi xe hoàn tất, với giới hạn 15.000 giây.
- Đèn vàng 3 giây và đỏ toàn phần 2 giây giống nhau ở mọi chiến lược. Fixed dùng xanh chính 30 giây.
- Sáu chiến lược: `fixed`, `proportional`, `fuzzy_v1`, `fuzzy_v2`, `v2_no_normalization`, `v2_no_empty_minimum`.

## Công thức tỷ lệ

`green = clamp(10, 60, 60 * own_queue / (own_queue + other_queue))`; nếu cả hai hàng chờ bằng 0 thì xanh 10 giây.

## Chỉ số

- `avg_delay_time_loss`: trung bình `timeLoss` của các chuyến hoàn tất.
- `max_vehicle_waiting_time`: `waitingTime` tích lũy lớn nhất của một xe hoàn tất.
- `max_direction_queue`: cực đại số xe dừng trên các làn của một nhóm pha chính, gồm đoạn nối ngắn sát nút giao và các làn dẫn vào phía trước, lấy mẫu mỗi bước mô phỏng (1 giây). Định nghĩa này áp dụng cho lượt chạy mới; xem lưu ý bên dưới về các kết quả cũ.
- Ghi thêm số xe hoàn tất, trung bình chờ, thời lượng mô phỏng, số xe tới nơi và còn lại.

## Ablation V2

- `v2_no_normalization`: tắt chuẩn hóa cặp, chặn riêng từng đầu vào tại 40; các phần V2 khác vẫn giữ.
- `v2_no_empty_minimum`: khi hướng đang xét trống, dùng đầu ra Mamdani thô thay vì ép 10 giây; các phần V2 khác vẫn giữ.
- Không truyền hiệu chỉnh thời gian chờ tùy chọn vì adapter hiện chỉ đưa hai số hàng chờ.

## Tệp kết quả

- `runs.csv`: số liệu từng lượt chạy.
- `summary.csv`: trung bình, độ lệch chuẩn và cực đại qua các seed hoàn tất.
- `paired_effects.csv`: chênh lệch cùng seed của V2 so với V1 và đóng góp của hai thay đổi V2.
- `experiment.json`: seed, kịch bản, bước thời gian và định nghĩa chỉ số.

Chạy hoặc tiếp tục bằng `python -m evaluation.run_controller_experiments`. Có thể lọc qua `--scenarios`, `--seeds`, `--strategies`; `--workers` chỉnh số SUMO chạy đồng thời.

## Lưu ý về số liệu hàng chờ hiện có

Các tệp kết quả đang nằm trong thư mục này được tạo trước khi sửa cách xác định làn đo. Ở mạng có đoạn nối ngắn sát nút giao, chúng chỉ phản ánh đoạn nối đó và không đại diện cho toàn bộ hàng chờ trên đường dẫn. Không dùng `max_direction_queue` trong các tệp hiện có để so sánh; các lượt chạy mới cần ghi vào một thư mục kết quả mới để tránh bị cơ chế tiếp tục thí nghiệm bỏ qua.

Lưu ý: SUMO định nghĩa `probability` của flow theo xác suất phát xe mỗi giây, và tự hiệu chỉnh khi đổi step-length. Tuy vậy bước 1 giây lượng tử hóa thời điểm xe/đèn và lấy mẫu hàng chờ thưa hơn bản 0,1 giây; mọi chiến lược trong bộ so sánh này đều dùng cùng độ phân giải 1 giây.
