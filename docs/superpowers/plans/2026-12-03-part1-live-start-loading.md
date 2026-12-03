# Phần 1: Live chạy ngay + tiến trình tải. Kế hoạch thực hiện

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Trên Windows, bấm Live hoặc Dịch là dịch ngay khi bộ dịch sẵn sàng, không cần màn hình thay đổi. Trong lúc tải, cả Windows lẫn Android hiện từng bước tải.

**Architecture:** Sửa ba nguyên nhân gốc trên Windows:
1. `wgc_worker.Session` luôn giữ frame mới nhất.
2. `SelectedCapture` và `ScreenTransApp` không reset Live khi trạng thái nguồn chỉ dao động tạm thời.
3. Worker có thêm job điều khiển `prepare`, nạp trước bộ dịch và OCR của chế độ, báo từng bước qua signal `stage`.

Trên Android, `EngineState.Loading` mang theo bước đang chạy. `Controller` hiện bước đó khi người dùng bấm Live hoặc Dịch trong lúc tải.

**Tech Stack:** Python 3.11, PySide6, pytest-qt (Windows); Kotlin, JUnit, kotlinx-coroutines-test (Android).

**Spec:** `docs/superpowers/specs/2026-12-03-live-start-game-style-accuracy-design.md` (Phần 1, mục "Quyết định đã chốt sau vòng review").

## Global Constraints

- Chạy test Windows từ `windows/`: `../.venv/Scripts/python.exe -m pytest <file> -q`. Chạy test Android từ `android/`: `./gradlew :app-core:test`.
- Bộ dịch online: Live chạy ngay, không tải model offline. Bộ dịch offline mà model chưa có: tải về, hiện số MB, xong mới dịch.
- Câu chữ các bước, giống nhau trên hai nền tảng:
  - `Đang tải model dịch… {done}/{total} MB`
  - `Đang nạp model dịch…`
  - `Đang khởi động OCR…`
  - `Sẵn sàng`
- Nút Live vẫn bấm được trong lúc tải. Lỗi tải hiện trên dòng trạng thái, kèm "Thử lại" (`retry_action` hiện có).
- Commit sau mỗi task. Xong cả kế hoạch thì đẩy thẳng `main` (không mở PR).

## Review Focus

1. **Màn hình đứng yên sau khi chữ chạy xong.** Frame cuối phải được đọc, không phải frame chữ còn dở. Test ở Task 1.
2. **Cửa sổ game thu nhỏ rồi mở lại.** Live tạm dừng (không OCR ảnh cũ), rồi chạy tiếp với **cùng** `LiveController`, không bỏ job đang chạy. Test ở Task 2.
3. **Bấm Live khi đang chọn bộ dịch online và chưa tải model offline.** Không có tiến trình tải model offline nào, Live dịch ngay. Test ở Task 3.
4. **Tải model lỗi giữa chừng.** Dòng trạng thái hiện lỗi, "Thử lại" hiện ra, Live không treo im lặng. Test ở Task 4.
5. **Hết bị chặn (blocked) khi màn hình đứng yên.** Live phải nhận được ảnh bằng `snapshot`, không chờ frame mới. Test ở Task 2.

---

### Task 1: `wgc_worker.Session` luôn giữ frame mới nhất

**Files:**
- Modify: `windows/app/wgc_worker.py` (`Session.__init__`, hàm `on_frame_arrived`, khoảng dòng 190–215)
- Test: `windows/tests/test_wgc_session.py` (tạo mới)

**Interfaces:**
- Produces: `Session.read(wait, after)` trả frame cuối cùng đã đến, kể cả khi nó đến trong vòng 0,12 s sau frame trước.

- [ ] **Step 1: Viết test lỗi.**
  - Gói `windows_capture` không có trong `.venv`. Đưa module giả vào `sys.modules["windows_capture"]` bằng `monkeypatch.setitem`, với lớp `WindowsCapture(**kw)` có:
    - `event(fn)`: ghi lại `on_frame_arrived` / `on_closed` theo `fn.__name__`, trả `fn`.
    - `start_free_threaded()`: trả một đối tượng có `stop()`.
  - Desktop giả: `geometry(target)` trả `("ready", (0, 0, 4, 2))`, `covered(target, g)` trả `()`.
  - Frame giả: `width=4, height=2, frame_buffer` là `numpy.full((2, 4, 4), value, numpy.uint8)`.

```python
def test_the_last_frame_of_a_burst_is_kept(monkeypatch):
    session, fire = _session(monkeypatch)          # helper: builds Session with the fakes, returns the frame callback
    fire(value=10)
    fire(value=20)                                 # arrives < 0.12 s later (text still typing)
    fire(value=30)                                 # the final frame; the screen is still afterwards
    info, pixels = session.read(0.0, 0.0)
    assert info["status"] == "ready"
    assert pixels[:4] == bytes([30, 30, 30, 30])
```

- [ ] **Step 2: Chạy test, thấy nó thất bại.**
  Chạy: `../.venv/Scripts/python.exe -m pytest tests/test_wgc_session.py -q`
  Kỳ vọng: FAIL, pixel đầu là `10`.

- [ ] **Step 3: Sửa `on_frame_arrived`.** Mỗi frame đúng kích thước đều được lưu (bỏ điều kiện `now - self._frame[1] < 0.12`). Thêm một dòng chú thích: WGC chỉ gửi frame khi màn hình đổi, nên frame cuối không bao giờ được bỏ.

- [ ] **Step 4: Chạy test file này và `tests/test_capture_session.py`.** Kỳ vọng: PASS.

- [ ] **Step 5: Commit.**
```bash
git add windows/app/wgc_worker.py windows/tests/test_wgc_session.py
git commit -m "fix(windows): never drop the last captured frame"
```

### Task 2: Không reset Live khi trạng thái nguồn dao động; hết bị chặn thì đọc bằng snapshot

**Files:**
- Modify: `windows/app/gui/source_picker.py` (`SelectedCapture._receive`, `_poll_frame`, `read_once`)
- Modify: `windows/app/main.py` (`_selected_geometry_changed`, `_start_selected_live`, khoảng dòng 968–1118)
- Test: `windows/tests/test_app.py` (sửa `test_selected_monitor_live_survives_cancel_then_pauses_and_resumes`, thêm test mới); `FakeCaptureBackend` thêm `snapshot(source_id)` và đếm số lần gọi.

**Interfaces:**
- Produces:
  - `SelectedCapture.frame` giữ frame hợp lệ cuối cùng; chỉ thành `None` khi `status == "expired"` hoặc khi đổi nguồn.
  - `SelectedCapture.frame_changed` chỉ phát khi: đổi `geometry_revision`, frame chuyển từ không có sang có, hoặc `status` đổi giữa nhóm có-thể-đọc (`ready`, `waiting`) và nhóm không-đọc-được (`paused`, `blocked`, `expired`).
  - `ScreenTransApp._live_key: tuple[str, int, int] | None` = `(frame.source_id, frame.geometry_revision, capture.revision)` lúc Live khởi động.

- [ ] **Step 1: Viết test lỗi trong `test_app.py`.**

```python
def test_waiting_status_never_restarts_live(qtbot, tmp_path):
    # start selected Live on the monitor source as in test_selected_monitor_live_survives_cancel_...
    original = app.live
    backend.frame_state = "waiting"; source._poll_frame()
    backend.frame_state = "ready"; source._poll_frame()
    assert app.live is original and app.live.running and source.frame is not None

def test_minimized_source_pauses_the_same_live_and_resumes_it(qtbot, tmp_path):
    original = app.live
    backend.frame_state = "paused"; source._poll_frame()
    assert app.live is original and app.live._frame_provider() is None   # Live pauses itself, never OCRs a stale image
    backend.frame_state = "ready"; source._poll_frame()
    qtbot.waitUntil(lambda: app.live._frame_provider() is not None)
    assert app.live is original

def test_unblocked_still_screen_reads_a_snapshot(qtbot, tmp_path):
    # monitor source, can_read -> False then True; backend.read returns ("waiting", None) from then on
    source.can_read = lambda s: False; source._poll_frame()
    source.can_read = lambda s: True; source._poll_frame()
    qtbot.waitUntil(lambda: backend.snapshots == 1 and source.status == "ready")
```

  Đổi đoạn cuối của `test_selected_monitor_live_survives_cancel_then_pauses_and_resumes`: sau `paused`, kỳ vọng `app.live is original` (thay cho `not app.live.running`).

- [ ] **Step 2: Chạy test, thấy chúng thất bại.**
  Chạy: `../.venv/Scripts/python.exe -m pytest tests/test_app.py -q -k "waiting_status or minimized_source or unblocked or survives_cancel"`
  Kỳ vọng: FAIL, vì `app.live` là đối tượng mới và không có snapshot nào.

- [ ] **Step 3: Sửa `SelectedCapture`.**
  - `_receive(status, frame)` giữ `self.frame` khi `frame is None` và `status != "expired"`. Chỉ phát `frame_changed` theo đúng luật ở Interfaces.
  - `_poll_frame`: khi `_fresh_after` khác 0 và `can_read` đã đúng trở lại, đọc bằng `self.backend.snapshot` nếu có (như `read_once` đang làm), và bật lại `_poll`.
  - `read_once` cũng bật lại `_poll` khi trước đó bị dừng vì blocked.

- [ ] **Step 4: Sửa `ScreenTransApp`.**
  - `_start_selected_live` ghi `_live_key`.
  - `frame_provider` trả `None` khi `source.status not in ("ready", "waiting")`, để Live tự tạm dừng qua `_follow_window`.
  - `_selected_geometry_changed` chỉ gọi `_start_selected_live` khi Live chưa chạy, hoặc khi `_live_key` khác giá trị hiện tại. Các trường hợp khác chỉ cập nhật thông báo trạng thái.

- [ ] **Step 5: Chạy toàn bộ `tests/test_app.py` và `tests/test_capture_session.py`.** Kỳ vọng: PASS.

- [ ] **Step 6: Commit.**
```bash
git add windows/app/gui/source_picker.py windows/app/main.py windows/tests/test_app.py
git commit -m "fix(windows): keep Live running across transient source states"
```

### Task 3: Worker nạp trước bộ dịch và OCR (job `prepare`, signal `stage`)

**Files:**
- Modify: `windows/app/gui/worker.py` (`Job.mode`, `CONTROL`, `TranslationWorker`: signal mới, nhánh `prepare` trong `_run`)
- Modify: `windows/app/factory.py` (`LazyCt2.warm_up`)
- Create: `windows/app/loading.py` (bốn chuỗi các bước)
- Test: `windows/tests/test_worker.py`

**Interfaces:**
- Produces:
  - `app.loading`:
    - `DOWNLOAD = "Đang tải model dịch… {done}/{total} MB"`
    - `MODEL = "Đang nạp model dịch…"`
    - `OCR = "Đang khởi động OCR…"`
    - `READY = "Sẵn sàng"`
    - `def download_text(done: int, total: int) -> str`, tính MB = byte / 1e6, làm tròn số nguyên.
  - `Job(mode="prepare", payload={"mode": "live" | "one_shot"})`. Đây là job điều khiển: không bị thay thế, chạy trước các job khác.
  - `TranslationWorker.stage = Signal(str)`: phát `MODEL`, rồi `OCR`, rồi `READY`. Phần tiến trình tải vẫn đi qua `progress` như hiện nay.
  - `TranslationWorker.prepared = Signal(str)`: phát tên chế độ khi xong. Nếu lỗi thì phát `job_failed(job.id, message)` như các job khác.
  - `LazyCt2.warm_up() -> None`: tải (gọi `progress`) và nạp `Ct2Translator`, gọi lần hai không làm gì.

- [ ] **Step 1: Viết test lỗi.**

```python
def test_prepare_loads_the_mode_translator_and_ocr_with_stages(qtbot, run_worker):
    # worker with mode context {"providers": {"live": "local"}}, translator = a fake with warm_up() counting calls
    stages = []; worker.stage.connect(stages.append)
    worker.submit(Job(1, "prepare", None, (0, 0), payload={"mode": "live"}))
    qtbot.waitUntil(lambda: stages and stages[-1] == loading.READY)
    assert stages == [loading.MODEL, loading.OCR, loading.READY] and fake.warmed == 1

def test_prepare_with_an_online_provider_downloads_nothing(qtbot, run_worker, tmp_path):
    # providers {"live": "gemini"} with a stored key; local translator is a LazyCt2 whose resolve is monkeypatched to record calls
    ...
    assert resolved == []          # Review Focus 3

def test_lazy_ct2_warm_up_downloads_once(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(factory, "resolve_model_dir", lambda *a: calls.append(1) or tmp_path)
    monkeypatch.setattr(factory, "Ct2Translator", lambda *a, **k: object())
    t = factory.LazyCt2(cfg, None, None); t.warm_up(); t.warm_up()
    assert calls == [1]

def test_download_text():
    assert loading.download_text(120_400_000, 300_000_000) == "Đang tải model dịch… 120/300 MB"
```

- [ ] **Step 2: Chạy test, thấy chúng thất bại.**
  Chạy: `../.venv/Scripts/python.exe -m pytest tests/test_worker.py -q -k "prepare or warm_up or download_text"`
  Kỳ vọng: FAIL, vì `prepare` chưa có và `app.loading` chưa tồn tại.

- [ ] **Step 3: Cài đặt.**
  - Nhánh `prepare` trong `_run`:
    - Phát `MODEL`, gọi `_select_mode_translator(mode)`, rồi gọi `warm_up()` của `self._pipeline.translator` nếu có. Với bộ dịch online, `warm_up` đó là của client online và không đụng tới `LazyCt2`.
    - Phát `OCR`, gọi `self._live_ocr.recognize` với ảnh trắng 32×32 khi mode là `"live"`, gọi `self._pipeline.ocr.recognize` khi là `"one_shot"`.
    - Phát `READY` và `prepared(mode)`.
  - Thêm `"prepare"` vào `Job.mode` và vào `CONTROL`.

- [ ] **Step 4: Chạy toàn bộ `tests/test_worker.py`.** Kỳ vọng: PASS.

- [ ] **Step 5: Commit.**
```bash
git add windows/app/loading.py windows/app/gui/worker.py windows/app/factory.py windows/tests/test_worker.py
git commit -m "feat(windows): worker prepares the mode's translator and OCR with stages"
```

### Task 4: Cửa sổ chính hiện tiến trình; bấm Live hoặc Dịch thì nạp trước

**Files:**
- Modify: `windows/app/main.py`:
  - nối `stage` / `prepared` trong `_connect`
  - `_on_progress` dùng `loading.download_text`
  - gửi `prepare` trong `_enable_selected_live`, `_read_selected_once` và sau khi chọn nguồn (`_selected_source_changed`)
  - `_window_state`
- Modify: `windows/app/gui/main_window.py`:
  - `MainWindowState` thêm `loading: tuple[int, int] | None` (đã tải, tổng; `(0, 0)` nghĩa là đang bận nhưng không rõ tiến độ)
  - một `QProgressBar` ngay dưới `status_label`, ẩn khi `loading is None`
- Test: `windows/tests/test_app.py`, `windows/tests/test_main_window.py`

**Interfaces:**
- Consumes: `TranslationWorker.stage`, `prepared`, `progress`, `job_failed`, và `Job("prepare", ...)` từ Task 3; `app.loading` từ Task 3.
- Produces: `ScreenTransApp._loading: tuple[int, int] | None`.

- [ ] **Step 1: Viết test lỗi.**

```python
def test_live_press_prepares_and_shows_stages_until_ready(qtbot, tmp_path):
    # selected source committed, worker fake records jobs
    app.toggle_live()
    assert any(j.mode == "prepare" and j.payload == {"mode": "live"} for j in factory.workers[0].jobs)
    factory.workers[0].progress.emit(120_400_000, 300_000_000)
    assert app.window.status_label.text() == "Đang tải model dịch… 120/300 MB"
    assert app.window.loading_bar.isVisible() and app.window.loading_bar.value() == 120
    factory.workers[0].stage.emit("Đang khởi động OCR…")
    assert app.window.loading_bar.maximum() == 0                     # busy, no total
    factory.workers[0].stage.emit("Sẵn sàng")
    assert not app.window.loading_bar.isVisible()

def test_a_failed_prepare_shows_the_error_and_retry(qtbot, tmp_path):       # Review Focus 4
    app.toggle_live()
    job = next(j for j in factory.workers[0].jobs if j.mode == "prepare")
    factory.workers[0].job_failed.emit(job.id, "mạng lỗi")
    assert "mạng lỗi" in app.window.status_label.text() and app.retry_action.isVisible()
    assert not app.window.loading_bar.isVisible()
```

  `test_main_window.py`: `MainWindowState(loading=(50, 100))` cho thanh tiến trình hiện ra, giá trị 50 trên tổng 100. `loading=None` thì thanh ẩn.

- [ ] **Step 2: Chạy test, thấy chúng thất bại.**
  Chạy: `../.venv/Scripts/python.exe -m pytest tests/test_app.py tests/test_main_window.py -q -k "prepare or loading"`
  Kỳ vọng: FAIL, vì chưa có job `prepare` và chưa có `loading_bar`.

- [ ] **Step 3: Cài đặt.**
  - `_loading` đặt `(done, total)` khi có `progress`, `(0, 0)` khi có `stage` khác `READY`, `None` khi `READY` hoặc lỗi.
  - Trạng thái hiện trên `status_action` và `status_label` qua `refresh_window`.
  - Lỗi của job `prepare` đặt `self.error`, gọi `_on_failed`, nên "Thử lại" hiện ra.
  - Live đã bật trong lúc tải thì để nguyên. Job OCR và job dịch của Live đã chờ sẵn trong worker và tự chạy khi xong.

- [ ] **Step 4: Chạy toàn bộ test Windows.**
  Chạy: `../.venv/Scripts/python.exe -m pytest tests -q`
  Kỳ vọng: PASS. `test_live_always_uses_the_readable_style` vẫn còn ở phần này; Phần 2 sẽ sửa nó.

- [ ] **Step 5: Commit.**
```bash
git add windows/app/main.py windows/app/gui/main_window.py windows/tests/test_app.py windows/tests/test_main_window.py
git commit -m "feat(windows): prepare on Live/translate press and show loading progress"
```

### Task 5: Android cho biết đang tải bước nào (đồng bộ)

**Files:**
- Modify: `android/app-core/src/main/kotlin/dev/screentrans/core/TranslationEngine.kt` (`EngineState.Loading`, `start()`, `reload()`)
- Create: `android/app-core/src/main/kotlin/dev/screentrans/core/Loading.kt` (bốn chuỗi, giống `app.loading`)
- Modify: `android/app/src/main/kotlin/dev/screentrans/Controller.kt` (nhánh `EngineState.Loading` ở khoảng dòng 431; `startLive()`)
- Test: `android/app-core/src/test/kotlin/dev/screentrans/core/TranslationEngineTest.kt`

**Interfaces:**
- Produces:
  - `data class Loading(val stage: String) : EngineState`, thay cho `data object Loading`.
  - Thứ tự `stage`:
    - `Loading.MODEL` trước `factory()`
    - `Loading.OCR` trước `warmUp()`
    - sau đó là `Ready`
  - `object LoadingText { const val MODEL = "Đang nạp model dịch…"; const val OCR = "Đang khởi động OCR…"; const val READY = "Sẵn sàng"; fun download(done: Long, total: Long): String }`.

- [ ] **Step 1: Viết test lỗi.**

```kotlin
@Test
fun `start reports model then ocr stage then ready`() = runTest {
    val seen = mutableListOf<EngineState>()
    // engine with a factory and warmUp that each suspend on a gate, collecting engine.state into `seen`
    assertEquals(listOf(EngineState.Loading(LoadingText.MODEL), EngineState.Loading(LoadingText.OCR), EngineState.Ready), seen)
}

@Test
fun `download text matches windows`() {
    assertEquals("Đang tải model dịch… 120/300 MB", LoadingText.download(120_400_000, 300_000_000))
}
```

- [ ] **Step 2: Chạy test, thấy chúng thất bại.**
  Chạy: `./gradlew :app-core:test --tests "*TranslationEngineTest*"`
  Kỳ vọng: lỗi biên dịch, vì `LoadingText` chưa có.

- [ ] **Step 3: Cài đặt.**
  - Sửa các chỗ `when` đang khớp `EngineState.Loading ->` thành `is EngineState.Loading ->`.
  - `Controller` hiện `s.stage` trên thẻ, như cách hiện "Đang tải model…" ngày nay.
  - `startLive()` khi state là `Loading` mở thẻ trạng thái với `stage`, và gỡ thẻ khi state thành `Ready` (theo dõi `engine.state` trong scope của Controller).

- [ ] **Step 4: Chạy test và build.**
  Chạy: `./gradlew :app-core:test :app:assembleDebug`
  Kỳ vọng: BUILD SUCCESSFUL.

- [ ] **Step 5: Commit và đẩy.**
```bash
git add android/app-core android/app/src/main/kotlin/dev/screentrans/Controller.kt
git commit -m "feat(android): show the loading stage on Live/translate press"
git push origin main
```
