# Analyser ngữ cảnh game (Windows) — thiết kế

Ngày: 2026-11-25. Trạng thái: chờ người dùng duyệt.

## Mục đích và lý do

Người dùng muốn bản dịch đúng theo từng game: tên và thuật ngữ nhất quán, **xưng hô đúng** (ai nói với ai: chị–em,
anh–tôi…), kể cả khi chơi offline bằng model trên máy. Model offline (`opus-mt-en-vi`, sắp có bản fine-tune bằng dữ
liệu của người dùng) dịch từng câu độc lập và chỉ nhận hai thứ từ app: **bảng thuật ngữ** (giữ nguyên / dịch cố định)
và **câu dịch cố định** (`overrides`, áp dụng khi gặp lại đúng câu). Nó không đọc được ghi chú kiểu "Sonetto gọi Vertin
là chị". Engine LLM từ xa thì đọc được ghi chú game (`llm_notes`), nhưng hiện người dùng phải tự gõ.

**Analyser** đọc những gì app đã gặp trong một game, gửi cho LLM bằng key của người dùng, và đề xuất ba thứ — người
dùng duyệt rồi mới áp dụng:

1. **Thuật ngữ** → bảng thuật ngữ của game (Opus dùng được ngay, offline).
2. **Ghi chú game**: nhân vật, giới tính, vai trò, ai gọi ai thế nào → `llm_notes` (engine LLM dùng).
3. **Câu dịch lại theo ngữ cảnh** cho các câu đã gặp → bộ câu dịch cố định tự động; lần sau gặp lại đúng câu đó, kể cả
   offline, app dùng bản này.

Train lại model bằng dữ liệu game có ngữ cảnh: **tạm hoãn** (ngoài phạm vi).

Bối cảnh đo đạc: model đa phương thức chạy trên máy không hợp để dịch thời gian thực
(`docs/superpowers/reports/2026-11-25-multimodal-spike.md`) nhưng hiểu màn hình tốt → hợp vai analyser chạy nền qua mạng.

## Mục tiêu

- Nút **🔍 Phân tích game** trên Windows: mở một **trang trong cửa sổ chính** (cơ chế `MainWindow.push_page`, không mở
  cửa sổ mới).
- Trang hiện **ước tính trước khi gửi** (số câu, số ký tự, engine sẽ dùng); bấm "Phân tích" mới gửi.
- Kết quả là **đề xuất có ô tick** cho từng mục, sửa được; "Áp dụng" mới ghi.
- Ba loại đầu ra ở trên, đúng nơi lưu hiện có của app.
- Có thể chạy lại: lần sau chỉ gửi các câu mới; đề xuất trùng với cái đã có thì không hiện lại.

## Không làm (lần này)

- Android (làm sau, cùng định dạng dữ liệu).
- Tự **áp dụng** thuật ngữ / câu dịch lại không qua duyệt (tự **chạy** thì có, là tùy chọn — xem "Tự động phân tích").
- Train lại model bằng ngữ cảnh.
- Dịch ngay câu mới gặp lần đầu theo ngữ cảnh khi offline (không thể với Opus; câu mới vẫn là bản của model).

## Điều không được xảy ra (anti-goal)

- Ghi đè **câu bạn tự sửa** (overrides của người dùng) hoặc **thuật ngữ bạn tự nhập**.
- Câu dịch tự động bị coi như "câu người dùng đã sửa" (chúng hiện được gửi cho LLM làm ví dụ giọng văn — tự động thì
  không được lẫn vào đó).
- Gửi chữ / ảnh ra ngoài khi người dùng chưa bấm; vượt hạn mức ký tự mỗi ngày.
- Treo giao diện khi gọi mạng; một lỗi mạng làm mất kết quả đã nhận.

## Ràng buộc từ code hiện có

- Engine từ xa: `app/translate/remote.py` (`make_client(engine, key, model, url)` → `Client.complete(system, user,
  timeout_s)` chỉ gửi chữ). Key: `app/secrets.KeyStore`. Hạn mức: `app/usage.Usage` + `daily_limit` trong
  `settings.json` (`llm.daily_limit`).
- Câu đã gặp: `data_dir/translations.jsonl` (`PairLogger`), mỗi dòng **một câu** `{source, translation, model, game}`,
  theo thứ tự gặp — đúng đơn vị mà `overrides` dùng (`pipeline` tra `normalize(sentence)`). **Chưa có tên người nói.**
  Câu người dùng sửa: `corrections.jsonl`. 10 câu gần nhất có người nói: `app/translate/context_store.ContextStore`.
- Thuật ngữ của game do người dùng: `data_dir/glossary/games/<game>.json` (sửa bằng trang Thuật ngữ, định dạng
  `app/text/term_edit`), nạp lại vào worker qua `_send_set_game`.
- Hồ sơ game: `app/profiles.Profile` (`llm_notes`, `overrides`), lưu bằng `ProfileStore`.
- Pipeline: `overrides` → cache → thuật ngữ + model; `Pipeline.examples` lấy 5 override gần nhất làm ví dụ cho LLM.

## Các cách đã cân nhắc

| Cách | Đánh đổi | Chọn |
|---|---|---|
| **A. Nút trong app Windows, duyệt trước khi áp dụng** | Thêm một trang UI; đề xuất sai không lọt vào bảng thuật ngữ | **Người dùng chọn** |
| B. Tự chạy nền, tự áp dụng mỗi N câu | Không cần thao tác, nhưng tốn phí âm thầm và đề xuất sai đi thẳng vào bản dịch mọi lần sau | — |
| C. Script trên PC ghi thẳng vào file | Nhanh làm nhất, không giao diện, Android không dùng được | — |

## Thiết kế

### Dữ liệu đầu vào

- **Nhật ký thoại riêng cho analyser** *(quyết định của người viết)*: `translations.jsonl` **không** dùng được để đếm —
  nó chỉ ghi câu model vừa dịch (câu lấy từ cache / override không được ghi), nó là dữ liệu train (thêm dòng trùng sẽ
  làm lệch dữ liệu fine-tune), và tắt được bằng `logging.save_pairs`. Thay vào đó, pipeline ghi **mỗi lần gặp** một câu
  (kể cả từ cache / override) vào `data_dir/analysis/<game>.lines.jsonl`: `{"ts", "source", "speaker"}` (`speaker` = tên
  người nói pipeline đã tách, hoặc null). Chỉ lưu trên máy, chỉ chữ tiếng Anh; giữ tối đa 20.000 dòng gần nhất mỗi game
  (cắt bớt khi vượt). Không phụ thuộc `save_pairs`. Câu đã gặp trước bản cập nhật này: đọc thêm từ `translations.jsonl`
  của game (mỗi câu tính 1 lần gặp, không có người nói).
- Analyser bỏ trùng theo `normalize(source)`, giữ thứ tự lần gặp cuối, đếm số lần gặp. Cộng `corrections.jsonl` của game
  (ví dụ giọng văn).
- **Phần đã phân tích:** `data_dir/analysis/<game>.json` = `{"analysed_until": <ts của dòng cuối đã gửi>, "last_run": ts,
  "characters": [...], "notes": "..."}` để lần sau chỉ gửi câu mới (vẫn kèm tóm tắt nhân vật lần trước).
- **Ảnh chụp màn hình (tùy chọn, mặc định tắt):** ô tick "Gửi kèm ảnh màn hình gần nhất" — app giữ tối đa 3 ảnh khung
  thoại Live gần nhất của game (trong RAM, không ghi đĩa) để gửi cùng lần phân tích; cần mở rộng client gửi ảnh cho
  Gemini / OpenAI / Claude và Custom server chuẩn OpenAI (`image_url`; chỉ có tác dụng khi model phía sau là model đa
  phương thức, ví dụ Qwen3-VL trong LM Studio). Custom server kiểu cũ (`/translate`): không gửi ảnh. Đây là giai đoạn cuối của kế hoạch, có thể bỏ nếu tốn
  công.

### Gọi LLM (2 bước)

1. **Phân tích** (1 lần gọi, hoặc vài lần nếu dài): gửi danh sách câu (kèm người nói nếu có), thuật ngữ hiện có, ghi chú
   hiện có, tóm tắt nhân vật lần trước. LLM trả JSON:
   ```json
   {"characters": [{"name": "Sonetto", "gender": "nữ", "role": "...",
                    "address": [{"to": "Vertin", "self": "em", "other": "chị"}]}],
    "terms": [{"source": "Arcanist", "type": "map", "target": "Thuật sĩ", "reason": "..."},
              {"source": "Druvis III", "type": "keep"}],
    "notes": "đoạn ghi chú tiếng Việt ngắn về bối cảnh và giọng văn"}
   ```
   Kiểm tra JSON chặt (như `llm_prompt.parse_reply`); hỏng → báo lỗi, không áp dụng gì.
2. **Dịch lại** (theo lô 20 câu, dùng lại `llm_prompt.build_messages` với ghi chú mới + thuật ngữ mới + câu xung quanh
   làm ngữ cảnh + người nói): chỉ các câu **đã gặp ≥ 2 lần hoặc nằm trong 150 câu gần nhất**, chưa có override của
   người dùng, tối đa `MAX_RETRANSLATE = 150` câu mỗi lần.

- Engine: dropdown trong trang, mặc định engine của game nếu là engine từ xa, nếu không thì engine đầu tiên có key đã
  lưu (Custom server: có URL). Không engine nào dùng được → trang hướng dẫn mở Cài đặt → Dịch bằng.
- **Custom server làm được analyser** (người dùng yêu cầu 2026-11-25). Giao thức hiện tại (`POST <URL>/translate` →
  `{"translations": [...]}`) lọc mất mọi câu trả lời khác, nên:
  - URL có đoạn `/v1` → client nói **chuẩn OpenAI** `POST <URL>/chat/completions` (LM Studio, llama-server, Ollama,
    vLLM đều có) — dùng cho cả dịch lẫn analyser; key (nếu có) gửi dạng `Authorization: Bearer`; tên model lấy từ ô
    "Tên model" (trống → hỏi `GET <URL>/models`, lấy model đầu tiên).
  - URL cũ (notebook Kaggle) → dịch vẫn qua `/translate`; notebook `training/kaggle_serve.ipynb` thêm `POST /complete`
    (`{"system", "prompt", "max_tokens"}` → `{"text"}`) cho analyser, và nâng `max_model_len` lên 8192.
  - Timeout cho analyser dài hơn dịch (120 s mỗi lần gọi) vì model tự chạy thường chậm; trang hiện tiến độ.
- Client hiện ép kiểu trả lời dịch (Claude dùng `REPLY_SCHEMA`; `MAX_TOKENS = 4096`): thêm tham số tùy chọn
  `schema` + `max_tokens` cho `Client.complete` (mặc định giữ hành vi cũ); bước phân tích dùng schema của mục trên và
  giới hạn token lớn hơn (16k). Gemini / OpenAI dùng chế độ JSON tương ứng.
- **Ước tính** trước khi gửi = tổng ký tự prompt của cả hai bước; vượt phần còn lại của `daily_limit` → nút Phân tích
  bị khóa kèm giải thích. Sau mỗi lần gọi cộng vào `Usage`.
- Chạy trên luồng nền; trang hiện tiến độ ("Phân tích nhân vật…", "Dịch lại 40/150 câu…") và nút Dừng. Lỗi giữa chừng
  → giữ phần đã nhận, báo lỗi, vẫn cho duyệt phần đó.

### Trang duyệt kết quả

```
← Quay lại   🔍 Phân tích game — Reverse: 1999
Engine: [Gemini ▾]   312 câu mới · ~28.000 ký tự (còn 41.000 hôm nay)   [ ] Gửi kèm ảnh   [Phân tích]
─────────────────────────────────────────────────────────────
Nhân vật & xưng hô (ghi vào Ghi chú game cho LLM — sửa được)
  [ô văn bản đã điền sẵn: ghi chú cũ + phần mới]
Thuật ngữ mới (12)                       [Chọn tất cả]
  [x] Arcanist      → Thuật sĩ          (gặp 9 lần)
  [x] Druvis III    (giữ nguyên)
Câu dịch lại (87)                         [Chọn tất cả]
  [x] Is it because I haven't seen them for so long?
      Cũ: Có phải vì tôi đã không gặp họ lâu rồi không?
      Mới: Có phải vì lâu rồi em không gặp họ không?
                                   [Bỏ qua]   [Áp dụng đã chọn]
```

### Áp dụng

- **Thuật ngữ:** thêm vào `glossary/games/<game>.json`, **không bao giờ** thay mục người dùng đã có cùng `source`
  (mục trùng thì đề xuất không hiện); nạp lại worker như trang Thuật ngữ.
- **Ghi chú:** ghi nội dung ô văn bản vào `Profile.llm_notes`.
- **Câu dịch lại:** lưu trong file riêng `data_dir/analysis/<game>.overrides.json` (`{normalize(source): {"vi", "ts",
  "terms": [các source thuật ngữ có trong câu]}}`), **không** nằm trong hồ sơ game *(quyết định của người viết: hồ sơ
  có định dạng dùng chung với Android qua `shared/fixtures/profiles`; file riêng giữ Android không bị ảnh hưởng cho tới
  khi làm phần Android)*. Pipeline tra theo thứ tự: `overrides` (người dùng) → câu dịch tự động → cache → model.
  `Pipeline.examples` chỉ lấy `overrides` của người dùng. Người dùng sửa một câu (`edit_last`) → bản sửa vào
  `overrides` như cũ và thắng bản tự động.
- **Vòng đời câu dịch tự động** *(quyết định của người viết)*:
  - Lần chạy sau **bỏ qua** câu đã có bản tự động (đỡ tốn phí), trừ khi tick "Dịch lại cả câu đã có bản tự động".
    Kết quả mới được duyệt thì **thay** bản cũ của câu đó.
  - Dòng "Cũ" trong trang duyệt là thứ người dùng đang thấy khi chơi: bản tự động nếu có, nếu không thì bản của model
    (lấy từ cache; không có thì để trống).
  - Khi một thuật ngữ đổi hoặc bị xóa (áp dụng từ analyser hoặc sửa ở trang Thuật ngữ), mọi câu tự động có chứa
    thuật ngữ đó bị **xóa** (lần chạy sau sẽ đề xuất lại) — để không giữ mãi cách dịch cũ.
  - Không giới hạn số câu tự động: đó là bản dịch người dùng đã trả phí và đã duyệt (50.000 câu ≈ 5 MB).
- Gửi cho worker: `set_game` payload thêm `"auto_overrides": {source: vi}`; Live đang chạy không cần khởi động lại.
- Trang Thuật ngữ có thêm nút **"Xóa câu dịch tự động"** (xóa file của game) để lùi lại.

### Danh sách người nói (tự học, offline)

Người dùng chủ yếu dịch offline và gặp lỗi **tên người nói dính vào lời thoại**. Hiện tách tên chỉ dựa vào vị trí /
hình dạng dòng (`app/text/postprocess._is_name`: 1–3 chữ viết hoa, không dấu câu cuối, nằm ngay trên lời thoại); với
11 ảnh mẫu Reverse: 1999 nó tách đúng, nên lỗi người dùng gặp nằm ở bố cục khác (chưa có ảnh để xác định). App không
biết game có những nhân vật nào — danh sách người nói cho nó biết.

- `data_dir/analysis/<game>.speakers.json`: `{name: {"seen": n, "source": "layout" | "prefix" | "analyser"}}`.
- **Tự học khi chơi, không cần LLM, không cần duyệt** (người dùng yêu cầu tự động):
  - Mỗi lần tách được tên theo vị trí (luật hiện tại) → `seen += 1`, nguồn `layout`.
  - Một cụm 1–3 chữ viết hoa đứng **đầu ít nhất 3 câu khác nhau** và theo sau là câu thoại (vd. "Sonetto I will…",
    "Sonetto Yes.") → tên, nguồn `prefix`.
  - Chặn tách nhầm: chỉ dùng tên có `seen >= 3` (hoặc nguồn `analyser`); không nhận từ thông dụng
    (`shared/glossary/common_words_en.txt`, vd. Yes / Then / Okay).
- **Analyser** trả thêm `"speakers": ["Sonetto", "Vertin", …]` → ghi thẳng (nguồn `analyser`), không qua ô tick (chỉ
  ảnh hưởng tách tên, không đổi bản dịch).
- **Dùng khi tách:** ngoài luật vị trí, một dòng / đoạn **bằng đúng** một tên đã biết, hoặc **bắt đầu bằng** tên đã biết
  rồi tới câu thoại (có hoặc không có `:`), được tách thành `Paragraph("name", …)` + phần thoại. Áp dụng cho Live, dịch
  vùng và toàn màn hình. Tên giữ nguyên, chỉ phần thoại đi dịch.
- Xem / xóa danh sách trong trang Thuật ngữ (phòng học nhầm).
- Luật tách theo danh sách nằm trong `postprocess` với fixtures mới trong `shared/fixtures/postprocess` (Android dùng
  lại khi làm phần Android).
- Nếu lỗi "dính" thực ra là **ô dịch vẽ đè lên nhau** (lỗi overlay) thì phần này không sửa được — cần ảnh chụp để xử lý
  riêng.

### Tự động phân tích (tùy chọn)

- Mặc định: **bấm nút**. Cài đặt (theo game): "Tự phân tích khi có [300] câu mới" — tắt mặc định.
- Khi bật: đếm câu mới (chưa phân tích) trong nhật ký thoại; đủ N và engine dùng được và còn hạn mức → chạy nền, không
  làm gián đoạn game. *(Quyết định của người viết:)* kết quả **không tự áp dụng** thuật ngữ / câu dịch lại — lưu làm
  "chờ duyệt" (`data_dir/analysis/<game>.pending.json`), tray + cửa sổ chính hiện "🔍 Có kết quả phân tích mới — bấm để
  xem"; tên người nói và phần tóm tắt nhân vật (để lần sau dùng tiếp) thì ghi ngay. Lý do: thuật ngữ / câu dịch cố định
  sai sẽ làm hỏng mọi lần dịch sau.
- Lỗi / hết hạn mức khi chạy tự động: không thông báo dồn dập — ghi một dòng trạng thái trong trang Phân tích, thử lại
  khi có thêm N câu.

### Lối vào

- Cửa sổ chính, thẻ Công cụ: nút **🔍 Phân tích game** (cạnh Thuật ngữ).
- Tray: "Phân tích game…". Cài đặt: nút cạnh "Xem / sửa thuật ngữ…".
- Áp dụng cho hồ sơ mà cửa sổ chính đang hiện (`_window_profile`: game đang chạy Live, hoặc game ở trước).

### Quyền riêng tư

Trang ghi rõ: chữ (và ảnh nếu tick) của game sẽ gửi tới <nhà cung cấp>, tính phí theo tài khoản của bạn. Không gửi gì
khi chưa bấm. Không lưu ảnh xuống đĩa.

## Kiểm thử

- Hàm thuần (đọc log theo game, bỏ trùng, đếm, chọn câu dịch lại, ước tính ký tự, dựng prompt, kiểm tra JSON trả về,
  gộp thuật ngữ không đè, thứ tự tra override) có unit test với client giả.
- Trang UI: test bằng `qtbot` với client giả (không gọi mạng): ước tính, khóa nút khi vượt hạn mức, tick/bỏ tick, áp dụng
  ghi đúng ba nơi, không đè mục của người dùng.
- Nhật ký thoại ghi mỗi lần gặp (cả từ cache / override), có người nói, cắt ở 20.000 dòng; `translations.jsonl` không đổi.
- Vòng đời câu tự động: bỏ qua câu đã có, thay khi duyệt bản mới, xóa khi thuật ngữ liên quan đổi.
- Custom server: URL `/v1` dùng chuẩn OpenAI (server giả trong test), URL cũ dùng `/translate` + `/complete`.
- Danh sách người nói: học từ vị trí và từ tiền tố lặp lại (≥ 3 câu), bỏ từ thông dụng, tách "Tên câu thoại" /
  "Tên: câu thoại" / dòng chỉ có tên; fixtures dính tên trong `shared/fixtures/postprocess`.
- Tự động phân tích: đếm câu mới, chạy khi đủ N, kết quả vào "chờ duyệt", không tự áp dụng thuật ngữ / câu dịch.

## Để người làm tự quyết

- Câu lệnh (prompt) cụ thể, miễn trả đúng schema JSON trên và tiếng Việt.
- Cách chia lô khi log dài (giới hạn ký tự mỗi lần gọi phân tích).
- Bố cục chi tiết trang (theo phong cách tối của cửa sổ chính).
