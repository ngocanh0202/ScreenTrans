# Hy-MT3-1.8B: model ngoại tuyến tùy chọn cho Windows và Android (2026-12-30)

Phần 1 của yêu cầu "thêm Hy-MT bản mới cho Android và PC, rồi tối ưu thuật toán". Phần 2 (tối ưu dịch, Live, OCR) có bản
thiết kế riêng, làm sau khi phần này xong.

## Mục đích

Người dùng muốn (theo lời họ): thêm model Hy-MT bản mới cho cả Android và PC, nằm trong nhóm model ngoại tuyến, ai muốn thì
tải về. Trên Android chạy bằng **tiến trình riêng**. Thêm Hy-MT3 trước, tối ưu sau.

Chưa hỏi được lý do trực tiếp. Suy ra: muốn bản dịch tự nhiên hơn Opus mà chữ không rời máy. Lần chấm mù 24/11, Hy-MT2 thắng
Opus 24–9.

## Mục tiêu

1. Trang Model của hai app có dòng **Tencent Hy-MT3-1.8B** trong nhóm Ngoại tuyến, có dung lượng, Tải về, Dùng, trạng thái.
2. Tải xong, bấm Dùng thì Dịch một lần dùng Hy-MT3 trên cả hai app. Trên Windows, Live cũng dùng.
3. Không tải thì không tốn gì ngoài phần tăng của APK. App không bao giờ tự tải.

## Không làm

- Không đổi model mặc định (`opus-mt-en-vi`), không tự chuyển người dùng Hy-MT2 sang Hy-MT3.
- Không thêm bản 7B, 30B, Q8_0. Không dùng GPU.
- Không đưa Hy-MT2 lên Android.
- Không đưa ngữ cảnh, ghi chú game, thuật ngữ vào prompt; không streaming, không đổi số luồng trên Windows (phần 2).

## Hỏng nếu

- Hy-MT3 làm app bị tắt, làm game giật rõ, hoặc người dùng không biết câu đang hiện do model nào dịch.
- Máy yếu tải 1,35 GB xong mới biết không chạy được.
- Chữ trong game rời khỏi máy.

## Dữ kiện

| | |
|---|---|
| Model | `tencent/Hy-MT3-1.8B-GGUF`, file `Hy-MT3-1.8B-Q4_K_M.gguf`, Apache-2.0, ra 24/11/2026 |
| Cỡ / SHA-256 | 1.348.432.160 byte / `bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942` |
| Kiến trúc | `hunyuan_v1_dense`, giống Hy-MT2 |
| llama.cpp | b12359 cho cả hai app. Windows đã dùng |
| Gói Android | `llama-b12359-bin-android-arm64.tar.gz`, 78.869.336 byte, SHA-256 `a2a0a953dfd671c3067f3979b62ce07fc875363a014e16612fee64ff9a044d7b`, MIT |

Gói Android chỉ có arm64. Các file đều căn 16 KB. `llama-server` (7 KB) cần `libllama-server-impl`, `libllama-common`,
`libmtmd`, `libllama`, `libggml`, `libggml-base`, cùng các `libggml-cpu-android_*` được nạp lúc chạy theo loại CPU. Không có
runpath. Phần lớn dung lượng là ký hiệu gỡ lỗi: bỏ đi thì các file cần dùng còn khoảng 30 MB, trước khi nén vào APK.

## Các cách đã cân nhắc cho Android

| Cách | Được | Mất |
|---|---|---|
| **A. Tiến trình riêng từ gói llama.cpp chính thức (người dùng chọn)** | Cùng bản và cùng giao thức với Windows, không có C++ trong dự án, model lỗi không kéo sập app | APK nặng thêm, Android có thể tắt tiến trình phụ |
| B. Nhúng qua JNI | Kiểm soát kỹ, không có tiến trình phụ | NDK và C++ trong khâu build, lỗi native làm sập app |
| C. Windows trước, Android sau | Có bản dùng nhanh | Android phải chờ |

## Thiết kế chung

- Tên bộ dịch mới là `hy-mt3`, đứng cạnh `hy-mt` chứ không thay thế. Tên hiện: `Tencent Hy-MT3-1.8B`. Là bộ dịch ngoại tuyến
  ở cả Python lẫn Kotlin. Hồ sơ game đang chọn `hy-mt` giữ nguyên.
- Trong danh sách, Hy-MT3 đứng trước Hy-MT2 (Windows).
- Prompt theo model card, `temperature` 0 để cùng câu cho cùng kết quả:
  `Translate the following text into Vietnamese. Note that you should only output the translated result without any additional explanation:` + dòng trống + câu.
- Bản dịch nhớ đệm và dữ liệu ghi lại dùng mã riêng `hy-mt3-1.8b-q4_k_m`, không lẫn với Hy-MT2.
- Fixture chung ở `shared/fixtures/translator_catalog` và `shared/fixtures/profiles` có thêm trường hợp `hy-mt3`. Hai app phải
  cùng qua.
- Mỗi lúc chỉ một `llama-server` chạy. Đổi sang bộ dịch khác thì tiến trình cũ phải dừng trước khi tiến trình mới nạp. Hiện
  Windows giữ mọi bộ dịch đã tạo tới lúc thoát, nên Hy-MT2 và Hy-MT3 sẽ cùng chiếm RAM nếu không sửa.
- Chỉ nghe ở `127.0.0.1`, cổng ngẫu nhiên, khóa ngẫu nhiên cho mỗi lần chạy, không qua proxy.
- `NOTICE.md`, `README.md`, `CHANGELOG.md` cập nhật.

## Windows

- `HyMtTranslate` dùng chung cho hai phiên bản, khác nhau ở file model, prompt, tên và mã. Prompt của Hy-MT2 không đổi, để
  bản dịch đã nhớ vẫn đúng.
- Model nằm ở `providers/hy-mt3-q4`, dùng chung `llama-server` đã tải với Hy-MT2.
- Kiểm tra ổ đĩa đủ chỗ trước khi tải; thiếu thì báo cần bao nhiêu.
- Live với Hy-MT3 theo đúng luật Live hiện có của Hy-MT2 (bỏ câu cũ khi có câu mới, thời gian chờ).

- Chưa thêm giới hạn RAM và nút Xóa trên Windows: giữ như Hy-MT2.

## Android

### Đóng gói

- Khi build APK, tải gói llama.cpp, kiểm tra SHA-256, chỉ lấy các file nêu ở trên, bỏ ký hiệu gỡ lỗi. Không đưa file nhị phân vào
  git. Build trên máy không có mạng hoặc chưa tải gói thì vẫn chạy được, app khi đó coi như máy không hỗ trợ Hy-MT3.
- Android chỉ cho chạy file nằm trong thư mục thư viện native, nên `llama-server` đóng gói dưới dạng `lib….so` và APK phải bật
  giải nén thư viện native. Đường dẫn thư viện truyền qua biến môi trường.
- APK tăng không quá 20 MB. Vượt thì dừng lại hỏi người dùng.

### Máy nào dùng được

- Cần arm64 và RAM từ 6 GB trở lên theo tên gọi thương mại (`totalMem` ≥ 5,2 × 10⁹). Máy không đạt vẫn thấy dòng Hy-MT3, có câu lý do
  ("Máy này cần ít nhất 6 GB RAM" / "Máy này không chạy được Hy-MT3"), không có nút Tải về.
- Ngưỡng 6 GB là ước lượng: model 1,35 GB cộng khoảng 0,15 GB bộ nhớ ngữ cảnh. Chỉnh lại sau khi đo trên máy thật.

### Tải về

- Bấm **Tải về** thì hỏi trước: dung lượng 1,35 GB, dùng khoảng 1,5 GB RAM khi dịch, chậm hơn model mặc định, và nhắc riêng khi đang
  dùng mạng di động.
- Kiểm tra chỗ trống. Tải ngắt giữa chừng thì lần sau tải tiếp phần còn thiếu, cuối cùng vẫn kiểm tra SHA-256 của cả file.
- Dùng chung hàng chờ tải hiện có (mỗi lúc một model). Có nút **Xóa**, hỏi lại và nêu tên game đang dùng.
- File nằm ngoài thư mục model Marian (để không bị liệt kê thành một model Marian), và ngoài mọi bản sao lưu: của app, và của
  Android (thêm vào `backup_rules.xml` và `data_extraction_rules.xml`).

### Chạy

- Engine khởi động tiến trình khi có câu đầu tiên cần dịch, giữ nó giữa các lần dịch, và dừng khi: game đổi sang bộ dịch khác, dịch vụ
  chụp dừng, app đóng, hệ thống báo thiếu RAM, hoặc 5 phút không dùng.
- `--ctx-size 2048`, một yêu cầu mỗi lúc, 4 luồng.
- Tiến trình bị tắt giữa chừng: khởi động lại và thử lại câu đó một lần. Vẫn lỗi, hoặc nạp không được: dịch bằng model Marian dự phòng
  và báo lý do theo đúng cách app đang báo ("không nạp được"). App không được dừng.
- Mỗi câu chờ tối đa 45 giây, nạp model tối đa 60 giây. Trong lúc nạp, người dùng thấy app đang nạp model.
- Android chặn HTTP thường; chỉ mở riêng cho `127.0.0.1`.
- Bản dịch từ Marian dự phòng không được nhớ dưới tên Hy-MT3.

### Live tạm khóa

Mỗi game có một bộ dịch cho cả Dịch một lần và Live. Khi game chọn Hy-MT3 trên Android, **Live vẫn chạy nhưng dịch bằng model Marian
dự phòng**, theo luật "Model dịch thay" đã có. Dưới ô chọn bộ dịch và trên trang Model có dòng:
`Live dùng <model dự phòng>, vì Hy-MT3 chưa đủ nhanh cho Live trên điện thoại.` Lịch sử ghi đúng model đã dịch. Không khởi động
`llama-server` cho Live.

Model Marian dự phòng là **model Marian game dùng gần nhất**, không phải luôn là model mặc định. Luật chung đã ghi như vậy, nhưng code
hai app chỉ nhớ một lựa chọn ngoại tuyến nên chuyển sang Hy-MT là quên model Marian cũ. Sửa ở cả hai app: `last_translator` nhớ thêm
lựa chọn `local` gần nhất. Cài đặt cũ không có giá trị này thì dùng luật cũ.

Mở khóa khi đo trên điện thoại thật cho trung vị dưới 1 giây/câu. Đó là việc của phần 2.

## Kiểm chứng

- **Trước mọi việc khác:** Hy-MT3 nạp và dịch được bằng llama.cpp b12359 trên Windows. Không được thì nâng llama.cpp cho cả hai app.
- Test tự động dùng server giả, không tải model, không mở cửa sổ. Phần luật Android nằm ở `app-core` để chạy test không cần SDK.
- Windows: chạy 25 câu `SAMPLES` với Opus, Hy-MT2, Hy-MT3 trên cùng máy; ghi tốc độ và bản dịch vào một báo cáo. Hy-MT3 kém Hy-MT2 rõ
  thì báo người dùng trước khi phát hành.
- Android: máy phát triển không có Android SDK, CI chỉ có máy ảo x86 nên không chạy được `llama-server` arm64. CI kiểm tra APK có đủ
  file và cỡ tăng. **Chạy thật cần điện thoại của người dùng**: tải, dịch một lần, đo giây/câu và RAM, đổi bộ dịch, để máy thiếu RAM.
  Đạt khi trung vị của Dịch một lần không quá 3 giây/câu và app, game không bị tắt. Chậm hơn thì hỏi người dùng giữ hay bỏ.
- **Nhánh:** làm trên `hy-mt3`. Push lên `main` hoặc `phase-*` sẽ tự đăng bản nightly công khai, và một tag phát hành cả hai app, nên
  không gộp vào `main` trước khi thử xong trên điện thoại. APK thử lấy từ lần chạy tay workflow Android trên nhánh này.

## Quyết định do Claude chọn

Tên `hy-mt3`, ngưỡng 6 GB RAM, dừng sau 5 phút, Live tạm dịch bằng Marian, mốc 3 giây/câu, giới hạn tăng 20 MB. Người dùng đã đồng ý
làm luôn sau khi soát, và có thể đổi các con số này.

## Để người làm quyết định

Cách chia lớp và module, tên hàm, cách bỏ ký hiệu gỡ lỗi, cách đo RAM, câu chữ cụ thể theo giọng hiện có của app.
