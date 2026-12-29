"""The settings page: its groups at the left (theme.SETTINGS_GROUPS), the settings of one at the right.

It shows only what render() was given and asks through its signals; TrayApp applies a choice at once and renders the
answer. Only what is typed (keys, a server, the notes about the game) waits for its own "Lưu", and none of it is lost
without a question.
"""
import threading
from collections.abc import Callable
from dataclasses import replace

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from app.build_info import BUILD_VERSION
from app.config import Overlay as OverlayCfg
from app.gui.capture_preview import CapturePreview
from app.gui.icons import outline_icon, tinted_icon
from app.gui.leave_guard import LeaveGuard
from app.gui.model_guide import ONLINE_GUIDE
from app.gui.settings_dialog import (KEY_PROVIDERS, LONG_TEXT_MODES, OPACITIES, OVERLAY_STYLES, SCALES, SettingsValues,
                                     nearest)
from app.gui.theme import COLORS, SETTINGS_GROUPS, SPACE
from app.gui.translation_layout import font_at
from app.gui.widgets import (NAV_ICON_SIZE, NavRail, OpenedSelect, PageArea, Stepper, TranslatorPicker, field,
                             plain_tooltip, wrapped_label)
from app.pipeline import Segment
from app.translate.providers import NAMES
from app.translate.remote import DEFAULT_MODELS, SUGGESTED_MODELS

GROUPS_WIDTH = 160
CONTENT_WIDTH = 560  # a form is easier to read when it does not run across a wide window
NOTES_HEIGHT = 96
SCENE = (800, 380)
SCENE_LINES = (  # source, translation, left, top
    ("The last boat leaves at dawn.", "Chuyến đò cuối rời bến lúc rạng đông.", 60, 270),
    # longer than its source by far: shows what "Bản dịch dài" does
    ("Bring a lantern.", "Nhớ mang theo cây đèn, và đừng kể với Mira.", 60, 314),
)
SCENE_LINE = 34  # height of a line of text in the scene

SAVED = "Đã lưu."
NOT_SAVED = "Không lưu được. Nội dung vẫn còn ở đây, hãy thử lại."
ONLY_HISTORY = "Xóa Lịch sử không xóa dữ liệu dịch (translations.jsonl), bộ nhớ đệm và ngữ cảnh của mô hình qua mạng."
CLEARED = "Đã xóa lịch sử của {}."
STILL_ON_DISK = ("Lịch sử cũ của {} không còn hiện trong app, nhưng chưa xóa được file trên máy. "
                 "App cũng tự thử lại khi thoát.")


def sample_scene() -> tuple[Image.Image, list[Segment]]:
    """An invented game scene and its translations, for trying the display settings."""
    width, height = SCENE
    image = QImage(width, height, QImage.Format_RGB888)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    sky = QLinearGradient(0, 0, 0, height)
    for at, color in ((0, "#22304A"), (0.55, "#6F7F9C"), (0.75, "#C9A27C")):
        sky.setColorAt(at, QColor(color))
    painter.fillRect(0, 0, width, height, sky)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#F3E3B8"))
    painter.drawEllipse(QPointF(620, 96), 30, 30)
    for color, points in (("#3E4C66", [(0, 210), (150, 110), (300, 200), (470, 90), (640, 190), (800, 120)]),
                          ("#28344A", [(0, 240), (220, 180), (420, 235), (610, 175), (800, 230)])):
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygonF([QPointF(*p) for p in [*points, (width, height), (0, height)]]))
    painter.setBrush(QColor("#EAD9B5"))  # the game's own box of dialogue
    painter.drawRoundedRect(QRectF(32, 250, width - 64, 112), 12, 12)
    painter.setPen(QColor("#4A3216"))
    painter.setFont(font_at(26))
    segments = []
    for source, translation, left, top in SCENE_LINES:
        text_width = painter.fontMetrics().horizontalAdvance(source)
        painter.drawText(QRectF(left, top, text_width + 2, SCENE_LINE), Qt.AlignVCenter | Qt.TextSingleLine, source)
        segments.append(Segment("text", source, translation, (left, top, left + text_width, top + SCENE_LINE),
                                line_height=SCENE_LINE))
    painter.end()
    return Image.frombytes("RGB", SCENE, bytes(image.constBits()), "raw", "RGB", image.bytesPerLine()), segments


class _Sample(CapturePreview):
    """The scene as the overlay in the game would draw it. It is no source: there is nothing to choose."""

    def __init__(self, cfg: OverlayCfg):
        super().__init__(cfg)
        image, segments = sample_scene()
        self.set_frame(image)
        self.set_segments(segments)
        self.setAccessibleName("Xem thử cách hiện bản dịch")

    def _show_notes(self) -> None:
        super()._show_notes()
        self.region_button.hide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.setFixedHeight(round(self.width() * SCENE[1] / SCENE[0]))


class _Select(OpenedSelect):
    """`chosen`: the user took another value than the one shown."""

    chosen = Signal(object)

    def __init__(self, options: list[tuple[object, str]] = ()):
        super().__init__()
        self._value = None
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)  # long names never widen the page
        self.setMinimumContentsLength(10)
        for value, label in options:
            self.addItem(label, value)
        self.activated.connect(self._activated)

    def show_value(self, value) -> None:
        self._value = value
        self.setCurrentIndex(self.findData(value))

    def _activated(self, row: int) -> None:
        if self.itemData(row) != self._value:
            self.chosen.emit(self.itemData(row))


class _SaveRow(QWidget):
    """Under what is typed: "Lưu", "Bỏ thay đổi", and what came of it."""

    def __init__(self, save: Callable[[], object], discard: Callable[[], None]):
        super().__init__()
        self.save_button, self.discard_button = QPushButton("Lưu"), QPushButton("Bỏ thay đổi")
        self.note = wrapped_label("muted")
        self.save_button.setProperty("role", "primary")
        self.save_button.setIcon(outline_icon("check", on_primary=True))
        self.save_button.clicked.connect(lambda: save())
        self.discard_button.setIcon(outline_icon("close"))
        self.discard_button.clicked.connect(lambda: discard())
        buttons = QHBoxLayout()
        buttons.setSpacing(SPACE["s"])
        for button in (self.save_button, self.discard_button):
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            buttons.addWidget(button, 1)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(SPACE["s"])
        box.addLayout(buttons)
        box.addWidget(self.note)
        self.tell("")

    def set_unsaved(self, unsaved: bool) -> None:
        for button in (self.save_button, self.discard_button):
            button.setEnabled(unsaved)
        if unsaved:
            self.tell("")

    def tell(self, text: str) -> None:
        self.note.setText(text)
        self.note.setVisible(bool(text))


class _Unread(QWidget):
    """In place of the game's own settings while they cannot be read: defaults would look like them."""

    FIRST = "Chưa đọc được thiết lập của game này, nên chưa đổi được ở đây."
    AGAIN = "Vẫn chưa đọc được thiết lập của game này. Hãy thử lại sau."

    def __init__(self, again: Callable[[], None]):
        super().__init__()
        self.text = wrapped_label("warning")
        self.text.setText(self.FIRST)
        self.button = QPushButton("Đọc lại")
        self.button.setIcon(outline_icon("refresh"))
        self.button.clicked.connect(lambda: again())
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(SPACE["s"])
        box.addWidget(self.text)
        box.addWidget(self.button, 0, Qt.AlignLeft)


class SettingsPage(QWidget):
    # ---- in effect at once
    scale_changed = Signal(float)
    opacity_changed = Signal(float)
    style_changed = Signal(str)
    long_text_changed = Signal(str)
    floating_button_changed = Signal(bool)
    ocr_changed = Signal(str, str)        # mode ("one_shot" | "live"), engine
    ocr_scale_changed = Signal(float)
    translator_chosen = Signal(str, str)  # provider, model: the user asked for this translator, set up or not
    save_history_changed = Signal(bool)
    save_pairs_changed = Signal(bool)
    # ---- after "Lưu", or a question
    credentials_saved = Signal(object)    # SettingsValues as rendered, with what was typed in one group
    clear_history = Signal(object)        # game id, or None: of every game
    clear_again = Signal()                # what pending_clears() names: try the disk once more, delete nothing else
    # ----
    open_data_dir = Signal()
    update_clicked = Signal()
    quit_requested = Signal()
    read_again = Signal()                 # the settings of the game, which could not be read
    in_sight = Signal()                   # the page comes into view: it was not kept up to date before
    model_test_finished = Signal(str, object)

    def __init__(self, values: SettingsValues, game: str, on_read_key: Callable[[str], str] | None = None,
                 history_games: Callable[[], list[tuple[str, str]]] = list, pending_clears: Callable[[], str] = str,
                 parent=None):
        """`game`: the name of the game whose own settings are shown; `on_read_key(provider)`: its saved key;
        `history_games()`: (id, name) of every game with sentences; `pending_clears()`: the names of those whose deleted
        sentences are still on the disk."""
        super().__init__(parent)
        self._values, self._game = values, game
        self._read_key, self._history_games = on_read_key or (lambda provider: ""), history_games
        self._pending_clears, self._clearing = pending_clears, ""  # the latter: whose history is being deleted
        self._left_on_disk = ""  # whose deletion the page last said is not done
        self._refused = False
        self._group = ""
        self._testing = False
        self._test_results: dict[str, str] = {}
        self._cfg = OverlayCfg()  # of the sample
        self._game_lines: list[QLabel] = []
        self.unread: dict[str, _Unread] = {}       # group -> what stands in for the game's settings there
        self._of_the_game: list[QWidget] = []
        self._guard = LeaveGuard(self, "Chưa lưu", self._unsaved_text, self.unsaved, self._save_typed, self._drop_typed)
        self._reveal_timer = QTimer(self, singleShot=True)
        self._reveal_timer.timeout.connect(self._reveal)
        self.model_test_finished.connect(self._on_model_test_finished)

        self.groups = NavRail(SETTINGS_GROUPS, bottom=())
        self.groups.setObjectName("groups")
        self.groups.setAccessibleName("Nhóm cài đặt")
        self.groups.setFixedWidth(GROUPS_WIDTH)
        self.groups.selected.connect(self.show_group)
        self.quit_button = QPushButton("Thoát")
        self.quit_button.setProperty("nav", True)
        self.quit_button.setIcon(tinted_icon("power", COLORS["text_secondary"], COLORS["text_secondary"]))
        self.quit_button.setIconSize(QSize(NAV_ICON_SIZE, NAV_ICON_SIZE))
        self.quit_button.clicked.connect(lambda: self.quit_requested.emit())
        self.groups.layout().addWidget(self.quit_button)
        self.stack = QStackedWidget()
        self._pages: dict[str, QWidget] = {}
        build = {"translator": self._build_translator, "display": self._build_display, "ocr": self._build_ocr,
                 "keys": self._build_keys, "hotkeys": self._build_hotkeys, "data": self._build_data,
                 "update": self._build_update}
        for group, label in SETTINGS_GROUPS:
            page, box = self._group_page(label)
            build[group](box)
            box.addStretch(1)
            self._pages[group] = page
            self.stack.addWidget(page)
        columns = QHBoxLayout(self)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        columns.addWidget(self.groups)
        columns.addWidget(self.stack, 1)
        self._show_provider(values.key_provider)
        self._put_notes()
        self.render(values, game)
        self._open_group(SETTINGS_GROUPS[0][0])

    # ---- the groups --------------------------------------------------------------------------------------------------
    def _group_page(self, title: str) -> tuple[PageArea, QVBoxLayout]:
        content, form = QWidget(), QWidget()
        content.setObjectName("content")
        form.setMaximumWidth(CONTENT_WIDTH)
        across = QHBoxLayout(content)
        across.setContentsMargins(SPACE["xl"], SPACE["l"], SPACE["xl"], SPACE["l"])
        across.addWidget(form, 100)
        across.addStretch(1)
        box = QVBoxLayout(form)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(SPACE["m"])
        heading = QLabel(title)
        heading.setObjectName("title")
        box.addWidget(heading)
        return PageArea(content), box

    def _game_part(self, group: str, box: QVBoxLayout, *widgets: QWidget) -> None:
        """Settings each game has of its own: says of which one they are."""
        line = wrapped_label("muted")
        self._game_lines.append(line)
        self.unread[group] = _Unread(self._read_again)
        self._of_the_game += widgets
        for widget in (line, self.unread[group], *widgets):
            box.addWidget(widget)

    def _read_again(self) -> None:
        self.read_again.emit()  # the owner renders what it could read
        if not self._values.game_read:
            for notice in self.unread.values():
                notice.text.setText(notice.AGAIN)

    @staticmethod
    def _heading(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("section")
        return label

    @staticmethod
    def _note(text: str) -> QLabel:
        label = wrapped_label("muted")
        label.setText(text)
        return label

    def _build_translator(self, box: QVBoxLayout) -> None:
        self.translator_picker = TranslatorPicker()
        for asked in (self.translator_picker.chosen, self.translator_picker.setup_requested):
            asked.connect(self.translator_chosen)  # the app opens the place where a translator is set up itself
        self.notes = QPlainTextEdit()
        self.notes.setTabChangesFocus(True)
        self.notes.setFixedHeight(NOTES_HEIGHT)
        self.notes.setPlaceholderText("Bối cảnh, nhân vật và cách xưng hô.\n"
                                      "Ví dụ: Mira: nữ, gọi Tobin là \"bác\". Tobin gọi Mira là \"cháu\".")
        self.notes.textChanged.connect(self._typed)
        self.save_notes_row = _SaveRow(self.save_notes, self._put_notes)
        about = self._note("Gửi kèm mỗi lần dịch bằng Gemini, OpenAI, Claude hoặc Custom server.")
        self._game_part("translator", box, self.translator_picker, self._heading("Ghi chú cho bộ dịch trực tuyến"),
                        field("Ghi chú game cho LLM", self.notes, about), self.save_notes_row)

    def _build_display(self, box: QVBoxLayout) -> None:
        self.preview = _Sample(self._cfg)
        self.scale = Stepper(SCALES, self.scale_changed.emit)
        self.long_text = _Select(LONG_TEXT_MODES)
        self.long_text.chosen.connect(self.long_text_changed.emit)
        self.opacity = Stepper(OPACITIES, self.opacity_changed.emit)
        self.style_combo = _Select(OVERLAY_STYLES)
        self.style_combo.chosen.connect(self.style_changed.emit)
        self.floating_button = self._switch("Hiển thị nút nổi khi ẩn cửa sổ", self.floating_button_changed)
        sample = QVBoxLayout()
        sample.setSpacing(SPACE["xs"])
        sample.addWidget(self.preview)
        sample.addWidget(self._note("Xem thử với thiết lập hiện tại."))
        box.addLayout(sample)
        for row in (field("Cỡ chữ bản dịch", self.scale, self._note("So với cỡ chữ gốc trong game.")),
                    field("Bản dịch dài", self.long_text,
                          self._note("Giữ cỡ chữ đã chọn khi còn chỗ, hoặc ưu tiên thu nhỏ để vừa vùng chữ gốc.")),
                    field("Độ tối nền", self.opacity, self._note("Chỉ dùng cho kiểu Dễ đọc.")), self.floating_button,
                    self._heading("Riêng từng game")):
            box.addWidget(row)
        self._game_part("display", box, field("Kiểu bản dịch", self.style_combo))

    def _build_ocr(self, box: QVBoxLayout) -> None:
        from app.ocr import engines
        from app.ocr.windows_ocr import OCR_SCALES

        self._ocr_scales = OCR_SCALES
        self.ocr: dict[str, _Select] = {}
        notes = []
        for engine in engines.WINDOWS:
            missing = "" if engines.available(engine.name) else (" Chưa có trong bản này "
                                                                 "(pip install -r windows\\requirements-rapidocr.txt).")
            notes.append(f"• {engine.label}: {engine.note}{missing}")
        for mode in ("one_shot", "live"):
            combo = self.ocr[mode] = _Select()
            for engine in engines.WINDOWS:
                ok = engines.available(engine.name)
                combo.addItem(engine.label + ("" if ok else " — chưa cài"), engine.name)
                # one that is missing cannot be picked (it would silently fall back to Windows OCR)
                combo.model().item(combo.count() - 1).setEnabled(ok)
            combo.chosen.connect(lambda engine, mode=mode: self.ocr_changed.emit(mode, engine))
        self.ocr_note = self._note("\n".join(notes))
        self.ocr_scale = _Select(OCR_SCALES)
        self.ocr_scale.chosen.connect(self.ocr_scale_changed.emit)
        self._game_part("ocr", box, field("Bộ OCR, Dịch một lần", self.ocr["one_shot"]),
                        field("Bộ OCR, Live", self.ocr["live"]))
        box.addWidget(self.ocr_note)
        box.addWidget(self._heading("Cho mọi game"))
        box.addWidget(field("Độ nhận diện chữ", self.ocr_scale, self._note(
            "Bỏ sót chữ nhỏ? Tăng “Độ nhận diện chữ”. Tự động chỉ đọc lại chữ nhỏ trên Windows OCR; "
            "PP-OCR dùng ×1 ở mức Tự động.")))

    def _build_keys(self, box: QVBoxLayout) -> None:
        self.provider = _Select([(provider, NAMES[provider]) for provider in KEY_PROVIDERS])
        self.provider.chosen.connect(self._choose_provider)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.delete_key = QPushButton("Xóa khóa đã lưu")
        self.delete_key.setIcon(outline_icon("delete"))
        self.delete_key.clicked.connect(self._ask_to_delete_key)
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://….ngrok-free.app")
        # an editable list: the provider's usual models as suggestions, any other name can be typed
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.model.setMinimumContentsLength(10)
        self.limit = QSpinBox()
        self.limit.setRange(1000, 10_000_000)
        self.limit.setSingleStep(10_000)
        self.limit.setSuffix(" ký tự")
        self.limit.setButtonSymbols(QSpinBox.NoButtons)
        self.usage, self.privacy = wrapped_label("muted"), wrapped_label("warning")
        self.save_keys_row = _SaveRow(self.save_keys, self._refill_keys)
        for changed in (self.key.textChanged, self.url.textChanged, self.model.editTextChanged, self.limit.valueChanged):
            changed.connect(self._typed)
        self._url_row = field("URL Custom server", self.url)
        self._llm_rows = (field("Tên model", self.model), field("Giới hạn mỗi ngày", self.limit, self.usage))
        for widget in (self._note("Bộ dịch trực tuyến cần khóa của bạn. Lưu khóa xong, chọn “Trực tuyến” ở nhóm Bộ dịch."),
                       field("Nhà cung cấp", self.provider), field("Khóa API / token", self.key), self.delete_key,
                       self._url_row, *self._llm_rows, self.save_keys_row, self.privacy,
                       self._heading("So sánh model trực tuyến"),
                       self._note("Định hướng của nhà cung cấp. Độ trễ thực tế phụ thuộc mạng và API.")):
            box.addWidget(widget)
        self.review, self.test_output = wrapped_label(), wrapped_label()
        self.test_button = QPushButton("Đo tốc độ bằng 3 câu mẫu")
        self.test_button.setIcon(outline_icon("speed"))
        self.test_button.clicked.connect(self._test_models)
        for widget in (self.review, self.test_button, self.test_output):
            box.addWidget(widget)

    def _build_hotkeys(self, box: QVBoxLayout) -> None:
        box.addWidget(self._note("Dùng được cả khi game đang ở phía trước. Chỉ để xem, chưa đổi được."))
        rows = QGridLayout()
        rows.setHorizontalSpacing(SPACE["xl"])
        rows.setVerticalSpacing(SPACE["m"])
        for row, (name, combo) in enumerate(self._values.hotkeys.items()):
            keys = QLabel(combo)
            keys.setObjectName("value")
            rows.addWidget(QLabel(name), row, 0)
            rows.addWidget(keys, row, 1)
        rows.setColumnStretch(1, 1)
        box.addLayout(rows)

    def _build_data(self, box: QVBoxLayout) -> None:
        self.save_history = self._switch("Lưu lịch sử", self.save_history_changed)
        self.save_pairs = self._switch("Ghi dữ liệu dịch", self.save_pairs_changed)
        self.session_note = wrapped_label("warning")
        self.history_game = OpenedSelect()
        self.history_game.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.history_game.setMinimumContentsLength(10)
        self.clear_game = QPushButton("Xóa lịch sử của game này")
        self.clear_all = QPushButton("Xóa lịch sử của mọi game")
        for button in (self.clear_game, self.clear_all):
            button.setIcon(outline_icon("delete"))
        self.clear_game.clicked.connect(lambda: self._ask_to_clear(self.history_game.currentData()))
        self.clear_all.clicked.connect(lambda: self._ask_to_clear(None))
        self.clear_note, self.clear_again_button = wrapped_label("muted"), QPushButton("Thử xóa lại")
        self.clear_again_button.setIcon(outline_icon("refresh"))
        self.clear_again_button.clicked.connect(self._clear_again)
        self.folder_button = QPushButton("Mở thư mục dữ liệu")
        self.folder_button.setIcon(outline_icon("folder"))
        self.folder_button.clicked.connect(lambda: self.open_data_dir.emit())
        for widget in (self.save_history, self._note("Câu đã dịch nằm trên máy này và không gửi đi đâu. Khi tắt, câu mới chỉ "
                                                     "giữ đến lúc thoát app; lịch sử cũ còn đến khi bạn xóa."),
                       self.save_pairs, self._note("Ghi câu gốc và bản dịch vào translations.jsonl trong thư mục dữ liệu."),
                       self.session_note, self._heading("Xóa lịch sử"), field("Game", self.history_game), self.clear_game, self.clear_all,
                       self.clear_note, self.clear_again_button, self._note(ONLY_HISTORY), self._heading("Thư mục dữ liệu"), self.folder_button):
            box.addWidget(widget)

    def _build_update(self, box: QVBoxLayout) -> None:
        self.version_label = QLabel(f"Phiên bản {BUILD_VERSION}")
        self.update_button = QPushButton()
        self.update_button.clicked.connect(lambda: self.update_clicked.emit())
        box.addWidget(self.version_label)
        box.addWidget(self.update_button)
        self.set_update(None)

    @staticmethod
    def _switch(text: str, changed) -> QCheckBox:
        box = QCheckBox(text)
        box.clicked.connect(changed)  # the user's clicks only
        return box

    def current_group(self) -> str:
        return self._group

    def show_group(self, group: str) -> None:
        """Open a group; what is typed in the one it leaves is asked about first."""
        if group != self._group:
            self._guard.leave(lambda: self._open_group(group))

    def _open_group(self, group: str) -> None:
        self._group = group
        self.groups.set_current(group)
        self.stack.setCurrentWidget(self._pages[group])
        if group == "keys":
            self._show_provider(self._values.key_provider)
        elif group == "data":
            self._show_history()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.in_sight.emit()
        self._show_history()

    # ---- showing the values --------------------------------------------------------------------------------------------
    def render(self, values: SettingsValues, game: str) -> None:
        """Show these values, those of `game` among them. What is being typed stays."""
        typed_notes, typed, before = self.notes_unsaved(), self._typed_fields(), self._saved_fields()
        self._values = values
        if values.game_read or game != self._game:
            for notice in self.unread.values():
                notice.text.setText(notice.FIRST)
        self._game = game
        for line in self._game_lines:
            line.setText(f"Riêng của game: {game}")
            line.setToolTip(plain_tooltip(game))
        for notice in self.unread.values():
            notice.setVisible(not values.game_read)
        for widget in self._of_the_game:
            widget.setVisible(values.game_read)
        self.scale.set_value(values.text_scale)
        self.opacity.set_value(values.opacity)
        self.long_text.show_value(values.long_text_mode)
        self.style_combo.show_value(values.style or "match")
        self.floating_button.setChecked(values.floating_button)
        self._cfg.text_scale, self._cfg.opacity = values.text_scale, values.opacity
        self._cfg.long_text = values.long_text_mode
        self.preview.set_style(values.style or "match")  # and draws it again
        for mode, engine in (("one_shot", values.ocr), ("live", values.live_ocr)):
            combo = self.ocr[mode]
            row = combo.findData(engine)
            combo.show_value(engine if row >= 0 and combo.model().item(row).isEnabled() else "windows")
        self.ocr_scale.show_value(self._ocr_scales[nearest(self._ocr_scales, values.ocr_scale)][0])
        self.save_history.setChecked(values.save_history)
        self.save_pairs.setChecked(values.save_pairs)
        names = [box.text() for box, name in ((self.save_history, "save_history"), (self.save_pairs, "save_pairs"))
                 if name in values.off_until_restart]
        self.session_note.setText(f"Không lưu được lựa chọn tắt {' và '.join(f'“{name}”' for name in names)}: chỉ tắt đến khi "
                                  "thoát app, mở lại app thì lại bật. Để thử lưu lại, hãy bật rồi tắt lần nữa.")
        self.session_note.setVisible(bool(names))
        self.usage.setText(f"Đã dùng hôm nay: {values.used_today} ký tự")
        for show, now, old, new in zip((self.model.setCurrentText, self.url.setText, self.limit.setValue), typed, before,
                                       self._saved_fields()):
            if now == old != new:
                show(new)
        self._show_key_state()
        if not typed_notes and self.notes.toPlainText().strip() != values.llm_notes.strip():
            self._put_notes()
        self._typed()

    def set_update(self, text: str | None, enabled: bool = True) -> None:
        """`text` mirrors `UpdateState` (None: manual check)."""
        self.update_button.setText(text or "Kiểm tra cập nhật")
        self.update_button.setIcon(outline_icon("refresh" if text and "Đang tải" in text else "update"))
        self.update_button.setEnabled(enabled)

    # ---- what is typed ---------------------------------------------------------------------------------------------------
    def notes_unsaved(self) -> bool:
        return self.notes.toPlainText().strip() != self._values.llm_notes.strip()

    def keys_unsaved(self) -> bool:
        return bool(self.key.text().strip()) or self._typed_fields() != self._saved_fields()

    def unsaved(self) -> bool:
        return self.notes_unsaved() or self.keys_unsaved()

    def leave_for(self, go: Callable[[], None]) -> None:
        """Something ends the page, such as quitting: ask first about what was typed."""
        self._guard.leave_for(go)

    def leave_game(self, go: Callable[[], None]) -> None:
        """Another game is to be shown: ask first about notes typed for this one."""
        if self.notes_unsaved():
            self._guard.leave(go)
        else:
            go()

    def _unsaved_text(self) -> str:
        return ("Ghi chú game có thay đổi chưa lưu." if self.notes_unsaved() else
                f"Phần {self.provider.currentText()} ở Khóa API có thay đổi chưa lưu.")

    def _save_typed(self) -> bool:
        notes = not self.notes_unsaved() or self.save_notes()
        return (not self.keys_unsaved() or self.save_keys()) and notes

    def _drop_typed(self) -> None:
        self._put_notes()
        self._refill_keys()

    def _typed(self) -> None:
        self.save_notes_row.set_unsaved(self.notes_unsaved())
        self.save_keys_row.set_unsaved(self.keys_unsaved())

    def not_saved(self) -> None:
        """Answers `credentials_saved`, while it is emitted: that could not be saved."""
        self._refused = True

    def _ask_to_save(self, values: SettingsValues) -> bool:
        self._refused = False
        self.credentials_saved.emit(values)  # the owner renders what is saved now
        return not self._refused

    def _put_notes(self) -> None:
        self.notes.setPlainText(self._values.llm_notes)

    def save_notes(self) -> bool:
        saved = self._ask_to_save(replace(self._values, llm_notes=self.notes.toPlainText().strip()))
        self.save_notes_row.tell(SAVED if saved else NOT_SAVED)
        return saved

    # ---- keys and servers ------------------------------------------------------------------------------------------------
    def show_provider(self, provider: str) -> None:
        """Open the keys at this online translator, ready to be typed."""
        def go() -> None:
            self._open_group("keys")
            self._show_provider(provider)
            self._reveal_timer.start(0)  # once the page is laid out: it may have come into view just now

        if self._group == "keys" and provider == self._provider:
            self._reveal_timer.start(0)
        else:
            self._guard.leave(go)

    def _reveal(self) -> None:
        box = self.url if self._provider == "kaggle" and not self.url.text().strip() else self.key
        box.setFocus(Qt.OtherFocusReason)
        self._pages["keys"].ensureWidgetVisible(box, 0, 120)

    def _choose_provider(self, provider: str) -> None:
        self.provider.show_value(self._provider)  # until it is sure that nothing typed is lost
        self._guard.leave(lambda: self._show_provider(provider))

    def _show_provider(self, provider: str) -> None:
        self._provider = provider
        self.provider.show_value(provider)
        self.model.clear()
        self.model.addItems(SUGGESTED_MODELS.get(provider, []))
        self._url_row.setVisible(provider == "kaggle")
        for row in self._llm_rows:
            row.setVisible(provider != "google")
        self.privacy.setText(f"Chữ trong game sẽ được gửi tới {NAMES[provider]} để dịch (tính phí theo tài khoản của bạn). "
                             "Lỗi hoặc hết hạn mức thì tự dùng model trên máy.")
        self._refill_keys()
        self._show_review()

    def _saved_fields(self) -> tuple[str, str, int]:
        """(model, URL, limit) as the boxes show them while nothing is typed."""
        v = self._values
        return (v.llm_models.get(self._provider) or DEFAULT_MODELS.get(self._provider, ""), v.kaggle_url,
                max(self.limit.minimum(), min(self.limit.maximum(), v.daily_limit)))

    def _typed_fields(self) -> tuple[str, str, int]:
        return (self.model.currentText().strip() or DEFAULT_MODELS.get(self._provider, ""), self.url.text().strip(),
                self.limit.value())

    def _refill_keys(self) -> None:
        model, url, limit = self._saved_fields()
        self.key.clear()
        self.model.setCurrentText(model)
        self.url.setText(url)
        self.limit.setValue(limit)
        self.save_keys_row.tell("")
        self._show_key_state()
        self._typed()

    def _show_key_state(self) -> None:
        saved = self._provider in self._values.saved_keys
        self.key.setPlaceholderText("Đã lưu, nhập để thay" if saved else "Dán khóa vào đây")
        self.delete_key.setEnabled(saved)

    def save_keys(self) -> bool:
        v, provider, key = self._values, self._provider, self.key.text().strip()
        (model, url, limit), saved_fields = self._typed_fields(), self._saved_fields()
        models = dict(v.llm_models)
        if model != saved_fields[0]:
            models[provider] = model
            if model == DEFAULT_MODELS.get(provider):  # the default is no choice
                del models[provider]
        saved = self._ask_to_save(replace(v, keys={provider: key} if key else {}, llm_models=models, kaggle_url=url,
                                          daily_limit=v.daily_limit if limit == saved_fields[2] else limit))
        if saved:
            self._refill_keys()
        self.save_keys_row.tell(SAVED if saved else NOT_SAVED)
        return saved

    def _ask_to_delete_key(self) -> None:
        provider = self._provider

        def delete() -> None:
            deleted = self._ask_to_save(replace(self._values, delete_keys=(provider,)))
            self.save_keys_row.tell("Đã xóa khóa." if deleted else "Không xóa được khóa. Hãy thử lại.")

        name = NAMES[provider]
        self._confirm("Xóa khóa đã lưu", f"Xóa khóa {name} đã lưu? Game đang chọn {name} sẽ dịch bằng model trên máy.",
                      "Xóa khóa", delete)

    def _confirm(self, title: str, text: str, yes: str, go: Callable[[], None]) -> None:
        box = QMessageBox(QMessageBox.NoIcon, title, text, parent=self)
        box.setTextFormat(Qt.PlainText)
        delete = box.addButton(yes, QMessageBox.DestructiveRole)
        keep = box.addButton("Không xóa", QMessageBox.RejectRole)
        delete.setIcon(outline_icon("delete"))
        keep.setIcon(outline_icon("arrow_back"))
        box.setEscapeButton(keep)
        box.setDefaultButton(keep)

        def answered() -> None:
            clicked = box.clickedButton()
            box.deleteLater()
            if clicked is delete:
                go()

        box.finished.connect(answered)
        box.open()  # never exec(): translations go on behind it

    # ---- comparing online models ---------------------------------------------------------------------------------------
    def _review_models(self) -> tuple[str, ...]:
        return ("google-nmt",) if self._provider == "google" else tuple(SUGGESTED_MODELS[self._provider]) or ("server",)

    def _show_review(self) -> None:
        self.review.setText("\n\n".join(f"{model} · {ONLINE_GUIDE[model][0]}\n{ONLINE_GUIDE[model][1]}"
                                        for model in self._review_models()))
        result = self._test_results.get(self._provider, "")
        self.test_output.setText(result)
        self.test_output.setVisible(bool(result))
        self.test_button.setEnabled(not self._testing)

    def _test_models(self) -> None:
        from app.translate.benchmark import benchmark_models

        provider, models = self._provider, self._review_models()
        model = self.model.currentText().strip()
        if provider != "google" and model:
            models = (model,) if provider == "kaggle" else tuple(dict.fromkeys((*models, model)))
        key = self.key.text().strip() or self._read_key(provider)
        if not key:
            self._test_results[provider] = "Nhập khóa API để chạy thử."
            self._show_review()
            return
        url = self.url.text().strip() if provider == "kaggle" else ""
        self._testing = True
        self._test_results[provider] = f"Đang gửi ba câu mẫu đến {len(models)} model…"
        self._show_review()

        def work() -> None:
            rows = benchmark_models(provider, models, key, url)
            try:
                self.model_test_finished.emit(provider, rows)
            except RuntimeError:
                pass  # the app was closed during the requests

        threading.Thread(target=work, name="translation-sample-test", daemon=True).start()

    def _on_model_test_finished(self, provider: str, rows) -> None:
        from app.translate.benchmark import SAMPLES

        references = "\n".join(f"{i}. {source} → {target}" for i, (source, target) in enumerate(SAMPLES, 1))
        reports = []
        for model, elapsed, outputs, error in rows:
            reports.append(f"{model} · {error}" if error else
                           f"{model} · {elapsed} ms\n" + "\n".join(f"{i}. {text}" for i, text in enumerate(outputs, 1)))
        self._test_results[provider] = "Bản tham chiếu\n" + references + "\n\n" + "\n\n".join(reports)
        self._testing = False
        self._show_review()

    # ---- history -----------------------------------------------------------------------------------------------------------
    def _show_history(self, done: str = "") -> None:
        """The games with sentences, and what of a deletion is still to be done; `done`: what came of the last one."""
        if self._group != "data":  # listing them reads the disk
            return
        combo, chosen = self.history_game, self.history_game.currentData()
        combo.clear()
        for game, name in self._history_games():
            combo.addItem(name, game)
        combo.setCurrentIndex(max(0, combo.findData(chosen)) if combo.count() else -1)
        combo.setPlaceholderText("Chưa có lịch sử")
        combo.setEnabled(combo.count() > 0)
        pending = "" if self._clearing else self._pending_clears()
        self._left_on_disk = pending or self._left_on_disk
        self.clear_game.setEnabled(combo.count() > 0 and not self._clearing)
        self.clear_all.setEnabled(not self._clearing)
        self.clear_again_button.setVisible(bool(pending))
        note = "Đang xóa…" if self._clearing else STILL_ON_DISK.format(pending) if pending else done
        self.clear_note.setText(note)
        self.clear_note.setVisible(bool(note))

    def _ask_to_clear(self, game: str | None) -> None:
        of = "mọi game" if game is None else self.history_game.currentText()

        def clear() -> None:
            self._clearing = of
            self.clear_history.emit(game)
            self._show_history()

        self._confirm("Xóa lịch sử", f"Xóa lịch sử của {of}? Không lấy lại được.", "Xóa", clear)

    def _clear_again(self) -> None:
        if self._pending_clears():
            self._clearing = self._left_on_disk
            self.clear_again.emit()
            self._show_history()
        else:  # it reached the disk by itself since the page said it did not
            self._show_history(CLEARED.format(self._left_on_disk))

    def history_cleared(self) -> None:
        """Answers `clear_history` and `clear_again`: it was tried, pending_clears() tells what is left."""
        cleared, self._clearing = self._clearing, ""
        self._show_history(CLEARED.format(cleared))
