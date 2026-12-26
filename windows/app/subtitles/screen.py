"""The subtitle passage on screen: the text blocks of a read joined in reading order, matched, and drawn as one
block over all of them (docs/superpowers/specs/2026-12-22-prebuilt-subtitles-design.md, "Hiển thị")."""
from dataclasses import dataclass

from app.subtitles.match import Index, Match


@dataclass(frozen=True)
class Found:
    match: Match
    source: str                                # the text blocks joined with "\n"
    box: tuple[float, float, float, float]     # around every text block
    line_height: float
    line_pitch: float
    angle: float


def find(index: Index | None, paragraphs) -> Found | None:
    """The passage the text blocks show, or None (no subtitles, no text, or not in the file)."""
    if index is None:
        return None
    texts = [p for p in paragraphs if p.kind == "text"]
    if not texts:
        return None
    source = "\n".join(p.text for p in texts)
    m = index.match(source)
    if m is None:
        return None
    first = texts[0]
    box = (min(p.left for p in texts), min(p.top for p in texts),
           max(p.right for p in texts), max(p.bottom for p in texts))
    return Found(m, source, box, first.line_height, getattr(first, "line_pitch", 0.0), first.angle)


def prebuilt_segments(index: Index | None, paragraphs) -> list | None:
    """Dịch một lần: the name lines as they are plus the passage's Vietnamese over the text, or None."""
    found = find(index, paragraphs)
    if found is None:
        return None
    from app.pipeline import Segment

    entry = index.file.entries[found.match.entry]
    names = [Segment("name", p.text, None, (p.left, p.top, p.right, p.bottom), p.angle, p.line_height,
                     getattr(p, "line_pitch", 0.0)) for p in paragraphs if p.kind == "name"]
    return names + [Segment("text", found.source, found.match.text, found.box, found.angle, found.line_height,
                            found.line_pitch, passage=(entry.en, entry.vi))]
