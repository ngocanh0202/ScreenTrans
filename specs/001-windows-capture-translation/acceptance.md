# Nghiệm thu ScreenTrans Windows

Máy kiểm thử dùng Windows x64 build 26200. Bản đóng gói thử nằm trong `windows/dist/capture-translation/ScreenTrans/`. Self-test exe xác nhận Windows OCR, PP-OCRv6, helper WGC, mô hình Firefox và bộ chạy llama.cpp trong gói. Bộ hồi quy `not local` có 789 ca đạt. Bốn ca bổ sung về lỗi helper và dấu xác minh mô hình đã qua trong lượt kiểm tra bộ dịch ngoại tuyến. [Cách chạy lại](quickstart.md)

| Tiêu chí | Bằng chứng trên máy hiện tại | Cần kiểm trên môi trường bổ sung |
|---|---|---|
| SC-001 | Qt offscreen chạy 10 lượt X/mở khay và 10 lượt thoát, trong đó 5 lượt có việc Live. Kiểm thêm đường thoát từ menu khay, hạn chung và dọn lớp phủ. | Thời gian thao tác trong khay hệ thống ở các máy nghiệm thu. |
| SC-002 | Ma trận 8 tổ hợp qua backend kiểm thử. WGC trên Windows thật đọc đúng hai cửa sổ cùng tiến trình dù một cửa sổ bị che. Kiểm cả token hết hiệu lực, đóng lặp và kết quả cũ sau đổi hình học. | 10 người lần đầu sử dụng, hai màn hình khác DPI, ngắt kết nối màn hình và ma trận ảnh đối chứng trên máy thật. |
| SC-003 | So sánh Windows OCR, PP-OCRv4 và PP-OCRv6 Small trên 30 ảnh tổng hợp chia đều cho ba kích thước. Kiểm RapidOCR trong gói và chuyển dự phòng qua kiểm thử ứng dụng. [Báo cáo đo](../../docs/superpowers/reports/windows-capture-ocr-results.md) | Đối chiếu thêm ảnh chữ trong game thực tế. |
| SC-004 | Firefox và Hy-MT đều dịch 10/10 câu thử bằng mô hình thật. Firefox trả đủ 5 lượt yêu cầu sau khi đã nạp mô hình. Google kiểm thứ tự, tham số và lỗi bằng HTTP giả. | Ca Google với API key của dự án thử và kiểm dịch theo thay đổi chữ Live trên exe. |
| SC-005 | Firefox chỉ đọc tệp cục bộ. Hy-MT chạy CPU trên loopback. 10 yêu cầu Google giả chỉ chứa chữ OCR và thông số dịch, khóa nằm trong header. | Lặp ca offline sau khi ngắt kết nối bên ngoài và ca Google trên dự án thử. |
| SC-006 | Kiểm thử layout Windows giữ tọa độ gốc, hướng chữ, cỡ 100% và trường hợp bản dịch dài. Kiểm việc bỏ kết quả tới muộn và gỡ lớp phủ sau đổi hình học. | Đủ 16 tổ hợp lớp phủ với nguồn chụp thực qua hai chế độ bản dịch dài ở 100% và 150%. |

Chụp dùng Windows Graphics Capture qua binding Windows x64 đã ghim. Firefox dùng cùng mô hình EN → VI v3.0 do Mozilla phát hành với Bergamot WebAssembly và Node.js trong tiến trình cục bộ. [Quyết định kỹ thuật](research.md)

## Đối chiếu Firefox và OPUS-MT

Đo cùng 10 câu ngắn trên cùng máy. Thời gian lần đầu bao gồm nạp bộ chạy và dịch một câu khởi động. RAM là đỉnh working set của tiến trình Node chạy Firefox hoặc tiến trình Python bọc OPUS-MT, tách khỏi RAM của giao diện ScreenTrans.

| Bộ dịch | Lần đầu | Trung vị khi đã nạp | p95 khi đã nạp | RAM đỉnh |
|---|---:|---:|---:|---:|
| Firefox Translations | 944 ms | 45 ms | 52 ms | 431 MiB |
| OPUS-MT Windows 2026-11-24 | 3.847 ms | 57 ms | 70 ms | 212 MiB |

Cả hai trả tiếng Việt cho 10 câu. Firefox giữ được hành động mở cổng và chi tiết màu chìa khóa trong mẫu. Cụm vị trí của chìa khóa vẫn diễn đạt chưa chính xác. Mẫu ngắn này chưa đủ để kết luận chất lượng trên thoại game dài.

Ba việc còn mở là T021, T039 và T042. Nghiệm thu đủ bộ tiêu chí cần Windows 10 22H2, nhiều màn hình khác DPI, nhóm người dùng thử lần đầu và một dự án Google Cloud có API key hợp lệ. [Checklist triển khai](tasks.md)
