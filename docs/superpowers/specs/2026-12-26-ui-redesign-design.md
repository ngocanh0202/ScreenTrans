# Thiết kế lại giao diện Windows và Android (2026-12-26)

Trạng thái: người dùng đã duyệt (2026-12-26).

Hình mẫu: [trang chính, kiểu A](2026-12-26-ui-redesign/layout-directions.html) và
[ba màn hình còn lại](2026-12-26-ui-redesign/layout-a-screens.html). Mở bằng trình duyệt. Hình quy định bố cục, thứ tự và
tên mục. Chỗ nào chữ trong tài liệu này khác hình thì theo tài liệu.

## Mục đích

Người dùng thấy giao diện hai app "cứ trống trống". Nguyên nhân: mỗi app chỉ là một cột thẻ chứa nút và ô chọn, không có
nội dung nào để nhìn; cửa sổ Windows còn bị khóa ở 520×740. Đợt này dựng lại toàn bộ giao diện của cả hai app, để mở app
ra là thấy game đang chụp và các câu vừa dịch, và hai app nhìn ra ngay là cùng một sản phẩm.

## Quyết định của người dùng

1. Làm lại toàn bộ UI/UX của cả Windows và Android. Android không được khác desktop quá nhiều.
2. Ban đầu muốn dùng MAUI cho desktop. Sau khi biết app viết bằng Python + PySide6, đồng ý giữ PySide6.
3. Bố cục kiểu A: hình nguồn chụp ở giữa, câu vừa dịch bên dưới.
4. Duyệt hình của ba màn hình: lúc chưa chọn nguồn, Lịch sử, Cài đặt.
5. Lịch sử lưu trên máy, còn lại sau khi tắt app.
6. Giữ Qt Widgets và Android View.
7. Mỗi game chỉ chọn bộ dịch **một lần**, không chọn riêng cho Dịch một lần và Live. Phải thấy rõ đang dùng ngoại tuyến hay
   trực tuyến. Độ trễ để người dùng tự quyết. (Bổ sung khi đang làm, sau Task 7.)

## Các hướng đã cân nhắc

**Nền tảng desktop**

| Hướng | Đánh đổi | Kết quả |
|---|---|---|
| Giữ PySide6 | Giữ nguyên phần lõi, ít rủi ro | **Chọn** |
| MAUI làm giao diện, Python chạy ngầm | Thêm lớp giao tiếp, file cài nặng hơn, sửa đóng gói và cập nhật | Bỏ |
| Viết lại bằng C# | Rất nhiều việc, dễ hỏng tính năng đang chạy | Bỏ |

**Cách xây**

| Hướng | Đánh đổi | Kết quả |
|---|---|---|
| Qt Widgets + View, dựng lại màn hình | Không thêm thư viện; hiệu ứng đơn giản, một số thành phần viết tay | **Chọn** |
| Qt Quick + Jetpack Compose | Hiệu ứng mượt hơn; viết lại mọi trang, kể cả bảng nổi trong game | Bỏ |
| Chỉ làm lại Trang chính trước | Có kết quả sớm; app nửa mới nửa cũ | Bỏ |

**Bố cục:** B (dòng hội thoại) trống khi chưa dịch câu nào; C (thư viện game) chỉ có lợi khi chơi nhiều game.

## Phạm vi

**Làm:** mọi trang trong cửa sổ Windows và trong Activity Android, ảnh xem trước trên Trang chính, Lịch sử, và file thiết
kế dùng chung.

**Không làm:** đổi cách chụp, OCR, dịch, Live (trừ việc hai chế độ dùng chung một bộ dịch); đổi hình thức lớp phủ bản dịch trong game; thêm giao diện sáng; thêm
model hay nhà cung cấp; cho phép đổi phím tắt.

**Coi là hỏng nếu:**

- mất một chức năng đang có, hoặc chức năng đó khó tìm hơn trước;
- có màn hình chính nào vẫn trống khi chưa có dữ liệu;
- Live chậm đi vì ảnh xem trước hoặc Lịch sử;
- lời thoại được gửi ra ngoài máy vì Lịch sử.

## Khung chung

- **Windows:** menu bên trái gồm Trang chính, Lịch sử, Thuật ngữ, Phụ đề, Model, và Cài đặt ở đáy. Menu luôn hiện, thay
  cho nút "Quay lại". Cửa sổ kéo giãn được, mở lần đầu 1120×720, nhỏ nhất 900×600, nhớ kích thước lần trước.
- **Android:** thanh dưới gồm Trang chính, Lịch sử, Thuật ngữ, Cài đặt. Phụ đề và Model nằm trong Cài đặt. Trang con có
  nút quay lại; nút Back của máy đóng trang con, rồi về Trang chính, rồi mới thoát.
- Màu nền tối và màu cam hiện có được giữ. Một thành phần (nút chính, ô chọn, thanh chọn đôi, hàng danh sách) có cùng
  hình dạng và cùng cách dùng màu ở hai app.
- Màu cam chỉ dùng cho hành động chính, mục đang chọn và biểu tượng. Mỗi màn hình có tối đa một nút nền cam.
- Bớt khung lồng nhau: phân chia bằng khoảng cách và đường kẻ, không bọc mỗi nhóm trong một thẻ.
- Giữ hai quy tắc cũ của người dùng: icon và chữ nằm cùng nhau giữa nút; **mỗi ô nhập hoặc ô chọn nằm trên một hàng
  riêng, nhãn ở trên**. Quy tắc này thắng hình mẫu ở trang Cài đặt và ở hàng tìm kiếm của Lịch sử.
- Mọi điều khiển dùng được bằng bàn phím trên Windows, có tên cho trình đọc màn hình ở cả hai app. Vùng chạm Android tối
  thiểu 48dp. Chữ thường đạt tương phản 4,5:1.

### File thiết kế dùng chung

`shared/design/tokens.json` là nguồn duy nhất cho màu, cỡ chữ, khoảng cách, bo góc, tên và thứ tự các mục dùng chung.
Mỗi app có test báo lỗi khi giá trị của nó khác file này. Khác biệt có chủ ý (ví dụ hai mục chỉ có trên menu Windows)
được ghi ngay trong file.

## Bộ dịch: một lựa chọn, thấy rõ ngoại tuyến hay trực tuyến

Thay cho hai ô "Bộ dịch, một lần" và "Bộ dịch, Live" trong hình mẫu.

- **Mỗi game có một bộ dịch**, dùng cho cả Dịch một lần và Live. OCR vẫn chọn riêng cho từng chế độ.
- Chỗ chọn gồm hai hàng: thanh chọn đôi **Ngoại tuyến | Trực tuyến**, rồi ô chọn model chỉ liệt kê loại đó kèm trạng thái
  (đã tải, chưa tải, đã có khóa…). Cùng một thành phần ở Trang chính, Cài đặt → Bộ dịch và bảng nổi Android. Menu Model ở
  khay chọn cùng giá trị đó.
- Ngay dưới là một dòng luôn hiện, có biểu tượng và chữ, không chỉ dựa vào màu:
  - ngoại tuyến: "Dịch ngay trên máy, chữ không gửi đi đâu.";
  - trực tuyến: "Chữ trong game được gửi tới <nhà cung cấp>.".
- Cạnh tên game ở Trang chính có nhãn "Ngoại tuyến" hoặc "Trực tuyến · <nhà cung cấp>". Nhãn nói **bộ dịch vừa chạy
  thật**: trực tuyến lỗi và app dùng model trên máy thì nhãn là "Tạm dùng ngoại tuyến", dòng dưới ghi tên model và lý do;
  trực tuyến chạy lại được thì nhãn trở về.
- Bấm **Trực tuyến**: dùng bộ dịch trực tuyến chọn gần nhất nếu còn khóa, không thì bộ dịch đầu tiên có khóa. Chưa có khóa
  nào thì mở nhóm Khóa API và **vẫn ở ngoại tuyến**. Bấm **Ngoại tuyến**: dùng model trên máy chọn gần nhất nếu còn đó,
  không thì model mặc định.
- Chọn model chưa tải hoặc nhà cung cấp chưa có khóa: mở trang Model hoặc nhóm Khóa API, lựa chọn cũ giữ nguyên.
- Bỏ "Model riêng cho Live" của bộ dịch trực tuyến và ô chọn model trên máy mặc định. Giá trị mặc định đã lưu vẫn là model
  dự phòng khi trực tuyến lỗi và là model của game mới.
- Độ trễ do người dùng tự cân nhắc: không chặn, không hộp cảnh báo.
- **Hồ sơ cũ có hai lựa chọn khác nhau:** cùng loại thì lấy của Dịch một lần. Một bên ngoại tuyến, một bên trực tuyến thì
  lấy **ngoại tuyến**, để app không tự gửi chữ của một chế độ mà người dùng chưa cho gửi. File hồ sơ vẫn ghi đủ hai trường
  cũ với cùng giá trị, để bản cũ đọc được.

## Trang chính

### Khi đã có nguồn

Từ trên xuống:

1. Tên game, nhãn ngoại tuyến / trực tuyến, trạng thái (sẵn sàng, đang tải, Live đang chạy, lỗi). Thanh tiến độ hiện ngay dưới khi đang tải.
2. Ảnh nguồn chụp. Bản dịch gần nhất được vẽ đè lên đúng vị trí, vùng dịch có viền. Nút **Chọn vùng dịch…** ở góc ảnh.
3. **Dịch một lần** và **Bật/Dừng Live**. Windows hiện kèm phím tắt.
4. **Vừa dịch:** các câu mới nhất của game này, câu gốc và bản dịch. Bấm một câu thì mở câu đó trong Lịch sử.

**Thiết lập nhanh** gồm: đổi nguồn, phạm vi (vùng / toàn bộ), bộ dịch (một lựa chọn), OCR cho từng chế độ, kiểu bản
dịch, cỡ chữ. Dòng nhỏ "Đang dùng: …" và cảnh báo OCR chậm được giữ dưới ô tương ứng.

- Windows: cột phải. Cửa sổ hẹp hơn 1040 thì cột này xuống dưới nội dung chính.
- Android: phạm vi nằm ngay dưới hai nút chính; phần còn lại nằm dưới "Vừa dịch". Có nút **Dừng chụp** cạnh tên game.

### Ảnh xem trước

- Chỉ cập nhật khi Trang chính đang hiện, tối đa 2 lần mỗi giây, dùng lại khung hình đang có. Không chạy thêm OCR.
- Chỉ nằm trong bộ nhớ, không ghi ra đĩa.
- Mất nguồn hoặc khung hình đen: giữ khung gần nhất, làm mờ và ghi lý do.
- **Android:** khi ScreenTrans che game thì khung mới là chính ScreenTrans, còn khung ngay trước đó thường là màn hình
  chủ. Vì vậy app giữ lại khung đã dùng cho **lần đọc chữ gần nhất** (một lần hoặc Live) và ghi "Hình lần dịch gần nhất".
  Khung lấy trước khi vẽ lớp phủ, nên bản dịch không bị vẽ hai lần. Chưa dịch lần nào thì chỗ này ghi cách mở game và
  bấm nút nổi. Không chụp thêm định kỳ.
- **Windows:** phần xem trước giữ bản sao riêng của khung gần nhất, vì nguồn hết hạn thì khung gốc bị xóa.

### Khi chưa có nguồn

- **Windows:** lưới cửa sổ hoặc màn hình đang mở, có ảnh thu nhỏ. Bấm một ô là dùng ngay nguồn đó, không mở luôn bộ chọn
  vùng như hiện nay. Nếu phạm vi là "vùng" mà chưa có vùng, ảnh xem trước mời **Chọn vùng dịch…**; bấm Dịch hoặc Live lúc
  này cũng mở bộ chọn vùng. Hủy chọn vùng thì vẫn giữ nguồn. Vùng của nguồn không được nhớ sang lần sau, như hiện nay. Hiện tối đa 6 ô, cửa sổ đã
  có hồ sơ đứng trước. **Xem tất cả nguồn** mở bộ chọn đầy đủ hiện có. Danh sách làm mới khi trang được mở và khi cửa sổ
  ScreenTrans quay lại phía trước.
- **Android:** ba bước (hiện trên ứng dụng khác, thông báo, chọn nguồn) với trạng thái từng bước và một nút cho bước tiếp
  theo. Đủ quyền thì hai bước đầu thu thành một dòng.
- Cả hai: bên dưới là **Lần chơi trước** với các câu gần nhất của game chơi gần nhất. Lần đầu dùng app thì chỗ này là ba
  dòng hướng dẫn ngắn.

### Game đang hiện trên Android

- Trang chính theo game của Live đang chạy, nếu không thì game người dùng chọn tay, nếu không thì **game được dịch gần
  nhất**. Màn hình chủ không bao giờ được tính là game.
- Tên game bấm được: mở danh sách để chọn tay hoặc cấp quyền tự nhận game (Usage Access). Hiện hai việc này chỉ có trong
  bảng nổi. Quyền này không bắt buộc nên không nằm trong ba bước chuẩn bị.
- Chưa nhận được game thì tên là "Mặc định", và Lịch sử của game đó gồm mọi game chưa phân biệt được.

## Lịch sử

### Trang

- Danh sách câu của một game, mới nhất trên cùng, có ô chọn game và ô tìm trong câu gốc lẫn bản dịch.
- Chọn một câu để sửa bản dịch và thêm thuật ngữ từ câu gốc, với cùng quy tắc của phần "Sửa bản dịch" hiện nay. Windows
  hiện ở cột phải, Android mở trang con.
- Trên Windows, trang này thay hộp thoại "Sửa bản dịch": `Ctrl+Alt+E` mở Lịch sử với câu mới nhất được chọn. Trên Android,
  "✍ Sửa bản dịch" ở nút nổi vẫn mở ngay trong game.
- Chưa có câu nào: một câu giải thích và nút về Trang chính.

### Dữ liệu

- Mỗi game một file trong `history/` của thư mục dữ liệu, cùng định dạng ở hai app: thời gian, câu gốc, bản dịch, bộ dịch
  đã dùng, chế độ, đã sửa hay chưa.
- Một dòng là **một câu**, đúng đơn vị mà bộ dịch và bản sửa đang tra. Đoạn nhiều câu khi dịch một lần được tách thành
  nhiều dòng theo thứ tự đọc. Tên người nói đứng riêng không được ghi.
- Ghi **mọi câu đã hiện xong**, kể cả câu lấy từ bộ nhớ đệm. Không ghi câu Live còn đang chạy chữ.
- Đọc cả màn hình thì chữ menu cũng được ghi. Không lọc, vì không có cách chắc chắn để phân biệt với lời thoại.
- Đoạn từ phụ đề dịch sẵn được ghi nguyên đoạn, có nhãn "Phụ đề" và **chỉ đọc**: phụ đề luôn được vẽ trước bản sửa nên
  sửa ở đây sẽ không có tác dụng.
- Trùng câu gốc trong cùng game: không thêm dòng, mà cập nhật bản dịch và đưa lên đầu.
- Sửa bản dịch thì dòng tương ứng đổi theo. Vì sửa theo câu, bản sửa có tác dụng ở lần dịch sau. Hiện nay sửa một đoạn
  nhiều câu của "Dịch một lần" được lưu theo cả đoạn và không bao giờ khớp lại; "✍ Sửa bản dịch" trong nút nổi Android
  cũng chuyển sang sửa theo câu để hết lỗi này.
- Giữ 1.000 câu gần nhất mỗi game, bỏ câu cũ nhất trước.
- Ghi đĩa ngoài luồng giao diện và không chặn Live. Dòng hỏng thì bỏ qua, phần còn lại vẫn đọc được.
- Quy tắc trùng câu và cắt bớt có fixture chung trong `shared/fixtures/history/`, cả hai app cùng chạy.

### Quyền riêng tư

- Bật sẵn, chỉ nằm trên máy. Trang Lịch sử ghi rõ điều này.
- **Cài đặt → Dữ liệu** có công tắc **Lưu lịch sử**, nút xóa theo game và xóa tất cả, có hỏi lại.
- Tắt lưu: câu mới chỉ giữ trong phiên, không ghi ra đĩa. Lịch sử cũ còn đến khi người dùng xóa.
- Tách khỏi "Ghi dữ liệu dịch" (`translations.jsonl`): mục đó giữ nguyên mặc định và cách hoạt động.
- Xóa Lịch sử **chỉ xóa Lịch sử**. Chữ trong game còn ở nơi khác: `translations.jsonl` (Windows đang bật sẵn, Android tắt
  sẵn), bộ nhớ đệm và ngữ cảnh LLM trên Windows. Nhóm Dữ liệu ghi rõ điều này. Windows có thêm công tắc "Ghi dữ liệu dịch"
  như Android, giữ mặc định bật.
- Loại `history/` khỏi sao lưu đám mây và chuyển máy tự động của Android. Phần còn lại của sao lưu đó giữ như cũ.
- Bản sao lưu do người dùng tự tạo trong app Android có gồm Lịch sử.

## Cài đặt

Các nhóm, cùng thứ tự ở hai app: **Bộ dịch, Hiển thị, Nhận diện chữ, Khóa API, Model, Phụ đề, Phím tắt, Dữ liệu, Cập
nhật**. Windows bỏ Model và Phụ đề khỏi đây vì đã có trên menu. Android bỏ Phím tắt.

- Windows: danh sách nhóm bên trái, nội dung bên phải. Android: danh sách nhóm kèm giá trị hiện tại, mỗi nhóm một trang.
- **Hiển thị** có khung xem thử dùng đúng cách vẽ bản dịch của app, đổi giá trị là thấy ngay.
- Thay đổi có hiệu lực ngay, không còn nút Lưu chung. Khóa, token, URL và ghi chú game có nút **Lưu** riêng, vì là chữ gõ
  dở.
- Mọi mục trong hộp thoại Cài đặt Windows và SettingsPanel/LlmPanel/DataPanel Android hiện nay đều có chỗ ở một nhóm.
- Nút **Thoát** của Windows nằm ở đáy danh sách nhóm, ngoài ra vẫn có ở khay.

## Các trang còn lại

Thuật ngữ, Phụ đề, Model, chọn nguồn đầy đủ và hộp thoại cập nhật giữ chức năng, chuyển sang khung và thành phần mới.
Mỗi trang có trạng thái trống ghi rõ việc cần làm tiếp.

Bảng nổi trong game của Android dùng chung các trang con với Activity, nên nhận hình thức mới nhưng giữ kích thước, vị trí
và cách đóng. Nút nổi và menu của nó không đổi.

## Ràng buộc

- Windows: Python 3.11, PySide6 Widgets, PyInstaller. Android: View viết bằng Kotlin, minSdk 29, không thêm thư viện giao diện.
- Phím tắt, khay, nút tròn **T**, việc ẩn cửa sổ khi bấm sang app khác, và việc loại cửa sổ khỏi ảnh chụp giữ như cũ.
- Hồ sơ game, thuật ngữ, bản sửa, khóa và cấu hình đang có dùng tiếp được, không cần chuyển đổi.
- Chữ trên giao diện là tiếng Việt.

## Thứ tự làm

1. File thiết kế chung; Lịch sử (lưu, đọc, fixture) ở hai app.
2. Windows: khung cửa sổ và Trang chính, rồi Lịch sử, Cài đặt, các trang còn lại.
3. Android theo cùng thứ tự.
4. README và CHANGELOG.

Không phát hành bản ổn định khi một app mới làm xong một phần.

## Kiểm tra

- Test hiện có của hai app vẫn đạt. Test gắn với bố cục cũ được sửa theo giao diện mới, không xóa phần kiểm tra hành vi.
- Test mới: quy tắc Lịch sử, công tắc lưu, xóa, token chung, trạng thái trống, ảnh xem trước dừng khi trang bị ẩn.
- Lập bảng đối chiếu mọi nút và tùy chọn cũ với chỗ mới của nó trước khi bỏ màn hình cũ.
- Chụp màn hình thật ở Windows 900×600, 1120×720 và tỉ lệ 150%; Android 360dp, chữ hệ thống lớn và màn hình ngang.
- Sửa một câu nằm trong đoạn nhiều câu rồi dịch lại: bản sửa phải hiện.
- Bật Live trên cùng một đoạn trước và sau: thời gian từ lúc chữ đổi đến lúc hiện bản dịch không chậm đi.

## Người xây tự quyết

Cấu trúc file và lớp, cách đưa token vào từng app, định dạng dòng cụ thể của file Lịch sử, số câu hiện ở "Vừa dịch",
khoảng cách chi tiết, hiệu ứng chuyển trang (ngắn, và tắt khi hệ thống yêu cầu giảm chuyển động).
