"""Nightly update confirmation dialog: "Cập nhật ngay" / "Để sau"."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QHBoxLayout, QPushButton
from PySide6.QtGui import QFont


class UpdateDialog(QDialog):
    """Confirmation dialog shown when a new nightly build is available."""

    def __init__(self, sha: str, on_confirm, on_defer):
        super().__init__()
        self.setWindowTitle("Cập nhật ScreenTrans")
        self.setModal(True)
        self.setFixedWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Title
        title = QLabel("⬆  Có bản cập nhật mới")
        title.setFont(QFont("", 14, QFont.Bold))
        layout.addWidget(title)

        # Version info
        info = QLabel(
            f"SHA: {sha[:12]}\n\n"
            "Bản nightly mới nhất trên GitHub. Dữ liệu và cài đặt của bạn được giữ nguyên.\n"
            "ScreenTrans sẽ tự tải về và cài đặt."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #ccc;")
        layout.addWidget(info)

        # Buttons row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)

        update_btn = QPushButton("Cập nhật ngay")
        update_btn.setMinimumHeight(40)
        update_btn.setStyleSheet("""
            QPushButton {
                background-color: #2563eb;
                color: white;
                border-radius: 6px;
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton:hover { background-color: #1d4ed8; }
        """)
        update_btn.clicked.connect(lambda: (self.accept(), on_confirm()))

        defer_btn = QPushButton("Để sau")
        defer_btn.setMinimumHeight(40)
        defer_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                color: #a0a0b0;
                border: 1px solid #3a3a4a;
                border-radius: 6px;
                font-size: 13px;
            }
            QPushButton:hover { border-color: #555; color: #ddd; }
        """)
        defer_btn.clicked.connect(lambda: (self.reject(), on_defer()))

        btn_row.addWidget(update_btn, 1)
        btn_row.addWidget(defer_btn, 1)
        layout.addLayout(btn_row)