# Cửa sổ chính Windows theo UI Android — Thiết kế

Ngày: 2026-11-22 · Trạng thái: đã duyệt · Phương án đã chọn: **A — cửa sổ chính + tiếp tục chạy nền**

## 1. Mục đích

Người dùng muốn mở ScreenTrans trên Windows là thấy một cửa sổ ứng dụng thật trên taskbar, có bố cục và cách thao tác giống màn hình chính của Android, thay vì chỉ thấy biểu tượng ở khay hệ thống. Ứng dụng vẫn phải giữ được Live và phím tắt toàn cục khi cửa sổ được đóng hoặc thu nhỏ.

Đây là thay đổi vừa: thêm một lớp UI điều khiển, không viết lại engine dịch.

## 2. Mục tiêu / Không làm / Thất bại nếu

### Mục tiêu

- Khởi chạy bình thường: hiện cửa sổ chính có icon ScreenTrans trên taskbar; tray vẫn tồn tại để phục vụ chạy nền.
- Mang bố cục Android sang desktop: tiêu đề, trạng thái, nút hành động lớn, cài đặt nhanh và lưới công cụ; nền tối, màu nhấn xanh `#2563eb`, Segoe UI, bo góc.
- Cửa sổ có các hành động trực tiếp: **Dịch vùng**, **Toàn màn hình**, **Bật/Dừng Live**.
- Cài đặt nhanh áp dụng ngay: kiểu bản dịch, cỡ chữ, xử lý bản dịch dài, bộ OCR.
- Ba ô công cụ: **Dịch bằng** mở cửa sổ cài đặt hiện có, **Thuật ngữ** mở `TermsDialog`, **Model** mở `ModelsDialog`.
- Trạng thái model, tiến trình tải/lỗi, game hiện tại, engine, model và trạng thái Live được đồng bộ với dữ liệu thật.
- Mở lại cửa sổ từ tray bằng click icon hoặc mục **Mở ScreenTrans**.

### Không làm

- Không thay đổi OCR, pipeline, translator, worker thread, overlay, selector hoặc định dạng hồ sơ game.
- Không sao chép quy trình cấp quyền Android sang Windows.
- Không viết lại `SettingsDialog`, `TermsDialog`, `ModelsDialog` thành các trang trong giai đoạn này.
- Không đổi model mặc định, prompt hoặc huấn luyện model trong thay đổi UI này; kế hoạch chất lượng dịch là phần độc lập tiếp theo.
- Không thêm framework/dependency UI mới.

### Thất bại nếu

- Nhấn X làm mất Live, phím tắt hoặc thoát app ngoài ý muốn.
- Bấm nút dịch từ cửa sổ khiến OCR chụp nhầm chính cửa sổ ScreenTrans.
- Cài đặt nhanh làm mất cấu hình LLM đã lưu hoặc khác với giá trị trong hộp thoại cài đặt.
- Cửa sổ hiển thị trạng thái cũ sau khi đổi model/game/Live từ tray hoặc hộp thoại.
- Worker hoặc pipeline bị gọi từ UI thread.

## 3. Các hướng đã cân nhắc

| Hướng | Đánh đổi | Quyết định |
|---|---|---|
| **A. Cửa sổ chính + chạy nền** | Thêm lớp view và đồng bộ trạng thái; giữ toàn bộ hành vi nền hiện có | **Người dùng chọn.** X hoặc minimize ẩn cửa sổ, Thoát mới dừng app |
| B. Cửa sổ chính, đóng là thoát | Ít trạng thái hơn nhưng đóng cửa sổ cũng mất Live và hotkey | Loại vì trái nhu cầu dùng trong game |
| C. Viết lại toàn bộ thành ứng dụng nhiều trang | Đồng nhất hơn nhưng phải port ba dialog và phát sinh nhiều logic/test | Không cần cho mục tiêu hiện tại |

## 4. Bố cục đề xuất

```text
┌──────────────────────────────────────────────────────┐
│ 🌐 ScreenTrans                            Thu nhỏ  ─ │
│ Sẵn sàng: vinai-en2vi · Game: Reverse: 1999          │
│                                                      │
│ [ ▷  Dịch vùng               Ctrl+Alt+T ]            │
│ [ ⛶  Toàn màn hình           Ctrl+Alt+F ]            │
│ [ ∞  Bật Live                  Ctrl+Alt+L ]            │
│                                                      │
│ ⚙ Cài đặt                                             │
│ Kiểu bản dịch       [ 👁 Dễ đọc | 🎮 Giống game ]    │
│ Cỡ chữ bản dịch     [ − ]     100%     [ + ]         │
│ Khi bản dịch dài    [ ↕ Kéo dài | 🔍 Thu nhỏ chữ ]   │
│ Bộ OCR              [ Windows OCR             ▾ ]     │
│                                                      │
│ Công cụ                                               │
│ [ 🌐 Dịch bằng ] [ 📖 Thuật ngữ ] [ 🧠 Model ]       │
│                                                      │
│ Mở thư mục dữ liệu · Cài đặt đầy đủ · Thoát          │
└──────────────────────────────────────────────────────┘
```

- Kích thước ban đầu khoảng **560 × 720**, có minimum size và `QScrollArea` cho màn hình thấp; không ép tỷ lệ điện thoại.
- Các nút dùng label và phím tắt thật từ config. Trạng thái Live đổi text/màu ngay khi bật hoặc dừng.
- Nếu chưa nhận game: hiển thị `Game: —`; cài đặt theo game tiếp tục dùng cùng profile mặc định mà tray đang dùng.

## 5. Kiến trúc

### 5.1 View mới

Tạo `windows/app/gui/main_window.py`:

- `MainWindow(QMainWindow)` chỉ dựng/hiển thị UI và phát yêu cầu qua callback hoặc signal; không import `Pipeline`, không chụp/OCR/dịch.
- Một snapshot giá trị UI gồm: status, game, model, engine, live running/scope, style, text scale, long text, OCR và hotkeys.
- `render(snapshot)` cập nhật các control mà không phát lại tín hiệu thay đổi (block signals khi cần).
- `closeEvent`: bỏ qua đóng thật và ẩn cửa sổ.
- Minimize: ẩn cửa sổ về tray; `show_window()` của controller khôi phục trạng thái bình thường, `show()`, `raise_()`, `activateWindow()`.
- Icon dùng lại `app_icon()`.

### 5.2 Controller hiện có

`TrayApp` vẫn là chủ sở hữu vòng đời và toàn bộ logic:

- Tạo và giữ tham chiếu `MainWindow`; `start()` hiện tray và cửa sổ. `--self-test` giữ headless như hiện tại.
- Thêm `show_window()` và `refresh_window()`; gọi refresh sau thay đổi model/progress/ready/error/game/profile/Live/cài đặt/thuật ngữ.
- Tray có **Mở ScreenTrans**; activation hợp lệ trên icon mở lại cửa sổ.
- Các nút **Dịch vùng**, **Toàn màn hình**, bắt đầu Live/chọn vùng từ cửa sổ phải ẩn cửa sổ trước khi gọi hành động hiện có. Hotkey và mục tray giữ hành vi cũ.
- `quit()` vẫn là đường thoát duy nhất: dừng Live, unregister hotkeys, ẩn tray và chờ/kết thúc worker như hiện tại.

### 5.3 Cài đặt nhanh và persistence

Thêm các method nhỏ trên `TrayApp` cho UI nhanh; chúng dùng cùng `ProfileStore`, `settings.json`, `live_style_actions` và `_send_set_game()` với hộp thoại hiện tại:

- Style: cập nhật profile hiện hành qua logic của `set_live_style()`.
- Text scale / long text: cập nhật `config.overlay`, merge vào dict từ `load_settings()` rồi `save_settings()`; **không ghi đè mất `llm` hoặc model**. Áp dụng lại Live nếu đang chạy.
- OCR: kiểm tra engine khả dụng giống `SettingsDialog`, lưu profile hiện hành, làm mới game trong worker và áp dụng lại Live nếu cần.
- Scale dùng đúng chuỗi giá trị đã có: 80%, 100%, 125%, 150%; không tạo thang mới.
- `open_settings()` vẫn là đường lưu đầy đủ cho LLM/key/model. Sau khi dialog đóng, cửa sổ chính đọc lại state thật thay vì giữ bản sao riêng.

Nếu trong triển khai cần dùng cùng một đoạn lưu/áp dụng ở hai nơi, tách helper nhỏ thay vì sao chép logic; không refactor phần LLM không liên quan.

## 6. Test và nghiệm thu

### Unit/widget tests (`QT_QPA_PLATFORM=offscreen`)

- Main window render đúng các giá trị; segmented controls, scale và OCR phát đúng callback.
- X/minimize chỉ ẩn; `show_window()` mở lại; tray activation/mục Mở hoạt động.
- Startup bình thường hiện window; self-test không tạo window.
- Ba nút dịch gọi đúng hành động hiện tại và window bị ẩn trước capture/selection.
- Live button và status thay đổi sau start/stop, model ready/progress/error và foreground game change.
- Quick settings ghi đúng profile/config, áp dụng lại Live, reload OCR; file settings giữ nguyên cấu hình LLM/key không nằm trong file.
- Toàn bộ test hiện có của tray, settings, models, terms và Live tiếp tục pass.

### Kiểm tra thủ công trên Windows

- Mở exe: có window trên taskbar và icon tray; X/minimize không làm mất Live/hotkey; click tray mở lại.
- Từ window: dịch vùng, toàn màn hình và Live không chụp nhầm UI; kết quả/overlay đúng như trước.
- Thay đổi nhanh rồi mở Cài đặt: giá trị khớp; đổi từ Cài đặt/tray rồi mở lại window cũng khớp.
- Kiểm tra 100% và 125%/150% DPI, màn hình thấp và resize.

## 7. Tài liệu cập nhật

- `README.md`: Windows mở cửa sổ chính; tray dùng để chạy nền/mở lại/thoát; mô tả nút mới.
- `AGENT.md`: cập nhật mô tả UI Windows tương ứng ở tech stack/luồng sử dụng nếu cần.
- `CHANGELOG.md`: ghi tính năng cửa sổ chính theo UI Android.

## 8. Quyết định để lại cho người triển khai

- Chọn callback hay Qt signal cho view, theo cách ít lặp và dễ test nhất.
- Chi tiết stylesheet/khoảng cách để đạt bố cục trên mà không thêm asset hay dependency.
- Vị trí chính xác các lời gọi `refresh_window()`; ưu tiên một helper cập nhật từ state thật thay vì truyền từng giá trị rời rạc.

## 9. Điều chỉnh sau review triển khai

- Cùng một entry point cho nút window, hotkey và tray: nếu window đang hiện thì ẩn và chờ repaint trước khi chọn/chụp; nếu đã ẩn thì chạy ngay như trước.
- Window render và các thao tác từ window dùng cùng profile (profile Live khi Live đang chạy); restart sau thay đổi cài đặt/model giữ nguyên `_live_game`, không nhảy sang game foreground khác.
- Minimum window là 360 × 320; kích thước khởi tạo không vượt `QScreen.availableGeometry()`, phần nội dung còn lại cuộn được.
- Hai minor được hoãn và ghi trong ledger: label OCR đã lưu nhưng không khả dụng; label `Game: Mặc định` khi chưa nhận game.
