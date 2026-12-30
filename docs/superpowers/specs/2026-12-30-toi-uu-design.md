# Tối ưu dịch: đo trước, chỉ làm thứ có lợi (2026-12-30)

Phần 2 của yêu cầu "thêm Hy-MT bản mới, rồi tối ưu thuật toán" ("tối ưu tất cả nhé"). Danh sách ban đầu có sáu mục. Mỗi mục được đo
trước; mục nào không cho kết quả tốt hơn thì bỏ.

## Kết quả đo và quyết định

Máy đo: Core Ultra 5 225H, 14 nhân; Hy-MT3-1.8B Q4_K_M, llama.cpp b12359, 4 luồng.

| Mục | Đo được | Quyết định |
|---|---|---|
| Thuật ngữ trong prompt của Hy-MT | 12 câu tự viết. Không làm gì: đúng 3/12. Giữ chỗ `[0]` như app đang làm: 12/12, tổng 17 giây. Prompt thuật ngữ: 12/12, tổng 30 giây | **Bỏ.** Cách đang dùng đúng bằng và nhanh hơn |
| Câu trước làm ngữ cảnh | 5 câu tự viết. Đổi được một đại từ, nhưng một câu bị dịch lẫn cả câu ngữ cảnh; chậm hơn 0,6–1,8 giây mỗi câu | **Bỏ** |
| Số luồng CPU | 4 luồng: trung bình 1,90–1,92 giây/câu. 6 luồng: 1,79. 8 luồng: 1,80. 10 luồng: 1,89 | **Bỏ.** Nhanh hơn 6–7% mà lấy thêm 2–4 nhân của game |
| OCR đọc lệch vẫn dùng lại bản dịch cũ | 178 câu đã ghi trên máy: 17 câu gần giống một câu trước đó, chỉ 1 câu lệch vì ký tự nhìn giống nhau | **Bỏ.** Gộp 16 câu kia là dịch sai |
| Hiện dần khi dịch vùng | Hy-MT mất khoảng 2 giây/câu; hiện nay vùng 4 câu chờ khoảng 8 giây mới thấy chữ nào | **Làm** |
| Bỏ dở câu cũ | Khi chữ đổi, câu mới phải chờ câu cũ dịch xong (tới 3,9 giây trên máy đo) | **Làm** |
| Nhớ bản dịch qua lần mở app (Android) | Windows đã có. Android dịch lại từ đầu sau mỗi lần mở; với Hy-MT3 là vài giây mỗi câu | **Làm** |

## Hiện dần khi dịch vùng (Windows + Android)

- Chỉ khi Hy-MT đang dịch. Bộ dịch khác đủ nhanh hoặc gửi một lần cả vùng.
- Mỗi câu xong thì thẻ "Đang dịch…" hiện các câu đã có, câu chưa có là "…". Xong hết thì hiện kết quả như bây giờ.
- Mỗi câu xong được nhớ ngay, nên hỏng giữa chừng không mất câu đã dịch. Trên Android, nếu Hy-MT hỏng giữa chừng thì
  Marian dịch lại cả vùng như trước nay; các câu Hy-MT đã xong vẫn được nhớ cho lần sau.
- Lịch sử chỉ ghi kết quả cuối.

## Bỏ dở câu cũ (Windows + Android)

- Đọc trả lời của `llama-server` theo từng phần (`stream`). Sau mỗi phần, hỏi xem câu này còn ai chờ không; không thì đóng kết nối,
  `llama-server` tự dừng. Model vẫn ở trong bộ nhớ.
- Windows: thoát app, bấm dịch lại, đổi bộ dịch; Live đã có chữ mới chờ dịch mà không câu nào của lượt cũ còn trên màn hình. Android: bấm dịch lại, đổi bộ dịch.
- Trả lời đứt giữa chừng (không có dấu kết thúc) hoặc bị cắt vì quá dài là lỗi, không bao giờ là bản dịch. Áp dụng cho cả Windows.

## Nhớ bản dịch qua lần mở app (Android)

- Một file trong `noBackupFilesDir`: nằm ngoài sao lưu của Android và cả bản **Sao lưu dữ liệu…** của app (bản này có `history/`). Mỗi dòng một bản dịch, chỉ ghi thêm; mở app thì
  đọc và viết gọn lại khi quá dài. Giữ 5.000 bản, như bộ nhớ hiện nay.
- Theo công tắc **Lịch sử**: app đã hứa khi tắt thì câu mới chỉ giữ tới lúc thoát. Tắt thì không ghi. Xóa lịch sử, của một
  game hay mọi game, thì xóa luôn cả file: bản dịch được nhớ không ghi là của game nào.
- File hỏng, thiếu chỗ, không ghi được: dịch vẫn chạy bình thường.
- Bản dịch được nhớ theo model, phiên bản và bảng thuật ngữ như hiện nay, nên đổi thuật ngữ hay model thì không dùng nhầm. Model Marian
  tải về được cập nhật mà giữ nguyên tên, nên phiên bản của nó phải nằm trong khóa.

## Cách đã cân nhắc

- Hiện dần từng chữ thay vì từng câu: chữ nhảy liên tục và phải vẽ lại nhiều lần; từng câu là đủ.
- SQLite cho Android: chắc hơn nhưng phần lõi chạy test trên máy tính không có; file chỉ-ghi-thêm đơn giản hơn và mất tối đa dòng cuối.

## Kiểm chứng

Test tự động trên cả hai app. Đo với Hy-MT3 thật: thời gian tới câu đầu của một vùng 4 câu, và thời gian từ lúc bỏ câu cũ tới lúc model
rảnh. Kết quả ghi vào `docs/superpowers/reports/2026-12-30-toi-uu.md`.
