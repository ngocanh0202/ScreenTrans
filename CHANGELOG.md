# Changelog

## Chưa phát hành

- **Dịch vùng bằng Hy-MT hiện từng câu ngay khi dịch xong (Windows + Android)**, không chờ cả vùng. Câu chưa xong hiện "…".
- **Hy-MT bỏ dở câu không còn ai chờ (Windows + Android)**: khi chữ trong Live trên Windows đã đổi, hoặc khi bạn bấm dịch lại, câu mới được dịch ngay.
- **Android nhớ bản dịch qua các lần mở app** (tối đa 5.000 bản, chỉ nằm trên máy, không có trong bản sao lưu): câu đã gặp hiện lại ngay. Khi tắt Lịch sử, app không ghi thêm; khi xóa Lịch sử, dù của một game, app xóa hết các bản dịch này.

## v0.10.0

- **Thêm model ngoại tuyến Tencent Hy-MT3-1.8B (Windows + Android).** Tải ở trang **Model** (1,35 GB) rồi bấm **Dùng**; app không tự tải. Hy-MT2 trên Windows vẫn còn.
  - Trên Android, model chạy trong một tiến trình riêng, cần máy arm64 có từ 6 GB RAM, và chỉ dùng cho Dịch một lần. Live dùng model Marian bạn dùng gần nhất. Tải dở thì lần sau tải tiếp. Tốc độ trên điện thoại chưa được đo: nếu thấy chậm, hãy chọn lại model cũ.
  - Model rời khỏi bộ nhớ khi bạn đổi bộ dịch. Trên Android, cả khi dừng chụp, 5 phút không dùng, hoặc máy thiếu RAM.
- **Khi bộ dịch đang chọn không dùng được, app tạm dùng model Marian bạn dùng gần nhất**, kể cả khi sau đó bạn đã chuyển sang Hy-MT hoặc Firefox.

## v0.9.0

- **Giao diện mới (Windows + Android).** Hai app có cùng tên mục, thứ tự và màu sắc.
  - Windows có menu bên trái: **Trang chính, Lịch sử, Thuật ngữ, Phụ đề, Model, Cài đặt**. Cửa sổ kéo giãn được và nhớ kích thước lần trước.
  - Android có thanh dưới: **Trang chính, Lịch sử, Thuật ngữ, Cài đặt**. Phụ đề và Model nằm trong **Cài đặt**.
  - Trang chính hiện hình của game, bản dịch gần nhất và các câu vừa dịch. Khi chưa chọn nguồn, trang hướng dẫn bước tiếp theo.
- **Lịch sử (Windows + Android).** App lưu các câu đã dịch của từng game để bạn xem lại, tìm và sửa.
  - Lịch sử **bật sẵn**, giữ 1.000 câu gần nhất mỗi game, chỉ nằm trên máy và không gửi đi đâu.
  - Tắt hoặc xóa ở **Cài đặt → Dữ liệu**. Khi tắt, câu mới chỉ giữ tới lúc thoát app. Xóa Lịch sử không xóa dữ liệu dịch, câu bạn đã sửa và ngữ cảnh của bộ dịch trực tuyến.
  - Trên Android, bản tạo bằng **Sao lưu dữ liệu…** có cả Lịch sử.

**Có thể khác với cách bạn đang dùng**

- **Mỗi game chỉ còn một bộ dịch, dùng cho cả Dịch một lần và Live.** Chọn **Ngoại tuyến** hoặc **Trực tuyến** rồi chọn model. Nhãn trên Trang chính cho biết đang dịch bằng loại nào, kể cả khi bộ dịch trực tuyến lỗi và app tạm dùng model trên máy (Google Dịch thì chỉ báo lỗi).
  - Trước đây bạn chọn hai bộ dịch khác nhau thì app giữ bộ của Dịch một lần. Nếu một bên ngoại tuyến, một bên trực tuyến thì app giữ **ngoại tuyến**; muốn dịch trực tuyến, hãy chọn lại.
  - Không còn ô "Model riêng cho Live" và ô chọn model mặc định. Bộ OCR vẫn chọn riêng cho từng chế độ.
- **Chọn model chưa tải thì app mở trang Model**, không tự tải như trước (trừ model mặc định `opus-mt-en-vi` trên Windows). Tải xong, bấm **Dùng**.
- **Model chỉ được cập nhật khi bạn bấm Cập nhật ở trang Model (Windows).** Trước đây app tự tải bản mới lúc nạp model. Model đang dùng chuyển sang bản mới từ lần mở app sau. Model bạn thêm từ thư mục không bao giờ bị app tự thay.
- **Lịch sử thay hộp thoại "Sửa bản dịch" (Windows).** `Ctrl+Alt+E` mở câu mới nhất, nút **Sửa** mở câu đầu của khối chữ đó. Trên Android, "Sửa bản dịch" ở nút nổi vẫn mở ngay trong game.
- **Cài đặt có hiệu lực ngay**, không còn nút Lưu chung. Riêng những gì bạn gõ (khóa, token, địa chỉ server, tên model, giới hạn mỗi ngày, ghi chú game) có nút **Lưu** riêng.
- **App hỏi trước khi bỏ chữ chưa lưu**, ví dụ khi bạn rời trang Thuật ngữ trong app, hoặc thoát app trên Windows.
- **Chọn nguồn xong không còn mở luôn bước chọn vùng (Windows).** Bấm **Chọn vùng dịch…** trên hình của game, hoặc bấm Dịch một lần hay Bật Live khi chưa có vùng.
- **Dịch từ Trang chính dùng đúng game đang ghi ở đầu trang (Android).** Bấm tên game để đổi. Live giữ game đó tới khi dừng, nên trước khi chơi game khác hãy tắt Live rồi bật lại. Khi đã cho phép tự nhận game, màn hình chủ không còn được tính là game. Đổi nguồn khi Live đang chạy thì Live dừng.
- **Phiên bản và Kiểm tra cập nhật** nằm ở **Cài đặt → Cập nhật**. Nút **Thoát** của Windows nằm trong Cài đặt và ở khay.

**Thêm và sửa**

- **Sửa bản dịch của đoạn nhiều câu nay có tác dụng (Windows + Android).** Trước đây bản sửa được lưu theo cả đoạn nên lần sau không khớp lại. Giờ mỗi câu được sửa riêng và được dùng ở lần dịch sau. Bản sửa cũ của cả đoạn không tự chuyển, hãy sửa lại từng câu.
- **Chuyển sang Ngoại tuyến là app ngừng gửi chữ đi (Windows + Android)**, kể cả khi đang dịch dở hoặc đang kết nối tới máy chủ. Chữ đã gửi đi rồi thì không lấy lại được.
- **Khóa API của Gemini, OpenAI, Claude hoặc Custom server bị từ chối thì app ngừng gửi (Windows + Android)** và dịch tạm bằng model trên máy. App thử lại khi bạn lưu lại khóa, chọn lại bộ dịch, đổi game, mở lại app, hoặc thay đổi thuật ngữ, ghi chú, phụ đề, model hay bộ nhận diện chữ. Riêng Google Dịch (Windows) không tự ngừng và không có dự phòng: mỗi lần dịch vẫn gửi chữ đi, lỗi thì app báo lỗi.
- **Công tắc "Ghi dữ liệu dịch" trên Windows**, ở Cài đặt → Dữ liệu. Tắt thì app không ghi thêm vào `translations.jsonl` và `corrections.jsonl`; file đã có vẫn còn. Mặc định vẫn bật như trước; trên Android vẫn tắt.
- **Xem thử cách hiện bản dịch** ngay trong Cài đặt → Hiển thị khi đổi kiểu, cỡ chữ hay độ tối nền.
- **Không ghi đè lên file thiết lập, thuật ngữ chưa đọc được (Windows + Android).** File bị hỏng thì app đổi tên thành `.bad` để giữ lại và bắt đầu với thiết lập mặc định. Lưu không được thì app báo và giữ nguyên chữ bạn vừa gõ.
- **Sao lưu và khôi phục an toàn hơn (Android).** App tạo xong bản sao lưu rồi mới ghi vào file bạn chọn, và chỉ thay dữ liệu hiện tại sau khi đã đọc xong toàn bộ bản sao lưu. Khôi phục xong, hãy đóng và mở lại app.
- **Model hỏng được tự tải lại (Windows).** Model tải từ danh sách chung mà không nạp được thì app kiểm tra và tải lại những file thiếu hoặc hỏng (cần mạng).
- **Tải model và phụ đề không bị ngắt khi xoay màn hình (Android).** Mỗi lúc chỉ tải một model.
- **Danh sách model và file phụ đề không ghi được ra ngoài thư mục của app (Windows + Android).** Trên Windows, file phụ đề ghi `game.exe` là một đường dẫn sẽ bị từ chối. Trên Android, khôi phục chỉ lấy những file thuộc bản sao lưu của app.
- **Ổ đĩa đầy không còn làm hỏng lần dịch (Windows + Android).** Bản dịch vẫn hiện, app chỉ bỏ qua việc ghi dữ liệu. Trên Android, phụ đề không lưu được thì app báo.
- **Mở app hai lần liền nhau không còn chạy thành hai app (Windows).**
- **Dễ đọc và dễ bấm hơn (Android).** Chữ báo lỗi rõ hơn, ô chọn có mũi tên, nút **Lưu** chỉ sáng khi bạn đã đổi gì đó.

## v0.8.2

- **Mở lại cửa sổ từ nút T (Windows).** Trước đây bấm nút tròn **T** để mở lại thì cửa sổ ẩn ngay. Giờ nút mở được cửa sổ, và nút hiện icon app thay cho chữ "ST".
- **Cập nhật là thay hẳn bản mới, không để lại bản cũ.**
  - Windows: sau khi bản mới được chép vào và khởi động, thư mục sao lưu `ScreenTrans.old-*`, bản giải nén tạm và file zip đều bị xóa. Bản sao lưu chỉ tồn tại trong lúc thay file, để khôi phục nếu chép lỗi. Khi mở app, những gì các bản 0.8.1 trở về trước để lại cũng được dọn.
  - Android: khi mở app, APK đã tải (đã cài hoặc cũ) được xóa.
- **Nút căn giữa (Windows + Android).** Icon và chữ trên nút nằm cùng nhau ở giữa nút, không còn dồn sang trái.
- **Mỗi ô nhập nằm trên một hàng riêng (Windows + Android).** Nhãn ở trên ô, nút ở hàng dưới ô. Áp dụng cho các chỗ sau:
  - Bộ dịch và OCR ("Dịch một lần" / "Live") và Kiểu bản dịch trên trang chính.
  - Key / token.
  - Kho và token Hugging Face.
  - Bản dịch cố định khi sửa bản dịch.
  - Thuật ngữ (Android).
  - Lọc nguồn chụp (Windows).

## v0.8.1

- **Icon app mới (Windows + Android).** Bốn góc khung chọn vùng màu cam quanh chữ **T** trên nền tối. Windows dùng cho file exe, cửa sổ và khay hệ thống. Android có icon launcher (trước đây là icon mặc định của Android), kể cả icon theo màu hệ thống của Android 13.
- **Cửa sổ chính Windows không còn nằm khuất sau app khác.** Bấm sang game hay app khác, thu nhỏ (−) hoặc đóng (X) thì cửa sổ ẩn xuống nút tròn **T** ở góc phải dưới; bấm nút để mở lại.
- **Độ tối nền chỉnh được trên Android.** Cài đặt → Hiển thị → "Độ tối nền (kiểu Dễ đọc)", cùng các mức với Windows (50–100%, mặc định 94%). Live trên Android đậm tối đa 80% để vẫn chạm được vào game (trước đây chỉ 64%). Windows thêm mức 50% và 65%.
- **Phụ đề dịch sẵn (Windows + Android).** Gắn cho mỗi game một file phụ đề đã dịch sẵn, ví dụ xuất từ na-hook:
  - OCR nhận ra đoạn tiếng Anh đang hiện, app vẽ đúng phần tiếng Việt tương ứng, không gọi model dịch.
  - Khung chữ của game cuộn thì bản dịch cuộn theo: neo theo từng đoạn nhỏ, rồi theo tỉ lệ độ dài.
  - Chữ không có trong file vẫn dùng bộ dịch như cũ.
  - Có cho cả Live và Dịch một lần.
  - Trang chính có thẻ "Phụ đề dịch sẵn" để nhập file hoặc bỏ phụ đề. Trên Windows, chưa chọn game thì file được gắn cho game ghi trong `game.exe` của file. Nhận cả file lưu bằng Notepad (có BOM).
- **Chia sẻ phụ đề qua Hugging Face.**
  - Windows tải phụ đề của game lên repo dataset công khai, kèm tên game và phiên bản; token ghi được lưu mã hóa.
  - Windows và Android tải về từ danh sách có tên game, phiên bản, dung lượng và số đoạn.
  - File tải về được kiểm tra mã SHA-256 trước khi dùng.
  - Lần tải lên đầu tiên tự tạo repo; CI `subtitles-repo` cũng tạo repo nếu chưa có.
- **Bỏ "Phân tích game" (Windows).** Trang phân tích, tự phân tích sau N câu, câu dịch tự động và sổ tên người nói tự học đã được gỡ. Tên người nói giờ chỉ tách theo bố cục khung thoại. Thuật ngữ và các câu bạn tự sửa vẫn giữ nguyên.
- **Bản dịch đè đúng lên chữ gốc (Windows + Android).** Live và dịch phủ toàn màn hình vẽ từng dòng tiếng Việt lên đúng dòng tiếng Anh tương ứng: cùng mép trái, cùng khoảng cách dòng của game. Câu dài hơn một chút thì thu nhỏ chữ tối đa 20% thay vì để một chữ rơi xuống dòng mới; chỉ khi vẫn không vừa mới nới khung hoặc thêm dòng bên dưới. Không còn cắt đôi một từ khi xuống dòng (Windows).
- **Chọn OCR và bộ dịch riêng cho Dịch một lần và Live (Windows + Android).** Trang chính có hai hàng cho mỗi thẻ "Bộ dịch" và "Nhận diện chữ", lưu theo từng game. Dưới mỗi ô là dòng nhỏ "Đang dùng: …" cho biết bộ thật sự đang chạy. Khi phải dùng bộ khác thay thế (model chưa tải xong, chưa có khóa API, PaddleOCR không chạy được…), dòng này ghi rõ lý do và app báo một lần. Live giờ dùng đúng OCR đã chọn. Trên Windows, chọn PP-OCRv6 cho Live có kèm cảnh báo chậm.
- **Quản lý model gộp thành một danh sách (Windows + Android).** Ngoại tuyến (các model Marian; trên Windows thêm Hy-MT và Firefox Translations) và Trực tuyến (Gemini, OpenAI, Claude, Custom server; trên Windows thêm Google Dịch). Mỗi dòng có chữ nhỏ cho biết đã tải chưa, có khóa chưa và đang dùng cho chế độ nào. Có các nút Tải về, Dùng cho Dịch một lần, Dùng cho Live, Cấu hình… và Xóa. Xóa model mà game khác đang dùng thì app hỏi lại. Chọn một model chưa tải ở trang chính thì app tải luôn.
- **Bỏ chỗ chọn trùng.** Cài đặt không còn ô chọn OCR (Android) và nút "Chuẩn bị Firefox" (Windows). Trang chính không còn ô "Độ nhận diện"; mục này vẫn nằm trong Cài đặt.

## v0.8.0

- **Giống game trên Windows và Android.** Live và lớp phủ dịch toàn màn hình lấy màu chữ và nền của game. Live cập nhật màu khi lượt OCR sau lấy được mẫu, kể cả khi câu dịch đứng yên.
- **Độ nhận diện chữ.** Windows OCR tự đọc lại khi phát hiện chữ nhỏ. Cả hai nền tảng có mức phóng cố định ×1, ×1,5 và ×2. PP-OCR giữ lượt đọc gốc khi chọn Tự động trên Windows.
- **Dịch Marian trên Android.** Android dùng beam 2 như Windows, đã đối chiếu token với Python trên cùng model ONNX.

## v0.7.0

- **Live dịch ngay (Windows)**: bật Live hoặc tự động dịch là chạy ngay, không còn phải chờ hay thao tác thêm mới bắt đầu dịch. Game đứng yên vẫn giữ khung hình cuối để dịch; nguồn bị che/thu nhỏ tạm thời thì Live tự chạy lại khi đọc được trở lại.
- **Hiện tiến trình tải (Windows + Android)**: bấm Live hoặc Dịch sẽ nạp sẵn model dịch (kể cả Hy-MT, Firefox) và OCR, hiển thị từng bước "Đang tải model dịch… x/y MB", "Đang nạp model dịch…", "Đang khởi động OCR…" rồi "Sẵn sàng". Nạp lỗi thì báo lỗi kèm nút **Thử lại**, không chặn dịch. Android hiện cùng các bước khi Live, dịch toàn màn hình và dịch vùng; nạp lại lỗi không còn treo ở "đang tải".
- **Icon nút trên nền nhấn / khi được chọn**: icon chuyển sang **màu tối giống màu chữ** trên nền cam, không còn icon cam trùng màu nền (Android: nút chọn phạm vi Live, kiểu hiển thị, bộ OCR) hay icon sáng khó đọc (Windows: nút hành động chính, nút phạm vi đang chọn, nút Lưu / Cập nhật ngay). Bỏ chọn trả lại màu icon ban đầu.

## v0.6.4

- **Nhãn không còn icon (Android)**: tiêu đề, card và nhãn trên màn hình chính / Cài đặt chỉ còn chữ; icon chỉ nằm trên nút và ô chức năng.
- **Icon nút khớp chức năng (Windows + Android)**: mọi nút dùng Material Icons Outlined đúng hành vi — quay lại, chụp nguồn, chọn vùng, Live/dừng, sao chép, sửa, xoá, lưu, tải model, sao lưu/khôi phục/chia sẻ dữ liệu, cập nhật, tăng/giảm… Windows bỏ emoji và ký tự giữ chỗ khỏi chữ nút; hàng model riêng tư hiển thị icon khoá thay vì chữ khoá trong tên.
- **Kiểm thử icon**: Windows đối chiếu hình dạng và render toàn bộ SVG đóng gói, kiểm tra icon trên các nút màn hình chính và tham chiếu drawable Android.

## v0.6.3

- **Outline icon rõ nghĩa trên Windows + Android**: thay toàn bộ hình vuông/chữ nhật giữ chỗ bằng Material Icons Outlined cho nhãn và nút trên màn hình chính, Cài đặt; giữ kích thước và màu theo theme. Bản Windows đóng gói đủ SVG và tự kiểm tra render khi chạy packaged self-test.
- **Cập nhật và Cài đặt**: hộp thoại cập nhật trên cả hai nền tảng hiển thị ghi chú phát hành; sửa lỗi crash khi mở Cài đặt đầy đủ trên Android do các thành phần cập nhật được khởi tạo sai thứ tự.

## v0.6.2

- **Nút cập nhật chuyển vào Cài đặt (Windows + Android)**: nút **Cập nhật / Kiểm tra cập nhật** nằm ở **cuối màn hình Cài đặt**, không còn ở màn hình chính; **Windows bỏ khỏi khay**. Giữ nguyên logic kiểm tra/tải/cài + kiểm tra thủ công. Thêm **số version nhỏ bên phải header "ScreenTrans"** (cả hai nền tảng).

## v0.6.1

- **Nút "Kiểm tra cập nhật" thủ công (Windows + Android)**: bấm nút trên cửa sổ chính / khay (Windows) hoặc trên màn hình chính (Android) để kiểm tra ngay bản phát hành ổn định mới nhất, **không bị giới hạn 24h** của kiểm tra tự động. Có bản mới → hiện hộp thoại cập nhật (Cập nhật ngay / Để sau); không có → báo "Bạn đang dùng phiên bản mới nhất." Bản dev / chưa ký không kiểm tra. Nút trên Android luôn hiện; khi đang có bản mới / đang tải / sẵn sàng giữ hành vi cũ. Kiểm tra thủ công không ảnh hưởng mốc thời gian kiểm tra tự động.

## v0.6.0

- **Giao diện (cả hai nền tảng)**: Android và Windows dùng **Outline icon** trước mỗi nhãn trong màn hình chính và cài đặt, màu icon lấy từ theme hiện tại của app.

## v0.5.2

- Phát hành ZIP Windows và APK Android đã ký để kiểm tra cập nhật từ v0.5.1 qua GitHub công khai.

## v0.5.1

- **Windows** có ảnh xem trước khi chọn nguồn, bộ chọn vùng toàn màn hình và lớp phủ bám vị trí từng nhãn OCR. Nút **X** đóng về khay. Nút **Thoát** dừng ứng dụng.
- **Android** có màn hình chính và trang Cài đặt theo bố cục Windows. Có thể chọn model, đổi phạm vi và bật Live từ màn hình chính.
- **Bộ dịch** dùng tiêu đề màu cam cho các nhóm **Ngoại tuyến** và **Trực tuyến**. Trên Windows, tải **Tencent Hy-MT2-1.8B** từ **Quản lý model ngoại tuyến** để dùng cho dịch một lần hoặc Live.
- **Cập nhật** trên cả hai nền tảng theo phiên bản ổn định. Bản phát hành gồm ZIP Windows và APK Android đã ký.

## v0.2.0

- **Sửa Live vùng (Windows) dịch sai chỗ / ngoài vùng**: vùng Live giờ thuộc về cửa sổ nằm dưới vùng vừa chọn, không phải cửa sổ đang ở trước đó (mở app từ taskbar/tray từng làm taskbar `explorer.exe` thành "game", vùng bị tính theo dải taskbar rồi bị cắt). Taskbar / desktop / Start không bao giờ được nhận là game. Hoàn tác thay đổi tọa độ màn hình phụ (gốc màn hình trong Qt là điểm ảnh thật).
- **OCR PaddleOCR**: Windows — bản exe đóng gói kèm RapidOCR (PaddleOCR) nên chọn được trong "Bộ OCR"; engine chưa cài hiện "— chưa cài" và không chọn được thay vì âm thầm quay về Windows OCR. Android — nạp thư viện OpenCV (trước đây chưa bao giờ nạp nên PaddleOCR luôn lỗi), dùng gói OpenCV chính thức `org.opencv:opencv`, đọc ảnh tối đa 1280 px (nhanh hơn nhiều), bỏ dòng nhiễu độ tin cậy thấp; Paddle không khởi động được hoặc lỗi 3 lần liên tiếp → tự chuyển sang ML Kit và báo.
- **Thông báo cập nhật**: Windows — hộp thoại "Có bản cập nhật mới" trước đây lỗi ngay khi mở (sai tham số) và nút ⬆ "Tải cập nhật" không làm gì; giờ hộp thoại hiện không chặn app, "Cập nhật ngay" tải ở nền, "Để sau" chỉ bỏ hỏi lại bản đó (nút ⬆ vẫn cập nhật được), chữ đọc được trên nền sáng. Android — không hiện hai hộp thoại chồng nhau / mỗi lần quay lại app, "Cập nhật ngay" tải luôn (trước phải bấm thêm "Tải cập nhật"). Cả hai: tải lỗi thì nút / ô ⬆ vẫn còn để thử lại (trước biến mất tới lần kiểm tra sau 24 giờ).
- **Giao diện Cài đặt**: Windows — trang Cài đặt vừa khung cửa sổ 460 px (trước rộng cố định 520 px nên bị cắt), chia thẻ Hiển thị / OCR / Dịch / LLM / Game / Phím tắt, nút Lưu / Hủy. Android — Kiểu bản dịch và Khi bản dịch dài về lại hai nút ngang; Bộ OCR là hai lựa chọn có mô tả.

- **Windows: 🔍 Phân tích game**: app ghi mọi câu thoại đã hiện kèm người nói (`data_dir/analysis/`, chỉ trên máy); bấm "Phân tích game" (cửa sổ chính / tray / Cài đặt) để LLM của bạn (Gemini / OpenAI / Claude / Custom server — nay nhận cả URL chuẩn OpenAI `/v1` như LM Studio) tổng hợp nhân vật, xưng hô, thuật ngữ và dịch lại tối đa 150 câu theo ngữ cảnh; báo trước số ký tự, tôn trọng hạn mức ngày. Duyệt bằng ô tick rồi áp dụng: thuật ngữ mới (không bao giờ thay thuật ngữ của bạn), ghi chú game cho LLM, và **câu dịch tự động** dùng cả khi offline (sau câu bạn tự sửa, trước cache / model; đổi thuật ngữ thì các câu liên quan bị xóa để đề xuất lại). **Danh sách người nói tự học** khi chơi (≥ 3 lần, bỏ từ thông dụng) để tách tên dính vào lời thoại ("Sonetto I will…", "Vertin: …", tên bên cạnh / sát lời thoại); xem / xóa trong trang Thuật ngữ. Tùy chọn "Tự phân tích khi có N câu mới" (Cài đặt, mặc định tắt): kết quả chờ duyệt. Tùy chọn gửi kèm 3 ảnh khung thoại Live gần nhất (chỉ trong RAM) cho engine nhận ảnh. Android chưa có.

- **Danh sách model riêng tư (Windows + Android)**: notebook train xong (dữ liệu của bạn) tự export bản Windows + Android với tên riêng và đưa lên kho Hugging Face riêng tư `anhbui02/screentrans-models-private` (chỉ khi tốt hơn model bắt đầu; lần đầu tạo danh sách, các lần sau gộp; không bao giờ vào kho công khai). Hai app có ô token Hugging Face chỉ đọc (mã hóa: DPAPI / Android Keystore) trong Quản lý model: hiện thêm model 🔒, tải và kiểm SHA-256 như model thường. Token chỉ gửi tới huggingface.co — chuyển hướng sang CDN đi không kèm token. Model dữ liệu mở + dữ liệu của bạn đổi tên thành `screentrans-en-vi-mine` (không trùng model công khai).

- **Train model chung cho thoại game và model theo game / phiên bản**: notebook có `MODE` (`open` / `general` / `game`), đọc dữ liệu theo `<game>/<phiên bản>/`, phiên bản mới lặp nhiều hơn và dùng để chấm, model chung giới hạn mỗi game 50k cặp; tên model và repo riêng tư tự đặt (`screentrans-games`, `screentrans-<game>-<phiên bản>`). Mới: `training/export_app_data.py` xuất câu bạn sửa (và câu dịch tự động đã duyệt) theo game; `models.export --name` để mỗi model có tên riêng (không dùng chung cache). Android chưa nạp được model riêng tư.

- **Windows chỉ một cửa sổ, một app**: Cài đặt, Thuật ngữ, Quản lý model và Sửa bản dịch mở thành **trang trong cửa sổ chính** (← Quay lại), không còn cửa sổ chồng lên nhau; mở lại cùng trang thì quay về trang đang mở. Sửa bản dịch bằng `Ctrl+Alt+E` lúc đang chơi: cửa sổ hiện trên game, đóng trang là ẩn lại. Mở exe lần nữa khi app đang chạy → chỉ hiện cửa sổ của app đang chạy (không có app thứ hai, tray/phím tắt không bị đăng ký hai lần).

- **Sửa cập nhật nightly**: `apply.cmd` không còn chứa đường dẫn (cmd đọc file .cmd theo code page OEM nên đường dẫn có dấu tiếng Việt / `%` bị hỏng) — đường dẫn truyền qua biến môi trường; gọi `tasklist`/`find`/`ping` theo đường dẫn System32 (Git/MSYS trong PATH làm bỏ qua bước chờ app cũ thoát), chờ bằng `ping` thay `timeout` (thoát ngay khi không có console); chạy với thư mục làm việc là thư mục của script. Chỉ giữ **một** backup `.old-*` (bản cũ hơn bị xóa), tên có giây. Android: asset có `"digest": null` không còn làm app không bao giờ báo bản mới.

- **Windows: cửa sổ chính gọn hơn, bỏ kiểu "Giống game" và tùy chọn bản dịch dài**: cửa sổ chia thẻ Dịch / Hiển thị / Nhận diện chữ / Công cụ, rộng 460 px, co được tới 340 px; chọn phạm vi Live (Vùng / Cả màn hình) và **✎ Chọn vùng Live…** ngay trong cửa sổ (trước chỉ có ở tray), thêm nút **✏ Sửa bản dịch**. Bản dịch luôn là chữ trắng trên nền tối (hồ sơ cũ để "Giống game" cũng vẽ kiểu này); bản dịch dài luôn kéo dài khung. Nền **tối hơn**: màu gần đen, mặc định 94% (trước 85%), chỉnh được ở "Độ tối nền" (80 / 88 / 94 / 100%).

- **Windows: "Độ nhận diện chữ" cho OCR**: Windows OCR không có độ nhạy riêng; cài đặt mới phóng ảnh ×1 / ×1,5 / ×2 trước khi đọc (chữ nhỏ đọc tốt hơn, chậm hơn 2–3 lần), có hiệu lực ngay cho cả dịch 1 lần và Live. Số đo: `docs/superpowers/reports/2026-11-25-ocr-upscale.md`.

- **Tự động cập nhật kênh nightly (Windows + Android)**: app kiểm tra bản mới khi mở (tối đa 1 lần/24h), tải nền có kiểm chứng SHA-256/zip và cập nhật bằng 1 chạm. Windows: nút "Cập nhật & khởi động lại" trong cửa sổ chính + tray, thư mục cũ giữ làm backup `ScreenTrans.old-*`. Android: tile ⚙ → ⬆ Cập nhật mở trình cài đặt hệ thống (chỉ bản ký keystore release). Hai workflow đăng tag riêng `nightly-windows`/`nightly-android`, run trễ tự bỏ publish; Android `versionCode` = run number. Kèm **Sao lưu/Khôi phục dữ liệu** (⚙ → 📊 Dữ liệu, zip qua SAF, chống zip-slip) để đổi chữ ký 1 lần không mất dữ liệu. Runbook: `docs/superpowers/reports/2026-11-24-auto-update-runbook.md`.

- **Android ghi dữ liệu dịch phục vụ fine-tune**: màn hình mới ⚙ → **📊 Dữ liệu** với công tắc "Bật ghi dữ liệu" (**mặc định tắt**) ghi cả `translations.jsonl` (cặp câu máy dịch mới, kèm model + game, không ghi cache hit) lẫn `corrections.jsonl` (trước đây ghi luôn, giờ cũng theo công tắc) — cùng schema Windows; nút **Chia sẻ** từng file JSONL (FileProvider) để đưa lên PC/Kaggle làm `EXTRA_TSV`.

- **Loại Vinai khỏi app** (người dùng xác nhận 2026-11-24: Vinai yếu hơn Opus): workflow `models` không export/verify Vinai nữa và `models.manifest --remove vinai-en2vi` xoá nó khỏi manifest Hugging Face ở lần publish tới, nên app không còn hiện Vinai để tải/chọn (bản đã tải trước đó vẫn dùng/xoá được; Vinai vẫn là comparator offline trong `models/registry.py`). `--remove` bắt buộc `--merge-from` để không publish catalog thiếu model khi nguồn merge không đọc được.

- **Notebook fine-tune backup model private**: `training/kaggle_finetune.ipynb` train với `EXTRA_TSV` (dữ liệu LLM riêng) giờ được đăng lên `PRIVATE_PUSH_TO` — repo Hugging Face **private** — kèm `training_metadata.json` (base model, file EXTRA_TSV, số cặp, điểm chrF/BLEU base/fine-tuned); không bao giờ đẩy model private lên `PUSH_TO` public hay manifest của app.

- **Công cụ phát hành model Windows**: workflow `models` export + verify Opus/Vinai CT2 rồi đăng lên Hugging Face, merge giữ các model đã có; sửa `models.manifest --merge-from` để model mới luôn được stage dưới đúng ID/định dạng của nó và từ chối publish khi không đọc được/kiểm chứng được manifest nguồn (không làm mất catalog hiện có khi mạng lỗi).

- **Đổi tên hiển thị "Kaggle" → "Custom server"** ở cả Windows và Android (dropdown engine dịch LLM, label URL, thông báo lỗi); mã cấu hình `kaggle` giữ nguyên nên hồ sơ/cài đặt cũ không đổi.

- **Đổi mặc định Windows**: model dịch mặc định từ `vinai-en2vi` sang `opus-mt-en-vi` cho bản cài mới; `vinai-en2vi` vẫn là comparator khi đánh giá (người dùng đã lưu model thì giữ nguyên lựa chọn). *(Đến 2026-11-24 Vinai bị loại khỏi app — xem mục đầu.)*

- **Windows có cửa sổ chính theo UI Android**: mở app là thấy cửa sổ trên taskbar với các nút Dịch vùng / Toàn màn hình / Live, cài đặt nhanh (kiểu dịch, cỡ chữ, bản dịch dài, OCR) và công cụ Dịch bằng / Thuật ngữ / Model. X hoặc thu nhỏ chỉ ẩn xuống tray, Live và phím tắt vẫn chạy; click tray để mở lại, chọn Thoát mới dừng app.

- Live kiểu "Giống game": cỡ chữ bản dịch không còn to nhỏ theo từng câu — cỡ được nhớ theo vị trí như màu (chiều cao dòng OCR phụ thuộc chữ cái: "Thy" cao hơn "ace"); chỉ đổi khi chữ gốc đổi cỡ thật (> 30%).

- Live kiểu "Giống game": màu bản dịch không còn đổi liên tục — màu được nhớ theo vị trí (lưới 6×6 của vùng Live, theo loại tên / lời thoại), câu sau trong hộp thoại dùng lại màu câu trước; lấy màu thất bại (chữ đang hiện dần) thì lần sau lấy lại.

- Android: màn hình mở app có luôn **Cài đặt** (kiểu bản dịch, cỡ chữ, bản dịch dài, 🌐 Dịch bằng, 📖 Thuật ngữ, 🧠 Model) dưới nút Bắt đầu; đổi khi đang chạy được áp dụng ngay. Bảng nổi có nút **⏻ Tắt**.

- **Quản lý model** (Windows: Cài đặt → "Quản lý model…" / menu khay Model; Android: ⚙ → 🧠 Model): danh sách model trên Hugging Face (`anhbui02/screentrans-models`) và model trên máy — tải về (có tiến trình, kiểm tra SHA-256), cập nhật, xóa, dùng; Windows thêm được model tự export từ thư mục. `models.manifest --upload` đưa model lên repo.

- **Xem / sửa bảng thuật ngữ** của game trong Cài đặt (Windows: nút "Xem / sửa thuật ngữ…" và menu khay "Thuật ngữ của game…"; Android: ⚙ → 📖 Thuật ngữ): thêm, sửa, xóa; để trống bản dịch = giữ nguyên; áp dụng ngay.
- Live: câu gốc ngắn không còn làm bản dịch rớt chữ cuối xuống dòng (khung nới rộng khi cần); các bản dịch không còn đè lên nhau.

- **Công cụ huấn luyện model dịch (Phase 6)**: notebook Kaggle tinh chỉnh `opus-mt-en-vi` bằng dữ liệu giấy phép mở (ghi giấy phép kèm model), export bằng `models.export --hf-id`; công cụ tạo dữ liệu riêng từ LLM bằng key của bạn (không phát hành). Xem `training/README.md`.

- **Dịch bằng mô hình lớn qua mạng (Windows)**: chọn theo game trong Cài đặt → "Dịch bằng": Gemini, OpenAI, Claude (mặc định `claude-opus-5-5`, đổi được) hoặc Custom server (`training/kaggle_serve.ipynb`). Gửi kèm 3 câu trước, người nói và thuật ngữ của game; Live gom các câu của một lần đọc vào một lần gọi. Lỗi / quá thời gian (Live 2,5 s, dịch 1 lần 6 s) / hết hạn mức → dùng model trên máy ngay, thử lại server sau 30 s; sai key → báo, không thử lại. Key mã hóa DPAPI; giới hạn ký tự mỗi ngày.
- **Dịch bằng mô hình lớn qua mạng trên Android**: ⚙ → "🌐 Dịch bằng" chọn theo game (Gemini / OpenAI / Claude / Custom server), cùng ngữ cảnh, ghi chú game, câu đã sửa làm ví dụ, tự dùng model trên máy khi lỗi, giới hạn ký tự mỗi ngày như Windows; key mã hóa bằng Android Keystore. Màn "Sửa": chạm chữ ở câu gốc để thêm thuật ngữ, có gợi ý tên riêng.
- **Ngữ cảnh game cho LLM (Windows)**: ghi chú game (bối cảnh, nhân vật, cách xưng hô) trong Cài đặt; 10 câu trước kèm người nói, lưu riêng từng game (mở lại app vẫn còn, không lẫn giữa các game); các câu bạn đã sửa được gửi làm ví dụ giọng dịch. Xóa được key đã lưu; khi máy chủ lỗi, Live vẫn hiện từng câu bằng model trên máy.
- **Sửa bản dịch: chọn chữ thay vì gõ**: bấm / Shift+bấm / kéo các từ của câu gốc → "Giữ nguyên" hoặc "Dịch cố định"; gợi ý tên riêng một chạm.
- **Bản dịch luôn hiện đủ**: không cắt bằng "…" nữa, bỏ nút ⤢ (Android). Khung giữ cỡ chữ gốc và dài ra theo nội dung, được tràn ra ngoài chữ gốc; gần đáy màn hình thì đẩy lên. Chế độ "Thu nhỏ chữ" thu nhỏ trước, nhỏ hết mức thì cũng tràn ra. Áp dụng cho Live và dịch toàn màn hình.
- **Chọn bộ OCR theo game**: Windows OCR / RapidOCR (Windows, RapidOCR cài thêm), ML Kit (Android).
- **Live**: nhận ra lời thoại mới (đếm ô ảnh đổi thay vì trung bình cả ảnh — trước đây chỉ dịch câu đầu); bản dịch nhích lên một chút; câu đã dịch hiện lại ngay; Android không còn báo "Không thấy hình game" ở các cảnh chuyển màu đen.

## v0.1.0

Bản phát hành đầu tiên: OCR màn hình và dịch Anh → Việt ngay trên máy, cho Windows và Android.

**Cài đặt**
- Windows 10/11: giải nén `ScreenTrans-windows.zip`, chạy `ScreenTrans.exe` (biểu tượng **T** ở khay hệ thống). Lần đầu tự tải model vinai (~440 MB). Cần gói English OCR của Windows.
- Android 10+: cài `ScreenTrans-android.apk` (model có sẵn). Khi Android hỏi quyền ghi màn hình, chọn **"Một ứng dụng" → game** để bản dịch Live không nháy.

**Tính năng**
- Dịch vùng (`Ctrl+Alt+T` / nút nổi → "Dịch vùng"), dịch toàn màn hình một lần (`Ctrl+Alt+F` / "Toàn màn hình").
- **Live** (`Ctrl+Alt+L` / "Bật Live"): tự dịch khi chữ đổi, bản dịch đè lên đúng chỗ chữ gốc, hiện **từng câu ngay khi câu đó hiện xong**; phạm vi **Toàn màn hình** hoặc **Vùng** (nhiều vùng, vùng bỏ qua).
- **Hồ sơ theo game**: tự nhận game (Windows: cửa sổ đang mở; Android: Usage Access hoặc chọn tay), lưu vùng, phạm vi Live, tham số và bản sửa riêng từng game; vùng đi theo cửa sổ game.
- **Sửa bản dịch** (`Ctrl+Alt+E` / "Sửa bản dịch gần nhất" / nút "Sửa"): lần sau gặp đúng câu sẽ dùng bản của bạn; thêm thuật ngữ giữ nguyên / dịch cố định; ghi `corrections.jsonl`.
- Bảng thuật ngữ chung + theo game, tự giữ nguyên tên riêng lặp lại; cache bản dịch (khóa theo model + phiên bản + thuật ngữ).
