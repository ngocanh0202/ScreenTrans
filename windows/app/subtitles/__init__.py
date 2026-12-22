"""Phụ đề dịch sẵn: a game's ready Vietnamese translation, shown where OCR finds its English text
(docs/superpowers/specs/2026-12-22-prebuilt-subtitles-design.md)."""
from app.subtitles.format import FORMAT, VERSION, Entry, SubtitleError, SubtitleFile, dumps, parse
from app.subtitles.match import Index, Match

__all__ = ["FORMAT", "VERSION", "Entry", "Index", "Match", "SubtitleError", "SubtitleFile", "dumps", "parse"]
