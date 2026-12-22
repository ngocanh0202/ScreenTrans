# Phụ đề dịch sẵn (shared fixtures)

Luật: `docs/superpowers/specs/2026-12-22-prebuilt-subtitles-design.md`. Windows (`windows/app/subtitles/`) và Android
(`dev.screentrans.core.subtitles`) chạy cùng các file này.

- `file_cases.json`: mỗi ca là `text` (nội dung file) và kết quả đọc: `error: true`, hoặc `title`, `exe`, `version`,
  `entries` (danh sách `[en, vi]` sau khi bỏ mục rỗng và mục trùng).
- `match_cases.json`: `files` là các file phụ đề (đối tượng JSON), mỗi ca là `file`, `visible` (chữ OCR đọc được, các
  khối nối bằng `\n`) và `expect`: `null` (không khớp) hoặc `{entry, start, end, text}` (`start` / `end` là vị trí từ
  trong entry, `text` là đoạn tiếng Việt cần vẽ).
