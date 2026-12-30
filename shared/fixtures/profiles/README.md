# Fixtures hồ sơ game (Python ↔ Kotlin)

`input`: nội dung file hồ sơ (object JSON, hoặc chuỗi = văn bản thô của file). `expected`: hồ sơ sau khi đọc và chuẩn hóa,
ghi lại đủ mọi trường (`null` = không đọc được → app dùng hồ sơ mặc định).

Luật đọc (`windows/app/profiles.py` là chuẩn, Kotlin `Profile.parse` pass cùng bộ):
- Không phải JSON / không phải object / thiếu `id` (chuỗi khác rỗng) → `null`.
- `name`: chuỗi, mặc định `""`. `ocr`: chuỗi tên bộ OCR (`auto` = mặc định của nền tảng; Windows: `windows` | `rapid`; Android: `mlkit`), không phải chuỗi / rỗng → `auto`. `llm_notes`: ghi chú game gửi kèm LLM (chuỗi, khác → `""`). `engine`: bộ dịch của game, một trong `local` | `gemini` | `openai` | `claude` | `kaggle`; khác → `local`. `glossary`: chuỗi hoặc `null`.
- `live.style` ∈ `match` (giống game: cỡ chữ + màu lấy từ chữ gốc) | `classic` (chữ trắng nền tối); khác → `match`.
- `live.scope` ∈ `screen` | `region` (khác → `region`); `interval_ms`, `settle_ms` số nguyên > 0, `change_threshold` số > 0
  (sai kiểu / ≤ 0 → mặc định 300 / 250 / 5.0).
- `regions`, `ignore_regions`: danh sách `[x, y, w, h]` tương đối 0–1. Phần tử không phải 4 số → bỏ. `x`, `y` kẹp vào [0, 1];
  `w`, `h` kẹp vào [0, 1 − x] / [0, 1 − y]; sau khi kẹp `w ≤ 0` hoặc `h ≤ 0` → bỏ. Không phải danh sách → `[]`.
- `overrides`: object chuỗi → chuỗi; khóa được gộp khoảng trắng; khóa rỗng hoặc giá trị không phải chuỗi → bỏ.

## Bộ dịch: mỗi game một lựa chọn

Hồ sơ trong bộ nhớ chỉ có **một** bộ dịch: `(provider, model)`, dùng cho cả Dịch một lần và Live. `model` rỗng nghĩa là
model mặc định của bộ dịch đó. OCR vẫn có hai trường riêng cho hai chế độ (`one_shot_ocr`, `live_ocr`).

Tên bộ dịch hợp lệ: `local`, `gemini`, `openai`, `claude`, `kaggle` (Custom server), `firefox`, `google`, `hy-mt`, `hy-mt3`.
**Ngoại tuyến**: `local`, `firefox`, `hy-mt`, `hy-mt3`. **Trực tuyến**: mọi tên còn lại, kể cả `kaggle` dù địa chỉ server nằm trong
mạng nhà.

Đọc, theo đúng thứ tự:

1. `engine` không thuộc năm tên đầu → `local`.
2. Với từng chế độ: `<chế độ>_provider` thiếu hoặc không hợp lệ → lấy `engine`. `<chế độ>_model` không phải chuỗi → `""`.
   Hai chế độ là `one_shot` và `live`.
3. Hợp nhất hai cặp `(provider, model)`:

| Dịch một lần | Live | Kết quả |
|---|---|---|
| ngoại tuyến | ngoại tuyến | cặp của Dịch một lần |
| trực tuyến | trực tuyến | cặp của Dịch một lần |
| ngoại tuyến | trực tuyến | cặp của Dịch một lần |
| trực tuyến | ngoại tuyến | cặp của Live |

Tức là lấy cặp của Dịch một lần, trừ khi chỉ Live là ngoại tuyến. Lý do: không tự gửi chữ của một chế độ mà người dùng
chưa cho gửi. Luôn lấy cả cặp, không ghép provider của bên này với model của bên kia.

Đọc không ghi lại file. Khi lưu: `one_shot_provider` = `live_provider` = provider, `one_shot_model` = `live_model` = model,
và `engine` = provider nếu thuộc năm tên đầu, không thì `local` (cho bản cũ đọc).

Đổi bộ dịch mà không nêu model thì `model` thành `""`: tên model của bộ dịch trước không có nghĩa với bộ dịch mới.
