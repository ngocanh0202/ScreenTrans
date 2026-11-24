"""Desktop main window: an Android-like control surface over TrayApp's real state."""
from dataclasses import dataclass

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMainWindow,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from app.gui.overlay import FONT
from app.gui.settings_dialog import SCALES


@dataclass(frozen=True)
class MainWindowState:
    status: str
    game: str
    model: str
    engine: str
    live_running: bool
    live_scope: str
    style: str
    text_scale: float
    long_text: str
    ocr: str
    region_hotkey: str
    fullscreen_hotkey: str
    live_hotkey: str


class MainWindow(QMainWindow):
    translate_region = Signal()
    translate_fullscreen = Signal()
    toggle_live = Signal()
    open_settings = Signal()
    edit_terms = Signal()
    open_models = Signal()
    open_data_dir = Signal()
    update_clicked = Signal()
    quit_requested = Signal()
    style_changed = Signal(str)
    scale_changed = Signal(float)
    long_text_changed = Signal(str)
    ocr_changed = Signal(str)

    def __init__(self, icon: QIcon, ocr_options: list[tuple[str, str, bool]], parent=None):
        super().__init__(parent)
        self.setWindowTitle("ScreenTrans")
        self.setWindowIcon(icon)
        self.setFont(QFont(FONT, 10))
        self.setMinimumSize(360, 320)
        available = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(560, available.width()), min(720, available.height()))
        self._text_scale = 1.0
        self._scale_values = [float(value) for value, _ in SCALES]

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        scroll.setWidget(content)
        self.setCentralWidget(scroll)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        title = QLabel("🌐  ScreenTrans")
        title.setObjectName("title")
        self.status_label = QLabel()
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)
        self.game_label = QLabel()
        self.game_label.setObjectName("muted")
        layout.addWidget(title)
        layout.addWidget(self.status_label)
        layout.addWidget(self.game_label)
        self.update_button = self._action("", self.update_clicked.emit, "primary")
        self.update_button.setMinimumHeight(44)
        self.update_button.hide()  # only shown while a nightly update is available/downloading/ready
        layout.addWidget(self.update_button)

        self.region_button = self._action("▶  Dịch vùng", self.translate_region.emit, "primary")
        self.fullscreen_button = self._action("⛶  Toàn màn hình", self.translate_fullscreen.emit)
        self.live_button = self._action("", self.toggle_live.emit, "live")
        layout.addWidget(self.region_button)
        layout.addWidget(self.fullscreen_button)
        layout.addWidget(self.live_button)

        layout.addWidget(self._caption("⚙  Cài đặt", title=True))
        layout.addWidget(self._caption("Kiểu bản dịch"))
        self.readable_button = self._segment("👁  Dễ đọc", lambda: self.style_changed.emit("classic"))
        self.match_button = self._segment("🎮  Giống game", lambda: self.style_changed.emit("match"))
        style_group = QButtonGroup(self)
        style_group.setExclusive(True)
        style_group.addButton(self.readable_button)
        style_group.addButton(self.match_button)
        layout.addLayout(self._pair(self.readable_button, self.match_button))

        layout.addWidget(self._caption("Cỡ chữ bản dịch"))
        scale_row = QHBoxLayout()
        self.scale_down_button = self._square("−", lambda: self._step_scale(-1))
        self.scale_label = QLabel()
        self.scale_label.setAlignment(Qt.AlignCenter)
        self.scale_up_button = self._square("+", lambda: self._step_scale(1))
        scale_row.addWidget(self.scale_down_button)
        scale_row.addWidget(self.scale_label, 1)
        scale_row.addWidget(self.scale_up_button)
        layout.addLayout(scale_row)

        layout.addWidget(self._caption("Khi bản dịch dài"))
        self.grow_button = self._segment("↕  Kéo dài khung", lambda: self.long_text_changed.emit("grow"))
        self.shrink_button = self._segment("🔍  Thu nhỏ chữ", lambda: self.long_text_changed.emit("shrink"))
        long_group = QButtonGroup(self)
        long_group.setExclusive(True)
        long_group.addButton(self.grow_button)
        long_group.addButton(self.shrink_button)
        layout.addLayout(self._pair(self.grow_button, self.shrink_button))

        layout.addWidget(self._caption("Bộ OCR"))
        self.ocr_combo = QComboBox()
        for engine, label, available in ocr_options:
            self.ocr_combo.addItem(label, engine)
            self.ocr_combo.model().item(self.ocr_combo.count() - 1).setEnabled(available)
        self.ocr_combo.currentIndexChanged.connect(self._ocr_selected)
        layout.addWidget(self.ocr_combo)

        layout.addWidget(self._caption("Công cụ"))
        tools = QGridLayout()
        tools.setSpacing(8)
        self.engine_button = self._tool("🌐", "Dịch bằng", self.open_settings.emit)
        self.terms_button = self._tool("📖", "Thuật ngữ", self.edit_terms.emit)
        self.model_button = self._tool("🧠", "Model", self.open_models.emit)
        for column, button in enumerate((self.engine_button, self.terms_button, self.model_button)):
            tools.addWidget(button, 0, column)
        layout.addLayout(tools)

        footer = QHBoxLayout()
        self.data_button = QPushButton("Thư mục dữ liệu")
        self.data_button.clicked.connect(self.open_data_dir.emit)
        self.settings_button = QPushButton("Cài đặt đầy đủ")
        self.settings_button.clicked.connect(self.open_settings.emit)
        self.quit_button = QPushButton("Thoát")
        self.quit_button.setObjectName("danger")
        self.quit_button.clicked.connect(self.quit_requested.emit)
        for button in (self.data_button, self.settings_button, self.quit_button):
            button.setObjectName("link")
            footer.addWidget(button)
        layout.addLayout(footer)
        self.setStyleSheet(self._stylesheet())

    def closeEvent(self, event) -> None:
        """Closing the control surface leaves the tray app, Live and hotkeys running."""
        event.ignore()
        self.hide()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and self.isMinimized():
            self.hide()

    def render(self, state: MainWindowState) -> None:
        """Replace every visible value from the controller's snapshot, without echoing change signals."""
        watched = (self, self.ocr_combo, self.readable_button, self.match_button, self.grow_button, self.shrink_button)
        previous = [widget.blockSignals(True) for widget in watched]
        try:
            self.status_label.setText(state.status)
            self.game_label.setText(f"Game: {state.game or '—'}")
            self.region_button.setText(f"▶  Dịch vùng\n{state.region_hotkey}")
            self.fullscreen_button.setText(f"⛶  Toàn màn hình\n{state.fullscreen_hotkey}")
            live_action = "Dừng Live" if state.live_running else "Bật Live"
            live_icon = "■" if state.live_running else "∞"
            live_scope = "Toàn màn hình" if state.live_scope == "screen" else "Vùng"
            self.live_button.setText(f"{live_icon}  {live_action} · {live_scope}\n{state.live_hotkey}")
            self.live_button.setProperty("running", state.live_running)
            self.readable_button.setChecked(state.style == "classic")
            self.match_button.setChecked(state.style == "match")
            self._text_scale = state.text_scale
            self.scale_label.setText(f"{round(state.text_scale * 100)}%")
            self.grow_button.setChecked(state.long_text == "grow")
            self.shrink_button.setChecked(state.long_text == "shrink")
            self.ocr_combo.setCurrentIndex(max(0, self.ocr_combo.findData(state.ocr)))
            self.engine_button.setText(f"🌐\nDịch bằng: {state.engine}")
            self.model_button.setText(f"🧠\nModel: {state.model}")
            for widget in (self.live_button, self.readable_button, self.match_button, self.grow_button, self.shrink_button):
                widget.style().unpolish(widget)
                widget.style().polish(widget)
        finally:
            for widget, blocked in zip(watched, previous):
                widget.blockSignals(blocked)

    def show_update(self, text: str | None) -> None:
        """Nightly update row: hidden with None, otherwise the given action/progress label."""
        self.update_button.setVisible(bool(text))
        if text:
            self.update_button.setText(text)

    def _action(self, text: str, slot, role: str = "") -> QPushButton:
        button = QPushButton(text)
        button.setProperty("action", True)
        button.setProperty("role", role)
        button.setMinimumHeight(56)
        button.clicked.connect(slot)
        return button

    def _segment(self, text: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setCheckable(True)
        button.setProperty("segment", True)
        button.setMinimumHeight(40)
        button.clicked.connect(slot)
        return button

    def _square(self, text: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setFixedSize(48, 42)
        button.clicked.connect(slot)
        return button

    def _tool(self, icon: str, label: str, slot) -> QPushButton:
        button = QPushButton(f"{icon}\n{label}")
        button.setProperty("tool", True)
        button.setMinimumHeight(72)
        button.clicked.connect(slot)
        return button

    @staticmethod
    def _caption(text: str, title: bool = False) -> QLabel:
        label = QLabel(text)
        label.setObjectName("section" if title else "muted")
        return label

    @staticmethod
    def _pair(first: QWidget, second: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(5)
        row.addWidget(first, 1)
        row.addWidget(second, 1)
        return row

    def _step_scale(self, direction: int) -> None:
        if self._text_scale not in self._scale_values:
            return
        current = self._scale_values.index(self._text_scale)
        new = max(0, min(len(self._scale_values) - 1, current + direction))
        if new != current:
            self.scale_changed.emit(self._scale_values[new])

    def _ocr_selected(self, index: int) -> None:
        if index >= 0:
            self.ocr_changed.emit(str(self.ocr_combo.itemData(index)))

    @staticmethod
    def _stylesheet() -> str:
        return """
            QMainWindow, QScrollArea, QScrollArea > QWidget > QWidget { background: #101016; color: #f4f4f5; }
            QLabel { color: #f4f4f5; background: transparent; }
            QLabel#title { font-size: 25px; font-weight: 700; padding-bottom: 4px; }
            QLabel#status { font-size: 14px; font-weight: 600; }
            QLabel#muted { color: #a0a0aa; font-size: 12px; }
            QLabel#section { font-size: 17px; font-weight: 700; padding-top: 10px; }
            QPushButton { background: #26262f; color: #f4f4f5; border: 0; border-radius: 9px; padding: 9px 12px; }
            QPushButton:hover { background: #34343f; }
            QPushButton:disabled { color: #6d6d76; background: #1c1c22; }
            QPushButton[action="true"] { font-size: 15px; font-weight: 600; text-align: left; padding-left: 20px; }
            QPushButton[role="primary"] { background: #2563eb; }
            QPushButton[role="live"][running="true"] { background: #16a34a; }
            QPushButton[segment="true"]:checked { background: #2563eb; font-weight: 700; }
            QPushButton[tool="true"] { padding: 8px 4px; }
            QPushButton#link { background: transparent; color: #b5b5bf; padding: 8px 2px; }
            QComboBox { background: #26262f; color: #f4f4f5; border: 0; border-radius: 9px; padding: 10px; }
            QComboBox QAbstractItemView { background: #26262f; color: #f4f4f5; selection-background-color: #2563eb; }
        """
