# Spike: model đa phương thức (đọc ảnh + dịch) cho thoại game (2026-11-25)

Câu hỏi của người dùng: model **multimodal** (nhận ảnh màn hình, không chỉ chữ) có giúp dịch đoạn hội thoại game ổn
hơn không, và có hợp với mobile không.

## Cách đo

- Model: **Qwen3-VL-2B-Instruct** GGUF chính thức (`Qwen3VL-2B-Instruct-Q4_K_M.gguf` 1,1 GB +
  `mmproj-…-Q8_0.gguf` 445 MB = **1,55 GB**). Đây là cỡ VLM nhỏ nhất đáng kể có tiếng Việt, và là model mà
  hướng dẫn chạy VLM trên Android của Arm dùng.
- llama.cpp (`llama-server` từ LM Studio), **chỉ CPU** (`-ngl 0 --no-mmproj-offload`, GPU để dành cho game như
  quy định của app), 4 luồng, i5-10300H. CPU điện thoại sẽ chậm hơn.
- Ảnh: 5 ảnh cắt khung thoại Reverse: 1999 (1180×160, giống vùng Live) + 6 ảnh toàn màn hình (2048×942), có chữ đúng.
- Hai cách: **A** — model tự đọc chữ, tự nhận người nói và dịch; **B** — đưa chữ (như OCR) + ảnh làm ngữ cảnh.
  So với pipeline hiện tại: chữ đúng → `opus-mt-en-vi` CT2.
- Script: `vlm_bench.py` (scratch); số liệu từng ảnh ở bảng dưới.

## Kết quả

**Đọc chữ: rất tốt.** 11/11 ảnh đọc đúng từng ký tự (CER 0), kể cả ảnh nền rối; 10/11 nhận đúng người nói (ảnh dẫn
truyện: không có người nói — đúng ở ảnh cắt, ảnh toàn màn hình thì lấy "The slender figure" làm người nói).

**Tốc độ: quá chậm.**

| Ảnh | Token ảnh + prompt | Đọc ảnh | Sinh chữ | Tổng / ảnh | Opus (chỉ dịch) |
|---|---|---|---|---|---|
| Cắt khung thoại 1180×160 | 274 | **13–19 s** | ~11 tok/s | **17–29 s** | 0,1–0,4 s |
| Toàn màn hình 2048×942 | 1945 | **138–225 s** | ~5–12 tok/s | **167–242 s** | 0,1–1,1 s |

Cách B ghi được 3–8 s chỉ vì server dùng lại phần ảnh đã xử lý ở cách A (cache); với ảnh mới, B cũng phải trả ~13–19 s
đọc ảnh như A. Trên điện thoại (ARM, ít luồng hơn) sẽ chậm hơn nữa, cộng 1,55 GB tải về và ~2 GB RAM.

**Chất lượng dịch: không hơn Opus một cách đáng tin.**

| EN | Opus | Qwen3-VL-2B |
|---|---|---|
| Her boredom was swept away by the invitation. | "Cô đã bị cuốn đi bởi lời mời." (mất "boredom") | "Thói **vui vẻ** của cô ấy được giải quyết…" (ngược nghĩa) |
| …her beloved doll was left behind | "con búp bê của cô yêu thích" | "chiếc **đồ chơi** yêu thích" (mất "búp bê") |
| A nightmare overly real. | "Một cơn ác mộng." | "Một **giấc mơ** quá thực." (mất "ác mộng") |
| She said she was going to talk to Madam Z… I haven't heard from her since then. | dịch câu đầu, **bỏ mất câu sau** | đủ hai câu, "Tôi chưa nghe từ cô ấy" (cứng) |
| The slender figure gets up. The lobby is as spacious… | "Con số đứng dậy." + bỏ một vế | "Người phụ nữ mảnh mai đứng dậy. Sảnh rộng như cũ…" (tốt) |

Qwen3-VL-2B dịch trôi chảy hơn và không bỏ câu (Opus bỏ câu khi nhận cả đoạn — app tách câu trước khi dịch nên ít gặp),
nhưng sai nghĩa từ quan trọng (boredom, nightmare, doll). Cách B còn chèn cả tên người nói vào bản dịch. Ảnh không giúp
thấy rõ: ngữ cảnh hình ảnh không sửa được lỗi từ vựng của một model 2B.

## Kết luận

- **Model đa phương thức chạy trên máy: không hợp với Live, không hợp với mobile.** 17–29 s mỗi khung thoại trên laptop
  (Live cần < 1 s; Opus trên POCO X8 Pro: 53 ms/câu), 1,55 GB, chất lượng dịch không hơn Opus. VLM lớn hơn (4B/8B) dịch
  tốt hơn nhưng còn chậm hơn.
- **Điểm mạnh thật của nó là *hiểu màn hình*:** đọc chữ chính xác và nhận ra ai đang nói. Đó là việc của một
  **analyser chạy nền** (không cần nhanh), không phải việc của bộ dịch thời gian thực.
- Hướng hợp lý: dùng model đa phương thức **qua mạng** (Gemini / GPT / Claude, key của người dùng — app đã có engine
  từ xa) làm **analyser**: thỉnh thoảng gửi ảnh + các câu đã gặp để tổng hợp nhân vật, giới tính, ai nói với ai, cách
  xưng hô, thuật ngữ → đưa vào bảng thuật ngữ và ghi chú game. Bộ dịch nhanh (Opus / model đã fine-tune) vẫn dịch
  từng câu. Cần người dùng duyệt thiết kế (chi phí gửi ảnh, quyền riêng tư).
