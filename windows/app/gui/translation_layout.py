"""Fit on-screen translation text while keeping the source box covered."""
import math
from dataclasses import dataclass, field
from time import monotonic

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QTextLayout, QTextOption, QTransform

from app.gui.overlay import FONT
from app.live.layout import fit_lines
from app.live.style import font_px_for

PAD = 4
MIN_PX = 9
WRAP = Qt.TextWordWrap  # whole words (TextWrapAnywhere won over it and cut words in half)


def font_at(size: int) -> QFont:
    font = QFont(FONT)
    font.setPixelSize(size)
    return font


def preferred_size(source_line_px: float, dpr: float, scale: float, source_font_px: float | None = None) -> int:
    size = source_font_px or font_px_for(source_line_px) or MIN_PX
    return max(1, round(size / dpr * scale))


def block_rect(box: tuple[float, float, float, float], origin: tuple[int, int]) -> tuple[int, int, int, int]:
    left, top, right, bottom = box
    x0, y0 = round(origin[0] + left), round(origin[1] + top)
    return x0, y0, round(origin[0] + right) - x0, round(origin[1] + bottom) - y0


def wrap_lines(text: str, px: int, width: int) -> list[str]:
    """Word wrap of `text` in `width` px (a word longer than the row is the only thing cut)."""
    layout = QTextLayout(text, font_at(px))
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    rows = []
    layout.beginLayout()
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(max(1, width))
        rows.append(text[line.textStart():line.textStart() + line.textLength()])
    layout.endLayout()
    return rows


def margin_for(line_height: float) -> int:
    """Background past the source text on every side, so the English glyph edges are covered."""
    return max(2, min(PAD, round(0.15 * line_height)))


def text_rotation(pivot, angle: float) -> QTransform:
    if not angle:
        return QTransform()
    return QTransform().translate(pivot.x(), pivot.y()).rotate(angle).translate(-pivot.x(), -pivot.y())


def _bounds(rect: QRect, transform: QTransform) -> QRect:
    return transform.mapRect(QRectF(rect)).toAlignedRect()


def _grow(area: QRect, edge: tuple[int, int, int, int], limit: int, allowed) -> QRect:
    lower, upper = 0, limit + 1
    while upper - lower > 1:
        middle = (lower + upper) // 2
        expanded = area.adjusted(*(middle * direction for direction in edge))
        if allowed(expanded):
            lower = middle
        else:
            upper = middle
    return area.adjusted(*(lower * direction for direction in edge))


@dataclass(frozen=True)
class TextFit:
    rect: QRect
    font_px: int
    text_height: int
    transform: QTransform
    padding: int
    rows: tuple[str, ...] = ()           # drawn on the source's rows (empty: wrapped text in the box)
    row_centers: tuple[float, ...] = ()  # vertical centre of each row
    text_left: float = 0.0

    @property
    def bounds(self) -> QRect:
        return _bounds(self.rect, self.transform)

    @property
    def scroll(self) -> int:
        return max(0, self.text_height - (self.rect.height() - 2 * self.padding))

    def draw(self, painter: QPainter, text: str, foreground, background, started: float) -> None:
        if self.rect.isEmpty():
            return
        painter.save()
        painter.setWorldTransform(self.transform, True)
        if background is not None:
            painter.fillRect(self.rect, background)
        painter.setPen(foreground)
        painter.setFont(font_at(self.font_px))
        if self.rows:
            metrics = QFontMetrics(font_at(self.font_px))
            lift = (metrics.ascent() - metrics.descent()) / 2
            for row, center in zip(self.rows, self.row_centers):
                painter.drawText(QPointF(self.text_left, center + lift), row.rstrip())
            painter.restore()
            return
        inner = self.rect.adjusted(self.padding, self.padding, -self.padding, -self.padding)
        painter.setClipRect(inner, Qt.IntersectClip)
        if self.scroll:
            travel = self.scroll / 26
            elapsed = (monotonic() - started) % (travel + 4)
            inner.translate(0, -round(min(self.scroll, max(0, elapsed - 2) * 26)))
            inner.setHeight(self.text_height)
        painter.drawText(inner, WRAP, text)
        painter.restore()


@dataclass
class LayoutBlock:
    source: QRect
    text: str
    preferred_px: int
    kind: str
    fg: QColor
    bg: QColor | None
    angle: float
    transform: QTransform
    started: float = field(default_factory=monotonic)
    line_height: float = 0.0  # source row height and distance (logical px; 0 = unknown: the text fills the box)
    pitch: float = 0.0
    fit: TextFit = field(init=False)

    @property
    def rect(self) -> QRect:
        return self.fit.rect

    @property
    def px(self) -> int:
        return self.fit.font_px

    @property
    def draw_height(self) -> int:
        return self.rect.height()

    def paint(self, painter: QPainter) -> None:
        self.fit.draw(painter, self.text, self.fg, self.bg, self.started)


def place_blocks(blocks: list[LayoutBlock], screen: QRect, mode: str, covered: tuple[QRect, ...] = ()) -> bool:
    sources = [_bounds(block.source, block.transform) for block in blocks]
    placed = []
    for index, block in enumerate(blocks):
        if block.kind == "name":
            visible = screen.contains(sources[index])
            rect = block.source if visible else sources[index].intersected(screen)
            transform = block.transform if visible else QTransform()
            block.fit = TextFit(rect, block.preferred_px, rect.height(), transform, 0)
        else:
            obstacles = sources[:index] + sources[index + 1:] + placed + list(covered)
            block.fit = fit_translation(block.text, block.source, screen, block.preferred_px, mode,
                                        block.transform, obstacles, block.line_height, block.pitch)
        placed.append(block.fit.bounds)
    return any(block.fit.scroll for block in blocks)


def fit_translation(text: str, source: QRect, screen: QRect, base_px: int, mode: str,
                    transform: QTransform, obstacles: list[QRect], line_height: float = 0.0,
                    pitch: float = 0.0) -> TextFit:
    projected = _bounds(source, transform)
    if not screen.contains(projected):
        source = projected.intersected(screen)
        transform = QTransform()
    if source.isEmpty():
        return TextFit(QRect(), base_px, 0, transform, 0)
    padding = min(PAD, (source.width() - 1) // 2, (source.height() - 1) // 2)
    obstacles = [obstacle for obstacle in obstacles if not obstacle.intersects(projected)]

    def allowed(area: QRect) -> bool:
        bounds = _bounds(area, transform)
        return screen.contains(bounds) and all(not bounds.intersects(obstacle) for obstacle in obstacles)

    if 0 < line_height <= source.height() + 1 and text.strip():
        fit = _fit_rows(text, source, screen, base_px, mode, transform, line_height, pitch, allowed)
        if fit is not None:
            return fit

    def measure(area: QRect, px: int) -> tuple[int, int]:
        metrics = QFontMetrics(font_at(px))
        return (metrics.boundingRect(QRect(0, 0, area.width() - 2 * padding, 0), WRAP, text).height()
                + 2 * padding, metrics.horizontalAdvance(text) + 2 * padding)

    def placed(area: QRect, px: int, height: int) -> TextFit:
        fit_height = max(source.height(), min(height, area.height()))
        top = min(source.top(), area.bottom() + 1 - fit_height)
        return TextFit(QRect(area.left(), top, area.width(), fit_height), px, height - 2 * padding,
                       transform, padding)

    def fit_size(area: QRect) -> TextFit | None:
        low, high = min(base_px, MIN_PX), base_px
        best = None
        while low <= high:
            size = (low + high) // 2
            height, _ = measure(area, size)
            if height <= area.height():
                best = placed(area, size, height)
                low = size + 1
            else:
                high = size - 1
        return best

    height, single_line = measure(source, base_px)
    if height <= source.height():
        return placed(source, base_px, height)
    if mode == "shrink":
        fitted = fit_size(source)
        if fitted is not None:
            return fitted
        room = source.height() // 2
        below = _grow(source, (0, 0, 0, 1), room, allowed)
        compact = _grow(below, (0, -1, 0, 0), room - (below.height() - source.height()), allowed)
        fitted = fit_size(compact)
        if fitted is not None:
            return fitted

    def wider(area: QRect, limit: int) -> QRect:
        right = _grow(area, (0, 0, 1, 0), limit, allowed)
        return _grow(right, (-1, 0, 0, 0), limit - (right.width() - area.width()), allowed)

    def taller(area: QRect) -> QRect:
        below = _grow(area, (0, 0, 0, 1), screen.height(), allowed)
        return _grow(below, (0, -1, 0, 0), screen.height(), allowed)

    modest_width = max(0, min(single_line - source.width(), max(source.width() // 4, 4 * base_px)))
    widest = wider(source, screen.width())
    widths = (wider(source, modest_width), widest, wider(source, (widest.width() - source.width()) // 2), source)
    rooms = [taller(width) for width in widths]
    for room in rooms:
        height, _ = measure(room, base_px)
        if height <= room.height():
            return placed(room, base_px, height)
    fits = [fit for room in rooms if (fit := fit_size(room)) is not None]
    if fits:
        return max(fits, key=lambda fit: fit.font_px)
    room = max(rooms, key=lambda area: area.width() * area.height())
    size = min(base_px, MIN_PX)
    height, _ = measure(room, size)
    return placed(room, size, height)


def _fit_rows(text: str, source: QRect, screen: QRect, base_px: int, mode: str, transform: QTransform,
              line_height: float, pitch: float, allowed) -> TextFit | None:
    """The translation on the source's own rows (shared rule `fit_lines`): left edge on the source's, row i centred
    on source row i; extra rows continue below on the same pitch. None: no room, the caller's layout decides."""
    room = screen.right() + 1 - source.left()
    fit = fit_lines(source.width(), source.height(), line_height, pitch, base_px,
                    lambda width, px: len(wrap_lines(text, int(px), width)), room, MIN_PX)
    px = int(fit.px)
    rows = tuple(wrap_lines(text, px, fit.width))
    covered = max(source.height(), math.ceil((len(rows) - 1) * fit.pitch + line_height))
    core = QRect(source.left(), source.top(), max(source.width(), fit.width), covered)
    if core != source:
        if mode == "shrink" and len(rows) > fit.rows:
            return None
        if not allowed(core):
            return None
    margin = margin_for(line_height)
    rect = core.adjusted(-margin, -margin, margin, margin)
    if transform.isIdentity():
        rect = rect.intersected(screen)
    centers = tuple(source.top() + line_height / 2 + i * fit.pitch for i in range(len(rows)))
    return TextFit(rect, px, rect.height(), transform, 0, rows, centers, float(source.left()))
