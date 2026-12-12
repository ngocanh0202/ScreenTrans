# Live, Giống game và độ chính xác — Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to work through these tasks. Check boxes after verification.

**Goal** — Hoàn tất thiết kế Live ngày 03/12 trên Windows và Android.

**Architecture** — Giữ luồng chuẩn bị worker đã triển khai. Dùng fixture chung cho lấy màu và đo ứng viên OCR/beam trước khi đổi mặc định.

**Tech Stack** — Python, PySide6, WinRT OCR, CTranslate2, Kotlin, PaddleOCR, ML Kit, ONNX Runtime.

**Spec** — [Thiết kế ngày 03/12](../specs/2026-12-03-live-start-game-style-accuracy-design.md)

## Ràng buộc

- Giữ các thay đổi đang có trong workspace và kiểm tra từ entry point thật.
- Dùng Python làm chuẩn cho fixture màu. Windows dùng nền đặc, Android tối đa 0,8.
- Giữ model dịch mặc định. Chọn thiết lập OCR/beam dựa trên điểm và độ trễ.
- Ảnh game thật chỉ đọc cục bộ. Ghi rõ kết quả dùng ảnh tổng hợp.

## Kiểm tra trọng tâm

Kiểm tra frame cuối khi màn hình đứng yên, nguồn tạm dừng, đọc nhầm màu vùng khác, OCR đọc rỗng và chế độ phóng cố định đã lưu.

## Các bước

### 1. Khởi động Live

- [x] Đối chiếu các commit phần 1 với [plan đã có](2026-12-03-part1-live-start-loading.md). Giữ luồng prepare và snapshot hiện tại.
- [x] Xác minh lại suite Windows, kể cả test dao động trạng thái nguồn và test đọc snapshot khi màn hình đứng yên. Chạy lại theo nhóm sau các sửa đổi cuối.

### 2. Giống game

- [x] Đối chiếu bộ mẫu trong `shared/fixtures/live_style` qua Python và `:app-core:test`.
- [x] Kiểm tra `TrayApp.set_style` bằng test đổi kiểu trên màn hình mặc định. Lưu màn hình đang Live qua lần khởi động lại, kể cả khi con trỏ chuyển màn hình.
- [x] Kiểm tra `Pipeline.iter_sentences` giữ `Segment.line_height` qua mọi snapshot. Chạy `test_live_parts.py`, `test_live_controller.py`, `test_live_style.py` và test vòng lưu của Settings.
- [x] Tái hiện lớp phủ giữ màu tạm dù lượt OCR sau đã tìm được màu game. Dùng màu trong điều kiện vẽ lại và giữ bản dịch hiện có.

### 3. OCR và dịch

- [x] Chạy WinRT và PP-OCRv6 trên bộ 70 ảnh. Xuất PNG/TXT cho Android và ghi CER, p50, p95. Bật ứng viên 16 px cho WinRT và giữ lượt đọc gốc ở PP-OCRv6.
- [x] Thêm độ phóng cố định cho PaddleOCR và ML Kit trên Android, dùng lại lựa chọn trong Live và Dịch một lần.
- [x] Build và kiểm tra APK instrumentation chứa model OCR của app. Theo lựa chọn của người dùng, lượt này dùng số đo Windows.
- [x] Đo chrF và độ trễ với beam 1–4 trên CT2 tùy biến và model mặc định.
- [x] Sinh fixture greedy và beam bằng `python -m models.onnx_ref golden`. So sánh token đầu ra qua `:mt-core:test` với ONNX Marian thật.

### 4. Rà code

- [x] Ghi lỗi sửa được, điểm lệch và giới hạn vào [báo cáo rà soát](../reports/2026-12-12-code-review.md) và [báo cáo độ chính xác](../reports/2026-12-12-accuracy.md).
- [x] Rà độc lập qua Superpowers và sửa hai lỗi vẽ lại màu. Ghi giới hạn xác minh vào báo cáo.
