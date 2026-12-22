# Fixtures bố cục khung bản dịch Live

Luật (`windows/app/live/layout.py` là chuẩn, Kotlin `Layout.kt` pass cùng bộ). Đơn vị: pixel.

## `widen.json` — độ rộng khung
Khung bản dịch mặc định rộng bằng chữ gốc (`width`). Câu tiếng Việt thường dài hơn: chữ gốc ngắn ("Hello") làm
bản dịch ("Xin chào") rớt chữ cuối xuống dòng. Luật:
- Giới hạn `cap = min(room, width + max(0.25 × width, 4 × px))` (`room`: chỗ tới mép phải màn hình, `px`: cỡ chữ).
- Nếu khung rộng `cap` không ít dòng hơn khung rộng `width` → giữ `width`.
- Ngược lại → độ rộng **nhỏ nhất** trong `[width, cap]` cho cùng số dòng như `cap`.

Trong fixtures, số dòng = xuống dòng tham lam theo từ: `words` là độ rộng từng từ, `space` độ rộng khoảng trắng;
một từ rộng hơn cả khung vẫn chiếm một dòng riêng.

## `separate.json` — không chồng nhau
`rects`: các khung `[trái, trên, phải, dưới]` (phải / dưới không tính). Xét theo thứ tự `trên` rồi `trái`; khung đè lên
một khung đã đặt (giao nhau thật, diện tích > 0) được đẩy xuống ngay dưới khung đó + `gap`, giữ nguyên chiều cao,
lặp tới khi không còn đè. `expected`: các khung theo **đúng thứ tự đầu vào**.

## `lines.json` — bản dịch nằm trên đúng các dòng gốc
Đoạn gốc có `height` = `line_height` + (số dòng − 1) × `pitch` (`pitch` 0: một dòng). Số dòng gốc
`rows = floor((height − line_height) / pitch + 0,5) + 1` (làm tròn nửa lên, giống Kotlin `Math.round`).
- Khoảng cách dòng vẽ = `pitch`, hoặc `1,25 × line_height` với đoạn một dòng.
- Cỡ chữ thử từ `px` giảm từng 1 tới `max(min_px, 0,8 × px)` (luôn thử ít nhất `px`). Lấy cỡ lớn nhất mà bọc theo
  từ trong `width` cần ≤ `rows` dòng.
- Không được: cùng các cỡ đó trong độ rộng nới tối đa `min(room, width + max(0,25 × width, 4 × px))`, lấy cỡ lớn
  nhất được, rồi độ rộng **nhỏ nhất** cho ≤ `rows` dòng.
- Vẫn không được: cỡ `px`, độ rộng theo luật `widen`, dòng thừa nối xuống dưới.

`words` / `space` tính theo cỡ chữ (em): ở cỡ `px` một từ rộng `w × px`. `expected`: `px`, `width`, số dòng
bản dịch `lines`, số dòng gốc `rows`, `pitch`.
