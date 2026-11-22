# Windows Main Window Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mở ScreenTrans trên Windows là thấy cửa sổ chính theo UI Android, điều khiển được dịch/Live/cài đặt nhanh, còn X hoặc minimize chỉ ẩn xuống tray và giữ nguyên hoạt động nền.

**Architecture:** Thêm `MainWindow` là view thuần PySide6 phát Qt signals và render một immutable state snapshot. `TrayApp` tiếp tục sở hữu worker, profile, Live, tray và persistence; nó tạo snapshot từ state thật, nhận signals và gọi các hành động hiện có. Các dialog và toàn bộ pipeline giữ nguyên.

**Tech Stack:** Python 3.11, PySide6 (`QMainWindow`, Qt signals/slots), pytest, pytest-qt; không dependency mới.

**Spec:** [2026-11-22-windows-main-window-design.md](../specs/2026-11-22-windows-main-window-design.md)

## Global Constraints

- Python 3.11; test bằng `.venv\Scripts\python -m pytest -q` từ repo root, GUI CI dùng `QT_QPA_PLATFORM=offscreen`.
- `MainWindow` không import hoặc gọi `Pipeline`, OCR, capture hoặc translator; `TrayApp`/worker giữ nguyên quyền sở hữu những thành phần này.
- Màu nhấn `#2563eb`, Segoe UI, nền tối, bo góc; kích thước ban đầu khoảng 560 × 720, có minimum size và `QScrollArea`.
- Scale chỉ gồm 0.8, 1.0, 1.25, 1.5; long text chỉ `grow|shrink`; style chỉ `match|classic`.
- Không thay đổi LLM/key/model/prompt/training và không chỉnh file `training/kaggle_finetune.ipynb` đang có thay đổi của người dùng.
- Không thêm dependency, không thay đổi định dạng profile và không refactor phần không liên quan.
- Không chạy git commit/push/reset/rebase hoặc mutation khác nếu chưa được người dùng cho phép riêng; mỗi task kết thúc bằng test checkpoint.

## Review Focus

1. **X/minimize khác Thoát:** đóng hoặc thu nhỏ chỉ ẩn window và không dừng Live; `quit()` vẫn dọn worker — `test_close_and_minimize_hide_without_destroying`, `test_startup_close_and_tray_reopen`, test quit hiện có.
2. **Capture ngay sau khi bấm nút window:** window phải đã ẩn trước ảnh chụp/selector — `test_fullscreen_button_hides_window_before_capture`, `test_region_button_hides_window_before_selection`.
3. **Quick settings ghi đè cấu hình LLM:** merge dict đã load, giữ nguyên `llm` và model — `test_quick_display_settings_preserve_llm_and_restart_live`.
4. **Hai nguồn thay đổi làm UI lệch:** render lại từ state thật sau tray/dialog/worker và block signals khi render — `test_render_does_not_emit_change_signals`, `test_worker_and_dialog_changes_refresh_window`.
5. **OCR không khả dụng / window nhỏ:** không chọn được engine thiếu, fallback giống SettingsDialog; nội dung vẫn cuộn được — `test_unavailable_ocr_falls_back_to_windows`, `test_window_has_scrollable_content_and_reasonable_minimum`, checklist DPI/resize ở Task 4.

---

### Task 1: `MainWindow` — view, state snapshot và vòng đời ẩn

**Files:**
- Create: `windows/app/gui/main_window.py`
- Test: `windows/tests/test_main_window.py`

**Interfaces:**
- Consumes: `PySide6.QtGui.QIcon`; scale values từ `app.gui.settings_dialog.SCALES`.
- Produces:
  ```python
  @dataclass(frozen=True)
  class MainWindowState:
      status: str
      game: str
      model: str
      engine: str
      live_running: bool
      live_scope: str
      style: str
      text_scale: float
      long_text: str
      ocr: str
      region_hotkey: str
      fullscreen_hotkey: str
      live_hotkey: str

  class MainWindow(QMainWindow):
      translate_region = Signal()
      translate_fullscreen = Signal()
      toggle_live = Signal()
      open_settings = Signal()
      edit_terms = Signal()
      open_models = Signal()
      open_data_dir = Signal()
      quit_requested = Signal()
      style_changed = Signal(str)
      scale_changed = Signal(float)
      long_text_changed = Signal(str)
      ocr_changed = Signal(str)

      def __init__(self, icon: QIcon, ocr_options: list[tuple[str, str, bool]], parent=None): ...
      def render(self, state: MainWindowState) -> None: ...
  ```
  `ocr_options` là `(engine_id, label, available)`. Public controls để test/controller đọc: `status_label`, `game_label`, `region_button`, `fullscreen_button`, `live_button`, `readable_button`, `match_button`, `scale_label`, `grow_button`, `shrink_button`, `ocr_combo`, `engine_button`, `terms_button`, `model_button`.

- [ ] **Step 1: Write failing widget tests for rendering and actions**

Tạo state mẫu: status `Sẵn sàng: vinai-en2vi`, game `Reverse: 1999`, model `vinai-en2vi`, engine `Gemini`, Live on/scope `screen`, style `classic`, scale 1.25, long `shrink`, OCR `windows`, ba hotkey `Ctrl+Alt+T/F/L`.

Tests:
- `test_render_populates_mobile_style_controls`: render rồi assert status/game/model/engine, Live là trạng thái dừng, `readable_button` được chọn, scale `125%`, `shrink_button` được chọn và combo OCR là `windows`.
- `test_action_and_tool_buttons_emit_signals`: click từng button và dùng `qtbot.waitSignal` để kiểm tra đúng signal tương ứng.
- `test_quick_controls_emit_values_and_respect_scale_bounds`: chọn match/grow/OCR phát đúng giá trị; từ 100%, minus phát 0.8 và plus phát 1.25; ở 80% minus và 150% plus không phát signal.
- `test_render_does_not_emit_change_signals`: gắn listener đếm cho bốn change signals, gọi `render()` với state khác, assert bộ đếm bằng 0.
- `test_window_has_scrollable_content_and_reasonable_minimum`: có `QScrollArea`, `widgetResizable=True`, kích thước ban đầu 560 × 720 và minimum không vượt kích thước đó.

- [ ] **Step 2: Run the view tests to verify they fail**

Run: `$env:QT_QPA_PLATFORM='offscreen'; .venv\Scripts\python -m pytest windows\tests\test_main_window.py -q`
Expected: FAIL vì `app.gui.main_window` chưa tồn tại.

- [ ] **Step 3: Implement the view**

Dựng `MainWindow` đúng interface trên: header/status/game, ba nút lớn có hotkey, các segmented buttons, `−/%/+`, OCR combo chỉ enable option khả dụng, ba tool buttons, footer data/settings/quit. `render()` block signals trong lúc đồng bộ controls; icon được truyền từ caller để tránh import vòng `app.main`.

- [ ] **Step 4: Run the view tests**

Run: lệnh ở Step 2.
Expected: các test render/action PASS.

- [ ] **Step 5: Write the failing close/minimize test**

`test_close_and_minimize_hide_without_destroying`: show window, `close()` → không visible nhưng object vẫn dùng được; show lại rồi minimize → `qtbot.waitUntil(not window.isVisible())`; `showNormal()` có thể mở lại.

Run lại test này; Expected: FAIL vì close/minimize hiện dùng hành vi mặc định của Qt.

- [ ] **Step 6: Implement hide-on-close/minimize**

Override `closeEvent` để `ignore()+hide()` và `changeEvent` để ẩn khi `WindowMinimized`; không kết nối close với `quit_requested`.

Run lại toàn file; Expected: PASS.

- [ ] **Step 7: Checkpoint**

Run: `$env:QT_QPA_PLATFORM='offscreen'; .venv\Scripts\python -m pytest windows\tests\test_main_window.py windows\tests\test_settings_dialog.py -q`
Expected: PASS; không commit nếu chưa được cho phép.

### Task 2: Nối `TrayApp` với window, tray và các hành động dịch

**Files:**
- Modify: `windows/app/main.py` (`TrayApp.__init__`, `_build_tray`, lifecycle/worker/game/Live methods, `main`)
- Test: `windows/tests/test_app.py`

**Interfaces:**
- Consumes: `MainWindow`, `MainWindowState` và signals ở Task 1; `app_icon()`, `display_combo()`, `SCALES` hiện có.
- Produces:
  ```python
  TrayApp.window: MainWindow
  TrayApp.show_window() -> None
  TrayApp.refresh_window() -> None
  TrayApp._window_state() -> MainWindowState
  TrayApp._run_from_window(action: Callable[[], None]) -> None
  ```
  `_run_from_window` ẩn window rồi dùng `QTimer.singleShot(self._capture_delay_ms, action)` để desktop kịp redraw trước capture.

- [ ] **Step 1: Write failing startup/tray/action tests**

- `test_startup_close_and_tray_reopen`: `_app()` → `app.window.isVisible()`; close → chỉ ẩn, app/tray vẫn tồn tại; `app.show_window()` → visible; tray có action `Mở ScreenTrans` và trigger cũng mở lại.
- `test_region_button_hides_window_before_selection`: phát `app.window.translate_region`, chờ `selector.begun == 1`, assert window không visible và luồng selection hiện có không đổi.
- `test_fullscreen_button_hides_window_before_capture`: bọc `_capture` để ghi `app.window.isVisible()` tại thời điểm chụp; phát `translate_fullscreen`, chờ job, assert giá trị ghi được là `False` và job vẫn `fullscreen`.
- `test_live_button_hides_window_and_starts_existing_live_flow`: dùng profile có region, phát `toggle_live`, chờ Live running; assert window ẩn và `live_action` checked.

- [ ] **Step 2: Run tests to verify integration is missing**

Run: `$env:QT_QPA_PLATFORM='offscreen'; .venv\Scripts\python -m pytest windows\tests\test_app.py -k 'startup_close or region_button_hides or fullscreen_button_hides or live_button_hides' -q`
Expected: FAIL vì `TrayApp.window` chưa tồn tại.

- [ ] **Step 3: Implement window ownership and action wiring**

Trong `TrayApp`: tạo window với `app_icon()` và OCR options từ `app.ocr.engines.WINDOWS`; kết nối signals đến các methods hiện có. Ba action dịch đi qua `_run_from_window`. `start()` hiện window sau khi hiện tray. Thêm tray action và activation mở lại; không thay đổi nhánh `main(--self-test)`.

- [ ] **Step 4: Write failing state-synchronization and headless tests**

`test_worker_and_dialog_changes_refresh_window`: kiểm tra snapshot qua `app._window_state()` và label sau `progress`, `ready`, `failed`; đổi model bằng `switch_model`; đổi foreground game bằng `_check_foreground`; start/stop Live; chạy FakeSettings từ test hiện có và assert window đọc đúng giá trị mới.

`test_self_test_does_not_create_main_window`: monkeypatch `app.main.MainWindow` bằng factory phát `AssertionError` nếu bị gọi; `main(["--self-test"])` vẫn trả 0.

Run hai test này; Expected: test đồng bộ FAIL vì chưa có snapshot/refresh; test self-test PASS là đặc tính cần giữ.

- [ ] **Step 5: Implement one state snapshot and refresh points**

Cài `_window_state()` từ `status_action`, profile đang dùng (profile Live khi Live đang chạy), config, `NAMES` và hotkeys. Gọi `refresh_window()` sau thay đổi model/progress/ready/error/game/profile/Live/cài đặt/thuật ngữ; `render()` nhận một snapshot duy nhất. Không đưa `TrayApp` vào nhánh self-test.

- [ ] **Step 6: Run the integration regression suite**

Run: `$env:QT_QPA_PLATFORM='offscreen'; .venv\Scripts\python -m pytest windows\tests\test_app.py -q`
Expected: toàn file PASS, gồm test tray/Live/settings cũ.

- [ ] **Step 7: Checkpoint**

Run: `$env:QT_QPA_PLATFORM='offscreen'; .venv\Scripts\python -m pytest windows\tests\test_main_window.py windows\tests\test_app.py -q`
Expected: PASS; không commit nếu chưa được cho phép.

### Task 3: Cài đặt nhanh dùng chung persistence với SettingsDialog

**Files:**
- Modify: `windows/app/main.py` (setters/refresh và nếu cần một helper lưu nhỏ)
- Test: `windows/tests/test_app.py`

**Interfaces:**
- Consumes: `load_settings()`, `save_settings()`, `ProfileStore.save()`, `_send_set_game()`, `start_live()` và signals Task 1.
- Produces:
  ```python
  TrayApp.set_text_scale(value: float) -> None
  TrayApp.set_long_text(value: str) -> None
  TrayApp.set_ocr(engine: str) -> None
  TrayApp._save_display_settings() -> None
  ```
  Style tiếp tục qua `set_live_style(style: str)`; tất cả setters kết thúc bằng `refresh_window()`.

- [ ] **Step 1: Write failing persistence/application tests**

- `test_quick_display_settings_preserve_llm_and_restart_live`: ghi sẵn `settings.json` có `llm` sentinel, tạo Live app, gọi `set_text_scale(1.25)` và `set_long_text("shrink")`; assert config/state window đổi, Live vẫn running và JSON vẫn chứa nguyên `llm` + model.
- `test_quick_style_and_ocr_update_profile_and_worker`: cho `rapid` khả dụng bằng monkeypatch; `set_live_style("classic")`, `set_ocr("rapid")`; assert profile lưu cả hai, worker nhận `set_game` mới có `ocr=rapid`, window render cùng giá trị.
- `test_unavailable_ocr_falls_back_to_windows`: chỉ `windows` khả dụng, `set_ocr("rapid")` → profile vẫn `windows`.
- `test_invalid_quick_values_are_rejected`: scale ngoài `SCALES` và long text khác `grow|shrink` phát `ValueError`, không ghi file.

- [ ] **Step 2: Run tests to verify setters are missing**

Run: `$env:QT_QPA_PLATFORM='offscreen'; .venv\Scripts\python -m pytest windows\tests\test_app.py -k 'quick_display or quick_style or unavailable_ocr or invalid_quick' -q`
Expected: FAIL vì setters chưa tồn tại.

- [ ] **Step 3: Implement minimal setters**

`_save_display_settings()` load dict hiện tại, update `text_scale`, `long_text`, `model`, rồi save để bảo toàn `llm`. Scale/long text validate và restart Live nếu đang chạy. OCR fallback `windows` khi unavailable, lưu profile, reset `_worker_game`, gửi lại game hoặc restart Live theo nhánh hiện có. Không đụng key store hoặc LLM payload.

- [ ] **Step 4: Run focused and regression tests**

Run: `$env:QT_QPA_PLATFORM='offscreen'; .venv\Scripts\python -m pytest windows\tests\test_app.py windows\tests\test_main_window.py windows\tests\test_settings_dialog.py windows\tests\test_live_parts.py -q`
Expected: PASS.

- [ ] **Step 5: Checkpoint**

Run: `$env:QT_QPA_PLATFORM='offscreen'; .venv\Scripts\python -m pytest windows\tests -q`
Expected: PASS; không commit nếu chưa được cho phép.

### Task 4: Tài liệu và nghiệm thu toàn bộ

**Files:**
- Modify: `README.md`
- Modify: `AGENT.md`
- Modify: `CHANGELOG.md`
- Verify: `windows/tests/test_main_window.py`, `windows/tests/test_app.py`

**Interfaces:**
- Consumes: behavior hoàn chỉnh từ Tasks 1–3.
- Produces: hướng dẫn đúng cho window + tray; không thay đổi runtime API.

- [ ] **Step 1: Update documentation**

README: Windows khởi động có cửa sổ chính trên taskbar, X/minimize xuống tray, click tray mở lại, Thoát mới dừng; thêm ba nút và quick settings. AGENT.md: cập nhật mô tả UI/tray hiện tại. CHANGELOG: thêm entry cửa sổ chính theo UI Android.

- [ ] **Step 2: Run the complete Python suite**

Run: `.venv\Scripts\python -m pytest -q`
Expected: PASS. Nếu môi trường cần offscreen, dùng cùng biến như các bước trên.

- [ ] **Step 3: Run the packaged/headless smoke check**

Run: `.venv\Scripts\python -m app --self-test` từ `windows/` nếu dependencies model/OCR của máy cho phép; nếu thiếu dependency ngoài thay đổi, ghi rõ lỗi môi trường và dựa vào `test_self_test` trong suite.
Expected: `OK` và không mở main window.

- [ ] **Step 4: Manual acceptance checklist for the user**

Trên Windows thật: mở exe/source; X/minimize trong lúc Live; click tray; ba nút dịch; đồng bộ quick settings ↔ dialog/tray; resize/màn hình thấp; DPI 100% và 125%/150%. Ghi bất kỳ giới hạn nào chưa kiểm chứng được trong báo cáo cuối, không tuyên bố đã đo nếu chưa chạy.
