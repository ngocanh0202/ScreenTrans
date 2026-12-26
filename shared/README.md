# shared/

Dữ liệu dùng chung giữa app Windows (Python) và Android (Kotlin):

- `design/tokens.json` — màu, cỡ chữ, khoảng cách, bo góc, mục điều hướng và nhóm cài đặt. Hai app chép giá trị thành hằng trong code (`theme.py`, `Tokens.kt`), không đọc file lúc chạy; test so với file.
- `schemas/` — JSON Schema cho hồ sơ game, bảng thuật ngữ, manifest model (Phase 1).
- `glossary/common.json` — thuật ngữ chung (Phase 1).
- `fixtures/` — bộ test dùng chung; bản Python là chuẩn, bản Kotlin phải pass cùng fixtures.
