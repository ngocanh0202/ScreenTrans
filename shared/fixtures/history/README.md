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
- Ghi đĩa ở một luồng nền. Lỗi đĩa: ghi log một lần, không có chữ của câu hay mã game trong log, không ném ra ngoài.
- Các dòng chờ ghi và ảnh chụp nội dung file được lấy **cùng một lúc** dưới khóa, rồi mới ghi. Dòng thêm trong lúc ghi gọn
  nằm lại hàng chờ và được ghi nối vào file mới, nên ghi gọn không làm mất câu nào.
- Ghi hoặc xóa bị lỗi thì lần sau (câu mới của game đó, `flush`, `close`) ghi lại cả file từ bộ nhớ. Riêng ghi gọn bị lỗi thì
  file cũ vẫn đủ, chỉ thử lại ở câu sau.
- File có mà không đọc được: chỉ ghi nối, **không bao giờ** thay bằng nội dung trong bộ nhớ. Mỗi lần dùng game đó đọc lại;
  đọc được thì các dòng trong file xếp trước, các câu đã thêm trong lúc chờ xếp sau. `games` cũng đọc lại ở lần gọi sau.
- `games` đọc các file chưa mở ở **ngoài** khóa mà `add` cần, rồi bỏ kết quả của file đã được mở hoặc đã bị xóa trong lúc đọc.
- `close` thử thêm một lần những gì còn lỗi, và chỉ chờ tối đa 5 giây. Sau `close`, câu mới không được ghi.
- Chỉ Android, `reload` (khôi phục bản sao lưu): ghi hết hàng chờ và thử lại việc còn lỗi trước. Còn yêu cầu xóa chưa xuống
  tới đĩa thì báo lỗi, không khôi phục và giữ nguyên mọi thứ. Việc chép đè file chỉ làm trong hàm truyền cho `reload`, lúc đó
  luồng ghi đứng yên. Xong (hay hỏng giữa chừng) thì bỏ bộ nhớ, đọc lại đĩa, rồi làm lại theo đúng thứ tự các `add`, `edit`,
  `clear` gọi trong lúc chép: xóa lúc đó thì xóa cả câu vừa khôi phục. Câu ghi vẫn lỗi sau khi thử lại có thể mất.

Xóa:

- Xóa thắng mọi việc ghi xếp trước nó. Câu thêm sau khi xóa thì còn.
- Xóa một game mà file đang không đọc được: nhớ mã game đó. Đọc được file thì bỏ mọi dòng của game đó trong file, giữ các câu
  thêm sau khi xóa và mọi dòng của game khác, rồi ghi lại. Trong lúc chờ, câu cũ của game đó không hiện ở đâu nữa.
- Xóa tất cả không cần đọc file. Chỉ bỏ `*.jsonl` và `*.jsonl.tmp` trong thư mục này. Không liệt kê được thư mục thì nhớ lại
  để thử lần sau; trong lúc chờ, mọi file chưa mở được coi như đã xóa.
- `clear_pending()`: true khi còn yêu cầu xóa chưa xuống tới đĩa. Còn true sau `flush` nghĩa là xóa bị lỗi. Ghi câu bị lỗi
  không tính. Yêu cầu chưa xong không được nhớ qua lần mở app sau.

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
