# Implementation Plan: Giao diện và dịch màn hình ScreenTrans Windows

**Branch**: `main` | **Date**: 2026-11-29 | **Spec**: [spec.md](spec.md)

**Input**: [Đặc tả nguồn chụp, lớp phủ, OCR và bộ dịch](spec.md)  
**Feature directory**: `001-windows-capture-translation`

## Summary

Hoàn thiện nguồn chụp do người dùng chọn và bộ dịch riêng cho một lần/Live. Giữ giao diện cam–than, hai chế độ căn lớp phủ, cỡ chữ theo OCR và PP-OCRv6 của bản Windows hiện tại. Phần chụp bổ sung Windows Graphics Capture cho đúng cửa sổ hoặc màn hình, chuyển khung vào pipeline OCR và lớp phủ đang có. Phần dịch bổ sung Firefox Translations và Hy-MT chạy tại máy cùng Google Cloud Translation Basic bật theo lựa chọn người dùng.

| Đặc tả | Nền hiện tại | Công việc còn lại |
|---|---|---|
| FR-001–003, FR-013 | Giao diện cam–than, nút X ẩn vào khay, nút Thoát và phím tắt đã có. | Đặt nhóm nguồn/phạm vi đúng thứ tự, hiện đúng trạng thái khi mở lại, áp hạn thoát chung với các tiến trình mới. |
| FR-004–006 | Capture vùng qua ảnh desktop. Live có vùng tương đối theo cửa sổ game và màn hình suy ra từ game/con trỏ. | Chọn mục đích danh, cô lập ảnh nguồn, theo dõi vòng đời và thay đổi hình học, áp dụng vùng/toàn bộ cho cả hai chế độ. |
| FR-007–008 | RapidOCR 3.10.0 dùng PP-OCRv6 Small và có dự phòng Windows OCR. Live dùng Windows OCR. Đã đo 30 ảnh vùng giả lập. | Đối chiếu nhãn với phiên bản thực chạy và đo đủ mẫu vùng, cửa sổ, toàn màn hình theo SC-003. |
| FR-009–011 | Bộ dịch tại máy và các engine hiện hành có bộ chọn, DPAPI, cache và worker. | Thêm ba adapter, lưu lựa chọn theo chế độ, phân biệt sẵn sàng, xác thực, cache và quyền gửi văn bản. |
| FR-012 | Cả một lần và Live đã dùng cơ chế căn lớp phủ theo chữ gốc, có thu nhỏ và cuộn trong khung. | Gắn lớp phủ với hình học của nguồn chụp đã chọn và loại kết quả đã lệch sau thay đổi nguồn hoặc hình học. |

Bản Windows hiện tại đã qua 769 kiểm thử `not local`, 8 ca lớp phủ với phông Windows và tự kiểm tra trên bản đóng gói. Dùng làm mốc hồi quy. Những kết quả này chưa bao gồm các ca nghiệm thu cho bộ chọn nguồn và bộ dịch mới.

## Technical Context

**Language/Version**: Python 3.11, PySide6 và PyInstaller. Helper chụp dùng binding native Windows x64. Helper Firefox dùng Bergamot WebAssembly trên Node.js 24.  
**Primary Dependencies**: Windows Graphics Capture qua `windows-capture` 2.0.1, Windows OCR, RapidOCR 3.10.0/PP-OCRv6 Small, CTranslate2, Bergamot WebAssembly 0.4.9 với mô hình Mozilla EN → VI v3.0, Google Cloud Translation v2 và llama.cpp CPU. Tham chiếu [nghiên cứu](research.md) cho gói và cách phân phối.  
**Storage**: Dùng hồ sơ JSON, cache SQLite, kho khóa DPAPI và kho mô hình có xác minh SHA-256 hiện có. Handle nguồn và frame ở bộ nhớ trong phiên.  
**Testing**: pytest/pytest-qt, adapter và HTTP giả, self-test PyInstaller, walkthrough nguồn chụp Windows thật và đo OCR.  
**Target Platform**: Windows x64, kiểm thử chính trên Windows 10 22H2 và Windows 11. Interop WGC cần kiểm tra khả năng tại runtime, với API tạo mục từ handle có từ Windows 10 1903. Android dùng làm tham chiếu hành vi. [Microsoft](https://learn.microsoft.com/en-us/windows/win32/api/windows.graphics.capture.interop/nf-windows-graphics-capture-interop-igraphicscaptureiteminterop-createforwindow)  
**Project Type**: Ứng dụng desktop trong monorepo ScreenTrans.  
**Performance Goals**: Mở lại/ẩn qua khay trong 2 giây và thoát trong 5 giây theo SC-001. Đo thời gian chọn nguồn, CER/trung vị/p95 và số thay đổi chữ Live đúng theo SC-002–004. Caption Live và giao diện vẫn cập nhật khi dịch đang chờ phản hồi.  
**Constraints**: OCR và bộ dịch tại máy chạy bằng CPU. D3D11 phục vụ thu ảnh của Windows. Giữ offline mặc định và sự lựa chọn rõ ràng trước khi gửi văn bản ra ngoài. Giữ hành vi phím tắt, hồ sơ, bản sửa và engine cũ. Chuẩn bị mô hình lớn theo yêu cầu.  
**Scale/Scope**: Một nguồn xác nhận cho phiên hiện hành, hai phạm vi, hai chế độ dịch, ba bộ dịch mới. Bản dịch Anh → Việt. Chụp và triển khai chỉ cho Windows.

## Constitution Check

*GATE: Rà trước nghiên cứu và sau thiết kế.*

| Cổng | Kết quả |
|---|---|
| Hiến chương dự án | [.specify/memory/constitution.md](../../.specify/memory/constitution.md) đang là mẫu, chưa có điều khoản dự án được phê chuẩn để đánh giá. |
| Ràng buộc repo trước thiết kế | Kế hoạch áp dụng mặc định offline, OCR/dịch trên CPU, giữ dữ liệu và hồ sơ hiện có theo [AGENT.md](../../AGENT.md). Google là lựa chọn trực tuyến được yêu cầu trong FR-009–011. |
| Sau thiết kế | Đạt ở mức kế hoạch. Dùng lại pipeline, layout, kho khóa và manifest, với biên chụp và dịch có hợp đồng kiểm thử. Kiểm tra tương thích gói WGC/Bergamot, quyền chụp và nghiệm thu trên máy thật là việc triển khai. |

## Project Structure

### Documentation (this feature)

```text
specs/001-windows-capture-translation/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
└── contracts/
    ├── capture-session.md
    ├── desktop-flow.md
    └── translation-providers.md
```

### Source Code (repository root)

```text
windows/
├── app/
│   ├── main.py                  điều phối phiên, nguồn và vòng đời của cửa sổ
│   ├── capture.py               adapter Python cho chụp, giữ lối gọi CLI cũ
│   ├── gui/                     bộ chọn, trạng thái, giao diện và lớp phủ hiện có
│   ├── live/                    giữ điều phối OCR Live, nhận frame từ nguồn đã chọn
│   ├── profiles.py              cấu hình bộ dịch theo chế độ, đọc hồ sơ cũ
│   ├── pipeline.py              kết quả và cache theo bộ dịch thực tế
│   ├── models.py                kiểm tra và cài mô hình theo yêu cầu
│   └── translate/               adapter và quản lý runtime dịch
├── app/wgc_worker.py            helper WGC dùng binding Windows x64
├── native/bergamot/             helper WebAssembly và lockfile của Bergamot
├── tests/                       kiểm thử hành vi, tương thích và hồi quy
└── screentrans.spec             gói runtime Windows
.github/workflows/build-windows.yml
```

**Structure Decision**: Mở rộng app Windows hiện có. Tách helper chụp ở biên Windows để giữ Qt và Python khỏi quản lý COM/D3D trực tiếp. Tái sử dụng định danh, cấu hình và bố cục hiện có khi không cần đổi hợp đồng. Thay đổi định dạng model theo hướng đọc được bản hiện hành, không đòi cập nhật đồng thời Android.

## Implementation Order

1. **Ghi nhận mốc và thử đường chụp P1**. Xác nhận helper WGC trên Windows 10/11 với hai cửa sổ cùng executable, nguồn bị che, mixed DPI, thu nhỏ và màn hình ngắt kết nối.
2. **Hoàn thiện phiên chụp P1**. Gắn bộ chọn và luồng phím tắt vào controller một nguồn. Lấy frame từ đúng nguồn, dùng hình học mới cho Live, vô hiệu kết quả cũ, giữ X/khay và hạn thoát toàn cục. Dùng lại lớp phủ và palette đã có.
3. **Hoàn thiện cấu hình bộ dịch P2**. Bổ sung cấu hình độc lập theo chế độ, trạng thái và namespace cache. Kiểm tra tương thích hồ sơ và luồng pipeline dù bộ khác chưa cài.
4. **Nối ba adapter P2**. Kiểm tra Google qua HTTP mock và dự án thử. Chứng minh Firefox và Hy-MT dịch được trên Windows x64 khi ngắt mạng. Cho chọn Hy-MT riêng ở cả hai chế độ sau khi tải từ Quản lý model ngoại tuyến.
5. **Đóng gói và nghiệm thu**. Chốt bản Windows có helper/runtime phát hành, chạy kiểm thử tự động, đối chiếu SC-001–006 và bổ sung phép đo OCR trên ảnh cửa sổ/toàn màn hình.

Hợp đồng và ca nghiệm thu nằm trong [contracts/](contracts/) và [quickstart.md](quickstart.md). Danh sách công việc chi tiết được tạo ở bước `$speckit-tasks`.
