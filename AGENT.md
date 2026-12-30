# ScreenTrans — OCR màn hình & dịch Anh → Việt khi chơi game (Windows + Android)

> Đặc tả để **Claude Code** triển khai. Thiết kế đầy đủ và lý do các quyết định: [docs/superpowers/specs/2026-11-16-screentrans-design.md](docs/superpowers/specs/2026-11-16-screentrans-design.md). Làm lần lượt theo Phase; mỗi Phase phải chạy được, có test, và báo cáo benchmark trước khi sang Phase tiếp.

## 1. Mục tiêu

Vừa chơi game vừa đọc bản dịch tiếng Việt của chữ tiếng Anh trên màn hình, độ trễ thấp, **chạy hoàn toàn trên thiết bị** (offline), trên **Windows 10/11** và **Android**.

- **Live:** chọn khung thoại một lần → app tự dịch mỗi khi chữ đổi (game kiểu visual novel như Reverse: 1999, phụ đề, hội thoại NPC).
- **Một lần:** phím tắt (Windows) / nút nổi (Android) → chọn vùng bất kỳ → dịch (mô tả vật phẩm, nhiệm vụ, menu).
- Dùng được cho **nhiều game**: hồ sơ theo game tự nhận, bảng thuật ngữ tự lớn dần.

**Thất bại nếu:** game giật/tụt FPS; cần mạng mới dịch được; game mới phải cấu hình nhiều; bản dịch hiện khi câu thoại đã qua.

## 2. Phạm vi

- Nguồn mặc định: **tiếng Anh, dịch trên máy**. Ngôn ngữ khác (trước hết **tiếng Nhật**) dịch qua **engine từ xa Custom server** (LLM). Đích: tiếng Việt.
- Kiến trúc đa ngôn ngữ từ đầu: hồ sơ game có `source_lang`; OCR, hậu xử lý, model chọn theo ngôn ngữ; manifest model ghi cặp ngôn ngữ.
- Nền tảng: Windows + Android. Các nền tảng khác làm sau.
- Không cần: đăng nhập, cloud, đồng bộ, API dịch online.

## 3. Thiết bị mục tiêu & ràng buộc

- Laptop: GTX 1650 Ti 4 GB VRAM, 16 GB RAM → **không dùng GPU cho OCR/dịch** (để dành cho game). Dịch chạy CPU, int8, giới hạn luồng.
- Điện thoại: POCO X8 Pro → dịch trên máy bằng CPU, 2 luồng.
- Không gọi API dịch online của bên thứ ba. Dịch **mặc định trên máy**. Kaggle dùng để fine-tune; Custom server làm **engine từ xa tùy chọn** (mục 7) — không bao giờ là đường bắt buộc.
- File cài đặt không chứa model; model tải lần đầu từ repo model public trên Hugging Face Hub.
- Chỉ dùng cá nhân; không cần ký code Windows.
- Game Windows chạy **cửa sổ / borderless**. Fullscreen độc quyền không hỗ trợ (không hook DirectX); phát hiện được thì hiện hướng dẫn đổi sang borderless.
- Android minSdk 29, target SDK mới nhất.

## 4. Tech stack

| Thành phần | Windows | Android |
|---|---|---|
| Ngôn ngữ | Python 3.11 | Kotlin |
| UI / overlay | PySide6 (cửa sổ chính + tray; overlay frameless, always-on-top) | View overlay `TYPE_APPLICATION_OVERLAY`, nút nổi |
| Chụp màn hình | `mss` (đa màn hình, DPI) | MediaProjection (foreground service) |
| OCR chính | Windows OCR qua `winocr` | ML Kit Text Recognition (Latin, bundled) |
| OCR dự phòng | RapidOCR (model PaddleOCR trên onnxruntime) | — |
| Dịch | CTranslate2 int8 CPU + tokenizer `transformers`/`sentencepiece` | ONNX Runtime int8 (encoder + decoder có KV-cache) + SentencePiece |
| Phím tắt | `keyboard` hoặc `pynput` | — |
| Cấu hình | `config.yaml` | DataStore |
| Hồ sơ game, thuật ngữ | JSON theo schema trong `shared/` | cùng schema |
| Test | `pytest` | JUnit (`./gradlew test`) |
| Đóng gói | PyInstaller `--noconsole` | Gradle `assembleRelease`, ký bằng keystore |
| CI/CD | GitHub Actions | GitHub Actions |

## 5. Cấu trúc repo (monorepo)

```
screentrans/
├── README.md
├── AGENT.md
├── docs/superpowers/specs/      # thiết kế
├── shared/
│   ├── design/tokens.json       # màu, cỡ chữ, khoảng cách, tên và thứ tự các trang, nhóm Cài đặt của cả hai app
│   ├── schemas/                 # profile.schema.json, glossary.schema.json, model-manifest.schema.json
│   ├── glossary/common.json     # thuật ngữ chung (HP, MP, Buff, Quest...)
│   └── fixtures/postprocess/    # input dòng OCR → output kỳ vọng; cả Python và Kotlin phải pass
├── windows/
│   ├── requirements.txt
│   ├── config.yaml
│   ├── app/
│   │   ├── main.py              # TrayApp: khay + hotkey + vòng đời, nối các trang với worker
│   │   ├── gui/                 # cửa sổ (main_window), mỗi trang một file (*_page, models_dialog, terms_dialog), widgets, theme
│   │   ├── history.py           # Lịch sử: một file JSONL mỗi game trong data_dir/history
│   │   ├── cli.py               # python -m app.cli --image sample.png
│   │   ├── config.py
│   │   ├── capture.py           # mss, DPI
│   │   ├── live.py              # phát hiện thay đổi + chờ chữ ổn định
│   │   ├── profiles.py          # hồ sơ game, nhận game theo process foreground
│   │   ├── glossary.py          # placeholder, tên riêng tự động, ghi sửa
│   │   ├── models.py            # tải model theo manifest, kiểm SHA-256
│   │   ├── cache.py             # LRU + SQLite
│   │   ├── ocr/{base,windows_ocr,rapid_ocr}.py
│   │   ├── text/postprocess.py
│   │   └── translate/{base,ct2_marian,ct2_mbart,remote}.py
│   ├── scripts/benchmark.py
│   └── tests/
├── android/                     # dự án Gradle (app module Kotlin)
├── models/
│   ├── export.py                # HF → CT2 int8 (Windows) + ONNX int8 (Android), tạo manifest.json
│   └── verify.py                # so output CT2/ONNX với transformers gốc
├── training/
│   ├── kaggle_finetune.ipynb    # Phase 6
│   └── kaggle_serve.ipynb       # engine từ xa tùy chọn (Phase 5)
└── .github/workflows/
    ├── ci.yml
    ├── build-windows.yml
    ├── build-android.yml
    ├── release.yml
    └── models.yml
```

## 6. Luồng xử lý (chung hai nền tảng)

```
Chụp vùng → [Live: phát hiện thay đổi → chờ chữ ổn định] → OCR → hậu xử lý
→ bảo vệ thuật ngữ (placeholder) → cache → dịch batch → khôi phục thuật ngữ → overlay
```

## 7. Engine dịch

Interface: `Translator.translate(list[str]) -> list[str]` — luôn dịch **theo batch**. Model load **một lần**, chạy trên thread riêng, chỉ chạy khi có chữ mới.

| Model | Ghi chú |
|---|---|
| `Helsinki-NLP/opus-mt-en-vi` (Marian, ~75M) | Nhanh. **Mặc định Android** (ONNX, CPU 2 luồng: 53 ms/câu trên POCO X8 Pro). Trên Windows là tùy chọn nhanh (CT2: ~250 ms/đoạn 50 từ) |
| `vinai/vinai-translate-en2vi-v2` (mBART) | **Đã loại khỏi app 2026-11-24** (người dùng xác nhận yếu hơn Opus): workflow `models` không export nữa, `models.manifest --remove vinai-en2vi` xoá khỏi manifest HF — app không còn hiện để tải/chọn; chỉ còn làm comparator offline (`models/registry.py`). Bản đã tải trước vẫn dùng được. CT2: ~260–300 ms/câu, ~1,2 s/đoạn 50 từ, 439 MB, +454 MB RAM. Tokenizer `src_lang="en_XX"`, decode với `target_prefix=[["vi_VN"]]`. **Bắt buộc** `models/verify.py` so output CT2/ONNX với `transformers` gốc. |

- **Model mặc định đã chốt sau Phase 0:** Windows = vinai (chấp nhận phím tắt dịch đoạn dài ~1–1,5 s, vượt ngân sách 500 ms ở mục 13 — ngân sách đó áp cho opus-mt); Android = opus-mt ONNX. *(Đã đổi 2026-11-23: mặc định Windows = `opus-mt-en-vi`, xem `docs/superpowers/specs/2026-11-23-natural-translation-llm-analysis-design.md`.)* Hiển thị "Đang dịch…" khi bản dịch mất > 300 ms.
- `beam_size` cấu hình được (mặc định 2). Windows: `intra_threads=2`, `inter_threads=1`.
- Thiếu model → app hiện màn hình tải model (không crash).
- Load model **ngầm ngay khi khởi động** (Android: khi bật foreground service), sau đó dịch một câu mẫu để làm nóng. Người dùng dịch khi chưa load xong → overlay hiện "Đang tải model…", có kết quả thì tự hiện. Benchmark ghi thêm thời gian load.

**Engine từ xa tùy chọn (`remote`)**
- Server: `training/kaggle_serve.ipynb` — load model trên GPU Kaggle (model đặt sẵn trong Kaggle Dataset để không tải lại mỗi phiên), FastAPI + ngrok. `POST /translate` `{"system": ..., "prompt": ..., "source_lang": "en"}` (câu lệnh app đã dựng sẵn theo `shared/fixtures/llm`, giống mọi engine LLM) → `{"translations": [...]}`; `GET /health` (trả model đang chạy, ngôn ngữ hỗ trợ). Bắt buộc `Authorization: Bearer <token>` (token sinh khi chạy notebook).
- Model server mặc định: **LLM ~7B instruct lượng tử 4-bit qua vLLM** (dòng Qwen hoặc tương đương, chọn ở spike), prompt dịch sang tiếng Việt kèm vài câu thoại trước làm ngữ cảnh + thuật ngữ. Notebook có tùy chọn đổi sang LLM ~3B hoặc NLLB-200 3.3B (nhanh hơn). Spike: so 3 model trên cùng đoạn thoại game thật.
- Client (`translate/remote.py`, Kotlin tương ứng): URL + token trong cài đặt; **timeout theo ngôn ngữ**: `en` 1,5 s, `ja` 8 s (cấu hình được).
  - Ngôn ngữ **có** model local (en): lỗi/quá hạn → tự dùng model trên máy, overlay hiện chấm trạng thái, thử lại server sau 30 s.
  - Ngôn ngữ **không có** model local (ja): lỗi/quá hạn → overlay báo "Server dịch chưa bật / không phản hồi", thử lại sau 30 s.
- Chỉ khi bật remote thì text mới được gửi ra ngoài.

## 8. Hậu xử lý văn bản (`postprocess`)

1. Sắp xếp dòng (trên→dưới, trái→phải), nhóm **đoạn** theo khoảng cách dọc.
2. Nối dòng trong đoạn; sửa gạch nối cuối dòng (`informa-` + `tion` → `information`).
3. **Tách tên nhân vật:** nếu hồ sơ có vùng `name` thì dùng vùng đó; nếu không, dòng đầu ngắn (≤ 3 từ, viết hoa chữ đầu, không có dấu câu cuối) tách biệt phía trên → là tên, không dịch.
4. **Câu lựa chọn:** mỗi khối tách biệt trong vùng `choices` dịch riêng, giữ thứ tự.
5. Tách câu (regex hoặc `pysbd`), làm sạch ký tự rác, bỏ dòng chỉ có ký hiệu/số.
6. Sau khi dịch, ghép câu lại theo đoạn.

Test bằng fixtures trong `shared/fixtures/postprocess/`: nhiều đoạn, gạch nối, dòng rác, câu qua nhiều dòng, dòng tên, nhiều lựa chọn. Bản Kotlin phải pass cùng fixtures.

## 9. Bảng thuật ngữ

- Ba lớp, ưu tiên từ trên xuống: **theo game** → **tự động (tên riêng)** → **chung**.
- Loại mục: `keep` (giữ nguyên) và `map` (bản dịch cố định).
- Trước khi dịch thay thuật ngữ bằng placeholder (`⟦0⟧`, `⟦1⟧`…), sau khi dịch khôi phục. Nếu placeholder bị hỏng trong output → dịch lại câu đó không dùng placeholder.
- **Tên riêng tự động:** từ viết hoa không đứng đầu câu, xuất hiện ≥ 3 lần trong phiên, không thuộc danh sách từ tiếng Anh thông dụng → thêm `keep` vào lớp tự động (người dùng xem/xóa được).
- **Sửa từ overlay**, hai thao tác:
  - **Sửa từng câu** (đoạn nhiều câu được tách ra) → lưu vào `overrides` của hồ sơ game (câu nguồn chuẩn hóa → bản dịch người dùng), lần sau dùng luôn, không qua model; ghi thêm `corrections.jsonl`.
  - **Đánh dấu từ/cụm từ** trong câu gốc → `keep` hoặc `map` → thêm vào bảng thuật ngữ của game.
- Thứ tự áp dụng: `overrides` → cache → thuật ngữ + model.

## 10. Hồ sơ game

- Mỗi game một file JSON (schema `shared/schemas/profile.schema.json`): định danh (Windows: tên exe; Android: package name), `live.mode` (`dialogue` | `area`), vùng `dialogue` / `name` / `choices` / `area` (tùy chọn), engine OCR, `interval_ms`, `settle_ms`, `change_threshold`, đường dẫn bảng thuật ngữ.
- Tọa độ vùng lưu **tương đối (0–1) theo cửa sổ game** (Windows) / màn hình (Android) để không lệch khi đổi độ phân giải, DPI, xoay màn hình.
- Tự nhận game: Windows theo process của cửa sổ foreground; Android theo `UsageStatsManager` (thiếu quyền → cho chọn tay).
- Game chưa có hồ sơ → tạo mặc định khi người dùng chọn vùng lần đầu.

## 11. Chế độ Live & overlay

> **Cập nhật 2026-12-30: giao diện v0.9.0** ([thiết kế](docs/superpowers/specs/2026-12-26-ui-redesign-design.md), [bảng đối chiếu và nghiệm thu](docs/superpowers/reports/2026-12-26-ui-parity.md)). Chỗ nào bên dưới khác mục này thì theo mục này.
> - **Trang:** Windows có menu trái Trang chính, Lịch sử, Thuật ngữ, Phụ đề, Model, Cài đặt. Android có thanh dưới Trang chính, Lịch sử, Thuật ngữ, Cài đặt; Phụ đề và Model nằm trong Cài đặt. Tên, thứ tự, màu lấy từ `shared/design/tokens.json`, hai app có test so với file này. Không thêm thư viện giao diện.
> - **Mỗi game một bộ dịch**, dùng cho cả Dịch một lần và Live; OCR vẫn riêng từng chế độ. Hồ sơ cũ có hai lựa chọn khác nhau: lấy của Dịch một lần, trừ khi một bên ngoại tuyến thì lấy ngoại tuyến (`shared/fixtures/profiles`). File vẫn ghi đủ hai trường cũ với cùng giá trị.
> - **Không gửi chữ ngoài ý người dùng:** chọn Ngoại tuyến là dừng gửi ngay, kể cả việc đang chạy. Bộ dịch trực tuyến hỏi lại ngay sau khi kết nối xong, trước khi chữ đi (Windows `remote.ask_before_sending`, Android `beforeBody` trong `RemoteClients.kt`); chữ đã gửi thì không lấy lại được. Gemini, OpenAI, Claude, Custom server sai khóa thì không gửi nữa và dùng model trên máy, cho tới lần `set_game` kế tiếp (lưu lại khóa, chọn lại bộ dịch, đổi game, mở lại app, hoặc đổi thuật ngữ, ghi chú, phụ đề, model, OCR). Google Dịch (Windows) không tự ngừng gửi và không có dự phòng: mỗi lần dịch vẫn gửi, lỗi thì báo lỗi. Nhãn trên Trang chính nói bộ dịch vừa chạy thật.
> - **Lịch sử** thay hộp thoại Sửa bản dịch trên Windows; `Ctrl+Alt+E` mở câu mới nhất. Trên Android, "Sửa bản dịch" ở nút nổi vẫn là lớp phủ trong game.
> - **Ảnh xem trước** trên Trang chính chỉ nằm trong bộ nhớ. Windows cập nhật tối đa 2 lần mỗi giây khi trang đang hiện; Android giữ khung của lần dịch gần nhất.
> - **Android:** việc bấm từ Trang chính dùng đúng game trang đang hiện; Live giữ game đó tới khi dừng. Màn hình chủ và Cài đặt của máy không bao giờ là game.
> - **Cài đặt có hiệu lực ngay.** Chỉ chữ gõ (khóa, URL, tên model, giới hạn, ghi chú) có nút Lưu riêng, và không bị bỏ mà không hỏi khi rời trang.

> **Cập nhật 2026-11-18 (người dùng chọn) — Live đè lên chữ gốc, dịch realtime từng câu.** Thay cho Live khung thoại (thẻ cạnh vùng) / Live vùng lớn ở trên:
> - Live có **hai phạm vi**: **Toàn màn hình** và **Vùng** (một hoặc nhiều vùng đã chọn). Cả hai **đè bản dịch lên đúng chỗ từng khối chữ gốc** (như chế độ toàn màn hình một lần), click-through. Bỏ kiểu thẻ đặt cạnh vùng. Thay quyết định cũ "không có Live toàn màn hình".
> - Cùng một cơ chế cho cả hai phạm vi: máy trạng thái chờ chữ + theo dõi khối (chỉ dịch khối mới/đổi, gỡ khối biến mất, tối đa `area_max_blocks`), OCR tối đa 1 lần / `area_min_interval_ms` khi màn hình động liên tục.
> - **Realtime từng câu:** khi chữ đang chạy, OCR mỗi `partial_interval_ms` (mặc định 500); câu nào đã **xong** (theo sau bởi câu khác, hoặc là câu cuối có `.`/`!`/`?`/`…` và giống hệt ở hai lần OCR liên tiếp) thì dịch và hiện ngay; câu đang gõ dở không hiện. Câu đã hiện không đổi nữa (trừ khi OCR đọc lại khác). Khi chữ dừng hẳn → dịch nốt phần còn lại (kể cả câu không có dấu kết thúc). Không dịch nháp từng chữ.
> - Android không loại overlay khỏi ảnh chụp được: ẩn lớp bản dịch ~0,2 s mỗi lần chụp OCR (nháy nhẹ). Người dùng chọn thử trước **chụp "Một ứng dụng"** (Android 14+, chọn game trong hộp thoại cấp quyền): nếu overlay không lọt vào ảnh thì không cần ẩn, không nháy; kiểm tra bằng mục "Kiểm tra chụp màn hình". **Kết quả 2026-11-18 trên máy người dùng (Xiaomi, Android 16): chụp "Một ứng dụng" → KHÔNG DÍNH; "Toàn màn hình" → CÓ DÍNH (ảnh lưu lại thấy ô hồng) — bài kiểm tra đúng. Overlay không chạm được của Android 12+ bị hệ thống giới hạn độ đục ~80%.** → Android đè lên không nháy; app tự dò lại mỗi phiên (`CaptureProbe`), "Toàn màn hình" thì ẩn khi chụp và bỏ qua thay đổi do chính overlay gây ra.

- Máy trạng thái **ĐỨNG YÊN → ĐANG ĐỔI → ỔN ĐỊNH**:
  - ĐỨNG YÊN: chụp mỗi `interval_ms` (mặc định 300). So ảnh thu nhỏ grayscale (rộng 160 px, đếm số ô lệch quá 16 mức xám) với **ảnh ngay trước**; vượt `change_threshold` (số ô) → ĐANG ĐỔI.
  - ĐANG ĐỔI: chụp mỗi `active_interval_ms` (mặc định 100); ảnh còn khác → đặt lại đồng hồ; không đổi đủ `settle_ms` (mặc định 250) → ỔN ĐỊNH. Quá `max_wait_ms` (mặc định 2000) vẫn chưa yên → coi như ỔN ĐỊNH.
  - ỔN ĐỊNH: OCR → nếu text mới bắt đầu bằng text OCR lần trước và dài hơn mà ảnh vẫn đổi (chữ đang chạy) thì quay lại ĐANG ĐỔI; nếu text giống bản đã dịch → không dịch; còn lại → dịch → ĐỨNG YÊN.
- **Live vùng lớn** (`live.mode: area` trong hồ sơ game, mặc định `dialogue`): cho game thoại **bong bóng** / chữ ở vị trí thay đổi. Người dùng chọn một vùng lớn; `ignore_regions` loại HUD. Cùng máy trạng thái chờ ổn định, nhưng OCR tối đa 1 lần mỗi `area_min_interval_ms` (1000). Nhóm khối chữ → so với khối đang hiển thị (text chuẩn hóa + vị trí gần) → **chỉ dịch khối mới/đổi**, gỡ overlay khối biến mất; tối đa `area_max_blocks` (30). Overlay đè đúng vị trí từng khối, click-through, không nằm trong ảnh chụp. Test bằng chuỗi khung hình giả lập: bong bóng mới xuất hiện, bong bóng cũ biến mất, nền động liên tục (≤ 1 OCR/s).
- Hồ sơ game có thể khai báo `ignore_regions` (vd góc có mũi tên ▼ nhấp nháy) — bị loại khỏi phép so ảnh.
- Test `live` bằng chuỗi khung hình giả lập: chữ chạy, bấm skip, mũi tên nhấp nháy, nền động liên tục, fade-in.
- Text giống lần trước → không dịch. Câu đã có → lấy từ cache.
- Overlay Live **click-through** (Windows `WS_EX_TRANSPARENT`; Android `FLAG_NOT_TOUCHABLE`), có nút nhỏ tạm ẩn / chuyển sang chế độ tương tác để sửa bản dịch.
- **Overlay đặt cạnh khung thoại, không che chữ gốc** (mặc định phía trên, tràn thì đặt dưới) và **không bao giờ nằm trong vùng chụp** (tránh OCR chính bản dịch). Windows thêm `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`. Android: nếu buộc phải chồng thì cắt vùng chụp tránh phần overlay.
- Overlay chung: nền tối bán trong suốt, chữ trắng, font hỗ trợ tiếng Việt (Windows: Segoe UI), cỡ chữ và độ trong cấu hình được, tùy chọn hiện bản gốc song song.
- Windows có **cửa sổ chính** (bố cục trong mục này là của 2026-11-22, đã thay bằng v0.9.0 ở trên; phần ẩn cửa sổ và khay vẫn đúng): khởi động hiện trên taskbar, có các nút **Dịch vùng / Toàn màn hình / Bật Live**, cài đặt nhanh (cỡ chữ, độ tối nền, bộ OCR, độ nhận diện chữ, phạm vi + vùng Live) và công cụ Dịch bằng / Model / Thuật ngữ / Sửa bản dịch. *(2026-11-25: 🔍 Phân tích game + danh sách người nói tự học + câu dịch tự động trên Windows — `docs/superpowers/specs/2026-11-25-game-context-analyser-design.md`; Android chưa có.)* *(2026-11-25: bỏ kiểu "Giống game" và tùy chọn bản dịch dài trên Windows — Live luôn chữ trắng nền tối, khung kéo dài; xem `docs/superpowers/reports/2026-11-25-ocr-upscale.md` cho độ nhận diện chữ.)* **X hoặc minimize chỉ ẩn xuống tray**, Live và hotkey tiếp tục chạy; click tray hoặc "Mở ScreenTrans" để mở lại, "Thoát" mới dừng app. Các nút từ cửa sổ, hotkey và tray đều tự ẩn cửa sổ đang hiện trước khi chọn/chụp; khi cửa sổ đã ẩn thì giữ đường thực thi ngay như cũ. Cài đặt từ cửa sổ chỉnh đúng profile đang hiển thị; đổi model/cài đặt không chuyển Live sang game foreground khác.
- Windows một lần: `Ctrl+Alt+T` chọn vùng → overlay (Esc / click ngoài để đóng, nút copy, nút sửa). `Ctrl+Alt+L` bật/tắt Live. Tray: mở lại cửa sổ, bật/tắt Live, đổi engine OCR/dịch, mở cài đặt, thoát.
- Android: nút nổi — chạm mở menu: **Dịch vùng Live** / **Toàn màn hình** / **Chọn vùng mới**; thông báo foreground service có nút dừng.
- **Toàn màn hình (một lần):** Windows `Ctrl+Alt+F`; Android: menu nút nổi → "Toàn màn hình". Chụp cả màn hình → OCR → nhóm **khối chữ** theo vị trí → lọc khối chỉ số/ký hiệu → cache → dịch batch → overlay **đè đúng vị trí từng khối**; hiện "Đang dịch…", khối nào xong hiện trước. Esc / chạm ra ngoài để đóng. Chạm một khối: bản gốc, copy, sửa, **"Dùng khối này làm vùng Live"** (lưu vào hồ sơ game). **Không có Live toàn màn hình.**
- Xử lý đúng DPI scaling (125%, 150%) và nhiều màn hình trên Windows.

## 12. Cache, dữ liệu, model

- **Lịch sử** (`history/` trong thư mục dữ liệu của cả hai app): một file JSONL mỗi game, mỗi dòng **một câu**, 1.000 câu gần nhất. Bật sẵn, tắt bằng Cài đặt → Dữ liệu → **Lưu lịch sử**. Không rời máy: loại khỏi sao lưu tự động của Android, không ghi chữ trong game vào log hay exception. Quy tắc: `shared/fixtures/history`, Python là chuẩn, Kotlin pass cùng file.
- Hồ sơ, thuật ngữ: file chưa đọc được thì **không ghi đè**; ghi ra file tạm rồi thay trong một bước.
- Model trên Windows: nạp bản mới nhất **đang có trên máy**, không hỏi mạng. Chỉ nút **Cập nhật** ở trang Model tải bản mới. Model của manifest công khai nạp lỗi thì so SHA-256 với manifest và tải lại file thiếu hoặc hỏng (cần mạng). Model thêm từ thư mục không bao giờ tự bị thay.

- Cache LRU (key = câu đã chuẩn hóa + model id) + SQLite giữ giữa các lần chạy.
- Ghi `translations.jsonl` (gốc, dịch, model, game) và `corrections.jsonl`. Windows bật sẵn, tắt cả hai ở Cài đặt → Dữ liệu → **Ghi dữ liệu dịch**; `save_corrections: false` trong `config.yaml` tắt riêng `corrections.jsonl`. Ghi không được (đĩa đầy, file bị khóa) thì bỏ qua, không làm hỏng lần dịch.
- Đường dẫn ghép từ id game hoặc tên tải về không được ra ngoài thư mục của app: Windows qua `paths.inside` (hoặc làm sạch như `ProfileStore._path`), Android làm sạch bằng `gameFile` và kiểm lại trong `ModelStore`.
- Android: việc tải model và phụ đề thuộc `AppDownloads` (`OneDownload`), sống cùng tiến trình; mỗi loại một việc một lúc.
- **Android ghi dữ liệu từ 2026-11-24:** Cài đặt → **Dữ liệu** → **Ghi dữ liệu dịch** (**mặc định TẮT**, bật mới ghi cả 2 file; `Prefs.savePairs`). `Pipeline.pairLogger` chỉ ghi câu dịch mới (không ghi cache hit / bản người dùng tự sửa), credit đúng model (remote hay local fallback) và game; `DataLogger` (app-core) ghi JSONL cùng schema Windows vào `filesDir`. Nút **Chia sẻ** từng file qua FileProvider để mang sang PC/Kaggle làm `EXTRA_TSV`.
- Model đăng trên **repo model public ở Hugging Face Hub** (repo code private nên không dùng Release để chứa model), kèm `manifest.json` (tên, nền tảng, định dạng, URL, SHA-256, kích thước, phiên bản). App đọc manifest từ URL cố định, **chỉ tải model người dùng chọn**, kiểm SHA-256, lưu vào thư mục dữ liệu app; xóa/đổi model trong cài đặt. Kiểm tra giấy phép từng model trước khi đăng lại.
- Dung lượng đo ở Phase 0: CT2 opus-mt 78 MB, CT2 vinai 439 MB, ONNX opus-mt (Android) 131 MB. App Windows ước tính ~250–350 MB, `.apk` ước tính ~40–60 MB (chưa gồm model).
- ONNX Android: nén int8 **per-channel**, nén encoder + 2 decoder **trước** rồi mới merge. `onnxruntime` Python và `ortVersion` Gradle **phải cùng phiên bản** (hiện 1.32.0).

`windows/config.yaml` mẫu:

```yaml
hotkeys:
  translate_region: "ctrl+alt+t"
  translate_fullscreen: "ctrl+alt+f"
  toggle_live: "ctrl+alt+l"
ocr:
  engine: windows          # windows | rapid
translator:
  model: opus-mt-en-vi    # opus-mt-en-vi | screentrans-en-vi (theo manifest; vinai-en2vi đã bỏ 2026-11-24)
  beam_size: 2
  intra_threads: 2
overlay:
  font_size: 14
  opacity: 0.85
  show_source: false
live:
  interval_ms: 300
  active_interval_ms: 100
  settle_ms: 250
  max_wait_ms: 2000
  area_min_interval_ms: 1000   # Live vùng lớn: tối đa 1 OCR mỗi giây
  area_max_blocks: 30
  change_threshold: 5
cache:
  max_items: 5000
  persist: true
logging:
  save_pairs: true
  save_history: true           # lịch sử dịch (history/), chỉ trên máy
models:
  manifest_url: "https://huggingface.co/<owner>/screentrans-models/resolve/main/manifest.json"
```

## 13. Ngân sách hiệu năng (tiêu chí nghiệm thu)

| Chỉ số | Windows | Android |
|---|---|---|
| Một lần: chọn vùng xong → hiện bản dịch (~50 từ) | < 500 ms | < 800 ms |
| Live: chữ ổn định → hiện bản dịch (1–2 câu) | < 400 ms | < 600 ms |
| Toàn màn hình: OCR cả màn hình | < 500 ms | < 500 ms |
| Toàn màn hình: khối đầu tiên hiện / tất cả (~20 khối) | < 1 s / < 5 s | < 1 s / < 3 s |
| CPU khi Live và màn hình không đổi | < 2% | không OCR/dịch |
| Live vùng lớn khi màn hình đổi liên tục | ≤ 1 OCR/giây | ≤ 1 OCR/giây |
| GPU dùng cho OCR/dịch | 0 | — |
| RAM thêm của app | < 1.5 GB | < 600 MB |
| FPS game | không giảm rõ rệt (đo trước/sau) | như Windows |

Ngoài ra: hiển thị đúng tiếng Việt có dấu; vùng không lệch ở 125%/150% DPI; mọi test pass trên CI.

## 14. CI/CD (GitHub Actions)

- `ci.yml` — mỗi push/PR: pytest (`windows-latest`), `./gradlew test`, fixtures dùng chung.
- `android-screens.yml` — chạy app Android trên máy ảo (API 29, 33, 34) với dữ liệu bịa, chụp các trang, báo lỗi khi app sập; tự chạy khi đẩy thay đổi của `android/` lên `main` hoặc `ui-redesign`, nhánh khác thì chạy tay.
- `build-windows.yml` — PyInstaller `--noconsole` → artifact `.zip`; đóng dấu `app/_build.py` (`BUILD_SHA`) và đăng pre-release `nightly-windows` (run trễ, commit không còn là head → bỏ publish).
- `build-android.yml` — `assembleRelease`, ký bằng keystore từ Secrets (`ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`) → artifact `.apk`; đóng dấu `build_info.json` (`sha`/`build`/`signed`) + `versionCode=run_number`, đăng pre-release `nightly-android`.
- **Auto-update kênh nightly**: app tự kiểm tra bản mới (mở app, tối đa 1 lần/24h, so SHA với tag của nền tảng), tải nền có kiểm chứng SHA-256/zip và cập nhật bằng 1 chạm — Windows đổi thư mục cài có backup `ScreenTrans.old-*` (không `/MIR`), Android mở system installer (chỉ build `signed=true`; backup/restore dữ liệu qua SAF trong ⚙ → 📊 Dữ liệu). Runbook: `docs/superpowers/reports/2026-11-24-auto-update-runbook.md`.
- `release.yml` — push tag `v*`: chạy hai build và đính kèm vào GitHub Release.
- `models.yml` — chạy tay: tải model HF, export CT2 int8 + ONNX int8, chạy `models/verify.py`, tạo manifest, upload lên repo model public trên HF Hub (secret `HF_TOKEN`).
- Repo GitHub do người dùng tạo (đề xuất private).

## 15. Các Phase

### Phase 0 — Khởi tạo & spike ✅ (kết quả: [docs/superpowers/reports/2026-11-17-phase0-results.md](docs/superpowers/reports/2026-11-17-phase0-results.md))
- [x] Cấu trúc monorepo, `.gitignore`, `ci.yml` khung chạy được.
- [x] Spike A (đo trên 6 ảnh Reverse: 1999: Windows OCR CER 2,4% / 27 ms, chốt mặc định; RapidOCR ~5 s): `winocr` trên ảnh chụp thoại Reverse: 1999 (và thử RapidOCR) — đo độ chính xác, tốc độ. Thiếu gói English OCR thì in hướng dẫn cài.
- [x] Spike B: vinai + opus-mt qua CT2 int8, so với `transformers` gốc (đặc biệt token ngôn ngữ mBART).
- [x] Spike C (đạt: 53 ms/câu, +177 MB RAM): opus-mt ONNX int8 (encoder + decoder merged có KV-cache, export bằng `optimum`) + SentencePiece + vòng giải mã greedy bằng Kotlin, ORT CPU 2 luồng (thử thêm XNNPACK EP), trong app thử tối thiểu. **Đạt** nếu trên POCO X8 Pro: < ~300 ms/câu ~20 từ, RAM < 400 MB, output khớp bản Python. **Không đạt** → phương án dự phòng: ML Kit Translation (en→vi offline, ~30 MB; chất lượng trung bình, không fine-tune được).

### Phase 1 — Lõi Windows (CLI) ✅ (plan: [docs/superpowers/plans/2026-11-17-phase1-windows-core.md](docs/superpowers/plans/2026-11-17-phase1-windows-core.md))
- [x] `capture`, `ocr/windows_ocr`, `text/postprocess`, `glossary`, `translate/ct2`, `cache`, `models`, `pipeline`.
- [x] `python -m app.cli --image sample.png` / `--screen x,y,w,h` in bản dịch.
- [x] Fixtures dùng chung (`shared/fixtures/postprocess/`, quy tắc trong README) + unit test. `windows/scripts/benchmark.py`.
- [x] `models.yml` (chạy tay) — **còn chờ người dùng** tạo repo HF + secret `HF_TOKEN` và chạy lần đầu.
- Placeholder thuật ngữ: **`[i]`** (vinai giữ 10/10; `⟦i⟧` bị xóa 0/10).
- Benchmark (laptop, cache tắt, trung vị 3 lần; OCR 20–60 ms):

| Model / beam | 1 câu thoại | 2 câu thoại | Load (gồm import transformers) |
|---|---|---|---|
| vinai / 2 | 270–310 ms | **780–950 ms** (vượt ngân sách Live 400 ms) | ~8,5 s |
| vinai / 1 | 290–305 ms | 620–810 ms | ~9 s |
| opus-mt / 2 | 65–105 ms | 205–280 ms | ~8 s |

  → Phase 3 (Live): hiện **từng câu ngay khi dịch xong** (câu đầu ~300 ms) thay vì đợi cả đoạn; cân nhắc lại vinai vs opus cho Live sau khi người dùng thử.

> **Thứ tự (người dùng chọn 2026-11-18, phương án C):** mỗi nền tảng có bản dùng được sớm (Phase 2 Windows, Phase 3 Android, đều chế độ một lần + toàn màn hình), rồi làm **Live một lần cho cả hai** ở Phase 4 (logic chờ ổn định / vùng lớn dùng chung qua fixtures).

### Phase 2 — GUI Windows (một lần + toàn màn hình)
- [ ] Tray + phím tắt toàn cục; `selector` (DPI, đa màn hình); `overlay` (copy, Esc, sửa).
- [ ] Chế độ **toàn màn hình** (`Ctrl+Alt+F`): nhóm khối chữ, lọc, overlay đè từng khối, "Dùng khối này làm vùng Live" (lưu vùng, dùng ở Phase 4).
- [ ] Model load trong worker thread (một `Pipeline` duy nhất cho thread đó), UI không đơ; "Đang tải model…", "Đang dịch…".
- [ ] `build-windows.yml`, phát hành bản Windows đầu tiên.

### Phase 3 — App Android cơ bản (một lần + toàn màn hình)
- [ ] MediaProjection foreground service, overlay + nút nổi (menu: **Dịch vùng** / **Toàn màn hình** / **Chọn vùng mới**), ML Kit OCR, ONNX dịch (`mt-core`), postprocess Kotlin (pass `shared/fixtures/postprocess`), thuật ngữ, cache.
- [ ] Model: đóng gói trong APK (hoặc tải theo manifest). Đo ngân sách trên POCO X8 Pro.
- [ ] `build-android.yml`, thêm `.apk` vào Release.

### Phase 4 — Live + hồ sơ game (Windows + Android)

> Chia hai kế hoạch: **4a — Live** ([plan](docs/superpowers/plans/2026-11-18-phase4a-live.md)): máy trạng thái + Live thoại + Live vùng lớn trên cả hai nền tảng; **4b** ([plan](docs/superpowers/plans/2026-11-18-phase4b-profiles.md)): **Live đè lên chữ gốc (toàn màn hình / vùng) + realtime từng câu**, hồ sơ game, sửa bản dịch, release `v0.1.0`.

- [x] `live` với phát hiện thay đổi + chờ ổn định + overlay click-through; **hiện từng câu ngay khi dịch xong** (vinai 2 câu ~0,9 s). Windows: `Ctrl+Alt+L`, CPU Live nhàn rỗi đo 0,15% (60 s, vùng 900×200). Android: menu nút nổi "Bật Live". *(4a — chờ người dùng nghiệm thu trên game thật.)*
- [x] **Live vùng lớn** (`live.mode: area`): giới hạn 1 OCR/s, so khối mới/cũ, chỉ dịch khối mới, overlay đè từng khối. Chế độ chọn trong tray / menu, nhớ giữa các lần chạy (hồ sơ theo game ở 4b).
- [x] `profiles` tự nhận game (Windows: cửa sổ foreground; Android: Usage Access / chọn tay); sửa bản dịch → `overrides` + `corrections.jsonl`; khóa cache = model + phiên bản + digest thuật ngữ. *(4b; tách tên/lựa chọn thay bằng Live đè từng khối — tên nhân vật vẫn giữ nguyên không dịch.)*
- [x] **Live đè lên chữ gốc** (toàn màn hình / vùng, vùng bỏ qua) + **realtime từng câu**; Android chụp "Một ứng dụng" không nháy. Windows CPU Live toàn màn hình nhàn rỗi 0,73%.
- [x] Fixtures dùng chung Python ↔ Kotlin: `live`, `live_blocks`, `live_sentences`, `profiles`.
- [ ] Nghiệm thu trên game thật + đo FPS trước/sau (chờ người dùng). Release `v0.1.0` (tag khi người dùng xác nhận).

### Phase 4c — Hiển thị & tiện ích (trước Phase 5)
> Người dùng chọn 2026-11-19: Phase 5 chỉ lo model (model lớn từ xa / tối ưu model); phần hiển thị và tiện ích tách ra đây.
- [x] **Chữ nghiêng / xoay** (vd bảng nhiệm vụ nghiêng trong Reverse: 1999): nhóm dòng theo khối và góc mà OCR trả về (ML Kit `Line.angle` / cornerPoints; Windows OCR theo vị trí từ) thay vì hình chữ nhật thẳng; tách câu, theo dõi khối và dịch như chữ thẳng; **bản dịch vẽ nghiêng theo đúng góc chữ gốc** (xoay khung + chữ quanh tâm khối), cả Live lẫn toàn màn hình một lần, Windows + Android. Fixtures dùng chung (dòng nghiêng 5°, 15°, chữ dọc → bỏ qua). Không xoay khi góc < 2°.
- [x] *(Xong 2026-11-20: xem/sửa thuật ngữ — fixtures `term_edit`; quản lý model qua Hugging Face `anhbui02/screentrans-models` — fixtures `model_catalog`, `models.manifest --upload`; Android: Cài đặt trên màn hình mở app, ⏻/✖ Tắt, danh sách model trong tab Máy.)* Màn hình cài đặt đầy đủ: Android đã có ⚙ (kiểu bản dịch, cỡ chữ, bản dịch dài, bộ OCR, công cụ); Windows đã có cửa sổ cài đặt (kiểu, cỡ chữ, bản dịch dài, model, bộ OCR, dịch bằng); còn: xem/sửa bảng thuật ngữ; tải/cập nhật/xóa model.
- [x] Các lỗi nhỏ để lại từ Phase 4b (danh sách trong báo cáo merge `phase-4b`): đọc hồ sơ lỗi mã hóa, thuật ngữ hỏng bị ghi đè, kéo cửa sổ khi Live, v.v.

### Phase 5 — Model: model lớn từ xa + tối ưu model
> Chỉ tập trung vào chất lượng / tốc độ dịch (người dùng chọn 2026-11-19).
- [ ] **Engine dịch từ xa bằng mô hình ngôn ngữ lớn** (người dùng chọn 2026-11-19), cả Windows + Android, *(5a Windows xong — [plan](docs/superpowers/plans/2026-11-19-phase5a-llm-windows.md), chờ thử thật bằng key Gemini; 5b (Android + ngữ cảnh game) chưa làm, xem mục dưới; Claude mặc định `claude-opus-5-5` theo người dùng chọn 2026-11-19)* chọn theo từng game trong hồ sơ (`translator.engine`: `local` mặc định | `gemini` | `openai` | `claude` | `kaggle`):
  - Nhà cung cấp: **Gemini**, **OpenAI**, **Claude** (API chính thức, key của người dùng) và **Custom server** (hiển thị trong app; `training/kaggle_serve.ipynb`, LLM ~7B 4-bit qua ngrok, token riêng). Tên model cấu hình được (mặc định: model rẻ/nhanh của mỗi hãng, ví dụ Claude `claude-haiku-5-5`).
  - Mục đích: hết "dịch cứng" / dịch thiếu của model nhỏ. Prompt gửi kèm **ngữ cảnh**: 2–3 câu thoại trước, tên nhân vật đang nói, bảng thuật ngữ của game (keep/map), yêu cầu dịch tự nhiên đúng giọng nhân vật, giữ nguyên tên riêng; trả JSON một bản dịch cho mỗi câu (gom các câu của một lần OCR vào một lần gọi).
  - Thứ tự vẫn là `overrides` → cache → engine; cache khóa theo engine + model. Bản dịch từ xa vẫn hiện từng câu (stream hoặc theo lô nhỏ).
  - **Fallback:** lỗi mạng / hết hạn mức / quá thời gian (mặc định 2,5 s cho Live, 6 s cho dịch 1 lần) → dịch bằng model local ngay, báo một lần; sai key → báo rõ, không thử lại liên tục.
  - **Key:** nhập trong màn hình cài đặt; Windows lưu mã hóa DPAPI trong `data_dir`, Android lưu bằng Android Keystore. Không ghi key vào log / `translations.jsonl`.
  - **Riêng tư & chi phí:** cảnh báo rằng chữ trong game được gửi tới nhà cung cấp; giới hạn số ký tự / ngày (cấu hình được) để tránh hóa đơn bất ngờ; hiện số ký tự đã dùng.
  - Test: client giả lập (đúng / chậm / lỗi 401, 429, 5xx / JSON sai) → fallback đúng; prompt có ngữ cảnh + thuật ngữ; cache theo engine. So sánh chất lượng bằng `windows/scripts/compare_engines.py` (thêm các engine này).
  - Ghi chú: Firefox Translations (Bergamot) hiện chỉ có Việt → Anh, chưa có Anh → Việt (kiểm tra 2026-11-19) — theo dõi, chưa dùng. Lingva công khai không dùng được (bị chặn); Lingva tự chạy Docker có thể thêm như một engine `google` tùy chọn.
- [ ] **5b — Android + ngữ cảnh game cho LLM** (người dùng chọn 2026-11-19: gộp vào 5b). *5b-1 (dùng chung + Windows) xong — [plan](docs/superpowers/plans/2026-11-19-phase5b1-llm-context-windows.md); 5b-2 (Android) xong — [plan](docs/superpowers/plans/2026-11-19-phase5b2-llm-android.md); chờ thử thật bằng key Gemini trên cả hai nền tảng.*
  - Android: port 5a (luật câu lệnh qua `shared/fixtures/llm`, client Gemini / OpenAI / Custom server bằng HTTP, Claude bằng SDK Java chính thức, fallback / back-off 30 s / sai key / giới hạn ngày, timeout cả cuộc gọi 2,5 s Live / 6 s dịch 1 lần, key bằng Android Keystore, mục "Dịch bằng" trong ⚙). Làm đúng ngay các lỗi review 5a (key không lộ, deadline toàn cuộc gọi, đếm ký tự trước khi gọi, Gemini 400 sai key).
  - **Ghi chú game trong hồ sơ** (`llm_notes`): bối cảnh + nhân vật và cách xưng hô (vd "Vertin: nữ, gọi Sonetto là 'em'"), gửi kèm mọi lần gọi; sửa trong Cài đặt (Windows + Android). Fixtures prompt thêm mục này.
  - **Ngữ cảnh riêng từng game, lưu xuống đĩa**: câu trước (8–10 câu, kèm người nói của từng câu) theo game, đổi game thì dùng ngữ cảnh của game đó, mở lại app vẫn còn; không mang ngữ cảnh game cũ sang game mới.
  - Cân nhắc prompt caching (Claude; Gemini / OpenAI tương tự) khi ghi chú game dài.
  - **Câu đã sửa làm ví dụ cho LLM**: gửi kèm vài câu sửa gần nhất của game (gốc → bản của người dùng) để mô hình theo đúng giọng / xưng hô; thuật ngữ đã được gửi sẵn.
  - **Thêm thuật ngữ bằng cách chọn chữ** trong cửa sổ "Sửa" (người dùng chọn 2026-11-19, thay cho gõ `nguồn = đích`): bấm một từ / kéo qua nhiều từ của câu gốc → "Giữ nguyên" (một chạm) hoặc "Dịch cố định" (chỉ gõ phần tiếng Việt); thuật ngữ đã thêm hiện thành thẻ có ✕; gợi ý tên riêng lặp lại (bộ đếm tên riêng có sẵn) một chạm để giữ nguyên. Windows + Android, lưu vào bảng thuật ngữ của game như hiện tại.
  - Các lỗi nhỏ để lại từ 5a (báo cáo merge `phase-5a`): tên model mặc định bị lưu như lựa chọn, chưa xóa được key, chặn sai key chỉ hết khi nhập key mới, cache chung cho mọi Custom server, Live mất hiện từng câu khi fallback, bản dịch fallback không được cache, `usage.json` ghi không an toàn, đổi engine lỗi giữ engine cũ, toàn màn hình dùng một người nói.
- [ ] *(Người dùng chọn 2026-11-20: chất lượng cao hơn = gọi LLM qua API như 5a/5b; **không** chạy model nặng / LLM trên máy, không tải model lớn về để đo; chỉ dùng model giấy phép mở — bỏ NLLB. Mục dưới chỉ còn tinh chỉnh model nhỏ đang có, không đổi sang model lớn.)* **Tối ưu model trên máy:** *(2026-11-20: `windows/scripts/bench_models.py` đo beam 1/2/4 × luồng 1/2/4 — kết quả trong báo cáo cho người dùng; chờ người dùng chọn mặc định; nút đo trên Android chưa làm.)* đo lại bằng `windows/scripts/compare_engines.py` trên câu thoại thật; Android: thử vinai lượng tử hóa int8 / ONNX (độ trễ trên POCO X8 Pro) hoặc model en→vi khác tốt hơn opus-mt cùng cỡ; Windows: beam / số luồng; dịch theo lô câu của một lần OCR. Chỉ thay model mặc định khi tốt hơn rõ trên bộ câu thật.

### Phase 6 — Model dịch nhỏ tốt hơn (fine-tune `opus-mt-en-vi` trên Kaggle)
> *Công cụ xong 2026-11-20 — [plan](docs/superpowers/plans/2026-11-20-phase6-finetune.md), hướng dẫn [training/README.md](training/README.md); chờ người dùng chạy notebook trên Kaggle rồi so sánh / export.*
> Người dùng chọn 2026-11-20: app mã nguồn mở, model phát hành cho mọi người → **chỉ dữ liệu giấy phép mở**; dữ liệu sinh
> bởi LLM (Claude / Gemini / OpenAI) **không** dùng cho model phát hành (điều khoản "không làm mô hình cạnh tranh"), chỉ
> qua công cụ để mỗi người tự tạo model riêng bằng key của mình. Rà giấy phép: [báo cáo](docs/superpowers/reports/2026-11-20-en-vi-licenses.md).
- [ ] **Model phát hành** (Apache-2.0 / CC-BY 4.0 như opus-mt, ghi công): fine-tune `Helsinki-NLP/opus-mt-en-vi` (75M, giữ tốc độ
  hiện tại: ~53 ms/câu trên điện thoại) bằng dữ liệu **cho phép**: ALT (CC BY 4.0), Tatoeba (CC BY 2.0 FR), translatewiki
  (CC BY 3.0), ELRC_2922 (CC BY 4.0), tập con lọc của NLLB-OPUS (ODC-By) / ParaCrawl-Bonus (CC0 đóng gói). Không dùng:
  PhoMT, IWSLT/TED2020/NeuLab, QED, MTet, OpenSubtitles, bản đóng gói lại trên HF. CC-BY-SA (WikiMatrix, wikimedia) chỉ
  khi chấp nhận phát hành model theo CC-BY-SA 4.0.
- [ ] **Model riêng (tùy người dùng)**: script `training/distill_data.py` sinh câu thoại tiếng Anh + bản dịch bằng LLM qua key
  của chính người dùng (Batch API, ước tính chi phí trước, thử 2.000 câu trước), cộng `corrections.jsonl` của họ;
  notebook dùng chung với model phát hành. Repo chỉ chứa công cụ — không chứa dữ liệu hay model sinh từ LLM; app nạp
  model riêng như model trên máy (thư mục models/).
- [ ] Notebook `training/kaggle_finetune.ipynb`: GPU T4/P100, checkpoint vào `/kaggle/working` (phiên tối đa 12 h), lọc dữ
  liệu (độ dài, tỷ lệ độ dài, trùng lặp, ngôn ngữ), `Seq2SeqTrainer` `fp16`, vài trăm nghìn – 1 triệu cặp.
- [ ] Đánh giá: bộ câu thoại game thật để riêng (không huấn luyện) + `compare_engines.py` (người dùng chấm) + sacreBLEU /
  chrF; chỉ thay model mặc định khi tốt hơn rõ opus-mt (và gần vinai trên Windows). Export qua `models.yml` (ONNX Android,
  CT2 Windows), cập nhật manifest.

### Phase 7 — Tiếng Nhật
- [ ] OCR tiếng Nhật (Windows OCR gói Japanese / RapidOCR japan; ML Kit Japanese), lọc furigana, hậu xử lý riêng (không khoảng trắng, tách câu theo 。！？), fixtures tiếng Nhật; dịch qua engine LLM từ xa của Phase 5 (Gemini / OpenAI / Claude / Custom server).

## 16. Ghi chú cho Claude Code

- **Test chạy ngầm, không mở cửa sổ nào trên màn hình của người dùng.** `pytest` mặc định dùng `QT_QPA_PLATFORM=offscreen` và bỏ nhóm `local` (màn hình, bàn phím thật). Chỉ chạy `-m local` hoặc app thật khi người dùng đồng ý. Script tự viết cũng đặt `QT_QPA_PLATFORM=offscreen`.
- Ảnh các trang Windows: `windows/scripts/ui_screenshots.py` (offscreen, dữ liệu bịa). Đo Live: `windows/scripts/bench_live_ui.py`.
- Repo công khai: không đưa chữ, ảnh chụp game thật, khóa hay đường dẫn trên máy vào commit.

- Làm tuần tự theo Phase; cuối mỗi Phase chạy test + benchmark và báo cáo số liệu.
- Giữ code đơn giản; tách interface `OcrEngine` / `Translator` để dễ thay engine.
- Mặc định không gọi API dịch online: chỉ engine từ xa người dùng tự bật (Phase 5), luôn có fallback về model trên máy. Không dùng GPU cho OCR/dịch trên máy.
- Khi không chắc về thư viện (`winocr`, token mBART với CT2, ONNX decoder trên Android), viết script/spike kiểm tra nhỏ trước khi tích hợp.
- Logic hậu xử lý: Python là bản chuẩn; mọi thay đổi phải cập nhật fixtures dùng chung trước.
