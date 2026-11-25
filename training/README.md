# Huấn luyện model dịch (Phase 6)

Tinh chỉnh `Helsinki-NLP/opus-mt-en-vi` (75M — nhanh như model đang chạy trên điện thoại) để dịch thoại game tốt hơn.
Giấy phép dữ liệu: [báo cáo](../docs/superpowers/reports/2026-11-20-en-vi-licenses.md).

## Model dùng chung (dữ liệu mở — được phát hành)

1. Tạo notebook trên [Kaggle](https://www.kaggle.com/code) → File → Import notebook → `training/kaggle_finetune.ipynb`.
2. Settings: **Accelerator: GPU T4 x2** (hoặc P100), **Internet: On**.
3. Add-ons → Secrets: `HF_TOKEN` (token **ghi** của Hugging Face, bật gắn vào notebook). Có token thì cuối notebook
   **tự export (ct2 + onnx) và đưa model lên `anhbui02/screentrans-models`** với phiên bản mới (ngày giờ) → app hiện
   "Có bản mới" trong Quản lý model. Chỉ đăng khi điểm chrF cao hơn model gốc; không bao giờ đăng khi dùng
   `EXTRA_TSV` (dữ liệu LLM) hoặc `ALLOW_SHARE_ALIKE`. Tắt: đặt `APP_MODELS_REPO = ""`. (`PUSH_TO`: tùy chọn, đăng
   bản Hugging Face thường.)
4. **Run all**. Tải + lọc dữ liệu ~20–40 phút, huấn luyện vài giờ (phiên Kaggle tối đa 12 giờ). Notebook in điểm
   chrF / BLEU của model gốc và model mới, và các câu thoại mẫu dịch cạnh nhau (CŨ / MỚI).
5. Tải `screentrans-en-vi.zip` (Output) về, giải nén, rồi trên máy:

   ```
   .venv\Scripts\python -m models.export ct2  screentrans-en-vi --hf-id D:\path\screentrans-en-vi    # Windows
   .venv\Scripts\python -m models.export onnx screentrans-en-vi --hf-id D:\path\screentrans-en-vi    # Android
   ```

6. Đưa model lên repo model của app (`anhbui02/screentrans-models`) để app tải về được (Cài đặt → Quản lý model /
   ⚙ → 🧠 Model). Lệnh đầu chỉ in ra sẽ tải gì; thêm `--yes` mới tải lên (token **ghi** trong biến `HF_TOKEN`):

   ```
   set HF_TOKEN=hf_...
   .venv\Scripts\python -m models.manifest --version 2026-11-25 --stage models\out\hf --only screentrans-en-vi ^
       --merge-from https://huggingface.co/anhbui02/screentrans-models/resolve/main/manifest.json ^
       --upload anhbui02/screentrans-models
   ```

   `--version` mới (ví dụ ngày huấn luyện) → app hiện "Có bản mới". Lần đầu, bỏ `--only` để đưa cả opus-mt / vinai lên.

Dữ liệu dùng: ALT, Tatoeba, translatewiki, ELRC_2922 (CC BY, ghi công) + tập con đã lọc của NLLB (ODC-By) và
ParaCrawl-Bonus (CC0 đóng gói). Không dùng PhoMT, TED/IWSLT, QED, MTet, OpenSubtitles. `DATA_LICENSES.md` được ghi kèm model.

## Model riêng (dữ liệu từ LLM — chỉ dùng cho bạn, **không phát hành**)

Điều khoản của Anthropic / Google / OpenAI không cho dùng kết quả của họ để làm mô hình cạnh tranh: dữ liệu và model
này chỉ để bạn dùng, không đưa lên repo hay Hugging Face công khai.

```
# 1. ước tính trước (không gửi gì)
.venv\Scripts\python -m training.distill_data --engine gemini --sentences cau_thoai.txt --from-log --with-corrections --out D:\my-data
# 2. chạy thật (key lấy từ Cài đặt → Dịch bằng, hoặc biến môi trường SCREENTRANS_KEY), có giới hạn ký tự
.venv\Scripts\python -m training.distill_data --engine gemini --sentences cau_thoai.txt --from-log --with-corrections --out D:\my-data --yes --budget-chars 2000000
```

Có thể chạy nhiều lần: câu đã dịch được bỏ qua. Tải `D:\my-data\distilled.tsv` lên Kaggle (Dataset riêng tư), đặt
`EXTRA_TSV` trong notebook; model này chỉ được sao lưu vào `PRIVATE_PUSH_TO` (repo riêng tư), không bao giờ lên repo
công khai hay danh sách model của app.

## Train thêm bằng dữ liệu của bạn

`EXTRA_TSV` nhận một file hoặc cả thư mục: `en<TAB>vi` mỗi dòng (`.tsv`/`.txt`), hoặc `corrections.jsonl` của app.
Mỗi cặp là một câu hoặc một dòng thoại ngắn; tiếng Việt tự nhiên, xưng hô và thuật ngữ nhất quán, tên riêng giữ
nguyên. Nên có từ 2k cặp trở lên (10k–50k là tốt).

Notebook tự làm sạch dữ liệu, giữ riêng `EXTRA_DEV` cặp để chấm trên đúng loại câu của bạn, trộn với dữ liệu mở để
model không quên tiếng Anh chung, rồi train nhẹ (LR 2e-5, early stopping). Nếu điểm trên dữ liệu mở giảm quá
`MAX_GENERAL_DROP`, notebook in cảnh báo. Muốn train tiếp từ model lần trước thì đặt `START_FROM` là repo của model đó.
Chi tiết và lý do: [báo cáo](../docs/superpowers/reports/2026-11-25-finetune-your-data-and-context.md).
