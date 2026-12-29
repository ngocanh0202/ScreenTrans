"""One-shot translations drawn over the captured text."""
from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from app.config import Overlay as OverlayCfg
from app.gui.overlay import FONT, ResultOverlay, background, capture_viewport, physical_to_logical
from app.gui.theme import COLORS
from app.gui.translation_layout import LayoutBlock, block_rect, place_blocks, preferred_size, text_rotation
from app.gui.win32 import exclude_from_capture
from app.pipeline import Segment
from app.live.style import sample_image_style


class FullscreenOverlay(QWidget):
    edit_requested = Signal(object)  # the Segment whose "Sửa" was pressed

    def __init__(self, cfg: OverlayCfg, screen_geometry: QRect, dpr: float,
                 capture_bounds: tuple[int, int, int, int] | None = None, covered=(), *, style_image=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.cfg = cfg
        self.screen_geometry = screen_geometry
        self.dpr = dpr
        self._style_image = style_image
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(screen_geometry)
        self._viewport, self._covered = capture_viewport(screen_geometry, dpr, capture_bounds, covered)
        self.blocks: list[LayoutBlock] = []
        self.segments: list[Segment] = []
        self.translating = True
        self.capture_excluded = False
        self.detail: ResultOverlay | None = None
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(50)
        self._scroll_timer.timeout.connect(self.update)

    def present(self) -> None:
        self.capture_excluded = exclude_from_capture(int(self.winId()))
        self.show()
        self.activateWindow()
        self.setFocus()
        self._layout()

    def _block(self, seg: Segment, origin: tuple[int, int]) -> LayoutBlock:
        source = physical_to_logical(block_rect(seg.box, origin), self.screen_geometry, self.dpr)
        source.translate(-self.screen_geometry.topLeft())
        pivot = physical_to_logical((*origin, 0, 0), self.screen_geometry, self.dpr).topLeft()
        pivot -= self.screen_geometry.topLeft()
        is_name = seg.kind == "name"
        size = preferred_size(seg.line_height or seg.box[3] - seg.box[1], self.dpr, self.cfg.text_scale)
        colors = (sample_image_style(self._style_image, seg.box, seg.line_height, seg.angle)
                  if self._style_image is not None else None)
        fg = QColor(*colors.text) if colors else QColor(COLORS["warning"] if is_name else COLORS["text_primary"])
        bg = QColor(*colors.bg) if colors else (None if is_name else background(self.cfg.opacity))
        return LayoutBlock(source, seg.source if is_name else seg.translation or "", size, seg.kind,
                           fg, bg, seg.angle,
                           text_rotation(pivot, seg.angle),
                           line_height=seg.line_height / self.dpr, pitch=seg.line_pitch / self.dpr)

    def add_segment(self, seg: Segment, origin: tuple[int, int]) -> None:
        self.segments.append(seg)
        self.blocks.append(self._block(seg, origin))
        self._layout()

    def set_segments(self, segments: list[Segment], origin: tuple[int, int]) -> None:
        self.segments = list(segments)
        self.blocks = [self._block(segment, origin) for segment in segments]
        self._layout()

    def text(self) -> str:
        return "\n".join(f"[{segment.source}]" if segment.kind == "name" else segment.translation or ""
                         for segment in self.segments)

    def _layout(self) -> None:
        scroll = place_blocks(self.blocks, self._viewport, self.cfg.long_text, self._covered)
        if scroll and self.isVisible():
            if not self._scroll_timer.isActive():
                self._scroll_timer.start()
        else:
            self._scroll_timer.stop()
        self.setAccessibleDescription(self.text())
        self.update()

    def finish(self) -> None:
        self.translating = False
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setClipRect(self._viewport)
        for block in self.blocks:
            block.paint(painter)
        if self.translating:
            painter.setFont(QFont(FONT, 10))
            chip = QRect(self.width() - 140, 12, 128, 26)
            painter.setPen(Qt.NoPen)
            painter.setBrush(background(0.9))
            painter.drawRoundedRect(chip, 6, 6)
            painter.setPen(QColor(COLORS["text_primary"]))
            painter.drawText(chip, Qt.AlignCenter, "Đang dịch…")

    def _block_at(self, pos) -> LayoutBlock | None:
        for block in reversed(self.blocks):
            point = block.fit.transform.inverted()[0].map(pos)
            if block.rect.contains(point):
                return block
        return None

    def mousePressEvent(self, event):
        block = self._block_at(event.position().toPoint())
        if block is None or block.kind == "name":
            self.close()
            return
        if self.detail is not None:
            self.detail.close()
        index = next(index for index, candidate in enumerate(self.blocks) if candidate is block)
        self.detail = ResultOverlay(self.cfg)
        self.detail.edit_requested.connect(lambda segment=self.segments[index]: self._edit(segment))
        self.detail.show_segments([self.segments[index]], show_source=True)
        local = block.fit.bounds.translated(self.screen_geometry.topLeft())
        self.detail.present(local, self.screen_geometry)

    def _edit(self, segment: Segment) -> None:
        self.detail.close()  # it would go on showing the text from before the correction
        self.edit_requested.emit(segment)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self._style_image = None
        self._scroll_timer.stop()
        if self.detail is not None:
            self.detail.close()
        super().closeEvent(event)
