# Design: Update button → bottom of Settings; header version; app-icon check

- Date: 2026-12-01
- Status: proposed (awaiting approval)
- Builds on: `2026-11-30-manual-update-check-design.md` (manual check logic `_check_now` / `UpdateCenter.checkNow`, `UpdateState`, `UpdateDialog`, `UpdateFlow`, `UpdateCenter`, defer semantics, 24h auto-check untouched). Only the **button placement** changes.

## Intent / Why

Move the **update** button off the main screen to the **bottom of Settings** on both platforms, keep one place. Keep the manual-check + update flow identical. Add a small **current version** on the header. Check why the app icon is only a square/rectangle (no change).

## Goals

- One update entry: **Settings → bottom**. Manual check when idle; existing available/downloading/ready behavior otherwise. Windows + Android.
- Remove update button from main screen; **Windows: also remove tray menu item.**
- **Header:** `ScreenTrans` + small muted current **version** on the right. Windows `BUILD_VERSION`, Android `versionName`. `dev`/unknown → `dev`.
- App-icon check: report only.

## Non-goals

- No change to update check/download/apply logic, release pipeline, `UpdateState`, `UpdateDialog`, `UpdateFlow`, `UpdateCenter`, throttle.
- No change to app icons.
- No iOS/web.

## What's true today

- **Windows:** update button on main window (`main_window.update_button`) **and** tray (`update_action`); `_render_update` feeds both. Header `QLabel("🌐  ScreenTrans")`, `setWindowTitle("ScreenTrans")`. Settings = `SettingsDialog` via `_present(dialog, "settings", "⚙ Cài đặt", ...)`. Version `app.build_info.BUILD_VERSION`.
- **Android:** dashboard `update` button on main (`MainActivity`); `SettingsScreens.showUpdate` + `updateTiles()` (settings tile only when not idle). Header `dashboardLabel("ScreenTrans", 26f...)`. Version `BuildInfo.versionName` (`parseBuildInfo`), `build_info.json`. `UpdateCenter.buildInfo`.
- **App icon:** Android has **no launcher icon** (`res/mipmap-*` empty, no `android:icon`, no `ic_launcher`) → system-default square. Windows `app_icon()` = rounded square + `T`; PyInstaller `screentrans.spec` no `icon=`. `ic_outline_*` are per-label icons, not app icon. → "only square/rectangle" is accurate; report only.

## Design

### Windows
- `main_window`: hide/remove `update_button`; `show_update` no-op; stop `update_clicked` forwarding (keep signal for compat); `_render_update` no longer drives main-window button.
- `_build_tray`: remove `update_action`; `_render_update` no longer drives tray.
- Settings (`SettingsDialog` / settings page): add **update** button at bottom; `update_clicked` signal → `_on_update_clicked`; `_render_update` also refresh it. `_on_update_clicked` logic unchanged. 
- Header: title `🌐 ScreenTrans` + right-aligned small `QLabel` version (`BUILD_VERSION`).

### Android
- `MainActivity`: remove dashboard `update` button from `buildHome`; `update` refs; `renderUpdate` dashboard bits. Keep `maybeAskUpdate`/`UpdateCenter` auto-check + `showUpdate`.
- `SettingsScreens`: single always-visible update `PanelTile`/button at **bottom** → `showUpdate`; `updateTiles()` no longer hides when idle. `showUpdate` unchanged. 
- Header `dashboardLabel("ScreenTrans"...)` + right-aligned small version (`UpdateCenter.buildInfo(context).version`).
- `renderUpdate` refreshes settings entry.

### App icon
- No change; include findings in report.

## Approaches considered
- **A (chosen):** move placement only; reuse handlers. 
- B: keep button also on main; rejected (user wants not main).
- C: new update screen; rejected.

## Constraints
- `_on_update_clicked` / `showUpdate` unchanged; auto-check throttle + dev/unsigned gates intact. Update state intact. 
- Update button text/state still reflects `UpdateState` (idle "Kiểm tra cập nhật"/"Cập nhật", available, downloading, ready).
- Manual check informs "Bạn đang dùng phiên bản mới nhất." etc.

## Left to builder
- Exact bottom insertion point inside Windows Settings and Android Settings; small version label styling; test adjustments (`test_app`, `test_update`, Android `*Test`, `LayoutTest`, `PanelStateTest`, `PanelUpdate*`); docs/AGENT update; CI green.
