"""Render the app icon (app/gui/assets/brand/app.svg) into app.ico for the exe (screentrans.spec).

Run from windows/ after changing the SVG:  python scripts/make_app_icon.py
"""
import io
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "app" / "gui" / "assets" / "brand"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)  # Explorer, taskbar, Alt+Tab and the large views


def render_png(svg: Path, size: int) -> bytes:
    from PySide6.QtCore import QBuffer, QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(str(svg)).render(painter, QRectF(0, 0, size, size))
    painter.end()
    buffer = QBuffer()
    buffer.open(QBuffer.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def main() -> int:
    from PIL import Image
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841 (QPainter needs it)
    images = [Image.open(io.BytesIO(render_png(ASSETS / "app.svg", s))).convert("RGBA") for s in SIZES]
    target = ASSETS / "app.ico"
    images[-1].save(target, format="ICO", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    print(f"{target}: {', '.join(map(str, SIZES))} px")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
