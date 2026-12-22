"""Live translation box layout (rules: shared/fixtures/live_layout; the Kotlin Layout.kt passes the same files)."""
import math
from dataclasses import dataclass
from typing import Callable

WIDEN_SHARE = 0.25   # a box may grow this much of its width...
WIDEN_EMS = 4        # ...or this many font sizes (a short source: "Hello" -> "Xin chào"), whichever is more


def widen(width: int, lines: Callable[[int], int], room: int, px: float) -> int:
    """Box width for a translation: the source width, or the smallest wider one (up to the cap) that needs as few
    lines as the cap does. Vietnamese runs longer than English: a short source dropped its last word to a new line."""
    cap = min(room, width + max(int(WIDEN_SHARE * width), int(WIDEN_EMS * px)))
    if cap <= width:
        return width
    target = lines(cap)
    if lines(width) <= target:
        return width
    lo, hi = width, cap  # lines(lo) > target, lines(hi) == target
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if lines(mid) <= target:
            hi = mid
        else:
            lo = mid
    return hi


SHRINK_FLOOR = 0.8   # a translation may shrink to this share of the source size to keep the source's rows
SINGLE_PITCH = 1.25  # row distance (x the line height) when the source is one row


def source_rows(height: float, line_height: float, pitch: float) -> int:
    """Rows of a source block: its height holds line_height + (rows - 1) * pitch."""
    if pitch <= 0 or line_height <= 0:
        return 1
    return max(1, math.floor((height - line_height) / pitch + 0.5) + 1)  # half up, like Kotlin Math.round


@dataclass(frozen=True)
class LineFit:
    px: float      # font size
    width: int     # wrap width
    lines: int     # translation rows
    rows: int      # source rows
    pitch: float   # distance between drawn rows (the source's)


def fit_lines(width: int, height: float, line_height: float, pitch: float, px: float,
              lines: Callable[[int, float], int], room: int, min_px: float) -> LineFit:
    """Translation drawn on the source's own rows (rules: shared/fixtures/live_layout/lines.json): the largest size
    down to SHRINK_FLOOR x px whose word wrap in the source width needs no more rows than the source; else the same
    in the widened width (`widen` cap, the narrowest that is enough); else the source size with extra rows below."""
    rows = source_rows(height, line_height, pitch)
    step = pitch if pitch > 0 and rows > 1 else SINGLE_PITCH * line_height
    floor = max(min_px, SHRINK_FLOOR * px)
    sizes = []
    size = px
    while size >= floor or not sizes:
        sizes.append(size)
        size -= 1
    for size in sizes:
        count = lines(width, size)
        if count <= rows:
            return LineFit(size, width, count, rows, step)
    cap = min(room, width + max(int(WIDEN_SHARE * width), int(WIDEN_EMS * px)))
    if cap > width:
        for size in sizes:
            if lines(cap, size) <= rows:
                lo, hi = width, cap  # lines(lo) > rows, lines(hi) <= rows
                while hi - lo > 1:
                    mid = (lo + hi) // 2
                    if lines(mid, size) <= rows:
                        hi = mid
                    else:
                        lo = mid
                return LineFit(size, hi, lines(hi, size), rows, step)
    wide = widen(width, lambda w: lines(w, px), room, px)
    return LineFit(px, wide, lines(wide, px), rows, step)


def separate(rects: list[tuple], gap: int = 2) -> list[tuple]:
    """Boxes (left, top, right, bottom) moved down until none covers another, upper ones first; input order kept.
    A translation taller than its source used to cover the next block's translation."""
    order = sorted(range(len(rects)), key=lambda i: (rects[i][1], rects[i][0]))
    placed: list[tuple] = []
    out: list[tuple] = list(rects)
    for i in order:
        l, t, r, b = rects[i]
        moved = True
        while moved:
            moved = False
            for pl, pt, pr, pb in placed:
                if l < pr and r > pl and t < pb and b > pt:
                    t, b = pb + gap, pb + gap + (b - t)
                    moved = True
        out[i] = (l, t, r, b)
        placed.append(out[i])
    return out
