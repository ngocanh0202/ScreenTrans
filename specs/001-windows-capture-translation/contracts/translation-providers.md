# Hợp đồng bộ dịch

## Chọn bộ dịch và gọi từ pipeline

| ID | Tên UI | Chế độ một lần | Live | Dữ liệu gửi ra Internet khi dịch |
|---|---|---|---|---|
| `firefox` | Firefox Translations | Có | Có | 0 |
| `google` | Google Dịch | Có | Có | Chỉ câu OCR cần dịch và thông số cặp ngôn ngữ |
| `hy-mt` | Hy-MT2-1.8B · tải theo yêu cầu | Có | Có | 0 |

Giữ các bộ dịch cũ và ID cũ. Bộ chọn dùng danh sách hỗ trợ theo chế độ và giữ độc lập hai giá trị trong hồ sơ. Giao diện nhận trạng thái sẵn sàng, nơi xử lý, tên thực sự tạo kết quả và lỗi có hướng xử lý. Chuẩn bị mô hình là thao tác riêng, có thể yêu cầu mạng.

Dùng giao diện batch `Translator.translate(list[str])` hiện có tại biên xử lý văn bản. Đầu ra giữ đúng số lượng, thứ tự và vị trí đầu vào rỗng. Thời hạn yêu cầu và huỷ do worker quản lý. Trạng thái sẵn sàng của bộ đang chọn độc lập với trạng thái tải mô hình của các bộ khác. Nếu bộ mới lỗi hoặc chưa cấu hình thì báo rõ và cho đổi bộ hoặc thử lại. Đổi bộ làm mất hiệu lực các phần dịch chờ từ bộ trước. Đường fallback tự động của các bộ cũ vẫn chạy như hiện tại, với nhãn bộ thực sự tạo kết quả.

## Google Cloud Translation Basic

- Chỉ gọi `POST https://translation.googleapis.com/language/translate/v2` qua TLS. Dùng tiêu đề `X-Goog-Api-Key` và lấy khóa từ kho DPAPI hiện có. Từ chối chuyển hướng khi gửi khóa.
- JSON gồm `q` theo thứ tự, `source: en`, `target: vi` và `format: text`. `q` chỉ gồm các câu nhận dạng cần gửi, sau bước làm sạch văn bản. Không đưa token bảng thuật ngữ, bối cảnh, tên nguồn, ID máy, lịch sử, tọa độ hay ảnh vào payload. Các sửa tay và cache được áp dụng tại máy.
- Lấy kết quả từ `data.translations[].translatedText` và kiểm số phần tử trước khi ghép. Chia batch dưới giới hạn 128 chuỗi và 100 KB của dịch vụ, đặt mục tiêu tối đa 5.000 ký tự mỗi request để giảm độ trễ. Khi vượt quota, lỗi xác thực hoặc timeout, hiển thị nguyên nhân phù hợp. Log kỹ thuật không in payload, khóa hoặc URL có khóa.
- Kiểm thử HTTP giả ở CI. E2E thực yêu cầu khóa người dùng tự cung cấp và thao tác chọn Google Dịch. Không dùng khóa chung của nhà phát triển.

[REST Basic v2](https://docs.cloud.google.com/translate/docs/reference/rest/v2/translate) · [Xác thực REST bằng header](https://docs.cloud.google.com/docs/authentication/rest#api-keys) · [Giới hạn](https://docs.cloud.google.com/translate/quotas)

## Bộ dịch tại máy

Firefox dùng mô hình EN → VI `base-memory` v3.0 của Mozilla với tiến trình Bergamot WebAssembly 0.4.9. Helper giữ một mô hình đã nạp và dùng stdio với thông điệp JSON UTF-8 theo dòng. Mỗi yêu cầu có ID và batch văn bản theo thứ tự. Phản hồi có cùng ID và batch kết quả hoặc lỗi. Giữ chẩn đoán ở stderr. Khi quá hạn hoặc helper dừng, worker vô hiệu yêu cầu cũ và có thể khởi động lại khi người dùng thử lại.

Bộ chạy cục bộ chỉ nhận văn bản, dùng mô hình đã cài và trả kết quả theo batch vào worker. Gói đã chuẩn bị phải chạy được khi ngắt kết nối mạng. Biên nội bộ phân biệt thiếu tệp, tệp hỏng, đang nạp, bộ chạy đã dừng và quá thời hạn. Khi thoát app, ngừng nhận yêu cầu và dọn tiến trình con trong hạn thoát của phiên.

Hy-MT dùng gói GGUF của Tencent và `llama-server` do app khởi động ở địa chỉ loopback. Lệnh dịch dùng hướng dẫn EN → VI theo model card. Không mở port công khai hoặc dùng URL Custom server cho engine này. Giữ nguyên định danh runtime và model đã xác minh khi tạo namespace cache.

[Mô hình Mozilla](https://github.com/mozilla/translations) · [Tencent GGUF](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF) · [llama-server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
