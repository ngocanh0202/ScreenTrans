# Hợp đồng phiên chụp Windows

## Biên tích hợp

App dùng một tiến trình phụ Windows Graphics Capture (WGC), kết nối bằng pipe cục bộ có framing và phiên bản giao thức. Không có listener mạng. Backend giả trong kiểm thử tuân cùng hợp đồng. Luồng UI chỉ cập nhật trạng thái, còn giao tiếp và đợi ảnh chạy ở luồng nền riêng.

| Thao tác | Đầu vào | Kết quả |
|---|---|---|
| Liệt kê | Loại nguồn cửa sổ hoặc màn hình | Danh sách token ngắn hạn, nhãn và dữ liệu phân biệt. Loại cửa sổ của chính ScreenTrans khỏi danh sách. |
| Mở | Token đã xác nhận | ID nguồn và phiên mới, hoặc lỗi rõ ràng. Token chỉ dùng để mở mục đã chọn. |
| Đọc khung mới nhất | ID phiên và hạn chờ | Ảnh BGRA8 hợp lệ thuộc phiên, hoặc trạng thái tạm dừng, hết hạn, không hỗ trợ hay quá hạn. |
| Đóng | ID phiên | Ngừng phát khung, giải phóng sự kiện, mục chụp và buffer. Lệnh đóng có thể lặp. |

Giữ tối đa một khung mới nhất mỗi phiên. Cho phép một phiên Live chính và, nếu cần ảnh xem trước để vẽ vùng của nguồn mới đang cấu hình, tối đa một phiên tạm do bộ chọn quản lý. Hủy bộ chọn đóng phiên tạm và giữ phiên chính. Ảnh xem trước không đi vào OCR hoặc bộ dịch. Bỏ khung trước lần xác nhận hoặc khung lỗi từ cấu hình cũ.

## Hình học và tính hợp lệ

- Mỗi ảnh đi kèm `source_id`, phiên bản hình học, dấu thời gian, chiều rộng, chiều cao, stride và ánh xạ từ phần nội dung của frame tới desktop vật lý. Dùng phần `ContentSize` thực tế. Bỏ frame bị cắt trong lúc resize, cấp lại frame pool khi cần và chỉ tiếp tục OCR khi có ánh xạ hợp lệ.
- Frame cửa sổ là nội dung của đúng mục WGC gắn với cửa sổ đã chọn. Frame màn hình là nội dung của đúng màn hình đã chọn. Backend không tự chuyển màn hình hay dùng ảnh desktop để thay nguồn cửa sổ. Giữ chỉ báo chụp của hệ điều hành. Chữ ở cửa sổ thứ hai dù cùng executable không được lọt vào OCR nguồn cửa sổ.
- Khi cửa sổ đổi kích thước, vị trí hoặc DPI, cập nhật ánh xạ vật lý và phiên bản hình học. Qt quy đổi sang tọa độ logic tại từng màn hình khi vẽ. Chưa xác minh được ánh xạ thì báo trạng thái và giữ lớp phủ vị trí ẩn.
- Cửa sổ thu nhỏ, nguồn tạm ngừng phát ảnh hoặc thiết bị capture cần phục hồi trả trạng thái tạm. Khi cùng nguồn khả dụng lại mới tiếp tục Live. Nguồn đã đóng hoặc màn hình đã ngắt phát trạng thái hết hiệu lực. Không suy luận lỗi chỉ vì một frame có màu tối.
- Ảnh màn hình phải loại lớp phủ của ScreenTrans. Khi phương thức loại cửa sổ của Windows không khả dụng, chỉ dùng ảnh mới lấy sau khi lớp phủ đã ẩn. Nếu không xác minh được ảnh sạch, tạm dừng.

Tiến trình phụ đóng tài nguyên khi nhận lệnh, pipe mất kết nối hoặc tiến trình chủ kết thúc. App áp hạn thoát chung cho toàn bộ phiên và tiến trình con.

[Windows.Graphics.Capture](https://learn.microsoft.com/en-us/windows/apps/develop/media-authoring-processing/screen-capture) · [Handle interop](https://learn.microsoft.com/en-us/windows/win32/api/windows.graphics.capture.interop/nn-windows-graphics-capture-interop-igraphicscaptureiteminterop)
