"""Small floating button that appears when the main window is hidden (like Android's FAB)."""
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QGuiApplication
from PySide6.QtWidgets import QWidget

from app.gui.theme import COLORS


class FloatingButton(QWidget):
    """A small circular button anchored to the bottom-right of the primary screen."""

    clicked = Signal()

    _SIZE = 44
    _MARGIN = 16  # px from screen edge

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFont(QFont("Segoe UI", 12, QFont.Bold))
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
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["primary"]))
        painter.drawEllipse(2, 2, self._SIZE - 4, self._SIZE - 4)
        painter.setPen(QColor(COLORS["text_on_primary"]))
        painter.drawText(self.rect(), Qt.AlignCenter, "ST")
        painter.end()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def move_to_current_position(self) -> None:
        """Recompute position in case the screen geometry changed."""
        self.move(FloatingButton._compute_position())
