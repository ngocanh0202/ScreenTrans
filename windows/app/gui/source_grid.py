"""The windows or screens that are open now, as tiles with a small picture: a click on one chooses it as the source.

It only shows what it is given and keeps the pictures in memory, never on disk: SelectedCapture lists and captures them.
"""
from collections.abc import Collection, Sequence

from PIL import Image
from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from app.gui.icons import tinted_icon
from app.gui.source_picker import MAX_TILES, _pixmap
from app.gui.theme import COLORS, RADIUS, SPACE
from app.gui.widgets import ElidedLabel, plain_tooltip
from app.screen_session import CaptureSource

COLUMNS = 3
WIDE_FROM = 960        # the width from which more than one row stands in a single one
THUMB_SHAPE = 9 / 16
THUMB_HIGHEST = 120
PLACEHOLDER_SIZE = 28


class _Thumb(QWidget):
    """The picture of a source as large as fits, or an icon while there is none."""

    def __init__(self):
        super().__init__()
        self.image: Image.Image | None = None
        self._shown = None

    def set_image(self, image: Image.Image | None) -> None:
        if image is not self.image:
            self.image, self._shown = image, None if image is None else _pixmap(image)
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["bg_surface"]))
        painter.drawRoundedRect(self.rect(), RADIUS["control"], RADIUS["control"])
        if self._shown is None:
            grey = COLORS["text_secondary"]
            size = QSize(PLACEHOLDER_SIZE, PLACEHOLDER_SIZE)
            tinted_icon("capture", grey, grey).paint(painter, self._middle(size))
        else:
            painter.drawPixmap(self._middle(self._shown.size().scaled(self.size(), Qt.KeepAspectRatio)), self._shown)

    def _middle(self, size: QSize) -> QRect:
        place = QRect(QPoint(), size)
        place.moveCenter(self.rect().center())
        return place


class SourceTile(QPushButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.source: CaptureSource | None = None
        self.pressed_source: CaptureSource | None = None  # a new list may change `source` before the release
        self.pressed.connect(lambda: setattr(self, "pressed_source", self.source))
        self.setProperty("tile", True)
        self.thumb, self.name, self.note = _Thumb(), ElidedLabel(), ElidedLabel()
        self.note.setObjectName("muted")
        box = QVBoxLayout(self)
        box.setContentsMargins(SPACE["xs"], SPACE["xs"], SPACE["xs"], SPACE["xs"])
        box.setSpacing(0)
        box.addWidget(self.thumb, 1)
        box.addSpacing(SPACE["xs"])
        for part in (self.name, self.note):
            box.addWidget(part)
        for part in (self.thumb, self.name, self.note):
            part.setAttribute(Qt.WA_TransparentForMouseEvents)  # the whole tile is one button

    def show_source(self, source: CaptureSource, image: Image.Image | None, note: str) -> None:
        self.source = source
        name = source.label.partition(f"  ·  {source.app_id}")[0] if source.app_id else source.label
        self.name.setText(name)
        self.note.setText(note)
        self.thumb.set_image(image)
        self.setToolTip(plain_tooltip(source.label))
        self.setAccessibleName(f"{source.label}, {note}" if note else source.label)

    def clear(self) -> None:
        self.source = self.pressed_source = None
        self.name.setText("")
        self.note.setText("")
        self.thumb.set_image(None)
        self.setToolTip("")
        self.setAccessibleName("")

    def height_at(self, width: int) -> int:
        inside = width - 2 * SPACE["xs"]
        texts = self.name.sizeHint().height() + self.note.sizeHint().height()
        return min(round(inside * THUMB_SHAPE), THUMB_HIGHEST) + texts + 3 * SPACE["xs"]


class SourceGrid(QWidget):
    chosen = Signal(object)  # CaptureSource

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tiles = [SourceTile(self) for _ in range(MAX_TILES)]  # always the same ones: the focus and its order stay
        for tile in self.tiles:
            tile.hide()
            tile.clicked.connect(lambda checked=False, tile=tile: self.chosen.emit(tile.pressed_source))

    def show_sources(self, sources: Sequence[tuple[CaptureSource, Image.Image | None]], known: Collection[str]) -> None:
        """A picture that has not arrived yet leaves the one this source had. Tiles without a source keep nothing."""
        before = {(tile.source.kind, tile.source.label): tile.thumb.image for tile in self.tiles if tile.source}
        for tile, (source, image) in zip(self.tiles, sources):
            note = "" if source.kind == "monitor" else "Đã có hồ sơ" if source.app_id in known else "Chưa có hồ sơ"
            tile.show_source(source, image or before.get((source.kind, source.label)), note)
        for index, tile in enumerate(self.tiles):
            tile.setVisible(index < len(sources))
            if index >= len(sources):
                tile.clear()
        self._place()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place()

    def _place(self) -> None:
        """Only the width decides: a height that depended on the height of the page could go round in circles."""
        count, gap = sum(not tile.isHidden() for tile in self.tiles), SPACE["m"]
        columns = MAX_TILES if count > COLUMNS and self.width() >= WIDE_FROM else COLUMNS
        width = (self.width() - (columns - 1) * gap) // columns
        height = self.tiles[0].height_at(width)
        for index, tile in enumerate(self.tiles):
            row, column = divmod(index, columns)
            tile.setGeometry(column * (width + gap), row * (height + gap), width, height)
        rows = -(-count // columns)
        self.setFixedHeight(max(0, rows * (height + gap) - gap))
