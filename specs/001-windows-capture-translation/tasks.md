# Tasks: Giao diện và dịch màn hình ScreenTrans Windows

**Thiết kế** · [Đặc tả](spec.md) · [Kế hoạch](plan.md) · [Nghiên cứu](research.md) · [Mô hình dữ liệu](data-model.md) · [Hợp đồng](contracts/) · [Hướng dẫn nghiệm thu](quickstart.md)

**Phạm vi** · Bổ sung vào app Windows đang có. Dùng lại bảng màu cam–than, hành vi khay, lớp phủ chữ và RapidOCR 3.10.0 với PP-OCRv6 Small. Windows OCR tiếp tục mặc định cho Live.

**Cách đọc** · Đường dẫn mã nguồn tính từ gốc repo. `[P]` đánh dấu các việc có thể chạy song song sau khi đủ điều kiện ở phần phụ thuộc. `[USn]` trỏ tới user story trong spec. Các việc kiểm thử bám theo Independent Test và SC-001–006. Với bài kiểm thử hồi quy đã có, mở rộng ca còn thiếu.

## Phase 1 · Chuẩn bị

- [X] T001 [P] Ghi nhận mốc Windows hiện tại bằng `quickstart.md` mục 1. Chạy bộ `not local` và `--self-test` qua `windows/app/__main__.py`. Ghi cấu hình, phiên bản OCR và kết quả để đối chiếu khi nghiệm thu.

Mốc Windows x64 build 26200, Qt offscreen và RapidOCR 3.10.0. `not local` có 769 ca đạt và 22 ca bỏ qua. Self-test đạt với Windows OCR tiếng Anh, PP-OCRv6 Small và CTranslate2 4.9.1.
- [X] T002 [P] Ghim binding WGC Windows x64 trong `windows/requirements.txt`, khóa Bergamot WebAssembly trong `windows/native/bergamot/package-lock.json` và thêm bước chuẩn bị runtime trong `.github/workflows/build-windows.yml`.

## Phase 2 · Nền dùng chung

- [X] T003 [P] Tạo cơ chế quản lý tiến trình con trong `windows/app/process_lifecycle.py` cho helper chụp và bộ dịch native. Dùng cùng hạn chót đơn điệu do app truyền vào để ngừng nhận việc, đóng IPC, đợi kết thúc và xử lý tiến trình không phản hồi. Dọn tài nguyên an toàn khi đóng lặp hoặc khởi động lỗi.
- [X] T004 [P] Định nghĩa trạng thái phiên, chuyển trạng thái một lần/Live, phiếu công việc và phép kiểm kết quả còn hiệu lực trong `windows/app/screen_session.py`. Nối bộ chọn, worker và lớp phủ vào các mốc phiên này ở US2 và US4. [data-model.md · Phiên.session_id, Phiên.revision, Phiên.nguồn đã xác nhận, Phiên.phạm vi, Phiên.chế độ, Phiên.hồ sơ đang dùng, Phiên.lựa chọn OCR, Phiên.lựa chọn bộ dịch, Phiên.trạng thái, Phiếu công việc.ID công việc, Phiếu công việc.ID nguồn, Phiếu công việc.phiên bản hình học, Phiếu công việc.phiên bản phiên, Phiếu công việc.ID bộ dịch, Phiếu công việc.phiên bản bộ dịch](data-model.md#phiên-dịch-và-vòng-đời-tác-vụ)

## Phase 3 · US1 · Đóng về khay hoặc thoát hẳn (P1)

**Mục tiêu** · Giao diện đúng thứ tự, dễ dùng bằng bàn phím. X và Alt+F4 ẩn app. **Thoát** dọn tác vụ và kết thúc tiến trình. FR-001–003, FR-013.

**Kiểm tra độc lập** · Dùng Live hiện tại hoặc phiên Live giả lập. Thử X, Alt+F4, biểu tượng và lệnh mở từ khay. Kiểm tra nguồn, bộ dịch, Live và phím tắt còn hoạt động. Thoát từ cả hai vị trí khi có tác vụ đang chạy. Đo mốc SC-001 và kiểm tra Tab/Enter cùng palette. [Hợp đồng giao diện](contracts/desktop-flow.md)

### Kiểm thử

- [X] T005 [P] [US1] Bổ sung ca hợp đồng giao diện cho thứ tự nhóm, tên truy cập được, Tab/Enter, focus, nút Thoát tách biệt và vai trò màu tương tác/trạng thái trong `windows/tests/test_main_window.py` và `windows/tests/test_settings_dialog.py`.
- [X] T006 [P] [US1] Bổ sung ca X/Alt+F4, mở từ khay giữ trạng thái, phím tắt khi ẩn và Thoát qua hai điểm vào trong `windows/tests/test_app.py`. Dùng worker và helper giả chạy chậm để kiểm một hạn chung, dọn lớp phủ, khay và phím tắt.

### Triển khai

- [X] T007 [US1] Sắp lại trạng thái, vị trí nhóm nguồn/phạm vi, thao tác dịch, nhóm OCR/bộ dịch và hàng Cài đặt/Thoát trong `windows/app/gui/main_window.py`. Dùng palette hiện có trong `windows/app/gui/theme.py` và `windows/app/gui/settings_dialog.py`, bổ sung nhãn và focus còn thiếu theo FR-001/FR-013.
- [X] T008 [US1] Giữ trạng thái khi X/Alt+F4 và khi mở lại từ khay. Gom hai hành động **Thoát** về cùng đường dọn phiên, worker, helper, lớp phủ, phím tắt và biểu tượng với hạn 5 giây, dùng T003 trong `windows/app/main.py` và `windows/app/gui/worker.py`.
- [X] T009 [US1] Chạy ca thoát/khay và điều hướng của `specs/001-windows-capture-translation/quickstart.md` mục 2 từ app Windows. Ghi đủ 10 lượt ẩn/mở và 10 lượt thoát, ít nhất 5 lượt đang xử lý, theo SC-001.

## Phase 4 · US2 · Chọn nguồn chụp và phạm vi dịch (P1)

**Mục tiêu** · Giữ đúng cửa sổ hoặc màn hình đã chọn, áp dụng cả hai phạm vi cho dịch một lần và Live, đặt bản dịch lên đúng chữ tiếng Anh. FR-004–006, FR-012.

**Kiểm tra độc lập** · Dùng bộ dịch offline hiện tại và chữ đối chứng cho tám tổ hợp nguồn × phạm vi × chế độ cùng bốn ca đổi tiêu điểm, vị trí, kích thước hoặc DPI. Đọc chữ ngoài phạm vi 0 lần. Kiểm tra hai lựa chọn bản dịch dài ở 100% và 150%, cửa sổ thu nhỏ/khôi phục/đóng và màn hình ngắt kết nối theo SC-002/SC-006. [Hợp đồng phiên chụp](contracts/capture-session.md) · [Hợp đồng giao diện](contracts/desktop-flow.md)

### Kiểm thử

- [X] T010 [P] [US2] Viết bộ kiểm hợp đồng IPC với transport giả trong `windows/tests/test_capture_session.py`. Cố định thông điệp liệt kê/mở/đọc/đóng có phiên bản, kiểm token hết hạn, đọc có deadline, BGRA8 và stride, thiếu frame, resize, hình học hết hạn, nguồn hết hiệu lực và đóng lặp. Các thông điệp của bài kiểm là cơ sở chung cho T013 và T015.
- [X] T011 [P] [US2] Bổ sung ca UI và controller bằng backend giả trong `windows/tests/test_app.py`, `windows/tests/test_selector.py` và `windows/tests/test_live_controller.py`. Kiểm tám tổ hợp, việc chọn bằng nút và hotkey, hủy giữ Live cũ, đổi nguồn đợi xác nhận vùng, đổi phạm vi giữ nguồn, ảnh một lần đúng thời điểm xác nhận, trạng thái lỗi/thiếu chữ, thu nhỏ/khôi phục và loại kết quả tới muộn.
- [X] T012 [P] [US2] Bổ sung ca hình học trong `windows/tests/test_overlay.py` và `windows/tests/test_live_parts.py` cho offset vùng, gốc desktop vật lý, mixed DPI, tọa độ cũ và nguồn nhiều màn hình. Kiểm khối chữ nghiêng, hàng chữ lân cận, cỡ 100%/150%, giữ trong màn hình và cuộn đến dòng cuối ở cả hai chế độ bản dịch dài.

### Triển khai

- [X] T013 [P] [US2] Tích hợp helper Windows Graphics Capture qua binding native đã ghim trong `windows/app/wgc_worker.py`. Liệt kê cửa sổ/màn hình, loại cửa sổ của app, phát token ngắn hạn, mở đúng HWND hoặc thiết bị màn hình đã xác nhận, giữ chỉ báo chụp và phục vụ IPC T010. [data-model.md · Nguồn chụp.source_id, Nguồn chụp.kind, Nguồn chụp.label](data-model.md#nguồn-chụp)
- [X] T014 [US2] Thu khung hợp lệ mới nhất ở luồng nền trong `windows/app/wgc_worker.py`. Đối chiếu kích thước frame và biên DWM, cập nhật hình học và trạng thái nguồn. Thử hai cửa sổ cùng executable bị che trên Windows. Kiểm mixed DPI và ngắt màn hình ở T021/T042. [data-model.md · Nguồn chụp.status, Nguồn chụp.geometry_revision](data-model.md#nguồn-chụp) · [data-model.md · Khung hình.source_id, Khung hình.geometry_revision, Khung hình.dấu thời gian đơn điệu, Khung hình.kích thước nội dung theo pixel ảnh, Khung hình.ánh xạ từ pixel ảnh tới desktop vật lý, Khung hình.dữ liệu ảnh trong bộ nhớ](data-model.md#phạm-vi-dịch-và-khung-hình)
- [X] T015 [P] [US2] Thực hiện adapter nền phía Python cho giao thức T010 trong `windows/app/wgc_capture.py`, dùng T003 quản lý vòng đời. Kiểm framing, kích thước và stride, chuyển hợp lệ từ BGRA sang PIL và trả lỗi theo hợp đồng. Giữ điểm vào chụp của CLI trong `windows/app/capture.py`.
- [X] T016 [US2] Tạo bộ chọn nguồn truy cập được trong `windows/app/gui/source_picker.py`, dùng lại thao tác chọn vùng của `windows/app/gui/selector.py` trên ảnh xem trước đúng nguồn. Chỉ ghi lựa chọn sau khi xác nhận, giải phóng ảnh xem trước khi hủy và bảo toàn các vùng/vùng bỏ qua của hồ sơ. [data-model.md · Phạm vi.source_id, Phạm vi.mode, Phạm vi.các vùng chuẩn hóa theo nội dung nguồn, Vùng.bốn mép tương đối, Vùng.vùng bỏ qua](data-model.md#phạm-vi-dịch-và-khung-hình)
- [X] T017 [US2] Gắn nguồn, phạm vi và trạng thái vào `windows/app/main.py`, `windows/app/gui/main_window.py` và `windows/app/gui/hotkeys.py`. Nút/phím tắt mở bước chưa xác nhận, hiện nhãn theo loại nguồn, giữ nguồn khi đổi phạm vi, giữ phiên cũ khi hủy và báo riêng lỗi chụp, thiếu chữ và lỗi dịch. Dùng T004 để xác nhận và vô hiệu phiên khi nguồn/phạm vi đổi.
- [X] T018 [US2] Cho Live nhận frame nguồn đã xác nhận trong `windows/app/live/controller.py`, `windows/app/live/machine.py` và `windows/app/main.py`. Quy đổi vùng theo kích thước frame, gỡ lớp phủ sai hình học, tự tiếp tục khi đúng nguồn trở lại và chờ xác nhận lại khi nguồn hết hiệu lực. Dừng Live hủy lượt đang chờ và gỡ lớp phủ. Cho OCR tiếp tục đọc khi worker đang chờ bộ dịch.
- [X] T019 [US2] Chụp một frame từ đúng nguồn khi xác nhận dịch một lần, dùng toàn frame hoặc cắt vùng rồi bù offset OCR trong `windows/app/main.py`, `windows/app/gui/fullscreen.py` và `windows/app/gui/worker.py`. Phối hợp `windows/app/gui/win32.py` để loại lớp phủ khỏi ảnh màn hình cho cả Live lẫn một lần. Khi Windows chưa hỗ trợ loại lớp phủ, chỉ nhận frame sạch mới sau khi ẩn lớp phủ hoặc báo tạm dừng.
- [X] T020 [US2] Dùng hình học của frame và phiên để chuyển kết quả lên desktop, tính tọa độ logic theo từng màn hình và bỏ kết quả hoặc lớp phủ có hình học cũ trong `windows/app/gui/overlay.py`, `windows/app/gui/live_overlay.py` và `windows/app/gui/translation_layout.py`. Giữ mốc chữ gốc ở 100%, góc chữ, hai chế độ bản dịch dài và khả năng cuộn trong khung. [data-model.md · Khối OCR.chữ, Khối OCR.hình học theo ảnh nguồn, Khối OCR.góc chữ, Khối OCR.chiều cao dòng](data-model.md#phạm-vi-dịch-và-khung-hình)
- [ ] T021 [US2] Chạy ma trận nguồn/phạm vi, đối chứng lẫn chữ, đối chiếu lớp phủ và phiên mất nguồn theo `specs/001-windows-capture-translation/quickstart.md` mục 2–3. Ghi 12 ca SC-002, số đo 9/10 người mới bắt đầu trong 30 giây và đủ 16 tổ hợp SC-006.

## Phase 5 · US3 · Nhận biết và đánh giá bộ OCR (P2)

**Mục tiêu** · Nhãn phản ánh runtime, mô hình phát hiện và nhận dạng thực tế, gồm chuyển dự phòng. So sánh ba cấu hình trên cùng một bộ ảnh Windows. FR-007–008.

**Kiểm tra độc lập** · Mở app có RapidOCR rồi mô phỏng thiếu/lỗi RapidOCR. Đối chiếu nhãn thực tế và Windows OCR mặc định trong Live. Đo CER, trung vị và p95 trên ít nhất 30 ảnh đã chép chuẩn thuộc ba nhóm ảnh theo SC-003. [Hướng dẫn nghiệm thu](quickstart.md#3-lớp-phủ-và-chất-lượng-ocr)

### Kiểm thử

- [X] T022 [P] [US3] Mở rộng ca có/thiếu/lỗi RapidOCR, hiển thị bộ thực sự chạy, không có bộ khả dụng và Windows OCR mặc định cho Live trong `windows/tests/test_ocr_engines.py` và `windows/tests/test_worker.py`.
- [X] T023 [P] [US3] Chuẩn bị ảnh vùng thoại, cả cửa sổ và cả màn hình có chữ chuẩn, gồm chữ nhỏ, nghiêng và cách điệu. Lưu bộ kiểm ở `windows/tests/fixtures/capture_ocr/manifest.json` và ảnh cạnh manifest. Thêm lệnh đo CER và độ trễ với lượt khởi động và môi trường OCR riêng trong `windows/scripts/benchmark_ocr.py`. [data-model.md · Hồ sơ thử nghiệm.chữ chuẩn, Hồ sơ thử nghiệm.nhóm ảnh, Hồ sơ thử nghiệm.phần cứng, Hồ sơ thử nghiệm.phiên bản bộ OCR, Hồ sơ thử nghiệm.CER, Hồ sơ thử nghiệm.trung vị, Hồ sơ thử nghiệm.p95](data-model.md#ocr-và-bằng-chứng-nghiệm-thu)

### Triển khai

- [X] T024 [US3] Lấy thông tin bộ chạy cùng mô hình phát hiện/nhận dạng từ engine được tạo trong `windows/app/ocr/engines.py` và `windows/app/ocr/rapid.py`. Đối chiếu bản ghim trong `windows/requirements-rapidocr.txt` và giữ định danh OCR của hồ sơ. [data-model.md · Bộ OCR.định danh, Mục RapidOCR.phiên bản bộ chạy, Mục RapidOCR.mô hình phát hiện, Mục RapidOCR.mô hình nhận dạng](data-model.md#ocr-và-bằng-chứng-nghiệm-thu)
- [X] T025 [US3] Nối thông tin OCR và fallback thực tế vào trạng thái/kết quả trong `windows/app/pipeline.py`, `windows/app/gui/worker.py`, `windows/app/gui/main_window.py` và `windows/app/gui/settings_dialog.py`. Đối chiếu nhãn, phiên bản, hai mô hình và chế độ hỗ trợ trong hướng dẫn Windows ở `README.md`. [data-model.md · Bộ OCR.dự phòng, Kết quả.tên bộ OCR thực tế](data-model.md#ocr-và-bằng-chứng-nghiệm-thu)
- [X] T026 [US3] Đo Windows OCR, RapidOCR 1.4.4/PP-OCRv4 và RapidOCR 3.10.0/PP-OCRv6 Small trên cùng ít nhất 30 ảnh bằng T023. Ghi phần cứng, cỡ ảnh, lượt khởi động, phiên bản thực chạy, CER, trung vị, p95 và kết luận theo chế độ vào `docs/superpowers/reports/windows-capture-ocr-results.md`.

## Phase 6 · US4 · Chọn bộ dịch Anh → Việt (P2)

**Mục tiêu** · Firefox Translations và Google Dịch dùng được cho một lần và Live. Hy-MT dùng cho một lần. Lưu bộ dịch riêng theo chế độ, hiển thị đúng nơi xử lý và bộ thực sự trả kết quả. FR-009–011.

**Kiểm tra độc lập** · Dùng cùng văn bản OCR đối chứng cho 10/10 câu một lần theo từng bộ và 5/5 lần đổi chữ với Firefox/Google Live. Ngắt mạng để kiểm Firefox/Hy-MT sau chuẩn bị. Kiểm 10 payload Google, trạng thái thiếu cấu hình/quota/timeout, giữ lựa chọn qua lần mở app và bỏ kết quả bộ cũ khi đổi. SC-004/SC-005. [Hợp đồng bộ dịch](contracts/translation-providers.md)

### Kiểm thử

- [X] T027 [P] [US4] Bổ sung ca tương thích hồ sơ cũ, hai lựa chọn độc lập, Hy-MT chỉ một lần, trạng thái bộ dịch và cache theo engine/version thực dùng trong `windows/tests/test_profiles.py`, `windows/tests/test_pipeline.py` và `windows/tests/test_cache.py`. Kiểm lần đổi bộ khi có yêu cầu đang chờ và trường hợp bộ khác chưa cài.
- [X] T028 [P] [US4] Viết ca hợp đồng Google bằng HTTP giả trong `windows/tests/test_google_translate.py`. Kiểm opt-in, batch và thứ tự, thông báo lỗi, từ chối redirect, 10 payload chỉ chứa chữ OCR/cặp ngôn ngữ và khóa trong header, không ghi khóa hay chữ OCR vào log.
- [X] T029 [P] [US4] Viết ca hợp đồng Firefox và Hy-MT với helper/loopback giả trong `windows/tests/test_offline_translate.py`. Kiểm batch UTF-8, vị trí chuỗi rỗng, từ điển, model thiếu/hỏng, timeout, crash, thử lại và đóng tiến trình con.

### Triển khai

- [X] T030 [US4] Bổ sung đọc/ghi lựa chọn một lần và Live trong `windows/app/profiles.py` và `windows/app/config.py`, giữ tương thích `engine` cũ. Mở rộng mô tả bộ dịch và trạng thái sẵn sàng ở `windows/app/translate/base.py` theo hợp đồng. [data-model.md · Hồ sơ.one_shot_provider, Hồ sơ.live_provider, Hồ sơ.engine, Mục bộ dịch.ID, Mục bộ dịch.tên, Mục bộ dịch.chế độ hỗ trợ, Mục bộ dịch.cặp en → vi, Mục bộ dịch.loại tại máy hoặc trực tuyến, Mục bộ dịch.phiên bản mô hình, Mục bộ dịch.trạng thái sẵn sàng, Trạng thái sẵn sàng.giá trị, Trạng thái sẵn sàng.lý do, Trạng thái sẵn sàng.thao tác thử lại hoặc đổi sang bộ dịch khác](data-model.md#hồ-sơ-và-bộ-dịch)
- [X] T031 [US4] Tách việc tạo bộ dịch được chọn khỏi trạng thái cài/nạp bộ khác trong `windows/app/factory.py` và `windows/app/pipeline.py`, giữ CLI, engine và fallback cũ. Tạo đường văn bản OCR đã làm sạch cho Google trước bước chèn token thuật ngữ. Đưa danh tính kết quả vào namespace trong `windows/app/cache.py`, áp dụng cache và bản sửa tay trên máy. [data-model.md · Cache và kết quả dịch.bộ dịch thực tế, Cache và kết quả dịch.phiên bản, Cache và kết quả dịch.cặp ngôn ngữ, Cache và kết quả dịch.chữ nguồn, Cache và kết quả dịch.dấu phiên bản thuật ngữ](data-model.md#hồ-sơ-và-bộ-dịch)
- [X] T032 [US4] Ghim tệp Mozilla EN→VI v3.0 và GGUF Hy-MT2 trong `windows/app/translate/assets.py`. Kiểm từng SHA-256, chuẩn bị gói lớn theo yêu cầu và xử lý lỗi cài đặt/thử lại. [data-model.md · Gói mô hình.phiên bản, Gói mô hình.định danh phát hành, Gói mô hình.định dạng, Gói mô hình.danh sách tệp có digest, Gói mô hình.giấy phép, Gói mô hình.trạng thái cài đặt](data-model.md#hồ-sơ-và-bộ-dịch)
- [X] T033 [P] [US4] Khóa Bergamot WebAssembly 0.4.9 và triển khai helper giữ model đã nạp với JSON UTF-8 qua stdio trong `windows/native/bergamot/worker.mjs` và `windows/native/bergamot/node-worker.mjs`. Thử mô hình Mozilla chính thức qua helper trên Windows x64. [Nghiên cứu Firefox](research.md#firefox-translations)
- [X] T034 [US4] Nối Firefox vào interface batch trong `windows/app/translate/firefox.py`, dùng T003 quản lý helper và kiểm phản hồi theo ID. Kiểm dịch từ tệp cục bộ, đo nạp nguội, p95, RAM và đối chiếu chất lượng với OPUS-MT. Ca ngắt mạng bên ngoài nằm ở T039. [Kết quả đối chiếu](acceptance.md#đối-chiếu-firefox-và-opus-mt)
- [X] T035 [P] [US4] Thực hiện Google Cloud Translation Basic trong `windows/app/translate/google.py`. Tận dụng lớp HTTP hiện có, gửi đúng endpoint/header, chia batch và kiểm cấu trúc/kích thước phản hồi. Trả lỗi quota, khóa hoặc timeout theo hợp đồng. Đầu vào dùng đường văn bản OCR sạch của T031. [data-model.md · Thông tin Google Dịch.khóa](data-model.md#hồ-sơ-và-bộ-dịch)
- [X] T036 [P] [US4] Nối Hy-MT2-1.8B vào batch một lần qua `windows/app/translate/hy_mt.py`. Chạy llama-server CPU đã khóa trên loopback với model GGUF xác minh từ T032 và template dịch EN→VI của Tencent. Áp hạn nạp/phản hồi, dọn tiến trình bằng T003 và thử dịch khi ngắt mạng.
- [X] T037 [US4] Nối ba adapter vào registry/factory và từng worker trong `windows/app/factory.py`, `windows/app/pipeline.py`, `windows/app/gui/worker.py` và `windows/app/main.py`. Kiểm Google đã được chủ động chọn trước khi gửi chữ, truyền input OCR sạch qua adapter, giữ các chỉnh sửa/thuật ngữ tại máy và vô hiệu phiếu công việc mỗi khi đổi bộ. Chỉ công bố kết quả từ engine thực xử lý.
- [X] T038 [US4] Thêm bộ chọn và trạng thái xử lý riêng theo chế độ, thao tác chuẩn bị model, nhãn Trên máy/Trực tuyến và cách khôi phục lỗi trong `windows/app/gui/main_window.py`, `windows/app/gui/settings_dialog.py` và `windows/app/gui/models_dialog.py`. Lưu khóa Google qua `windows/app/secrets.py`. [data-model.md · Thông tin Google Dịch.khóa, Trạng thái sẵn sàng.thao tác thử lại hoặc đổi sang bộ dịch khác](data-model.md#hồ-sơ-và-bộ-dịch)
- [ ] T039 [US4] Chạy cùng bộ câu và trình tự đổi chữ cho ba engine theo `specs/001-windows-capture-translation/quickstart.md` mục 4. Ghi SC-004/SC-005, khả năng đọc OCR khi đang đợi phản hồi, thoát khi helper đang nạp và giữ lựa chọn qua lần mở lại. Ca Google thật dùng dự án thử có khóa do người kiểm thử cấp.

## Phase 7 · Đóng gói và nghiệm thu chung

- [X] T040 Đóng gói helper WGC, Bergamot và runtime Hy-MT CPU đã xác minh trong `windows/screentrans.spec` và `.github/workflows/build-windows.yml`. Đưa model Firefox đã kiểm digest vào gói theo kế hoạch, giữ chuẩn bị GGUF theo yêu cầu. Ghi giấy phép, nguồn tương ứng và runtime/model trong `NOTICE.md`.
- [X] T041 Chạy bộ `not local`, kiểm hồi quy CLI/hồ sơ/phím tắt và self-test của cả mã nguồn lẫn exe đóng gói theo `specs/001-windows-capture-translation/quickstart.md` mục 1. Đối chiếu mốc T001 và ghi mọi lỗi còn mở.
- [ ] T042 Nghiệm thu exe trên Windows x64, xác minh WGC ở Windows 10 22H2 và Windows 11, đối chiếu SC-001–006 và hồ sơ OCR của T026. Ghi bản build, môi trường, kết quả thật, các ca chưa chạy và lý do vào `specs/001-windows-capture-translation/acceptance.md`. Dùng hướng dẫn `specs/001-windows-capture-translation/quickstart.md`.

## Phụ thuộc và thứ tự triển khai

~~~mermaid
flowchart LR
    Setup["Chuẩn bị"] --> Base["Nền dùng chung"]
    Base --> US1["US1 · Khay và Thoát"]
    US1 --> US2["US2 · Nguồn chụp và lớp phủ"]
    US2 --> US3["US3 · OCR"]
    US3 --> US4["US4 · Bộ dịch"]
    US4 --> Release["Đóng gói và nghiệm thu"]
~~~

- Thứ tự trên dành cho tích hợp vào các file chung. Sau Phase 2, ca kiểm thử, helper và các adapter ở file riêng có thể làm trước theo nhóm bên dưới. US1 dùng Live hiện tại. US2 dùng bộ dịch mặc định. US3 đo trên tập ảnh cố định. US4 dùng chữ đối chứng và mock để kiểm độc lập với việc đo OCR.
- Với chụp, T010 chốt IPC trước T013 và T015. T014 sau T013. Trước khi đưa frame vào OCR ở T018–T019, chạy kiểm tra WGC của T014 và nối bộ chọn T016–T017. T020 dùng kết quả T018–T019.
- Với dịch, T030–T032 chuẩn bị cấu hình, đường input/cache và model. T034 theo sau T032–T033. T037 chờ T034–T036 và phần tích hợp OCR ở T025. T038 nối bộ chọn sau khi worker đã sử dụng được từng engine. T040 chờ các phần triển khai và ca nghiệm thu theo story, rồi T041 và T042 chạy theo thứ tự.

## Các nhóm có thể chạy song song

| Nhóm | Việc độc lập |
|---|---|
| Chuẩn bị và nền | T001 cùng T002. Sau đó T003 cùng T004. |
| US1 | T005 kiểm giao diện và T006 kiểm vòng đời ở các file kiểm thử khác nhau. |
| US2 | T010, T011 và T012 chạy ở các file kiểm thử riêng sau phần dùng chung và US1. Sau ba ca kiểm, T013 làm helper WGC đồng thời T015 làm adapter Python theo IPC đã chốt. |
| US3 | T022 kiểm nhận diện và fallback trong khi T023 chuẩn bị dữ liệu và công cụ đo. |
| US4 | T027, T028 và T029 ở các file kiểm thử riêng. Sau T030–T032, T033 build Bergamot đồng thời T035 làm Google và T036 làm Hy-MT. |

## Chiến lược bàn giao

1. **MVP** · Hoàn thành US1 và chạy ca khay/thoát. Giữ giao diện hiện có để kiểm chứng vòng đời cùng Live.
2. **Mốc sử dụng nguồn chụp** · Hoàn thành US2. Chạy cả tám tổ hợp cùng các ca đổi hình học và bản dịch dài. Đây là mốc đáp ứng yêu cầu chọn cửa sổ/màn hình của bản cập nhật.
3. **OCR và bộ dịch** · Đo và chốt thông tin OCR ở US3. Bổ sung từng bộ dịch ở US4 và đối chiếu offline, Google opt-in cùng trạng thái lỗi.
4. **Bản Windows phát hành** · Đóng gói và chạy lại sáu tiêu chí trên exe. Đánh dấu hoàn thành từng việc khi có kết quả tương ứng.

## Phase 8: Convergence

- [ ] T043 Cột mỗi yêu cầu dịch một lần với ID lần xác nhận, khung tại thời điểm xác nhận và phiên bản hình học. Trong `windows/app/gui/source_picker.py`, `windows/app/wgc_worker.py`, `windows/app/screen_session.py` và `windows/app/main.py`, bỏ callback bị yêu cầu mới thay thế và ngừng nhận kết quả khi nguồn hoặc hình học đổi. Kiểm hai lần dịch liên tiếp cùng nguồn và một lần kéo/resize nguồn đang dịch. Theo FR-005, FR-006, FR-012 và T019–T020 (partial).
- [ ] T044 Xác minh tọa độ theo DPI và phần chữ đang hiển thị của nguồn cửa sổ trước khi vẽ. Trong `windows/app/wgc_worker.py`, `windows/app/gui/live_overlay.py`, `windows/app/gui/translation_layout.py` và `windows/app/main.py`, giữ các khối ngoài vùng bị che, tránh vẽ lên cửa sổ che và phối hợp đặt các khối từ nhiều vùng Live trên cùng màn hình. Kiểm chữ xoay, sát mép và cửa sổ bắc qua hai màn hình. Theo FR-005, FR-006, FR-012 và SC-006 (partial).
- [ ] T045 Trong `windows/app/factory.py` và `windows/app/models.py`, dùng ngay bản OPUS-MT hoàn chỉnh đã có trên đĩa khi dịch mặc định, giữ việc tra manifest ở đường tải hoặc cập nhật được yêu cầu. Thêm kiểm thử ngăn gọi mạng với mô hình đã cài trong `windows/tests/test_models.py`. Theo FR-011, T031 và ràng buộc offline mặc định trong plan (contradicts).
- [ ] T046 Nối trạng thái sẵn sàng/lỗi của từng chế độ và danh tính bộ dịch thực sự trả kết quả, gồm chuyển dự phòng của engine cũ, qua `windows/app/pipeline.py`, `windows/app/gui/worker.py`, `windows/app/main.py` và `windows/app/gui/main_window.py`. Kiểm thay bộ khi đang chờ, Live thiếu chữ, lỗi chụp và trường hợp engine trực tuyến chuyển sang model tại máy. Theo FR-009, FR-010, FR-012 và T037–T038 (partial).
- [ ] T047 Chạy các ca hành vi trên exe Windows 10 22H2 và Windows 11 theo `specs/001-windows-capture-translation/quickstart.md`. Ghi vòng khay/thoát với worker thật, 12 ca chữ đối chứng nguồn, thu nhỏ/khôi phục, ngắt màn hình, nhiều DPI và ma trận lớp phủ 100%/150% vào `specs/001-windows-capture-translation/acceptance.md`. Theo SC-001, SC-002, SC-006, T021 và T042 (partial).
- [ ] T048 Chạy luồng OCR và dịch trong exe cho 10 câu mỗi bộ và 5 lần đổi chữ mỗi bộ có Live. Dùng khóa thử Google Cloud do người kiểm thử cấp, giữ kiểm tra phạm vi payload và kiểm hai bộ tại máy sau khi ngắt mạng ngoài. Ghi cấu hình và kết quả vào `specs/001-windows-capture-translation/acceptance.md`. Theo SC-004, SC-005, T039 và T042 (partial).
- [ ] T049 Trong `windows/app/translate/assets.py`, xác minh các tệp mô hình đã cài bằng dữ liệu kiểm tra của bản phát hành và cho chuẩn bị lại khi phát hiện hỏng, với trạng thái rõ trong `windows/app/gui/settings_dialog.py`. Thêm ca tệp có nội dung sai nhưng còn dấu xác minh trong `windows/tests/test_offline_translate.py`. Theo FR-010, FR-011 và T032 (partial).
- [ ] T050 Khi lưu sửa bản dịch một lần, cập nhật ngay toàn bộ lớp phủ đang hiện trong `windows/app/main.py` qua bộ hiển thị nguồn đã chọn. Thêm ca sửa một phân đoạn trong `windows/tests/test_app.py`. Theo ràng buộc giữ hành vi bản sửa trong plan và T031 (partial).
- [ ] T051 Gắn màu thành công, cảnh báo và lỗi theo trạng thái thật trong `windows/app/gui/main_window.py` và `windows/app/gui/settings_dialog.py`, giữ nhãn và dấu focus đọc được. Kiểm các vai trò màu trong `windows/tests/test_main_window.py`. Theo FR-001, FR-013 và T005–T007 (partial).
