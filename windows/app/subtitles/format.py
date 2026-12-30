"""The subtitle file (version 1): JSON with the game and whole passages {"en", "vi"}."""
import json
import unicodedata
from dataclasses import dataclass, field

FORMAT = "screentrans-subtitles"
VERSION = 1


class SubtitleError(ValueError):
    """A file that cannot be used; the message is for the user."""


@dataclass(frozen=True)
class Entry:
    en: str
    vi: str


@dataclass
class SubtitleFile:
    title: str
    exe: str
    version: str
    entries: list[Entry] = field(default_factory=list)
    generator: str = ""


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _exe(value) -> str:
    """The game's file name, "" when the file names none. It becomes the name of files: a path is refused, not repaired."""
    name = _text(value)
    exe = name.strip().lower()
    if name and (exe in ("", ".", "..") or any(c in "\\/:" or unicodedata.category(c) == "Cc" for c in name)):
        raise SubtitleError("File phụ đề ghi game.exe không phải là tên file. Hãy sửa lại file.")
    return exe


def parse(text: str) -> SubtitleFile:
    try:
        data = json.loads(text.removeprefix("\ufeff"))  # a byte order mark (Notepad's "UTF-8 with BOM")
    except ValueError:
        raise SubtitleError("File phụ đề không đọc được (không phải JSON).") from None
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise SubtitleError("Đây không phải file phụ đề ScreenTrans.")
    version = data.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise SubtitleError("Đây không phải file phụ đề ScreenTrans.")
    if version > VERSION:
        raise SubtitleError("File phụ đề mới hơn bản ScreenTrans này, hãy cập nhật app.")
    raw = data.get("entries")
    entries: list[Entry] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        en, vi = _text(item.get("en")).strip(), _text(item.get("vi")).strip()
        if not en or not vi or en in seen:  # empty, or the same English twice: the first one wins
            continue
        seen.add(en)
        entries.append(Entry(en, vi))
    if not entries:
        raise SubtitleError("File phụ đề không có đoạn nào.")
    game = data.get("game") if isinstance(data.get("game"), dict) else {}
    return SubtitleFile(_text(game.get("title")).strip(), _exe(game.get("exe")),
                        _text(game.get("version")).strip(), entries, _text(data.get("generator")))


def dumps(f: SubtitleFile) -> str:
    return json.dumps({"format": FORMAT, "version": VERSION,
                       "game": {"title": f.title, "exe": f.exe, "version": f.version},
                       "source_lang": "en", "target_lang": "vi", "generator": f.generator or "ScreenTrans",
                       "entries": [{"en": e.en, "vi": e.vi} for e in f.entries]}, ensure_ascii=False, indent=1)
