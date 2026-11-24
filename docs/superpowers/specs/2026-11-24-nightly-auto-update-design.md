# Auto-update kênh nightly cho ScreenTrans (Windows + Android) — thiết kế

Ngày: 2026-11-24. Trạng thái: chờ duyệt.

## Mục đích và lý do

Người dùng muốn app tự cập nhật khi có phiên bản mới, khỏi phải vào GitHub tải tay từng lần.
Quyết định đã chốt với người dùng:

- **Cả Windows và Android.**
- **Tải nền + 1 chạm cập nhật**: app tự kiểm tra và tải, người dùng chỉ bấm một nút để áp dụng.
- **Kênh `nightly`** (rolling pre-release theo commit main) — không chờ bản stable `v*`.
- Làm xong việc này mới tới tích hợp Hy-MT2 (project riêng, đã có verdict A/B 24–9).

## Goals / Non-goals / Anti-goals

**Goals**
- App biết nó đang ở commit nào và có bản nightly mới hơn không; kiểm tra lúc mở app + tối đa 1 lần/24h.
- Tải nền `ScreenTrans-windows.zip` / `ScreenTrans-android.apk` về máy, có tiến trình; lỗi tải → im lặng bỏ qua, app cũ nguyên vẹn.
- Windows: một nút "Cập nhật & khởi động lại" thay toàn bộ file app rồi mở lại app, giữ nguyên dữ liệu người dùng.
- Android: một nút "Cập nhật" mở system installer cài đè (người dùng xác nhận với hệ thống), `versionCode` tăng đơn điệu, cùng một keystore release ổn định.
- Toàn bộ logic mới có unit test (Python + Kotlin JVM), không phá test hiện có.

**Non-goals**
- Kênh stable `v*`, delta/incremental update, cập nhật model (đã có sẵn cơ chế manifest riêng).
- Cập nhật im lặng không cần người dùng (Android không cho phép; Windows vẫn hỏi 1 chạm).
- Tự động rollback về bản cũ (chỉ cam kết: bản cũ không bị động vào cho tới khi thay file thành công).

**Anti-goals (thất bại nếu xảy ra)**
- Mất dữ liệu người dùng (config, hồ sơ game, glossary, translations/corrections.jsonl, model đã tải).
- App không khởi động được sau cập nhật, hoặc Android từ chối cài vì lệch chữ ký / versionCode.
- Kiểm tra update làm chậm khởi động app hoặc vượt rate limit GitHub (60 req/giờ/IP ẩn danh).

## Ràng buộc hiện có (đã khảo sát)

- `.github/scripts/publish-nightly.sh`: tag `nightly` trỏ commit mới nhất trên main, assets
  `ScreenTrans-windows.zip` (zip thư mục `ScreenTrans/` chứa `ScreenTrans.exe` + `_internal`)
  và `ScreenTrans-android.apk`. API `repos/ngocanh0202/ScreenTrans/git/refs/tags/nightly` trả `object.sha`.
  **Builder check #1:** hai workflow path-filtered tự di chuyển cùng tag → commit chỉ-Windows làm Android thấy
  "bản mới" nhưng APK cũ, run xong trễ kéo tag lùi. Quyết định: **tách tag theo nền tảng**
  (`nightly-windows`, `nightly-android`; `publish-nightly.sh` nhận tên tag tham số) + **chống run trễ**:
  trước khi publish, `git fetch` và bỏ qua nếu `origin/main != $GITHUB_SHA` (run mới hơn sẽ publish).
  Mỗi app so SHA với tag của nền tảng mình.
- Windows: `windows/app/__init__.py` có `__version__ = "0.1.0"` tĩnh; chưa có commit stamp.
  App là thư mục giải nén do người dùng đặt ở đâu tùy ý (phải ghi được vào chính thư mục đó khi thay file).
- Android: `versionCode = 1`, `versionName = "0.1.0"` tĩnh trong `android/app/build.gradle.kts`;
  `signingConfigs.release` đọc 4 biến môi trường `ANDROID_KEYSTORE_*`, fallback debug key của từng runner
  (mỗi lần một khóa → cài đè sẽ lỗi chữ ký nếu không chốt keystore).
- `build-android.yml` job `apk` build `assembleRelease` rồi đăng nightly; `build-windows.yml` job `exe`
  có bước self-test exe đóng gói.
- Android đã có FileProvider (`${applicationId}.fileprovider`, `res/xml/file_paths.xml`) dùng cho
  chia sẻ JSONL — tái sử dụng được cho APK (file trong `filesDir`).
- Dữ liệu người dùng: Windows `%LOCALAPPDATA%/ScreenTrans` (ngoài thư mục cài app);
  Android `filesDir` (hệ thống giữ khi cài đè cùng chữ ký).

## Phương án đã chọn: A — GitHub nightly + so sánh commit SHA

- **B — manifest `app-update.json` trên HF**: thêm bước publish nơi khác, download vẫn quay lại GitHub → bỏ.
- **C — framework (Squirrel/WinSparkle)**: nặng, phải đổi pipeline → bỏ.

## Thiết kế

### 1. CI đóng dấu build

**Windows** (`build-windows.yml`, job `exe`, trước bước PyInstaller):
- Ghi `windows/app/_build.py`: `BUILD_SHA = "<GITHUB_SHA>"` (file mới, gitignore nó; fallback trong
  `windows/app/build_info.py`: khi `_build.py` không tồn tại → `BUILD_SHA = "dev"`).
- Không đổi `__version__`; version hiển thị trong UI = `0.1.0+nightly.<sha7>` khi có stamp.

**Android** (`build-android.yml`, job `apk`, trước "Build APK"):
- Ghi `android/app/src/main/assets/build_info.json`: `{"sha": "<GITHUB_SHA>", "build": <run_number>}`
  (gitignore file này; bản dev local không có → coi như `"dev"`).
- `./gradlew :app:assembleRelease -PversionCode=$RUN_NUMBER -PversionName=nightly-<sha7>`
  với `build.gradle.kts`: `versionCode = providers.gradleProperty("versionCode").orElse("1").toInt()`,
  `versionName = providers.gradleProperty("versionName").orElse("0.1.0")`.
  `run_number` tăng đơn điệu theo workflow → cài đè được; bản dev local vẫn `1/0.1.0`.

### 2. Kiểm tra bản mới (shared logic, mỗi nền tảng một port)

- Đọc `https://api.github.com/repos/ngocanh0202/ScreenTrans/git/refs/tags/nightly-windows`
  (Android: `nightly-android`)
  (timeout 10 s, User-Agent `ScreenTrans`). `object.sha` khác `BUILD_SHA` → có bản mới.
- `BUILD_SHA == "dev"` (build local) → bỏ qua kiểm tra. Lỗi mạng/HTTP → im lặng, thử lại lần sau.
- Chạy lúc khởi động (nền, không chặn UI) và nhớ `last_check` để không kiểm tra quá 1 lần/24h
  (Windows: trong `config`/file nhỏ dưới data_dir; Android: `SharedPreferences`).
- Kết quả trả về gồm: `update_available: bool`, `sha`, `asset_url` (lấy từ
  `repos/.../releases/tags/nightly-<platform>` → assets theo đúng tên file nền tảng,
  kèm `size` + `digest` nếu có).

### 3. Tải nền

- Chỉ tải khi phát hiện bản mới; thư mục riêng: Windows `data_dir/update/`, Android `filesDir/update/`.
- Ghi `.part` rồi đổi tên khi xong; hiển thị % theo `size` của asset; hủy/khởi động lại app thì tải lại.
- Kiểm chứng: nếu asset có `digest` (sha256) thì so khớp; Windows thêm `ZipFile.testzip()`;
  Android kiểm file đọc được và magic `PK` (APK là zip). Sai → xóa `.part`, báo lỗi nhỏ, không đổi trạng thái app.
- Nút cập nhật chỉ bật khi file đã tải xong và kiểm chứng xong.

### 4. Áp dụng — Windows (đổi thư mục có backup, KHÔNG `robocopy /MIR`)

**Builder check #3:** `/MIR` xóa mọi file lạ trong thư mục cài (người dùng có thể đặt dữ liệu/staging vào đó).
Thay bằng đổi thư mục có backup:

1. Giải nén zip vào `data_dir/update/app/ScreenTrans/` (xóa thư mục staging cũ trước).
2. **Guards** (không đạt → báo lỗi, dừng): thư mục cài app (cha của `sys.executable`) phải chứa
   `ScreenTrans.exe`; `data_dir` không được nằm trong thư mục cài app (staging cũng vậy);
   thư mục cài phải ghi được (tạo file thử rồi xóa).
3. Sinh `data_dir/update/apply.cmd`:
   - chờ PID của exe hiện tại thoát (`tasklist` vòng lặp, tối đa 60 s);
   - `move "<install>" "<install>.old-<sha7>"` (bản cũ giữ nguyên để quay lại/xem file cá nhân);
   - `move "<staging>\ScreenTrans" "<install>"`;
   - `start "" "<install>\ScreenTrans.exe"`; xóa chính `apply.cmd`.
   Nếu bước move đầu thành công mà bước sau lỗi: `move "<install>.old-<sha7>" "<install>"` để khôi phục,
   ghi `update-error.txt`.
4. App gọi `apply.cmd` rồi thoát (không phải restart máy). Self-test exe mới vẫn do CI đảm bảo.
5. `.old-<sha7>` giữ một bản duy nhất (xóa bản `.old` cũ hơn khi cập nhật lần sau); lần khởi động đầu
  nếu đọc được `update-error.txt` → hiển thị hướng dẫn tải tay.

### 5. Áp dụng — Android

1. Manifest: thêm `uses-permission android.permission.REQUEST_INSTALL_PACKAGES`.
2. Khi bấm "Cập nhật": nếu `context.packageManager.canRequestPackageInstalls()` == false → mở
   `Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES` kèm giải thích, người dùng bật rồi quay lại bấm tiếp.
3. `FileProvider.getUriForFile(context, "${applicationId}.fileprovider", filesDir/update/ScreenTrans-android.apk)`,
  `Intent(ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")`
  + `FLAG_GRANT_READ_URI_PERMISSION` + `FLAG_ACTIVITY_NEW_TASK` → system installer (người dùng xác nhận).
4. Điều kiện tiên quyết (ghi trong runbook): APK phải cùng keystore release ổn định và `versionCode`
  lớn hơn bản đang cài; bản stable-signed đầu tiên người dùng cài tay một lần (kèm backup/restore ở §7).
5. **Cổng "signed":** `build_info.json` có `"signed": true/false` (CI set true khi `ANDROID_KEYSTORE_PATH`
  tồn tại). App chỉ hiện đề nghị cập nhật khi build hiện tại `signed=true` — bản debug-key không được mở
  luồng cập nhật (tránh hứa một cập nhật không cài đè được). CI **không** chặn publish nightly khi thiếu
  secrets (không phá kênh hiện có), chỉ in cảnh báo lớn trong log.

### 6. UI

- **Windows**: dòng trạng thái/nhỏ trong cửa sổ chính + mục tray: "Có bản mới <sha7> — Tải cập nhật"
  → đang tải % → "Cập nhật & khởi động lại". Không popup chặn.
- **Android**: tile ⚙ "⬆ Cập nhật: <sha7>" (chỉ hiện khi có bản mới) + dòng nhỏ trên MainActivity;
  màn hình nhỏ hiển thị % tải và nút "Cập nhật" khi xong.
- Cả hai: không hiện gì khi chưa có bản mới hoặc bản dev.

### 7. Backup/restore Android (bắt buộc trước khi đổi chữ ký)

**Người dùng đã chọn: backup/restore tự động, không cài lại sạch mất dữ liệu.**

- Vị trí UI: màn hình ⚙ → 📊 Dữ liệu thêm 2 nút **"Sao lưu…"** / **"Khôi phục…"**.
- **Sao lưu:** `ACTION_CREATE_DOCUMENT` (SAF) tên gợi ý `screentrans-backup-<yyyyMMdd-HHmm>.zip`;
  zip gồm, theo đường dẫn tương đối: `profiles/`, `glossary/`, `translations.jsonl`, `corrections.jsonl`,
  `llm/` (cấu hình engine, **không** gồm secret), và `shared_prefs/screentrans.xml` (đọc từ
  `<data>/shared_prefs` qua `context.getSharedPreferences` path hoặc `File(context.filesDir.parent, "shared_prefs/screentrans.xml")`).
  **Không** kèm `model/` (có lại từ assets) và `models/` (tải lại được qua 🧠 Model — giữ zip nhỏ).
  **Không thể** sao lưu khóa LLM trong Android Keystore (không export được): ghi rõ trong runbook,
  người dùng nhập lại key sau khi cài lại.
- **Khôi phục:** `ACTION_OPEN_DOCUMENT` chọn zip; kiểm cấu trúc hợp lệ (có `shared_prefs/screentrans.xml`
  hoặc `profiles/`); chống zip-slip khi giải nén (tên entry chuẩn hóa, chặn `..`/đường dẫn tuyệt đối);
  ghi vào `filesDir` + `shared_prefs` rồi yêu cầu mở lại app (khôi phục xong mới đọc lại profile/prefs).
- Core zip/validate đặt ở app-core (JVM, test được bằng file tạm); SAF chỉ ở lớp UI.

### 8. Runbook keystore + chuyển chữ ký (người dùng làm 1 lần)

1. `keytool -genkeypair -v -keystore screentrans.keystore -alias screentrans -keyalg RSA -keysize 2048 -validity 10000`.
2. base64 file keystore → secrets repo: `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`,
   `ANDROID_KEY_ALIAS=screentrans`, `ANDROID_KEY_PASSWORD`.
3. Trên điện thoại: 📊 Dữ liệu → **Sao lưu** (chọn nơi lưu zip) → gỡ app bản debug-key → cài tay APK nightly
   được ký bằng keystore này → **Khôi phục** từ zip → nhập lại khóa LLM nếu có. Từ đó về sau cập nhật tự động
   cài đè, dữ liệu giữ nguyên.

### 9. Test plan

- Python (`windows/tests/test_update.py`): parse ref/release JSON, `dev` bỏ qua, sha khác → có bản mới,
  lỗi mạng → không crash; chọn đúng asset + digest; `testzip` fail → xóa file; nội dung `apply.cmd`
  đúng đường dẫn/PID/move backup/khôi phục khi lỗi; guards (thiếu exe, data_dir trong install dir);
  không chạy `apply.cmd` thật trong test.
- Kotlin app-core (`UpdateCheckerTest`): cùng bộ case parse/so sánh; `Prefs` throttle 24h bằng fake clock;
  cổng `signed=false` không đề nghị cập nhật. `BackupTest`: zip round-trip đủ file, chống zip-slip,
  từ chối zip không đúng cấu trúc.
- CI: build-windows self-test exe vẫn xanh; build-android chạy unit tests + `assembleRelease`
  với `-PversionCode/-PversionName` thật; publish đúng tag theo nền tảng, bỏ qua khi SHA lệch head.
- Tay (checklist): nightly giả vờ cũ (đổi BUILD_SHA) → phát hiện bản mới, tải, cập nhật, app mở lại
  đúng SHA mới, dữ liệu nguyên; Android: backup → gỡ → cài stable-signed → restore đủ dữ liệu →
  cập nhật đè bản mới hơn giữ dữ liệu.

## Còn để builder quyết định

- Vị trí chính xác các hàm/module (`windows/app/update.py`, `app-core/.../update/UpdateChecker.kt`),
  widget UI cụ thể theo style hiện có, cách truyền `sys.executable`/frozen check (`getattr(sys, "frozen", False)`).
- Có dùng `digest` của assets API khi trường này vắng mặt thì chỉ `testzip`/magic `PK`.
- Throttle 24h lưu dạng nào trong config hiện có.
