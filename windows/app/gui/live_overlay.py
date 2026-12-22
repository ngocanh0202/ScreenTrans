"""Click-through Live translations drawn over their source text."""
from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from app.config import Overlay as OverlayCfg
from app.gui.overlay import background, capture_viewport, physical_to_logical, source_is_covered
from app.gui.theme import COLORS
from app.gui.translation_layout import LayoutBlock, block_rect, place_blocks, preferred_size, text_rotation
from app.gui.win32 import exclude_from_capture
from app.live.style import BlockStyle
from app.ocr.deskew import bounds

LIVE_FLAGS = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
              | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)


class AreaOverlay(QWidget):
    def __init__(self, cfg: OverlayCfg, screen_geometry: QRect, dpr: float, capture_bounds=None, covered=()):
        super().__init__(None, LIVE_FLAGS)
        self.cfg = cfg
        self.screen_geometry = screen_geometry
        self.dpr = dpr
        self.blocks: dict[str, LayoutBlock] = {}
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setGeometry(screen_geometry)
        self._viewport, self._covered = capture_viewport(screen_geometry, dpr, capture_bounds, covered)
        self._shown_once = False
        self.capture_excluded = False
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(50)
        self._scroll_timer.timeout.connect(self.update)

    def set_block(self, key: str, text: str, box: tuple[float, float, float, float], origin: tuple[int, int],
                  kind: str = "text", font_px: float | None = None, colors: BlockStyle | None = None,
                  angle: float = 0.0, line_height: float = 0.0, line_pitch: float = 0.0) -> None:
        """`line_height` / `line_pitch`: the source rows (physical px), the translation is drawn on them."""
        source = physical_to_logical(block_rect(box, origin), self.screen_geometry, self.dpr)
        source.translate(-self.screen_geometry.topLeft())
        pivot = physical_to_logical((*origin, 0, 0), self.screen_geometry, self.dpr).topLeft()
        pivot -= self.screen_geometry.topLeft()
        size = preferred_size(box[3] - box[1], self.dpr, self.cfg.text_scale, font_px)
        if colors is not None:
            fg, bg = QColor(*colors.text), QColor(*colors.bg)
        else:
            fg = QColor(COLORS["warning"] if kind == "name" else COLORS["text_primary"])
            bg = background(self.cfg.opacity)
        previous = self.blocks.get(key)
        block = LayoutBlock(source, text, size, kind, fg, bg, angle, text_rotation(pivot, angle),
                            line_height=line_height / self.dpr, pitch=line_pitch / self.dpr)
        if previous is not None and previous.text == text:
            block.started = previous.started
        self.blocks[key] = block
        self._refresh()

    def placed(self) -> dict[str, QRect]:
        return {key: block.fit.bounds for key, block in self.blocks.items()}

    def remove_block(self, key: str) -> None:
        if self.blocks.pop(key, None) is not None:
            self._refresh()

    def _refresh(self) -> None:
        if not self._shown_once:
            self._shown_once = True
            self.capture_excluded = exclude_from_capture(int(self.winId()))
            self.show()
        if place_blocks(list(self.blocks.values()), self._viewport, self.cfg.long_text, self._covered):
            if not self._scroll_timer.isActive():
                self._scroll_timer.start()
        else:
            self._scroll_timer.stop()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setClipRect(self._viewport)
        for block in self.blocks.values():
            block.paint(painter)

    def closeEvent(self, event):
        self._scroll_timer.stop()
        super().closeEvent(event)


class DesktopAreaOverlay:
    """Keep each Live block in the coordinate space of its physical monitor."""

    def __init__(self, cfg, screen_for_physical, capture_bounds=None, covered=()):
        self.cfg = cfg
        self._screen_for_physical = screen_for_physical
        self._capture_bounds = capture_bounds
        self._covered = covered
        self._views = {}
        self._blocks = {}

    def set_block(self, key, text, box, origin, *args, **kwargs) -> None:
        projected = bounds(box, kwargs.get("angle", 0.0))
        if source_is_covered(projected, origin, self._covered):
            self.remove_block(key)
            return
        x0, y0, x1, y1 = projected
        screen = self._screen_for_physical(origin[0] + (x0 + x1) / 2, origin[1] + (y0 + y1) / 2)
        if screen is None:
            self.remove_block(key)
            return
        previous = self._blocks.get(key)
        if previous is not None and previous != screen:
            self._views[previous].remove_block(key)
        self._blocks[key] = screen
        if screen not in self._views:
            self._views[screen] = AreaOverlay(self.cfg, QRect(screen.geometry()), screen.devicePixelRatio(),
                                             self._capture_bounds, self._covered)
        self._views[screen].set_block(key, text, box, origin, *args, **kwargs)

    def remove_block(self, key) -> None:
        screen = self._blocks.pop(key, None)
        if screen is not None:
            self._views[screen].remove_block(key)

    def close(self) -> None:
        for view in self._views.values():
            view.close()
        self._views.clear()
        self._blocks.clear()
