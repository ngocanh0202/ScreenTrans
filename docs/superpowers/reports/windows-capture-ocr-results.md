# Đo OCR trên ba kích thước ảnh Windows

Đo ngày 29 tháng 11 năm 2026 trên Windows x64 build 26200, CPU Intel64 Family 6 Model 165. Tập đối chứng gồm 30 ảnh tổng hợp có văn bản chuẩn, chia đều cho vùng thoại 550 × 140, cửa sổ 960 × 540 và màn hình 1920 × 1080. Các nhóm có chữ nhỏ, ít tương phản, nghiêng và phông cách điệu. Dùng một lượt khởi động, sau đó đo một lần trên mỗi ảnh. CER tính trên toàn bộ ký tự chuẩn của từng nhóm và bao gồm dấu câu. [Manifest bộ ảnh](../../../windows/tests/fixtures/capture_ocr/manifest.json) · [Công cụ đo](../../../windows/scripts/benchmark_ocr.py)

| Bộ OCR | CER chung | Trung vị | p95 | Vùng thoại CER | Cửa sổ CER | Màn hình CER |
|---|---:|---:|---:|---:|---:|---:|
| Windows OCR, winocr 0.0.15 | 0,00% | 19,7 ms | 98,0 ms | 0,00% | 0,00% | 0,00% |
| RapidOCR 1.4.4, PP-OCRv4 | 0,48% | 448,0 ms | 1.311,9 ms | 1,45% | 0,00% | 0,00% |
| RapidOCR 3.10.0, PP-OCRv6 Small | 19,56% | 655,5 ms | 2.689,5 ms | 0,00% | 0,00% | 58,67% |

Windows OCR phù hợp làm mặc định cho Live và toàn màn hình trên tập này. PP-OCRv6 Small đọc chính xác các ảnh vùng và cửa sổ, với trung vị 335,2 ms và 655,5 ms tương ứng. Ở ảnh toàn màn hình, detector PP-OCRv6 bỏ sót chữ ở một số ảnh. PP-OCRv6 vẫn là lựa chọn cho dịch một lần khi cần đối chiếu chữ nhỏ hoặc cách điệu. Kết quả trên ảnh tổng hợp cần được đối chiếu thêm với chữ trong game thực tế.

RapidOCR 3.10.0 nạp `PP-OCRv6_det_small.onnx` và `PP-OCRv6_rec_small.onnx`. RapidOCR 1.4.4 chạy trong môi trường Python riêng. Chạy `windows/scripts/benchmark_ocr.py` với mỗi lựa chọn `windows`, `v4` hoặc `v6` và một đường dẫn JSON đầu ra để tái lập số liệu từng ảnh.
