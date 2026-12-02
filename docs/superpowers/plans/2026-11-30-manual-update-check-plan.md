# Manual Update Check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a manual "Check for update" button to the ScreenTrans UI (Windows main window + tray, Android dashboard) that, when pressed, checks the latest published stable release and shows the update prompt if a newer version exists.

**Architecture:** Reuse the existing update state machine (`UpdateState`: idle → available → downloading → ready), dialog (`UpdateDialog` confirm/defer), and checker (`check_for_update` / `UpdateChecker`). A manual trigger bypasses the 24h auto-check throttle and feeds the found update back into the existing flow.

**Tech Stack:** Python/PySide6 (Windows tray + Qt window), Kotlin/PySide6→Android Views + coroutines (UpdateCenter, UpdateFlow, UpdateDialog).

**Spec:** `docs/superpowers/specs/2026-11-30-manual-update-check-design.md`

## Global Constraints

- Manual check must bypass the 24h throttle (`should_check` / `shouldCheck`); auto-check behavior must stay unchanged otherwise.
- `dev` builds never check (Windows `BUILD_VERSION == "dev"`, Android `signed == false || version == "dev"`).
- Only published stable releases with the right asset can update (existing guards).
- Manual check that finds nothing → inform user (notify / toast), no prompt.
- Manual check that finds an update → same prompt flow as auto-found (defer writes deferred version).

## Review Focus

- Manual click while phase == idle must run a check and open the prompt on found (not silently no-op).
- Auto-check throttle must not be consumed by manual checks (and vice versa).
- Android: dashboard button must be tappable while phase == idle (visibility gate must go).

---

### Task 1: Windows — manual check trigger

**Files:**
- Modify: `windows/app/main.py` (`TrayApp._render_update`, `TrayApp._on_update_clicked`, add `TrayApp._check_now`)

**Interfaces:**
- Consumes: `TrayApp.update`, `TrayApp._update` (`UpdateState`), `check_for_update(BUILD_VERSION)`, signals `update_found` / `update_failed`.
- Produces: `TrayApp._check_now() -> None` usable as the idle-phase click handler.

- [ ] **Step 1: Write the failing test**

Existing pure-logic tests in `windows/tests/test_update.py` cover `check_for_update`/`should_check`/`UpdateState` — no new pure logic here; the change is tray wiring. Add/adjust only if a pure seam exists (it does not for the click handler) → verification is compile + existing suite.

- [ ] **Step 2: Run test to verify it fails** — N/A (no pure seam); run existing `windows/tests/test_update.py` as regression baseline.

- [ ] **Step 3: Implement**

```python
def _check_now(self) -> None:
    def run() -> None:
        info = check_for_update(BUILD_VERSION)
        if info is not None:
            self.update_found.emit(info)
        else:
            self.notify("Bản cập nhật mới nhất đã sẵn sàng.")  # inform: up to date
    threading.Thread(target=run, name="update-check-manual", daemon=True).start()

def _on_update_clicked(self) -> None:
    if self._update.phase == "available" and self._update.info is not None:
        self._start_download(self._update.info)
    elif self._update.can_apply:
        self._apply_update()
    else:
        self._check_now()
```

- [ ] **Step 4: Make `_render_update` show a manual-check label when idle**

phase `idle` → `text = "Kiểm tra cập nhật"` (nút + tray hiện hữu).

- [ ] **Step 5: Run tests / verify**

`python -m py_compile windows/app/main.py windows/app/gui/main_window.py` + `python -m pytest windows/tests/test_update.py -q`.

- [ ] **Step 6: Commit**

### Task 2: Android — manual check via UpdateCenter + dashboard button

**Files:**
- Modify: `android/app/src/main/kotlin/dev/screentrans/UpdateCenter.kt` (add `checkNow`), `android/app/src/main/kotlin/dev/screentrans/SettingsScreens.kt` (`showUpdate`), `android/app/src/main/kotlin/dev/screentrans/MainActivity.kt` (dashboard button visibility/text)

**Interfaces:**
- Consumes: `UpdateCenter.flow` (`UpdateFlow`), `UpdateChecker.check(current)`, `UpdateInfo`.
- Produces: `UpdateCenter.checkNow(context, scope, onFound: (UpdateInfo) -> Unit)`.

- [ ] **Step 1: Write the failing test** — `android/app-core/src/test/.../UpdateCenterTest`? (check if exists; UpdateCenter needs Context → likely no unit test seam). Note: no Android SDK in env → compile-level verification only.

- [ ] **Step 2: Run test to verify it fails** — N/A without SDK.

- [ ] **Step 3: Implement `UpdateCenter.checkNow`** (bypass throttle, keep signed/dev gate, call `flow.onFound(info)` then `onFound(info)`).

- [ ] **Step 4: Rework `SettingsScreens.showUpdate`** — phase in (available, ready, downloading) → existing UI; else → `UpdateCenter.checkNow(..., onFound = { info -> showConfirmDialog(info) })`.

- [ ] **Step 5: Dashboard update button** — always visible; idle → manual check path.

- [ ] **Step 6: Verify** — no Android SDK here; static consistency + note.

- [ ] **Step 7: Commit**

### Task 3: Final verification & report

- [ ] Re-run relevant checks (py_compile; pytest update tests), review diffs on both platforms, report status.

- [ ] **Step: Commit**
