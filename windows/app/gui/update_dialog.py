"""Stable release update confirmation."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout

from app.gui.icons import outline_icon
from app.gui.overlay import FONT
from app.gui.theme import COLORS


class UpdateDialog(QDialog):
    """Non-blocking: shown with open(); `on_confirm` / `on_defer` run after it closes. Closing with X / Esc is
    "not now" for this run only (asked again next start), "Để sau" skips this build for good."""

    def __init__(self, version: str, on_confirm, on_defer, parent=None, notes: str = ""):
        super().__init__(parent, Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Cập nhật ScreenTrans")
        self.setFont(QFont(FONT, 10))
        self.setFixedWidth(400)
        self.choice = ""  # "confirm" / "defer" / "" (closed)
        from app.gui.main_window import MainWindow

        # its own window: the same dark theme as the main window, whatever the system theme is
        self.setStyleSheet(MainWindow._stylesheet() + f" QDialog {{ background: {COLORS['bg_page']}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        title = QLabel("Có bản cập nhật mới")
        title.setFont(QFont(FONT, 13, QFont.Bold))
        layout.addWidget(title)

        info = QLabel(f"Phiên bản <b>{version}</b> trên GitHub.<br>"
                      "Dữ liệu và cài đặt của bạn được giữ nguyên. ScreenTrans tải bản mới ở nền; "
                      "tải xong bấm <b>Cập nhật &amp; khởi động lại</b> trong cửa sổ chính hoặc khay hệ thống.")
        info.setWordWrap(True)
        info.setObjectName("field")
        layout.addWidget(info)

        notes_text = (notes or "").strip()
        if notes_text:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            notes_label = QLabel(notes_text)
            notes_label.setWordWrap(True)
            notes_label.setObjectName("muted")
            notes_label.setTextFormat(Qt.PlainText)
            scroll.setWidget(notes_label)
            scroll.setMinimumHeight(80)
            scroll.setMaximumHeight(220)
            layout.addWidget(QLabel("Có gì mới:"))
            layout.addWidget(scroll)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.update_button = QPushButton("Cập nhật ngay")
        self.update_button.setIcon(outline_icon("download", on_primary=True))
        self.update_button.setMinimumHeight(36)
        self.update_button.setDefault(True)
        self.update_button.setProperty("role", "primary")
        self.update_button.clicked.connect(lambda: self._close_with("confirm"))
        self.defer_button = QPushButton("Để sau")
        self.defer_button.setIcon(outline_icon("close"))
        self.defer_button.setMinimumHeight(36)
        self.defer_button.setToolTip("Không hỏi lại bản này; vẫn cập nhật được bằng nút cập nhật trong cửa sổ chính / khay.")
        self.defer_button.clicked.connect(lambda: self._close_with("defer"))
        row.addWidget(self.update_button, 1)
        row.addWidget(self.defer_button, 1)
        layout.addLayout(row)

        self.finished.connect(lambda _: self._run(on_confirm, on_defer))

    def _close_with(self, choice: str) -> None:
        self.choice = choice
        self.accept() if choice == "confirm" else self.reject()

    def _run(self, on_confirm, on_defer) -> None:
        if self.choice == "confirm":
            on_confirm()
        elif self.choice == "defer":
            on_defer()
