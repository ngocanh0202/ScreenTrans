# Live khởi động ngay, "Giống game" thật sự, OCR + dịch chính xác hơn (2026-12-03)

## Mục đích

Người dùng chơi game trên **cả Windows và Android** và gặp bốn vấn đề:

1. **Windows: bật Live không dịch ngay.** Phải chờ một lúc hoặc "nghịch nghịch" (di chuột, đổi cửa sổ) thì Live mới bắt đầu dịch. Khi app đang tải OCR/model thì không có gì cho biết.
2. **"Giống game" trông y như "Dễ đọc".** Chế độ "Giống game" phải lấy (gần đúng, "không cần giống quá") **màu nền và màu chữ của game** cho bản dịch.
3. **OCR và bản dịch chưa đủ chính xác.** Chậm hơn một chút được chấp nhận.
4. **Rà soát toàn bộ code.**

Nguyên tắc người dùng đặt ra: **tính năng Windows và Android phải đồng bộ**, không có chuyện bên có bên không.

## Mục tiêu

- Bấm Live (hoặc Dịch một lần) trên Windows: **bản dịch đầu tiên hiện ra ngay khi model sẵn sàng**, không cần màn hình thay đổi. Trong lúc tải, cửa sổ chính hiện **tiến trình tải**: tải model về (MB), nạp model dịch, khởi động OCR.
- Android cũng hiện tiến trình tải tương ứng khi bật Live / Dịch một lần mà model hay OCR chưa sẵn sàng (đồng bộ).
- "Giống game" có trên **cả hai nền tảng**, lấy được màu trên đa số khung thoại thật (nền đơn sắc, gradient nhẹ, nền có hoa văn nhẹ, nền hơi trong). Hiển thị khác hẳn "Dễ đọc".
- OCR và dịch: độ chính xác **đo được** tăng trên bộ ảnh/câu thoại game. Độ trễ có thể tăng, nhưng Live vẫn dùng được.
- Danh sách phát hiện từ đợt rà soát toàn bộ code, đã sửa các lỗi thật. Có danh sách **chỗ lệch Windows/Android**.

## Không làm

- Không vẽ lại nền game (làm mờ / xóa chữ gốc, tức cách B). Đã cân nhắc và loại.
- Không giả lập phông chữ của game. Chỉ khớp màu chữ, màu nền và cỡ chữ (cỡ chữ đã có).
- Không đổi model dịch mặc định trong dự án này (chỉ đổi cách giải mã/tham số).
- Không tự port các tính năng lớn còn thiếu (ví dụ "Phân tích game" chưa có trên Android). Đợt rà soát **liệt kê** chúng; mỗi cái là một dự án riêng.

## Điều khiến dự án thất bại dù code chạy

- "Giống game" vẫn thường xuyên rơi về chữ trắng nền tối mà không báo.
- Màu đổi liên tục giữa các câu (nhấp nháy). Hiện đã có cơ chế nhớ màu theo ô (`style_cell`), phải giữ.
- Bản dịch "Giống game" khó đọc hơn mức chấp nhận (chữ và nền gần màu nhau).
- Tăng độ chính xác mà Live chậm tới mức người dùng tắt Live.
- Một nền tảng có hành vi mà nền tảng kia không có.

## Ràng buộc

- Luật dùng chung nằm ở `shared/fixtures/*`. **Python là chuẩn**, Kotlin pass cùng bộ file. Luật lấy màu mới phải có fixtures mới ở `shared/fixtures/live_style/`. Cả `windows/tests/test_live_style.py` và `BlockStyleTest.kt` phải chạy chúng.
- Android giới hạn độ đậm của lớp phủ click-through ở 0,8. Nền "Giống game" trên Android sẽ hơi trong. Chấp nhận được.
- Windows chụp bằng Windows Graphics Capture (tiến trình `wgc_worker`): **chỉ có frame mới khi nội dung thay đổi**.
- Hồ sơ game đã có trường `style` trên cả hai nền tảng, mặc định `"match"`. Windows hiện lưu nhưng **bỏ qua** (`LIVE_STYLE = "classic"` ở `windows/app/main.py`, test `test_live_always_uses_the_readable_style`).
- Số đo đã có (`docs/superpowers/reports/windows-capture-ocr-results.md`, `2026-11-25-ocr-upscale.md`):
  - Trên ảnh tổng hợp, Windows OCR đạt CER 0%. PP-OCRv6 bỏ sót chữ ở ảnh toàn màn hình.
  - Phóng ảnh ×1,5–×2 chỉ giúp chữ nhỏ, và làm **giảm** độ chính xác với chữ cỡ thường.
  - Vì vậy không được đổi bộ OCR hay đặt phóng to cố định một cách mù quáng.

## Cách làm đã cân nhắc

**"Giống game"**
- **A. Lấy màu chắc chắn hơn (đã chọn).** Lấy nền ở một viền rộng **ngoài** khung chữ. Màu nền là màu chiếm đa số, chịu được hoa văn và gradient nhẹ. Màu chữ là các điểm bên trong xa màu nền nhất. Thiếu tương phản thì giữ màu nền và đổi chữ sang đen hoặc trắng. Cách này đơn giản, đồng bộ được bằng fixtures, chạy nhanh.
- **B. Phủ bản sao nền game đã làm mờ rồi vẽ chữ lên.** Giống game hơn, nhưng phức tạp nhiều. Trên Android nền chỉ đậm tối đa 0,8 nên chữ gốc vẫn lờ mờ. Người dùng nói "không cần giống quá". **Loại.**

**Live Windows không chạy ngay**: chỉ có một cách hợp lý là sửa ba nguyên nhân gốc (dưới đây). Thêm "thử lại sau N giây" chỉ chữa triệu chứng.

**Độ chính xác**
- **Đổi bộ OCR hoặc đặt phóng to cố định.** Số đo đã có cho thấy không tốt hơn. **Loại.**
- **Đo trước trên ảnh game thật, rồi chọn (đã chọn).** Dùng một bộ ảnh và câu thoại game làm chuẩn. Chỉ giữ những thay đổi làm điểm tăng.

## Thiết kế

### Phần 1. Windows: Live và Dịch chạy ngay, có tiến trình tải

Có ba nguyên nhân gốc, tìm bằng cách đọc code. Chưa có log thật, nên mỗi nguyên nhân cần một test tái hiện trước khi sửa.

1. **Model dịch tải lười.** Khi có nguồn chụp, `restart_worker` dựng pipeline với `lazy=True` (`windows/app/main.py`, `factory.LazyCt2`).
   - Worker báo `ready` ngay. Model CT2 (có khi phải tải về) chỉ được nạp **ở lần dịch đầu tiên**, trong lúc câu đầu tiên của Live đang chờ.
   - `warm_up` không tồn tại trên `LazyCt2`, nên cũng không được làm nóng.
   - **Sửa:** giữ việc tạo pipeline lười (để app mở nhanh, dùng được bộ dịch online khi chưa có model). Nhưng ngay khi người dùng bấm Live / Dịch một lần, hoặc ngay sau khi chọn nguồn, worker **nạp trước** bộ dịch sẽ dùng (model offline, Hy-MT nếu chọn) và OCR. Nạp xong mới báo "sẵn sàng" cho chế độ đó.
2. **Frame cuối bị bỏ.** `Session.on_frame_arrived` (`windows/app/wgc_worker.py`) bỏ frame đến cách frame trước dưới 0,12 s.
   - WGC không gửi frame khi màn hình đứng yên. Nếu frame lúc chữ chạy xong rơi vào khoảng đó, phiên chụp giữ mãi ảnh cũ (chữ còn dở) cho tới khi màn hình đổi.
   - **Sửa:** không bao giờ bỏ frame mới nhất. Hoặc luôn ghi đè frame mới (chỉ giới hạn việc copy dữ liệu), hoặc giữ frame bị hoãn và ghi nó khi hết 0,12 s. Người làm chọn cách nào, miễn test chứng minh frame cuối luôn được giữ.
3. **Live bị khởi động lại khi trạng thái nguồn dao động.** `SelectedCapture._receive` phát `frame_changed` mỗi khi `status` đổi (ví dụ `ready` → `waiting` → `ready`), và còn gán `self.frame = None` khi không có frame. `_selected_geometry_changed` gọi `_start_selected_live`, hàm này `stop()` Live (bỏ job OCR đang chạy) rồi start lại.
   - **Sửa:**
     - Chỉ khởi động lại Live khi **hình học/nguồn** thật sự đổi (`geometry_revision`, đổi nguồn, đổi vùng).
     - Trạng thái tạm thời (`waiting`, `paused`) chỉ tạm dừng hoặc báo, không xóa frame cuối cùng hợp lệ và không reset Live.
     - Đường `blocked` → `require_fresh_frame`: khi hết bị chặn, phải đọc bằng `snapshot` (phiên chụp mới, luôn có frame) thay vì chờ frame "mới hơn" mà màn hình đứng yên không bao giờ gửi.

**Tiến trình tải (Windows).** Cửa sổ chính có một dòng trạng thái và thanh tiến trình gắn với nút Live / Dịch:
- `Đang tải model dịch… 120/300 MB` (từ `progress` hiện có)
- `Đang nạp model dịch…`
- `Đang khởi động OCR…`
- `Sẵn sàng`

Nút Live vẫn bấm được trong lúc tải: Live ở trạng thái "đang chờ model" và dịch ngay khi xong. Lỗi tải hiện ngay trên dòng này, kèm nút "Thử lại" (`retry_action` hiện có).

**Tiến trình tải (Android, đồng bộ).** Cùng các bước và cùng câu chữ, hiện trên thẻ trạng thái của màn hình chính và nút nổi, khi model hoặc PaddleOCR đang nạp.

### Phần 2. "Giống game" trên cả hai nền tảng

**Luật lấy màu mới** (`windows/app/live/style.py` là chuẩn, port sang `BlockStyle.kt`, fixtures mới trong `shared/fixtures/live_style/` kèm README cập nhật):
- **Đầu vào:** ảnh frame và khung chữ (đã deskew), không chỉ phần cắt sát chữ.
- **Vùng nền:** một vành bao quanh **bên ngoài** khung chữ.
  - Dày `m = clamp(round(0,35 × chiều cao dòng), 3, 12)` px, cắt theo biên ảnh.
  - Nếu sát biên ảnh không còn vành, dùng viền trong 2 px như cũ.
- **Màu nền:** gom các điểm của vành theo màu (lượng tử hoá mỗi kênh, ví dụ 16 mức). Lấy **nhóm đông nhất**, nền là trung vị các điểm trong nhóm đó. Không còn loại bỏ vì độ lệch chuẩn của viền.
  - Chỉ trả "không lấy được" khi nhóm đông nhất dưới một tỉ lệ tối thiểu của vành (ví dụ 25%). Khi đó nền quá loạn, như ảnh minh hoạ hay cảnh 3D phía sau.
- **Màu chữ:** trong khung chữ, lấy 15% điểm xa màu nền nhất, lấy trung vị (như cũ).
- **Tương phản:** nếu tỉ lệ WCAG giữa chữ và nền < 3, **giữ màu nền** và đặt chữ thành đen hoặc trắng, chọn màu tương phản cao hơn. Không trả "không lấy được".
- **Khi không lấy được:**
  - Dùng màu đã nhớ của ô đó (`style_cell`, như hiện tại).
  - Nếu chưa có, dùng màu đã nhớ gần nhất của cùng vùng.
  - Chỉ khi cả vùng chưa từng lấy được mới tạm dùng kiểu "Dễ đọc", và thử lại ở lần đọc sau (như hiện tại).
- **Độ đậm nền:**
  - Windows vẽ nền "Giống game" đặc (1,0).
  - Android dùng mức tối đa hệ thống cho phép (0,8).
  - Kiểu "Dễ đọc" giữ như cũ trên cả hai.

**Áp dụng ở đâu (đồng bộ):**
- Live trên cả hai nền tảng.
- Dịch một lần dạng **phủ lên chữ gốc**: Windows `FullscreenOverlay` (toàn nguồn / toàn màn hình), Android lớp phủ toàn màn hình.
- Thẻ kết quả dạng hộp (Windows `ResultOverlay` của Dịch vùng, Android `ResultCard`) là giao diện của app, **vẫn dùng kiểu Dễ đọc**. Đây là quyết định của tôi: thẻ có nút Copy/Sửa, không nằm đè lên chữ gốc.

**Windows lấy lại lựa chọn:**
- Bỏ `LIVE_STYLE = "classic"` và dùng `profile.style`.
- Thêm lựa chọn **Dễ đọc / Giống game** vào mục "Hiển thị" của cửa sổ chính và Cài đặt, theo từng game như Android.
- Đổi test `test_live_always_uses_the_readable_style` thành test tôn trọng lựa chọn.
- Sửa nhánh `self.desktop and self.style == "classic"` trong `LiveController._style_block` để "Giống game" chạy cả khi Live toàn nguồn.

### Phần 3. OCR và dịch chính xác hơn

**Bước 0. Bộ đo bằng ảnh game thật.**
- Mở rộng `windows/tests/fixtures/capture_ocr` và `windows/scripts/benchmark_ocr.py` bằng ảnh chụp game thật kèm văn bản chuẩn.
- Mở rộng bộ câu thoại cho `windows/scripts/bench_models.py` (dịch).
- Android dùng cùng bộ ảnh qua `OCRBenchmarkTest` (androidTest).
- Mỗi thay đổi dưới đây **chỉ được giữ nếu CER hoặc điểm dịch tốt hơn** trên bộ này, có ghi độ trễ. Kết quả ghi vào `docs/superpowers/reports/2026-12-xx-accuracy.md`.

**OCR (ứng viên, đo rồi chọn):**
- **Phóng to tự động theo cỡ chữ (cả hai nền tảng).** Đọc lần đầu ở ×1.
  - Nếu chiều cao dòng trung vị nhỏ hơn ngưỡng (khoảng 20 px, chốt bằng đo), đọc lại vùng đó ở ×2 và lấy kết quả của lần ×2.
  - Hợp với số đo cũ: chữ nhỏ được lợi, chữ thường không bị ảnh hưởng.
  - Cài đặt "Độ nhận diện chữ" thêm mức **Tự động** làm mặc định.
- **Android:** xem lại ngưỡng `MIN_CONFIDENCE = 0.5` và kích thước ảnh vào detector của PaddleOCR, đặc biệt với chữ nhỏ.
- **Windows:** giữ Windows OCR cho Live (theo số đo). Xem PP-OCRv6 cho Dịch một lần vùng nhỏ, nếu bộ ảnh thật xác nhận.

**Dịch:**
- **Windows:** CT2 `beam_size` 2 → 4. Đo bằng `bench_models.py`, chọn 3 hoặc 4 theo điểm và độ trễ.
- **Android:** thêm beam search vào `mt-core` (hiện chỉ có `greedyDecode`), cùng beam với Windows, đồng bộ hành vi. `GoldenTest` phải cập nhật hoặc thêm golden cho beam.
- Live và Dịch một lần dùng cùng beam, vì người dùng chấp nhận trễ. Nếu Live chậm quá ngưỡng (người làm đo, ví dụ thêm hơn 300 ms mỗi câu trên máy tầm trung), Live dùng beam nhỏ hơn.

### Phần 4. Rà soát toàn bộ code

- Làm sau phần 1–3. Rà theo khối:
  - Windows: chụp/worker, Live, giao diện.
  - Android: chụp/engine, Live, giao diện.
  - `shared`, `text-core`, `mt-core`, các phần dùng chung.
- Ưu tiên lỗi đúng sai, rồi đến chỗ lệch Windows/Android.
- Lỗi thật thì sửa kèm test. Lệch nhỏ (cùng tính năng, hành vi khác) thì sửa cho đồng bộ.
- Tính năng lớn bên có bên không (ví dụ "Phân tích game" trên Android) thì ghi vào danh sách, đề xuất thành dự án riêng.
- Kết quả: `docs/superpowers/reports/2026-12-xx-code-review.md`.

## Thứ tự

1. Phần 1. Lỗi Live Windows ảnh hưởng mọi thứ còn lại, và tiến trình tải cần cho việc đo độ trễ.
2. Phần 2.
3. Phần 3.
4. Phần 4.

Mỗi phần merge vào `main` khi xong (theo cách làm của repo: đẩy thẳng `main`, không mở PR).

## Quyết định đã chốt sau vòng review

Các mục dưới là quyết định của người viết thiết kế, chưa phải người dùng chọn. Người dùng xem lại khi duyệt.

- **"Sẵn sàng" phụ thuộc bộ dịch đang chọn.** Bộ dịch online thì Live chạy ngay, không tải model offline. Bộ dịch offline mà model chưa có thì tải kèm tiến trình MB, xong rồi dịch. Nạp trước theo bộ dịch của chế độ (Dịch một lần / Live) của game hiện tại, không luôn nạp CT2.
- **Beam.** `beam_size` không nằm trong `settings.json` của người dùng mà chỉ ở `windows/config.yaml` đi kèm app, nên chỉ cần đổi giá trị mặc định, không cần chuyển dữ liệu cũ.
- **Android beam search làm bất kể kết quả đo.** Hiện Windows dùng beam 2, Android dùng greedy (tương đương beam 1), tức là đã lệch nhau. Android dùng **cùng beam size** với Windows. Không yêu cầu kết quả dịch giống hệt từng chữ (ONNX và CTranslate2 là hai runtime khác nhau). Golden của Android sinh lại cho beam mới.
- **Điểm dịch.** Dùng chrF (sacrebleu) trên khoảng 60 câu thoại game thật, có bản dịch tham chiếu.
  - Câu nguồn lấy từ `translations.jsonl` của người dùng (178 câu thật đã ghi trên máy). Chỉ đưa câu nguồn và bản tham chiếu vào `windows/tests/fixtures/mt_eval/`, không đưa dữ liệu cá nhân khác.
  - Bản tham chiếu do Claude soạn, người dùng duyệt nhanh.
  - Kèm bảng so sánh song song để người dùng tự xem.
- **"Độ nhận diện chữ" có trên cả hai nền tảng** (theo nguyên tắc đồng bộ): Thường ×1, Chữ nhỏ ×1,5, Chữ rất nhỏ ×2, Tự động (mặc định mới).
  - Android thêm mục này vào phần "Nhận diện chữ".
  - Mức "Tự động" áp dụng cho mọi bộ OCR (Windows OCR, PP-OCRv6, PaddleOCR / ML Kit).
  - Người dùng đã chọn mức cố định thì giữ nguyên. `ocr_scale` trong `settings.json` hiện là 1.0 vì đó là mặc định cũ, nên giá trị 1.0 lưu từ trước được hiểu là "Tự động".
- **Bộ ảnh OCR.** Người dùng chưa gửi ảnh game thật. Bước 0 tạo bộ ảnh tổng hợp **khó hơn**: chữ kiểu game, có viền/bóng, nhiều cỡ (kể cả rất nhỏ), trên nền gradient, hoa văn, trong suốt đè cảnh. Ảnh sinh bằng script, có văn bản chuẩn. Công cụ đo cũng đọc thêm ảnh thật kèm `*.txt` trong một thư mục cục bộ được gitignore (`windows/tests/fixtures/capture_ocr_real/`), nếu người dùng bỏ ảnh vào sau. Ảnh thật không bao giờ commit.
- **Lệch Windows/Android trong đợt rà soát.** Với mỗi chỗ lệch, chọn hành vi tốt hơn cho người chơi (thường là bên mới hơn hoặc đầy đủ hơn) và ghi lý do vào báo cáo. Chỗ nào không rõ bên nào tốt hơn thì hỏi người dùng gộp một lần.

## Để người làm quyết định

- Cách cụ thể giữ frame cuối trong `wgc_worker` (ghi đè hay hoãn).
- Số lượng tử màu, tỉ lệ tối thiểu của nhóm nền, độ dày vành: chốt bằng fixtures, miễn qua được các trường hợp nền đơn sắc, gradient, hoa văn nhẹ, nền trong, ảnh loạn.
- Ngưỡng chữ nhỏ cho phóng to tự động, và beam 3 hay 4: chốt bằng số đo.
- Bố cục chính xác của dòng tiến trình trên cửa sổ chính Windows và trên Android, theo theme hiện có (`theme.py`, `ScreenTheme`).
