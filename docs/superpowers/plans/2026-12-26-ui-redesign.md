# Thiết kế lại giao diện Windows và Android — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dựng lại toàn bộ giao diện hai app theo kiểu A (ảnh nguồn chụp ở giữa, câu vừa dịch bên dưới), thêm Lịch sử lưu trên máy.

**Architecture:** Luật dùng chung (token thiết kế, Lịch sử) nằm trong `shared/`, Python làm chuẩn, Kotlin pass cùng fixture. Windows: `MainWindow` thành khung có menu trái, mỗi trang một file, `TrayApp` vẫn là nơi điều khiển. Android: `MainActivity` thành khung có thanh dưới, mỗi trang một View; `SettingsScreens` vẫn phục vụ cả Activity lẫn bảng nổi.

**Tech Stack:** Python 3.11, PySide6 Widgets, pytest-qt; Kotlin, Android Views, Gson, JUnit5.

**Spec:** [docs/superpowers/specs/2026-12-26-ui-redesign-design.md](../specs/2026-12-26-ui-redesign-design.md), kèm hình mẫu trong thư mục cùng tên. Đọc cả hai trước khi làm.

## Global Constraints

- Không thêm thư viện giao diện. Android minSdk 29. Mỗi game một bộ dịch cho cả hai chế độ. Ngoài việc đó, không đổi cách chụp, OCR, dịch, Live, hay hình thức lớp phủ trong game.
- Phím tắt, khay, nút tròn **T**, việc ẩn cửa sổ khi sang app khác, `exclude_from_capture`: giữ như cũ.
- Hồ sơ, thuật ngữ, bản sửa, khóa, cấu hình cũ dùng tiếp được, không chuyển đổi. Riêng bộ dịch: hai lựa chọn cũ được hợp nhất khi đọc (Task 7b).
- Chữ giao diện là tiếng Việt. Icon và chữ nằm cùng nhau giữa nút. **Mỗi ô nhập / ô chọn một hàng riêng, nhãn ở trên** (thắng hình mẫu).
- Tối đa một nút nền cam mỗi màn hình. Cam chỉ cho hành động chính, mục đang chọn, biểu tượng.
- Phân chia bằng khoảng cách và đường kẻ, không bọc mỗi nhóm trong một thẻ.
- Windows: mọi điều khiển tới được bằng Tab, có `accessibleName`. Android: vùng chạm ≥ 48dp, có `contentDescription` khi chỉ có icon. Tương phản chữ ≥ 4,5:1.
- Lịch sử: 1.000 câu mỗi game, bật sẵn, chỉ trên máy. `translations.jsonl` giữ nguyên cách hoạt động và mặc định.
- Làm trên nhánh `ui-redesign`. Commit bằng danh tính repo (`ngocanh0202`), không push khi chưa được yêu cầu.

**Chạy test Windows** (cả bộ mất hơn 7 phút nếu chạy một mạch). Đặt `QT_QPA_PLATFORM=offscreen`, chạy các nhóm **song song**, mỗi nhóm thêm `-q -m "not local" -p no:cacheprovider`:

1. `python -m pytest windows/tests/test_app.py`
2. `python -m pytest windows/tests/test_live_controller.py windows/tests/test_worker.py windows/tests/test_worker_modes.py windows/tests/test_app_modes.py`
3. `python -m pytest windows/tests --ignore=windows/tests/test_remote.py` và `--ignore` cho năm file ở nhóm 1, 2

Mốc ngày 2026-12-26 (Python 3.14, thiếu `ctranslate2`): 831 đạt, 5 hỏng sẵn (`test_self_test`, `test_self_test_writes_report_file`, `test_self_test_does_not_create_main_window`, `test_self_test_validates_and_reports_icons`, `test_python_version`). Không được có thêm test hỏng.

**Chạy test Android** (trong `android/`): `JAVA_HOME=~/.jdks/jdk-17.0.21+9 ./gradlew :text-core:test :app-core:test`. Module `:app` cần Android SDK, **máy này chưa có** (xem Task 14).

## Review Focus

- App bị tắt giữa lúc ghi, dòng cuối file Lịch sử bị cụt: các câu khác vẫn đọc được, câu mới ghi tiếp được (Task 3, 4).
- Live đọc đi đọc lại cùng một câu cả buổi: vẫn một dòng, file không phình mãi (Task 3, 4, 5).
- Xóa Lịch sử khi Live đang ghi: câu cũ không hiện lại sau khi mở app (Task 3, 4).
- Đang sửa một câu thì game phía trước đổi: bản sửa lưu vào game của câu đó (Task 11, 16).
- Tên cửa sổ, tên model hoặc câu rất dài ở 900×600 và chữ hệ thống lớn: không tràn ngang, nút chính vẫn bấm được (Task 8, 15).

## Bản đồ file

| File | Trách nhiệm |
|---|---|
| `shared/design/tokens.json` | Màu, cỡ chữ, khoảng cách, bo góc, tên và thứ tự mục |
| `shared/fixtures/history/*.json` | Luật Lịch sử |
| `windows/app/history.py` | Lưu, đọc, sửa, xóa Lịch sử |
| `windows/app/gui/widgets.py` | Thành phần dùng lại |
| `windows/app/gui/main_window.py` | Khung cửa sổ, menu trái, chuyển trang (bỏ phần nội dung trang chính) |
| `windows/app/gui/home_page.py`, `capture_preview.py`, `history_page.py`, `settings_page.py` | Mỗi trang / thành phần lớn một file |
| `android/app-core/.../core/ui/Tokens.kt`, `core/history/HistoryStore.kt` | Bản Kotlin của token và Lịch sử |
| `android/app/.../ui/Components.kt`, `HomeView.kt`, `HistoryView.kt`, `PreviewView.kt`, `SettingsPages.kt` | Khung và trang Android |
| `docs/superpowers/reports/2026-12-26-ui-parity.md` | Đối chiếu nút và tùy chọn cũ với chỗ mới |

---

## Phần 1: Nền chung

### Task 1: Token thiết kế dùng chung

**Files:** Create `shared/design/tokens.json`, `windows/tests/test_design_tokens.py`, `android/app-core/src/main/kotlin/dev/screentrans/core/ui/Tokens.kt`, `android/app-core/src/test/kotlin/dev/screentrans/core/ui/TokensTest.kt`. Modify `windows/app/gui/theme.py`, `android/app/src/main/kotlin/dev/screentrans/ui/ScreenTheme.kt`, `shared/README.md`.

**Interfaces — Produces:**
- Python `theme.COLORS`, `theme.TYPE`, `theme.SPACE`, `theme.RADIUS: dict`, `theme.NAV: list[tuple[str, str]]`, `theme.SETTINGS_GROUPS: list[tuple[str, str]]` (id, nhãn).
- Kotlin `object Tokens` cùng tên: `COLORS: Map<String, Long>`, `TYPE`, `SPACE`, `RADIUS: Map<String, Int>`, `NAV`, `SETTINGS_GROUPS: List<Pair<String, String>>`. `ScreenTheme` lấy màu từ đây.

Giá trị:
- `colors`: đúng các giá trị `COLORS` hiện có, thêm `success_text` `#7CC47F` (màu `success` cũ không đủ tương phản cho chữ).
- `type`: `title` 20, `section` 14, `body` 13, `caption` 12. `space`: `xs` 4, `s` 8, `m` 12, `l` 16, `xl` 24. `radius`: `control` 8, `panel` 10.
- `nav`, mỗi mục có `id`, `label`, `platforms`: `home` Trang chính, `history` Lịch sử, `terms` Thuật ngữ, `subtitles` Phụ đề (windows), `models` Model (windows), `settings` Cài đặt.
- `settings_groups`, cùng dạng: `translator` Bộ dịch, `display` Hiển thị, `ocr` Nhận diện chữ, `keys` Khóa API, `models` Model (android), `subtitles` Phụ đề (android), `hotkeys` Phím tắt (windows), `data` Dữ liệu, `update` Cập nhật.

- [ ] **Step 1:** Viết `tokens.json`, rồi test ở mỗi nền tảng: mọi giá trị trong code bằng file; `NAV` và `SETTINGS_GROUPS` bằng các mục của nền tảng đó, đúng thứ tự. Thêm test tương phản:

```python
@pytest.mark.parametrize("fg,bg", [("text_primary", "bg_page"), ("text_secondary", "bg_page"),
    ("text_secondary", "bg_surface_elevated"), ("success_text", "bg_page"), ("text_on_primary", "primary")])
def test_text_contrast(fg, bg):
    assert contrast(COLORS[fg], COLORS[bg]) >= 4.5   # công thức WCAG 2, viết ngay trong test
```

- [ ] **Step 2:** Chạy, thấy hỏng vì thiếu `TYPE` / `Tokens`.
- [ ] **Step 3:** Viết hai phía; chạy lại, đạt. File shared chỉ được test đọc, không đóng gói vào app.
- [ ] **Step 4:** Commit `feat: shared design tokens (Windows, Android)`.

### Task 2: Segment mang theo từng câu, sửa bản dịch theo câu

Sửa lỗi có sẵn: bản sửa của đoạn nhiều câu được lưu theo cả đoạn nên không bao giờ khớp lại.

**Files:** Modify `windows/app/pipeline.py`, `windows/app/subtitles/screen.py`, `windows/app/gui/correct_dialog.py`, `windows/app/main.py` (`replace_translation`, `_apply_corrections`); `android/text-core/.../Pipeline.kt`, `android/app-core/.../subtitles/SubtitleScreen.kt`, `android/app/.../ui/CorrectView.kt`, `Controller.kt` (`saveCorrections`). Test: `test_pipeline.py`, `test_app.py`, `PipelineTest.kt`.

**Interfaces — Produces** (thêm vào cuối `Segment`, có mặc định, hai nền tảng cùng nghĩa):
- `sentences: tuple[tuple[str, str], ...] = ()` / `List<Pair<String, String>> = emptyList()`: (câu gốc, bản dịch) theo thứ tự đọc.
- `passage: tuple[str, str] | None = None` / `Pair<String, String>?`: (en, vi) **nguyên đoạn** của phụ đề dịch sẵn.
- `sentence_segments(segments) -> list[Segment]` trong `pipeline.py`, `sentenceSegments` trong `Pipeline.kt`: tách mỗi segment chữ thành một segment mỗi câu, giữ `box`; segment có `passage` và tên người nói bị bỏ; segment không có `sentences` (Live) giữ nguyên.

- [ ] **Step 1:** Viết test, cả hai nền tảng:

```python
def test_correcting_one_sentence_of_a_paragraph_is_used_next_time():
    # một Paragraph có sentences ["Hello there.", "Go north."]
    first = pipeline.translate_paragraphs([para])
    second = sentence_segments(first)[1]
    assert second.source == "Go north."
    pipeline.correct(second.source, second.translation, "Đi về phía bắc.")
    assert pipeline.translate_paragraphs([para])[0].translation.endswith("Đi về phía bắc.")
```

  Thêm: `sentence_segments` bỏ tên và phụ đề; bản dịch còn `…` không nằm trong `sentences`; `replace_translation` ghép lại đúng bản dịch cả đoạn khi một câu đổi.
- [ ] **Step 2:** Chạy, thấy hỏng. Cài đặt; hộp sửa của hai nền tảng nhận `sentence_segments(...)`. Trên Android cả hai lối vào (`editLast` và nút sửa ở thẻ kết quả) đi qua `openCorrect`, nên tách câu ở đó.
- [ ] **Step 3:** Chạy nhóm test liên quan, đạt. Commit `fix: corrections of one-shot paragraphs apply per sentence (Windows, Android)`.

### Task 3: Lịch sử, bản Python và fixture chung

**Files:** Create `windows/app/history.py`, `windows/tests/test_history.py`, `shared/fixtures/history/README.md`, `shared/fixtures/history/rules.json`.

**Interfaces — Produces:**

```python
@dataclass(frozen=True)
class Entry:
    ts: float; game: str; source: str; translation: str
    engine: str = ""; mode: str = "one_shot"; edited: bool = False; kind: str = "text"  # "text" | "subtitle"

class HistoryStore:
    LIMIT = 1000
    def __init__(self, directory: Path, enabled: bool = True, clock=time.time): ...
    def add(self, game: str, source: str, translation: str, engine: str, mode: str, kind: str = "text") -> None
    def edit(self, game: str, source: str, translation: str) -> bool
    def entries(self, game: str, query: str = "") -> list[Entry]   # mới nhất trước
    def games(self) -> list[str]                                   # game có câu mới nhất trước
    def clear(self, game: str | None = None) -> None
    def set_enabled(self, on: bool) -> None
    def flush(self) -> None                                        # chờ ghi xong
    def close(self) -> None
```

Luật (ghi vào README của fixture):
- File `history/<tên>.jsonl`, `<tên>` theo cùng quy tắc làm sạch của `ProfileStore._path`; mỗi dòng là một `Entry` dạng JSON, có `game` để lấy lại mã thật.
- Khóa của một câu là (`kind`, `normalize(source)`). Khi đọc file, dòng sau thay dòng trước cùng khóa. `ts` mới hơn đưa câu lên đầu; `edit` ghi dòng mới với **`ts` cũ** nên câu không đổi chỗ.
- `edited`: `edit` đặt true. `add` cùng bản dịch thì giữ, bản dịch khác thì về false. `kind="subtitle"` không sửa được (`edit` trả false).
- Tìm không phân biệt hoa thường, trong cả câu gốc và bản dịch. Bỏ qua câu gốc hoặc bản dịch rỗng, hoặc bằng `…`.
- Dòng không đọc được thì bỏ qua. File không kết thúc bằng `\n` thì thêm `\n` trước khi ghi tiếp.
- Ghi nối tiếp ở **một** luồng nền; `add`/`edit` chỉ cập nhật bộ nhớ rồi xếp hàng. File vượt 2.000 dòng thì ghi gọn lại (file tạm rồi `os.replace`). `clear` đi qua cùng hàng đợi, nên việc ghi xếp trước nó không làm câu cũ sống lại.
- `enabled=False`: câu mới chỉ ở trong bộ nhớ, không ghi đĩa; dữ liệu cũ vẫn đọc được. `edit` một câu đã có trên đĩa vẫn được ghi. Bật lại không ghi bù các câu của lúc tắt.
- Lỗi đĩa: ghi log một lần, không ném ra ngoài.

- [ ] **Step 1:** Viết `rules.json`: danh sách ca `{name, ops, expect}`, `ops` gồm `add`/`edit`/`clear`/`reload` với `ts` cho trước, `expect` là danh sách entry. Các ca: trùng câu lên đầu; khác khoảng trắng vẫn là một câu; sửa giữ chỗ; thêm lại sau khi sửa; phụ đề không sửa được; câu thứ 1.001 đẩy câu cũ nhất (dùng trường `repeat` để khỏi viết 1.000 dòng); tìm không phân biệt hoa thường.
- [ ] **Step 2:** Test chạy fixture, thêm test riêng: `test_truncated_last_line_keeps_the_rest_and_appends`, `test_same_sentence_5000_times_stays_small` (một entry, file ≤ 2.001 dòng), `test_clear_wins_over_queued_writes`, `test_disabled_writes_nothing`, `test_add_does_not_wait_for_disk` (hàm ghi bị chặn bằng `Event`, `add` vẫn trả về).
- [ ] **Step 3:** Chạy thấy hỏng, cài đặt, chạy lại đạt. Commit `feat: on-device translation history store (Windows)`.

### Task 4: Lịch sử, bản Kotlin

**Files:** Create `android/app-core/src/main/kotlin/dev/screentrans/core/history/HistoryStore.kt`, test `.../core/history/HistoryStoreTest.kt`, `android/app/src/main/res/xml/data_extraction_rules.xml`, `android/app/src/main/res/xml/backup_rules.xml`. Modify `core/backup/Backup.kt`, `BackupTest.kt`, `AndroidManifest.xml`.

**Interfaces — Produces:** `HistoryEntry` và `HistoryStore(dir: File, enabled: Boolean, clock: () -> Double)` cùng tên hàm, tham số và luật như Task 3. Thêm `reload()`: bỏ bộ nhớ, đọc lại từ đĩa (dùng sau khi khôi phục bản sao lưu).

- [ ] **Step 1:** Test chạy cùng `rules.json` và năm test riêng của Task 3. Trong `BackupTest`: zip có `history/a.jsonl` và khôi phục được.
- [ ] **Step 2:** Cài đặt; thêm `"history"` vào `dirs` của `Backup`.
- [ ] **Step 3:** Manifest: `android:dataExtractionRules` (Android 12+) và `android:fullBackupContent` (cũ hơn), cả hai chỉ `exclude domain="file" path="history/"`. File `data_extraction_rules.xml` loại ở cả `cloud-backup` và `device-transfer`. Không đặt `allowBackup`.
- [ ] **Step 4:** Chạy `:app-core:test`, đạt. Commit `feat: on-device translation history store (Android)`.

### Task 5: Windows ghi Lịch sử

**Files:** Modify `windows/app/main.py`, `windows/app/live/controller.py`, `windows/app/config.py` (`Logging.save_history: bool = True`), `windows/app/factory.py`. Test: `test_app.py`, `test_live_controller.py`.

**Interfaces:**
- Consumes: `HistoryStore`, `sentence_segments`, `Segment.passage`.
- Produces: `TrayApp.history: HistoryStore` (thư mục `<data_dir>/history`), `TrayApp.history_changed = Signal(str)` (mã game), `TrayApp.set_save_history(on: bool)`, `TrayApp.set_save_pairs(on: bool)`. `LiveController(..., on_sentence: Callable[[str, str, str], None] | None = None)` gọi với (câu gốc, bản dịch, kind).

Luật:
- Một lần: ghi khi job xong, ở **ba** đường: vùng, toàn màn hình, nguồn đã chọn. Mỗi câu một dòng; đoạn phụ đề ghi `passage` với `kind="subtitle"`.
- Live: `on_sentence` được gọi một lần cho mỗi (khối, thứ tự câu, câu gốc) khi câu đã xong (`k < st.done`) và đang hiện, kể cả câu lấy từ `_known`. Phụ đề: một lần khi `match.entry` đổi, không gọi lại khi chỉ cuộn.
- Game là hồ sơ **lúc gửi job** (Live: `_live_game`), không phải lúc nhận kết quả. `engine` là `_in_use[mode]["translator"]`, rỗng thì tên bộ dịch của hồ sơ.
- `save_history` và `save_pairs` lưu trong `settings.json`, đọc ở `_apply_saved_settings`. `set_save_pairs` gửi tới `PairLogger.enabled` đang chạy trong worker. `_apply_corrections` gọi `history.edit`. `quit` gọi `history.close()`.

- [ ] **Step 1:** Test: một đoạn hai câu cho hai dòng; câu từ cache vẫn được ghi; câu Live còn đang chạy chữ không được ghi; Live đọc lại câu cũ không gọi thêm; phụ đề cuộn chỉ một dòng; đổi game giữa chừng vẫn ghi vào game cũ; tắt lưu rồi mở lại app không thấy câu mới; tắt `save_pairs` thì `translations.jsonl` không dài thêm.
- [ ] **Step 2:** Chạy thấy hỏng, cài đặt, chạy nhóm 1 và 2 song song, đạt. Commit `feat: record history for one-shot and Live (Windows)`.

### Task 6: Android ghi Lịch sử và giữ khung dịch gần nhất

**Files:** Modify `core/live/LiveSession.kt`, `core/profile/ProfileLogic.kt`, `app/.../Controller.kt`, `live/LiveController.kt`, `CaptureService.kt`, `ui/Prefs.kt`. Create `app/.../LastCapture.kt`, `app/.../AppHistory.kt`. Test: `LiveSessionTest.kt`, `ProfileLogicTest.kt`.

**Interfaces — Produces:**
- `LiveSession(..., onSentence: (String, String, String) -> Unit = { _, _, _ -> })`, luật như Task 5.
- `object AppHistory { fun store(context: Context): HistoryStore }`: một bản cho cả tiến trình.
- `data class LastCapture(val game: String, val frame: Bitmap, val segments: List<Segment>, val regions: List<IntArray>)` và `CaptureService.lastCapture: StateFlow<LastCapture?>`.
- `Prefs.saveHistory` (mặc định true), `Prefs.lastGame`.
- `ProfileLogic.homeGame(liveGame: String?, manual: String?, last: String?): String` = giá trị đầu tiên khác rỗng, không có thì `Profile.DEFAULT_ID`.

Luật: khung lấy từ ảnh **đã chụp cho OCR** (không chụp thêm), thu nhỏ cạnh dài còn tối đa 1.280 px, chỉ một khung trong bộ nhớ, bỏ khi dừng chụp. Với Live, thu nhỏ ngoài luồng chính và tối đa 1 lần mỗi 2 giây. Tọa độ segment và vùng đổi theo cùng tỉ lệ. `lastGame` ghi khi có kết quả dịch và không bao giờ là màn hình chủ (so với app xử lý `CATEGORY_HOME`).

- [ ] **Step 1:** Test JVM cho `onSentence` (cùng các ca Live của Task 5) và `homeGame` (Live thắng chọn tay, chọn tay thắng gần nhất, rỗng thì mặc định).
- [ ] **Step 2:** Cài đặt; `:app-core:test` đạt. Phần `:app` chưa biên dịch được nếu chưa có SDK: ghi rõ trong báo cáo task.
- [ ] **Step 3:** Commit `feat: record history and keep the last translated frame (Android)`.

---

## Phần 2: Windows

### Task 7: Khung cửa sổ, thành phần dùng lại, bảng đối chiếu

**Files:** Create `docs/superpowers/reports/2026-12-26-ui-parity.md`, `windows/app/gui/widgets.py`, `windows/tests/test_widgets.py`. Modify `windows/app/gui/main_window.py`, `windows/app/main.py` (`_build_window`, `_present`), `test_main_window.py`.

**Interfaces — Produces:**
- `widgets.py`: `NavRail(items)` với `selected = Signal(str)`, `set_current(id)`; `Segmented(options)` với `changed = Signal(str)`, `set_value`; `Stepper` (chuyển `_Stepper` sang); `field(label: str, control: QWidget, *notes: QWidget) -> QWidget` (nhãn trên, ô dưới); `SentenceList` với `activated = Signal(object)`, `set_entries(list[Entry])`; `EmptyState(title, text, action="")` với `clicked`; `ElidedLabel`. `stylesheet() -> str` dựng từ token.
- `MainWindow.show_page(id: str)`, `current_page() -> str`, `set_page(id: str, widget: QWidget)`, `page_requested = Signal(str)`. `push_page(...)` giữ chữ ký, dùng cho trang con; bấm menu khi trang con đang mở thì đóng nó như Hủy.
- `load_window_size() / save_window_size()` qua khóa `window_size` trong `settings.json`.

- [ ] **Step 1:** Lập bảng đối chiếu **trước khi đổi gì**: mọi nút, ô chọn, dòng trạng thái và lối vào của `main_window.py`, `settings_dialog.py`, `correct_dialog.py`, menu khay, `MainActivity.kt`, `SettingsPanel.kt`, `LlmPanel.kt`, `DataPanel.kt`. Cột: mục, chỗ cũ, chỗ mới, task, đã kiểm.
- [ ] **Step 2:** Test: sáu mục đúng `theme.NAV`; Cài đặt ở đáy; mở lần đầu 1120×720, nhỏ nhất 900×600; kích thước nhớ được, và bị kéo về trong màn hình nếu màn hình nay nhỏ hơn; X và thu nhỏ vẫn ẩn cửa sổ; cuộn chuột trên ô chọn vẫn cuộn trang; Tab đi qua menu và Enter mở trang.
- [ ] **Step 3:** Cài đặt. Nội dung trang chính cũ tạm đặt trong trang `home`, để app chạy được sau task này. Bỏ `setFixedSize`. Giữ `eventFilter`, `closeEvent`, `changeEvent`, `showEvent`.
- [ ] **Step 4:** Chạy nhóm 1 và 3 song song, đạt. Commit `feat: resizable window with a side menu (Windows)`.

### Task 7b: Một bộ dịch cho mỗi game (luật chung và Windows)

Thêm ngày 2026-12-26 theo quyết định 7 của người dùng. Đọc phần "Bộ dịch: một lựa chọn…" của spec. Task này đi trước Task 8.

**Files:** Modify `windows/app/profiles.py`, `translate/catalog.py`, `translate/providers.py`, `gui/worker.py`, `gui/widgets.py`, `gui/main_window.py`, `gui/settings_dialog.py`, `gui/models_dialog.py`, `main.py`; `shared/fixtures/profiles/*`, `shared/fixtures/translator_catalog/*`; `ui-parity.md`; test tương ứng.

**Interfaces — Produces:**
- `Profile.translator() -> tuple[str, str]` (provider, model) và `Profile.with_translator(provider: str, model: str = "") -> Profile`. `with_choice` chỉ còn `ocr`. `Profile.from_json` hợp nhất hai lựa chọn cũ; `to_json` ghi hai bộ trường cũ cùng giá trị.
- `translate/providers.py`: `kind(provider: str) -> str` (`"offline" | "online"`). `kaggle` (Custom server) là `online`.
- Danh mục: `choices` thành một cặp `[provider, model]` hoặc `null`; nhãn "Đang dùng" thay ba nhãn theo chế độ.
- `widgets.py`: `TranslatorPicker` với `render(items, current, kind)`, signal `chosen(str, str)` (provider, model) và `setup_requested(str, str)` (mục chưa dùng được).
- `TrayApp.translator_status() -> TranslatorStatus(kind: str, name: str, fallback: str, reason: str)`; `fallback` rỗng khi bộ dịch đã chọn đang chạy.
- `settings.json`: `last_translator: {"offline": [provider, model], "online": [provider, model]}`.

- [ ] **Step 1:** Fixture hồ sơ cho bảng hợp nhất: hai bên giống nhau; cùng ngoại tuyến khác model; cùng trực tuyến khác nhà cung cấp; ngoại tuyến + trực tuyến theo cả hai chiều; chỉ có trường `engine` cũ. Fixture danh mục cho nhãn "Đang dùng".
- [ ] **Step 2:** Test: hai chế độ dùng cùng client và cùng model; `live_models` cũ bị bỏ qua nhưng không bị xóa khỏi file; bấm Trực tuyến khi chưa có khóa thì vẫn ngoại tuyến và mở chỗ nhập khóa; nhớ lựa chọn gần nhất của từng loại; lỗi trực tuyến đổi trạng thái kèm lý do và trở về khi chạy lại được; đổi bộ dịch khi Live đang chạy có hiệu lực mà không ghi nhầm game; `render` không phát signal; khay, trang Model và Cài đặt cùng nói về một lựa chọn.
- [ ] **Step 3:** Cài đặt. Trang chính cũ, hộp thoại Cài đặt và trang Model hiện nay dùng `TranslatorPicker` hoặc một nút "Dùng".
- [ ] **Step 4:** Chạy ba nhóm song song, đạt. Commit `feat: one translator per game, clearly offline or online (Windows)`.

### Task 7c: Một bộ dịch cho mỗi game (Android)

**Files:** Modify `core/profile/Profile.kt`, `core/model/TranslatorCatalog.kt`, `core/TranslationEngine.kt`, `core/llm/LlmEngines.kt`, `core/ui/TermPick.kt` (`LlmPrefsLogic`), `Controller.kt`, `SettingsScreens.kt`, `ui/LlmPanel.kt`, `ui/ModelsPanel.kt`, `MainActivity.kt`; test tương ứng.

**Interfaces — Produces:** `Profile.translator()`, `Profile.withTranslator(provider, model)`, `translatorKind(provider)`, `TranslatorStatus` trong `app-core`, cùng luật và cùng fixture với Task 7b. `Prefs.lastTranslator`.

- [ ] **Step 1:** Test JVM: fixture chung của Task 7b; trạng thái dự phòng và trở về; nhớ lựa chọn gần nhất.
- [ ] **Step 2:** Cài đặt. Màn hình chính, bảng nổi và trang Model hiện nay dùng một lựa chọn; bỏ ô "Model cho Live".
- [ ] **Step 3:** `:app-core:test` đạt, `:app` biên dịch trên CI. Commit `feat: one translator per game, clearly offline or online (Android)`.

### Task 8: Trang chính, phần điều khiển và Vừa dịch

**Files:** Create `windows/app/gui/home_page.py`, `windows/tests/test_home_page.py`. Modify `main_window.py`, `main.py` (`_window_state`), `test_main_window.py`.

**Interfaces — Produces:**
- `HomePage(ocr_options)` có `render(state: MainWindowState)`, và các signal đang có của `MainWindow` mà trang này dùng (tên không đổi, `MainWindow` chuyển tiếp để `_build_window` ít đổi), thêm `open_entry = Signal(object)`.
- `MainWindowState` thêm: `recent: tuple[Entry, ...] = ()` (5 câu), `recent_game: str = ""`, `needs_region: bool = False`, `source_state: str = ""` (`"" | "waiting" | "live" | "lost"`).
- Bộ dịch: `TranslatorPicker` và nhãn ngoại tuyến / trực tuyến cạnh tên game, theo `TranslatorStatus` của Task 7b. Trạng thái lỗi khi nạp model có nút **Thử lại**.

Nội dung và thứ tự theo spec, phần "Trang chính". Cột phải rộng 280, dưới 1040 px thì chuyển xuống dưới. Chế độ không có backend chụp chỉ còn trong test: bỏ các nút riêng của nó (`region_button`, `fullscreen_button`, `model_button`, `engine_button`), phím tắt vẫn gọi hàm của `TrayApp`. "Độ tối nền" chuyển hẳn sang Cài đặt. Khi chưa có nguồn, "Vừa dịch" thành "Lần chơi trước" và lấy `history.games()[0]`; chưa có lịch sử thì ba dòng: "Chọn cửa sổ game.", "Chọn vùng có lời thoại, hoặc dịch toàn bộ.", "Bấm Dịch một lần, hoặc bật Live để tự dịch."

- [ ] **Step 1:** Chuyển các test hành vi của `test_main_window.py` sang trang mới (danh mục bộ dịch, "Đang dùng", cảnh báo OCR chậm, thanh tải, phạm vi, không phát lại signal khi render). Thêm: chỉ một nút nền cam; Live đang chạy thì nút là "Dừng Live"; `test_long_names_do_not_widen` (tên nguồn và model 300 ký tự, câu 2.000 ký tự ở 900×600: không có thanh cuộn ngang, hai nút chính vẫn thấy được); cột phải đổi chỗ ở 1039 và 1040 px.
- [ ] **Step 2:** Cài đặt; `history_changed` của đúng game làm mới danh sách, gộp trong 200 ms.
- [ ] **Step 3:** Chạy nhóm 1 và 3 song song, đạt. Commit `feat: new home page (Windows)`.

### Task 9: Ảnh xem trước nguồn chụp

**Files:** Create `windows/app/gui/capture_preview.py`, `windows/tests/test_capture_preview.py`, `windows/scripts/bench_live_ui.py`. Modify `home_page.py`, `main.py`, `live/controller.py`.

**Interfaces — Produces:**
- `CapturePreview(cfg: OverlayCfg)`: `set_frame(image: PIL.Image | None)`, `set_segments(list[Segment])` (tọa độ theo khung), `set_regions(list[NormalizedRegion])`, `set_state(state: str, reason: str = "")`, `choose_region = Signal()`. Vẽ bản dịch bằng `LayoutBlock` / `place_blocks` hiện có, trên ảnh gốc rồi thu theo tỉ lệ.
- `LiveController.preview_segments() -> list[Segment]`: các khối đang hiện, tọa độ theo khung.

Luật: `TrayApp` có một `QTimer` 500 ms, **chỉ chạy khi cửa sổ hiện và đang ở Trang chính**; mỗi nhịp đọc `selected_capture.frame` sẵn có, không gọi backend. Tọa độ khung = tọa độ hộp + gốc màn hình của job − `frame.bounds[:2]`. Mất nguồn hoặc khung đen: giữ bản sao cuối, làm mờ, ghi lý do. Đổi nguồn thì bỏ bản sao.

- [ ] **Step 1:** Test: ẩn cửa sổ hoặc sang trang khác thì timer dừng; `status="expired"` vẫn còn ảnh, có lý do và nút "Chọn nguồn khác"; ảnh giữ tỉ lệ ở cửa sổ rộng và hẹp; bản dịch vùng nằm đúng chỗ (so tọa độ, sai tối đa 1 px); không ghi file nào.
- [ ] **Step 2:** Cài đặt.
- [ ] **Step 3:** `bench_live_ui.py`: chạy `LiveController` với OCR và bộ dịch giả, 200 câu, xen kẽ có và không có Lịch sử + xem trước, in trung vị và p95 từ lúc có kết quả dịch đến lúc khối được vẽ. Dưới một phút. Chênh lệch trung vị phải ≤ 2 ms; ghi số đo vào báo cáo đối chiếu.
- [ ] **Step 4:** Chạy test, đạt. Commit `feat: capture preview on the home page (Windows)`.

### Task 10: Chọn nguồn ngay trên Trang chính

**Files:** Modify `windows/app/gui/source_picker.py`, `home_page.py`, `main.py`. Test: `test_capture_session.py`, `test_home_page.py`.

**Interfaces — Produces:**
- `SelectedCapture.use(candidate: CaptureSource, done=None)`: mở và nhận nguồn ngay, giữ `scope`, `regions=[]`, không mở `RegionPicker`. `choose_source` (bộ chọn đầy đủ) cũng đi đường này.
- `SelectedCapture.list_tiles(kind: str, known: set[str], done: Callable[[list[tuple[CaptureSource, Image | None]]], None])`: tối đa 6, nguồn có `app_id` nằm trong `known` đứng trước, ảnh qua `backend.preview`.

Luật: `needs_region` = có nguồn, phạm vi vùng, chưa có vùng. Lúc đó ảnh xem trước mời **Chọn vùng dịch…**; Dịch và Live đi qua `require("region", …)` nên vẫn tự mở bộ chọn vùng. Hủy chọn vùng thì nguồn còn nguyên. Danh sách làm mới khi trang được mở và khi cửa sổ hiện lại, không chạy hai lần chồng nhau. Nguồn đóng trước khi bấm: báo lỗi và làm mới danh sách.

- [ ] **Step 1:** Test cho từng câu của luật trên, thêm: danh sách rỗng hiện `EmptyState` "Chưa thấy cửa sổ nào. Mở game rồi bấm Làm mới."; ô không có ảnh thu nhỏ vẫn bấm được.
- [ ] **Step 2:** Cài đặt, chạy nhóm 1 và 3 song song, đạt. Commit `feat: pick a source from the home page (Windows)`.

### Task 11: Trang Lịch sử

**Files:** Create `windows/app/gui/history_page.py`, `windows/tests/test_history_page.py`. Modify `main.py` (`edit_last`, `_apply_corrections`), `correct_dialog.py`.

**Interfaces:**
- Consumes: `HistoryStore`, `WordPicker`, `SentenceList`.
- Produces: `HistoryPage` với `show_game(game: str)`, `select(entry: Entry)`, `corrected = Signal(str, object, str)` (game, entry, bản mới), `terms_added = Signal(str, list)`, `go_home = Signal()`. `TrayApp._apply_corrections(game: str, fixes: list[Correction], terms: list)`.

Phần chọn chữ và gợi ý thuật ngữ tách từ `CorrectDialog` thành `TermEditor(QWidget)` trong cùng file để trang này dùng; `CorrectDialog` bị bỏ sau khi `edit_last` chuyển sang Lịch sử. `edit_last` mở Lịch sử của game hiện tại, chọn câu mới nhất **sửa được**; không có câu nào thì giữ thông báo "Chưa có bản dịch nào để sửa." Trang ghi: "Lịch sử chỉ nằm trên máy này. Đổi trong Cài đặt → Dữ liệu."

- [ ] **Step 1:** Test: tìm kiếm; phụ đề có nhãn và ô sửa khóa; lưu thì hồ sơ có `overrides`, worker nhận job `correct`, dòng thành "đã sửa"; `test_saving_after_the_game_changed_goes_to_the_entry_game`; có câu mới tới khi đang gõ thì chữ đang gõ và lựa chọn còn nguyên; đổi câu khi chưa lưu thì hỏi lại; trạng thái trống có nút về Trang chính.
- [ ] **Step 2:** Cài đặt. Chuyển các ca của test `CorrectDialog` sang `TermEditor` / trang mới. Chạy cả ba nhóm song song, đạt. Commit `feat: history page replaces the correction dialog (Windows)`.

### Task 12: Trang Cài đặt theo nhóm

**Files:** Create `windows/app/gui/settings_page.py`, `windows/tests/test_settings_page.py`. Modify `settings_dialog.py` (còn `SettingsValues`, hằng số, `load_settings`, `save_settings`), `main.py`.

**Interfaces — Produces:** `SettingsPage(values: SettingsValues, game: str, ...)`, `show_group(id: str)`, và signal:
- Có hiệu lực ngay: `scale_changed`, `opacity_changed`, `style_changed`, `long_text_changed(str)`, `ocr_changed(str, str)`, `ocr_scale_changed(float)`, `floating_button_changed(bool)`, `translator_chosen(str, str)` (từ `TranslatorPicker`), `save_history_changed(bool)`, `save_pairs_changed(bool)`.
- `credentials_saved(object)`: `SettingsValues` khi bấm **Lưu** ở nhóm Khóa API (khóa, URL, giới hạn, tên model) hoặc ở ghi chú game; đi vào `_apply_settings` với hồ sơ đã nạp trang.
- `clear_history(object)` (mã game hoặc `None`), `open_data_dir`, `update_clicked`, `quit_requested`.

Thứ tự nhóm theo `theme.SETTINGS_GROUPS`; **Thoát** ở đáy danh sách. Hiển thị có `CapturePreview` với cảnh mẫu vẽ bằng `QPainter` (không dùng ảnh game). Nhóm Dữ liệu ghi: "Xóa Lịch sử không xóa dữ liệu dịch (translations.jsonl), bộ nhớ đệm và ngữ cảnh của mô hình qua mạng." Phím tắt chỉ xem. Chọn bộ dịch trực tuyến chưa có khóa thì mở nhóm Khóa API đúng nhà cung cấp (thay `focus_mode`).

- [ ] **Step 1:** Test: mỗi signal phát đúng một lần khi người dùng đổi và không phát khi `render`; đổi cỡ chữ thì khung xem thử đổi và `settings.json` được ghi, khóa lạ trong file còn nguyên; khóa đang gõ dở không bị ghi khi đổi mục khác; rời nhóm khi có khóa chưa lưu thì hỏi lại; khóa đã lưu không bao giờ hiện chữ; xóa Lịch sử hỏi lại rồi mới xóa; đổi một mục hiển thị không gửi lại game cho worker.
- [ ] **Step 2:** Cài đặt, chuyển test cũ của `test_settings_dialog.py`, chạy cả ba nhóm song song, đạt. Commit `feat: grouped settings that apply at once (Windows)`.

### Task 13: Các trang còn lại và nghiệm thu Windows

**Files:** Modify `terms_dialog.py`, `models_dialog.py`, `subtitles_page.py`, `source_picker.py` (`_style_dialog`), `update_dialog.py`, `main.py`; test tương ứng. Create `windows/scripts/ui_screenshots.py`.

- [ ] **Step 1:** Thuật ngữ, Phụ đề, Model thành trang của menu, nhận `stylesheet()` và `field()`. Chức năng không đổi. Trang Model chia hai phần Ngoại tuyến và Trực tuyến, mỗi mục một nút **Dùng**. Trạng thái trống: "Game này chưa có thuật ngữ. Thêm tên riêng để giữ nguyên khi dịch." / "Game này chưa có phụ đề. Nhập file hoặc tải từ danh sách." Rời Thuật ngữ khi chưa lưu thì hỏi lại.
- [ ] **Step 2:** `ui_screenshots.py`: dựng cửa sổ với dữ liệu mẫu (thư mục tạm, không đụng dữ liệu thật), chụp mọi trang ở 900×600 và 1120×720, thêm trạng thái trống, đang tải, lỗi; chạy lại với `QT_SCALE_FACTOR=1.5`. Các cỡ chạy song song.
- [ ] **Step 3:** Xem từng ảnh, so với hình mẫu và Global Constraints, sửa chỗ tràn, lệch, trống. Mở app thật: chọn nguồn, dịch một lần, bật Live, sửa câu, phím tắt, ẩn/hiện qua nút **T** và khay.
- [ ] **Step 4:** Đánh dấu hết phần Windows trong bảng đối chiếu; mục nào chưa có chỗ là lỗi của task này. Gỡ code và style không còn dùng. Kiểm `screentrans.spec` không thiếu file.
- [ ] **Step 5:** Chạy cả ba nhóm song song, đạt. Commit `feat: remaining pages in the new design (Windows)`.

---

## Phần 3: Android

### Task 14: Khung có thanh dưới và thành phần dùng lại

**Điều kiện:** phần `:app` cần Android SDK (`platforms;android-36`, `build-tools;36.0.0`) để biên dịch, và máy ảo hoặc điện thoại để xem. **Hỏi người dùng trước khi cài.** Không có thì chỉ biên dịch qua CI sau khi được phép push, và phải ghi "chưa xem trên máy thật" trong báo cáo.

**Files:** Create `android/app/.../ui/Components.kt`, `android/app/src/main/res/drawable/ic_outline_home.xml`, `ic_outline_history.xml` (Material Icons Outlined). Modify `MainActivity.kt`, `DashboardUi.kt`, `ScreenTheme.kt`, `OutlineIconAssetsTest.kt`. Create `core/ui/PageStack.kt` + test.

**Interfaces — Produces:**
- `PageStack` (JVM, thuần): `tab: String`, `select(tab)`, `push(id)`, `back(): Boolean` (đóng trang con, rồi về `home`, rồi trả false).
- `Components.kt`: `bottomNav(items, onSelect)`, `segmented(options, onSelect)`, `Context.field(label, control, vararg notes)`, `sentenceRow(entry, onClick)`, `emptyState(title, text, action, onClick)`, `listRow(icon, title, value, onClick)`, `primaryButton`, `button`; dùng `Tokens`.

- [ ] **Step 1:** Test `PageStack` và hai icon mới (SHA-256 như các icon khác). Cài đặt.
- [ ] **Step 2:** `MainActivity` dùng `PageStack`; nội dung cũ tạm nằm trong `home`. Giữ: `OnBackInvokedCallback` cho API 33+, inset hệ thống và bàn phím (thanh dưới ẩn khi bàn phím mở), tab và trang con còn sau khi xoay máy, `onActivityResult` cho sao lưu và phụ đề.
- [ ] **Step 3:** `:app-core:test` và `:app:compileDebugKotlin` đạt. Commit `feat: bottom navigation shell (Android)`.

### Task 15: Trang chính Android

**Files:** Create `ui/HomeView.kt`, `ui/PreviewView.kt`. Modify `MainActivity.kt`, `SettingsScreens.kt`.

**Interfaces:**
- Consumes: `CaptureService.lastCapture`, `AppHistory`, `ProfileLogic.homeGame`, `Components`.
- Produces: `HomeView.render(HomeState)`, `PreviewView.show(LastCapture?)`; `HomeState` là data class trong `core/ui/HomeState.kt`, gồm hàm thuần `homeSteps(step: Step): List<SetupStep>`. `SettingsScreens.showGameChoices(anchor: View)`: tự nhận, cấp quyền Usage Access, danh sách hồ sơ.

Nội dung theo spec, gồm chỗ chọn bộ dịch và nhãn ngoại tuyến / trực tuyến theo `TranslatorStatus` của Task 7c. `SettingsHost.gameId()` của Activity dùng `homeGame`, nên cài đặt và Lịch sử cùng nói về một game. Chưa dịch lần nào: "Mở game rồi bấm nút nổi ScreenTrans để dịch. Hình của lần dịch sẽ hiện ở đây."

- [ ] **Step 1:** Test JVM: `homeSteps` ở từng trạng thái quyền (đủ quyền thì hai bước đầu gộp một dòng, từ chối thông báo không chặn bước sau); chọn nhãn và câu trống.
- [ ] **Step 2:** Cài đặt. `PreviewView` vẽ segment bằng cách của `FullScreenLayer`; tách phần vẽ dùng chung nếu cần, không đổi hình lớp phủ.
- [ ] **Step 3:** Biên dịch. Trên máy: 360dp, chữ hệ thống lớn nhất, màn hình ngang, TalkBack đọc đủ nút, tên và câu rất dài. Commit `feat: new home page (Android)`.

### Task 16: Lịch sử Android

**Files:** Create `ui/HistoryView.kt`, `ui/HistoryEditView.kt`. Modify `MainActivity.kt`, `CorrectView.kt`, `Controller.kt`, `SettingsScreens.kt`.

**Interfaces — Produces:** `SettingsScreens.saveCorrection(game: String, entry: HistoryEntry, text: String, terms: List<Pair<String, String?>>)`: lưu `overrides`, thuật ngữ, `history.edit`, và gửi `EngineControl.Correct` nếu phiên đang chạy đúng game đó. `Controller.saveCorrections` dùng chung hàm này cho từng câu.

- [ ] **Step 1:** Danh sách bằng `ListView` có tái dùng dòng (1.000 câu cuộn mượt), ô chọn game, ô tìm. Chạm câu mở trang sửa; phụ đề mở ở dạng chỉ đọc. Phần chọn chữ lấy từ `CorrectView`. Xoay máy và Back khi chưa lưu không làm mất chữ đang gõ mà không hỏi.
- [ ] **Step 2:** Test JVM: lưu ghi vào game của câu dù game hiện tại đã đổi (tách phần quyết định vào `core/history/Correction.kt`, hàm thuần `applyCorrection(profile, entry, text): Profile`).
- [ ] **Step 3:** Biên dịch, thử trên máy, gồm "✍ Sửa bản dịch" của nút nổi. Commit `feat: history page (Android)`.

### Task 17: Cài đặt và các trang còn lại trên Android

**Files:** Create `ui/SettingsPages.kt`. Modify `SettingsScreens.kt`, `SettingsPanel.kt`, `LlmPanel.kt`, `DataPanel.kt`, `ModelsPanel.kt`, `TermsPanel.kt`, `SubtitlesPanel.kt`, `UpdatePanel.kt`, `UpdateDialog.kt`, `Controller.kt`.

**Interfaces — Produces:** `SettingsScreens.groupList(): View` (hàng theo `Tokens.SETTINGS_GROUPS`, kèm giá trị hiện tại) và `SettingsScreens.group(id: String): View`.

- [ ] **Step 1:** Activity dùng `groupList()` / `group(id)`. Bảng nổi trong game vẫn mở `SettingsPanel` gọn với kích thước, vị trí, cách đóng cũ, chỉ nhận thành phần mới.
- [ ] **Step 2:** Hiển thị có `PreviewView` với cảnh mẫu. Dữ liệu: công tắc Lưu lịch sử, xóa theo game / tất cả (hỏi lại), "Ghi dữ liệu dịch", sao lưu, khôi phục. Sao lưu gọi `flush()` trước; khôi phục gọi `reload()` sau.
- [ ] **Step 3:** Các panel còn lại dùng `field()` và trạng thái trống với cùng câu chữ như Task 13.
- [ ] **Step 4:** Biên dịch, thử cả hai lối vào (Activity và bảng nổi). Đánh dấu hết phần Android trong bảng đối chiếu. Commit `feat: grouped settings and remaining pages (Android)`.

---

## Phần 4: Hoàn tất

### Task 18: Tài liệu và nghiệm thu chung

**Files:** Modify `README.md`, `CHANGELOG.md`, `AGENT.md`, `docs/superpowers/reports/2026-12-26-ui-parity.md`.

- [ ] **Step 1:** README: cách chọn nguồn mới, Lịch sử và quyền riêng tư, đường dẫn mới của các mục trong bảng tính năng. CHANGELOG, mục "Chưa phát hành": giao diện mới, Lịch sử, lỗi sửa đoạn nhiều câu, công tắc `translations.jsonl` trên Windows.
- [ ] **Step 2:** Đặt ảnh cùng trang của hai app cạnh nhau: cùng tên mục, thứ tự, màu, hình dạng nút. Sửa chỗ khác nhau không có chủ ý.
- [ ] **Step 3:** Đi hết từng dòng "Coi là hỏng nếu" và "Kiểm tra" của spec, ghi kết quả thật vào báo cáo, kể cả việc chưa làm được.
- [ ] **Step 4:** Chạy ba nhóm test Windows và Gradle song song, đạt. Commit `docs: redesigned interface and history`.
