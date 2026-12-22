"""Which passage is on screen, which of its words, and the matching part of the Vietnamese text.

Rules (shared with Android): docs/superpowers/specs/2026-12-22-prebuilt-subtitles-design.md, section "So khớp";
cases in shared/fixtures/subtitles/match_cases.json."""
import math
import re
from dataclasses import dataclass

from app.subtitles.format import SubtitleFile

PLACEHOLDER = re.compile(r"\{[^{}\n]*\}|%(?:\d+\$)?[sdif@]")
WORD = re.compile(r"[^\W_]+")
PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
SHINGLE = 3
MIN_WORDS = 4
MAX_POSTINGS = 64  # a phrase in more passages than this does not vote


def words(text: str) -> list[str]:
    return WORD.findall(PLACEHOLDER.sub(" ", text).lower())


def _paragraph_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of each non-blank paragraph, paragraphs split by blank lines."""
    spans, start = [], 0
    for m in PARAGRAPH_BREAK.finditer(text):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(text)))
    return [(a, b) for a, b in spans if text[a:b].strip()]


@dataclass(frozen=True)
class Match:
    entry: int
    start: int  # first visible word of the passage
    end: int    # last visible word
    text: str   # the Vietnamese to show


class _Passage:
    def __init__(self, en: str, vi: str):
        self.vi = vi
        self.para_words: list[tuple[int, int]] = []  # (first word, word count) per English paragraph
        self.words: list[str] = []
        for a, b in _paragraph_spans(en):
            ws = words(en[a:b])
            self.para_words.append((len(self.words), len(ws)))
            self.words.extend(ws)
        self.vi_spans = _paragraph_spans(vi)

    def char_at(self, t: int) -> int:
        """Where word t of the English text falls in the Vietnamese text."""
        total = len(self.words)
        if t >= total:
            return len(self.vi)
        if len(self.para_words) == len(self.vi_spans):  # paragraph by paragraph, then in proportion inside it
            for (a, n), (b, e) in zip(self.para_words, self.vi_spans):
                if a <= t < a + n:
                    return b + (t - a) * (e - b) // n
        return t * len(self.vi) // total

    def slice(self, s: int, e: int) -> str:
        vi = self.vi
        cs, ce = self.char_at(s), self.char_at(e + 1)
        if cs < len(vi) and not vi[cs].isspace():  # in the middle of a word: back to its start
            while cs > 0 and not vi[cs - 1].isspace():
                cs -= 1
        if 0 < ce < len(vi) and not vi[ce - 1].isspace():  # in the middle of a word: on to its end
            while ce < len(vi) and not vi[ce].isspace():
                ce += 1
        return vi[cs:ce].strip()


class Index:
    """Built once per file (a game's subtitles), then asked about every OCR read."""

    def __init__(self, f: SubtitleFile):
        self.file = f
        self.passages = [_Passage(e.en, e.vi) for e in f.entries]
        postings: dict[tuple[str, ...], list[tuple[int, int]]] = {}
        for i, p in enumerate(self.passages):
            for k in range(len(p.words) - SHINGLE + 1):
                postings.setdefault(tuple(p.words[k:k + SHINGLE]), []).append((i, k))
        self._postings = {key: v for key, v in postings.items() if len(v) <= MAX_POSTINGS}

    def __len__(self) -> int:
        return len(self.passages)

    def match(self, visible: str) -> Match | None:
        w = words(visible)
        n = len(w)
        if n < MIN_WORDS:
            return None
        votes: dict[tuple[int, int], int] = {}
        for k in range(n - SHINGLE + 1):
            for entry, pos in self._postings.get(tuple(w[k:k + SHINGLE]), ()):
                key = (entry, pos - k)
                votes[key] = votes.get(key, 0) + 1
        if not votes:
            return None

        def rank(item):
            (entry, offset), v = item
            return -v, len(self.passages[entry].words), entry, offset

        (entry, offset), v = min(votes.items(), key=rank)
        if v < max(2, math.ceil(0.4 * (n - SHINGLE + 1))):
            return None
        p = self.passages[entry]
        s, e = max(0, offset), min(len(p.words) - 1, offset + n - 1)
        return Match(entry, s, e, p.slice(s, e))
