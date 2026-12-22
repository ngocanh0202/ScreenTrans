# Phụ đề dịch sẵn và bỏ "Phân tích game" (2026-12-22)

## Mục đích

Người dùng có bản dịch tiếng Việt làm sẵn cho một game, ví dụ na-hook trích chữ từ file game rồi dịch. ScreenTrans dùng
OCR để nhận ra đoạn tiếng Anh đang hiện, rồi vẽ đúng đoạn tiếng Việt đã dịch sẵn lên đó, không gọi model AI.

Game có khung thoại cuộn được: toàn bộ chữ đã nằm sẵn trong khung, nhưng mỗi lúc chỉ thấy được một đoạn. Bản dịch phải
**cuộn theo** khung của game, tiếng Anh và tiếng Việt dài ngắn khác nhau thì vị trí được quy đổi theo độ dài.

File phụ đề được chia sẻ qua Hugging Face. Chỉ app Windows tải lên được; cả Windows và Android tải về, từ một danh sách
hiện tên game, version và dung lượng.

Cùng đợt: bỏ hẳn tính năng "Phân tích game" (Windows), người dùng không dùng tới.

## Quyết định của người dùng

1. Mỗi mục trong file là **nguyên một đoạn**, không chia câu.
2. Cuộn theo bằng cách **B: neo theo đoạn nhỏ** (các dòng trống), rồi tỉ lệ bên trong đoạn. Số đoạn hai bên khác nhau
   thì quy đổi theo tỉ lệ toàn văn.
3. Chia sẻ qua Hugging Face; chỉ Windows tải lên; danh sách tải về có tên game, version, dung lượng.
4. na-hook sẽ có lệnh xuất file theo định dạng này (issue người dùng tự tạo).
5. Làm cả Windows và Android.

## Định dạng file (version 1)

JSON UTF-8, đúng như issue na-hook:

```json
{
  "format": "screentrans-subtitles", "version": 1,
  "game": { "title": "Reverse: 1999", "exe": "reverse1999.exe", "version": "2.3.0" },
  "source_lang": "en", "target_lang": "vi", "generator": "na-hook 0.12.0",
  "entries": [ { "en": "Đoạn 1\n\nĐoạn 2", "vi": "…" } ]
}
```

- Từ chối: `format` khác, `version` > 1, không có `entries` nào có cả `en` và `vi` khác rỗng.
- Bỏ qua lặng lẽ: entry thiếu `en`/`vi`; `en` trùng (giữ entry đầu).
- Chữ là chữ người chơi thấy: markup đã bỏ, xuống dòng thật. Placeholder (`{0}`, `{name}`, `%d`, `%s`, `%1$s`) bị bỏ khi
  so khớp.

## So khớp (luật chung, fixture `shared/fixtures/subtitles/`)

- **Từ:** chữ thường (`lower()` / `lowercase(Locale.ROOT)`), mỗi từ là một dãy chữ cái hoặc chữ số liền nhau (Unicode).
  Placeholder (`{…}`, `%s`, `%d`, `%1$s`, `%@`) bỏ trước khi tách từ; giá trị thật của nó trên màn hình chỉ làm hỏng vài
  cụm quanh nó, đoạn dài vẫn khớp.
- **Đoạn nhỏ:** tách bằng một dòng trống (`\n` + khoảng trắng + `\n`).
- **Chỉ mục:** mỗi cụm 3 từ liền nhau của mỗi entry → (entry, vị trí từ). Cụm xuất hiện quá 64 lần trong cả file (câu
  rất phổ biến) không được bầu.
- **Khớp chữ OCR:** đổi chữ đang thấy thành dãy từ `w` (n từ). Dưới 4 từ thì không khớp. Mỗi cụm 3 từ thứ k của `w` bầu
  cho (entry, vị trí − k). Lấy cặp nhiều phiếu nhất. Hòa phiếu thì lấy entry ít cụm hơn (tỉ lệ phiếu cao hơn), vẫn hòa
  thì entry đứng trước, rồi vị trí nhỏ hơn. Phải có ít nhất `max(2, ceil(0,4 × (n − 2)))` phiếu, không thì không khớp.
- **Vị trí:** từ đầu `s = max(0, vị trí)`, từ cuối `e = min(số từ − 1, vị trí + n − 1)` (vị trí có thể âm khi chỉ thấy đuôi đầu entry).
- **Sang tiếng Việt** (số nguyên, hai nền tảng ra cùng kết quả):
  - Vị trí từ `t` nằm trong đoạn nhỏ thứ i (từ `a_i`, dài `L_i` từ). Nếu số đoạn tiếng Anh bằng số đoạn tiếng Việt thì
    ký tự tiếng Việt là `b_i + (t − a_i) × M_i // L_i`, với `b_i` là chỗ bắt đầu và `M_i` là độ dài (ký tự) của đoạn
    tiếng Việt thứ i.
  - Số đoạn khác nhau: `t × len(vi) // số từ`.
- **Bản dịch cần vẽ:** từ ký tự của `s` đến ký tự của `e + 1` (`e` là từ cuối thì đến hết). Đầu đang giữa một từ thì lùi về
  đầu từ đó; cuối đang giữa một từ thì tiến tới hết từ đó; bỏ khoảng trắng hai đầu. Thấy từ đầu tiên của entry (`s = 0`) thì bắt đầu từ ký tự 0.

## Hiển thị

- **Live** (Windows `LiveController`, Android `LiveSession`): mỗi vùng ghép các khối chữ (không phải tên) theo thứ tự đọc
  rồi so khớp.
  - **Khớp:** bỏ các khối dịch máy của vùng đó, vẽ **một khối** phủ hộp bao các khối chữ, nội dung là đoạn tiếng Việt vừa
    tính. Cỡ chữ, màu và dòng lấy như hiện nay. Không gửi gì cho bộ dịch. Mỗi lần cuộn, OCR đọc lại thì khối vẽ lại
    theo đoạn mới.
  - **Không khớp:** vùng đó dịch máy như bình thường, vì file có thể không phủ hết game.
- **Dịch một lần** (vùng, toàn màn hình): cùng luật trên toàn ảnh. Khớp thì kết quả là một đoạn có bản dịch sẵn (cộng các
  dòng tên), không gọi bộ dịch.
- **Trang chính:** thẻ "Phụ đề dịch sẵn" ghi "Tên game · version · N đoạn" hoặc "Chưa có (dùng bộ dịch)", kèm nút
  "Phụ đề…".

## Lưu và gắn vào game

- Mỗi game có tối đa một file: `<data_dir>/subtitles/<mã hồ sơ>.json` (Android: `filesDir/subtitles/`). Có file là đang
  dùng. "Bỏ phụ đề" xóa file.
- Nhập từ file hoặc tải về đều gắn vào **game đang chọn**. Windows chưa chọn nguồn thì gắn theo `game.exe`; không có
  `game.exe` thì báo chọn nguồn trước. Android luôn có game đang chọn.

## Hugging Face

- Repo dataset công khai, mặc định `anhbui02/screentrans-subtitles`. Windows cho sửa tên repo ở trang tải lên.
- `index.json` ở gốc repo:

  ```json
  {"version": 1, "subtitles": [{"id": "reverse1999.exe/2.3.0", "title": "Reverse: 1999", "exe": "reverse1999.exe",
    "version": "2.3.0", "file": "files/reverse1999.exe/2.3.0.json.gz", "size": 123456, "entries": 340,
    "sha256": "…", "updated": "2026-12-22"}]}
  ```

  - `size` và `sha256` là của file `.json.gz`.
  - `id` là `exe` (thiếu exe thì tên game viết thường, chỉ giữ chữ, số, `-`), thêm `/version` (trống thì `latest`).
  - Tải lên trùng `id` thì thay mục cũ.
- **Tải về** (cả hai nền tảng):
  - Đọc index qua `https://huggingface.co/datasets/<repo>/resolve/main/index.json`.
  - Mỗi dòng ghi "Tên game · version" và bên dưới "dung lượng · N đoạn · ngày".
  - Tải file, kiểm `sha256`, giải nén, kiểm định dạng, rồi lưu cho game đang chọn.
- **Tải lên** (chỉ Windows):
  - Token ghi của Hugging Face, lưu mã hóa trong `KeyStore` dưới tên `hf_write`.
  - Tên game và version điền sẵn từ file, sửa được.
  - Một commit qua API của Hugging Face gồm file `.json.gz` (dùng LFS khi API preupload yêu cầu) và `index.json` mới.
  - Repo chưa có thì tạo repo dataset công khai.

## Bỏ "Phân tích game" (Windows)

- Xóa `app/analysis/`, `app/gui/analysis_page.py` và các test của chúng.
- Gỡ khỏi các nơi gọi tới:
  - mục khay;
  - nút và tín hiệu ở cửa sổ chính;
  - tùy chọn tự phân tích trong Cài đặt;
  - `maybe_auto_analyse`;
  - `auto_overrides` trong payload `set_game` và trong `Pipeline`;
  - nhật ký câu đã gặp (`encounters`);
  - sổ tên người nói tự học (`SpeakerBook`).
- `postprocess` vẫn nhận `known_speakers`, giờ luôn rỗng: tên người nói chỉ còn dựa vào luật sẵn có.
- Không đụng câu người dùng tự sửa (`overrides`), thuật ngữ, `translations.jsonl` / `corrections.jsonl`.
- File cũ trong `data_dir` (nhật ký câu đã gặp, câu dịch tự động) để nguyên, chỉ không còn đọc.

## Không làm

- Không tách câu, không dịch máy phần còn thiếu trong một đoạn đã khớp.
- Không gửi phụ đề lên Hugging Face từ Android.
- Không tự cập nhật phụ đề đã tải khi repo có bản mới (người dùng tải lại).
