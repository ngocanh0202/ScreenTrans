# Spike Windows: Hy-MT2-1.8B vs Opus CT2 (2026-11-24)

Tiếp nối `2026-11-24-hy-mt2-1.8b-mobile-eval.md` (kết luận: không đưa lên mobile). Spike này đo trên Windows
theo yêu cầu người dùng: đủ 25 câu `SAMPLES` + 10 câu thật từ `translations.jsonl` + đoạn dài, kèm bảng A/B mù.

## Cách đo

- **Hy-MT2**: `llama-server` b12359, Q4_K_M, 6 luồng, prompt theo model card (xem báo cáo mobile).
- **Opus base**: `Ct2Translator` (`opus-mt-en-vi` tải từ manifest, beam 2, intra_threads 2) — engine mặc định hiện tại.
- Cùng máy i5-10300H. 35 hàng: 25 câu mẫu + 10 câu thật gần nhất trong log (đánh dấu REAL).
- Bảng chấm mù: `docs/superpowers/reports/2026-11-24-hy-mt2-windows-ab.html` (A/B xáo theo seed 20261124;
  đáp án + số liệu đầy đủ: `docs/superpowers/reports/2026-11-24-hy-mt2-windows-results.json`).

## Tốc độ

| Phép đo | Opus CT2 | Hy-MT2 Q4_K_M |
|---|---|---|
| Trung bình 35 câu | **0,09 s/câu** | **1,63 s/câu** (~18×) |
| Đoạn 35 từ (3 câu, `SAMPLES[16:19]`) | 0,24 s | 5,74 s |

Hy-MT2 chỉ phù hợp **one-shot** (chấp nhận chờ ~2 s/câu, ~6 s/đoạn ngắn); **không** dùng cho Live.

## Chất lượng (quan sát trước khi chấm mù)

Hy-MT2 thắng rõ ở đúng các lỗi nền của Opus:

| EN | Opus | Hy-MT2 |
|----|------|--------|
| Your inventory is full. Discard an item to continue. | "Đã đầy đủ, thẻ tín dụng cần tiếp tục." (vô nghĩa) | "Hàng tồn kho của bạn đã đầy rồi. Hãy vứt bỏ một món đồ để có thể tiếp tục." |
| Hold your horses, we're not there yet! | "Giữ yên ngựa…" (dịch chữ) | "Đừng vội, chúng ta còn chưa đến nơi đâu!" |
| It's raining cats and dogs out there. | "Ngoài kia toàn là lũ mèo và lũ chó." | "Trên kia đang có mưa lớn." (đúng ý, hơi gượng) |
| Level up! Your attack has increased by five. | "Cuộc tấn công của anh đã tăng lên 5 lần." (sai số) | "Nâng cấp lên mức cao hơn! Sức tấn công của bạn đã tăng thêm 5 điểm." |
| The ritual must be finished before the clock strikes midnight… | "…trước khi buổi họp bắt đầu vào nửa đêm…" (sai) | "Buổi lễ phải hoàn thành trước khi đồng hồ điểm nửa đêm…" |
| REAL: Attempt 6 - retrying in 7s | "6 tháng 4 - 4 / 12 / 12" (vô nghĩa) | "Thử lần 6 – tiếp tục thử lại trong 7 giây" |
| REAL: Attempt 6 - retrying in 2s | "& 2" | "Thực hiện lần 6 – tái thử trong 2 giây" |

Lỗi của Hy-MT2: "Let's call it a day" → "…kết thúc buổi **học** này thôi" (sai ngữ cảnh); "Who goes there? State
your name and business." → lược "business"; đại từ "của bạn" hơi cứng; input mojibake thì cả hai đều hỏng.
Các câu REAL trong log chủ yếu là chữ hệ thống/dev của chính máy người dùng (không phải thoại game) — hạn chế
của tập này, cần chấm thêm khi có dữ liệu game thật từ mobile (📊 Dữ liệu).

## Verdict của người dùng (chấm mù 2026-11-24)

**Hy-MT2 thắng 24/33 hàng (73%), Opus thắng 9, 2 hàng cả hai đều không ổn** (#30, #31 — input "Attempt 6 -
retrying in 2s/Is" lỗi OCR). Chi tiết từng hàng trong `2026-11-24-hy-mt2-windows-results.json` (`user_picks`).
Người dùng chọn Opus ở một số câu dù Opus dịch chữ/sai nhẹ (#9, #13), cho thấy sở thích cá nhân quyết định cuối
cùng — nhưng tổng thể 24–9 là đủ rõ để đi tiếp.

## Kết luận spike

- **Chất lượng: Hy-MT2 vượt rõ Opus** trên tập mẫu (thành ngữ, câu UI game, câu hệ thống ngắn) — đúng mục tiêu
  "dịch tự nhiên" của roadmap. Đã chấm mù xong: 24–9.
- **Tốc độ: chậm ~18× Opus** → chỉ đề xuất làm lựa chọn "chất lượng (chậm)" cho **one-shot Windows**, giữ Opus
  cho Live và mặc định; **không mobile** (xem báo cáo mobile).
- Việc tích hợp (engine sidecar `llama-server` + format `gguf` trong `models/export` / manifest + tải Q4_K_M
  1,13 GB) là project riêng, làm **sau** auto-update nightly (`docs/superpowers/specs/2026-11-24-nightly-auto-update-design.md`).
