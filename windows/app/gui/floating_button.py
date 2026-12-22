"""Small floating button that appears when the main window is hidden (like Android's FAB)."""
from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from app.gui.icons import ASSETS


class FloatingButton(QWidget):
    """A small button anchored to the bottom-right of the primary screen: the app icon (assets/brand/app.svg)."""

    clicked = Signal()

    _SIZE = 44
    _MARGIN = 16  # px from screen edge

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self._icon = QSvgRenderer(str(ASSETS / "brand" / "app.svg"), self)
        pos = self._compute_position()
        self.setGeometry(pos.x(), pos.y(), self._SIZE, self._SIZE)

    @staticmethod
    def _compute_position() -> QPoint:
        screen = QGuiApplication.primaryScreen().availableGeometry()
        x = screen.right() - FloatingButton._SIZE - FloatingButton._MARGIN + 1
        y = screen.bottom() - FloatingButton._SIZE - FloatingButton._MARGIN + 1
        return QPoint(max(0, x), max(0, y))

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        self._icon.render(painter, QRectF(self.rect()))
        painter.end()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def move_to_current_position(self) -> None:
        """Recompute position in case the screen geometry changed."""
        self.move(FloatingButton._compute_position())
