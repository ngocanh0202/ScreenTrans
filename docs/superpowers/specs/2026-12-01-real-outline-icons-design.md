# Thiết kế: icon outline thật cho Windows và Android

Ngày: 2026-12-01
Trạng thái: đã duyệt triển khai theo đề xuất Material Icons Outlined

## Mục đích

Thay các asset `ic_outline_*` và `windows/app/gui/assets/*.svg` hiện chỉ là hình vuông/chữ nhật giữ chỗ bằng icon có hình dạng đúng với chức năng, để nhãn, nút và các trường cài đặt dễ nhận biết trên cả hai nền tảng.

## Phạm vi

- Thay từng asset theo đúng tên hiện có; không đổi hành vi, bố cục hay luồng cập nhật.
- Giữ kích thước 24dp/24px và cơ chế tint theo theme trên Android; dùng màu SVG phù hợp giao diện Windows hiện tại.
- Dùng asset tĩnh đi kèm ứng dụng, không tải icon lúc chạy; ghi nguồn và giấy phép Apache-2.0.
- Không thay launcher/app icon (phần này trước đó chỉ được yêu cầu điều tra).

## Các hướng đã cân nhắc

1. **Material Icons Outlined của Google — đã chọn.** Bộ icon nhất quán, có sẵn cả SVG và Android Vector Drawable, giấy phép Apache-2.0; phù hợp tên `ic_outline_*` và cơ chế hiện tại.
2. Tự vẽ từng icon: kiểm soát hình dạng nhưng tốn công, dễ thiếu nhất quán và khó bảo trì.
3. Emoji/ký tự Unicode: ít thay đổi nhưng phụ thuộc font hệ điều hành, không giải quyết được giao diện outline nhất quán.

## Quyết định triển khai

- Map asset theo ngữ nghĩa tại từng call site (ví dụ `settings` → bánh răng, `translate` → dịch, `region` → crop, `power` → nguồn), thay vì chọn chỉ theo tên file.
- Windows dùng SVG outline; Android dùng Vector Drawable outline tương ứng. Giữ path nền vô hình của nguồn, chỉ đổi màu phần hình hiển thị trên Windows cho phù hợp theme hiện tại.
- Bổ sung `windows/app/gui/assets` vào dữ liệu PyInstaller: kiểm tra cho thấy thư mục này hiện chưa được đóng gói, nên thay SVG thôi chưa đủ cho bản cài Windows.
- Packaged self-test của Windows phải render thử toàn bộ icon để phát hiện file thiếu, SVG hỏng hoặc pixmap rỗng.
- Không thêm thư viện runtime hay dependency mới.

## Kiểm chứng

- Kiểm tra mọi tên asset được tham chiếu đều tồn tại, XML/SVG hợp lệ và không còn path giữ chỗ cũ.
- Test Windows tạo được `QIcon` và render pixmap không rỗng cho toàn bộ asset.
- Test Android parse được Vector Drawable và kiểm tra mapping/nội dung asset ở mức có thể chạy trong unit test.
- Chạy test liên quan cục bộ và workflow Windows/Android/CI trên GitHub; việc xác nhận thẩm mỹ cuối cùng trên thiết bị thật vẫn cần ảnh chụp hoặc kiểm tra thủ công.
