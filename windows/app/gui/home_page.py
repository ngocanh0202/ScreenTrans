"""The home page: the game, the two main actions, the sentences translated last, and the quick settings.

It only shows the MainWindowState it is given and asks through its signals; TrayApp decides.
"""
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from math import ceil

from PIL import Image
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QBoxLayout, QComboBox, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from app.config import Overlay as OverlayCfg
from app.gui.capture_preview import CapturePreview
from app.gui.icons import outline_icon, tinted_icon
from app.gui.overlay import FONT
from app.gui.settings_dialog import OVERLAY_STYLES, SCALES
from app.gui.source_grid import SourceGrid
from app.gui.theme import COLORS, SPACE
from app.gui.widgets import (NAV_WIDTH, ElidedLabel, EmptyState, Segmented, SentenceList, Stepper, TranslatorBadge,
                             TranslatorPicker, plain_tooltip, wrapped_label)
from app.gui.widgets import field as form_row
from app.history import Entry
from app.screen_session import CaptureSource, NormalizedRegion
from app.translate.providers import TranslatorStatus

RECENT = 5             # sentences under "Vừa dịch"
SIDE_WIDTH = 280
SIDE_FROM = 1040       # the window's width from which the quick settings stand beside the page
PREVIEW_SHAPE = 9 / 16   # height / width until there is a picture
PREVIEW_LOWEST = 120
RECENT_IN_SIGHT = 120    # what the picture leaves below the main actions: the title and the newest sentences
STEP_SIZE = 26
STEP_HEIGHTS = (50, 84)  # like a row of the sentences that take their place
NO_SOURCES = {  # kind -> (what is missing, what to do)
    "window": ("Chưa thấy cửa sổ nào.", "Mở game rồi bấm Làm mới."),
    "monitor": ("Chưa thấy màn hình nào.", "Bấm Làm mới để tìm lại."),
}
STEPS = ("Chọn cửa sổ game.", "Chọn vùng có lời thoại, hoặc dịch toàn bộ.",
         "Bấm Dịch một lần, hoặc bật Live để tự dịch.")


@dataclass(frozen=True)
class MainWindowState:
    status: str
    live_running: bool
    live_scope: str        # "region" | "screen"
    text_scale: float
    region_hotkey: str
    fullscreen_hotkey: str
    live_hotkey: str
    capture_label: str = ""  # the source's name
    capture_kind: str = ""   # "window" | "monitor"
    source_state: str = ""   # "": none chosen; "live": its pictures arrive; "waiting": none right now; "lost": closed
    source_reason: str = ""  # why it cannot be read now; "" while it can
    regions: tuple[NormalizedRegion, ...] = ()  # what is read of it; () = all of it
    tone: str = ""  # how `status` looks: "" | "live" | "problem" (an error, or a source that cannot be read)
    needs_region: bool = False  # a region is to be translated, and none is chosen yet
    style: str = "match"
    loading: tuple[int, int] | None = None  # (done, total) MB; (0, 0) busy, progress unknown; None: idle
    can_retry: bool = False  # loading failed: `status` says why
    translators: tuple = ()                # translate.catalog.with_models rows: offline then online, with status
    translator: tuple[str, str] = ("local", "")  # (provider, model) the game chose, the model spelled out
    translator_kind: str = "offline"
    translator_targets: dict = field(default_factory=dict)  # kind -> the translator its button leads to
    translator_status: TranslatorStatus = TranslatorStatus("offline", "")  # what really translates
    one_shot_ocr: str = "windows"
    live_ocr: str = "windows"
    in_use_ocr: dict = field(default_factory=dict)  # mode -> OCR really used (" — <reason>" on a fallback)
    recent: tuple[Entry, ...] = ()  # the newest sentences of the game; without a source: of the game played last
    recent_game: str = ""           # that game's name


class _Step(QFrame):
    """One line of the first instructions: its number, or a check mark once it is done."""

    def __init__(self, number: int, text: str):
        super().__init__()
        self.setObjectName("card")
        self.setProperty("row", True)
        self.setMinimumHeight(STEP_HEIGHTS[0])
        self.setMaximumHeight(STEP_HEIGHTS[1])
        self.done = False
        self._number = str(number)
        self.mark, self.text = QLabel(self._number), wrapped_label()
        self.mark.setObjectName("step")
        self.mark.setFixedSize(STEP_SIZE, STEP_SIZE)
        self.mark.setAlignment(Qt.AlignCenter)
        self.text.setText(text)
        row = QHBoxLayout(self)
        row.setContentsMargins(SPACE["s"], 0, SPACE["s"], 0)
        row.setSpacing(SPACE["m"])
        row.addWidget(self.mark)
        row.addWidget(self.text, 1)

    def set_done(self, done: bool) -> None:
        if done == self.done:
            return
        self.done = done
        if done:
            green = COLORS["success_text"]
            self.mark.setPixmap(tinted_icon("check", green, green).pixmap(16, 16))
        else:
            self.mark.setText(self._number)
        self.mark.setAccessibleName("Đã xong" if done else "")


class _Guide(QWidget):
    def __init__(self):
        super().__init__()
        self.steps = [_Step(number, text) for number, text in enumerate(STEPS, 1)]
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        for step in self.steps:
            box.addWidget(step)
        self.setMaximumHeight(STEP_HEIGHTS[1] * len(self.steps))

    def show_done(self, *done: bool) -> None:
        for step, value in zip(self.steps, done):
            step.set_done(value)


class HomePage(QScrollArea):
    select_source = Signal()              # among all of them, in a dialog
    use_source = Signal(object)           # CaptureSource: one of the tiles was chosen
    refresh_sources = Signal()            # list the sources of kind_choice (again)
    translate_selected = Signal()
    toggle_live = Signal()
    select_live_region = Signal()
    retry = Signal()                      # load the translator / OCR again
    open_entry = Signal(object)           # history.Entry: a recent sentence was chosen
    translator_chosen = Signal(str, str)  # provider, model: the user asked for this translator
    live_scope_changed = Signal(str)      # "region" | "screen"
    ocr_changed = Signal(str, str)        # mode ("one_shot" | "live"), engine
    style_changed = Signal(str)
    scale_changed = Signal(float)
    in_sight = Signal(bool)               # this page is shown in a visible window, or no longer

    main: QWidget | None = None  # QScrollArea filters events from its first line on, before the parts are there

    def __init__(self, ocr_options: list[tuple[str, str, bool]], overlay: OverlayCfg | None = None, parent=None):
        super().__init__(parent)
        self.setFont(QFont(FONT, 10))
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)  # only what can be used is a Tab stop
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # everything shrinks to the window width
        # Always there: the height of the picture follows the width of the page, so a bar that comes and goes with the
        # height of the page would send both round in circles
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(lambda low, high: bar.setEnabled(high > low))  # disabled: not drawn
        bar.setEnabled(False)
        self._fitting = False
        self._beside: bool | None = None
        self.preview = CapturePreview(overlay or OverlayCfg())
        self.preview.choose_region.connect(self.select_live_region)
        self.preview.choose_source.connect(self.select_source)
        self.translator_picker = TranslatorPicker()
        for asked in (self.translator_picker.chosen, self.translator_picker.setup_requested):
            asked.connect(self.translator_chosen)  # the app opens the place where a translator is set up itself
        self.translator_box = self._section("Bộ dịch", self.translator_picker)
        self.main, self.side = self._build_main(), self._build_side(ocr_options)
        content = QWidget()
        content.setObjectName("content")
        self._columns = QBoxLayout(QBoxLayout.LeftToRight, content)
        self._columns.setContentsMargins(0, 0, 0, 0)
        self._columns.setSpacing(0)
        self._columns.addWidget(self.main, 1)
        self._columns.addWidget(self.side)
        self.setWidget(content)
        self._arrange(True)
        self.main.installEventFilter(self)
        for part in content.findChildren(QWidget):  # under a stylesheet a widget that is styled again (_restyle) or
            part.setFont(self.font())               # moves (_arrange) loses a font it only inherited

    def _build_main(self) -> QWidget:
        """Header, picture of the source, main actions, recent sentences."""
        page = QWidget()
        box = self._main_box = QVBoxLayout(page)
        box.setContentsMargins(SPACE["xl"], SPACE["l"], SPACE["xl"], SPACE["l"])
        box.setSpacing(SPACE["l"])

        # ---- header: the game, what translates it, what the app is doing
        self.game_label = ElidedLabel()
        self.game_label.setObjectName("title")
        self.translator_badge = TranslatorBadge()
        self.status_label = wrapped_label("status")
        self.retry_button = QPushButton("Thử lại")
        self.retry_button.setIcon(outline_icon("refresh"))
        self.retry_button.clicked.connect(self.retry.emit)
        self.loading_bar = QProgressBar()  # model download, model load, OCR start
        self.loading_bar.setAccessibleName("Tiến độ tải")
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setFixedHeight(6)
        name, status, header = QHBoxLayout(), QHBoxLayout(), QVBoxLayout()
        name.setSpacing(SPACE["m"])
        name.addWidget(self.game_label, 1)
        name.addWidget(self.translator_badge)
        status.addWidget(self.status_label, 1)
        status.addWidget(self.retry_button)
        header.setSpacing(SPACE["s"])
        header.addLayout(name)
        header.addLayout(status)
        header.addWidget(self.loading_bar)
        header.addWidget(self.translator_badge.note)
        box.addLayout(header)

        # ---- no source yet: choosing one is what the page is for
        self.start = QWidget()
        self.kind_choice = Segmented([("window", "Cửa sổ"), ("monitor", "Màn hình")])
        self.kind_choice.set_value("window")
        self.kind_choice.changed.connect(self._kind_changed)
        self.looking = QLabel("Đang tìm…")
        self.looking.setObjectName("muted")
        self.grid = SourceGrid()
        self.grid.chosen.connect(self.use_source)
        self.empty = EmptyState("", "", "Làm mới")
        self.start_button, self.refresh_button = QPushButton("Xem tất cả nguồn"), QPushButton("Làm mới")
        self.start_button.setIcon(outline_icon("capture"))
        self.start_button.clicked.connect(self.select_source.emit)
        self.refresh_button.setIcon(outline_icon("refresh"))
        for button in (self.refresh_button, self.empty.button):
            button.clicked.connect(self.refresh_sources.emit)
        self.empty.button.setIcon(outline_icon("refresh", on_primary=True))
        more = QHBoxLayout()
        more.setSpacing(SPACE["m"])
        more.addWidget(self.start_button)
        more.addWidget(self.refresh_button)
        more.addStretch(1)
        start = QVBoxLayout(self.start)
        start.setContentsMargins(0, 0, 0, 0)
        start.setSpacing(SPACE["m"])
        start.addWidget(form_row("Loại nguồn", self.kind_choice))
        for part in (self.looking, self.grid, self.empty):
            start.addWidget(part)
        start.addLayout(more)
        self.show_tiles(None)
        box.addWidget(self.start)

        box.addWidget(self.preview)
        self.actions = QWidget()
        self.translate_button = self._action("Dịch một lần", "translate", self.translate_selected.emit, primary=True)
        self.live_button = self._action("Bật Live", "live", self.toggle_live.emit)
        self.live_button.setProperty("role", "live")
        actions = QHBoxLayout(self.actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(SPACE["m"])
        actions.addWidget(self.translate_button, 1)
        actions.addWidget(self.live_button, 1)
        box.addWidget(self.actions)

        # ---- "Vừa dịch"
        self.recent_title = ElidedLabel()
        self.recent_title.setObjectName("section")
        self.recent_note = ElidedLabel("Chưa có câu nào của game này.")
        self.recent_note.setObjectName("muted")
        self.recent_list = SentenceList(columns=True)
        self.recent_list.view.setAccessibleName("Câu vừa dịch")
        self.recent_list.activated.connect(self.open_entry)
        self.guide = _Guide()
        recent = self._recent_box = QVBoxLayout()
        recent.setSpacing(SPACE["s"])
        recent.addWidget(self.recent_title)
        recent.addWidget(self.recent_note)
        recent.addWidget(self.guide, 1)
        recent.addWidget(self.recent_list, 1)
        box.addLayout(recent, 1000)
        box.addStretch(1)  # takes the height the rows have no use for
        return page

    def _build_side(self, ocr_options: list[tuple[str, str, bool]]) -> QFrame:
        side = QFrame()
        side.setObjectName("side")
        box = self._side_box = QVBoxLayout(side)
        box.setSpacing(SPACE["m"])
        heading = QLabel("Thiết lập nhanh")
        heading.setObjectName("section")
        box.addWidget(heading)

        self.source_button = QPushButton("Đổi nguồn…")
        self.source_button.setIcon(outline_icon("capture"))
        self.source_button.clicked.connect(self.select_source.emit)
        self.scope_choice = Segmented([("region", "Vùng"), ("screen", "Toàn bộ")])
        self.scope_choice.changed.connect(self.live_scope_changed)
        self.place = QWidget()
        place = QVBoxLayout(self.place)
        place.setContentsMargins(0, 0, 0, 0)
        place.setSpacing(SPACE["m"])
        place.addWidget(self.source_button)
        place.addWidget(form_row("Phạm vi dịch", self.scope_choice))
        box.addWidget(self.place)

        # ---- one row per mode: what the user chose, and right under it what really reads the screen
        self.in_use_labels: dict[str, QLabel] = {}
        self.one_shot_ocr_combo, self.live_ocr_combo = QComboBox(), QComboBox()
        self.live_ocr_warning = wrapped_label("warning")
        self.live_ocr_warning.setText("Chậm khoảng 5 giây mỗi lượt đọc trên CPU, Live sẽ trễ so với lời thoại.")
        for mode, combo, caption in (("one_shot", self.one_shot_ocr_combo, "Dịch một lần"),
                                     ("live", self.live_ocr_combo, "Live")):
            combo.setAccessibleName(f"Bộ OCR cho {caption}")
            for engine, label, ok in ocr_options:
                combo.addItem(label, engine)
                combo.model().item(combo.count() - 1).setEnabled(ok)
            combo.currentIndexChanged.connect(lambda index, mode=mode, combo=combo: self._ocr_selected(mode, combo, index))
            in_use = self.in_use_labels[mode] = wrapped_label("muted")
            notes = (self.live_ocr_warning,) if mode == "live" else ()
            box.addWidget(form_row(f"Nhận diện chữ, {caption}", combo, *notes, in_use))
        self.style_combo = QComboBox()
        for value, label in OVERLAY_STYLES:
            self.style_combo.addItem(label, value)
        self.style_combo.activated.connect(lambda index: self.style_changed.emit(self.style_combo.itemData(index)))
        self.scale_stepper = Stepper(SCALES, self.scale_changed.emit)
        box.addWidget(form_row("Kiểu bản dịch", self.style_combo))
        box.addWidget(form_row("Cỡ chữ", self.scale_stepper))
        box.addStretch(1)
        for combo in (self.one_shot_ocr_combo, self.live_ocr_combo, self.style_combo):
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)  # long names never widen
            combo.setMinimumContentsLength(12)
        return side

    @staticmethod
    def _section(title: str, content: QWidget) -> QWidget:
        section = QWidget()
        heading = QLabel(title)
        heading.setObjectName("section")
        box = QVBoxLayout(section)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(SPACE["s"])
        box.addWidget(heading)
        box.addWidget(content)
        return section

    @staticmethod
    def _action(text: str, icon: str, slot, primary: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setIcon(outline_icon(icon, on_primary=primary))
        button.setProperty("action", True)
        if primary:
            button.setProperty("role", "primary")
        button.setMinimumHeight(52)
        button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)  # shares the row, never widens the page
        button.clicked.connect(slot)
        return button

    # ---- the two shapes of the page ----------------------------------------------------------------------------
    def resizeEvent(self, event) -> None:
        self._arrange(self.width() + NAV_WIDTH >= SIDE_FROM)
        super().resizeEvent(event)
        self._fit_preview()  # a page higher than the window keeps its size when only the height changes

    def _arrange(self, beside: bool) -> None:
        """The quick settings beside the page, or under it. Under it the translator goes up to the main actions:
        where the game's text goes must be in sight without scrolling."""
        if beside == self._beside:
            return
        self._beside = beside
        self._columns.setDirection(QBoxLayout.LeftToRight if beside else QBoxLayout.TopToBottom)
        self.side.setMinimumWidth(SIDE_WIDTH if beside else 0)
        self.side.setMaximumWidth(SIDE_WIDTH if beside else self.maximumWidth())
        focused = QApplication.focusWidget()
        edge = SPACE["l"] if beside else SPACE["xl"]
        self._side_box.setContentsMargins(edge, SPACE["l"], edge, SPACE["l"])
        if beside:
            self._side_box.insertWidget(self._side_box.indexOf(self.place) + 1, self.translator_box)
        else:
            self._main_box.insertWidget(self._main_box.indexOf(self.actions) + 1, self.translator_box)
        if focused is not None and self.translator_box.isAncestorOf(focused):  # a widget that moves loses the focus
            self.translator_box.show()  # the layout shows it only later, and what is hidden cannot have the focus
            focused.setFocus(Qt.OtherFocusReason)
        self.side.setProperty("beside", beside)
        _restyle(self.side)

        # a frame that hands its focus to one of its parts (Segmented, SentenceList) is named itself: Qt moves its parts
        picker = [self.translator_picker.kinds, self.translator_picker.combo]
        place = [self.source_button, self.scope_choice]
        order = [self.retry_button, self.kind_choice, *self.grid.tiles, self.empty.button, self.start_button,
                 self.refresh_button, self.preview.region_button, self.preview.source_button,
                 self.translate_button, self.live_button,
                 *([] if beside else picker), self.recent_list, *place, *(picker if beside else []),
                 self.one_shot_ocr_combo, self.live_ocr_combo, self.style_combo, self.scale_stepper.down,
                 self.scale_stepper.up]
        for before, after in zip(order, order[1:]):
            QWidget.setTabOrder(before, after)

    # ---- the sources to choose from ------------------------------------------------------------------------------
    def show_tiles(self, tiles: Sequence[tuple[CaptureSource, Image.Image | None]] | None,
                   known: Collection[str] = ()) -> None:
        """What SelectedCapture.list_tiles found (None: it is looking); `known`: the apps that have a profile."""
        self.looking.setVisible(tiles is None)
        self.empty.setVisible(tiles == [])
        self.refresh_button.setVisible(tiles != [])  # there the empty state has it
        self.grid.setVisible(bool(tiles))
        if tiles:
            self.grid.show_sources(tiles, known)
        elif tiles is not None:
            title, text = NO_SOURCES[self.kind_choice.value()]
            self.empty.title.setText(title)
            self.empty.text.setText(text)

    def _kind_changed(self) -> None:
        self.show_tiles(None)
        self.refresh_sources.emit()

    # ---- the picture of the source -------------------------------------------------------------------------------
    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.in_sight.emit(True)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.in_sight.emit(False)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.main and event.type() in (QEvent.LayoutRequest, QEvent.Resize):
            self._fit_preview()
        return super().eventFilter(watched, event)

    def _fit_preview(self) -> None:
        """As high as the picture is at this width, but never so high that what follows it leaves the window."""
        if self._fitting or self.preview.isHidden():
            return
        box, edges = self._main_box, self._main_box.contentsMargins()
        width = self.main.width() - edges.left() - edges.right()
        used = edges.top() + (RECENT_IN_SIGHT if self._beside else 0)
        for item in (box.itemAt(index) for index in range(box.count())):
            if item.layout() is self._recent_box or item.widget() is self.preview or item.isEmpty():
                continue
            used += box.spacing() + (item.heightForWidth(width) if item.hasHeightForWidth() else item.sizeHint().height())
        picture = self.preview.picture()
        shape = picture.height / picture.width if picture is not None else PREVIEW_SHAPE
        room = self.viewport().height() - used - box.spacing()
        height = max(PREVIEW_LOWEST, min(ceil(width * shape), room))
        if not self.preview.minimumHeight() == self.preview.maximumHeight() == height:
            self._fitting = True
            try:
                self.preview.setFixedHeight(height)
            finally:
                self._fitting = False

    # ---- showing the state ---------------------------------------------------------------------------------------
    def render(self, state: MainWindowState) -> None:
        """Replace every visible value from the controller's snapshot, without echoing change signals."""
        watched = (self, self.one_shot_ocr_combo, self.live_ocr_combo)
        previous = [widget.blockSignals(True) for widget in watched]
        try:
            self._show_header(state)
            self._show_actions(state)
            self._show_source(state)
            self._show_settings(state)
            self.guide.show_done(bool(state.source_state), bool(state.source_state) and not state.needs_region, False)
            self.show_recent(state.recent, state.recent_game, bool(state.source_state))
        finally:
            for widget, blocked in zip(watched, previous):
                widget.blockSignals(blocked)

    def show_recent(self, entries: Sequence[Entry], game: str, has_source: bool) -> None:
        """The newest sentences; without a source they are those of the game played last."""
        title = "Vừa dịch" if has_source else f"Lần chơi trước, {game}" if entries else "Bắt đầu"
        self.recent_title.setText(title)
        self.recent_list.set_entries(entries)
        self.recent_list.setVisible(bool(entries))
        self.guide.setVisible(not entries)
        self.recent_note.setVisible(has_source and not entries)

    def _show_header(self, state: MainWindowState) -> None:
        self.game_label.setText(state.capture_label if state.source_state else "Chọn cửa sổ game để bắt đầu")
        self.translator_badge.show_status(state.translator_status)
        self.status_label.setText(state.status)
        self.status_label.setToolTip(plain_tooltip(state.status))
        idle = state.loading is None
        if state.tone != self.status_label.property("tone"):
            self.status_label.setProperty("tone", state.tone)
            _restyle(self.status_label)
        self.retry_button.setVisible(state.can_retry and idle)
        if not idle:
            done, total = state.loading
            self.loading_bar.setRange(0, max(total, 0))  # 0..0: Qt's busy indicator
            self.loading_bar.setValue(min(max(done, 0), total) if total > 0 else 0)
        self.loading_bar.setVisible(not idle)

    def _show_source(self, state: MainWindowState) -> None:
        self.preview.set_state(state.source_state, state.source_reason, state.needs_region)
        self.preview.set_regions(state.regions)
        self.preview.setVisible(bool(state.source_state))

    def _show_actions(self, state: MainWindowState) -> None:
        self.start.setVisible(not state.source_state)
        self.actions.setVisible(bool(state.source_state))
        hotkey = state.fullscreen_hotkey if state.live_scope == "screen" else state.region_hotkey
        self.translate_button.setText(f"Dịch một lần\n{hotkey}")
        self.live_button.setText(f"{'Dừng Live' if state.live_running else 'Bật Live'}\n{state.live_hotkey}")
        green = COLORS["success_text"]  # like the label beside it
        self.live_button.setIcon(tinted_icon("stop", green, green) if state.live_running else outline_icon("live"))
        if state.live_running != self.live_button.property("running"):
            self.live_button.setProperty("running", state.live_running)
            _restyle(self.live_button)

    def _show_settings(self, state: MainWindowState) -> None:
        self.translator_picker.render(state.translators, state.translator, state.translator_kind,
                                      state.translator_targets, state.translator_status)
        self.source_button.setVisible(bool(state.source_state))
        whole = {"window": "Toàn cửa sổ", "monitor": "Toàn màn hình"}.get(state.capture_kind, "Toàn bộ")
        self.scope_choice.buttons["screen"].setText(whole)
        self.scope_choice.set_value("screen" if state.live_scope == "screen" else "region")
        for mode, combo, engine in (("one_shot", self.one_shot_ocr_combo, state.one_shot_ocr),
                                    ("live", self.live_ocr_combo, state.live_ocr)):
            combo.setCurrentIndex(max(0, combo.findData(engine)))
            used, label = state.in_use_ocr.get(mode, ""), self.in_use_labels[mode]
            label.setText(f"Đang dùng: {used}" if used else "")
            label.setToolTip(plain_tooltip(used))
            label.setVisible(bool(used))
        self.live_ocr_warning.setVisible(state.live_ocr == "rapid")
        self.style_combo.setCurrentIndex(max(0, self.style_combo.findData(state.style)))
        self.scale_stepper.set_value(state.text_scale)

    def _ocr_selected(self, mode: str, combo: QComboBox, index: int) -> None:
        if index >= 0:
            self.ocr_changed.emit(mode, str(combo.itemData(index)))


def _restyle(widget: QWidget) -> None:
    """A property its style depends on has changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
