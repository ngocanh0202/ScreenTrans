# Design: Manual "Check for update" button (Windows + Android)

- Date: 2026-11-30
- Status: approved (approach: Hướng A)
- Source: user request after v0.6.0 release — "thêm button check update trên app window (windows) và android. Khi bấm vào sẽ check release mới nhất rồi hiện thông báo lên muốn người dùng update hay không"

## Intent / Why

Sau release v0.6.0 không có thông báo cập nhật (đã điều tra: version compare đúng, release đúng, nhưng check lúc đó bị throttle 24h / silent-fail), user yêu cầu **một nút bấm thủ công** để kiểm tra release mới nhất và được thông báo để update.

## Goals / Non-goals / Anti-goals

- Goals: nút "Kiểm tra cập nhật" trên Windows (main window + hành vi tray) và Android (dashboard); bấm → check → nếu có bản mới → hiện prompt update (Cập nhật ngay / Để sau); không có bản mới → inform.
- Non-goals: thay đổi download/apply logic, thay đổi release pipeline, UI redesign các màn hình khác.
- Anti-goals: không làm mất hành vi auto-check throttle 24h; không mở rộng scope sang iOS/web.

## Constraints

- Reuse `UpdateState` (idle/available/downloading/ready), `UpdateDialog`, `UpdateChecker`, `UpdateFlow`.
- Windows check chạy worker thread; Android check chạy coroutine IO dispatcher.
- Manual check phải bypass throttle hiện tại.

## Approaches considered

- **A (chosen)**: bật nút có sẵn (main window/tray/dashboard) thành lúc nào cũng hiện và hành vi click = manual check khi idle; khi available/ready thì hành vi cũ (download/apply).
- B: nút riêng biệt — rejected (tái dùng tốt hơn, ít code).
- C: chỉ 1 platform — rejected (user yêu cầu cả hai).

## The design (how it gets built)

### Windows
- `TrayApp._render_update`: phase `idle` → text = `"Kiểm tra cập nhật"` (thay cho None) → nút + tray hiện hữu.
- `TrayApp._on_update_clicked`: phase `available` → `_start_download(info)`; phase `ready`/`can_apply` → `_apply_update()`; còn lại → `_check_now()`.
- `TrayApp._check_now()`: thread → `check_for_update(BUILD_VERSION)` → info != None → emit `update_found` (dialog tự mở qua `_on_update_found`) ; info == None → notify.

### Android
- `UpdateCenter.checkNow(context, scope, onFound: (UpdateInfo) -> Unit)`: gate signed/dev như check thường; coroutine IO → `UpdateChecker.check` → `flow.onFound` + gọi `onFound` (nếu có info).
- `SettingsScreens.showUpdate()`: nếu phase trong (available, ready, downloading) → logic hiện tại (dialog/install panel); ngược lại → `UpdateCenter.checkNow(..., onFound = { info -> showConfirmDialog(info) })`.
- Dashboard button `update`: bỏ gate ẩn/hiện (luôn VISIBLE), text khi idle = "Cập nhật".

## What's left to the builder

- Windows: sửa `_render_update`, `_on_update_clicked`, thêm `_check_now` (windows/app/main.py, windows/app/gui/main_window.py nếu cần).
- Android: thêm `UpdateCenter.checkNow`, sửa `SettingsScreens.showUpdate`, sửa visibility/text của dashboard update button (MainActivity.kt, SettingsScreens.kt).
- Verify: py_compile windows gui/main.py + main_window.py; không chạy được GUI test do thiếu PySide6; Android không chạy được Gradle (thiếu SDK).
