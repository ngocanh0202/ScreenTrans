# Chọn OCR và bộ dịch theo chế độ — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chọn OCR và bộ dịch riêng cho Dịch một lần và Live theo từng game, thấy cái đang dùng thật, một danh mục model có trạng thái, trên Windows và Android.

**Architecture:** Luật dùng chung (hồ sơ, danh mục) viết bằng Python làm chuẩn, Kotlin pass cùng fixture trong `shared/fixtures`. Worker/engine nhận lựa chọn theo chế độ, phát sự kiện "đã dùng" và "dự phòng". UI hai nền tảng đọc danh mục.

**Tech Stack:** Python 3.11, PySide6, CTranslate2, RapidOCR; Kotlin, Android Views, ONNX Runtime, PaddleOCR, ML Kit; JUnit5, pytest.

**Spec:** [docs/superpowers/specs/2026-12-22-ocr-translator-choice-design.md](../specs/2026-12-22-ocr-translator-choice-design.md)

## Global Constraints

- Python là chuẩn; mọi luật mới có fixture trong `shared/fixtures/` và Kotlin pass cùng bộ.
- `*_model` rỗng = giá trị toàn cục hiện có (`llm.models` / `llm.live_models`, `settings.model`; Android `llmModels` / `llmLiveModels`, `prefs.modelId`).
- `auto` OCR: Windows = `windows`; Android = `prefs.ocrEngine` đã lưu, máy mới `paddle`.
- Ghi hồ sơ: `engine` = bộ dịch Dịch một lần nếu ∈ {local, gemini, openai, claude, kaggle}, ngược lại `local`; `ocr` = `one_shot_ocr`.
- Cảnh báo PP-OCRv6 cho Live (chỉ Windows), nguyên văn: "Chậm khoảng 5 giây mỗi lượt đọc trên CPU, Live sẽ trễ so với lời thoại."
- Trạng thái danh mục, nguyên văn: `Chưa tải · <x> MB|GB`, `Đang tải <n>%`, `Đã tải`, `Có bản mới`, `Tải lỗi`, `Chưa có khóa API`, `Chưa có địa chỉ server`, `Đã có khóa`, `Đang dùng cho Live`, `Đang dùng cho Dịch một lần`, `Đang dùng cho cả hai`; ghép bằng ` · `.
- Không thêm Hy-MT/Firefox cho Android. Không đổi model mặc định, beam, cách OCR đọc.
- Commit với `git -c user.name=ngocanh0202 -c user.email=buihuynhngocanh2020@gmail.com`.
- Máy dev chạy test Windows bằng Python 3.14 thiếu `mss`/`winocr`/`ctranslate2`: 9 test hỏng sẵn (đã đối chiếu), bỏ qua `test_remote.py`. Gradle dùng `JAVA_HOME=~/.jdks/jdk-17.0.21+9`. Module `:app` Android cần SDK, máy này không có: chỉ soát bằng mắt, ghi rõ khi báo cáo.

## Review Focus

- Hồ sơ cũ chỉ có `ocr`/`engine` (hoặc Windows có `one_shot_provider`): sau nâng cấp đọc ra đúng lựa chọn cũ cho cả hai chế độ — fixture `upgrade_*` ở Task 1.
- Chọn mục ngoại tuyến chưa tải cho Live khi Live đang chạy: Live tiếp tục bằng dự phòng, dòng Đang dùng ghi lý do, tải xong tự chuyển — test ở Task 4.
- Hai chế độ chọn hai model Marian khác nhau: bản dịch của chế độ này không lấy cache của model kia — test ở Task 3 (Windows) và Task 7 (Android).
- PP-OCRv6 không nạp được khi đang Live: Live tiếp tục bằng Windows OCR và báo một lần — test ở Task 3.
- Chưa chọn nguồn mà mở Quản lý model: không có "Đang dùng cho…", nút "Dùng cho…" mờ — test ở Task 6.

---

### Task 1: Hồ sơ game có lựa chọn theo chế độ (Python + Kotlin + fixture)

**Files:**
- Modify: `windows/app/profiles.py`, `android/app-core/src/main/kotlin/dev/screentrans/core/profile/Profile.kt`
- Modify: `shared/fixtures/profiles/README.md`, `shared/fixtures/profiles/full.json`, `shared/fixtures/profiles/minimal.json`
- Create: `shared/fixtures/profiles/upgrade_old_fields.json`, `shared/fixtures/profiles/upgrade_mixed_modes.json`
- Test: `windows/tests/test_profiles.py` (fixture runner đã có), `ProfileFixturesTest.kt` (đã chạy mọi file)

**Interfaces:**
- Produces (Python `Profile`): fields `one_shot_ocr: str`, `live_ocr: str`, `one_shot_provider: str | None`, `live_provider: str | None`, `one_shot_model: str`, `live_model: str`; methods `ocr_for(mode: str) -> str`, `provider(mode: str) -> str` (giữ), `model_for(mode: str) -> str`, `with_choice(mode: str, *, ocr: str | None = None, provider: str | None = None, model: str | None = None) -> Profile`.
- Produces (Kotlin `Profile`): `oneShotOcr`, `liveOcr`, `oneShotProvider`, `liveProvider`, `oneShotModel`, `liveModel`; `ocrFor(mode)`, `providerFor(mode)`, `modelFor(mode)`; `mode` là `"one_shot"` | `"live"`.
- Tập provider hợp lệ khi đọc: Windows `NAMES` trong `providers.py`; chung trong fixture: `local, gemini, openai, claude, kaggle, firefox, google, hy-mt` (Kotlin đọc được cả 8 để giữ nguyên khi ghi lại, nhưng `providerFor` trả `local` cho cái Android không có).

- [ ] **Step 1: Viết fixture** `upgrade_old_fields.json`: input `{"id":"g","ocr":"rapid","engine":"claude"}` → expected có `one_shot_ocr:"rapid"`, `live_ocr:"auto"`, `one_shot_provider:"claude"`, `live_provider:"claude"`, `one_shot_model:""`, `live_model:""`, `ocr:"rapid"`, `engine:"claude"`. `upgrade_mixed_modes.json`: input `{"id":"g","one_shot_provider":"hy-mt","live_provider":"gemini","live_ocr":"rapid","live_model":"gemini-2.5-flash"}` → expected `engine:"local"` (hy-mt ngoài tập cũ), `ocr:"auto"`, `one_shot_ocr:"auto"`. Cập nhật `full.json`, `minimal.json` expected với 6 trường mới; README thêm luật.
- [ ] **Step 2: Chạy** `python -m pytest windows/tests/test_profiles.py -q` và `./gradlew.bat -q :app-core:test --tests "*ProfileFixturesTest*"`. Expected: FAIL ở các file mới.
- [ ] **Step 3: Cài đặt** đọc/ghi theo bảng ở Global Constraints, Python rồi Kotlin. Cả hai `serialize`/`to_json` ghi đủ 6 trường mới + `ocr`/`engine` theo luật.
- [ ] **Step 4: Chạy lại hai lệnh.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: per-mode OCR, translator and model in game profiles`.

### Task 2: Danh mục bộ dịch (Python + Kotlin + fixture)

**Files:**
- Create: `windows/app/translate/catalog.py`, `android/app-core/src/main/kotlin/dev/screentrans/core/model/TranslatorCatalog.kt`
- Create: `shared/fixtures/translator_catalog/README.md`, `.../cases.json`
- Test: `windows/tests/test_translator_catalog.py`, `android/app-core/src/test/kotlin/dev/screentrans/core/model/TranslatorCatalogTest.kt`

**Interfaces:**
- Produces (Python):
  ```python
  @dataclass(frozen=True)
  class CatalogItem:
      provider: str            # "local" | "hy-mt" | "firefox" | "google" | "gemini" | ...
      model: str               # Marian id for "local", "" otherwise
      group: str               # "offline" | "online"
      label: str
      state: str               # "missing" | "downloading" | "installed" | "update" | "failed" | "no_key" | "no_url" | "ready"
      size_bytes: int = 0
      progress: int | None = None   # percent while downloading
      used_for: tuple[str, ...] = ()  # subset of ("one_shot", "live")
      @property
      def status(self) -> str  # the exact copy of Global Constraints, joined by " · "
  def build_catalog(*, models: list[dict], installed: dict[str, list[str]], providers: list[str],
                    keys: set[str], urls: set[str], downloading: dict[str, int], failed: set[str],
                    sizes: dict[str, int], choices: dict[str, tuple[str, str]] | None) -> list[CatalogItem]
  ```
  `models`: manifest rows (`id`, `label`, `version`, `size`); `choices`: `{"one_shot": (provider, model), "live": (...)}` hoặc `None` khi chưa chọn nguồn. Thứ tự: mọi mục `offline` (Marian theo manifest, rồi `hy-mt`, `firefox`), rồi `online` theo `providers`.
- Produces (Kotlin): `data class CatalogItem(...)` cùng trường (`usedFor: List<String>`, `status: String`), `object TranslatorCatalog { fun build(...): List<CatalogItem> }` cùng tham số.
- `size` hiển thị: `< 1 GB` → `"<n> MB"` (làm tròn), còn lại `"<x,yy> GB"` dấu phẩy thập phân.

- [ ] **Step 1: Viết `cases.json`** gồm ít nhất: Marian chưa tải 300 MB (`Chưa tải · 300 MB`); Hy-MT chưa tải 1.130.000.000 B (`Chưa tải · 1,13 GB`); đang tải 40% (`Đang tải 40%`); đã tải và dùng cho cả hai (`Đã tải · Đang dùng cho cả hai`); Gemini không khóa (`Chưa có khóa API`); Custom server không URL (`Chưa có địa chỉ server`); Claude có khóa, dùng cho Live (`Đã có khóa · Đang dùng cho Live`); `choices: null` (không mục nào có "Đang dùng").
- [ ] **Step 2: Viết test Python và Kotlin chạy `cases.json`**, so `[(provider, model, group, status)]`. Chạy: FAIL.
- [ ] **Step 3: Cài đặt `build_catalog` / `TranslatorCatalog.build`.**
- [ ] **Step 4: Chạy lại.** Expected: PASS hai bên.
- [ ] **Step 5: Commit** `feat: shared translator catalog with per-item status`.

### Task 3: Worker Windows theo chế độ + sự kiện dùng thật/dự phòng

**Files:**
- Modify: `windows/app/gui/worker.py`, `windows/app/factory.py`
- Test: `windows/tests/test_worker_modes.py` (mới)

**Interfaces:**
- Consumes: payload `set_game` mới: `{"ocr_modes": {"one_shot": str, "live": str}, "providers": {...}, "local_models": {"one_shot": str, "live": str}, ...}` (giữ các khóa cũ).
- Produces (signals mới trên `TranslationWorker`): `used = Signal(str, str, str)` — `(mode, ocr_label, translator_label)` sau mỗi job thành công của mode đó (`live` phát từ cả `ocr_done` của Live và `live_translate`); `fallback = Signal(str, str, str, str)` — `(mode, wanted_label, used_label, reason)`.
- Produces (factory): `local_translator(config, model_id: str, progress) -> LazyCt2` dùng lại `LazyCt2` với `model_id` tùy ý.
- Hành vi: Live OCR thread đọc bằng engine `live` (tạo trên chính thread đó; `windows` → `_own_ocr`, `rapid` → `engines.create("rapid")`); lỗi tạo/đọc → Windows OCR + `fallback` một lần cho mỗi (mode, engine). Translator local theo mode: `self._locals[model_id]`; cache namespace theo `model_id` (Pipeline đã namespaced theo `translator.model_id` — kiểm bằng test).

- [ ] **Step 1: Test** `test_live_reads_with_the_live_ocr` (fake engines: Live job dùng engine `live`, one-shot dùng `one_shot`), `test_live_ocr_load_failure_falls_back_once` (2 job → 1 `fallback`), `test_modes_use_their_own_local_model` (hai fake Marian khác `model_id`; cùng câu → hai bản dịch khác nhau, không dùng chéo cache), `test_used_reports_each_mode`.
- [ ] **Step 2: Chạy** `python -m pytest windows/tests/test_worker_modes.py -q` → FAIL.
- [ ] **Step 3: Cài đặt** trong `worker.py`; `_use_ocr` nhận `ocr_modes`; `_select_mode_translator` chọn local theo `local_models[mode]`.
- [ ] **Step 4: Chạy file mới + `test_worker*.py`, `test_live_controller.py`, `test_app.py` (trừ 3 test self-test hỏng sẵn).** Expected: PASS.
- [ ] **Step 5: Commit** `feat(windows): worker reads and translates per mode, reports what it used`.

### Task 4: TrayApp Windows — lựa chọn, giải quyết dự phòng, trạng thái Đang dùng

**Files:**
- Modify: `windows/app/main.py` (`_window_state`, `_home_translation_options`, `_select_home_translation`, `_available_provider`, `_send_set_game`, nối `used`/`fallback`)
- Test: `windows/tests/test_app_modes.py` (mới, dùng fake worker như `test_app.py`)

**Interfaces:**
- Consumes: Task 1 `Profile` API, Task 2 `build_catalog`, Task 3 signals.
- Produces cho UI (`MainWindowState` thêm): `catalog: tuple[CatalogItem, ...]`, `one_shot_ocr: str`, `live_ocr: str`, `in_use_ocr: dict[str, str]` và `in_use_translator: dict[str, str]` (mode → tên thật, kèm `" — <lý do>"` khi dự phòng; góp ý 22/12: dòng "Đang dùng" nằm dưới từng ô), `ocr_options` giữ nguyên.
- `_select_home_translation(mode, provider, model)`: lưu vào hồ sơ qua `with_choice`; không còn đổi `settings.model` / `llm.*` toàn cục. Mục `missing` → bắt đầu tải (`_prepare_provider` / `ModelsDialog` download path hiện có) và giữ lựa chọn; mục `no_key`/`no_url` → mở trang LLM của provider.
- `select_ocr(mode, engine)` mới thay cho `ocr_changed` một ô.

- [ ] **Step 1: Test** `test_live_choice_does_not_change_one_shot`, `test_choosing_a_missing_model_downloads_and_keeps_the_choice`, `test_in_use_shows_fallback_reason` (fallback từ worker → `in_use_ocr["live"]` có lý do), `test_cloud_without_key_opens_its_settings`, `test_old_profile_keeps_its_engines` (hồ sơ chỉ có `engine: claude` → cả hai chế độ là claude).
- [ ] **Step 2: Chạy → FAIL.**
- [ ] **Step 3: Cài đặt.** `_available_provider` không còn trả lặng lẽ: khi Hy-MT chưa sẵn sàng, ghi lý do "Hy-MT chưa tải xong" vào `in_use_translator`.
- [ ] **Step 4: Chạy file mới + `test_app.py`, `test_main_window.py`.** Expected: PASS (trừ 3 test hỏng sẵn).
- [ ] **Step 5: Commit** `feat(windows): per-mode choices saved per game, in-use line with fallbacks`.

### Task 5: Trang chính Windows

**Files:**
- Modify: `windows/app/gui/main_window.py`, `windows/app/gui/model_choices.py`
- Test: `windows/tests/test_main_window.py`

**Interfaces:**
- Consumes: `MainWindowState` của Task 4.
- Produces signals: `translation_changed(mode, provider, model)` (giữ), `ocr_changed(mode: str, engine: str)` (đổi chữ ký), widgets `one_shot_model`, `live_model`, `one_shot_ocr_combo`, `live_ocr_combo`, `live_ocr_warning: QLabel`, bốn nhãn "Đang dùng: …" dưới từng ô (`in_use_labels[(kind, mode)]`, kind = "ocr" | "translator"). Bỏ ô "Độ nhận diện" khỏi trang chính (đã có trong Cài đặt) — góp ý người dùng 22/12.
- Ô bộ dịch: tiêu đề nhóm (đã có `add_connection_heading`) + mọi mục danh mục; chữ trạng thái hiện trong dropdown dưới tên (delegate hai dòng trong `model_choices.py`) và dưới ô cho mục đang chọn.

- [ ] **Step 1: Test** `test_two_rows_per_mode`, `test_missing_items_are_listed_with_status`, `test_rapid_for_live_shows_the_slow_warning` (text đúng nguyên văn), `test_in_use_shows_under_each_choice`, `test_home_has_no_ocr_scale`.
- [ ] **Step 2: Chạy → FAIL.** **Step 3: Cài đặt** (bỏ combo "Chế độ"). **Step 4: PASS.**
- [ ] **Step 5: Kiểm bằng mắt:** chụp cửa sổ chính (offscreen render ra PNG trong scratchpad) và xem.
- [ ] **Step 6: Commit** `feat(windows): home shows per-mode OCR and translator, in-use line`.

### Task 6: Quản lý model Windows

**Files:**
- Modify: `windows/app/gui/models_dialog.py`, `windows/app/gui/settings_dialog.py` (bỏ nút Chuẩn bị Firefox), `windows/app/main.py` (`open_models`)
- Test: `windows/tests/test_models_dialog.py`

**Interfaces:**
- Consumes: `build_catalog` input do `main.py` truyền (`catalog_inputs: Callable[[], dict]`), `on_use(mode, provider, model)`, `on_download(provider, model)`, `on_configure(provider)`, `on_delete(model) -> list[str]` (tên game đang dùng → hỏi lại).
- Danh sách `QListWidget` hai dòng; nút: Tải về/Cập nhật, Xóa, Dùng cho Dịch một lần, Dùng cho Live, Cấu hình… (online), Thêm từ thư mục…; giữ khối token kho riêng tư.

- [ ] **Step 1: Test** `test_lists_offline_then_online_with_status`, `test_hy_mt_is_a_row_not_a_card`, `test_use_buttons_disabled_without_source`, `test_delete_used_by_another_game_asks`.
- [ ] **Step 2: FAIL. Step 3: Cài đặt. Step 4: PASS** (+ `test_settings_dialog.py`).
- [ ] **Step 5: Commit** `feat(windows): one model list with status, Hy-MT and Firefox inside`.

### Task 7: Engine Android theo chế độ

**Files:**
- Modify: `android/text-core/src/main/kotlin/screentrans/text/Pipeline.kt` (`fun setLocal(translator: SentenceTranslator, modelId: String)`), `android/app-core/src/main/kotlin/dev/screentrans/core/TranslationEngine.kt`, `android/app/src/main/kotlin/dev/screentrans/engine/AppEngine.kt`, `android/app/src/main/kotlin/dev/screentrans/Controller.kt`
- Test: `android/text-core/src/test/kotlin/screentrans/text/PipelineTest.kt`, `android/app-core/src/test/kotlin/dev/screentrans/core/TranslationEngineTest.kt`

**Interfaces:**
- `EngineControl.SetGame` thêm `modes: Map<String, ModeChoice>`; `data class ModeChoice(val ocr: String, val engine: String, val model: String, val llm: LlmSettings)`.
- `EngineBundle` thêm `ocrFor: (mode: String) -> ((I) -> List<Line>)` và `localFor: (modelId: String) -> Pair<SentenceTranslator, String>` (nạp lười, giữ tối đa 2, giải phóng cái không còn được chọn).
- `EngineEvent` thêm `Used(mode, ocr, translator)` và `Fallback(mode, wanted, used, reason)`.
- Job Live (`liveOcr`, `liveParagraphs`) dùng mode `live`, còn lại `one_shot`.

- [ ] **Step 1: Test** `setLocal switches the cache namespace` (PipelineTest), `live jobs use the live choice` / `one shot uses its own` / `used event per mode` / `fallback event once` (TranslationEngineTest, fake bundle).
- [ ] **Step 2: `./gradlew.bat -q :text-core:test :app-core:test` → FAIL. Step 3: Cài đặt. Step 4: PASS.**
- [ ] **Step 5: Soát `:app` bằng mắt** (AppEngine, Controller gửi `modes` từ `Profile`). **Commit** `feat(android): engine reads and translates per mode, reports what it used`.

### Task 8: UI Android

**Files:**
- Modify: `android/app/src/main/kotlin/dev/screentrans/MainActivity.kt`, `.../SettingsScreens.kt`, `.../ui/SettingsPanel.kt` (bỏ chọn OCR), `.../ui/ModelsPanel.kt`, `.../ui/DashboardUi.kt`
- Test: logic thuần trong `app-core` (`TranslatorCatalog` đã test); `:app` soát bằng mắt.

**Interfaces:**
- Consumes: `TranslatorCatalog.build`, `Profile.ocrFor/providerFor/modelFor`, `EngineEvent.Used/Fallback`.
- Trang chính: thẻ "Bộ dịch" hai nút (Dịch một lần / Live) mở `PopupMenu` có tiêu đề nhóm và chữ trạng thái; thẻ "Nhận diện chữ" hai nút tương tự với mục "Tự động"; dưới mỗi nút một dòng nhỏ "Đang dùng: …" (kèm lý do dự phòng), không có thẻ "Đang dùng" riêng.
- `ModelsPanel`: danh sách nhóm Ngoại tuyến (Marian) / Trực tuyến (Gemini, OpenAI, Claude, Custom server), dòng trạng thái nhỏ, nút như Windows (trừ Hy-MT/Firefox).

- [ ] **Step 1: Cài đặt** theo Interfaces. **Step 2:** `./gradlew.bat -q :app-core:test :text-core:test` PASS. **Step 3:** soát từng file `:app` đã sửa (import, smart cast, kiểu). **Step 4: Commit** `feat(android): per-mode OCR and translator on home, model list with status`.

### Task 9: Hoàn tất

- [ ] CHANGELOG mục "Chưa phát hành". Chạy toàn bộ suite Windows (so với 9 lỗi môi trường) và `:text-core:test :app-core:test :mt-core:test`.
- [ ] Commit `docs: changelog for per-mode OCR and translator choice`. Báo người dùng: `:app` Android chưa build được trên máy này.
