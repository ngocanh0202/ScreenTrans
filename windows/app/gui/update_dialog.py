"""Stable release update confirmation."""
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from app.gui.icons import outline_icon
from app.gui.theme import SPACE
from app.gui.widgets import PageArea, heading, note, stylesheet, wrapped_label

WHERE = "Cài đặt → Cập nhật"
NOTES_HEIGHT = 160


class UpdateDialog(QDialog):
    """Non-blocking: shown with open(); `on_confirm` / `on_defer` run after it closes. Closing with X / Esc is
    "not now" for this run only (asked again next start), "Để sau" skips this build for good."""

    def __init__(self, version: str, on_confirm, on_defer, parent=None, notes: str = ""):
        super().__init__(parent, Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Cập nhật ScreenTrans")
        self.setFixedWidth(400)
        self.choice = ""  # "confirm" / "defer" / "" (closed)
        # its own window: the same dark theme as the main window, whatever the system theme is
        self.setStyleSheet(stylesheet())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACE["xl"], SPACE["l"], SPACE["xl"], SPACE["l"])
        layout.setSpacing(SPACE["m"])
        layout.addWidget(heading("Có bản cập nhật mới", "title"))
        info = wrapped_label()
        info.setTextFormat(Qt.RichText)
        info.setText(f"Phiên bản <b>{escape(version)}</b> trên GitHub.<br>"
                     "Dữ liệu và cài đặt của bạn được giữ nguyên. ScreenTrans tải bản mới ở nền; tải xong bấm "
                     f"<b>Cập nhật &amp; khởi động lại</b> trong {WHERE}.")
        layout.addWidget(info)

        notes_text = (notes or "").strip()
        if notes_text:
            text = note(notes_text)
            text.setAlignment(Qt.AlignTop)
            area = PageArea(text)
            area.setFocusPolicy(Qt.StrongFocus)  # long notes can be scrolled with the keys
            area.setAccessibleName("Có gì mới")
            area.setFixedHeight(NOTES_HEIGHT)
            layout.addWidget(heading("Có gì mới"))
            layout.addWidget(area)

        row = QHBoxLayout()
        row.setSpacing(SPACE["s"])
        self.update_button = QPushButton("Cập nhật ngay")
        self.update_button.setIcon(outline_icon("download", on_primary=True))
        self.update_button.setMinimumHeight(36)
        self.update_button.setDefault(True)
        self.update_button.setProperty("role", "primary")
        self.update_button.clicked.connect(lambda: self._close_with("confirm"))
        self.defer_button = QPushButton("Để sau")
        self.defer_button.setIcon(outline_icon("close"))
        self.defer_button.setMinimumHeight(36)
        self.defer_button.setToolTip(f"Không hỏi lại bản này; vẫn cập nhật được trong {WHERE}.")
        self.defer_button.clicked.connect(lambda: self._close_with("defer"))
        row.addWidget(self.update_button, 1)
        row.addWidget(self.defer_button, 1)
        layout.addLayout(row)

        self.finished.connect(lambda _: self._run(on_confirm, on_defer))

    def showEvent(self, event) -> None:
        # Qt opens a window no taller than a part of the screen, and its lowest height does not count wrapped lines
        self.setFixedHeight(self.layout().totalHeightForWidth(self.width()))
        super().showEvent(event)

    def _close_with(self, choice: str) -> None:
        self.choice = choice
        self.accept() if choice == "confirm" else self.reject()

    def _run(self, on_confirm, on_defer) -> None:
        if self.choice == "confirm":
            on_confirm()
        elif self.choice == "defer":
            on_defer()
