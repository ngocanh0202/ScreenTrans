# ScreenTrans

OCR màn hình và dịch **Anh → Việt** khi chơi game, cho **Windows** và **Android**. Mặc định dịch **ngay trên máy**
(không cần mạng sau khi có model); tùy chọn dịch bằng mô hình ngôn ngữ lớn qua mạng (Gemini / OpenAI / Claude / Custom server).
Thiết kế: [docs/superpowers/specs/2026-11-16-screentrans-design.md](docs/superpowers/specs/2026-11-16-screentrans-design.md) · Đặc tả triển khai: [AGENT.md](AGENT.md) · Thay đổi: [CHANGELOG.md](CHANGELOG.md).

## Tải về

[Tải bản ổn định mới nhất](https://github.com/ngocanh0202/ScreenTrans/releases/latest). Bản thử nghiệm từ `main` có trang riêng cho [Windows](https://github.com/ngocanh0202/ScreenTrans/releases/tag/nightly-windows) và [Android](https://github.com/ngocanh0202/ScreenTrans/releases/tag/nightly-android).

| Nền tảng | File | Ghi chú |
|---|---|---|
| Windows 10/11 | `ScreenTrans-windows.zip` | Giải nén, chạy `ScreenTrans.exe`: cửa sổ chính hiện trên taskbar, đồng thời có biểu tượng chữ **T** ở khay hệ thống. Bấm sang game hay app khác, thu nhỏ (−) hoặc đóng (X) thì cửa sổ ẩn xuống nút tròn **T** ở góc phải dưới màn hình (không nằm khuất sau app khác); bấm nút đó để mở lại. Model tải từ Hugging Face ([`anhbui02/screentrans-models`](https://huggingface.co/anhbui02/screentrans-models)) lần đầu dùng. Cần gói **English OCR** của Windows. |
| Android 10+ | `ScreenTrans-android.apk` | Cài APK, mở app, làm theo các bước trên Trang chính: cho phép hiện trên ứng dụng khác, cho phép thông báo, rồi bấm **Chọn nguồn chụp…**. Model opus-mt có sẵn trong APK. |

### Các trang

- **Windows:** menu bên trái gồm **Trang chính, Lịch sử, Thuật ngữ, Phụ đề, Model** và **Cài đặt**. Cửa sổ kéo giãn được và nhớ kích thước lần trước.
- **Android:** thanh dưới gồm **Trang chính, Lịch sử, Thuật ngữ, Cài đặt**. Phụ đề và Model nằm trong **Cài đặt**.

### Chọn nguồn và dịch

**Trên Windows**, Trang chính hiện sẵn các cửa sổ hoặc màn hình đang mở, kèm ảnh thu nhỏ. Bấm một ô là dùng ngay nguồn đó. **Xem tất cả nguồn** mở danh sách đầy đủ; **Đổi nguồn…** để chọn nguồn khác. Khi đã có nguồn, trang hiện ảnh của game và các câu vừa dịch.

Ở **Phạm vi dịch**, chọn **Vùng** hoặc **Toàn cửa sổ** (**Toàn màn hình** nếu nguồn là một màn hình). Với **Vùng**, bấm **Chọn vùng dịch…** rồi kéo chọn trên ảnh của nguồn: **Enter** để xác nhận, **Esc** để hủy. Chưa có vùng mà bấm **Dịch một lần** hoặc **Bật Live** thì app tự mở bước chọn vùng.

**Trên Android**, chọn nguồn trong hộp thoại ghi màn hình của hệ thống, rồi mở game và dùng nút nổi. Cũng có thể bấm **Dịch một lần** hoặc **Bật Live** ở Trang chính: app lùi ra sau và dịch cho game đang ghi ở đầu trang. Bấm tên game để chọn game khác, hoặc để cho phép app tự nhận game.

### Chọn bộ dịch

Mỗi game có **một bộ dịch**, dùng cho cả Dịch một lần và Live. Chọn **Ngoại tuyến** hoặc **Trực tuyến**, rồi chọn model, ở Trang chính hoặc **Cài đặt → Bộ dịch** (Android: có cả ở nút nổi). Nhãn trên Trang chính luôn cho biết đang dịch ngoại tuyến hay trực tuyến. Bộ nhận diện chữ thì vẫn chọn riêng cho từng chế độ.

- Model chưa tải: app mở trang **Model** để bạn bấm **Tải về** (trừ model mặc định `opus-mt-en-vi` trên Windows, app tự tải).
- **Tencent Hy-MT3-1.8B** (Windows + Android) dịch tự nhiên hơn model mặc định nhưng chậm hơn nhiều. Tải 1,35 GB, dùng khoảng 1,5 GB RAM khi dịch. Trên Windows, tốc độ Live phụ thuộc CPU. Trên Android, cần máy arm64 có từ 6 GB RAM; model này chỉ dùng cho Dịch một lần, còn Live dùng model Marian bạn dùng gần nhất. Windows vẫn có **Hy-MT2-1.8B** (1,13 GB).
- Bộ dịch trực tuyến cần khóa của bạn, nhập ở **Cài đặt → Khóa API**. Trên Windows, trang này đo được độ trễ trên ba câu mẫu.

### Đóng và cập nhật

Trên Windows, **X** và **Alt+F4** ẩn cửa sổ về khay, giữ Live và phím tắt. Chọn **Mở ScreenTrans** từ khay để mở lại. **Thoát** (ở khay hoặc trong Cài đặt) dừng ứng dụng và các tiến trình hỗ trợ; còn chữ chưa lưu thì app hỏi trước.

Windows và Android kiểm tra phiên bản ổn định `vX.Y.Z` khi mở app, tối đa một lần mỗi ngày. Khi có bản mới, Windows tải rồi cài khi bấm **Cập nhật & khởi động lại**. Bản mới thay hẳn bản cũ: thư mục sao lưu tạm và file tải về bị xóa sau khi cài xong. Android tải APK và mở trình cài đặt hệ thống để bạn xác nhận. APK đã cài được xóa khi mở app lần sau. Android yêu cầu APK cập nhật được ký bằng cùng khóa với bản đã cài.

## Tính năng

| Tính năng | Dùng để | Windows | Android |
|---|---|---|---|
| Dịch vùng | Dịch chữ trong vùng đã xác nhận trên nguồn | Trang chính → Phạm vi dịch **Vùng** → **Dịch một lần**, hoặc `Ctrl+Alt+T` | Nút nổi → "Dịch 1 lần" + "Vùng" |
| Dịch toàn bộ | Dịch chữ trên toàn bộ nguồn đã chọn | Trang chính → Phạm vi dịch **Toàn cửa sổ** hoặc **Toàn màn hình** → **Dịch một lần**, hoặc `Ctrl+Alt+F` | Nút nổi → "Toàn màn hình" |
| Live | Tự dịch khi chữ đổi, bản dịch đè lên chữ gốc từng câu ngay khi câu hiện xong; câu đã dịch không gửi dịch lại; khung không nhảy, không đè nhau, câu ngắn không rớt chữ | Trang chính → **Bật Live**, hoặc `Ctrl+Alt+L` | Nút nổi → "Tự động", hoặc Trang chính → **Bật Live** |
| Hiển thị bản dịch | Bản dịch phủ lên chữ gốc, kiểu **Giống game** hoặc **Dễ đọc**. Bản dịch dài có hai chế độ **Luôn trong màn hình** và **Thu nhỏ để vừa**. **Độ tối nền** của kiểu Dễ đọc chỉnh được (50–100%, mặc định 94%); Live trên Android hiện tối đa 80% để vẫn chạm được vào game | Cài đặt → **Hiển thị**, có hình xem thử. Kiểu và cỡ chữ có cả ở Trang chính | Như Windows, có cả ở nút nổi → "Cài đặt" |
| Phạm vi Live | Toàn bộ nguồn hoặc chỉ các vùng đã chọn, có vùng bỏ qua. Chữ nghiêng được vẽ nghiêng theo | Trang chính → **Phạm vi dịch**; vùng bỏ qua: khay → "Vùng Live" | Nút nổi → "Vùng" / "Toàn màn hình", "Chọn vùng"; vùng bỏ qua: nút nổi → "Cài đặt" → "Vùng bỏ qua" |
| Hồ sơ theo game | Tự nhận game; nhớ vùng, kiểu, bộ dịch, bản sửa, thuật ngữ riêng từng game | Tự động | Bấm tên game ở Trang chính, hoặc nút nổi → "Cài đặt" → "Game: …": cho phép tự nhận, hoặc chọn tay |
| Lịch sử | Xem lại và tìm các câu đã dịch của từng game, còn nguyên sau khi tắt app. Giữ 1.000 câu gần nhất mỗi game, chỉ trên máy | Menu → **Lịch sử** | Thanh dưới → **Lịch sử** |
| Sửa bản dịch | Lần sau gặp đúng câu sẽ dùng bản của bạn; chọn chữ ở câu gốc để thêm thuật ngữ (giữ nguyên / dịch cố định), có gợi ý tên riêng | **Lịch sử** → chọn một câu, hoặc `Ctrl+Alt+E` để mở câu mới nhất | **Lịch sử** → chạm một câu, hoặc nút nổi → "Sửa bản dịch" ngay trong game |
| Bảng thuật ngữ | Xem / thêm / sửa / xóa thuật ngữ của game (để trống bản dịch = giữ nguyên); áp dụng ngay | Menu → **Thuật ngữ**, khay → "Thuật ngữ của game…" | Thanh dưới → **Thuật ngữ**, nút nổi → "Cài đặt" → "Thuật ngữ" |
| Quản lý model | Danh sách model trên Hugging Face và trên máy: tải về (kiểm tra SHA-256), cập nhật, xóa, dùng. Model chỉ được cập nhật khi bạn bấm **Cập nhật**. Thêm model tự export từ thư mục (Windows) | Menu → **Model**, khay → "Model" | Cài đặt → **Model** |
| Phụ đề dịch sẵn | Game có bản dịch làm sẵn (ví dụ xuất từ na-hook): OCR nhận ra đoạn tiếng Anh đang hiện và vẽ đúng phần tiếng Việt tương ứng, không gọi bộ dịch. Khung chữ cuộn thì bản dịch cuộn theo. Chữ không có trong file vẫn dùng bộ dịch | Menu → **Phụ đề**, khay → "Phụ đề dịch sẵn…" | Cài đặt → **Phụ đề** |
| Model riêng tư 🔒 | Model bạn train bằng chữ trong game / dữ liệu LLM (notebook đưa lên kho Hugging Face **riêng tư** của bạn); nhập token Hugging Face **chỉ đọc** một lần (mã hóa trên máy) là thấy và tải được như model thường; token chỉ gửi tới huggingface.co | Menu → **Model** → Model riêng tư | Cài đặt → **Model** → Model riêng tư |
| Model trên máy | `opus-mt-en-vi` (nhanh, mặc định), `screentrans-en-vi` (opus-mt tinh chỉnh cho thoại game) | Cả hai | opus-mt (có sẵn) + model tải về, có cả Hy-MT3-1.8B cho Dịch một lần |
| Dịch bằng mô hình lớn qua mạng | Dịch tự nhiên hơn: nhớ 10 câu trước của từng game, người nói, ghi chú game (nhân vật, xưng hô) và các câu bạn đã sửa; lỗi / hết hạn mức → tự dùng model trên máy | Bộ dịch → **Trực tuyến** (theo game); khóa ở Cài đặt → **Khóa API**; ghi chú game ở Cài đặt → **Bộ dịch** | Như Windows |
| Bộ OCR | **Windows OCR** là mặc định cho cả Dịch một lần và Live. **RapidOCR 3.10.0** (PP-OCRv6 Small) chọn được cho từng chế độ, nhưng chậm nên Live sẽ trễ. [Kết quả đo OCR](docs/superpowers/reports/windows-capture-ocr-results.md) | Trang chính → **Thiết lập nhanh**, hoặc Cài đặt → **Nhận diện chữ** | **PaddleOCR** mặc định, hoặc **ML Kit**; chọn ở Trang chính hoặc Cài đặt → **Nhận diện chữ** |
| Bộ dịch Windows | **Firefox Translations** xử lý trên máy. **Google Dịch** cần API key của Google Cloud và chỉ gửi văn bản OCR. **Hy-MT3-1.8B** và **Hy-MT2-1.8B** hỗ trợ dịch một lần và Live sau khi tải model. | Trang chính hoặc Cài đặt → **Bộ dịch** | — |
| Tắt nhanh | Dừng ScreenTrans (X trên cửa sổ Windows chỉ ẩn xuống khay) | Cài đặt hoặc khay → **Thoát** | Nút nổi → "Tắt", hoặc Trang chính → **Dừng chụp** |

Dịch qua mạng: nhập khóa ở Cài đặt → **Khóa API** (Windows: mã hóa DPAPI; Android: Android Keystore; không ghi ra file cấu hình
hay nhật ký). Chữ trong game được gửi tới nhà cung cấp đã chọn; có giới hạn ký tự mỗi ngày (mặc định 50 000).
Custom server miễn phí: chạy [training/kaggle_serve.ipynb](training/kaggle_serve.ipynb), dán URL + token vào Cài đặt → **Khóa API** → Custom server.

Dữ liệu Windows ở `%LOCALAPPDATA%\ScreenTrans` (khay hoặc Cài đặt → **Dữ liệu** → "Mở thư mục dữ liệu"), cấu hình ở [windows/config.yaml](windows/config.yaml).

## Lịch sử và quyền riêng tư

- **Lịch sử chỉ nằm trên máy của bạn** và không được gửi đi đâu. Mục này bật sẵn, giữ 1.000 câu gần nhất mỗi game.
- **Tắt:** Cài đặt → **Dữ liệu** → **Lưu lịch sử**. Khi tắt, câu mới chỉ giữ tới lúc thoát app. Lịch sử cũ còn đến khi bạn xóa.
- **Xóa:** Cài đặt → **Dữ liệu**, theo từng game hoặc tất cả. App hỏi lại trước khi xóa.
- Android nhớ thêm 5.000 bản dịch để dùng lại ở lần mở sau, chỉ trên máy và không có trong bản sao lưu nào. Tắt **Lưu lịch sử** thì app không ghi thêm; xóa Lịch sử, dù của một game, thì xóa hết các bản dịch này.
- Xóa Lịch sử **không** xóa các chỗ khác còn giữ chữ trong game: câu bạn đã sửa, thuật ngữ, ngữ cảnh của bộ dịch trực tuyến, bộ nhớ đệm bản dịch (Windows) và dữ liệu dịch `translations.jsonl`, `corrections.jsonl`.
- **Ghi dữ liệu dịch** (`translations.jsonl`, `corrections.jsonl`) là công tắc riêng, cũng ở Cài đặt → **Dữ liệu**: Windows bật sẵn, Android tắt sẵn. App không tự gửi các file này đi đâu. Trên Android, bản sao lưu tự động của hệ thống có thể chứa chúng.
- **Android:** Lịch sử không nằm trong bản sao lưu đám mây và bản chuyển máy tự động của Android. Câu bạn đã sửa, thuật ngữ, ghi chú game, ngữ cảnh của bộ dịch trực tuyến và dữ liệu dịch thì có thể nằm trong các bản đó. Bản bạn tự tạo bằng **Sao lưu dữ liệu…** thì có Lịch sử, nên hãy cất file đó ở chỗ an toàn.
- App chỉ gửi chữ trong game đi khi bạn chọn bộ dịch **Trực tuyến**; ghi chú game, thuật ngữ, vài câu trước và câu bạn đã sửa được gửi kèm nếu bộ dịch là mô hình lớn. Chọn lại **Ngoại tuyến** là app ngừng gửi; chữ đã gửi đi rồi thì không lấy lại được. Phụ đề chỉ được chia sẻ khi bạn bấm **Tải lên Hugging Face**.

## Phụ đề dịch sẵn

Mỗi game có tối đa một file phụ đề. Nhập từ file JSON hoặc tải về từ Hugging Face; file được gắn vào game đang chọn.
Trên Windows, chưa chọn game nào thì file được gắn cho game ghi trong `game.exe` của file.

```json
{
  "format": "screentrans-subtitles", "version": 1,
  "game": { "title": "Reverse: 1999", "exe": "reverse1999.exe", "version": "2.3.0" },
  "source_lang": "en", "target_lang": "vi", "generator": "na-hook 0.12.0",
  "entries": [ { "en": "Đoạn 1\n\nĐoạn 2", "vi": "Đoạn 1\n\nĐoạn 2" } ]
}
```

- Mỗi mục là **nguyên một đoạn** như người chơi thấy: đã bỏ markup, xuống dòng thật, các đoạn nhỏ cách nhau bằng
  một dòng trống. Tiếng Anh và tiếng Việt có cùng số đoạn nhỏ thì bản dịch cuộn khớp theo từng đoạn; khác số đoạn thì
  quy đổi theo tỉ lệ cả bài.
- Placeholder (`{name}`, `%d`…) được giữ nguyên trong file.
- Cách so khớp: [spec](docs/superpowers/specs/2026-12-22-prebuilt-subtitles-design.md).

**Chia sẻ:** repo dataset công khai `anhbui02/screentrans-subtitles` trên Hugging Face, với `index.json` và một file
`.json.gz` cho mỗi phiên bản game.
- **Windows** tải lên được, cần token Hugging Face có quyền ghi (lưu mã hóa trên máy).
- **Windows và Android** tải về được. Danh sách hiện tên game, phiên bản, dung lượng và số đoạn.

## Model dịch riêng (Phase 6)

`screentrans-en-vi` = `opus-mt-en-vi` tinh chỉnh trên Kaggle bằng **dữ liệu giấy phép mở** (ALT, Tatoeba, translatewiki,
ELRC, NLLB, ParaCrawl-Bonus — [báo cáo giấy phép](docs/superpowers/reports/2026-11-20-en-vi-licenses.md)). Notebook
[training/kaggle_finetune.ipynb](training/kaggle_finetune.ipynb) huấn luyện, chấm điểm so với model gốc, và (có secret
`HF_TOKEN`, điểm cao hơn model gốc) **tự export + đăng lên** `anhbui02/screentrans-models` → app hiện "Có bản mới".
Dữ liệu sinh bằng LLM (`training/distill_data.py`, key của bạn) chỉ để dùng riêng, không phát hành.
Hướng dẫn: [training/README.md](training/README.md).

## Sắp làm

- Nghiệm thu trên game thật, đo FPS.
- Phase 5: chọn beam / số luồng mặc định theo kết quả `windows/scripts/bench_models.py`; đo tốc độ trên Android.
- Phase 6: chạy notebook trên Kaggle, đánh giá model `screentrans-en-vi`.
- Phase 7: tiếng Nhật (OCR, lọc furigana, dịch qua LLM).

## Cấu trúc

| Thư mục | Nội dung |
|---|---|
| `windows/` | App Windows (Python 3.11 + PySide6, đóng gói PyInstaller) |
| `android/` | App Android (Kotlin; module `text-core`, `mt-core`, `app-core` test được trên JVM, `app`) |
| `shared/` | Schema, thuật ngữ, **fixtures dùng chung** (hậu xử lý, Live, bố cục, thuật ngữ, danh sách model, câu lệnh LLM) — Python là chuẩn, Kotlin pass cùng bộ |
| `models/` | Export / verify model (CTranslate2, ONNX), manifest và đăng lên Hugging Face |
| `training/` | Fine-tune (dữ liệu mở, notebook Kaggle), dữ liệu riêng từ LLM, server dịch Custom server |
| `spikes/` | Mã thử nghiệm (Phase 0, OpenCV) |

## Phát triển

```powershell
uv python install 3.11
uv venv --python 3.11 .venv
uv pip install --python .venv -r windows/requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

- Test chạy ngầm, không mở cửa sổ nào trên màn hình. Nhóm test dùng màn hình và bàn phím thật chỉ chạy khi đặt `$env:QT_QPA_PLATFORM="windows"` rồi thêm `-m local`; xong thì chạy `Remove-Item Env:QT_QPA_PLATFORM` để các lần sau lại chạy ngầm.
- Chạy app Windows từ mã nguồn: `cd windows; ..\.venv\Scripts\python -m app` (thêm `--config <file>` nếu cần).
- Android: build trên CI (`build-android`); test JVM chạy được trên máy có JDK 17: `cd android; ./gradlew :text-core:test :app-core:test`.
- **RapidOCR · PP-OCRv6 Small** chạy trên máy và được đóng gói trong bản Windows. Chạy từ mã nguồn thì cài `uv pip install --python .venv -r windows/requirements-rapidocr.txt`, rồi chọn ở **Cài đặt → Nhận diện chữ**. Nếu đang nâng cấp môi trường đã có RapidOCR PP-OCRv4, chạy `uv pip uninstall --python .venv rapidocr-onnxruntime opencv-python` trước khi cài.
- Export model (máy dev): cài thêm torch CPU rồi `uv pip install --python .venv -r models/requirements.txt`.

### Model: export và đăng lên Hugging Face

```powershell
.venv\Scripts\python -m models.export ct2  vinai-en2vi                 # Windows (CTranslate2 int8)
.venv\Scripts\python -m models.export onnx opus-mt-en-vi               # Android (ONNX int8)
.venv\Scripts\python -m models.export ct2  screentrans-en-vi --hf-id D:\path\screentrans-en-vi   # model đã fine-tune
# đăng (không có --yes: chỉ in ra sẽ tải gì; token ghi trong HF_TOKEN); --only để đăng một model, giữ các model khác
.venv\Scripts\python -m models.manifest --version 1 --stage models\out\hf `
    --merge-from https://huggingface.co/anhbui02/screentrans-models/resolve/main/manifest.json `
    --upload anhbui02/screentrans-models --yes
```

### Đo model, so sánh bộ dịch

- `.venv\Scripts\python windows/scripts/bench_models.py` — tốc độ beam 1/2/4 × luồng 1/2/4 và bản dịch từng beam → `windows/out/bench_models.html`.
- `.venv\Scripts\python windows/scripts/compare_engines.py` — vinai / opus-mt / LLM cạnh nhau trên câu thoại đã ghi.

### Dòng lệnh (Windows)

```powershell
cd windows
..\.venv\Scripts\python -m app.cli --image ..\anh.png --model-dir ..\models\out\vinai-en2vi-ct2 `
    --glossary ..\shared\glossary\games\reverse1999.json --show-source
..\.venv\Scripts\python -m app.cli --screen 520,750,1180,160 --model-dir ..\models\out\vinai-en2vi-ct2
```

Tùy chọn: `--json` (kết quả JSON), `--timings` (thời gian từng bước ra stderr), `--config` (mặc định `windows/config.yaml`).
Mã thoát: 0 xong (kể cả không có chữ), 2 thiếu/không tải được model, 3 thiếu gói English OCR của Windows, 4 tham số sai.

### CI/CD

- `ci`: test Python + test JVM Android trên mỗi lần push.
- **Windows** và **Android**: build EXE / APK và đăng bản thử nghiệm riêng theo nền tảng.
- `release`: phát hành một bản ổn định từ tag `vX.Y.Z` kèm ZIP Windows và APK Android. Dùng khóa ký Android hiện có trong GitHub Secrets để cài đè lên các bản đã ký trước đó.
- `models`: (chạy tay) export + verify Opus/Vinai CT2 rồi đăng lên Hugging Face `anhbui02/screentrans-models` bằng secret `HF_TOKEN`, merge giữ các model đã có trên manifest.
- `subtitles-repo`: kiểm tra repo dataset phụ đề `anhbui02/screentrans-subtitles` trên Hugging Face, chưa có thì tạo (công khai) bằng secret `HF_TOKEN`. Chạy khi sửa `windows/app/subtitles/hub.py`, mỗi thứ Hai, hoặc chạy tay (có thể nhập repo khác). Trên máy: `cd windows && HF_TOKEN=hf_… python -m app.subtitles.hub ensure-repo`.

## Bản quyền

Mã nguồn: **AGPL-3.0** ([LICENSE](LICENSE)). Model và dữ liệu bên thứ ba có giấy phép riêng — xem [NOTICE.md](NOTICE.md)
(opus-mt: Apache-2.0 / CC-BY 4.0, vinai: AGPL-3.0, wordfreq: CC BY-SA 4.0; dữ liệu huấn luyện: `DATA_LICENSES.md` đi kèm model).
