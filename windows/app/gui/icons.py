"""Outline-style icons for the desktop UI (SVG assets rendered as QIcons)."""
from pathlib import Path

from PySide6.QtGui import QIcon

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


def outline_icon(name: str) -> QIcon:
    """Outline-style icon (SVG asset) for a UI control; call sites pick the colour from COLORS."""
    return QIcon(str(ASSETS / f"{name}.svg"))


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
