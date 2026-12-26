# Fixtures danh mục bộ dịch (Python ↔ Kotlin)

Luật (`windows/app/translate/catalog.py` là chuẩn, Kotlin `TranslatorCatalog.build` pass cùng `cases.json`). Danh mục là
danh sách duy nhất cho ô chọn bộ dịch và màn Quản lý model.

Đầu vào:
- `model_rows`: các dòng model trên máy của `model_catalog` (`id`, `label`, `status` ∈ `missing|update|installed|bundled`,
  `download` = số byte cần tải).
- `offline`: bộ dịch trên máy khác (Hy-MT, Firefox): `provider`, `label`, `installed`, `size`.
- `online`: bộ dịch trực tuyến theo thứ tự hiện: `provider`, `label`, `has_key`, `needs_url`, `has_url`.
- `downloading`: `"<provider>/<model>"` → phần trăm. `failed`: các khóa như vậy tải lỗi. Model rỗng cho bộ dịch không phải Marian.
- `choices`: bộ dịch của game, một cặp `[provider, model]` (dùng cho cả Dịch một lần và Live), hoặc `null` khi chưa chọn
  nguồn (không mục nào "Đang dùng").

Thứ tự: các dòng `model_rows` (provider `local`), rồi `offline`, rồi `online`. Nhóm `offline` / `online`.

Trạng thái, ghép bằng ` · `:
- Đang tải: `Đang tải <n>%`. Tải lỗi: `Tải lỗi`. Còn lại theo `status`: `missing` → `Chưa tải · <cỡ>`, `update` → `Có bản mới`,
  `installed` / `bundled` → `Đã tải`. Bộ dịch `offline` khác: `installed` → `Đã tải`, không thì `Chưa tải · <cỡ>`.
- Trực tuyến: `needs_url` mà chưa có → `Chưa có địa chỉ server`; chưa có khóa → `Chưa có khóa API`; còn lại `Đã có khóa`.
- `<cỡ>`: dưới 1.000.000.000 byte → `<làm tròn byte/10⁶> MB`; từ đó trở lên → `<byte/10⁹, 2 chữ số, dấu phẩy> GB`. Cỡ 0 → bỏ phần cỡ.
- Mục đang được chọn có thêm `Đang dùng` ở cuối. Mục `local` phải khớp cả model; bộ dịch khác chỉ cần khớp provider.

## Nhãn ngoại tuyến / trực tuyến (`status.json`)

`TranslatorStatus` (`windows/app/translate/providers.py`) có bốn trường, đều là chuỗi:

- `kind`: loại của bộ dịch **game đã chọn**, `offline` hoặc `online` (cách xếp loại: xem `../profiles/README.md`).
- `name` (trong fixture là `translator`): tên bộ dịch đã chọn; trực tuyến là tên nhà cung cấp, `local` là mã model.
- `fallback`: model trên máy đang dịch thay; rỗng khi bộ dịch đã chọn đang chạy.
- `reason`: vì sao phải dịch thay. Chỉ dùng câu viết sẵn trong app, không bao giờ là khóa, địa chỉ, câu trả lời của server
  hay chữ trong game.

`label`: `offline` → `Ngoại tuyến`; `online` → `Trực tuyến · <name>`; `online` mà có `fallback` → `Tạm dùng ngoại tuyến`.
`note`: rỗng khi không có `fallback`, còn lại `Đang dùng <fallback>. <name>: <reason>.`

Khi nào có `fallback`: bộ dịch đã chọn chưa dùng được (chưa có khóa, chưa có địa chỉ server, chưa tải xong), hoặc lần dịch
gần nhất nó lỗi và app đã dùng model trên máy. Bộ dịch đã chọn dịch lại được, hoặc người dùng chọn lại, thì `fallback` rỗng.

## Chọn bộ dịch (chung cho hai app, không có fixture)

- **Dùng được**: trực tuyến khi có khóa (và địa chỉ server nếu cần); ngoại tuyến khi đã tải. `local` với model rỗng (model
  mặc định) luôn dùng được, vì app tự tải khi cần.
- Chọn mục chưa dùng được: lựa chọn của game **không đổi**, app mở chỗ thiết lập (trang Model hoặc ô nhập khóa). Thiết lập
  xong cũng không tự chuyển; người dùng chọn lại.
- Tên model trực tuyến trùng với model chung của nhà cung cấp thì lưu `""`, để game đi theo khi model chung đổi.
- `last_translator` trong cài đặt chung: `{"offline": [provider, model], "online": [provider, model]}`, là lựa chọn gần nhất
  của mỗi loại. Khi đổi bộ dịch thì ghi lựa chọn cũ vào loại của nó, rồi ghi lựa chọn mới. Giá trị hỏng hoặc sai loại thì
  bỏ qua.
- Bấm `Ngoại tuyến`: tới lựa chọn ngoại tuyến gần nhất nếu dùng được, không thì `["local", ""]`. Bấm `Trực tuyến`: tới lựa
  chọn trực tuyến gần nhất nếu dùng được, không thì mục trực tuyến đầu tiên đã sẵn sàng, không có mục nào thì mở ô nhập khóa
  của lựa chọn gần nhất (chưa từng chọn: mục trực tuyến đầu tiên).
- Model dịch thay: model `local` chọn gần nhất nếu đã tải, không thì model mặc định.
- Dòng dưới ô chọn: ngoại tuyến là `Dịch ngay trên máy, chữ không gửi đi đâu.`; trực tuyến là
  `Chữ trong game được gửi tới <nhà cung cấp>.`, và khi chưa dùng được thì thêm ` Hiện chưa gửi: <trạng thái, chữ thường
  đầu câu>.`
