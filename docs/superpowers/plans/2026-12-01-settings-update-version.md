# Settings Update Button + Header Version Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the update button to the bottom of Settings (Windows + Android), remove it from main screen + Windows tray, add small current version on the right of the `ScreenTrans` header, keep update logic identical, report app-icon findings. Release nothing in this task.

**Architecture:** Reuse existing `_on_update_clicked` (Windows) / `UpdateCenter.checkNow` + `UpdateDialog` (Android) + `UpdateState`/`UpdateFlow`. Only relocate the trigger + add a version label. No change to update state machine, download/apply, release pipeline, throttle, dev/unsigned gates.

**Tech Stack:** Python/PySide6 (Windows `MainWindow` + `SettingsDialog` + `TrayApp`), Kotlin Android (`MainActivity`, `SettingsScreens`, `SettingsPanel`, `UpdateCenter`, `BuildInfo`).

**Spec:** `docs/superpowers/specs/2026-12-01-settings-update-version-design.md`

## Global Constraints

- `_on_update_clicked` (Windows) and `showUpdate` (Android) bodies unchanged; manual check `_check_now`/`checkNow` unchanged; bypass 24h; nothing-found inform; defer unchanged; auto-check throttle untouched; dev/unsigned never check.
- Update button label/state still reflects `UpdateState`/`UpdateFlow`: idle `Kiểm tra cập nhật` (Windows) / `Cập nhật` (Android); `Có bản mới…Tải`; `Đang tải…%`; `Cập nhật & khởi đổng lại` / install; enabled rules unchanged.
- Header version = `BUILD_VERSION` (Windows) / `BuildInfo.version` (Android); `dev`/unknown → `dev`; small + muted; right-aligned; header title unchanged otherwise.
- App icon unchanged.
- CI green (`pytest -m "not local"`, Android unit + `:app:compileDebugKotlin`, `release`).

## Review Focus

- idle (no update) → manual check still works from Settings bottom; nothing-found informs; found opens update dialog; auto-check state reflected; `_render_update`/`renderUpdate` re-render only Settings update entry; dev/unsigned no-op; no update button left on main/tray/dashboard; version label shows real version not blank; header not broken at small width.

---

### Task 1: Windows — move update button to Settings bottom

**Files:**
- Modify: `windows/app/gui/main_window.py` (`update_button` removal, `show_update`, header `title` row + version `version_label`, `BUILD_VERSION`)
- Modify: `windows/app/main.py` (`_build_tray` remove `update_action`; `_render_update`; `open_settings` wiring)
- Modify: `windows/app/gui/settings_dialog.py` (`update_button`, `update_clicked` signal, `set_update`, bottom layout, `update_text`)
- Test: `windows/tests/test_app.py`, `windows/tests/test_update.py`

**Interfaces:**
- Consumes: `TrayApp._on_update_clicked`, `TrayApp._update` (`UpdateState`), `app.build_info.BUILD_VERSION`.
- Produces: `SettingsDialog.update_clicked: Signal`, `SettingsDialog.set_update(text: str | None)`, `SettingsDialog.update_button`; `MainWindow.version_label`, header row; `MainWindow.show_update(text)` retained no-op-or-forwarding for compatibility; `MainWindow.update_clicked` retained. `_render_update` calls `window.set_update` (main update wiring) instead of `window.show_update`; `self._refresh_settings_update()`.

- [ ] **Step 1: Write failing tests** — `test_no_update_button_on_main_screen`, `test_update_button_at_bottom_of_settings`, `test_settings_update_clicked_calls_on_update_clicked`, `test_header_shows_version`, `test_no_tray_update_action`, update idle/available/downloading render onto settings, `_on_update_clicked` behavior unchanged.
- [ ] **Step 2: Run tests → FAIL.**
- [ ] **Step 3: Implement** `SettingsDialog.update_clicked` + bottom `update_button` + `set_update`; remove `main_window.update_button`; hide `show_update`; remove `update_action`; `_render_update` → `_refresh_settings_update()`; header row `title` + `version_label`; connect `update_clicked` in `open_settings`.
- [ ] **Step 4: Run tests → PASS; `python -m py_compile`.**
- [ ] **Step 5: Commit.**

### Task 2: Android — move update to bottom of Settings + header version

**Files:**
- Modify: `android/app/src/main/kotlin/dev/screentrans/MainActivity.kt` (remove dashboard `update`; header row + version)
- Modify: `android/app/src/main/kotlin/dev/screentrans/SettingsScreens.kt` (`updateTiles` always one; `renderUpdate`; `showUpdate` unchanged)
- Modify: `android/app/src/main/kotlin/dev/screentrans/ui/SettingsPanel.kt` (render update tile at bottom) [if needed]
- Test: `android/app-core/src/test/...`, `android/app/src/test...` (`LayoutTest`, `PanelStateTest`, `Update*`)

**Interfaces:**
- Consumes: `UpdateCenter.flow`, `UpdateCenter.buildInfo(context).version`, `UpdateCenter.checkNow`, `UpdateDialog`, `UpdatePanel`.
- Produces: `SettingsScreens.updateTiles()` always returns single `PanelTile("⬆", …, ::showUpdate)` at end; header version `TextView`; `MainActivity.update` removed; `renderUpdate()` no-op for dashboard.

- [ ] **Step 1: Write failing tests** — no dashboard update on main; settings has update tile when idle; `showUpdate` idle→`checkNow`→toast/dialog unchanged; header version.
- [ ] **Step 2: Run → FAIL.** (Android local has no SDK; compile-level + CI.)
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `./gradlew :app-core:test :app:compileDebugKotlin` (CI); locally static check.**
- [ ] **Step 5: Commit.**

### Task 3: App-icon check + docs + verification

- [ ] Report app-icon findings (Android no launcher icon; Windows rounded-square `T`; no `.ico`; `ic_outline_*` per-label; `002` outline spec unrelated) — no change.
- [ ] Update `AGENT.md`, `CHANGELOG.md`; keep design + plan.
- [ ] Run full Windows suite (`-m "not local"`); Android unit + compile; `py_compile`. Confirm no leftover update-on-main references.
- [ ] **Commit.**

## Self-review
- Spec coverage: placement both; remove main+tray; Android dashboard removal; Settings bottom; `_on_update_clicked`/`showUpdate` unchanged; manual check intact; version right header both; icon report. Gaps none.
- Review focus addressed via tests in Task 1/2.
- Consistency: `set_update`/`update_clicked` (Windows), `updateTiles`/`renderUpdate`/`showUpdate` (Android), `version_label`/`BUILD_VERSION` / `BuildInfo.version`.
