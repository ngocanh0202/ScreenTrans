"""Outline-style icons for the desktop UI (SVG assets rendered as QIcons)."""
from pathlib import Path

from PySide6.QtGui import QIcon

ASSETS = Path(__file__).resolve().parent / "assets"


def outline_icon(name: str) -> QIcon:
    """Outline-style icon (SVG asset) for a UI control; call sites pick the colour from COLORS."""
    return QIcon(str(ASSETS / f"{name}.svg"))
