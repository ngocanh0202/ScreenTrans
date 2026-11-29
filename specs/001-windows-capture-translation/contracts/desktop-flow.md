# Hợp đồng giao diện Windows

## Nguồn và phạm vi

Màn hình chính đi từ trạng thái tới **Nguồn chụp**, **Phạm vi dịch**, **Dịch một lần / Bật hoặc Dừng Live**, **OCR và bộ dịch**, rồi **Cài đặt / Thoát**. Dùng bảng màu FR-013 và các lựa chọn cỡ chữ, độ tối nền, chế độ bản dịch dài đã có. Tất cả thao tác có nhãn và focus bàn phím rõ ràng.

| Nguồn đã xác nhận | Dịch vùng | Dịch toàn bộ |
|---|---|---|
| Một cửa sổ cụ thể | Chỉ OCR trong vùng của cửa sổ đã xác nhận | Nút **Toàn cửa sổ** dùng nội dung hiện tại của đúng cửa sổ đó |
| Một màn hình cụ thể | Chỉ OCR trong vùng trên màn hình đã xác nhận | Nút **Toàn màn hình** dùng toàn bộ một màn hình đó |

Bốn tổ hợp dùng cho cả một lần và Live. Nút hoặc phím tắt hiện có mở bước còn thiếu. Phím tắt dịch vùng giữ ý nghĩa chọn phạm vi vùng và phím tắt toàn bộ giữ ý nghĩa chọn toàn bộ nguồn. Nếu đang có Live và hủy bộ chọn, giữ nguồn, phạm vi và phiên trước đó. Chỉ đổi phiên sau khi xác nhận xong nguồn và vùng bắt buộc.

## Trạng thái và kết quả

- Trạng thái hiển thị tên nguồn và phạm vi, phân biệt sẵn sàng, đang dịch, đang Live, tạm dừng, cần chọn nguồn lại, lỗi lấy ảnh, thiếu chữ và lỗi dịch.
- Khi nguồn di chuyển, Live tính lại vùng và tọa độ lớp phủ. Cùng nguồn khả dụng lại có thể tự tiếp tục. Nguồn đóng hoặc màn hình mất kết nối cần người dùng chọn lại.
- Lớp phủ che đúng khối chữ gốc, giữ hướng chữ và gỡ kết quả đã lệch vị trí. Ở 100%, cỡ chữ được ước lượng từ chiều cao dòng OCR. Hai chế độ căn trong màn hình giữ hành vi hiện có. Trường hợp bản dịch vượt sức chứa ở cỡ còn đọc được vẫn đọc được tới cuối bằng cuộn trong khung.
- Mỗi chế độ có bộ dịch riêng, tiêu đề nhóm **Ngoại tuyến** và **Trực tuyến**, trạng thái chuẩn bị và tên bộ thực sự tạo kết quả. **Hy-MT** xuất hiện cho cả hai chế độ sau khi tải từ Quản lý model ngoại tuyến. Google Dịch cần người dùng chủ động chọn và nhập khóa.

## Vòng đời cửa sổ

**X / Alt+F4** ẩn cửa sổ chính về khay và duy trì phiên. **Mở ScreenTrans** khôi phục trạng thái đang chạy. **Dừng Live** kết thúc phiên Live và gỡ lớp phủ. **Thoát** kết thúc thu ảnh, xử lý dịch, tiến trình phụ và biểu tượng khay. Hạn thoát là 5 giây theo SC-001 kể cả khi có tác vụ bị treo.
