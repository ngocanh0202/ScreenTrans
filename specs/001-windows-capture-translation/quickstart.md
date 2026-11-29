# Hướng dẫn nghiệm thu trên Windows

Các bước kiểm thử nguồn chụp và bộ dịch mới áp dụng sau khi triển khai theo [kế hoạch](plan.md). Dùng ảnh tự tạo hoặc được phép lưu, và khóa Google từ dự án thử nghiệm do người kiểm thử quản lý.

## 1. Chuẩn bị và chạy hồi quy

Từ thư mục gốc repo, dùng venv Python 3.11 của ScreenTrans. Máy cần Windows x64 với quyền chụp nguồn, tiếng Anh cho Windows OCR và hai màn hình để kiểm tra chuyển màn hình với DPI khác nhau. Build Firefox từ mã nguồn cần Node.js 24.

```powershell
uv venv --python 3.11 .venv
uv pip install --python .venv -r windows/requirements-dev.txt -r windows/requirements-rapidocr.txt -r spikes/requirements-ci.txt
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m pytest -q -m "not local"
Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
$env:PYTHONPATH = 'windows'
.\.venv\Scripts\python.exe -m app --self-test
npm ci --prefix windows/native/bergamot --ignore-scripts --no-audit --no-fund
.\.venv\Scripts\python.exe -m app.translate.assets bundle windows/build/translation
.\.venv\Scripts\python.exe -m PyInstaller windows/screentrans.spec --noconfirm --distpath windows/dist/capture-translation --workpath windows/build/pyinstaller-capture
```

Nếu venv đã có thì dùng lại và bỏ bước tạo venv. Bản phát hành kiểm tra tương tự bằng `ScreenTrans.exe --self-test <file-báo-cáo>`. Build theo bước PyInstaller và self-test ở [workflow Windows](../../.github/workflows/build-windows.yml). Khi đã đóng gói thành phần native, chạy các bước dưới đây từ cả mã nguồn lẫn bản `.exe` đã kèm thành phần đó.

## 2. Chọn nguồn, theo dõi và thoát

1. Mở hai cửa sổ cùng trình duyệt có tiêu đề hoặc chữ dễ phân biệt. Đặt một chữ đối chứng trong vùng chọn, một chữ ngoài vùng cùng nguồn và một chữ ở cửa sổ hoặc màn hình khác.
2. Chạy đủ tám tổ hợp **cửa sổ/màn hình × vùng/toàn bộ × một lần/Live** theo [hợp đồng UI](contracts/desktop-flow.md). Ghi phạm vi OCR thực tế và vị trí lớp phủ. Trong chế độ cửa sổ, thử che cửa sổ bằng chữ đối chứng, rồi xác nhận app đọc đúng cửa sổ hoặc tạm dừng rõ ràng.
3. Chạy thêm bốn ca đổi tiêu điểm, kéo cửa sổ, đổi kích thước và kéo sang màn hình có DPI khác. Với Live, thu nhỏ rồi khôi phục đúng cửa sổ, đóng nó và mở cửa sổ mới có cùng tên, rồi thử ngắt màn hình. Với dịch một lần, làm nguồn di chuyển trong lúc đang dịch và kiểm tra kết quả cũ được gỡ.
4. Khi Live chạy, mở bộ chọn mới rồi hủy. Phiên trước tiếp tục. Xác nhận nguồn mới ở chế độ vùng và kiểm tra OCR chờ vùng của nguồn mới.
5. Khi Live đang chạy, lặp X/mở khay 10 lần. Kiểm thêm Alt+F4, menu **Mở ScreenTrans** và phím tắt khi đã ẩn. Thử **Thoát** 10 lần qua cửa sổ chính và khay, ít nhất 5 lần đang xử lý. Đối chiếu mốc 2 giây và 5 giây của SC-001. Kiểm tra lớp phủ, phím tắt và các tiến trình con được dọn khi thoát.
6. Mời 10 người dùng lần đầu chọn một nguồn và bắt đầu dịch. Ghi thời gian và tỷ lệ hoàn thành trong 30 giây, với mốc 9/10 của SC-002.
7. Kiểm tra thứ tự nhóm, điều hướng Tab/Enter, dấu hiệu focus và màu trạng thái trên cửa sổ chính và Cài đặt theo FR-001 và FR-013.

## 3. Lớp phủ và chất lượng OCR

- Chạy hai chế độ bản dịch dài ở cỡ 100% và 150% cho bốn tổ hợp phạm vi và chế độ. Dùng chữ thẳng, nghiêng, sát mép dưới, chữ lân cận và bản dịch dài tới mức phải cuộn. Đối chiếu SC-006, gồm mẫu vừa khung ở cỡ chữ gốc tại 100%, vị trí đè lên chữ gốc, khung nằm trong màn hình và cuộn được tới dòng cuối.
- Trong bộ chọn OCR đối chiếu tên và phiên bản với bản phát hành. Kiểm tra chế độ thiếu hoặc lỗi RapidOCR, thông báo dự phòng và Windows OCR trong Live.
- Theo SC-003, đo lại Windows OCR, RapidOCR 1.4.4/PP-OCRv4 và RapidOCR 3.10.0/PP-OCRv6 Small trên cùng ít nhất 30 ảnh có chữ chuẩn gồm vùng thoại, ảnh cả cửa sổ và cả màn hình. Dùng mẫu chữ nhỏ, nghiêng và cách điệu. Dùng môi trường tách riêng cho v4 và v6 nếu hai gói OpenCV trùng nhau. Đo CER, trung vị, p95 và ghi phiên bản, máy, ảnh, lần khởi động. Đọc [benchmark hiện có](spec.md#assumptions) để đối chiếu mốc ảnh giả lập.

## 4. Bộ dịch và dữ liệu

Đối chiếu 10/10 câu một lần và 5/5 lần đổi chữ Live cho từng bộ tương ứng theo SC-004. Đối chiếu chạy ngoại tuyến và phạm vi dữ liệu gửi trực tuyến theo SC-005.

1. Trên Windows x64 sạch, chuẩn bị Firefox và Hy-MT, rồi ngắt Internet. Chạy cùng 10 câu tiếng Anh cho từng bộ ở chế độ một lần, kiểm tra kết quả và tên bộ dịch. Chọn Firefox cho Live và chạy 5 lần đổi chữ. So với OPUS-MT về chất lượng, thời gian nạp, p95 khi đã nạp và RAM. Thử dừng tiến trình Bergamot trong lúc dịch và thử đổi bộ khi đang xử lý. Kiểm tra thông báo, khả năng thử lại và việc hủy kết quả chờ cũ.
2. Dùng một dự án thử với Cloud Translation Basic được bật. Nhập khóa ở Cài đặt rồi chủ động chọn Google Dịch. Thử 10 câu một lần và 5 lần đổi chữ Live, thử thiếu khóa hoặc lỗi quota. Kiểm tra ghi nhận trong HTTP mock ở 10 ca chỉ có văn bản cần dịch và metadata cặp ngôn ngữ. Không ghi khóa hoặc câu OCR thật vào bằng chứng kiểm thử.
3. Khởi động lại app và xác nhận lựa chọn theo từng chế độ được giữ. Nguồn chụp cần chọn lại cho phiên ứng dụng mới. Thử một hồ sơ cũ có một trường `engine` và xác nhận cấu hình cũ còn dùng được.
4. Chạy lại các ca thoát khi Firefox hoặc Hy-MT đang nạp và Google Dịch đang chờ phản hồi. OCR Live tiếp tục đọc trong lúc chờ dịch. Khi thoát, app kết thúc trong hạn SC-001 và tiến trình cục bộ được dọn.
