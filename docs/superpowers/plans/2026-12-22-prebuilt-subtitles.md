# Phụ đề dịch sẵn + bỏ Phân tích game — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** OCR nhận ra đoạn đang hiện trong file phụ đề dịch sẵn và vẽ đoạn tiếng Việt tương ứng, cuộn theo khung game.
File chia sẻ qua Hugging Face. Bỏ tính năng Phân tích game.

**Architecture:**
- Hàm thuần đọc file + so khớp, chung luật qua fixture: Python là bản gốc, Kotlin port.
- Live và Dịch một lần gọi bộ so khớp trước khi gửi đi dịch.
- Module hub (index, tải về, tải lên) đi qua một transport HTTP tiêm vào, để test bằng transport giả.

**Spec:** `docs/superpowers/specs/2026-12-22-prebuilt-subtitles-design.md`

## Global Constraints

- Commit bằng `git -c user.name=ngocanh0202 -c user.email=buihuynhngocanh2020@gmail.com commit`, cuối message có
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Kotlin: `JAVA_HOME="C:/Users/BUI HUYNH NGOC ANH/.jdks/jdk-17.0.21+9"`. `:app` không build được trên máy này (không có
  Android SDK), chỉ soát bằng mắt.
- Chữ giao diện tiếng Việt, đúng như spec: "Phụ đề dịch sẵn", "Phụ đề…", "Nhập từ file…", "Bỏ phụ đề", "Tải về",
  "Tải lên Hugging Face", "Chưa có (dùng bộ dịch)".
- Định dạng: `format == "screentrans-subtitles"`, `version == 1`.
- Repo mặc định: `anhbui02/screentrans-subtitles`. Tên khóa trong KeyStore: `hf_write`.

## Review Focus

- File lớn (hàng nghìn entry): dựng chỉ mục một lần khi nạp game, không dựng lại mỗi khung hình.
- Chữ OCR lẫn rác (số trang, nút "Next", ký tự lạ): vẫn khớp nhờ ngưỡng phiếu; quá ít từ thì không khớp và dịch máy như
  thường.
- Một vùng đang khớp phụ đề rồi chuyển sang chữ khác: khối phụ đề phải biến mất và dịch máy chạy lại.
- Tải lên khi mạng lỗi hoặc token sai: báo lỗi, không ghi `index.json` dở dang (một commit duy nhất).
- File hỏng hoặc sai `sha256` khi tải về: không ghi đè phụ đề đang dùng.

---

### Task 1: Bỏ Phân tích game (Windows)
- Xóa `windows/app/analysis/`, `windows/app/gui/analysis_page.py` và `windows/tests/test_analys*.py`.
- Sửa `main.py`, `main_window.py`, `settings_dialog.py`, `worker.py`, `pipeline.py`, `icons.py`, `config.py` (khóa tự
  phân tích nếu có) và các test đang gọi tới.
- Test: toàn bộ suite Windows xanh (trừ lỗi môi trường); `grep -r "analysis" windows/app` không còn gì ngoài chữ
  thường.
- Commit `refactor(windows): remove the game-context analyser`.

### Task 2: Định dạng + so khớp (Python, fixture chung)
- Tạo `shared/fixtures/subtitles/{README.md,file_cases.json,match_cases.json}`.
- Tạo `windows/app/subtitles/__init__.py`, `format.py`, `match.py`:
  - `SubtitleFile(title, exe, version, entries: list[Entry])`, `Entry(en, vi)`;
  - `parse(text: str) -> SubtitleFile` (lỗi `SubtitleError` với lời nhắn tiếng Việt);
  - `dumps(file) -> str`;
  - `Index(file)` với `.match(visible: str) -> Match | None`;
  - `Match(entry: int, start: int, end: int, text: str)`.
- Test: `windows/tests/test_subtitles.py` chạy các fixture.

### Task 3: Port Kotlin
- Tạo `android/app-core/src/main/kotlin/dev/screentrans/core/subtitles/Subtitles.kt`:
  - `SubtitleFile.parse(text)`, `SubtitleIndex(file).match(visible)`;
  - `SubtitleMatch(entry, start, end, text)`.
- Test: `SubtitlesTest.kt` đọc cùng fixture.

### Task 4: Windows dùng phụ đề trong Live và Dịch một lần
- `LiveController.subtitles: Index | None`: trong `on_ocr_done`, vùng khớp thì xóa khối dịch máy và vẽ khối `"subs"`.
- Worker:
  - payload `set_game` có `subtitles` (đường dẫn hoặc `None`); worker nạp `Index`;
  - job `region` / `fullscreen`: khớp thì trả về segment dịch sẵn.
- TrayApp:
  - `_subtitles_path(game)`;
  - nạp `Index` cho game, đưa vào controller khi bắt đầu Live và vào payload.
- Test: `test_live_controller.py` (khớp → một khối, không request dịch; hết khớp → khối biến mất), `test_worker.py`
  (Dịch một lần khớp → không gọi bộ dịch).

### Task 5: Hub Hugging Face (Python)
- Tạo `windows/app/subtitles/hub.py`:
  - `index_url(repo)`, `fetch_index(repo, get) -> list[Listing]`;
  - `download(listing, repo, get) -> SubtitleFile` (kiểm sha256);
  - `upload(file, repo, token, title, version, http) -> Listing`.
- Gọi API: preupload, LFS batch khi cần, rồi một commit NDJSON gồm file `.json.gz` và `index.json`; tạo repo khi gặp 404.
- Test: `test_subtitles_hub.py` dùng transport giả (ghi lại các request, kiểm commit có đủ hai file, sha sai thì lỗi).

### Task 6: Giao diện Windows
- Thẻ "Phụ đề dịch sẵn" trên trang chính, nút "Phụ đề…" mở trang `SubtitlesPage` (`push_page`):
  - phần "Game này": nhập file, bỏ phụ đề;
  - phần danh sách Hugging Face: tải về;
  - phần tải lên: repo, token, tên game, version, nút "Tải lên Hugging Face".
- Mạng chạy trong luồng nền.
- Test: `test_subtitles_page.py`, cộng test TrayApp nhập / bỏ / tải về gắn vào game đang chọn.

### Task 7: Android dùng phụ đề
- `LiveSession.subtitles`; `TranslationEngine` có `EngineControl.SetGame.subtitles: SubtitleIndex?` cho Dịch một lần.
- Hub tải về (`SubtitleHub.fetchIndex`, `download`) trong app-core, có `open` tiêm vào.
- Test trong app-core.

### Task 8: Giao diện Android
- Thẻ trang chính, `SubtitlesPanel` (nhập bằng SAF, bỏ, danh sách tải về).
- Controller nạp file của game, gửi vào SetGame và LiveSession. Soát `:app` bằng mắt.

### Task 9: Hoàn tất
- CHANGELOG, README (định dạng file + cách chia sẻ).
- Chạy suite Windows và Kotlin, rồi review toàn nhánh.
