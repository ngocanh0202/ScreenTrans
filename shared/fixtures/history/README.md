# Fixtures Lịch sử (các câu đã dịch, chỉ lưu trên máy)

Luật (`windows/app/history.py` là chuẩn, Kotlin `HistoryStore.kt` pass cùng bộ). Mọi câu trong fixture đều tự đặt ra; không
đưa lời thoại thật vào đây.

## File

- Mỗi game một file `history/<tên>.jsonl`, UTF-8. `<tên>` là mã game, mỗi ký tự không phải chữ, số hay `.`, `_`, `-` đổi
  thành `_` (như file hồ sơ game). Hai mã game có thể ra cùng một tên: chúng chung file nhưng không lẫn nhau, vì mỗi dòng
  mang mã thật.
- Một dòng là một object: `ts` (giây, số thực), `game`, `source`, `translation`, `engine`, `mode` (`one_shot` | `live`),
  `edited` (true/false), `kind` (`text` | `subtitle`).
- Dòng không đọc được thì bỏ qua: không phải JSON object, `ts` không phải số hữu hạn, thiếu `game` / `source` /
  `translation`, câu không được ghi theo luật bên dưới, `kind` lạ, hoặc mã game không thuộc file này. `engine`, `mode`,
  `edited`, `kind` thiếu thì lấy `""`, `one_shot`, `false`, `text`.
- File không kết thúc bằng `\n` thì thêm `\n` trước khi ghi tiếp.
- File vượt 2.000 dòng (hoặc hai lần số câu còn giữ, khi nhiều game chung file) thì ghi gọn lại, câu cũ trước: ghi file tạm
  `<tên>.jsonl.tmp` rồi thay file cũ. Hỏng giữa chừng thì file cũ còn nguyên.

## Câu

- Khóa của một câu là (`kind`, `normalize(source)`), trong từng game. `normalize`: bỏ khoảng trắng hai đầu, gộp mọi khoảng
  trắng giữa thành một dấu cách (như khóa bộ nhớ đệm dịch). Có phân biệt hoa thường.
- Thứ tự là **thứ tự ghi**, mới nhất trước; không sắp theo `ts`. Ghi một câu có khóa đã có: `ts` khác thì câu lên đầu, `ts`
  bằng thì thay tại chỗ. Đọc file là làm lại đúng việc này với từng dòng, từ trên xuống.
- `add` lấy toàn bộ dữ liệu mới, kể cả `source`. `edited`: giữ nếu bản dịch đúng bằng bản đang có, khác thì về false.
- `edit` chỉ đổi `translation` và đặt `edited` = true, giữ `ts` cũ nên câu không đổi chỗ. Trả false và không làm gì khi:
  không có câu đó, câu chỉ có dạng `subtitle`, hoặc bản dịch mới rỗng hay bằng `…`.
- `add` bỏ qua câu gốc hoặc bản dịch mà sau `normalize` là rỗng hoặc `…`.
- Mỗi game giữ 1.000 câu, bỏ câu cuối danh sách trước.
- Tìm: `normalize` rồi đổi sang chữ thường (không theo ngôn ngữ máy) cả từ cần tìm, câu gốc và bản dịch; khớp khi câu gốc
  **hoặc** bản dịch chứa từ cần tìm. Từ rỗng thì khớp mọi câu.
- Danh sách game: game có `ts` lớn nhất trước; game không còn câu nào thì không có.

## Tắt lưu, xóa, lỗi (test riêng ở mỗi app)

- Tắt lưu: `add` chỉ vào bộ nhớ. `edit` một câu đã có trên đĩa vẫn được ghi (với `ts` trên đĩa); câu chỉ có trong bộ nhớ thì
  không bao giờ được ghi, kể cả sau khi bật lại hay khi ghi gọn.
- Xóa thắng mọi việc ghi xếp trước nó. Xóa tất cả chỉ bỏ `*.jsonl` và `*.jsonl.tmp` trong thư mục này.
- Ghi đĩa ở một luồng nền. Lỗi đĩa: ghi log một lần, không có chữ của câu trong log, không ném ra ngoài.

## `rules.json`

Mảng các ca. Mỗi ca bắt đầu với thư mục trống, lưu đang bật.

- `name`: tên ca.
- `ops`: làm lần lượt. `op` là một trong:
  - `add`: `ts` là giờ của đồng hồ khi gọi; `source`, `translation`; `engine` (mặc định `""`), `mode` (`one_shot`), `kind`
    (`text`). Có `repeat` = N thì làm N lần với n = 1…N: thay `{n}` trong `source` và `translation` bằng n, giờ là
    `ts` + n − 1. Không có `repeat` thì `{n}` không có nghĩa gì.
  - `edit`: `source`, `translation`; `result` là giá trị phải trả về.
  - `clear`: có `game` thì xóa game đó, **không có** `game` thì xóa tất cả.
  - `reload`: chờ ghi xong, đóng, rồi mở lại từ cùng thư mục.
  - `add` và `edit` không ghi `game` thì là `game.exe`.
- `game` (mặc định `game.exe`), `query` (mặc định `""`): dùng để lấy danh sách cần so.
- `expect`: danh sách đó, đúng thứ tự (mới nhất trước) và đủ số lượng. Trường không ghi: `engine` = `""`, `mode` =
  `one_shot`, `edited` = false, `kind` = `text`, `game` = `game` của ca.
- `expect_count` (nếu có): số câu của `game` khi không tìm gì.
- `expect_games` (nếu có): danh sách game, đúng thứ tự.

So **hai lần**: ngay sau `ops`, và một lần nữa sau `reload`.
