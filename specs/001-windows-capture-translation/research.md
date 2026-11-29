# Nghiên cứu kỹ thuật

## Nguồn chụp Windows

**Thực tế triển khai** — Helper vẫn chạy tách tiến trình và gửi frame BGRA qua pipe cục bộ. Dùng binding Rust đã biên dịch `windows-capture` 2.0.1 cho Windows x64, vì máy triển khai thiếu MSVC và Windows SDK. Chọn cửa sổ theo `HWND` và màn hình theo số thiết bị `\\.\DISPLAYn` được kiểm tra bằng Win32. [Binding Windows Capture](https://github.com/NiiightmareXD/windows-capture)

**Thiết kế** — Dùng Windows Graphics Capture (WGC) cho cả cửa sổ và màn hình. Bộ chọn của app xác nhận mục rồi giao cho helper được đóng gói cùng PyInstaller. Chạy helper theo nhu cầu, truyền frame qua pipe cục bộ và chuyển BGRA sang PIL ở biên Python.

**Lý do** — App đang dùng ảnh desktop theo tọa độ và nhận cửa sổ theo executable. WGC mở được mục cụ thể, giữ riêng hai cửa sổ chung executable, cho nhận sự kiện đóng nguồn và cho xử lý kích thước frame thay đổi. D3D chỉ phục vụ capture. Gửi frame hợp lệ mới nhất cho OCR trên CPU. Baseline API tạo mục từ handle là Windows 10 1903. Xác minh hỗ trợ theo runtime và giữ chỉ báo chụp.

**Phương án đã so sánh** — MSS, Qt `grabWindow` và DXGI Desktop Duplication hữu dụng với ảnh desktop nhưng phần crop không cô lập cửa sổ bị che. `PrintWindow` phụ thuộc ứng dụng đích vẽ lại và có thể block. Picker của Windows cung cấp lựa chọn theo mục chụp. Bộ chọn trong app cho phép giữ cặp handle/khung tọa độ và cùng trạng thái khi chọn vùng, với xác nhận rõ ràng.

**Kiểm chứng triển khai** — Hai cửa sổ cùng exe, một cái che cái kia, phải đọc đúng ảnh mục hoặc báo tạm dừng. Đối chiếu `ContentSize`, biên DWM, client rectangle và điểm đánh dấu ở mixed DPI. Phân biệt thu nhỏ tạm thời với đóng hoặc ngắt màn hình. Với màn hình, dùng loại lớp phủ của Windows khi có. Khi hệ điều hành không hỗ trợ loại lớp phủ, đợi frame mới sau khi đã ẩn lớp phủ hoặc tạm dừng nếu không bảo đảm được. Chạy self-test và ca native trên Windows 10 22H2 và Windows 11.

[WGC và xử lý frame](https://learn.microsoft.com/en-us/windows/apps/develop/media-authoring-processing/screen-capture) · [Interop theo handle](https://learn.microsoft.com/en-us/windows/win32/api/windows.graphics.capture.interop/nn-windows-graphics-capture-interop-igraphicscaptureiteminterop) · [Frame pool free-threaded](https://learn.microsoft.com/en-us/uwp/api/windows.graphics.capture.direct3d11captureframepool.createfreethreaded) · [Loại lớp phủ khỏi capture](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwindowdisplayaffinity) · [Mẫu C++ của Microsoft](https://github.com/microsoft/Windows.UI.Composition-Win32-Samples/tree/master/cpp/ScreenCaptureforHWND)

## Firefox Translations

**Thực tế triển khai** — Dùng mô hình chính thức EN → VI v3.0 với Bergamot WebAssembly 0.4.9 và Node.js 24 trong helper CPU. Bộ nạp chỉ đọc WASM và mô hình từ tệp cục bộ. Giữ giao thức JSON theo dòng với ID batch qua stdio. Kiểm SHA-256 của cả ba tệp nén từ bản ghi Firefox Remote Settings trước khi giải nén. [Bergamot WebAssembly](https://github.com/browsermt/bergamot-translator/tree/main/wasm) · [Bản ghi mô hình EN → VI](https://firefox.settings.services.mozilla.com/v1/buckets/main/collections/translations-models-v2/records?sourceLanguage=en&targetLanguage=vi)

**Thiết kế** — Đóng gói helper CPU và bộ mô hình EN → VI `base-memory` v3.0 do Mozilla phát hành. Dịch một lần và Live chia sẻ tiến trình đã nạp. Hồ sơ mới giữ bộ dịch tại máy hiện tại làm mặc định.

**Lý do** — Mô hình chính thức dịch trực tiếp từ tiếng Anh sang tiếng Việt. Phép đối chiếu ba tệp giải nén với Firefox Remote Settings đã khớp SHA-256 của từng tệp. Bộ mô hình gồm `model.envi.intgemm.alphas.bin`, `vocab.envi.spm` và `lex.50.50.envi.s2t.bin`. Dùng chung vocabulary cho đầu vào và đầu ra, cùng shortlist nhị phân và `int8shiftAlphaAll`. Tiến trình sống theo worker giữ mô hình đã nạp, nhận batch UTF-8 qua stdio và cách ly lỗi native khỏi Qt.

**Phương án đã so sánh** — Bản native x64 từ Bergamot v0.6.0, revision `eea6e5a80aa4ddd86d9cc35ce9a65b79aa3ab96d`, cần MSVC, các submodule của Mozilla và kiểm bộ lệnh CPU. WebAssembly dùng Node.js với các tệp đã ghim. CTranslate2/OPUS-MT tiếp tục phục vụ cấu hình cũ với mô hình và định danh riêng.

**Kiểm chứng triển khai** — Kiểm helper trong gói Windows và nguồn mô hình đã xác minh. Kiểm thứ tự batch, dấu tiếng Việt, từ điển, timeout, crash và hủy kết quả cũ. Đo thời gian nạp, p95 khi đã nạp và RAM trên cùng tập câu với OPUS-MT. Mốc đánh giá hiện có là 400 ms cho Live và 500 ms với vùng khoảng 50 từ. [Kết quả chạy trên Windows](acceptance.md#đối-chiếu-firefox-và-opus-mt)

[Revision được Firefox ghim](https://searchfox.org/firefox-main/source/toolkit/components/translations/bergamot-translator/moz.yaml) · [Registry Mozilla](https://storage.googleapis.com/moz-fx-translations-data--303e-prod-translations-data/db/models.json) · [Bản ghi mô hình EN → VI](https://firefox.settings.services.mozilla.com/v1/buckets/main/collections/translations-models-v2/records?sourceLanguage=en&targetLanguage=vi) · [Định dạng mô hình](https://github.com/mozilla/firefox-translations-models#model-types) · [MPL-2.0](https://www.mozilla.org/en-US/MPL/2.0/) · [Mốc độ trễ của repo](../../docs/superpowers/reports/2026-11-17-phase0-results.md)

## Google Dịch

**Quyết định** — Cloud Translation Basic v2, NMT mặc định, REST JSON. Tái sử dụng phần HTTP nền của app và kho khóa DPAPI. Khóa do người dùng cấp, gửi qua tiêu đề `X-Goog-Api-Key`. App gửi request tới một host đã định khi Google đã được chọn.

**Lý do** — Basic hỗ trợ khóa API, bản dịch văn bản EN → VI và batch. Hợp đồng có thể xác minh payload đến Google độc lập với phần OCR. Yêu cầu tách khỏi LLM ngữ cảnh và tránh gửi ảnh hoặc thông tin của nguồn. Giao diện chỉ rõ trạng thái trực tuyến.

**Phương án đã so sánh** — Advanced v3 phù hợp khi cần IAM hoặc tính năng dịch tài liệu, ngoài nhu cầu batch chữ OCR ở đây. Trang dịch công khai và API không chính thức thiếu hợp đồng ổn định cho gói Windows.

**Kiểm chứng triển khai** — Chia batch theo giới hạn tài liệu, xác minh thứ tự kết quả, giới hạn thời gian nhận phản hồi và ánh xạ lỗi xác thực/quota/mạng. HTTP mock kiểm dữ liệu gửi, chuyển hướng và trường hợp người dùng đổi sang bộ tại máy. Nghiệm thu thật dùng khóa dự án thử của người kiểm thử.

[Basic v2 REST](https://docs.cloud.google.com/translate/docs/reference/rest/v2/translate) · [EN và VI](https://docs.cloud.google.com/translate/docs/languages) · [Header xác thực](https://docs.cloud.google.com/docs/authentication/rest#api-keys)

## Hy-MT

**Quyết định** — Dùng `Hy-MT2-1.8B-Q4_K_M.gguf` chính thức của Tencent, tải theo yêu cầu và xác minh SHA-256. Dùng bản CPU x64 của `llama-server`, lấy `b12359` trong phép thử hiện có làm bản đối chiếu đầu tiên. Tiến trình app quản lý chạy trên loopback. Sau khi tải, người dùng có thể chọn chạy riêng cho dịch một lần hoặc Live.

**Lý do** — Đã có thử nghiệm Windows trên i5-10300H. Trong các câu phân định được chất lượng, Hy-MT2 được chọn 24/33, và trung bình khoảng 1,63 giây mỗi câu trên mẫu đã đo. Cấu hình Live được lưu riêng để tốc độ của Hy-MT không thay đổi hành vi dịch nền mặc định.

**Phương án đã so sánh** — Transformers/PyTorch thêm runtime lớn cho gói Windows. Ollama cài riêng làm tăng yêu cầu cài đặt và làm vòng đời tiến trình phụ thuộc bên ngoài. `llama-server` dùng mô hình đã cài, ràng buộc loopback và quản lý từ app giữ được đường chạy offline.

**Kiểm chứng triển khai** — Dùng template và hướng dẫn dịch từ model card, chốt digest tệp thực trong manifest. Tencent công bố SHA-256 của GGUF hiện xét là `dc5f44fcf1fa496ee7ad725982c0c8c553a4de00259b53af84c4b89fb0c06699`. Kiểm 10 câu khi ngắt mạng, thời gian chờ nạp và dừng tiến trình. GGUF Apache-2.0, kèm thông báo giấy phép cho runtime và mô hình theo bản phân phối.

[GGUF và digest từ Tencent](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF/blob/main/Hy-MT2-1.8B-Q4_K_M.gguf) · [llama-server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) · [Thử nghiệm của repo](../../docs/superpowers/reports/2026-11-24-hy-mt2-windows-spike.md)

## Nối vào pipeline hiện có

**Quyết định** — Dùng lại palette, lớp phủ theo hộp OCR, worker Live và kho mô hình. Mở rộng profile theo hai chế độ, tách lỗi nạp bộ dịch khỏi sẵn sàng OCR và chỉ nhận kết quả còn đúng phiên. Giữ Windows OCR cho Live và RapidOCR PP-OCRv6 Small cho một lần khi được chọn. Đóng tất cả helper theo một hạn chung khi thoát.

**Lý do** — Bản hiện hành đã có Qt/đóng gói, xử lý cấu hình và cache. Tuy nhiên controller có thể đổi game theo foreground và pipeline khởi tạo model mặc định ngay. Tách lựa chọn đã xác nhận và sẵn sàng theo từng bộ dịch tránh tự đổi mục chụp hoặc làm bộ đã cài phải chờ tải model khác.

**Phương án đã so sánh** — Viết lại GUI hoặc OCR tăng hồi quy. Dùng cache chung cho các engine khiến kết quả của bộ cũ bị gắn nhãn mới. Chỉ dùng ID công việc thiếu bằng chứng vị trí và phiên nguồn để nhận các kết quả tới muộn.

**Kiểm chứng triển khai** — Chạy hồi quy hiện có, thêm mô phỏng đổi nguồn/phạm vi/bộ dịch giữa chừng và một ngân sách thoát theo SC-001, rồi nghiệm thu theo [quickstart.md](quickstart.md). Mốc OCR ảnh giả lập là bằng chứng tham chiếu, tiếp tục đo đủ ba nhóm ảnh theo SC-003. Kết quả của một phép thử nền không là bằng chứng cho tích hợp mới.
