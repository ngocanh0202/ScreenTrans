"""Desktop main window: a compact control surface over TrayApp's real state.

Sections, most used first: Dịch (one-shot + Live, with the Live region right there), Hiển thị (text size,
background darkness), Nhận diện chữ (OCR engine and how hard it looks at small text), Công cụ.

The app has one window: settings, terms, models and corrections open as pages inside it (Quay lại), never as
windows stacked on top of each other (push_page).
"""
from typing import Callable
from string import Template

from dataclasses import dataclass, field

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMainWindow, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

from app.gui.icons import outline_icon
from app.build_info import BUILD_VERSION
from app.gui.overlay import FONT
from app.gui.settings_dialog import OPACITIES, OVERLAY_STYLES, SCALES, nearest
from app.gui.theme import COLORS
from app.gui.win32 import exclude_from_capture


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
    capture_enabled: bool = False
    capture_label: str = ""
    capture_kind: str = ""
    live_engine: str = ""
    style: str = "match"
    loading: tuple[int, int] | None = None  # (done, total) MB; (0, 0) busy, progress unknown; None: idle
    catalog: tuple = ()                    # translate.catalog.CatalogItem rows: offline then online, with status
    cloud_models: dict = field(default_factory=dict)  # cloud provider -> its models (the app-wide one first)
    translator_choice: dict = field(default_factory=dict)  # mode -> (provider, model) the game chose (model resolved)
    one_shot_ocr: str = "windows"
    live_ocr: str = "windows"
    in_use_ocr: dict = field(default_factory=dict)         # mode -> OCR really used (" — <reason>" on a fallback)
    in_use_translator: dict = field(default_factory=dict)  # mode -> translator really used (same)
    subtitles: str = ""    # the game's ready subtitles in one line ("" = none: everything goes to the translator)


class _Stepper(QWidget):
    """[giảm] value [tăng] over a fixed list of (value, label); emits the neighbouring value, never past the ends."""

    def __init__(self, options: list[tuple[float, str]], emit, parent=None):
        super().__init__(parent)
        self._options = options
        self._emit = emit
        self._index = 0
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.down = QPushButton()
        self.down.setIcon(outline_icon("remove"))
        self.down.setAccessibleName("Giảm")
        self.up = QPushButton()
        self.up.setIcon(outline_icon("add"))
        self.up.setAccessibleName("Tăng")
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
    open_subtitles = Signal()
    open_models = Signal()
    open_data_dir = Signal()
    update_clicked = Signal()
    quit_requested = Signal()
    scale_changed = Signal(float)
    opacity_changed = Signal(float)
    style_changed = Signal(str)
    ocr_changed = Signal(str, str)    # mode ("one_shot" | "live"), engine
    live_scope_changed = Signal(str)
    select_source = Signal()
    translate_selected = Signal()
    translation_changed = Signal(str, str, str)
    visibilityChanged = Signal(bool)

    def __init__(self, icon: QIcon, ocr_options: list[tuple[str, str, bool]], parent=None):
        super().__init__(parent)
        self._visible = False
        self._capture_enabled = False
        self.setWindowTitle("ScreenTrans")
        self.setWindowIcon(icon)
        self.setFont(QFont(FONT, 10))
        self.setFixedSize(520, 740)

        self._pages: list[QWidget] = []          # open pages, the top one shown; [] = the home screen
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
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        title = QLabel("ScreenTrans")
        title.setObjectName("title")
        self.version_label = QLabel(BUILD_VERSION)
        self.version_label.setObjectName("muted")
        self.version_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.version_label)
        self.status_label = QLabel()
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)
        self.game_label = QLabel()
        self.game_label.setObjectName("muted")
        self.game_label.setWordWrap(True)
        layout.addLayout(header)
        layout.addWidget(self.status_label)
        self.loading_bar = QProgressBar()  # model download, model load, OCR start: right under the status line
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setFixedHeight(6)
        self.loading_bar.hide()
        layout.addWidget(self.loading_bar)

        capture = self._card(layout, "Nguồn chụp và phạm vi")
        self.capture_group = capture.parentWidget()
        capture.addWidget(self.game_label)
        self.source_button = QPushButton("Chọn nguồn chụp…")
        self.source_button.setIcon(outline_icon("capture"))
        self.source_button.clicked.connect(self.select_source.emit)
        capture.addWidget(self.source_button)
        self.source_button.hide()
        self.scope_region_button = self._segment("Vùng", lambda: self.live_scope_changed.emit("region"), outline_icon("region"))
        self.scope_screen_button = self._segment("Cả màn hình", lambda: self.live_scope_changed.emit("screen"), outline_icon("screen"))
        group = QButtonGroup(self)
        group.setExclusive(True)
        group.addButton(self.scope_region_button)
        group.addButton(self.scope_screen_button)
        self.select_region_button = QPushButton("Chọn vùng Live…")
        self.select_region_button.setIcon(outline_icon("region"))
        self.select_region_button.setProperty("segment", True)
        self.select_region_button.setMinimumHeight(34)
        self.select_region_button.clicked.connect(self.select_live_region.emit)
        scope_row = QHBoxLayout()
        scope_row.setSpacing(5)
        self.scope_caption = self._label("Phạm vi dịch")
        scope_row.addWidget(self.scope_caption)
        scope_row.addWidget(self.scope_region_button, 1)
        scope_row.addWidget(self.scope_screen_button, 1)
        capture.addLayout(scope_row)
        capture.addWidget(self.select_region_button)

        translation = self._card(layout, "Dịch màn hình")
        self.translation_group = translation.parentWidget()
        self.region_button = self._action("", self.translate_region.emit, "primary")
        self.region_button.setIcon(outline_icon("region", on_primary=True))
        self.fullscreen_button = self._action("", self.translate_fullscreen.emit)
        self.fullscreen_button.setIcon(outline_icon("screen"))
        translation.addLayout(self._pair(self.region_button, self.fullscreen_button))
        self.translate_button = self._action("Dịch một lần", self.translate_selected.emit, "primary")
        self.translate_button.setIcon(outline_icon("translate", on_primary=True))
        translation.addWidget(self.translate_button)
        self.translate_button.hide()
        self.live_button = self._action("", self.toggle_live.emit, "live")
        self.live_button.setIcon(outline_icon("live"))
        translation.addWidget(self.live_button)

        # ---- one row per mode: what the user chose, and right under it what really runs -------------------
        self.in_use_labels: dict[tuple[str, str], QLabel] = {}
        quick = self._card(layout, "Bộ dịch")
        self.quick_translation_group = quick.parentWidget()
        self.one_shot_model, self.live_model = QComboBox(), QComboBox()
        self._catalog = None
        self._cloud_models = None
        grid = self._mode_grid()
        for mode, combo, caption in (("one_shot", self.one_shot_model, "Dịch một lần"), ("live", self.live_model, "Live")):
            combo.setAccessibleName(f"Bộ dịch cho {caption}")
            combo.activated.connect(lambda index, mode=mode, combo=combo: self._translation_selected(mode, combo, index))
            self._mode_row(grid, caption, combo, self._in_use("translator", mode))
        quick.addLayout(grid)

        ocr = self._card(layout, "Nhận diện chữ (OCR)", "Bỏ sót chữ nhỏ? Tăng “Độ nhận diện chữ” trong Cài đặt.")
        self.engine_group = ocr.parentWidget()
        self.one_shot_ocr_combo, self.live_ocr_combo = QComboBox(), QComboBox()
        self.live_ocr_warning = QLabel("Chậm khoảng 5 giây mỗi lượt đọc trên CPU, Live sẽ trễ so với lời thoại.")
        self.live_ocr_warning.setWordWrap(True)
        self.live_ocr_warning.setStyleSheet(f"color: {COLORS['warning']}; font-size: 11px;")
        self.live_ocr_warning.hide()
        grid = self._mode_grid()
        for mode, combo, caption in (("one_shot", self.one_shot_ocr_combo, "Dịch một lần"),
                                     ("live", self.live_ocr_combo, "Live")):
            combo.setAccessibleName(f"Bộ OCR cho {caption}")
            for engine, label, ok in ocr_options:
                combo.addItem(label, engine)
                combo.model().item(combo.count() - 1).setEnabled(ok)
            combo.currentIndexChanged.connect(lambda index, mode=mode, combo=combo: self._ocr_selected(mode, combo, index))
            notes = (self.live_ocr_warning,) if mode == "live" else ()
            self._mode_row(grid, caption, combo, *notes, self._in_use("ocr", mode))
        ocr.addLayout(grid)
        for combo in (self.one_shot_model, self.live_model, self.one_shot_ocr_combo, self.live_ocr_combo):
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)  # long names never widen
            combo.setMinimumContentsLength(12)

        subs = self._card(layout, "Phụ đề dịch sẵn", "Đoạn có trong file phụ đề của game hiện bản dịch sẵn, "
                                                       "không gọi bộ dịch.")
        self.subtitles_label = QLabel()
        self.subtitles_label.setWordWrap(True)
        self.subtitles_button = self._tool(self.open_subtitles.emit)
        self._set_tool(self.subtitles_button, "Phụ đề…", icon=outline_icon("notes"))
        subs.addWidget(self.subtitles_label)
        subs.addWidget(self.subtitles_button)

        # ---- Công cụ ----------------------------------------------------------------------------------
        tools_box = self._card(layout, "Công cụ")
        tools = QGridLayout()
        tools.setSpacing(6)
        self.model_button = self._tool(self._open_model_or_live)
        self.engine_button = self._tool(self.open_settings.emit)
        ocr.addLayout(self._pair(self.engine_button, self.model_button))
        self.terms_button = self._tool(self.edit_terms.emit)
        self._set_tool(self.terms_button, "Thuật ngữ", icon=outline_icon("terms"))
        self.edit_button = self._tool(self.edit_last.emit)
        for i, button in enumerate((self.terms_button, self.edit_button)):
            tools.addWidget(button, i // 2, i % 2)
        tools_box.addLayout(tools)

        display = self._card(layout, "Hiển thị", "100% theo cỡ chữ gốc. Chọn cách xử lý bản dịch dài trong Cài đặt.")
        self.scale_stepper = _Stepper(SCALES, self.scale_changed.emit)
        self.opacity_stepper = _Stepper(OPACITIES, self.opacity_changed.emit)
        self.style_combo = QComboBox()
        for value, label in OVERLAY_STYLES:
            self.style_combo.addItem(label, value)
        self.style_combo.activated.connect(lambda index: self.style_changed.emit(self.style_combo.itemData(index)))
        display.addLayout(self._rows([("Kiểu bản dịch", self.style_combo), ("Cỡ chữ", self.scale_stepper),
                                      ("Độ tối nền", self.opacity_stepper)]))

        layout.addStretch(1)
        footer = QHBoxLayout()
        self.data_button = QPushButton("Dữ liệu")
        self.data_button.setIcon(outline_icon("data"))
        self.data_button.clicked.connect(self.open_data_dir.emit)
        self.settings_button = QPushButton("Cài đặt đầy đủ")
        self.settings_button.setIcon(outline_icon("settings"))
        self.settings_button.clicked.connect(self.open_settings.emit)
        self.quit_button = QPushButton("Thoát")
        self.quit_button.setIcon(outline_icon("power"))
        self.quit_button.setAccessibleName("Thoát")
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
        if (event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter)
                and isinstance(watched, QPushButton) and self.isAncestorOf(watched) and watched.isEnabled()):
            if not event.isAutoRepeat():
                watched.click()
            return True
        if event.type() == QEvent.Wheel:
            control = watched
            if isinstance(watched, QLineEdit):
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
        self.capture_excluded = exclude_from_capture(int(self.winId()))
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
            # minimize hides to the floating "T" button / tray, like X (spec 2026-11-22); show_window's showNormal
            # brings it back. Hidden after Windows has finished minimizing: hidden during it, Windows showed it again
            QTimer.singleShot(0, self._hide_if_minimized)

    def _hide_if_minimized(self) -> None:
        if self.isMinimized():
            self.hide()

    def render(self, state: MainWindowState) -> None:
        """Replace every visible value from the controller's snapshot, without echoing change signals."""
        watched = (self, self.one_shot_ocr_combo, self.live_ocr_combo, self.one_shot_model, self.live_model,
                   self.scope_region_button, self.scope_screen_button)
        previous = [widget.blockSignals(True) for widget in watched]
        try:
            self._capture_enabled = state.capture_enabled
            self.quick_translation_group.setVisible(state.capture_enabled)
            self.engine_button.setVisible(not state.capture_enabled)
            self.model_button.setVisible(not state.capture_enabled)
            if state.capture_enabled:
                self._render_translation_models(state)
            self.status_label.setText(state.status)
            self.subtitles_label.setText(state.subtitles or "Chưa có (dùng bộ dịch)")
            if state.loading is not None:
                done, total = state.loading
                self.loading_bar.setRange(0, max(total, 0))  # 0..0: Qt's busy indicator
                self.loading_bar.setValue(min(max(done, 0), total) if total > 0 else 0)
            self.loading_bar.setVisible(state.loading is not None)
            self.game_label.setText(state.capture_label if state.capture_enabled else f"Game: {state.game or '—'}")
            self.source_button.setVisible(state.capture_enabled)
            self.translate_button.setVisible(state.capture_enabled)
            self.region_button.setVisible(not state.capture_enabled)
            self.fullscreen_button.setVisible(not state.capture_enabled)
            whole = {"window": "Toàn cửa sổ", "monitor": "Toàn màn hình"}.get(state.capture_kind, "Dịch toàn bộ")
            self.scope_screen_button.setText(whole if state.capture_enabled else "Cả màn hình")
            self.scope_region_button.setText("Dịch vùng" if state.capture_enabled else "Vùng")
            self.select_region_button.setText("Chọn vùng dịch…" if state.capture_enabled else "Chọn vùng Live…")
            self.region_button.setText(f"Dịch vùng\n{state.region_hotkey}")
            self.fullscreen_button.setText(f"Toàn màn hình\n{state.fullscreen_hotkey}")
            live_action = "Dừng Live" if state.live_running else "Bật Live"
            live_scope = (whole if state.capture_enabled else "Cả màn hình") if state.live_scope == "screen" else "Vùng"
            self.live_button.setText(f"{live_action} · {live_scope}\n{state.live_hotkey}")
            self.live_button.setIcon(outline_icon("stop" if state.live_running else "live"))
            self.live_button.setProperty("running", state.live_running)
            self.scope_region_button.setChecked(state.live_scope != "screen")
            self.scope_screen_button.setChecked(state.live_scope == "screen")
            # Disable "Chọn vùng Live" when live scope is "screen" (full screen)
            self.select_region_button.setEnabled(state.capture_enabled or state.live_scope != "screen")
            self.scale_stepper.set_value(state.text_scale)
            self.opacity_stepper.set_value(state.opacity)
            self.style_combo.setCurrentIndex(max(0, self.style_combo.findData(state.style)))
            for mode, combo, engine in (("one_shot", self.one_shot_ocr_combo, state.one_shot_ocr),
                                        ("live", self.live_ocr_combo, state.live_ocr)):
                combo.setCurrentIndex(max(0, combo.findData(engine)))
                self._show_in_use(("ocr", mode), state.in_use_ocr.get(mode, ""))
            self.live_ocr_warning.setVisible(state.live_ocr == "rapid")
            self._set_tool(self.engine_button, f"Dịch một lần: {state.engine}" if state.capture_enabled
                           else f"Dịch bằng: {state.engine}", icon=outline_icon("translate"))
            self._set_tool(self.model_button, f"Live: {state.live_engine}" if state.capture_enabled
                           else f"Model: {state.model}", icon=outline_icon("model"))
            self._set_tool(self.edit_button, "Sửa bản dịch", state.edit_hotkey, icon=outline_icon("edit"))
            for widget in (self.live_button, self.scope_region_button, self.scope_screen_button, self.select_region_button):
                widget.style().unpolish(widget)
                widget.style().polish(widget)
        finally:
            for widget, blocked in zip(watched, previous):
                widget.blockSignals(blocked)

    def _render_translation_models(self, state: MainWindowState) -> None:
        """Every translator of the catalog under its group heading, with its status; the mode's choice selected."""
        from app.gui.model_choices import add_connection_heading, add_status_item
        from app.translate.providers import supports

        for mode, combo in (("one_shot", self.one_shot_model), ("live", self.live_model)):
            if (self._catalog, self._cloud_models) != (state.catalog, state.cloud_models):
                combo.clear()
                for title, group in (("Ngoại tuyến", "offline"), ("Trực tuyến", "online")):
                    add_connection_heading(combo, title)
                    for item in state.catalog:
                        if item.group != group or not supports(item.provider, mode):
                            continue
                        # spec decision 1: each suggested model of a cloud translator under its name
                        for model in state.cloud_models.get(item.provider) or (item.model,):
                            label = f"{item.label} · {model}" if item.group == "online" and model else item.label
                            add_status_item(combo, label, (item.provider, model), item.status)
            wanted = state.translator_choice.get(mode)  # the profile's choice (shown with or without a source)
            if wanted is None:
                chosen = next((item for item in state.catalog if mode in item.used_for), None)
                wanted = (chosen.provider, chosen.model) if chosen is not None else None
            chosen = next((item for item in state.catalog if wanted and item.provider == wanted[0]
                           and (item.group == "online" or item.model == wanted[1])), None)
            combo.setCurrentIndex(next((row for row in range(combo.count()) if combo.itemData(row) == wanted), -1))
            text = state.in_use_translator.get(mode, "")
            if chosen is not None and chosen.state in ("downloading", "failed", "no_key", "no_url"):
                text = f"{text} · {chosen.status.split(' · Đang dùng')[0]}"  # why the choice is not running yet
            self._show_in_use(("translator", mode), text)
        self._catalog, self._cloud_models = state.catalog, state.cloud_models

    def _translation_selected(self, mode: str, combo: QComboBox, index: int) -> None:
        choice = combo.itemData(index)
        if choice:
            self.translation_changed.emit(mode, *choice)

    def _in_use(self, kind: str, mode: str) -> QLabel:
        label = QLabel()
        label.setObjectName("muted")
        label.setWordWrap(True)
        label.hide()
        self.in_use_labels[(kind, mode)] = label
        return label

    def _show_in_use(self, key: tuple[str, str], text: str) -> None:
        label = self.in_use_labels[key]
        label.setText(f"Đang dùng: {text}" if text else "")
        label.setVisible(bool(text))

    def _open_model_or_live(self) -> None:
        if self._capture_enabled:
            self.open_settings.emit()
        else:
            self.open_models.emit()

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
        back = QPushButton("Quay lại")
        back.setIcon(outline_icon("arrow_back"))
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
        on_finished(result)

    def _fit_page(self, page: QWidget) -> None:
        """Pages scroll inside the fixed-size window; nothing to fit."""

    def _show_for_page(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def show_update(self, text: str | None) -> None:
        """Update button lives in Settings now; kept for caller compatibility."""
        return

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

    def _segment(self, text: str, slot, icon=None) -> QPushButton:
        button = QPushButton(text)
        button.setCheckable(True)
        button.setProperty("segment", True)
        button.setMinimumHeight(34)
        if icon is not None:
            button.setIcon(icon)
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
    def _set_tool(button: "_ToolButton", text: str, hotkey: str = "", icon=None) -> None:
        button.set_full_text(text)
        button.setToolTip(f"{text} ({hotkey})" if hotkey else text)
        if icon is not None:
            button.setIcon(icon)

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
    def _mode_grid() -> QGridLayout:
        """Captions in one column, choices in the next: both modes' boxes line up."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)
        return grid

    def _mode_row(self, grid: QGridLayout, caption: str, combo: QWidget, *notes: QWidget) -> None:
        """A caption and its box, then each note (warning, "Đang dùng: …") right under the box."""
        row = grid.rowCount() if grid.count() else 0
        if row:
            grid.setRowMinimumHeight(row, 6)  # a gap between the two modes
            row += 1
        grid.addWidget(self._label(caption), row, 0)
        grid.addWidget(combo, row, 1)
        for offset, note in enumerate(notes, 1):
            grid.addWidget(note, row + offset, 1)

    @staticmethod
    def _pair(first: QWidget, second: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(first, 1)
        row.addWidget(second, 1)
        return row

    def _ocr_selected(self, mode: str, combo: QComboBox, index: int) -> None:
        if index >= 0:
            self.ocr_changed.emit(mode, str(combo.itemData(index)))

    @staticmethod
    def _stylesheet() -> str:
        return Template("""
            QMainWindow, QScrollArea, QWidget#content { background: $bg_page; color: $text_primary; }
            QFrame#card { background: $bg_surface; border: 1px solid $border; border-radius: 12px; }
            QLabel { color: $text_primary; background: transparent; }
            QLabel#title { font-size: 22px; font-weight: 700; }
            QLabel#status { font-size: 13px; font-weight: 600; color: $primary; }
            QLabel#muted { color: $text_secondary; font-size: 11px; }
            QLabel#field { color: $text_primary; }
            QLabel#value { font-weight: 700; }
            QLabel#section { font-size: 14px; font-weight: 700; }
            QPushButton { background: $bg_surface_elevated; color: $text_primary; border: 1px solid $border;
                          border-radius: 8px; padding: 7px 10px; }
            QPushButton:hover { background: $bg_glow; border-color: $secondary; }
            QPushButton:focus, QComboBox:focus { border: 1px solid $primary; }
            QPushButton:disabled { color: $text_secondary; background: $bg_surface; }
            QPushButton[action="true"] { font-size: 13px; font-weight: 600; text-align: left; padding-left: 14px; }
            QPushButton[role="primary"], QPushButton[segment="true"]:checked {
                background: $primary; color: $text_on_primary; border-color: $primary; font-weight: 700; }
            QPushButton[role="primary"]:hover, QPushButton[segment="true"]:checked:hover {
                background: $accent_hover; border-color: $accent_hover; }
            QPushButton[role="primary"]:pressed { background: $secondary; border-color: $secondary; }
            QPushButton[role="live"][running="true"] { background: $success; border-color: $success; }
            QPushButton[tool="true"] { text-align: left; padding-left: 10px; }
            QPushButton[step="true"] { font-size: 16px; font-weight: 700; padding: 0; }
            QPushButton#link { background: transparent; color: $text_secondary; border-color: transparent; padding: 6px 2px; }
            QPushButton#link:hover { color: $text_primary; }
            QPushButton#link:focus { border-color: $primary; }
            QPushButton#link[danger="true"]:hover { color: $error; }
            QComboBox { background: $bg_surface_elevated; color: $text_primary; border: 1px solid $border;
                        border-radius: 8px; padding: 7px 10px; }
            QComboBox QAbstractItemView { background: $bg_surface_elevated; color: $text_primary;
                                         selection-background-color: $primary; selection-color: $text_on_primary; }
            QWidget#page, QWidget#page QScrollArea, QWidget#page QDialog { background: $bg_page; color: $text_primary; }
            QPushButton#back { background: transparent; color: $primary; border-color: transparent;
                               font-weight: 600; padding: 6px 4px; }
            QPushButton#back:hover { color: $accent_hover; }
            QLineEdit, QPlainTextEdit, QSpinBox { background: $bg_surface; color: $text_primary; border: 1px solid $border;
                                                  border-radius: 6px; padding: 5px 7px;
                                                  selection-background-color: $primary; selection-color: $text_on_primary; }
            QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: $text_secondary; }
            QTableWidget, QListWidget { background: $bg_surface; color: $text_primary; alternate-background-color: $bg_page;
                                        gridline-color: $border; border: 1px solid $border; border-radius: 6px;
                                        selection-background-color: $primary; selection-color: $text_on_primary; }
            QHeaderView::section { background: $bg_surface_elevated; color: $text_primary; border: 0; padding: 5px; }
            QTableCornerButton::section { background: $bg_surface_elevated; border: 0; }
            QCheckBox, QRadioButton { color: $text_primary; }
            QProgressBar { background: $bg_surface; color: $text_primary; border: 0; border-radius: 6px; text-align: center; }
            QProgressBar::chunk { background: $primary; border-radius: 6px; }
            QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 2px 2px 0; border: 0; }
            QScrollBar::handle:vertical { background: $border; border-radius: 3px; min-height: 32px; margin: 0 2px; }
            QScrollBar::handle:vertical:hover { background: $secondary; margin: 0; border-radius: 4px; }
            QScrollBar::handle:vertical:pressed { background: $primary; margin: 0; border-radius: 4px; }
            QScrollBar:horizontal { background: transparent; height: 10px; margin: 0 2px 2px 2px; border: 0; }
            QScrollBar::handle:horizontal { background: $border; border-radius: 3px; min-width: 32px; margin: 2px 0; }
            QScrollBar::handle:horizontal:hover { background: $secondary; }
            QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: 0; background: none; }
            QScrollBar::add-page, QScrollBar::sub-page { background: none; }
        """).substitute(COLORS)
