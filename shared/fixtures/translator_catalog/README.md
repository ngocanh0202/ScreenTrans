# Fixtures danh mục bộ dịch (Python ↔ Kotlin)

Luật (`windows/app/translate/catalog.py` là chuẩn, Kotlin `TranslatorCatalog.build` pass cùng `cases.json`). Danh mục là
danh sách duy nhất cho ô chọn bộ dịch và màn Quản lý model.

Đầu vào:
- `model_rows`: các dòng model trên máy của `model_catalog` (`id`, `label`, `status` ∈ `missing|update|installed|bundled`,
  `download` = số byte cần tải).
- `offline`: bộ dịch trên máy khác (Hy-MT, Firefox): `provider`, `label`, `installed`, `size`.
- `online`: bộ dịch trực tuyến theo thứ tự hiện: `provider`, `label`, `has_key`, `needs_url`, `has_url`.
- `downloading`: `"<provider>/<model>"` → phần trăm. `failed`: các khóa như vậy tải lỗi. Model rỗng cho bộ dịch không phải Marian.
- `choices`: `{"one_shot": [provider, model], "live": [...]}`, hoặc `null` khi chưa chọn nguồn (không mục nào "Đang dùng").

Thứ tự: các dòng `model_rows` (provider `local`), rồi `offline`, rồi `online`. Nhóm `offline` / `online`.

Trạng thái, ghép bằng ` · `:
- Đang tải: `Đang tải <n>%`. Tải lỗi: `Tải lỗi`. Còn lại theo `status`: `missing` → `Chưa tải · <cỡ>`, `update` → `Có bản mới`,
  `installed` / `bundled` → `Đã tải`. Bộ dịch `offline` khác: `installed` → `Đã tải`, không thì `Chưa tải · <cỡ>`.
- Trực tuyến: `needs_url` mà chưa có → `Chưa có địa chỉ server`; chưa có khóa → `Chưa có khóa API`; còn lại `Đã có khóa`.
- `<cỡ>`: dưới 1.000.000.000 byte → `<làm tròn byte/10⁶> MB`; từ đó trở lên → `<byte/10⁹, 2 chữ số, dấu phẩy> GB`. Cỡ 0 → bỏ phần cỡ.
- Thêm `Đang dùng cho Dịch một lần` / `Đang dùng cho Live` / `Đang dùng cho cả hai`. Mục `local` khớp cả model; bộ dịch khác
  chỉ cần khớp provider.
