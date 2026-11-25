"""The game's speaker names, learned while playing (offline) and from the analyser; used to split names glued to the
dialogue (app/text/postprocess.split_speaker). docs/superpowers/specs/2026-11-25-game-context-analyser-design.md.

- layout: a name paragraph found by the position rules, seen MIN_SEEN times;
- prefix: 1-3 capitalised words starting MIN_SEEN different sentences and followed by a capitalised word / quote
  ("Sonetto I will…", "Sonetto: Yes.");
- analyser: known at once.
Common English words never count; a name the user removed is never learned again.
"""
import json
import re
from pathlib import Path

from app.analysis.files import game_file

MIN_SEEN = 3
_WORD = re.compile(r"^[A-Z][A-Za-z'’-]*:?$|^(?:I{2,3}|IV|VI{0,3}):?$")
_OPENERS = "\"'“‘([«"


class SpeakerBook:
    def __init__(self, path: Path, common: set[str], entries: dict[str, dict] | None = None):
        self.path = Path(path)
        self.common = {w.lower() for w in common}
        self._entries: dict[str, dict] = entries or {}
        self._prefix: dict[str, set[str]] = {}
        self._dirty = False
        self._known = self._compute()

    @classmethod
    def load(cls, data_dir: Path, game: str, common: set[str]) -> "SpeakerBook":
        path = game_file(data_dir, game, ".speakers.json")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            entries = {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            entries = {}
        return cls(path, common, entries)

    def known(self) -> frozenset[str]:
        """A snapshot: replaced, never changed in place (the Live OCR thread reads it while the worker learns)."""
        return self._known

    def entries(self) -> dict[str, dict]:
        return {k: dict(v) for k, v in self._entries.items()}

    def _compute(self) -> frozenset[str]:
        return frozenset(n for n, e in self._entries.items()
                         if not e.get("removed") and (e.get("source") == "analyser" or e.get("seen", 0) >= MIN_SEEN))

    def _is_common(self, name: str) -> bool:
        """A phrase with any common word ("I’m", "Oh My") is not a name."""
        return any(t.lower().replace("’", "'").strip(":") in self.common for t in name.split())

    def _bump(self, name: str, source: str, seen: int | None = None) -> None:
        if not name or self._is_common(name):
            return
        e = self._entries.setdefault(name, {"seen": 0, "source": source})
        if e.get("removed"):
            return
        e["seen"] = seen if seen is not None else e.get("seen", 0) + 1
        self._dirty = True

    def observe(self, paragraphs) -> bool:
        """Learn from one screen's paragraphs; True when known() changed."""
        for p in paragraphs:
            if p.kind == "name":
                self._bump(p.text, "layout")
            elif p.kind == "text":
                name = _prefix_name(p.text)
                if name is not None and not self._is_common(name):
                    sentences = self._prefix.setdefault(name, set())
                    if len(sentences) < MIN_SEEN:
                        sentences.add(" ".join(p.text.split()).casefold())
                        prior = self._entries.get(name, {}).get("seen", 0) if self._entries.get(name, {}).get(
                            "source") == "prefix" else 0
                        self._bump(name, "prefix", max(prior, len(sentences)))
        new = self._compute()
        changed = new != self._known
        self._known = new
        return changed

    def add(self, names: list[str], source: str = "analyser") -> None:
        """Names known at once; one the user removed stays removed (the analyser never brings it back)."""
        for n in names:
            n = " ".join(str(n).split())
            if n and not self._is_common(n):
                e = self._entries.setdefault(n, {"seen": 0, "source": source})
                if not e.get("removed"):
                    e["source"] = source
        self._dirty = True
        self._known = self._compute()

    def remove(self, name: str) -> None:
        self._entries.setdefault(name, {"seen": 0, "source": "user"})["removed"] = True
        self._dirty = True
        self._known = self._compute()

    def save(self) -> None:
        """Merged with the file: names another book (the app window) added or removed meanwhile are kept."""
        if not self._dirty:
            return
        try:
            on_disk = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            on_disk = {}
        for name, e in (on_disk.items() if isinstance(on_disk, dict) else []):
            if not isinstance(e, dict):
                continue
            mine = self._entries.get(name)
            if mine is None:
                self._entries[name] = dict(e)
            else:
                if e.get("removed"):
                    mine["removed"] = True
                if e.get("source") == "analyser" and not mine.get("removed"):
                    mine["source"] = "analyser"
                mine["seen"] = max(mine.get("seen", 0), e.get("seen", 0))
        self._known = self._compute()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._entries, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path)
            self._dirty = False
        except OSError:
            pass  # learning is a nicety: never fail a translation over it


def _prefix_name(text: str) -> str | None:
    """The 1-3 capitalised words a sentence starts with, when a capitalised word / quote / digit follows them."""
    tokens = text.split()
    run = 0
    while run < min(3, len(tokens) - 1) and _WORD.match(tokens[run]):
        run += 1
        if tokens[run - 1].endswith(":"):
            break
    for k in range(run, 0, -1):
        nxt = tokens[k]
        if tokens[k - 1].endswith(":") or nxt[0].isupper() or nxt[0].isdigit() or nxt[0] in _OPENERS:
            return " ".join(tokens[:k]).rstrip(":")
    return None
