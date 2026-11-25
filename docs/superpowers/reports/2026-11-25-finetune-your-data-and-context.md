# Fine-tune bằng dữ liệu của bạn + model nhiều input / ngữ cảnh game (2026-11-25)

Câu hỏi của người dùng: (1) chỉnh `training/kaggle_finetune.ipynb` để khi đưa dữ liệu của mình vào train thêm thì model
không bị "rối", và dữ liệu nên như thế nào; (2) model nhiều input có hợp với mobile không; (3) model offline hiện tại
có thể dịch chuẩn hơn nếu có ngữ cảnh game không.

## 1. Notebook trước khi sửa: vì sao dữ liệu thêm vào dễ làm model rối hoặc vô tác dụng

| Vấn đề | Hậu quả |
|---|---|
| `EXTRA_TSV` được nối thẳng vào ~1 triệu cặp dữ liệu mở | Dữ liệu của bạn chiếm < 1 %: gần như không học được gì, mà vẫn tốn vài giờ GPU |
| Không lọc / bỏ trùng / bỏ câu mẫu đánh giá trong `EXTRA_TSV` | Dòng hỏng (OCR rác, chưa dịch) đi thẳng vào model; câu mẫu `SAMPLES` lọt vào train thì phần so sánh CŨ/MỚI vô nghĩa |
| Chỉ chấm trên dev dữ liệu mở; chọn checkpoint theo điểm đó | Không biết model có giỏi hơn trên chính loại câu của bạn không; checkpoint "tốt nhất" có thể là trước khi học được dữ liệu của bạn |
| `eval_steps=2000` cố định | Một lần train nhỏ (vài nghìn bước) gần như không được chấm giữa chừng |
| Luôn bắt đầu từ `opus-mt-en-vi` gốc | Lần thêm dữ liệu sau bỏ mất những gì lần trước đã học |
| Không có placeholder trong dữ liệu | App thay thuật ngữ bằng `[0]`, `[1]`… trước khi dịch; Opus chỉ giữ được 7/10 (`windows/app/glossary.py`) |

## 2. Đã sửa (notebook sinh từ `training/make_finetune_notebook.py`, xử lý dữ liệu trong `training/extra_data.py`)

- **Làm sạch** dữ liệu của bạn bằng cùng bộ lọc như dữ liệu mở (rỗng, chưa dịch, tỉ lệ độ dài lạ, URL), bỏ trùng,
  bỏ câu mẫu đánh giá; in thống kê bị loại bao nhiêu và vì sao. Dưới 200 cặp dùng được thì dừng.
- **Giữ riêng `EXTRA_DEV` (300) cặp** của bạn làm tập chấm "game" — không bao giờ train. Chọn checkpoint tốt nhất và
  early stopping (dừng sau 3 lần chấm không tiến bộ) theo **chrF trên dữ liệu của bạn**.
- **Trộn chống quên (rehearsal):** dữ liệu của bạn lặp `EXTRA_REPEAT` lần (tự động: 3× dưới 5k cặp, 2× dưới 20k, 1×
  từ 20k) + mẫu ngẫu nhiên dữ liệu mở = `GENERAL_PER_EXTRA` (2) cặp mỗi cặp của bạn, tối thiểu `MIN_GENERAL` (20k).
- **Học nhẹ tay:** LR 2e-5 (thay 5e-5), 3 epoch (early stopping thường dừng sớm hơn), warmup 5 %,
  `label_smoothing 0.1`, chấm ~8 lần mỗi lần train dù nhỏ hay lớn.
- **Cảnh báo quên tiếng Anh chung:** nếu chrF trên dev dữ liệu mở giảm hơn `MAX_GENERAL_DROP` (1,0) so với model ban
  đầu → in WARNING kèm cách chỉnh.
- **`START_FROM`:** train tiếp từ model đã train trước (repo HF, kể cả private với `HF_TOKEN`), và so sánh với chính
  model đó (model mới chỉ đáng dùng khi hơn model bạn đang dùng).
- **Placeholder:** `PLACEHOLDER_RATE` (15 %) cặp có tên giữ nguyên được nhân bản với tên thành `[0]`, để model học
  chép nguyên placeholder; cuối notebook in thử 3 câu có `[0]`/`[1]`.
- Đọc được file **hoặc cả thư mục**; `.tsv/.txt` (`en<TAB>vi`) và `corrections.jsonl` của app. Bỏ qua
  `translations.jsonl` (đó là bản dịch máy — train lại trên lỗi của chính model chỉ làm lỗi cứng thêm).
- Đã chạy thử toàn bộ cell dữ liệu + train + so sánh trên CPU với một Marian tí hon (transformers 4.57): đúng tên
  điểm `eval_game_chrf`/`eval_general_chrf`, câu mẫu bị loại, early stopping chạy. Kaggle có thể dùng transformers 5.

## 3. Dữ liệu mình cần từ bạn

**Định dạng.** UTF-8, mỗi dòng `câu tiếng Anh<TAB>câu tiếng Việt`, không header. Cột thứ 3 trở đi được bỏ qua (có thể
ghi tên game / người nói / câu trước để dùng về sau — xem mục 5). Hoặc đưa thẳng `corrections.jsonl` của app.
Đưa lên Kaggle làm Dataset **riêng tư**, đặt `EXTRA_TSV = "/kaggle/input/<dataset>"`.

**Đơn vị:** một câu, hoặc một dòng thoại ngắn (1–2 câu) — đúng như app gửi đi dịch (app tách câu trước khi dịch).
Không gộp cả đoạn dài vào một dòng.

**Chất lượng quan trọng hơn số lượng:**
- Tiếng Việt tự nhiên, đúng nghĩa (không tóm tắt, không thêm ý).
- **Nhất quán**: cùng một nhân vật xưng hô giống nhau giữa các câu (Vertin–Sonetto: chị–em…); cùng thuật ngữ dịch
  giống nhau và giống bảng thuật ngữ của app; tên riêng giữ nguyên ở cả hai bên.
- Đa dạng: thoại nhân vật, câu hệ thống/UI ("Inventory is full"), mô tả vật phẩm, nhiệm vụ, câu cảm thán ngắn.
- Bỏ: dòng OCR lỗi, dòng chỉ có số/ký hiệu, bản dịch máy chưa sửa.

**Số lượng:** dưới ~1k cặp gần như không thấy khác biệt; **2k–5k** bắt đầu thấy giọng văn/thuật ngữ của bạn;
**10k–50k** là tốt. Notebook tự chỉnh số lần lặp theo số lượng.

**Giấy phép:** dữ liệu từ LLM hoặc chữ trong game → model **riêng tư** (notebook đã chặn đưa lên repo public / danh
sách model của app).

## 4. Model nhiều input (đưa câu trước làm ngữ cảnh) có hợp với mobile không?

Hiểu "nhiều input" là: ngoài câu cần dịch, model đọc thêm 1–2 câu thoại trước (và/hoặc người nói).

**Đo chi phí** (CTranslate2 int8, 2 luồng như điện thoại, cùng 20 token đầu ra; máy có tải nền nên chỉ tin tỉ lệ):

| Đầu vào | Token vào | Thời gian so với 1 câu |
|---|---|---|
| 1 câu | 17 | 1,00× |
| + 1 câu trước | 32 | ~1,04–1,05× |
| + 2 câu trước | 47 | ~1,08–1,13× |

Phần tốn thời gian là bộ giải mã sinh từng token đầu ra, không phải bộ mã hóa đọc đầu vào. Trên POCO X8 Pro
(53 ms/câu) ước ~58–60 ms/câu, RAM/dung lượng model không đổi (vẫn Marian 75M, ONNX 131 MB).
→ **Về tốc độ và tài nguyên: hợp với mobile.** Khác với LLM nhận ngữ cảnh qua prompt (Hy-MT2-1.8B: 1,13 GB,
~1,6 s/câu trên laptop — đã kết luận không hợp mobile, `2026-11-24-hy-mt2-1.8b-mobile-eval.md`).

Điều kiện: phải **train lại** để model biết "đọc ngữ cảnh nhưng chỉ dịch câu cuối"; Opus hiện tại sẽ dịch luôn cả
câu ngữ cảnh. Và cả hai app phải gửi đầu vào theo đúng định dạng đó.

## 5. Model offline hiện tại có dịch chuẩn hơn nhờ ngữ cảnh game không?

- **Như hiện tại: không.** `opus-mt-en-vi` dịch từng câu độc lập; nó chưa từng thấy ngữ cảnh khi train, nối câu trước
  vào chỉ làm nó dịch cả cụm.
- **Ngữ cảnh offline đang có tác dụng ngay** (không cần train): bảng thuật ngữ theo game (giữ nguyên / dịch cố định),
  câu bạn đã sửa (`overrides`, dùng lại nguyên văn), tên riêng tự học, tách tên người nói. Đây là cách rẻ nhất để
  "chuẩn theo game".
- **Fine-tune bằng dữ liệu của bạn (mục 2–3)** dạy model giọng văn, thuật ngữ và thói quen xưng hô **phổ biến** trong
  game — nhưng vẫn từng câu, nên không biết câu này ai nói với ai.
- **Model ngữ cảnh thật** (khả thi, chi phí ở mục 4): input `<người nói> câu trước <sep> câu hiện tại` → chỉ dịch câu
  hiện tại. Lợi ích lớn nhất cho tiếng Việt là **xưng hô** (anh/em/chị/tôi/cậu), mà xưng hô phụ thuộc *ai nói với ai*
  hơn là câu trước. Cần dữ liệu thoại **theo thứ tự, có tên người nói**, bản dịch xưng hô nhất quán — app hiện
  **chưa ghi** người nói / câu trước vào `translations.jsonl` / `corrections.jsonl`.

**Đề xuất (chưa làm, chờ duyệt):**
1. Bây giờ: fine-tune từng câu với dữ liệu của bạn bằng notebook đã sửa.
2. Bắt đầu ghi thêm `speaker` và câu trước vào log của app (Windows + Android) để tích dữ liệu ngữ cảnh; `distill_data`
   đã gửi ngữ cảnh cho LLM nên có thể xuất kèm.
3. Khi có ~10k+ dòng thoại có ngữ cảnh: train biến thể "người nói + 1 câu trước", chấm mù với model từng câu, rồi mới
   đổi pipeline của cả hai app (định dạng input phải giống hệt nhau giữa Python và Kotlin, kèm fixtures dùng chung).
