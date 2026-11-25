# Chỉnh độ nhận diện chữ của OCR được không? (2026-11-25)

Câu hỏi của người dùng: có chỉnh được độ nhận diện chữ của OCR không, nếu được thì đưa vào cài đặt.

## Những gì chỉnh được
- **Windows OCR (`Windows.Media.Ocr`) không có tham số độ nhạy hay ngưỡng tin cậy.** API chỉ nhận ảnh + ngôn ngữ,
  không trả điểm tin cậy cho từng dòng. Giới hạn duy nhất là `OcrEngine.MaxImageDimension` = 10000 px.
- Thứ duy nhất thay đổi được kết quả là **ảnh đưa vào**. Báo cáo `2026-11-20-opencv-ocr.md` đã cho thấy tăng tương
  phản, làm nét, nhị phân hóa đều **tệ hơn** ảnh gốc. Còn lại là **phóng to ảnh**, phép đo dưới đây.
- RapidOCR có ngưỡng điểm, nhưng đây là engine thử nghiệm, chậm (~5 s/ảnh), không có trong bản exe → không đưa vào.

## Đo: phóng ảnh trước Windows OCR
Script: `small_text.py` (scratch). Dữ liệu: 6 ảnh toàn màn hình `spikes/ocr/data/full` (37 dòng mong đợi, 2048×942).
Các ảnh được thu nhỏ để giả lập chữ nhỏ (cửa sổ game nhỏ, màn hình độ phân giải thấp), rồi phóng ×1 / ×1,5 / ×2 trước OCR.
Đếm số dòng đọc đúng (CER ≤ 0,1); ms là trung vị mỗi ảnh.

| Cỡ chữ (thu nhỏ ảnh) | ×1 | ×1,5 | ×2 | ×2,5–3 |
|---|---|---|---|---|
| Gốc (1,0) | **30** · 126 ms | 30 · 377 ms | 27 · 468 ms | 31 · 1001 ms |
| 0,75 | **30** · 49 ms | 30 · 124 ms | 30 · 199 ms | 26 · 400 ms |
| 0,6 | 28 · 35 ms | 29 · 84 ms | **30** · 128 ms | 31 · 264 ms |
| 0,5 | 28 · 27 ms | **31** · 65 ms | 30 · 100 ms | 30 · 221 ms |
| 0,4 | 28 · 35 ms | 29 · 91 ms | **30** · 102 ms | 30 · 155 ms |
| 0,33 | 21 · 49 ms | 26 · 60 ms | **28** · 97 ms | 26 · 125 ms |

## Kết luận
- Chữ cỡ thường: phóng to **không giúp**, có khi tệ hơn (×2: 27/37) và chậm 2–4 lần → mặc định giữ ×1.
- Chữ nhỏ: phóng ×1,5–×2 đọc thêm được 2–7 dòng / 37 (rõ nhất khi chữ rất nhỏ: 21 → 28).
- Không có mức nào tốt cho mọi cỡ chữ, nên để người dùng chọn: cài đặt **"Độ nhận diện chữ"**
  (Thường — nhanh ×1 | Chữ nhỏ ×1,5 | Chữ rất nhỏ ×2), áp dụng cho Windows OCR ở cả dịch 1 lần lẫn Live, đổi là có
  hiệu lực ngay (không tải lại model). Tọa độ dòng được chia lại về pixel ảnh gốc; ảnh không bao giờ vượt 10000 px.
