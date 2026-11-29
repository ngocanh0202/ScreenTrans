# Mô hình dữ liệu ScreenTrans Windows

## Nguồn chụp

| Trường | Nội dung và ràng buộc |
|---|---|
| `source_id` | ID chỉ sống trong phiên ứng dụng, cấp mới khi xác nhận mục chụp. Gắn với vòng đời mục chụp của Windows. |
| `kind` | `window` hoặc `monitor`. |
| `label` | Tiêu đề và tên ứng dụng, hoặc tên, số và độ phân giải màn hình. Nhãn trùng nhau phải có thông tin phân biệt. |
| `status` | `ready`, `paused` hoặc `expired`, kèm lý do khi không sẵn sàng. |
| `geometry_revision` | Tăng khi vị trí, kích thước, ánh xạ màn hình hoặc DPI hiệu dụng thay đổi. |

Nguồn được xác nhận trong UI. Không lưu handle hệ điều hành qua lần chạy. Một cửa sổ khác cùng tiến trình hoặc cùng tên có ID khác. Khi cửa sổ thu nhỏ và mục chụp còn hiệu lực, `ready → paused → ready` áp dụng cho cùng mục. Khi mục đóng hoặc màn hình bị ngắt, chuyển sang `expired` và chờ xác nhận nguồn mới. Mục nguồn mới trong bộ chọn có trạng thái tạm cho đến khi người dùng xác nhận.

## Phạm vi dịch và khung hình

- **Phạm vi** gồm `source_id`, `mode: region | whole` và các vùng chuẩn hóa theo nội dung nguồn. Chế độ `whole` bỏ qua vùng. Chế độ `region` yêu cầu ít nhất một vùng hợp lệ đã xác nhận cho nguồn đó. Lần đầu chọn nguồn mới ở chế độ vùng phải xác nhận lại, kể cả khi có vùng cũ để gợi ý.
- **Vùng** dùng bốn mép tương đối trong khoảng `[0, 1]`, với trái < phải và trên < dưới. Khi lấy ảnh, quy đổi theo kích thước nội dung thực, lấy giao với khung ảnh và áp dụng kích thước tối thiểu hiện có của bộ chọn. Giữ các vùng và vùng bỏ qua của hồ sơ hiện có, quy đổi từ cùng một hệ tọa độ đã xác nhận.
- **Khung hình** có `source_id`, `geometry_revision`, dấu thời gian đơn điệu, kích thước nội dung theo pixel ảnh, ánh xạ từ pixel ảnh tới desktop vật lý, và dữ liệu ảnh trong bộ nhớ. Chỉ dùng phần nội dung hợp lệ của khung hình. Dịch vùng bổ sung gốc ảnh cắt khi chuyển tọa độ OCR sang tọa độ nguồn.
- **Khối OCR** giữ chữ, hình học theo ảnh nguồn, góc chữ và chiều cao dòng. Bộ trình bày đang có nhận khối cùng hình học hiện hành của nguồn để vẽ theo từng màn hình. Tọa độ logic của Qt chỉ được tính tại biên UI.

## Phiên dịch và vòng đời tác vụ

Phiên giữ `session_id`, `revision`, nguồn đã xác nhận, phạm vi, `one_shot | live`, hồ sơ đang dùng, lựa chọn OCR, lựa chọn bộ dịch và trạng thái. Hồ sơ được chốt khi bắt đầu phiên. Đổi tiêu điểm sang cửa sổ khác không tự chuyển hồ sơ hoặc nguồn của phiên hiện hành.

- **Dịch một lần** chuyển từ `ready → capturing → translating → showing`, hoặc trả trạng thái riêng cho ảnh lỗi, thiếu chữ và lỗi dịch.
- **Live** chuyển từ `ready → running`. Mất nguồn tạm thời chuyển `paused`, xóa lớp phủ và tiếp tục với hình học mới khi cùng nguồn khả dụng. Hết hiệu lực chuyển `awaiting_source`. Dừng hoặc thoát kết thúc lấy ảnh, bỏ kết quả chờ và gỡ lớp phủ.
- Phiếu công việc đi kèm ID công việc, ID nguồn, phiên bản hình học, phiên bản phiên và ID cùng phiên bản bộ dịch. Mọi kết quả từng phần lẫn kết quả cuối phải khớp phiếu đang hiệu lực. Đổi nguồn, vùng, bộ dịch, dừng hoặc thoát làm mất hiệu lực phiếu cũ. Với dịch một lần đã hiển thị, thay đổi hình học cũng gỡ lớp phủ cũ.

## Hồ sơ và bộ dịch

| Dữ liệu | Đặc điểm |
|---|---|
| `one_shot_provider`, `live_provider` | Hai lựa chọn theo hồ sơ. Migrate giá trị `engine` cũ sang cả hai nếu bộ đó hỗ trợ cả hai. Nếu một giá trị không hợp lệ, dùng đường dịch tại máy mặc định cho chế độ đó và giữ các thiết lập hợp lệ còn lại. |
| Mục bộ dịch | ID, tên, chế độ hỗ trợ, cặp `en → vi`, loại tại máy hoặc trực tuyến, phiên bản mô hình và trạng thái sẵn sàng. `hy-mt` dùng được cho dịch một lần và Live sau khi tải. |
| Trạng thái sẵn sàng | `setup_required`, `loading`, `ready` hoặc `unavailable`. Mỗi chuyển trạng thái lỗi có lý do và thao tác thử lại hoặc đổi sang bộ dịch khác. |
| Gói mô hình | Phiên bản, định danh phát hành, định dạng, danh sách tệp có digest, giấy phép và trạng thái cài đặt. Gói chưa kiểm xong vẫn ở trạng thái chưa sẵn sàng. |
| Thông tin Google Dịch | Khóa do người dùng nhập, dùng kho DPAPI hiện có. Hồ sơ và log không chứa khóa. Chỉ gửi yêu cầu khi bộ dịch trực tuyến đã được người dùng chọn cho chế độ hiện hành. |
| Cache và kết quả dịch | Tách khóa theo bộ dịch thực tế, phiên bản, cặp ngôn ngữ và chữ nguồn. Với bộ dịch còn dùng thuật ngữ, giữ dấu phiên bản thuật ngữ như hiện tại. Kết quả cache của bộ khác không được gắn nhãn bộ vừa chọn. |

Mặc định của hồ sơ mới vẫn là bộ dịch tại máy hiện có. `local`, Gemini, OpenAI, Claude và Custom server giữ đường chạy và cấu hình cũ. Trình đọc hồ sơ hiểu cả dạng cũ và dạng mới. Nguồn chụp đang chọn không nằm trong dữ liệu bền vững của hồ sơ.

## OCR và bằng chứng nghiệm thu

Tái sử dụng định danh `windows` và `rapid` để giữ lựa chọn đã lưu. Mục RapidOCR ghi riêng phiên bản bộ chạy, mô hình phát hiện và mô hình nhận dạng đang nạp. Khi đổi sang Windows OCR dự phòng, kết quả và thông báo có tên bộ OCR thực tế. Hồ sơ thử nghiệm chứa chữ chuẩn, nhóm ảnh, phần cứng, phiên bản bộ OCR và số đo CER, trung vị, p95. Dữ liệu ảnh đối chứng dùng ảnh được phép lưu hoặc ảnh tự tạo.
