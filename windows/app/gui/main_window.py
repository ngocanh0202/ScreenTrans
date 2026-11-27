"""Desktop main window: a compact control surface over TrayApp's real state.

Sections, most used first: Dịch (one-shot + Live, with the Live region right there), Hiển thị (text size,
background darkness), Nhận diện chữ (OCR engine and how hard it looks at small text), Công cụ.

The app has one window: settings, terms, models and corrections open as pages inside it (← Quay lại), never as
windows stacked on top of each other (push_page).
"""
from typing import Callable

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QMainWindow, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout,
                               QWidget)

from app.gui.overlay import FONT
from app.gui.settings_dialog import OPACITIES, SCALES, nearest
from app.ocr.windows_ocr import OCR_SCALES


@dataclass(frozen=True)
class MainWindowState:
    status: str
    game: str
    model: str
    engine: str
    live_running: bool
    live_scope: str        # "region" | "screen"
    text_scale: float
    opacity: float
    ocr: str
    ocr_scale: float
    region_hotkey: str
    fullscreen_hotkey: str
    live_hotkey: str
    edit_hotkey: str = ""


class _Stepper(QWidget):
    """[−] value [+] over a fixed list of (value, label); emits the neighbouring value, never past the ends."""

    def __init__(self, options: list[tuple[float, str]], emit, parent=None):
        super().__init__(parent)
        self._options = options
        self._emit = emit
        self._index = 0
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.down = QPushButton("−")
        self.up = QPushButton("+")
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setObjectName("value")
        for button, step in ((self.down, -1), (self.up, 1)):
            button.setFixedSize(38, 34)
            button.setProperty("step", True)
            button.clicked.connect(lambda checked=False, s=step: self._step(s))
        row.addWidget(self.down)
        row.addWidget(self.label, 1)
        row.addWidget(self.up)

    def set_value(self, value: float) -> None:
        self._index = nearest(self._options, value)
        self.label.setText(self._options[self._index][1])
        self.down.setEnabled(self._index > 0)
        self.up.setEnabled(self._index < len(self._options) - 1)

    def _step(self, direction: int) -> None:
        new = max(0, min(len(self._options) - 1, self._index + direction))
        if new != self._index:
            self._emit(self._options[new][0])


class _ToolButton(QPushButton):
    """A tool button whose label is elided to its width (a long model name never widens the window)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.full_text = ""

    def set_full_text(self, text: str) -> None:
        self.full_text = text
        self._elide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        width = max(self.width() - 24, 40)
        self.setText(self.fontMetrics().elidedText(self.full_text, Qt.ElideRight, width))


class MainWindow(QMainWindow):
    translate_region = Signal()
    translate_fullscreen = Signal()
    toggle_live = Signal()
    select_live_region = Signal()
    edit_last = Signal()
    open_settings = Signal()
    edit_terms = Signal()
    open_models = Signal()
    open_analysis = Signal()
    open_data_dir = Signal()
    update_clicked = Signal()
    quit_requested = Signal()
    scale_changed = Signal(float)
    opacity_changed = Signal(float)
    ocr_changed = Signal(str)
    ocr_scale_changed = Signal(float)
    live_scope_changed = Signal(str)
    visibilityChanged = Signal(bool)

    def __init__(self, icon: QIcon, ocr_options: list[tuple[str, str, bool]], parent=None):
        super().__init__(parent)
        self._visible = False
        self.setWindowTitle("ScreenTrans")
        self.setWindowIcon(icon)
        self.setFont(QFont(FONT, 10))
        self.setFixedSize(520, 740)

        self._pages: list[QWidget] = []          # open pages, the top one shown; [] = the home screen
        self._opened_for_page = False             # shown only to show a page (hotkey from the game): hide after
        self.stack = QStackedWidget(self)
        self.setCentralWidget(self.stack)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # everything shrinks to the window width
        content = QWidget()
        content.setObjectName("content")
        scroll.setWidget(content)
        self.stack.addWidget(scroll)
        self.home = scroll
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)

        # ---- header: what the app is doing, for which game -------------------------------------------
        title = QLabel("🌐  ScreenTrans")
        title.setObjectName("title")
        self.status_label = QLabel()
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)
        self.game_label = QLabel()
        self.game_label.setObjectName("muted")
        self.game_label.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(self.status_label)
        layout.addWidget(self.game_label)
        self.update_button = self._action("", self.update_clicked.emit, "primary")
        self.update_button.setMinimumHeight(40)
        self.update_button.hide()  # only shown while a nightly update is available/downloading/ready
        layout.addWidget(self.update_button)
        self.analysis_notice = self._action("", self.open_analysis.emit, "primary")
        self.analysis_notice.setMinimumHeight(40)
        self.analysis_notice.hide()  # an auto-analysis result waits for review
        layout.addWidget(self.analysis_notice)

        # ---- Dịch 1 lần -------------------------------------------------------------------------------
        translate_once = self._card(layout, "Dịch 1 lần")
        self.region_button = self._action("", self.translate_region.emit, "primary")
        self.fullscreen_button = self._action("", self.translate_fullscreen.emit)
        translate_once.addLayout(self._pair(self.region_button, self.fullscreen_button))

        # ---- Dịch live --------------------------------------------------------------------------------
        translate_live = self._card(layout, "Dịch live")
        self.live_button = self._action("", self.toggle_live.emit, "live")
        translate_live.addWidget(self.live_button)
        self.scope_region_button = self._segment("▭  Vùng", lambda: self.live_scope_changed.emit("region"))
        self.scope_screen_button = self._segment("⛶  Cả màn hình", lambda: self.live_scope_changed.emit("screen"))
        group = QButtonGroup(self)
        group.setExclusive(True)
        group.addButton(self.scope_region_button)
        group.addButton(self.scope_screen_button)
        self.select_region_button = QPushButton("✎  Chọn vùng Live…")
        self.select_region_button.setProperty("segment", True)
        self.select_region_button.setMinimumHeight(34)
        self.select_region_button.clicked.connect(self.select_live_region.emit)
        scope_row = QHBoxLayout()
        scope_row.setSpacing(5)
        scope_row.addWidget(self._label("Live dịch:"))
        scope_row.addWidget(self.scope_region_button, 1)
        scope_row.addWidget(self.scope_screen_button, 1)
        translate_live.addLayout(scope_row)
        translate_live.addWidget(self.select_region_button)

        # ---- Hiển thị ---------------------------------------------------------------------------------
        display = self._card(layout, "Hiển thị", "Chữ trắng trên nền tối, dễ đọc trên mọi game.")
        self.scale_stepper = _Stepper(SCALES, self.scale_changed.emit)
        self.opacity_stepper = _Stepper(OPACITIES, self.opacity_changed.emit)
        display.addLayout(self._rows([("Cỡ chữ", self.scale_stepper), ("Độ tối nền", self.opacity_stepper)]))

        # ---- Nhận diện chữ ----------------------------------------------------------------------------
        ocr = self._card(layout, "Nhận diện chữ (OCR)",
                         "Bỏ sót chữ nhỏ? Tăng độ nhận diện (phóng ảnh trước khi đọc) — chậm hơn 2–3 lần.")
        self.ocr_combo = QComboBox()
        for engine, label, ok in ocr_options:
            self.ocr_combo.addItem(label, engine)
            self.ocr_combo.model().item(self.ocr_combo.count() - 1).setEnabled(ok)
        self.ocr_combo.currentIndexChanged.connect(self._ocr_selected)
        self.ocr_scale_combo = QComboBox()
        for value, label in OCR_SCALES:
            self.ocr_scale_combo.addItem(label, value)
        self.ocr_scale_combo.currentIndexChanged.connect(self._ocr_scale_selected)
        for combo in (self.ocr_combo, self.ocr_scale_combo):  # a long engine name must not widen the window
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
        ocr.addLayout(self._rows([("Bộ OCR", self.ocr_combo), ("Độ nhận diện", self.ocr_scale_combo)]))

        # ---- Công cụ ----------------------------------------------------------------------------------
        tools_box = self._card(layout, "Công cụ")
        tools = QGridLayout()
        tools.setSpacing(6)
        self.engine_button = self._tool(self.open_settings.emit)
        self.model_button = self._tool(self.open_models.emit)
        self.terms_button = self._tool(self.edit_terms.emit)
        self._set_tool(self.terms_button, "📖  Thuật ngữ")
        self.edit_button = self._tool(self.edit_last.emit)
        self.analysis_button = self._tool(self.open_analysis.emit)
        self._set_tool(self.analysis_button, "🔍  Phân tích game")
        for i, button in enumerate((self.engine_button, self.model_button, self.terms_button, self.edit_button,
                                    self.analysis_button)):
            tools.addWidget(button, i // 2, i % 2)
        tools_box.addLayout(tools)

        layout.addStretch(1)
        footer = QHBoxLayout()
        self.data_button = QPushButton("📁  Dữ liệu")
        self.data_button.clicked.connect(self.open_data_dir.emit)
        self.settings_button = QPushButton("⚙  Cài đặt đầy đủ")
        self.settings_button.clicked.connect(self.open_settings.emit)
        self.quit_button = QPushButton("⏻  Thoát")
        self.quit_button.clicked.connect(self.quit_requested.emit)
        for button in (self.data_button, self.settings_button, self.quit_button):
            button.setObjectName("link")
            footer.addWidget(button)
        self.quit_button.setProperty("danger", True)
        layout.addLayout(footer)
        self.setStyleSheet(self._stylesheet())
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, watched, event):
        """Wheel over a value control scrolls its page instead of silently changing the setting."""
        if event.type() == QEvent.Wheel:
            control = watched
            if not isinstance(control, (QComboBox, QAbstractSpinBox)) and isinstance(watched, QWidget):
                control = watched.parentWidget()  # editable combo / spin box: their line edit receives the wheel
            if isinstance(control, (QComboBox, QAbstractSpinBox)) and self.isAncestorOf(control):
                area = control.parentWidget()
                while area is not None and not isinstance(area, QScrollArea):
                    area = area.parentWidget()
                if area is not None:
                    QApplication.sendEvent(area.viewport(), event)
                    return True
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:
        if not self._visible:
            self._visible = True
            self.visibilityChanged.emit(True)

    def hideEvent(self, event) -> None:
        if self._visible:
            self._visible = False
            self.visibilityChanged.emit(False)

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
        watched = (self, self.ocr_combo, self.ocr_scale_combo, self.scope_region_button, self.scope_screen_button)
        previous = [widget.blockSignals(True) for widget in watched]
        try:
            self.status_label.setText(state.status)
            self.game_label.setText(f"Game: {state.game or '—'}")
            self.region_button.setText(f"▶  Dịch vùng\n{state.region_hotkey}")
            self.fullscreen_button.setText(f"⛶  Toàn màn hình\n{state.fullscreen_hotkey}")
            live_action = "Dừng Live" if state.live_running else "Bật Live"
            live_icon = "■" if state.live_running else "∞"
            live_scope = "Cả màn hình" if state.live_scope == "screen" else "Vùng"
            self.live_button.setText(f"{live_icon}  {live_action} · {live_scope}\n{state.live_hotkey}")
            self.live_button.setProperty("running", state.live_running)
            self.scope_region_button.setChecked(state.live_scope != "screen")
            self.scope_screen_button.setChecked(state.live_scope == "screen")
            # Disable "Chọn vùng Live" when live scope is "screen" (full screen)
            self.select_region_button.setEnabled(state.live_scope != "screen")
            self.scale_stepper.set_value(state.text_scale)
            self.opacity_stepper.set_value(state.opacity)
            self.ocr_combo.setCurrentIndex(max(0, self.ocr_combo.findData(state.ocr)))
            self.ocr_scale_combo.setCurrentIndex(nearest(OCR_SCALES, state.ocr_scale))
            self._set_tool(self.engine_button, f"🌐  Dịch bằng: {state.engine}")
            self._set_tool(self.model_button, f"🧠  Model: {state.model}")
            self._set_tool(self.edit_button, "✏  Sửa bản dịch", state.edit_hotkey)
            for widget in (self.live_button, self.scope_region_button, self.scope_screen_button, self.select_region_button):
                widget.style().unpolish(widget)
                widget.style().polish(widget)
        finally:
            for widget, blocked in zip(watched, previous):
                widget.blockSignals(blocked)

    # ---- pages: one window, no stacked dialogs -------------------------------------------------------------
    def push_page(self, page: QWidget, key: str, title: str, on_finished: Callable[[int], None]) -> None:
        """Show `page` (a QDialog) inside this window with a ← Quay lại header. Its accept/reject (Save, Cancel,
        Đóng, Esc, ←) closes the page and calls on_finished(result). A page with the same key already open is
        brought back instead of a second copy."""
        for open_page in self._pages:
            if open_page.property("page_key") == key:
                page.deleteLater()
                self._show_for_page()
                return
        page.setWindowFlags(Qt.Widget)  # a QDialog drawn inside the window, not a window of its own
        container = QWidget()
        container.setObjectName("page")
        container.setProperty("page_key", key)
        box = QVBoxLayout(container)
        box.setContentsMargins(12, 10, 12, 10)
        box.setSpacing(8)
        header = QHBoxLayout()
        back = QPushButton("←  Quay lại")
        back.setObjectName("back")
        back.clicked.connect(page.reject)
        heading = QLabel(title)
        heading.setObjectName("section")
        header.addWidget(back)
        header.addWidget(heading, 1)
        box.addLayout(header)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidget(page)
        box.addWidget(area, 1)
        container.page = page
        page.finished.connect(lambda result, c=container: self._page_finished(c, result, on_finished))
        if not self._pages:
            pass  # fixed-size window: no need to remember home size
        self._pages.append(container)
        self.stack.addWidget(container)
        self.stack.setCurrentWidget(container)
        self._fit_page(page)
        self._show_for_page()

    def pages(self) -> list[QWidget]:
        """The dialogs shown as pages, bottom to top (for tests and the tray)."""
        return [c.page for c in self._pages]

    def _page_finished(self, container: QWidget, result: int, on_finished: Callable[[int], None]) -> None:
        if container in self._pages:
            self._pages.remove(container)
            self.stack.removeWidget(container)
            container.deleteLater()
        self.stack.setCurrentWidget(self._pages[-1] if self._pages else self.home)
        if not self._pages:
            if self._opened_for_page:  # back to the game, like a dialog closing
                self._opened_for_page = False
                self.hide()
                self.setWindowFlag(Qt.WindowStaysOnTopHint, False)
        on_finished(result)

    def _fit_page(self, page: QWidget) -> None:
        """Pages scroll inside the fixed-size window; nothing to fit."""

    def _show_for_page(self) -> None:
        if not self.isVisible() or self.isMinimized():
            # opened from a hotkey while the game is in front: stay above it, like the dialogs did
            self._opened_for_page = True
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def show_analysis_notice(self, text: str | None) -> None:
        """The "result waiting" row: hidden with None."""
        self.analysis_notice.setVisible(bool(text))
        if text:
            self.analysis_notice.setText(text)

    def show_update(self, text: str | None) -> None:
        """Nightly update row: hidden with None, otherwise the given action/progress label."""
        self.update_button.setVisible(bool(text))
        if text:
            self.update_button.setText(text)

    # ---- building blocks ---------------------------------------------------------------------------------
    def _card(self, parent_layout: QVBoxLayout, title: str, hint: str = "") -> QVBoxLayout:
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(12, 10, 12, 12)
        box.setSpacing(7)
        heading = QLabel(title)
        heading.setObjectName("section")
        box.addWidget(heading)
        if hint:
            note = QLabel(hint)
            note.setObjectName("muted")
            note.setWordWrap(True)
            box.addWidget(note)
        parent_layout.addWidget(card)
        return box

    def _action(self, text: str, slot, role: str = "") -> QPushButton:
        button = QPushButton(text)
        button.setProperty("action", True)
        button.setProperty("role", role)
        button.setMinimumHeight(52)
        button.clicked.connect(slot)
        return button

    def _segment(self, text: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setCheckable(True)
        button.setProperty("segment", True)
        button.setMinimumHeight(34)
        button.clicked.connect(slot)
        return button

    def _tool(self, slot) -> "_ToolButton":
        button = _ToolButton()
        button.setProperty("tool", True)
        button.setMinimumHeight(40)
        button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)  # long model names are elided, not widening
        button.clicked.connect(slot)
        return button

    @staticmethod
    def _set_tool(button: "_ToolButton", text: str, hotkey: str = "") -> None:
        button.set_full_text(text)
        button.setToolTip(f"{text} ({hotkey})" if hotkey else text)

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("field")
        return label

    def _rows(self, rows: list[tuple[str, QWidget]]) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        for i, (text, widget) in enumerate(rows):
            grid.addWidget(self._label(text), i, 0)
            grid.addWidget(widget, i, 1)
        return grid

    @staticmethod
    def _pair(first: QWidget, second: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(first, 1)
        row.addWidget(second, 1)
        return row

    def _ocr_selected(self, index: int) -> None:
        if index >= 0:
            self.ocr_changed.emit(str(self.ocr_combo.itemData(index)))

    def _ocr_scale_selected(self, index: int) -> None:
        if index >= 0:
            self.ocr_scale_changed.emit(float(self.ocr_scale_combo.itemData(index)))

    @staticmethod
    def _stylesheet() -> str:
        return """
            QMainWindow, QScrollArea, QWidget#content { background: #0e0e13; color: #f4f4f5; }
            QFrame#card { background: #17171e; border: 1px solid #23232c; border-radius: 12px; }
            QLabel { color: #f4f4f5; background: transparent; }
            QLabel#title { font-size: 21px; font-weight: 700; }
            QLabel#status { font-size: 13px; font-weight: 600; color: #86efac; }
            QLabel#muted { color: #9a9aa5; font-size: 11px; }
            QLabel#field { color: #c9c9d1; }
            QLabel#value { font-weight: 700; }
            QLabel#section { font-size: 14px; font-weight: 700; }
            QPushButton { background: #26262f; color: #f4f4f5; border: 0; border-radius: 8px; padding: 7px 10px; }
            QPushButton:hover { background: #33333e; }
            QPushButton:disabled { color: #5d5d66; background: #1c1c22; }
            QPushButton[action="true"] { font-size: 13px; font-weight: 600; text-align: left; padding-left: 14px; }
            QPushButton[role="primary"] { background: #2563eb; }
            QPushButton[role="primary"]:hover { background: #3b74f0; }
            QPushButton[role="live"][running="true"] { background: #16a34a; }
            QPushButton[segment="true"]:checked { background: #2563eb; font-weight: 700; }
            QPushButton[tool="true"] { text-align: left; padding-left: 10px; }
            QPushButton[step="true"] { font-size: 16px; font-weight: 700; padding: 0; }
            QPushButton#link { background: transparent; color: #b5b5bf; padding: 6px 2px; }
            QPushButton#link:hover { color: #ffffff; }
            QPushButton#link[danger="true"]:hover { color: #f87171; }
            QComboBox { background: #26262f; color: #f4f4f5; border: 0; border-radius: 8px; padding: 7px 10px; }
            QComboBox QAbstractItemView { background: #26262f; color: #f4f4f5; selection-background-color: #2563eb; }
            QWidget#page, QWidget#page QScrollArea, QWidget#page QDialog { background: #0e0e13; color: #f4f4f5; }
            QPushButton#back { background: transparent; color: #93b4ff; font-weight: 600; padding: 6px 4px; }
            QPushButton#back:hover { color: #ffffff; }
            QLineEdit, QPlainTextEdit, QSpinBox { background: #1d1d25; color: #f4f4f5; border: 1px solid #33333e;
                                                  border-radius: 6px; padding: 5px 7px;
                                                  selection-background-color: #2563eb; }
            QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: #6d6d76; }
            QTableWidget, QListWidget { background: #17171e; color: #f4f4f5; alternate-background-color: #1d1d25;
                                        gridline-color: #2a2a33; border: 1px solid #2a2a33; border-radius: 6px;
                                        selection-background-color: #2563eb; }
            QHeaderView::section { background: #23232c; color: #c9c9d1; border: 0; padding: 5px; }
            QTableCornerButton::section { background: #23232c; border: 0; }
            QCheckBox, QRadioButton { color: #f4f4f5; }
            QProgressBar { background: #1d1d25; color: #f4f4f5; border: 0; border-radius: 6px; text-align: center; }
            QProgressBar::chunk { background: #2563eb; border-radius: 6px; }
            QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 2px 2px 0; border: 0; }
            QScrollBar::handle:vertical { background: #3a3a46; border-radius: 3px; min-height: 32px; margin: 0 2px; }
            QScrollBar::handle:vertical:hover { background: #55556a; margin: 0; border-radius: 4px; }
            QScrollBar::handle:vertical:pressed { background: #2563eb; margin: 0; border-radius: 4px; }
            QScrollBar:horizontal { background: transparent; height: 10px; margin: 0 2px 2px 2px; border: 0; }
            QScrollBar::handle:horizontal { background: #3a3a46; border-radius: 3px; min-width: 32px; margin: 2px 0; }
            QScrollBar::handle:horizontal:hover { background: #55556a; margin: 0; border-radius: 4px; }
            QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: 0; background: none; }
            QScrollBar::add-page, QScrollBar::sub-page { background: none; }
        """
