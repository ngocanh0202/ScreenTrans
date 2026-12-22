"""Phụ đề dịch sẵn: a game's ready Vietnamese translation, shown where OCR finds its English text
(docs/superpowers/specs/2026-12-22-prebuilt-subtitles-design.md)."""
from app.subtitles.format import FORMAT, VERSION, Entry, SubtitleError, SubtitleFile, dumps, parse
from app.subtitles.match import Index, Match
from app.subtitles.screen import Found, find, prebuilt_segments

__all__ = ["FORMAT", "VERSION", "Entry", "Found", "Index", "Match", "SubtitleError", "SubtitleFile", "dumps", "find",
           "parse", "prebuilt_segments"]
