# Danh sách model riêng tư (Windows + Android) — thiết kế

Ngày: 2026-11-25. Trạng thái: người dùng đã duyệt hướng (cách 2, cả Windows và điện thoại); chờ duyệt tài liệu.

## Mục đích

Model train bằng chữ trong game / dữ liệu LLM (`MODE = "general" | "game"` trong `training/kaggle_finetune.ipynb`) chỉ
được để **riêng tư**. Hiện chúng không có đường vào app: Android chỉ tải model trong danh sách công khai
(`anhbui02/screentrans-models`), Windows phải export trên PC rồi "Thêm từ thư mục…". Mục tiêu: train xong trên Kaggle,
mở app (Windows hoặc điện thoại) là thấy model mới trong Quản lý model, tải về như model thường.

## Mục tiêu

- Kho riêng tư `anhbui02/screentrans-models-private` trên Hugging Face, `manifest.json` cùng định dạng kho công khai
  (`shared/schemas/model-manifest.schema.json`).
- Notebook tự export (ct2 + onnx, tên riêng `--name <NAME>`) và đưa model lên kho riêng tư.
- Hai app có ô **token Hugging Face** (mã hóa trên máy); có token thì Quản lý model hiện cả model riêng tư (🔒), tải,
  kiểm SHA-256, "Có bản mới" như model thường.

## Không làm

- Đưa model riêng tư vào kho / danh sách công khai (cấm, như hiện nay).
- Tự đổi model theo game (người dùng tự chọn).
- Nhập model từ file trên điện thoại (cách 1, không chọn).

## Điều không được xảy ra

- **Token bị gửi tới máy chủ khác `huggingface.co`** (link "resolve" của Hugging Face chuyển hướng sang CDN; thư viện
  mạng tự đi theo chuyển hướng sẽ mang theo header `Authorization`).
- Token nằm dạng rõ trong `settings.json` / SharedPreferences thường, log, thông báo lỗi.
- Lỗi đọc danh sách riêng tư (token sai, mất mạng) làm mất danh sách công khai hoặc model đã tải.
- Notebook đưa lên kho riêng tư một model kém hơn model bắt đầu.

## Ràng buộc từ code hiện có

- Windows: `app/models.py` (`fetch_manifest`, `ensure_model`, `_fetch_manifest`, `_download` dùng
  `urllib.request.urlopen`), `app/model_catalog.catalog(manifest, installed, bundled, active)`, `app/gui/models_dialog.py`;
  key mã hóa: `app/secrets.KeyStore` (DPAPI) — dùng tên `"hf"`.
- Android: `app-core/.../model/ModelStore.kt` (`manifest(url)`, `download(m)`, `httpOpen` có
  `instanceFollowRedirects = true`), `ModelRows.rows(...)`, màn hình 🧠 Model trong `SettingsScreens.kt`
  (`renderModels`); key mã hóa: `engine/KeyVault.kt` (AndroidKeyStore) — dùng tên `"hf"`.
- Công cụ đăng: `models/manifest.py` (`build_manifest`, `merge_manifest`, `upload` → `create_repo` công khai,
  `--merge-from` đọc URL không token); export: `models/export.py --name` (đã có).
- Notebook: cell "publish to the apps" chỉ chạy khi `MODE == "open"`; với `EXTRA_TSV` model chỉ được sao lưu thô vào
  `<HF_USER>/<NAME>-private`.

## Thiết kế

### 1. Công cụ đăng (`models/manifest.py`)

- `--private`: `create_repo(repo, private=True, exist_ok=True)`; từ chối upload vào repo công khai đã có khi có
  `--private` và ngược lại (kiểm `HfApi.repo_info(repo).private`) — không bao giờ đưa model riêng tư vào kho công khai.
- `--merge-from` đọc được URL của kho riêng tư: gửi `Authorization: Bearer $HF_TOKEN` **chỉ** khi host là
  `huggingface.co`, và đi theo chuyển hướng không mang token (dùng chung hàm tải an toàn của Windows app, mục 3).
- URL file trong manifest riêng tư = URL "resolve" của kho riêng tư (như kho công khai).

### 2. Notebook (`training/make_finetune_notebook.py`)

- Cài đặt mới `PRIVATE_MODELS_REPO = "anhbui02/screentrans-models-private"` (`""` = tắt).
- Cell mới sau "publish the trained model": khi `MODE in ("general", "game")` (hoặc `open` + `EXTRA_TSV`),
  `PRIVATE_MODELS_REPO` có giá trị, có `HF_TOKEN`, và model **tốt hơn model bắt đầu** (`eval_game_chrf` nếu có tập
  "game", nếu không `eval_general_chrf`):
  - `models.export ct2 screentrans-en-vi --hf-id OUT --name NAME`; onnx tương tự (lỗi onnx → chỉ đăng bản Windows,
    như cell công khai);
  - `models.manifest --version <UTC yyyymmdd-HHMM> --stage … --only NAME --merge-from <manifest riêng tư>
    --upload PRIVATE_MODELS_REPO --private --yes`.
  - In: "Mở app → Quản lý model (🔒) để tải NAME".
- Nhãn hiển thị trong app: `label` = `"<GAME> <GAME_VERSION> (riêng tư)"` hoặc `"Model chung các game (riêng tư)"`
  (thêm tham số `--label id=…` cho `models.manifest`).
- *(Quyết định của người viết)* `MODE = "open"` + `EXTRA_TSV` đổi tên thành **`screentrans-en-vi-mine`**
  (`extra_data.model_name`): trùng id `screentrans-en-vi` với model công khai thì model riêng tư sẽ không bao giờ hiện
  (bản công khai thắng) và còn ghi đè thư mục `models/<id>/` của model công khai đã cài.
- *(Quyết định của người viết)* **Lần đăng đầu vào kho riêng tư trống:** trước khi đăng, notebook hỏi
  `HfApi.file_exists(repo, "manifest.json")` (có token). Không có repo / không có file → đăng **không** `--merge-from`
  (danh sách mới chỉ có model này). Có file → luôn `--merge-from`, và nếu đọc không được (token / mạng) thì dừng như
  hiện nay — không bao giờ thay cả danh sách bằng một model vì một lỗi đọc.
- *(Quyết định của người viết)* `license` của model riêng tư = **`"private"`** (schema chỉ cần chuỗi không rỗng; hai app
  không đọc trường này). `build_manifest` nhận `--license id=…`, không tra `LICENSES` cho tên lạ.

### 3. Tải an toàn có token (hai app)

- Hàm tải duy nhất mỗi nền tảng: gửi `Authorization: Bearer <token>` **chỉ khi host đúng là `huggingface.co`**; tự
  xử lý chuyển hướng (tắt tự đi theo), tối đa 5 lần, request sau chuyển hướng **không** mang token; chỉ chấp nhận
  `https`.
- Windows: trong `app/models.py` (`_open(url, token)` dùng `urllib` với `HTTPRedirectHandler` bị tắt).
  Android: `ModelStore.httpOpen(url, token)` với `instanceFollowRedirects = false`.
- Model công khai vẫn tải không token (không đổi hành vi).

### 4. Danh sách trong app

- Token: Windows `KeyStore(data_dir).get/set("hf")`; Android `KeyVault` tên `"hf"`. Không bao giờ hiển thị lại
  (như key LLM: ô trống, chữ "đã lưu — nhập để thay", nút xóa).
- Địa chỉ kho riêng tư: mặc định `anhbui02/screentrans-models-private`, sửa được (ô văn bản) — lưu trong
  `settings.json` (Windows) / DataStore (Android), không phải bí mật.
- Đọc danh sách: công khai (như cũ) + riêng tư (khi có token). Gộp theo `id`; model riêng tư mang cờ `private` → hiện
  "🔒 <label>". Trùng `id` với model công khai: bản công khai thắng (model riêng tư có tên riêng nên không nên trùng).
- Lỗi danh sách riêng tư → dòng ghi chú ("Không đọc được danh sách riêng tư: token sai / hết hạn / mất mạng"), danh
  sách công khai và model trên máy vẫn hiện.
- Tải / cập nhật / xóa / dùng: như model thường; file tải từ kho riêng tư đi qua hàm tải có token.
- *(Quyết định của người viết)* **Cập nhật model riêng tư chỉ trong màn hình Quản lý model** ("Có bản mới" + nút tải),
  không tự tải lúc khởi động như model công khai trên Windows (`factory.resolve_model_dir` → `ensure_model`). Lý do:
  phiên bản game mới là model **tên mới** (`screentrans-<game>-<phiên bản>`), nên "cập nhật cùng tên" hiếm (chỉ
  `screentrans-games` khi train lại); khởi động không phụ thuộc token / mạng. Model riêng tư đang dùng mà có bản mới →
  Quản lý model hiện "Có bản mới" như model thường.

### 5. Hướng dẫn token (hiện trong ô nhập)

"Tạo token *fine-grained*, quyền **chỉ đọc**, chỉ cho kho `…-private` tại huggingface.co/settings/tokens." Notebook dùng
token **ghi** riêng (`HF_TOKEN` trong Kaggle Secrets) — không dán token ghi vào app.

## Kiểm thử

- `models.manifest --private`: tạo repo riêng tư; từ chối repo công khai; `--merge-from` có token chỉ tới
  huggingface.co (HfApi giả, opener giả).
- Tải có token (cả hai nền tảng, server/opener giả): token gửi tới huggingface.co, **không** gửi sau chuyển hướng
  sang host khác; từ chối http; tối đa 5 chuyển hướng.
- Danh sách gộp: công khai + riêng tư (🔒), trùng id, lỗi danh sách riêng tư vẫn giữ công khai; token không xuất hiện
  trong thông báo lỗi.
- Notebook: test giữ các thiết lập (đăng riêng tư chỉ khi tốt hơn, `--private`, `--name NAME`); chạy thử cell như trước
  với HfApi giả.

## Để người làm tự quyết

- Bố cục ô token / địa chỉ kho trong từng màn hình (theo kiểu của màn hình Model hiện có).
- Cách cache danh sách riêng tư giữa các lần mở.
