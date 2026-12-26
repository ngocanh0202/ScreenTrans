"""Desktop main window: a side menu (theme.NAV) and the page it shows, over TrayApp's real state.

A menu entry either has a page of its own (set_page) or is opened by TrayApp (page_requested). The app has one
window: dialogs open as child pages inside it (push_page), never as windows stacked on top of each other.
"""
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMainWindow, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

from app.gui.icons import outline_icon, tinted_icon
from app.build_info import BUILD_VERSION
from app.gui.overlay import FONT
from app.gui.settings_dialog import FILE as SETTINGS_FILE, OPACITIES, OVERLAY_STYLES, SCALES, save_settings
from app.gui.theme import COLORS, NAV, SPACE
from app.gui.widgets import ElidedLabel, NavRail, Segmented, Stepper, plain_tooltip, stylesheet
from app.gui.widgets import field as form_row
from app.gui.win32 import exclude_from_capture

FIRST_SIZE = QSize(1120, 720)  # logical pixels, like every size here: Qt applies the screen's scaling
SMALLEST_SIZE = QSize(900, 600)
LARGEST_SIDE = 16384  # a saved side above this is a broken file, not a screen
OVERHANG = 8  # the invisible borders of a snapped window may reach this far outside the screen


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


def _wrapped(name: str = "") -> QLabel:
    """A text that wraps, and never widens its page when one word is wider than the page."""
    label = QLabel()
    label.setObjectName(name)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setMinimumWidth(1)
    return label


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
    page_requested = Signal(str)      # a menu entry (theme.NAV id) was chosen: fill its page, or open it

    def __init__(self, icon: QIcon, ocr_options: list[tuple[str, str, bool]], parent=None,
                 data_dir: Path | None = None):
        super().__init__(parent)
        self._visible = False
        self._capture_enabled = False
        self.setWindowTitle("ScreenTrans")
        self.setWindowIcon(icon)
        self.setFont(QFont(FONT, 10))
        self._data_dir = data_dir                # where settings.json keeps the window's size; None: not kept
        self.setMinimumSize(SMALLEST_SIZE)
        self.resize((self.load_window_size() or FIRST_SIZE).expandedTo(SMALLEST_SIZE))
        self._known_size = self.size()           # the size the user did not choose just now
        self._placed = False
        self._place = self.geometry()            # where the last show put it

        self._pages: list[QWidget] = []          # open child pages, the top one shown; [] = the menu's page
        self._tabs: dict[str, QWidget] = {}      # menu entry -> its own page
        self._current = "home"
        self.nav = NavRail(NAV)
        self.nav.selected.connect(self.show_page)
        self.stack = QStackedWidget()
        frame = QWidget()
        columns = QHBoxLayout(frame)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        columns.addWidget(self.nav)
        columns.addWidget(self.stack, 1)
        self.setCentralWidget(frame)
        self.home = self._build_home(ocr_options)
        self.set_page("home", self.home)
        self._show_top()
        self.setStyleSheet(stylesheet())
        QApplication.instance().installEventFilter(self)

    def _build_home(self, ocr_options: list[tuple[str, str, bool]]) -> QScrollArea:
        """The controls of the old window, as they were, until the new home page takes their place."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # everything shrinks to the window width
        content = QWidget()
        content.setObjectName("content")
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(SPACE["xl"], SPACE["l"], SPACE["xl"], SPACE["l"])
        layout.setSpacing(SPACE["l"])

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
        self.status_label = _wrapped("status")
        self.game_label = ElidedLabel()
        self.game_label.setObjectName("muted")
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
        self.scope_choice = Segmented([("region", "Vùng"), ("screen", "Cả màn hình")])
        self.scope_choice.changed.connect(self.live_scope_changed.emit)
        self.select_region_button = QPushButton("Chọn vùng Live…")
        self.select_region_button.setIcon(outline_icon("region"))
        self.select_region_button.setMinimumHeight(34)
        self.select_region_button.clicked.connect(self.select_live_region.emit)
        capture.addWidget(form_row("Phạm vi dịch", self.scope_choice))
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
        for mode, combo, caption in (("one_shot", self.one_shot_model, "Dịch một lần"), ("live", self.live_model, "Live")):
            combo.setAccessibleName(f"Bộ dịch cho {caption}")
            combo.activated.connect(lambda index, mode=mode, combo=combo: self._translation_selected(mode, combo, index))
            quick.addWidget(form_row(caption, combo, self._in_use("translator", mode)))

        ocr = self._card(layout, "Nhận diện chữ (OCR)", "Bỏ sót chữ nhỏ? Tăng “Độ nhận diện chữ” trong Cài đặt.")
        self.engine_group = ocr.parentWidget()
        self.one_shot_ocr_combo, self.live_ocr_combo = QComboBox(), QComboBox()
        self.live_ocr_warning = _wrapped("warning")
        self.live_ocr_warning.setText("Chậm khoảng 5 giây mỗi lượt đọc trên CPU, Live sẽ trễ so với lời thoại.")
        self.live_ocr_warning.hide()
        for mode, combo, caption in (("one_shot", self.one_shot_ocr_combo, "Dịch một lần"),
                                     ("live", self.live_ocr_combo, "Live")):
            combo.setAccessibleName(f"Bộ OCR cho {caption}")
            for engine, label, ok in ocr_options:
                combo.addItem(label, engine)
                combo.model().item(combo.count() - 1).setEnabled(ok)
            combo.currentIndexChanged.connect(lambda index, mode=mode, combo=combo: self._ocr_selected(mode, combo, index))
            notes = (self.live_ocr_warning,) if mode == "live" else ()
            ocr.addWidget(form_row(caption, combo, *notes, self._in_use("ocr", mode)))
        for combo in (self.one_shot_model, self.live_model, self.one_shot_ocr_combo, self.live_ocr_combo):
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)  # long names never widen
            combo.setMinimumContentsLength(12)

        subs = self._card(layout, "Phụ đề dịch sẵn", "Đoạn có trong file phụ đề của game hiện bản dịch sẵn, "
                                                       "không gọi bộ dịch.")
        self.subtitles_label = _wrapped()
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
        self.scale_stepper = Stepper(SCALES, self.scale_changed.emit)
        self.opacity_stepper = Stepper(OPACITIES, self.opacity_changed.emit)
        self.style_combo = QComboBox()
        for value, label in OVERLAY_STYLES:
            self.style_combo.addItem(label, value)
        self.style_combo.activated.connect(lambda index: self.style_changed.emit(self.style_combo.itemData(index)))
        for caption, control in (("Kiểu bản dịch", self.style_combo), ("Cỡ chữ", self.scale_stepper),
                                 ("Độ tối nền", self.opacity_stepper)):
            display.addWidget(form_row(caption, control))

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
        return scroll

    def eventFilter(self, watched, event):
        """Wheel over a value control scrolls its page instead of silently changing the setting."""
        kind = event.type()
        if kind != QEvent.KeyPress and kind != QEvent.Wheel:  # every event of the app comes through here
            return False
        if (kind == QEvent.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter)
                and isinstance(watched, QPushButton) and self.isAncestorOf(watched) and watched.isEnabled()):
            if not event.isAutoRepeat():
                watched.click()
            return True
        if kind == QEvent.Wheel:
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
        return False

    def showEvent(self, event) -> None:
        self.capture_excluded = exclude_from_capture(int(self.winId()))
        if not event.spontaneous():
            self._fit_to_screen()
            self._place = self.geometry()
        if not self._visible:
            self._visible = True
            self.visibilityChanged.emit(True)

    def hideEvent(self, event) -> None:
        if self._visible:
            self._visible = False
            self.save_window_size()
            self.visibilityChanged.emit(False)

    def closeEvent(self, event) -> None:
        """Closing the control surface leaves the tray app, Live and hotkeys running."""
        event.ignore()
        self.hide()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and self.isMinimized():
            # minimize hides to the floating "T" button / tray, like X (spec 2026-11-22); bring_up() shows it
            # again. Hidden after Windows has finished minimizing: hidden during it, Windows showed it again
            QTimer.singleShot(0, self._hide_if_minimized)

    def _hide_if_minimized(self) -> None:
        if self.isMinimized():
            self.hide()

    def keyPressEvent(self, event) -> None:
        """Esc closes the open child page also while the focus is on the menu (inside the page it does so itself)."""
        if event.key() == Qt.Key_Escape and self._pages:
            self._pages[-1].page.reject()
        else:
            super().keyPressEvent(event)

    def bring_up(self) -> None:
        """Show the window in front, as large as it was: a maximised one stays maximised."""
        hidden = not self.isVisible()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        if hidden and not (self.isMaximized() or self.isFullScreen()):
            # Windows shows a snapped window where it was before the snap. Through the handle: the widget still
            # believes it is in its place, and would do nothing
            self.windowHandle().setGeometry(self._place)
        self.raise_()
        self.activateWindow()

    # ---- size: remembered in settings.json, always inside the screen ---------------------------------------
    def load_window_size(self) -> QSize | None:
        """The size the user left the window at; None when there is none, or it makes no sense."""
        saved = (self._settings() or {}).get("window_size")
        if (isinstance(saved, list) and len(saved) == 2
                and all(type(side) is int and 0 < side <= LARGEST_SIDE for side in saved)):
            return QSize(*saved)
        return None

    def save_window_size(self) -> None:
        """Keep a size the user chose. Of a maximised window this is the size it goes back to."""
        if self.isMaximized() or self.isMinimized() or self.isFullScreen():
            size = self.normalGeometry().size()
        else:
            size = self.size()
        if self._data_dir is None or size.isEmpty() or size == self._known_size:
            return
        settings = self._settings()
        if settings is None:  # unreadable now: the user may still repair it
            return
        try:
            save_settings(self._data_dir, {**settings, "window_size": [size.width(), size.height()]})
        except OSError:
            return  # only a size: not worth a message, the next hide tries again
        self._known_size = size

    def _settings(self) -> dict | None:
        """settings.json; {} when there is none yet, None when it cannot be read."""
        if self._data_dir is None:
            return {}
        try:
            data = json.loads((Path(self._data_dir) / SETTINGS_FILE).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _available(self) -> QRect:
        """The screen without its task bar, in logical pixels."""
        return self.screen().availableGeometry()

    def _fit_to_screen(self) -> None:
        """The screen can be smaller than last time, elsewhere, or (small laptop, 150 %) below the smallest size."""
        if self.isMaximized() or self.isFullScreen():
            return
        area = self._available()
        frame = self.frameGeometry()
        room = area.size() - (frame.size() - self.size())
        self.setMinimumSize(SMALLEST_SIZE.boundedTo(room))
        if self._placed and area.adjusted(-OVERHANG, -OVERHANG, OVERHANG, OVERHANG).contains(frame):
            return
        if self.width() > room.width() or self.height() > room.height():
            self.resize(self.size().boundedTo(room))
            self._known_size = self.size()  # not the user's choice: the larger size stays saved
            frame.setSize(frame.size().boundedTo(area.size()))
        if not self._placed:
            frame.moveCenter(area.center())
        self.move(max(area.left(), min(frame.left(), area.right() + 1 - frame.width())),
                  max(area.top(), min(frame.top(), area.bottom() + 1 - frame.height())))
        self._placed = True

    def render(self, state: MainWindowState) -> None:
        """Replace every visible value from the controller's snapshot, without echoing change signals."""
        watched = (self, self.one_shot_ocr_combo, self.live_ocr_combo, self.one_shot_model, self.live_model)
        previous = [widget.blockSignals(True) for widget in watched]
        try:
            self._capture_enabled = state.capture_enabled
            self.quick_translation_group.setVisible(state.capture_enabled)
            self.engine_button.setVisible(not state.capture_enabled)
            self.model_button.setVisible(not state.capture_enabled)
            if state.capture_enabled:
                self._render_translation_models(state)
            self.status_label.setText(state.status)
            self.status_label.setToolTip(plain_tooltip(state.status))
            self.subtitles_label.setText(state.subtitles or "Chưa có (dùng bộ dịch)")
            self.subtitles_label.setToolTip(plain_tooltip(state.subtitles))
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
            self.scope_choice.buttons["screen"].setText(whole if state.capture_enabled else "Cả màn hình")
            self.scope_choice.buttons["region"].setText("Dịch vùng" if state.capture_enabled else "Vùng")
            self.select_region_button.setText("Chọn vùng dịch…" if state.capture_enabled else "Chọn vùng Live…")
            self.region_button.setText(f"Dịch vùng\n{state.region_hotkey}")
            self.fullscreen_button.setText(f"Toàn màn hình\n{state.fullscreen_hotkey}")
            live_action = "Dừng Live" if state.live_running else "Bật Live"
            live_scope = (whole if state.capture_enabled else "Cả màn hình") if state.live_scope == "screen" else "Vùng"
            self.live_button.setText(f"{live_action} · {live_scope}\n{state.live_hotkey}")
            green = COLORS["success_text"]  # like the label beside it
            self.live_button.setIcon(tinted_icon("stop", green, green) if state.live_running else outline_icon("live"))
            self.live_button.setProperty("running", state.live_running)
            self.scope_choice.set_value("screen" if state.live_scope == "screen" else "region")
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
            self.live_button.style().unpolish(self.live_button)  # its look depends on "running"
            self.live_button.style().polish(self.live_button)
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
        label = _wrapped("muted")
        label.hide()
        self.in_use_labels[(kind, mode)] = label
        return label

    def _show_in_use(self, key: tuple[str, str], text: str) -> None:
        label = self.in_use_labels[key]
        label.setText(f"Đang dùng: {text}" if text else "")
        label.setToolTip(plain_tooltip(text))
        label.setVisible(bool(text))

    def _open_model_or_live(self) -> None:
        if self._capture_enabled:
            self.open_settings.emit()
        else:
            self.open_models.emit()

    # ---- the menu and its pages ----------------------------------------------------------------------------
    def set_page(self, page: str, widget: QWidget) -> None:
        """Give a menu entry its own page (instead of the one it had)."""
        old = self._tabs.get(page)
        self._tabs[page] = widget
        self.stack.addWidget(widget)
        if old is not None:
            self._show_top()
            self.stack.removeWidget(old)
            old.deleteLater()

    def current_page(self) -> str:
        """The menu entry that is highlighted: the open child page's, else the one of the page below it."""
        for container in reversed(self._pages):
            if container.property("page_key") in self.nav.buttons:
                return container.property("page_key")
        return self._current

    def show_page(self, page: str) -> None:
        """What a click on the menu does: child pages close like Hủy, then the page is shown or asked for. Nothing
        else happens when that page is already open as a child page, or a child page refuses to close."""
        if page not in self.nav.buttons:
            raise ValueError(f"Unknown page: {page}")
        while self._pages:
            top = self._pages[-1]
            if top.property("page_key") == page:
                return
            top.page.reject()
            if top in self._pages:  # e.g. a model is being downloaded
                return
        if page in self._tabs:
            self._current = page
        self._show_top()
        self.page_requested.emit(page)

    def _show_top(self) -> None:
        self.stack.setCurrentWidget(self._pages[-1] if self._pages else self._tabs[self._current])
        self.nav.set_current(self.current_page())

    # ---- child pages: one window, no stacked dialogs -------------------------------------------------------
    def push_page(self, page: QWidget, key: str, title: str, on_finished: Callable[[int], None]) -> None:
        """Show `page` (a QDialog) inside this window with a ← Quay lại header. Its accept/reject (Save, Cancel,
        Đóng, Esc, ←) closes the page and calls on_finished(result). A page with the same key already open is
        brought back instead of a second copy."""
        for open_page in self._pages:
            if open_page.property("page_key") == key:
                page.deleteLater()
                self.bring_up()
                return
        page.setWindowFlags(Qt.Widget)  # a QDialog drawn inside the window, not a window of its own
        container = QWidget()
        container.setObjectName("page")
        container.setProperty("page_key", key)
        box = QVBoxLayout(container)
        box.setContentsMargins(SPACE["l"], SPACE["m"], SPACE["l"], SPACE["m"])
        box.setSpacing(SPACE["s"])
        header = QHBoxLayout()
        back = QPushButton("Quay lại")
        back.setIcon(outline_icon("arrow_back"))
        back.setObjectName("back")
        back.clicked.connect(page.reject)
        heading = ElidedLabel(title)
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
        self._pages.append(container)
        self.stack.addWidget(container)
        self._show_top()
        self.bring_up()

    def pages(self) -> list[QWidget]:
        """The dialogs shown as pages, bottom to top (for tests and the tray)."""
        return [c.page for c in self._pages]

    def _page_finished(self, container: QWidget, result: int, on_finished: Callable[[int], None]) -> None:
        if container in self._pages:
            self._pages.remove(container)
            self.stack.removeWidget(container)
            container.deleteLater()
        self._show_top()
        on_finished(result)

    def show_update(self, text: str | None) -> None:
        """Update button lives in Settings now; kept for caller compatibility."""
        return

    # ---- building blocks ---------------------------------------------------------------------------------
    def _card(self, parent_layout: QVBoxLayout, title: str, hint: str = "") -> QVBoxLayout:
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(0, SPACE["m"], 0, 0)
        box.setSpacing(SPACE["s"])
        heading = QLabel(title)
        heading.setObjectName("section")
        box.addWidget(heading)
        if hint:
            note = _wrapped("muted")
            note.setText(hint)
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
    def _pair(first: QWidget, second: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(first, 1)
        row.addWidget(second, 1)
        return row

    def _ocr_selected(self, mode: str, combo: QComboBox, index: int) -> None:
        if index >= 0:
            self.ocr_changed.emit(mode, str(combo.itemData(index)))
