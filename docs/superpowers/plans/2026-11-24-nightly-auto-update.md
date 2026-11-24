# Auto-update kênh nightly (Windows + Android) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** App Windows/Android tự phát hiện bản nightly mới, tải nền và cập nhật bằng 1 chạm, kèm backup/restore Android khi đổi chữ ký.

**Architecture:** CI nhúng commit SHA (+`signed`, `versionCode=run_number`) vào build và tách tag `nightly-windows`/`nightly-android` với chống run trễ. App so SHA của mình với tag nền tảng, tải asset về thư mục riêng, kiểm chứng rồi áp dụng: Windows đổi thư mục cài có backup bằng `apply.cmd`, Android mở system installer qua FileProvider.

**Tech Stack:** Python 3.11 + PyQt (Windows), Kotlin JVM + Android (app/app-core), GitHub Actions, GitHub REST API ẩn danh.

**Spec:** `docs/superpowers/specs/2026-11-24-nightly-auto-update-design.md`

## Global Constraints

- Kênh duy nhất: GitHub pre-release tag `nightly-windows` / `nightly-android` (repo `ngocanh0202/ScreenTrans`).
- `BUILD_SHA == "dev"` (build local) → bỏ qua kiểm tra update; lỗi mạng/HTTP/JSON → im lặng, không crash.
- Không bao giờ xóa dữ liệu người dùng: Windows KHÔNG `robocopy /MIR`; Android backup/restore qua SAF trước khi đổi chữ ký.
- Chỉ commit file của feature; không động `.codegraph/`, `training/kaggle_finetune.ipynb`.
- Android `versionCode = providers.gradleProperty("versionCode").orElse("1").toInt()`, `versionName = providers.gradleProperty("versionName").orElse("0.1.0")`.
- UI tiếng Việt theo style hiện có; test mới đặt cùng convention thư mục hiện tại.
- Test Windows chạy: `.venv\Scripts\python.exe -m pytest -q -m "not local" --deselect windows/tests/test_smoke.py::test_python_version` (test `test_superseded_region_job_clears_its_popup` fail sẵn trên HEAD do môi trường Qt — không phải phạm vi plan này).
- Test Android: `gradlew :text-core:test :app-core:test` (JAVA_HOME trỏ JDK 17 portable), build `:app:assembleDebug`.

## Review Focus

1. `data_dir` nằm trong thư mục cài app (Windows) → guard từ chối, không chạy `apply.cmd` (Task 3).
2. API lỗi (404 tag, timeout, JSON hỏng, thiếu `object.sha`) → trả `None`, không hiện update (Task 2, 4).
3. File tải hỏng (digest lệch, zip lỗi, thiếu magic `PK`) → xóa `.part`, nút cập nhật không bật (Task 2, 4).
4. Zip restore có entry `../` hoặc đường dẫn tuyệt đối → từ chối, không ghi ra ngoài (Task 7).
5. Build Android `signed=false` → không đề nghị cập nhật (Task 4).

---

### Task 1: CI — tách tag nightly, chống run trễ, đóng dấu build

**Files:**
- Modify: `.github/scripts/publish-nightly.sh`
- Modify: `.github/workflows/build-windows.yml` (thêm stamping trước PyInstaller, truyền tag `nightly-windows`)
- Modify: `.github/workflows/build-android.yml` (thêm stamping trước Build APK, truyền tag `nightly-android`, `-PversionCode/-PversionName`)
- Modify: `android/app/build.gradle.kts` (versionCode/versionName qua `providers.gradleProperty`)
- Create: `windows/app/build_info.py` (fallback `BUILD_SHA = "dev"` khi không có `_build.py`)
- Modify: `.gitignore` (thêm `windows/app/_build.py`, `android/app/src/main/assets/build_info.json`)

**Interfaces:**
- Produces: `publish-nightly.sh <tag> <file>...`; `windows/app/build_info.py: BUILD_SHA: str`; Android asset `build_info.json`: `{"sha": str, "build": int, "signed": bool}`; gradle properties `versionCode`, `versionName`.

- [ ] **Step 1: Viết test fallback build info (Windows)**

`windows/tests/test_build_info.py`: `from app.build_info import BUILD_SHA; assert isinstance(BUILD_SHA, str) and BUILD_SHA` và khi `_build.py` không tồn tại thì `BUILD_SHA == "dev"` (monkeypatch `Path.is_file` hoặc importlib reload với module tạm). Android: `app-core/src/test/.../BuildInfoTest.kt` — parser `parseBuildInfo(json: String?): BuildInfo` trả `BuildInfo(sha="dev", build=0, signed=false)` khi json null/rỗng; parse đủ 3 field khi có.

- [ ] **Step 2: Chạy test → FAIL** (`app.build_info` / `parseBuildInfo` chưa tồn tại).

- [ ] **Step 3: Implement**

`windows/app/build_info.py`: đọc `app/_build.py` nếu có (`BUILD_SHA`), fallback `"dev"`. `app-core/.../core/update/BuildInfo.kt`: `data class BuildInfo(val sha: String, val build: Int, val signed: Boolean)` + `fun parseBuildInfo(json: String?): BuildInfo` (Gson, bắt mọi exception → default dev). `build.gradle.kts`: 2 dòng `providers.gradleProperty` ở `defaultConfig`.

- [ ] **Step 4: Chạy test → PASS.**

- [ ] **Step 5: Sửa CI**

`publish-nightly.sh`: `TAG="$1"; shift` rồi giữ nguyên logic, thêm trước phần publish:
`git fetch origin main` (checkout step đã có) và `[ "$(git rev-parse origin/main)" = "$GITHUB_SHA" ] || { echo "stale run: skip publish"; exit 0; }`.
`build-windows.yml`: step trước PyInstaller ghi `windows/app/_build.py` chứa `BUILD_SHA = "${{ github.sha }}"`; gọi `publish-nightly.sh nightly-windows ScreenTrans-windows.zip`.
`build-android.yml`: step ghi `build_info.json` (`sha`, `build: ${{ github.run_number }}`, `signed`: true khi `ANDROID_KEYSTORE_PATH` được set) + truyền `-PversionCode=${{ github.run_number }} -PversionName=nightly-$(echo ${{ github.sha }} | cut -c1-7)` vào `assembleRelease`; gọi `publish-nightly.sh nightly-android ScreenTrans-android.apk`.

- [ ] **Step 6: Verify** — YAML parse được (Python `yaml.safe_load`), `bash -n publish-nightly.sh`; test suite xanh. Commit: `ci: per-platform nightly tags, stale-run guard, build stamping`.

### Task 2: Windows — kiểm tra + tải update (`windows/app/update.py`)

**Files:**
- Create: `windows/app/update.py`
- Test: `windows/tests/test_update.py`

**Interfaces:**
- Consumes: `app.build_info.BUILD_SHA`.
- Produces: `@dataclass(frozen=True) UpdateInfo(sha: str, asset_name: str, asset_url: str, size: int, digest: str | None)`; `check_for_update(current_sha: str, opener: Callable[[str], bytes] = _open) -> UpdateInfo | None`; `download_update(info: UpdateInfo, dest_dir: Path, progress: Callable[[int, int], None] = _noop) -> Path`; `should_check(now: float, last: float) -> bool` (24h).

- [ ] **Step 1: Viết tests** cho: sha `dev` → `None`; sha trùng tag → `None`; sha khác → `UpdateInfo` đúng `asset_name="ScreenTrans-windows.zip"`, url/size/digest lấy từ release JSON; 404/timeout/JSON hỏng → `None`; `should_check` đúng ngưỡng 24h. `download_update`: ghi `.part`→đổi tên, gọi `progress`; digest khớp → file tồn tại; digest lệch → xóa file, raise `UpdateError`; zip lỗi (`testzip` trả tên file hỏng) → xóa + raise.

- [ ] **Step 2: Chạy → FAIL.**

- [ ] **Step 3: Implement** — `_open` dùng `urllib.request` (User-Agent `ScreenTrans`, timeout 10s); 2 request: `.../git/refs/tags/nightly-windows` rồi `.../releases/tags/nightly-windows`; mọi `OSError/ValueError/KeyError` → `None`. Download stream 64 KiB, sha256 song song; `zipfile.ZipFile.testzip()`.

- [ ] **Step 4: Chạy → PASS.** **Step 5: Commit** `feat(windows): nightly update check + verified download`.

### Task 3: Windows — áp dụng update (guards + `apply.cmd`)

**Files:**
- Modify: `windows/app/update.py` (thêm phần apply)
- Test: `windows/tests/test_update.py`

**Interfaces:**
- Produces: `prepare_apply(zip_path: Path, install_dir: Path, data_dir: Path) -> Path` (trả đường `apply.cmd`); `UpdateError`.
- Quy tắc: guards — `install_dir/ScreenTrans.exe` tồn tại; `data_dir` không nằm trong `install_dir` (và ngược lại); `install_dir` ghi được. Staging: `data_dir/update/app/`. Backup: `<install>.old-<sha7>`; lỗi move bước 2 → move lại backup + ghi `update-error.txt`.

- [ ] **Step 1: Viết tests** — guards (thiếu exe → `UpdateError`; `data_dir` con của `install_dir` → `UpdateError`; thư mục chỉ-đọc → `UpdateError`); nội dung `apply.cmd` chứa: vòng `tasklist /FI "PID eq <pid>"`, `move "<install>" "<install>.old-<sha7>"`, `move "<staging>\ScreenTrans" "<install>"`, khôi phục khi lỗi, `start "" "<install>\ScreenTrans.exe"`. Không chạy cmd thật; tạo zip giả có `ScreenTrans/ScreenTrans.exe` để kiểm staging giải nén đúng cây.

- [ ] **Step 2: Chạy → FAIL. Step 3: Implement** (guard trước, giải nén staging, sinh cmd, trả path; KHÔNG tự động chạy). **Step 4: PASS. Step 5: Commit** `feat(windows): safe apply with backup, no mirror-delete`.

### Task 4: Android — kiểm tra + tải update (app-core)

**Files:**
- Create: `android/app-core/src/main/kotlin/dev/screentrans/core/update/UpdateChecker.kt`
- Test: `android/app-core/src/test/kotlin/dev/screentrans/core/update/UpdateCheckerTest.kt`
- Modify: `android/app/src/main/kotlin/dev/screentrans/ui/Prefs.kt` (thêm `lastUpdateCheck: Long`, ms epoch, mặc định 0)

**Interfaces:**
- Consumes: `parseBuildInfo` (Task 1); `MANIFEST_URL`-style const `RELEASE_REPO = "ngocanh0202/ScreenTrans"`.
- Produces: `data class UpdateInfo(val sha: String, val assetName: String, val assetUrl: String, val size: Long, val digest: String?)`; `class UpdateChecker(private val open: (String) -> InputStream)` với `fun check(current: BuildInfo): UpdateInfo?` và `fun download(info: UpdateInfo, destDir: File, progress: (Long, Long) -> Unit = { _, _ -> }): File`; `fun shouldCheck(nowMs: Long, lastMs: Long): Boolean` (24h).

- [ ] **Step 1: Viết tests** — `signed=false` → `null`; `sha="dev"` → `null`; sha trùng → `null`; sha khác → `UpdateInfo` với `assetName="ScreenTrans-android.apk"`; 404/JSON hỏng → `null`; download: digest lệch → xóa file + throw `IOException`; thiếu magic `PK` → xóa + throw; thành công → file + progress. `shouldCheck` ngưỡng 24h.

- [ ] **Step 2: Chạy → FAIL. Step 3: Implement** (Gson, HttpURLConnection như `ModelStore.httpOpen`, file `.part`, digest khi có, 2 byte `PK`). **Step 4: PASS. Step 5: Commit** `feat(android): nightly update check + verified download`.

### Task 5: Windows UI — nút cập nhật trong cửa sổ chính + tray

**Files:**
- Modify: `windows/app/main.py` (TrayApp: kiểm tra lúc khởi động bằng QThread/worker hiện có, thêm action tray "Cập nhật: <sha7>", trạng thái tải %, nút apply → `prepare_apply` rồi `QProcess.startDetached(cmd)` + `app.quit()`)
- Modify: `windows/app/gui/main_window.py` (dòng trạng thái update, ẩn khi không có)
- Test: `windows/tests/test_update.py` (phần state machine thuần: `UpdateState` — `idle → available → downloading(pct) → ready → applying/error`)

**Interfaces:**
- Consumes: Task 2 (`check_for_update`, `download_update`), Task 3 (`prepare_apply`), Task 1 (`BUILD_SHA`), `should_check` + file `data_dir/update/last_check` lưu epoch.

- [ ] **Step 1: Viết test `UpdateState`** cho các chuyển trạng thái + khi lỗi tải về `idle` (không apply được khi chưa `ready`).
- [ ] **Step 2: FAIL. Step 3: Implement `UpdateState` + nối UI** (không test Qt trực tiếp ngoài pattern hiện có; giữ logic trong class thuần). **Step 4: PASS + full suite không lỗi mới. Step 5: Commit** `feat(windows): one-tap nightly update in main window and tray`.

### Task 6: Android UI — tile cập nhật + system installer

**Files:**
- Modify: `android/app/src/main/AndroidManifest.xml` (`REQUEST_INSTALL_PACKAGES`)
- Modify: `android/app/src/main/kotlin/dev/screentrans/SettingsScreens.kt` (tile "⬆ Cập nhật: <sha7>" chỉ khi có bản mới + `signed=true`; màn hình nhỏ % tải; nút "Cập nhật" khi xong)
- Create: `android/app/src/main/kotlin/dev/screentrans/UpdateInstall.kt` (hàm `installApk(context, file)` kiểm `canRequestPackageInstalls`, nếu thiếu → `Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES`; đủ quyền → FileProvider + `ACTION_VIEW` MIME `application/vnd.android.package-archive`)
- Modify: `android/app/src/main/kotlin/dev/screentrans/MainActivity.kt` (kiểm tra khi mở app, throttle qua `Prefs.lastUpdateCheck`)

**Interfaces:**
- Consumes: Task 4 (`UpdateChecker`, `UpdateInfo`, `shouldCheck`), Task 1 (`parseBuildInfo` đọc asset `build_info.json`).

- [ ] **Step 1:** Không có test JVM cho intent/SAF — viết `UpdateFlowTest` (app-core) cho state machine thuần `idle → available → downloading → ready → error` nếu chưa có từ Task 4 (nếu Task 4 đã có download test thì chỉ thêm flow test).
- [ ] **Step 2: FAIL. Step 3: Implement** theo spec §5–§6. **Step 4:** `gradlew :app-core:test :app:assembleDebug` xanh. **Step 5: Commit** `feat(android): one-tap update via system installer`.

### Task 7: Android — backup/restore qua SAF (app-core + UI)

**Files:**
- Create: `android/app-core/src/main/kotlin/dev/screentrans/core/backup/Backup.kt`
- Test: `android/app-core/src/test/kotlin/dev/screentrans/core/backup/BackupTest.kt`
- Modify: `android/app/src/main/kotlin/dev/screentrans/SettingsScreens.kt` (2 nút "Sao lưu…"/"Khôi phục…" trong màn 📊 Dữ liệu, SAF `ACTION_CREATE_DOCUMENT`/`ACTION_OPEN_DOCUMENT`)
- Modify: `android/app/src/main/kotlin/dev/screentrans/ui/DataPanel.kt` (2 nút + message kết quả)

**Interfaces:**
- Produces: `class Backup(private val filesDir: File, private val sharedPrefsFile: File)` với `fun writeZip(out: OutputStream)` và `fun restore(input: InputStream)`. Nội dung zip: `profiles/`, `glossary/`, `translations.jsonl`, `corrections.jsonl`, `llm/`, `shared_prefs/screentrans.xml`. Restore chống zip-slip, kiểm cấu trúc (có `shared_prefs/screentrans.xml` hoặc `profiles/`).

- [ ] **Step 1: Viết tests** — round-trip: tạo cây file giả → `writeZip` → xóa cây → `restore` → đủ file/bytes; zip chứa `../evil` hoặc `/abs` → `IOException`, không file ngoài; zip rỗng/sai cấu trúc → `IOException`.
- [ ] **Step 2: FAIL. Step 3: Implement** (java.util.zip, đệ quy thư mục, bỏ qua `model/`, `models/`, `cache/`, `update/`). **Step 4: PASS. Step 5: Nối SAF/UI + `assembleDebug` xanh. Step 6: Commit** `feat(android): backup/restore user data via SAF`.

### Task 8: Runbook + docs + verify cuối

**Files:**
- Create: `docs/superpowers/reports/2026-11-24-auto-update-runbook.md` (keystore + chuyển chữ ký + checklist test tay)
- Modify: `AGENT.md` (mục phát hành/update), `CHANGELOG.md`

- [ ] **Step 1:** Viết runbook theo spec §8 + lưu ý khóa LLM phải nhập lại.
- [ ] **Step 2:** Chạy full: `.venv\Scripts\python.exe -m pytest -q -m "not local" --deselect windows/tests/test_smoke.py::test_python_version` (chỉ fail test Qt đã biết) + `gradlew :text-core:test :app-core:test :app:assembleDebug` xanh.
- [ ] **Step 3:** Commit `docs: auto-update runbook + changelog`, push, theo dõi `ci`, `build-windows`, `build-android` tới xanh; xác nhận 2 tag `nightly-windows`/`nightly-android` tồn tại và `build_info.json`/`_build.py` có trong artifact.
- [ ] **Step 4:** Bàn giao checklist test tay cho người dùng (đổi BUILD_SHA giả cũ → update; backup/restore trên điện thoại).
