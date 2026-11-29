# Feature Specification: Giao diện và dịch màn hình ScreenTrans Windows

**Feature Branch**: `main`

**Created**: 2026-11-29

**Status**: Draft

**Input**: Thiết kế lại giao diện Windows, phân biệt đóng cửa sổ với thoát ứng dụng, cho chọn cửa sổ hoặc màn hình để OCR, xác minh tên và phiên bản OCR dựa trên PaddleOCR, và thêm Firefox Translations, Google Dịch, Hy-MT.

## Clarifications

### Session 2026-11-29

- Q: Sau khi chọn cửa sổ game, trình duyệt hoặc một màn hình, phạm vi dịch vùng và dịch toàn bộ bám theo nguồn đó như thế nào? → A: Nguồn chụp và phạm vi dịch là hai lựa chọn riêng. **Dịch vùng** chỉ đọc phần đã chọn bên trong nguồn. **Dịch toàn bộ** đọc toàn bộ cửa sổ hoặc màn hình đã chọn. Cả hai phạm vi dùng được cho dịch một lần và Live. Live giữ vùng theo vị trí tương đối trong nguồn khi nguồn di chuyển hoặc đổi kích thước.
- Q: Bản dịch phải xuất hiện ở đâu so với chữ tiếng Anh gốc? → A: Bản dịch tiếng Việt đè trực tiếp lên đúng dòng hoặc khối tiếng Anh tương ứng và che chữ gốc. Quy tắc này áp dụng cho **Dịch vùng** và **Dịch toàn bộ**, ở cả dịch một lần và Live.
- Q: Khi bản dịch dài hoặc người dùng tăng cỡ chữ, kết quả được bố trí thế nào? → A: Cỡ 100% lấy theo cỡ chữ gốc. **Luôn trong màn hình** ưu tiên giữ cỡ đã chọn và mở rộng khung trong phần màn hình còn chỗ. **Thu nhỏ để vừa** ưu tiên thu chữ để giữ khung sát chữ gốc. Cả hai giữ lớp phủ trên chữ gốc và đọc đủ nội dung trong màn hình. Văn bản vượt sức chứa ở cỡ còn đọc được cuộn ngay trong khung.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Đóng về khay hoặc thoát hẳn (Priority: P1)

Người dùng đóng bảng điều khiển bằng nút X để tiếp tục dịch khi chơi game. Khi dùng xong, họ bấm **Thoát** để kết thúc ScreenTrans.

**Why this priority**: Hai thao tác cần rõ ràng, nhất là khi Live đang chạy nền.

**Independent Test**: Bật Live, bấm X, mở lại từ biểu tượng ScreenTrans trong vùng thông báo rồi bấm **Thoát** trong lúc Live đang xử lý.

**Acceptance Scenarios**:

1. **Given** màn hình chính đang mở, **When** người dùng bấm X hoặc Alt+F4, **Then** cửa sổ ẩn, biểu tượng ScreenTrans vẫn còn trong vùng thông báo và phím tắt cùng phiên Live đang chạy vẫn hoạt động.
2. **Given** cửa sổ đang ẩn, **When** người dùng bấm biểu tượng khay hoặc chọn **Mở ScreenTrans**, **Then** cửa sổ hiện lại với nguồn, bộ dịch và trạng thái Live của phiên hiện tại.
3. **Given** ScreenTrans đang chạy hoặc bận xử lý, **When** người dùng bấm **Thoát** từ cửa sổ chính hoặc menu khay, **Then** phiên thu ảnh và dịch kết thúc, lớp phủ và biểu tượng biến mất, phím tắt được giải phóng và tiến trình ScreenTrans dừng.
4. **Given** cửa sổ chính đang mở, **When** người dùng dùng chuột hoặc bàn phím, **Then** họ tìm được nguồn đang chọn, bộ OCR, bộ dịch, thao tác dịch và nút **Thoát** ở các nhóm riêng, với nhãn và trạng thái có thể đọc được.
5. **Given** đang dùng cửa sổ chính hoặc Cài đặt, **When** người dùng rê chuột, chọn thao tác hoặc gặp thông báo trạng thái, **Then** nền, chữ, nút và trạng thái dùng đúng bộ màu của FR-013.

---

### User Story 2 - Chọn nguồn chụp và phạm vi dịch (Priority: P1)

Người dùng chọn **Nguồn chụp** là một cửa sổ cụ thể hoặc một màn hình. Trên cùng nguồn, họ chọn **Phạm vi dịch** là **Dịch vùng** hoặc **Dịch toàn bộ**, rồi dịch một lần hoặc bật Live. Khi chọn dịch toàn bộ, giao diện ghi **Toàn cửa sổ** hoặc **Toàn màn hình** theo nguồn đang dùng.

**Why this priority**: Chọn đúng nguồn giúp OCR tập trung vào nội dung cần đọc và tránh lấy chữ từ ứng dụng khác.

**Independent Test**: Đặt chữ đối chứng trong vùng, ngoài vùng nhưng cùng nguồn, và ngoài nguồn. Thử cả tám tổ hợp giữa hai nguồn, hai phạm vi và hai chế độ. Kiểm tra thêm khi di chuyển hoặc đổi kích thước cửa sổ.

**Acceptance Scenarios**:

1. **Given** đã chọn cửa sổ A, **When** người dùng chọn **Dịch vùng**, **Then** OCR chỉ đọc vùng đã xác nhận bên trong A. Đổi tiêu điểm sang cửa sổ khác vẫn giữ A là nguồn.
2. **Given** đã chọn cửa sổ A, **When** người dùng chọn **Toàn cửa sổ**, **Then** OCR đọc toàn bộ khung hình hiện tại của A và lớp phủ nằm đúng vị trí của A. Kéo A sang màn hình khác vẫn giữ A là nguồn.
3. **Given** máy có hai màn hình và đã chọn màn hình thứ hai, **When** người dùng chọn **Dịch vùng** hoặc **Toàn màn hình**, **Then** OCR chỉ đọc vùng nằm trong màn hình thứ hai hoặc đọc toàn bộ màn hình thứ hai theo phạm vi đã chọn. Di chuyển con trỏ sang màn hình thứ nhất giữ nguyên nguồn.
4. **Given** Live đang đọc cửa sổ A, **When** A bị thu nhỏ, đóng hoặc tạm thời không đọc được, **Then** Live tạm dừng với trạng thái rõ ràng. Khi cùng cửa sổ A có thể đọc lại, Live tự tiếp tục. Nguồn đã đóng hoặc mất kết nối cần được chọn lại. Bấm **Dừng Live** kết thúc thu ảnh và xóa lớp phủ.
5. **Given** người dùng chưa xác nhận nguồn, hoặc đã chọn **Dịch vùng** mà chưa có vùng hợp lệ cho nguồn, **When** họ bấm nút dịch hoặc dùng phím tắt, **Then** ScreenTrans mở bước chọn còn thiếu và chỉ bắt đầu OCR sau khi xác nhận. Hủy chọn giữ nguồn, phạm vi và phiên Live trước đó.
6. **Given** Live đang dịch vùng dưới cùng của A, **When** A di chuyển, đổi kích thước hoặc sang màn hình khác có tỷ lệ hiển thị khác, **Then** lần OCR tiếp theo đọc vùng tương ứng trong A và lớp phủ xuất hiện ở vị trí mới. Chuyển sang **Toàn cửa sổ** mở rộng phạm vi trong A. Khi đổi nguồn ở chế độ **Dịch vùng**, Live chỉ bắt đầu đọc nguồn mới khi người dùng xác nhận vùng hợp lệ của nguồn đó.
7. **Given** đang chờ hoặc đang xem kết quả dịch một lần, **When** vị trí hoặc kích thước nguồn thay đổi làm tọa độ ảnh chụp cũ không còn khớp, **Then** ứng dụng bỏ kết quả chờ, gỡ lớp phủ cũ và cho phép dịch lại theo vị trí hiện tại.
8. **Given** nguồn có hai khối chữ tiếng Anh, trong đó một khối nghiêng và một khối có bản dịch dài hơn, **When** chạy **Dịch vùng** hoặc **Dịch toàn bộ** ở chế độ một lần hoặc Live, **Then** từng bản dịch đè trực tiếp lên đúng khối gốc, che chữ tiếng Anh và giữ hướng chữ. Các khối lân cận vẫn đọc được.
9. **Given** một khối tiếng Anh ở sát mép dưới có bản dịch dài, **When** người dùng thử mỗi chế độ bản dịch dài ở cỡ 100% và cỡ lớn hơn, **Then** lớp phủ vẫn che đúng chữ gốc và nằm trong màn hình. Chế độ giữ cỡ ưu tiên mở rộng khung, còn chế độ thu nhỏ ưu tiên vừa khung chữ gốc. Nếu toàn bộ nội dung vượt sức chứa ở cỡ đọc được, nó cuộn đến dòng cuối ngay trong lớp phủ.

---

### User Story 3 - Nhận biết và đánh giá bộ OCR (Priority: P2)

Người dùng xem tên, phiên bản và phạm vi sử dụng để chọn bộ OCR phù hợp với chữ nhỏ, chữ nghiêng hoặc phông chữ cách điệu.

**Why this priority**: Tên và phiên bản thực tế giúp người dùng hiểu bộ OCR nào đang đọc màn hình và dự đoán thời gian chờ.

**Independent Test**: Mở bộ chọn OCR trên bản Windows có cài RapidOCR và bản thiếu RapidOCR. So thông tin hiển thị với bộ OCR của từng bản rồi chạy lại tập ảnh kiểm thử.

**Acceptance Scenarios**:

1. **Given** RapidOCR dùng mô hình PP-OCR, **When** người dùng mở thông tin OCR, **Then** tên hiển thị ghi **RapidOCR**, kèm phiên bản RapidOCR, tên hoặc thế hệ mô hình phát hiện và nhận dạng chữ đang dùng, và chế độ hỗ trợ.
2. **Given** OCR tùy chọn thiếu hoặc lỗi khi tải, **When** người dùng dịch, **Then** ứng dụng báo rõ OCR đang chạy nếu dùng được bộ dự phòng, hoặc hướng dẫn cách khắc phục nếu không có bộ OCR khả dụng. Live dùng Windows OCR mặc định.
3. **Given** cùng tập ảnh có bản chép chuẩn, **When** đối chiếu Windows OCR, RapidOCR đang dùng và phiên bản thay thế nếu có, **Then** đánh giá ghi phiên bản, thiết bị, tỷ lệ lỗi ký tự và thời gian trên cùng ảnh, kèm kết luận bộ nào phù hợp với dịch một lần và Live.

---

### User Story 4 - Chọn bộ dịch Anh → Việt (Priority: P2)

Người dùng chọn Firefox Translations hoặc Hy-MT để dịch trên máy và chọn Google Dịch khi muốn sử dụng dịch vụ trực tuyến.

**Why this priority**: Người dùng có thể chọn cách dịch phù hợp với chất lượng, tốc độ và kết nối hiện có.

**Independent Test**: Dịch cùng một cửa sổ bằng từng lựa chọn và kiểm tra trường hợp thiếu mô hình hoặc mất mạng.

**Acceptance Scenarios**:

1. **Given** Firefox Translations và Hy-MT đã sẵn sàng, **When** người dùng dịch một lần bằng từng bộ dịch trong lúc ngắt mạng, **Then** mỗi bộ trả bản dịch tiếng Việt trong ScreenTrans và kết quả ghi đúng bộ dịch. Firefox Translations cũng chọn được cho Live.
2. **Given** Google Dịch đã cấu hình, **When** người dùng chọn nó cho dịch một lần hoặc Live, **Then** giao diện báo chế độ trực tuyến và dịch vụ chỉ nhận văn bản OCR cần dịch. Kết quả hiển thị trong ScreenTrans.
3. **Given** bộ dịch đã chọn thiếu mô hình, thiếu cấu hình, không kết nối được hoặc hết thời gian chờ, **When** người dùng bắt đầu dịch, **Then** giao diện nêu nguyên nhân và cách thử lại hoặc đổi sang bộ dịch khả dụng. Mọi lần chuyển từ dịch tại máy sang trực tuyến cần thao tác chọn của người dùng.
4. **Given** người dùng lưu Hy-MT cho dịch một lần, **When** họ bật Live, **Then** Live dùng lựa chọn đã lưu riêng cho Live. Giao diện ghi Hy-MT chỉ hỗ trợ dịch một lần và giữ các lựa chọn dịch đang có.

### Edge Cases

- Khi nhiều cửa sổ trùng tên hoặc máy có nhiều màn hình, bộ chọn hiển thị tên ứng dụng hoặc số màn hình để phân biệt từng nguồn.
- Khi cửa sổ bị che và nội dung riêng của nó không thể lấy được, Live báo nguồn tạm thời không khả dụng và không OCR cửa sổ che phía trên. Màn hình bị ngắt kết nối cũng không dẫn tới tự chuyển nguồn.
- Khi nguồn bị hệ thống chặn hoặc ảnh không có chữ, ứng dụng phân biệt **Không thể chụp nguồn** với **Không tìm thấy chữ** và cho phép thử lại.
- Khi trang web hoặc game tự sắp xếp lại giao diện, **Dịch vùng** vẫn dùng vị trí tương đối trong nguồn. Người dùng có thể chọn lại vùng nếu chữ chuyển sang khu vực khác. Vùng được giới hạn trong nguồn đã chọn.
- Với chữ sát mép dưới, lớp phủ có thể mở rộng lên phía trên và vẫn che khối tiếng Anh. Cỡ chữ 100% lấy từ chiều cao dòng tiếng Anh nhận diện được. Nếu tăng cỡ hoặc bản dịch quá dài, chế độ đã chọn quyết định ưu tiên mở rộng hay thu nhỏ. Trường hợp vượt sức chứa ở cỡ đọc được phải cuộn trong chính khung.
- Kết quả đang chờ và lớp phủ cũ được bỏ khi đổi nguồn, đổi phạm vi, dừng Live hoặc thoát. Khi Live tính lại vùng vì nguồn di chuyển hoặc thay đổi kích thước, bản dịch ở vị trí cũ được gỡ.
- Khi Windows gộp biểu tượng vào vùng biểu tượng ẩn, người dùng mở lại ứng dụng từ đó. Vị trí vùng thông báo theo bố cục thanh tác vụ Windows.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Cửa sổ chính MUST sắp theo thứ tự trạng thái, nhóm **Nguồn chụp** và **Phạm vi dịch**, nút **Dịch một lần** và **Bật/Dừng Live**, nhóm **OCR và bộ dịch**, rồi hàng thao tác có **Cài đặt** và **Thoát**. Nút **Thoát** MUST tách khỏi thao tác dịch. Các điều khiển MUST có nhãn đọc được, hỗ trợ Tab/Enter và hiển thị vị trí bàn phím đang chọn.
- **FR-002**: Nút X và Alt+F4 trên cửa sổ chính MUST ẩn cửa sổ về biểu tượng trong vùng thông báo Windows. Biểu tượng và mục **Mở ScreenTrans** MUST khôi phục cửa sổ và trạng thái phiên. Phím tắt và Live đang bật MUST tiếp tục hoạt động.
- **FR-003**: **Thoát** từ cửa sổ chính hoặc menu khay MUST kết thúc tiến trình ScreenTrans, dừng thu ảnh và dịch, giải phóng phím tắt, đóng lớp phủ và gỡ biểu tượng khay, kể cả khi đang có tác vụ dịch.
- **FR-004**: Bộ chọn **Nguồn chụp** MUST cho phép xác nhận một cửa sổ cụ thể hoặc một màn hình. Cùng một nguồn MUST hỗ trợ hai **Phạm vi dịch** là **Dịch vùng** và **Dịch toàn bộ** trong cả hai chế độ dịch một lần và Live. Đổi phạm vi MUST giữ nguồn. Khi chưa có nguồn hoặc chưa có vùng hợp lệ cho **Dịch vùng**, nút dịch và phím tắt MUST mở bước chọn còn thiếu và chờ xác nhận. Hủy MUST giữ thiết lập và phiên đang hoạt động. Giao diện MUST hiện tên hoặc số nhận diện nguồn, phạm vi và trạng thái phiên.
- **FR-005**: **Dịch vùng** MUST giới hạn OCR trong phần vùng nằm bên trong nguồn. Vùng hợp lệ MUST được xác nhận cho chính nguồn đó. **Dịch toàn bộ** MUST đọc toàn bộ khung hình hiện tại của cửa sổ hoặc màn hình đã chọn. Nguồn cửa sổ MUST giữ nguyên khi đổi tiêu điểm, di chuyển, đổi kích thước hoặc đổi màn hình. Nguồn màn hình MUST giữ nguyên khi con trỏ hoặc cửa sổ di chuyển. OCR MUST bỏ qua lớp phủ dịch của ScreenTrans.
- **FR-006**: Live MUST cập nhật vị trí và kích thước vùng theo tỷ lệ của nguồn khi nguồn thay đổi kích thước, vị trí hoặc tỷ lệ hiển thị. Live MUST cho người dùng dừng bất cứ lúc nào. Khi nguồn mất khả dụng, phiên MUST tạm dừng, xóa lớp phủ cũ và báo nguyên nhân. Phiên MUST tự tiếp tục khi cùng cửa sổ có thể đọc lại và MUST chờ xác nhận khi cửa sổ bị đóng hoặc màn hình bị ngắt kết nối. Đổi nguồn hoặc phạm vi MUST bỏ kết quả đang chờ của lựa chọn cũ.
- **FR-007**: Mục OCR và hướng dẫn Windows MUST ghi đúng tên bộ OCR, phiên bản RapidOCR và mô hình phát hiện, nhận dạng chữ dùng trong bản phát hành. Tên và phiên bản MUST khớp với bản Windows được kiểm thử. Giao diện MUST báo bộ OCR thực sự được sử dụng nếu xảy ra chuyển dự phòng.
- **FR-008**: Đánh giá OCR MUST so sánh Windows OCR với RapidOCR thực tế trên Windows, đo tỷ lệ lỗi ký tự và độ trễ trung vị, phân vị 95. Nếu đổi phiên bản, MUST đối chiếu cả phiên bản cũ và mới trên cùng tập ảnh và nêu ảnh hưởng tới dịch một lần và Live. Windows OCR MUST tiếp tục là mặc định cho Live.
- **FR-009**: ScreenTrans Windows MUST cho người dùng chọn **Firefox Translations**, **Google Dịch** và **Hy-MT** cho bản dịch Anh → Việt trong ứng dụng. Firefox Translations và Google Dịch MUST hỗ trợ dịch một lần và Live. Hy-MT MUST hỗ trợ dịch một lần. Các lựa chọn dịch đang có MUST tiếp tục sử dụng được.
- **FR-010**: Giao diện MUST hiển thị bộ dịch đang dùng, trạng thái sẵn sàng và dấu hiệu **Trên máy** hoặc **Trực tuyến**. Thiết lập bộ dịch của dịch một lần và Live MUST được lưu riêng theo hồ sơ. Sau khi đổi bộ dịch, kết quả MUST thuộc bộ dịch mới.
- **FR-011**: ScreenTrans MUST xử lý OCR trên máy và chỉ gửi văn bản nhận dạng cần dịch đến Google sau khi người dùng chọn Google Dịch. Các lựa chọn dịch tại máy MUST hoạt động khi ngắt mạng sau lần chuẩn bị đầu tiên. Nếu dịch thất bại, ứng dụng MUST nêu bước khôi phục và chỉ gửi nội dung cho dịch vụ trực tuyến mà người dùng đã chủ động chọn.
- **FR-012**: Với **Dịch vùng** và **Dịch toàn bộ**, ở cả dịch một lần và Live, mỗi bản dịch MUST đè lên đúng khối tiếng Anh, giữ hướng chữ và nằm trong màn hình. Cỡ chữ mặc định **100%** MUST dựa trên cỡ chữ tiếng Anh nhận diện được và người dùng MUST có thể tăng cỡ chữ. **Luôn trong màn hình** MUST ưu tiên giữ cỡ đã chọn bằng cách mở rộng khung trong phần màn hình còn chỗ. **Thu nhỏ để vừa** MUST ưu tiên giảm cỡ chữ để giữ khung sát chữ gốc. Cả hai MUST hiện đầy đủ nội dung qua xuống dòng và thu vừa khi cần. Nếu văn bản vẫn vượt sức chứa ở cỡ đọc được, lớp phủ MUST cuộn nội dung trong khung đến dòng cuối. Các khối lân cận MUST vẫn đọc được. Dịch một lần MUST dùng một ảnh tại lúc xác nhận thao tác. Nếu tọa độ của ảnh cũ không còn khớp với nguồn hiện tại, ứng dụng MUST bỏ kết quả đang chờ và gỡ lớp phủ của ảnh đó. Giao diện MUST phân biệt tác vụ đang chạy, thiếu chữ, lỗi lấy ảnh và lỗi dịch để người dùng biết khi nào nên đổi nguồn, thử lại hoặc đổi bộ dịch.
- **FR-013**: Giao diện Windows MUST dùng bộ màu cam–than do người dùng cung cấp. Trạng thái tương tác và trạng thái hệ thống dùng đúng các vai trò sau.

| Nhóm | Màu |
|---|---|
| Thương hiệu | Chính `#FF9800`, phụ `#CC5500`, rê chuột `#FF5722`, hiệu ứng sáng `rgba(255, 152, 0, 0.15)` |
| Nền | Trang `#121212`, bề mặt `#212121`, bề mặt nổi `#2C2C2C`, viền `#424242` |
| Chữ | Chính `#E0E0E0`, phụ `#9E9E9E`, chữ trên nút cam `#121212` |
| Trạng thái | Thành công `#2E7D32`, cảnh báo `#FBC02D`, lỗi `#D32F2F` |

### Key Entities *(include if feature involves data)*

- **Nguồn chụp** — Một cửa sổ hoặc màn hình cụ thể đã xác nhận, tên hiển thị, vị trí, kích thước và trạng thái có thể đọc.
- **Phạm vi dịch** — Toàn bộ nguồn hoặc một vùng đã xác nhận với vị trí và kích thước tương đối trong nguồn.
- **Phiên dịch màn hình** — Nguồn chụp, phạm vi dịch, chế độ một lần hoặc Live, bộ OCR và bộ dịch đang dùng, cùng trạng thái phiên.
- **Bộ OCR** — Tên, phiên bản, thế hệ mô hình, chế độ hỗ trợ, bộ dự phòng và kết quả đánh giá độ chính xác, thời gian.
- **Bộ dịch** — Tên, cặp ngôn ngữ, chế độ hỗ trợ, cách xử lý tại máy hoặc trực tuyến và trạng thái sẵn sàng.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Trong 10 lần thử với Live đang bật, bấm X ẩn được cửa sổ và mở lại từ khay trong vòng 2 giây mỗi thao tác. Trong 10 lần thử bấm **Thoát**, bao gồm tối thiểu 5 lần đang xử lý, tiến trình và lớp phủ dừng trong vòng 5 giây.
- **SC-002**: Ít nhất 9/10 người thử lần đầu chọn được nguồn và bắt đầu dịch trong vòng 30 giây. Trong 12 ca có chữ đối chứng, gồm tám tổ hợp nguồn, phạm vi và chế độ cùng bốn ca đổi tiêu điểm, di chuyển cửa sổ, thay đổi kích thước hoặc đổi màn hình có tỷ lệ hiển thị khác, OCR đọc chữ ngoài phạm vi đã chọn 0 lần. Bộ mẫu có chữ thẳng, chữ nghiêng và bản dịch dài. Mọi lớp phủ xuất hiện đều che đúng dòng hoặc khối tiếng Anh tương ứng, giữ hướng chữ và để các khối chữ lân cận còn đọc được.
- **SC-003**: Tên, phiên bản và thế hệ mô hình OCR hiển thị khớp bản Windows được kiểm thử ở 100% cấu hình kiểm tra. Báo cáo so sánh tối thiểu 30 ảnh có chữ chuẩn, gồm ảnh vùng thoại, cả cửa sổ và cả màn hình, với mẫu chữ nhỏ, nghiêng và cách điệu.
- **SC-004**: Cả 3 bộ dịch mới trả bản dịch tiếng Việt đọc được trong ScreenTrans cho 10/10 câu Anh kiểm thử ở chế độ dịch một lần khi đã sẵn sàng. Mỗi bộ dịch mới hỗ trợ Live hiển thị đúng 5/5 lần thay đổi dòng chữ thử nghiệm.
- **SC-005**: Hai lựa chọn dịch tại máy hoàn thành 10/10 ca dịch một lần khi ngắt mạng sau khi chuẩn bị. Trong 10 ca ghi nhận dữ liệu gửi trực tuyến qua luồng Google Dịch, ảnh và nội dung ngoài văn bản OCR cần dịch được gửi 0 lần.
- **SC-006**: Trong cả bốn tổ hợp **Dịch vùng** hoặc **Dịch toàn bộ** với dịch một lần hoặc Live, chạy cả hai chế độ bản dịch dài ở cỡ 100% và 150%. Lớp phủ luôn che chữ gốc và số lần tràn khỏi màn hình bằng 0. Với mẫu vừa ở 100%, lớp phủ dùng cỡ chữ gốc tại 100%. Với mẫu quá dài để vừa ở cỡ đọc được, phần cuộn trong khung hiển thị được dòng cuối.

## Assumptions

- Các yêu cầu và ca nghiệm thu trong đặc tả áp dụng cho Windows 10/11. Cửa sổ game ở chế độ cửa sổ hoặc borderless. **Toàn màn hình** là toàn bộ một màn hình do người dùng xác nhận. **Chia sẻ** là cấp nguồn cho ScreenTrans đọc chữ trên máy.
- Mặc định giữ đường dịch tại máy hiện có. Hồ sơ cũ và phím tắt hiện có tiếp tục dùng được. Mỗi phiên thu ảnh mới dùng nguồn người dùng đã xác nhận trong phiên ứng dụng hiện tại.
- Bản hiện tại đã có nút **Thoát**, hành vi X ẩn xuống khay và phạm vi Live theo vùng, cửa sổ game hoặc màn hình. Thay đổi chính là tổ chức lại bảng điều khiển và cho người dùng chọn nguồn cụ thể, thay cho việc suy ra cửa sổ game hoặc màn hình từ vị trí con trỏ. [Cửa sổ chính](../../windows/app/gui/main_window.py#L164) · [Luồng dịch Live](../../windows/app/main.py#L940)
- Trước nâng cấp, Windows dùng gói `rapidocr_onnxruntime` chưa khóa phiên bản. Bản công khai 1.4.4 mặc định dùng PP-OCRv4 cho phát hiện và nhận dạng chữ. Bản nâng cấp dùng RapidOCR 3.10.0 với PP-OCRv6 Small cho hai bước này và giữ lựa chọn RapidOCR đã lưu. [Phụ thuộc Windows](../../windows/requirements-rapidocr.txt#L1) · [Cấu hình mô hình 1.4.4](https://github.com/RapidAI/RapidOCR/blob/v1.4.4/python/rapidocr_onnxruntime/config.yaml)
- Kết quả OCR trước đây trên 6 ảnh game ghi nhận Windows OCR khoảng 27 ms và 2,4% lỗi ký tự, RapidOCR khoảng 4,9 giây và 7,1% lỗi ký tự. Đây là mốc tham chiếu cho lần đo lại. [Đánh giá OCR ban đầu](../../docs/superpowers/reports/2026-11-17-phase0-results.md#L19)
- Lần đo nâng cấp dùng 30 ảnh vùng thoại giả lập cỡ 550 × 140, gồm chữ nhỏ, ít tương phản và chữ nghiêng, trên Core i5-10300H. Sau lượt khởi động, PP-OCRv6 Small đạt 0% lỗi ký tự, trung vị 407 ms và phân vị 95 là 719 ms. PP-OCRv4 đạt 5,24%, 1.482 ms và 2.360 ms. Windows OCR đạt 0,28%, 10,5 ms và 12,6 ms. Kết quả ủng hộ PP-OCRv6 cho dịch một lần và Windows OCR cho Live. Cần đo thêm trên ảnh game thật và toàn màn hình.
- Firefox Translations dùng mô hình dịch tại máy của Mozilla có hỗ trợ tiếng Việt. Google Dịch dùng dịch vụ Cloud Translation chính thức và cần kết nối cùng cấu hình hợp lệ. [Mô hình Mozilla](https://github.com/mozilla/translations) · [Hỗ trợ tiếng Việt của Firefox](https://www.firefox.com/en-US/firefox/130.0/releasenotes/) · [Ngôn ngữ của Google Cloud Translation](https://docs.cloud.google.com/translate/docs/languages)
- Lựa chọn Hy-MT ban đầu là Hy-MT2-1.8B. Thử nghiệm Windows của dự án ghi nhận bản này được chọn ở 24/33 câu có kết quả so sánh và mất trung bình 1,63 giây mỗi câu trên máy thử, phù hợp để ưu tiên dịch một lần. [Mô hình Tencent](https://huggingface.co/tencent/Hy-MT2-1.8B) · [Thử nghiệm Hy-MT2 trên Windows](../../docs/superpowers/reports/2026-11-24-hy-mt2-windows-spike.md#L14)
