# Chọn OCR và bộ dịch theo chế độ, danh mục model có trạng thái (2026-12-22)

## Mục đích

Người dùng thấy bản dịch "sai sai" mà không biết app đang dùng OCR nào, model nào. Tra lại thì thấy:

- Windows **Live luôn đọc bằng Windows OCR**, dù hồ sơ game chọn PP-OCRv6. Giao diện không nói điều này.
- Chọn Hy-MT mà model chưa tải thì app **lặng lẽ dùng opus-mt** (`_available_provider`).
- Hy-MT bị giấu khỏi ô chọn khi chưa tải. Nó nằm trong một thẻ riêng ở đầu hộp Quản lý model. Firefox phải "chuẩn bị"
  trong Cài đặt. Bộ dịch cloud cấu hình ở trang LLM. Ba loại bộ dịch trên máy nằm ba chỗ.
- Chọn model Marian cho một chế độ thì **đổi luôn chế độ kia**, vì `settings.model` dùng chung.
- Android chọn OCR chung cho mọi game (`prefs.ocrEngine`), chọn một bộ dịch cho cả hai chế độ (`profile.engine`).

Người dùng muốn (nguyên văn ý):
1. Thấy OCR và bộ dịch **đang dùng**.
2. Chọn OCR và model **riêng cho Live** ("dịch tự động") **và Dịch một lần**.
3. Hy-MT là model ngoại tuyến thì nằm trong nhóm Ngoại tuyến.
4. Quản lý model hiện **danh sách**, mỗi dòng có **chữ nhỏ bên dưới**: chưa tải / đã tải / đang dùng. Model cloud cũng vậy.
5. Cho chọn PP-OCRv6 cho Live, **kèm cảnh báo chậm**.
6. Làm cả Android.

## Mục tiêu

- Trang chính hai nền tảng có dòng "Đang dùng" cho từng chế độ: OCR và bộ dịch **thực tế** của lượt gần nhất, hoặc sẽ
  dùng nếu chưa chạy lượt nào.
- Mỗi lần app phải dùng thứ khác với lựa chọn (Hy-MT chưa tải, PP-OCR không nạp được, cloud lỗi mạng...), dòng này hiện
  rõ cái được chọn và cái đang dùng thay. Có thông báo một lần khi chuyển.
- Chọn được OCR và bộ dịch riêng cho Live và Dịch một lần, theo từng game, trên cả hai nền tảng.
- Một danh mục bộ dịch duy nhất, chia nhóm **Ngoại tuyến** / **Trực tuyến**, dùng cho cả ô chọn và màn Quản lý model.

## Không làm

- Không thêm Hy-MT hoặc Firefox cho Android. Android chỉ hiện những bộ dịch nó có.
- Không đổi model mặc định, không đổi beam, không đổi cách OCR đọc.
- Không đổi nơi nhập khóa API (trang LLM giữ nguyên). Danh mục chỉ hiện trạng thái và dẫn tới trang đó.

## Thất bại dù code chạy

- Dòng "Đang dùng" ghi một thứ, lượt dịch thật dùng thứ khác.
- Chọn một mục chưa tải mà không có gì xảy ra, hoặc Live đứng im không báo.
- Chọn cho Live mà Dịch một lần đổi theo (hoặc ngược lại).
- Bản cũ nâng cấp lên mà game đang chạy đổi OCR/bộ dịch so với trước.

## Cách làm đã cân nhắc

- **A. Một danh mục bộ dịch chung (đã chọn).** Hàm thuần trả danh sách mục (id, nhóm, tên, trạng thái, dùng cho chế độ
  nào). Ô chọn trang chính và màn Quản lý model cùng đọc từ đó.
- **B. Giữ các màn riêng, thêm chữ trạng thái.** Ít việc nhưng còn nguyên ba chỗ rời rạc mà người dùng chê. Loại.

## Thiết kế

### 1. Dữ liệu hồ sơ game (cả hai nền tảng, luật chung)

Thêm vào hồ sơ, cập nhật `shared/fixtures/profiles` (README + `full.json` + một ca nâng cấp):

| Trường | Ý nghĩa | Thiếu thì |
| --- | --- | --- |
| `one_shot_ocr`, `live_ocr` | tên bộ OCR của chế độ | `one_shot_ocr` = `ocr` cũ; `live_ocr` = `auto` |
| `one_shot_provider`, `live_provider` | bộ dịch của chế độ | = `engine` cũ (Windows đã có, đưa vào luật chung) |
| `one_shot_model`, `live_model` | model của bộ dịch đó (Marian id, tên model cloud) | rỗng = mặc định của bộ dịch |

- `auto`: Windows là Windows OCR cho cả hai chế độ. Android là giá trị `prefs.ocrEngine` đã lưu (để máy đã nâng cấp giữ
  nguyên hành vi), máy mới mặc định PaddleOCR.
- Giữ đọc `ocr`, `engine` cũ. Khi ghi, ghi cả trường mới.
- Model Marian theo chế độ: nếu Live và Dịch một lần chọn hai model Marian khác nhau thì nạp cả hai (thêm khoảng
  300 MB RAM). Cùng model thì nạp một. `settings.model` / `prefs.modelId` thành giá trị mặc định cho hồ sơ chưa chọn.

### 2. Danh mục bộ dịch (`catalog`)

Hàm thuần mỗi nền tảng, luật và fixture chung `shared/fixtures/translator_catalog/`:

Vào: model trong manifest (công khai + riêng tư), model đã cài, các bộ dịch có trên nền tảng, khóa API đã lưu, đang tải gì,
lựa chọn của hai chế độ.

Ra: danh sách mục theo nhóm.
- **Ngoại tuyến:** từng model Marian, Hy-MT (Windows), Firefox Translations (Windows).
- **Trực tuyến:** Google Dịch (Windows), Gemini, OpenAI, Claude, Custom server.

Mỗi mục có một dòng trạng thái ngắn, ghép bằng " · ":
- Ngoại tuyến: `Chưa tải · 1,13 GB` | `Đang tải 40%` | `Đã tải` | `Có bản mới` | `Tải lỗi`.
- Trực tuyến: `Chưa có khóa API` | `Chưa có địa chỉ server` | `Đã có khóa`.
- Thêm `Đang dùng cho Live`, `Đang dùng cho Dịch một lần` hoặc `Đang dùng cho cả hai`.

### 3. Trang chính

- Thẻ **Bộ dịch** đổi thành hai hàng cố định, bỏ ô "Chế độ" chuyển qua lại:

```
Bộ dịch
  Dịch một lần   [ opus-mt-en-vi                ▾ ]
                   Đang dùng: opus-mt-en-vi
  Live           [ Tencent Hy-MT2-1.8B          ▾ ]
                   Đang dùng: opus-mt-en-vi — Hy-MT chưa tải xong
Nhận diện chữ (OCR)
  Dịch một lần   [ PP-OCRv6 Small               ▾ ]
                   Đang dùng: PP-OCRv6 Small
  Live           [ PP-OCRv6 Small               ▾ ]
                   Đang dùng: Windows OCR — PP-OCRv6 Small không nạp được
                   Chậm khoảng 5 giây mỗi lượt đọc trên CPU, Live sẽ trễ so với lời thoại.
```

- (Góp ý người dùng 22/12: "sao có 2 field bộ OCR với độ nhận diện".) Trang chính **bỏ ô "Độ nhận diện"**: nó chỉ là mức phóng
  ảnh cho Windows OCR và đã có trong Cài đặt ("Độ nhận diện chữ"). Mỗi ô chọn có ngay bên dưới một dòng nhỏ
  **"Đang dùng: <tên>"**, thêm " — <lý do>" khi đang dự phòng, để người dùng thấy bộ OCR và bộ dịch thật sự đang chạy
  của từng chế độ, ngay cạnh thứ họ chọn. Thay cho khối "Đang dùng" chung ở cuối.

- Ô chọn bộ dịch liệt kê **mọi mục** của danh mục, có tiêu đề nhóm, mục chưa tải hoặc chưa có khóa vẫn hiện, kèm chữ trạng thái.
  - Chọn mục ngoại tuyến **chưa tải**: lưu lựa chọn, bắt đầu tải, dùng tiến trình tải hiện có. Trong lúc chờ, chế độ đó dùng
    bộ dịch dự phòng và dòng "Đang dùng" ghi rõ.
  - Chọn mục trực tuyến **chưa có khóa**: lưu lựa chọn, mở trang LLM của bộ dịch đó.
- Ô OCR của Live liệt kê mọi bộ OCR. PP-OCRv6 (Windows) có chữ cảnh báo dưới ô khi được chọn cho Live:
  "Chậm khoảng 5 giây mỗi lượt đọc trên CPU, Live sẽ trễ so với lời thoại." (số lấy từ báo cáo 12/12).
- Dòng **Đang dùng** lấy từ tín hiệu thật của worker/engine (`ocr_used`, `provider_used` hiện có, thêm cho Live).
  Chưa có lượt nào thì hiện lựa chọn đã giải quyết (sau dự phòng).

### 4. Quản lý model

- Một danh sách (Windows: danh sách hai dòng thay cho bảng 4 cột; Android: `ModelsPanel`), nhóm Ngoại tuyến rồi Trực tuyến.
  Mỗi dòng: tên to, dòng trạng thái nhỏ màu muted bên dưới (khóa cho model riêng tư như hiện có).
- Nút theo mục đang chọn: **Tải về / Cập nhật**, **Xóa**, **Dùng cho Dịch một lần**, **Dùng cho Live**; mục trực tuyến có
  **Cấu hình…** (mở trang LLM). Giữ "Thêm từ thư mục…" và phần token kho riêng tư.
- Hy-MT và Firefox là dòng trong danh sách. Bỏ thẻ Hy-MT riêng và nút "Chuẩn bị Firefox" trong Cài đặt.

### 5. Dự phòng có báo

- Mọi chỗ đổi lặng lẽ (`_available_provider`, PP-OCR không nạp được → Windows OCR, Paddle → ML Kit, cloud lỗi → model trên máy)
  phát một sự kiện "đã dùng X thay Y vì Z". Trang chính hiện trong dòng Đang dùng, thông báo nổi một lần cho mỗi lý do mới.

### 6. Live dùng OCR đã chọn

- Windows worker: Live dùng `live_ocr` thay vì luôn `_fast_ocr`. Chỉ một luồng OCR Live như hiện tại.
  PP-OCR cho Live dùng `recognize_screen`/`recognize` như Dịch một lần.
- Android `AppEngine`: tạo OCR theo chế độ của job.

## Quyết định của người viết sau vòng soát (người dùng kiểm tra khi duyệt)

1. **Model cloud.** Ô chọn vẫn liệt kê từng biến thể model gợi ý dưới tên bộ dịch, như hiện nay. Màn Quản lý model
   một dòng cho mỗi bộ dịch cloud. `one_shot_model` / `live_model` rỗng = giá trị toàn cục hiện có
   (`llm.models` / `llm.live_models`, Android `llmModels` / `llmLiveModels`), **không phải** `DEFAULT_MODELS`.
   Người đã chọn gpt-5 nâng cấp lên vẫn dùng gpt-5.
2. **Quản lý model nói về game đang chọn** (nguồn đang chọn ở trang chính). Chưa chọn nguồn thì không hiện
   "Đang dùng cho…", hai nút "Dùng cho…" bị mờ, kèm chữ "Chọn nguồn trước". Xóa một model mà hồ sơ game khác đang dùng
   thì hỏi lại, nêu tên các game đó. Game đó sẽ dùng model mặc định.
3. **Android nạp hai model Marian** khi hai chế độ chọn khác nhau. Model thứ hai chỉ nạp khi chế độ đó chạy lần đầu,
   và được giải phóng khi lựa chọn đổi về cùng một model.
4. **OCR Android.** Bỏ lựa chọn OCR toàn cục trong Cài đặt. Lựa chọn chỉ còn ở trang chính, theo game và chế độ.
   Hai ô OCR có mục **Tự động** (Windows: Windows OCR; Android: giá trị `prefs.ocrEngine` đã lưu, máy mới là PaddleOCR).
   Cảnh báo chậm chỉ hiện cho PP-OCRv6 trên Windows (có số đo). PaddleOCR trên Android vốn là mặc định cho Live
   và chưa có số đo, nên không gắn cảnh báo.
5. **Trường `engine` cũ** ghi bằng bộ dịch của Dịch một lần nếu nó thuộc tập cũ (`local`, `gemini`, `openai`, `claude`,
   `kaggle`), ngược lại ghi `local`. Trường `ocr` cũ ghi bằng `one_shot_ocr`. Bản cũ đọc hồ sơ mới vẫn chạy được.

## Thứ tự

1. Hồ sơ + fixture chung (hai nền tảng).
2. Danh mục + fixture chung.
3. Windows: Live theo `live_ocr`, model Marian theo chế độ, dự phòng có báo, trang chính, Quản lý model.
4. Android: cùng các bước.
5. Ghi CHANGELOG, chạy suite, commit dưới tên ngocanh0202.

## Để người làm quyết định

- Cách vẽ danh sách hai dòng (delegate / widget) theo `theme.py`, `ScreenTheme`.
- Tên sự kiện dự phòng, cách gom thông báo.
- Bố cục chính xác trên màn hẹp của Android.
