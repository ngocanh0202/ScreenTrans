# Auto-update nightly — runbook vận hành

Ngày: 2026-11-24. Thiết kế: `docs/superpowers/specs/2026-11-24-nightly-auto-update-design.md`.

## Cơ chế (đã triển khai)

- Mỗi push main: `build-windows` đăng zip lên pre-release **`nightly-windows`**, `build-android` đăng APK lên
  **`nightly-android`**; tag trỏ đúng commit build. Run xong trễ (commit không còn là head) tự bỏ qua publish.
- Windows: `app/_build.py` chứa `BUILD_SHA` (bản dev = `"dev"`, không kiểm tra update). Android: asset
  `build_info.json` (`sha`, `build` = run_number, `signed`), `versionCode` = run_number, `versionName` = nightly-<sha7>.
- App kiểm tra lúc mở, tối đa 1 lần/24h (Windows: `<data_dir>/update/last_check`; Android: `Prefs.lastUpdateCheck`).
  Lỗi mạng/HTTP/JSON → im lặng. Tải về kiểm SHA-256 (khi asset có `digest`) + zip/APK nguyên vẹn mới cho cập nhật.
- Windows: nút **"Cập nhật & khởi động lại"** (cửa sổ chính + menu tray) chạy `apply.cmd`: chờ exe thoát → đổi tên
  thư mục cài thành `ScreenTrans.old-<yyyyMMdd-HHmm>` (bản cũ giữ nguyên, không xóa file nào) → đưa bản mới vào →
  mở lại app. Lỗi giữa chừng: khôi phục bản cũ + ghi `update-error.txt`, app lần mở sau cảnh báo.
- Android: tile **⚙ → ⬆ Cập nhật** chỉ hiện khi có bản mới và build `signed=true`; nút **Cập nhật** mở trình cài
  đặt hệ thống (lần đầu phải cấp quyền "install unknown apps" — app dẫn tới màn hình cấp).

## 1. Tạo keystore release (1 lần, làm trên máy an toàn)

```powershell
keytool -genkeypair -v -keystore screentrans.keystore -alias screentrans -keyalg RSA -keysize 2048 -validity 10000
```

**Giữ file keystore + mật khẩu ở nơi an toàn. Mất keystore = không cập nhật đè được nữa** (phải đổi chữ ký lại từ đầu).

## 2. Đưa keystore vào GitHub secrets (1 lần)

Repo `ngocanh0202/ScreenTrans` → Settings → Secrets and variables → Actions:

| Secret | Giá trị |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | base64 của `screentrans.keystore` (hiện workflow giải mã ra `ANDROID_KEYSTORE_PATH`) |
| `ANDROID_KEYSTORE_PASSWORD` | mật khẩu keystore |
| `ANDROID_KEY_ALIAS` | `screentrans` |
| `ANDROID_KEY_PASSWORD` | mật khẩu key |

Sau khi có secrets, các APK nightly được ký bằng keystore này và `build_info.json` có `"signed": true`
(app mới bắt đầu đề nghị cập nhật; bản debug-key không hiện tile cập nhật).

## 3. Chuyển điện thoại sang bản ký ổn định (1 lần, KHÔNG mất dữ liệu)

APK ký khác khóa **không cài đè được** — phải gỡ bản cũ, nên cần backup trước:

1. Trên bản app hiện tại (từ commit có 📊 Dữ liệu → Sao lưu): **⚙ → 📊 Dữ liệu → Sao lưu dữ liệu…** → chọn nơi
   lưu `screentrans-backup-<ngày>.zip` (gồm hồ sơ game, thuật ngữ, 2 file JSONL, cấu hình LLM, cài đặt;
   **không** gồm model — tải lại được; **không** gồm khóa LLM — Keystore không export được).
2. Gỡ app ScreenTrans bản cũ (ký debug-key).
3. Cài tay APK nightly mới nhất (đã ký keystore release).
4. Mở app → **📊 Dữ liệu → Khôi phục từ bản sao lưu…** → chọn file zip → đóng và mở lại app.
5. Nhập lại khóa LLM nếu có dùng (⚙ → 🌐 Dịch bằng); tải lại model ngoài nếu cần (⚙ → 🧠 Model).

Từ đây mọi bản nightly sau tự cài đè, dữ liệu giữ nguyên.

## 4. Checklist test tay

**Windows**
- [ ] Đổi `app/_build.py` thành SHA cũ (hoặc xóa nội dung tag giả) → mở app: nút "⬆ Có bản mới …" hiện trong
  cửa sổ chính + tray; bản dev (`BUILD_SHA="dev"`) không hiện gì.
- [ ] Bấm Tải cập nhật → % tăng → nút "Cập nhật & khởi động lại"; bấm → app thoát, mở lại bản mới,
  dữ liệu/thuật ngữ/model nguyên; thư mục `ScreenTrans.old-*` còn bản cũ.
- [ ] Ngắt mạng giữa tải → thông báo lỗi nhỏ, app cũ chạy bình thường, không nút cập nhật.

**Android** (sau mục 3)
- [ ] Cài bản nightly N, chờ nightly N+1 → mở app: tile "⬆ Cập nhật: <sha7>" trong ⚙.
- [ ] Tải → Cập nhật → lần đầu cấp quyền install unknown apps → xác nhận cài → dữ liệu/cài đặt nguyên,
  `versionCode` tăng.
- [ ] Backup → xóa 1 thuật ngữ → restore → thuật ngữ quay lại; zip không đúng cấu trúc báo lỗi, không ghi gì.

## 5. Xử lý sự cố

- **App báo "Cập nhật lần trước lỗi"** (Windows): bản cũ đã được khôi phục; xóa thư mục `update/` trong data dir
  rồi thử lại, hoặc tải zip từ release `nightly-windows` và giải nén tay.
- **Android không hiện tile cập nhật**: build đang chạy là bản debug-key (`signed=false`) hoặc bản dev; cần APK
  ký keystore release (mục 2–3). Kiểm tra nhanh: `build_info.json` trong APK.
- **Cài đè báo lỗi chữ ký / "App not installed"**: APK mới khác chữ ký bản đang cài → làm lại mục 3.
- **Rate limit GitHub (60 req/giờ/IP)**: app tự throttle 24h nên hiếm gặp; nếu gặp, đợi hoặc tải tay.
