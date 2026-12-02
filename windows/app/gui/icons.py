"""Outline-style icons for the desktop UI (SVG assets rendered as QIcons)."""
from pathlib import Path

from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

from app.gui.theme import COLORS

ASSETS = Path(__file__).resolve().parent / "assets"
ICON_NAMES = (
    "add", "analysis", "analytics", "arrow_back",
    "backup", "block", "camera", "capture",
    "check", "close", "copy", "data",
    "delete", "download", "edit", "edit_note",
    "folder", "game", "key", "live",
    "lock", "model", "notes", "ocr",
    "play", "power", "refresh", "region",
    "remove", "restore", "save", "screen",
    "settings", "share", "speed", "stop",
    "terms", "tools", "translate", "update",
    "upload",
)


def _on_primary(source: QIcon, size: int) -> QPixmap:
    """The same glyph in the dark label colour used on the bright accent fill."""
    pixmap = QPixmap(source.pixmap(size, size))
    painter = QPainter(pixmap)
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QColor(COLORS["text_on_primary"]))
    painter.end()
    return pixmap


def outline_icon(name: str, on_primary: bool = False) -> QIcon:
    """Outline-style icon (SVG asset) for a UI control; call sites pick the colour from COLORS.

    A checked button paints the accent fill, so the On state carries a dark glyph instead of the
    light idle one. `on_primary=True` is for buttons that always sit on the accent fill.
    """
    source = QIcon(str(ASSETS / f"{name}.svg"))
    icon = QIcon() if on_primary else QIcon(source)
    for size in (16, 24, 32, 48):
        dark = _on_primary(source, size)
        icon.addPixmap(dark, QIcon.Mode.Normal, QIcon.State.On)
        if on_primary:
            icon.addPixmap(dark, QIcon.Mode.Normal, QIcon.State.Off)
    return icon


def validate_icons() -> int:
    """Render every packaged icon so a frozen build cannot silently lose its SVG assets."""
    for name in ICON_NAMES:
        path = ASSETS / f"{name}.svg"
        icon = outline_icon(name)
        pixmap = icon.pixmap(24, 24)
        if icon.isNull() or pixmap.isNull() or pixmap.width() != 24 or pixmap.height() != 24:
            raise RuntimeError(f"Cannot render outline icon: {path}")
        image = pixmap.toImage()
        if not any(image.pixelColor(x, y).alpha() for y in range(image.height()) for x in range(image.width())):
            raise RuntimeError(f"Outline icon renders empty: {path}")
    return len(ICON_NAMES)
