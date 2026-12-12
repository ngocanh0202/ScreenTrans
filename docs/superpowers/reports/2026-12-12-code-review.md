# Rà soát Live, OCR và giao diện Windows/Android — 12/12/2026

## Lỗi tái hiện và đã sửa

- Windows từng truyền mã hồ sơ mặc định vào đường tìm cửa sổ game khi đổi kiểu hiển thị. Test tái hiện mất toàn bộ vùng Live. Khi đổi kiểu, Live giờ giữ màn hình hiện tại, kể cả khi con trỏ đã sang màn hình khác.
- Windows làm mất chiều cao dòng OCR khi gửi bản dịch tăng dần theo từng câu. Snapshot Live giờ giữ giá trị ở cả đoạn tên và đoạn dịch.
- Cả hai nền tảng từng giữ màu tạm khi nội dung và vị trí khối đứng yên. Live giờ cập nhật lớp phủ nếu lượt OCR sau lấy được màu mới, đồng thời dùng lại bản dịch đang hiển thị.
- Công cụ chrF từng cho phép trộn câu có tham chiếu với danh sách câu bổ sung. CLI giờ bác bỏ tổ hợp này trước khi nạp model.
- APK benchmark PaddleOCR thiếu thư viện AndroidX Test và model OCR. Build instrumentation giờ lấy model từ cùng thư mục asset với app, và cấu hình cùng giới hạn detector 1.280 px, bốn luồng.
- Beam Android bỏ token có logit không hữu hạn khi chọn ứng viên. Phần chuẩn hóa cũng áp dụng cùng điều kiện để một logit `NaN` không làm hỏng thứ hạng của các token còn lại.
- Test hàng đợi Windows giờ giữ job dịch đang chạy bằng một tín hiệu cho đến khi đã nộp các job chờ. Bài test còn kiểm tra đúng tình huống hai job Live tranh cùng một ô chờ, kể cả khi máy chạy chậm.

## Đối chiếu theo luồng

| Luồng | Windows | Android |
| --- | --- | --- |
| Capture và khởi động Live | WGC giữ frame cuối, chụp snapshot để thoát trạng thái bị chặn. Worker chuẩn bị bộ dịch theo chế độ và báo bước tải. | Capture qua MediaProjection. Controller hiện bước tải và chuyển yêu cầu đang chờ qua engine khi sẵn sàng. |
| Kiểu Giống game | Live và phủ toàn màn hình dùng hồ sơ game. Nền đặc. | Live và phủ toàn màn hình dùng hồ sơ game. Nền Giống game alpha 0,8. |
| Thẻ kết quả dịch vùng | Giao diện thẻ app, có thao tác. | Giao diện thẻ app, có thao tác. |
| Nhớ màu Live | Nhớ theo ô và tìm mẫu gần nhất của vùng khi đọc màu hụt. | Nhớ theo ô, dùng mẫu gần nhất lưu trực tiếp theo vùng. |
| Độ nhận diện OCR | Có các mức cố định và Tự động cho WinRT. PP-OCRv6 dùng lượt gốc ở chế độ Tự động. | Có các mức cố định cho PaddleOCR và ML Kit. Chế độ đọc lại tự động cần số đo trên thiết bị. |
| Dịch Marian | CT2 beam 2. | Chuyển từ greedy sang ONNX beam 2. Golden so sánh token với Python trên model export đã chạy. |
| Phân tích game | Có giao diện và lưu ngữ cảnh phân tích. | Chưa có giao diện tương ứng. Việc port thuộc phạm vi riêng của thiết kế. |

Hai bộ lấy màu hiện dùng hình chữ nhật chiếu lên màn hình cho khung chữ nghiêng. Với dòng nghiêng mạnh, hình chữ nhật này có thể chứa thêm màu ngoài khung chữ. Fixture màu chung hiện kiểm tra nền đặc, gradient, hoa văn, nền trong, nhiễu và tương phản thấp.

Đợt rà bao phủ các luồng capture, worker/engine, Live, cấu hình và hiển thị có liên quan đến thiết kế, cùng fixture dùng chung và phần giải mã. Các phép đo thực địa còn thiếu là WGC trên game đứng yên, lớp phủ Android trên thiết bị, OCR trên ảnh game thật và độ trễ ONNX trên thiết bị Android. Báo cáo độ chính xác ghi lệnh và dữ liệu đã đo.

Test cục bộ `test_greedy_matches_transformers` của model export đạt chrF trung bình 68,98 so với ngưỡng 90. Chạy lại cùng dữ liệu và môi trường bằng bản Python tham chiếu ở HEAD ban đầu cho đúng cùng điểm. Golden Kotlin so với Python trên cùng ONNX export chạy qua cho cả greedy và beam.

Lượt kiểm tra Android cuối qua 366 test JVM và build được cả APK debug lẫn APK instrumentation. Bài kiểm tra cạnh tranh giữa Live OCR và dịch từng trượt thời hạn ở một lượt chạy song song, sau đó qua khi chạy lại toàn bộ suite.

Lượt chạy toàn bộ suite Windows ghi nhận 815 test qua và 9 test bỏ qua. Với các sửa đổi cuối, nhóm ngoài `test_app.py` qua 704 test và bỏ qua 9, còn nhóm ứng dụng qua 108 test với bốn biến thể self-test đã được kiểm tra trong lượt chạy toàn bộ.
