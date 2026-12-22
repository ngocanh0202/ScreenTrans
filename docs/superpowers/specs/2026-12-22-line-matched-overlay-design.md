# Bản dịch đè đúng lên từng dòng chữ gốc (2026-12-22)

## Vấn đề

Người dùng: bản dịch phủ lệch khỏi chữ tiếng Anh và xuống dòng cẩu thả.

Tái hiện trên Windows (đoạn 3 dòng, mỗi dòng OCR cao 22 px, khoảng cách dòng 32 px, rộng 620 px):

| | Dòng 1 | Dòng 2 | Dòng 3 |
| --- | ---: | ---: | ---: |
| Đỉnh dòng gốc | 200 | 232 | 264 |
| Đỉnh chữ dịch | 204 | 225 | 246 |

Khung còn bị nới 620 → 775 px, tràn qua mép phải chữ gốc.

## Nguyên nhân gốc

1. `Paragraph` chỉ mang hộp bao và chiều cao dòng trung vị. Lớp vẽ không biết đoạn gốc có mấy dòng và khoảng cách
   dòng, nên dồn chữ theo khoảng cách tự nhiên của font (≈ 1,05 × chiều cao dòng OCR, trong khi game thường 1,3–1,6).
2. Chữ lùi vào trong khung 4 px (Windows) / 3 dp (Android): lệch phải và xuống so với mép chữ gốc.
3. Windows bọc dòng bằng `Qt.TextWordWrap | Qt.TextWrapAnywhere`: Qt ưu tiên `WrapAnywhere`, cắt giữa từ.
4. Android ước lượng số dòng theo số ký tự (`CHAR_WIDTH = 0,55`), không đo thật.
5. Bản dịch dài hơn một chút làm thêm một dòng mồ côi; app nới khung sang phải trước khi thử thu nhỏ chữ.

## Thiết kế

**Dữ liệu.** `Paragraph`/`Segment` thêm `line_pitch` (Kotlin `linePitch`): trung vị khoảng cách giữa đỉnh hai dòng
OCR liên tiếp của đoạn, 0 khi đoạn một dòng. Số dòng gốc suy ra: `n = round((cao − dòng) / pitch) + 1`.

**Luật bố cục** (`windows/app/live/layout.py::fit_lines` là chuẩn, `Layout.fitLines` pass cùng
`shared/fixtures/live_layout/lines.json`):

- Khoảng cách dòng vẽ `P = line_pitch`, hoặc `1,25 × dòng` với đoạn một dòng.
- Tìm cỡ chữ lớn nhất trong `[max(min, 0,8 × cỡ gốc), cỡ gốc]` để bản dịch bọc theo từ trong **đúng độ rộng gốc** và
  không quá `n` dòng.
- Không được thì thử lại với độ rộng nới (luật `widen` cũ), lấy độ rộng nhỏ nhất đủ `n` dòng.
- Vẫn không được: giữ cỡ gốc, độ rộng theo `widen`, các dòng thừa nối xuống dưới cùng khoảng cách `P`.
  Không đủ chỗ thì quay về đường cũ (thu nhỏ / cuộn).

**Vẽ.**
- Dòng thứ `i` căn giữa theo chiều dọc trên dòng gốc thứ `i` (tâm `top + dòng/2 + i·P`), mép trái trùng mép trái chữ gốc.
- Nền phủ hộp gốc nới ra ngoài một lề nhỏ (`clamp(0,15 × dòng, 2, 4)`), không còn lùi chữ vào trong.
- Bọc theo từ; một từ dài hơn cả dòng mới được cắt.

**Phạm vi.** Live và dịch phủ toàn màn hình trên Windows và Android. Thẻ kết quả (có nút Copy/Sửa) giữ nguyên.
Khối nghiêng dùng cùng luật trong khung đã xoay.
