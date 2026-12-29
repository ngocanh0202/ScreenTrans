"""The picture of the capture source on the home page, with the newest translations over their text.

It only shows what it is given and keeps the last picture in memory, never on disk: TrayApp feeds it from the frame the
capture already has. Everything is laid out in the pixels of that frame and scaled down as one picture.
"""
from collections.abc import Iterable
from time import monotonic

from PIL import Image
from PySide6.QtCore import QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from app.config import Overlay as OverlayCfg
from app.gui.icons import outline_icon
from app.gui.overlay import background
from app.gui.source_picker import _pixmap
from app.gui.theme import COLORS, RADIUS, SPACE
from app.gui.translation_layout import LayoutBlock, block_rect, place_blocks, preferred_size, text_rotation
from app.gui.widgets import wrapped_label
from app.live.style import sample_image_style
from app.pipeline import Segment
from app.screen_session import NormalizedRegion

DARKEST = 8          # a picture without any value above this is a black one
DIM = 170            # of 255: how far a picture that is not of now goes into the background
NOTE_WIDTH = 420
WAITING = "Chưa có hình của nguồn."
BLACK_FRAME = "Khung hình mới bị đen."
LAST_PICTURE = "Đây là hình gần nhất."
NO_REGION = "Chưa có vùng dịch. Hãy chọn phần có lời thoại."


class CapturePreview(QWidget):
    choose_region = Signal()
    choose_source = Signal()  # the source is lost: another one is wanted

    def __init__(self, cfg: OverlayCfg, parent=None):
        super().__init__(parent)
        self._cfg = cfg
        self._match = False  # draw in the colours of the picture ("Giống game")
        self._image: Image.Image | None = None  # the last good picture; nobody draws into a captured frame
        self._black = False                     # a black one came after it
        self._scaled: tuple[QSize, QPixmap] | None = None
        self._segments: list[Segment] = []
        self._regions: list[NormalizedRegion] = []
        self._blocks: tuple[tuple, list[LayoutBlock]] | None = None
        self._state = self._reason = ""
        self._needs_region = False
        self.setAccessibleName("Ảnh xem trước nguồn chụp")

        self.region_button = QPushButton("Chọn vùng dịch…")
        self.region_button.setIcon(outline_icon("region"))
        self.region_button.clicked.connect(self.choose_region)
        self.source_button = QPushButton("Chọn nguồn khác")
        self.source_button.setIcon(outline_icon("capture"))
        self.source_button.clicked.connect(self.choose_source)
        self.note = wrapped_label("previewNote")
        self.note.setAlignment(Qt.AlignCenter)
        self.note.setMaximumWidth(NOTE_WIDTH)
        corner, middle, box = QHBoxLayout(), QHBoxLayout(), QVBoxLayout(self)
        self._corner, self._box = corner, box
        corner.addStretch(1)
        corner.addWidget(self.region_button)
        middle.addStretch(1)
        middle.addWidget(self.note, 100)
        middle.addStretch(1)
        box.setContentsMargins(SPACE["s"], SPACE["s"], SPACE["s"], SPACE["s"])
        box.setSpacing(SPACE["s"])
        box.addLayout(corner)
        box.addStretch(1)
        box.addLayout(middle)
        box.addWidget(self.source_button, 0, Qt.AlignHCenter)
        box.addStretch(1)
        self._show_notes()

    # ---- what it is given ------------------------------------------------------------------------------------------
    def set_frame(self, image: Image.Image | None) -> None:
        """The newest picture of the source; None forgets everything about it. A black one leaves the last one."""
        if image is None:
            self._image, self._scaled, self._black = None, None, False
            self.set_segments([])
        elif image is self._image:
            self._black = False
        else:
            self._black = _is_black(image)
            if not self._black:
                if self._image is not None and self._image.size != image.size:
                    self.set_segments([])  # their places are those of the old size
                self._image, self._scaled = image, None
                self.updateGeometry()  # the page gives it the height of its shape
        self._show_notes()

    def set_segments(self, segments: Iterable[Segment]) -> None:
        """The translations to draw, their boxes in the pixels of the frame."""
        self._segments, self._blocks = list(segments), None
        self.update()

    def set_style(self, style: str) -> None:
        """How the game draws its translations: "classic" (as long as nobody says otherwise) or "match"."""
        self._match = style == "match"
        self.update()

    def set_regions(self, regions: Iterable[NormalizedRegion]) -> None:
        self._regions = list(regions)
        self.update()

    def set_state(self, state: str, reason: str = "", needs_region: bool = False) -> None:
        """`state`: MainWindowState.source_state; `reason`: why the source cannot be read now ("": it can);
        `needs_region`: one is to be translated, and none is chosen: the picture invites to do so."""
        if needs_region != self._needs_region:
            self._corner.removeWidget(self.region_button)
            self._box.removeWidget(self.region_button)
            if needs_region:  # under the note
                self._box.insertWidget(self._box.indexOf(self.source_button), self.region_button, 0, Qt.AlignHCenter)
            else:
                self._corner.addWidget(self.region_button)
        self._state, self._reason, self._needs_region = state, reason, needs_region
        self._show_notes()

    def picture(self) -> Image.Image | None:
        return self._image

    def segments(self) -> list[Segment]:
        return list(self._segments)

    def regions(self) -> list[NormalizedRegion]:
        return list(self._regions)

    def _show_notes(self) -> None:
        trouble = self._reason or (BLACK_FRAME if self._black else "")
        if self._image is None:
            text = trouble or WAITING
        else:
            text = f"{trouble} {LAST_PICTURE}" if trouble else NO_REGION if self._needs_region else ""
        self.note.setText(text)
        self.note.setVisible(bool(text))
        self.setAccessibleDescription(text)
        self.region_button.setVisible(self._state != "lost")
        self.source_button.setVisible(self._state == "lost")
        self.update()

    # ---- drawing ---------------------------------------------------------------------------------------------------
    def image_rect(self) -> QRect:
        """Where the picture lies: as large as fits, in its own shape."""
        if self._image is None:
            return QRect()
        size = QSize(*self._image.size).scaled(self.size(), Qt.KeepAspectRatio).expandedTo(QSize(1, 1))
        return QRect((self.width() - size.width()) // 2, (self.height() - size.height()) // 2,
                     size.width(), size.height())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["bg_surface"]))
        painter.drawRoundedRect(self.rect(), RADIUS["control"], RADIUS["control"])
        if self._image is None:
            return
        area = self.image_rect()
        painter.setClipRect(area)
        painter.drawPixmap(area.topLeft(), self._pixmap(area.size()))
        width, height = self._image.size
        painter.save()
        painter.translate(area.topLeft())
        painter.scale(area.width() / width, area.height() / height)
        for block in self._placed():
            block.started = monotonic()  # a text too long for its place shows its beginning: nothing scrolls here
            block.paint(painter)
        border = QPen(QColor(COLORS["primary"]), 2)
        border.setCosmetic(True)
        painter.setPen(border)
        painter.setBrush(Qt.NoBrush)
        for region in self._regions:
            painter.drawRect(QRect(*region.pixels(width, height)))
        painter.restore()
        if self._reason or self._black:
            veil = QColor(COLORS["bg_page"])
            veil.setAlpha(DIM)
            painter.fillRect(area, veil)

    def _pixmap(self, size: QSize) -> QPixmap:
        """The picture at the size it is shown in, scaled once for every new picture."""
        ratio = self.devicePixelRatioF()
        real = QSize(max(1, round(size.width() * ratio)), max(1, round(size.height() * ratio)))
        if self._scaled is None or self._scaled[0] != real:
            self._scaled = real, _pixmap(_shrunk(self._image, real.toTuple()))
        pixmap = self._scaled[1]
        pixmap.setDevicePixelRatio(ratio)
        return pixmap

    def _placed(self) -> list[LayoutBlock]:
        """The translations laid out over the frame, as the overlay in the game does it."""
        cfg = self._cfg
        key = cfg.text_scale, cfg.opacity, cfg.long_text, self._match
        if self._blocks is None or self._blocks[0] != key:
            blocks = [self._block(s) for s in self._segments if s.translation or s.kind == "name"]
            place_blocks(blocks, QRect(0, 0, *self._image.size), cfg.long_text)
            self._blocks = key, blocks
        return self._blocks[1]

    def _block(self, seg: Segment) -> LayoutBlock:
        is_name = seg.kind == "name"
        colors = sample_image_style(self._image, seg.box, seg.line_height, seg.angle) if self._match else None
        return LayoutBlock(QRect(*block_rect(seg.box, (0, 0))), seg.source if is_name else seg.translation,
                           preferred_size(seg.line_height or seg.box[3] - seg.box[1], 1.0, self._cfg.text_scale),
                           seg.kind,
                           QColor(*colors.text) if colors else QColor(COLORS["warning" if is_name else "text_primary"]),
                           QColor(*colors.bg) if colors else background(self._cfg.opacity),
                           seg.angle, text_rotation(QPointF(0, 0), seg.angle), line_height=seg.line_height,
                           pitch=seg.line_pitch)


def _shrunk(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Live draws on this thread too: four pixels of the picture for each one shown are enough, and several times
    faster than all of them."""
    double = 2 * size[0], 2 * size[1]
    if image.width >= double[0] and image.height >= double[1]:
        return image.resize(double, Image.Resampling.NEAREST).reduce(2)
    return image.resize(size, Image.Resampling.BILINEAR)


def _is_black(image: Image.Image) -> bool:
    """Looks at a few pixels first: hardly any picture needs more."""
    def dark(part: Image.Image) -> bool:
        return part.convert("L").getextrema()[1] <= DARKEST

    return dark(image.resize((32, 18), Image.Resampling.NEAREST)) and dark(image)
