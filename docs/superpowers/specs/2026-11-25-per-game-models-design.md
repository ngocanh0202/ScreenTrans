# Model chung cho thoại game + model theo game / phiên bản — thiết kế ngắn

Ngày: 2026-11-25. Người dùng đã duyệt hướng này trong cuộc trao đổi cùng ngày.

## Mục đích

Mỗi game một dòng model riêng; khi game ra phiên bản mới thì train **tiếp** từ model của phiên bản trước (không train
lại từ đầu, không quên nội dung cũ). Game mới ít dữ liệu được train tiếp từ một **model chung cho thoại game** (học từ
dữ liệu mọi game, chủ yếu Reverse: 1999) thay vì từ Opus gốc. Người dùng tự chọn model trong Cài đặt — app **không**
tự đổi model theo game.

## Không làm

- App tự đổi model theo game (người dùng từ chối).
- Công khai model train bằng chữ trong game / dữ liệu LLM: luôn repo Hugging Face riêng tư.

## Cách đã cân nhắc

| Cách | Đánh đổi | Chọn |
|---|---|---|
| Mỗi phiên bản game một model train từ đầu | Dữ liệu một bản patch quá ít; quên nội dung cũ | — |
| **Một dòng model mỗi game, mỗi phiên bản train tiếp từ bản trước, dữ liệu cũ + mới (mới lặp nhiều hơn); game mới bắt đầu từ model chung** | Cần tổ chức dữ liệu theo game / phiên bản | **Đã duyệt** |

## Thiết kế

**Dữ liệu** (Kaggle Dataset riêng tư): `<root>/<game>/<phiên bản>/*.tsv|*.txt|*.jsonl`. Cho phép thiếu tầng phiên bản
(`<root>/<game>/*.tsv`) hoặc file nằm thẳng ở `<root>` (game rỗng — như `EXTRA_TSV` cũ).

**Notebook** (`training/make_finetune_notebook.py`), thêm:
- `MODE = "open" | "general" | "game"` — `open`: chỉ dữ liệu mở (như cũ, được đăng cho app); `general`: model chung từ
  mọi game trong `EXTRA_TSV`; `game`: model của `GAME`.
- `GAME`, `GAME_VERSION` (mode `game`): đọc mọi phiên bản của game đó; phiên bản `GAME_VERSION` lặp thêm
  `NEW_VERSION_REPEAT = 2` lần so với các bản cũ; tập chấm "game" ưu tiên lấy từ phiên bản mới.
- Mode `general`: mỗi game đóng góp tối đa `MAX_PER_GAME = 50_000` cặp (một game nhiều dữ liệu không lấn át game khác);
  `PLACEHOLDER_RATE` mặc định 0.30 (thay vì 0.15) để model học **giữ tên**, không học thuộc tên của một game.
- Tên model / repo tự đặt: `HF_USER = "anhbui02"`; general → `screentrans-games`; game →
  `screentrans-<game>-<phiên bản>` (chữ thường, ký tự khác chữ/số thành `-`). `OUT`, zip và `PRIVATE_PUSH_TO` theo tên đó.
  Metadata ghi `mode`, `game`, `game_version`, số cặp theo từng game / phiên bản.
- `START_FROM` như cũ: game mới → `anhbui02/screentrans-games`; phiên bản mới → model phiên bản trước.

**Xuất dữ liệu từ app** (`training/export_app_data.py`): từ thư mục dữ liệu app ghi
`<out>/<game>/<phiên bản>/corrections.tsv` (từ `corrections.jsonl`) và `auto.tsv` (câu dịch tự động đã duyệt của
analyser — `data_dir/analysis/*.overrides.json`, có khi analyser được làm). `--game-version` do người dùng đặt (mặc định
`current`); `--game-name id=tên` để đổi tên thư mục (id hồ sơ thường là tên exe).

## Kiểm thử

Hàm thuần trong `training/extra_data.py` (đọc cây thư mục, gom theo game / phiên bản, trọng số phiên bản mới, giới hạn
mỗi game, tên model) và script xuất có unit test; notebook có test giữ các thiết lập; chạy thử các cell như lần trước.
