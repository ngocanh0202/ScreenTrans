"""Reusable widgets of the main window and its pages, and the one stylesheet they share (values: theme.py)."""
from collections.abc import Callable, Collection, Iterable
from html import escape
from string import Template

from PySide6.QtCore import QAbstractListModel, QEvent, QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QTextLayout, QTextOption
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QLabel, QListView, QPushButton, QScrollArea, QSizePolicy,
                               QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from app.cache import normalize
from app.gui.icons import ASSETS, outline_icon, tinted_icon
from app.gui.model_choices import add_status_item, set_status_item
from app.gui.settings_dialog import nearest
from app.gui.theme import COLORS, FONT, FONT_POINTS, RADIUS, SPACE, TYPE
from app.history import Entry
from app.translate.catalog import CatalogItem
from app.translate.providers import NAMES, TranslatorStatus

NAV_ICONS = {"home": "home", "history": "history", "terms": "terms", "subtitles": "notes", "models": "model",
             "settings": "settings"}
NAV_WIDTH = 172
NAV_ICON_SIZE = 20
EMPTY_TEXT_WIDTH = 440  # a line of help stays short enough to read
KIND_ICON_SIZE = 18
BADGE_TEXT_WIDTH = 220
ROW_LINES = (2, 4)  # lines of text in a row of SentenceList(columns=True): at least, and with room to spare


def plain_tooltip(text: str) -> str:
    """Qt guesses whether a tooltip is rich text: escaped, the text of a game or a window title is never markup.
    (Rich text also wraps, so a long name does not make a tooltip as wide as the screen.)"""
    return "<qt>" + escape(text).replace("\n", "<br>") + "</qt>" if text else ""


class _Choice(QPushButton):
    """One entry of a menu or a segmented choice: its owner decides when it is checked, not the click."""

    def __init__(self, text: str, move: Callable[[QPushButton, int], None], keys: dict[int, int]):
        super().__init__(text)
        self._move, self._keys = move, keys
        self.setCheckable(True)

    def nextCheckState(self) -> None:
        pass

    def keyPressEvent(self, event) -> None:
        if event.key() in self._keys and event.modifiers() in (Qt.NoModifier, Qt.KeypadModifier):
            self._move(self, self._keys[event.key()])
        else:
            super().keyPressEvent(event)


_FIRST, _LAST = -1000, 1000


def _neighbour(buttons: Iterable[QPushButton], button: QPushButton, step: int) -> QPushButton:
    row = list(buttons)
    return row[max(0, min(len(row) - 1, row.index(button) + step))]


class NavRail(QFrame):
    """The side menu. `selected` tells which entry was chosen; the highlight moves only with set_current(), because
    the page in front may ask something first. Tab and the arrow keys move the focus, Enter / Space choose."""

    selected = Signal(str)

    def __init__(self, items: Iterable[tuple[str, str]], bottom: Collection[str] = ("settings",), parent=None):
        super().__init__(parent)
        self.setObjectName("nav")
        self.setAccessibleName("Menu")
        self.setFixedWidth(NAV_WIDTH)
        self.buttons: dict[str, QPushButton] = {}
        box = QVBoxLayout(self)
        box.setContentsMargins(SPACE["s"], SPACE["m"], SPACE["s"], SPACE["m"])
        box.setSpacing(SPACE["xs"])
        keys = {Qt.Key_Up: -1, Qt.Key_Down: 1, Qt.Key_Home: _FIRST, Qt.Key_End: _LAST}
        stretched = False
        for page, label in items:
            button = _Choice(label, self._move, keys)
            button.setProperty("nav", True)
            if page in NAV_ICONS:
                button.setIcon(tinted_icon(NAV_ICONS[page], COLORS["text_secondary"], checked=COLORS["primary"]))
                button.setIconSize(QSize(NAV_ICON_SIZE, NAV_ICON_SIZE))
            button.clicked.connect(lambda checked=False, page=page: self.selected.emit(page))
            if page in bottom and not stretched:
                box.addStretch(1)
                stretched = True
            box.addWidget(button)
            self.buttons[page] = button
        if not stretched:
            box.addStretch(1)

    def set_current(self, page: str) -> None:
        for name, button in self.buttons.items():
            button.setChecked(name == page)

    def _move(self, button: QPushButton, step: int) -> None:
        _neighbour(self.buttons.values(), button, step).setFocus(Qt.TabFocusReason)


class Segmented(QFrame):
    """A choice between a few short options side by side. One Tab stop; Left / Right choose the neighbour.
    `changed` is emitted for the user's changes only."""

    changed = Signal(str)

    def __init__(self, options: Iterable[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("segmented")
        self.setFocusPolicy(Qt.StrongFocus)  # before it gets a focus proxy: without it setTabOrder cannot move it
        self.buttons: dict[str, QPushButton] = {}
        self._value = ""
        row = QHBoxLayout(self)
        row.setContentsMargins(SPACE["xs"], SPACE["xs"], SPACE["xs"], SPACE["xs"])
        row.setSpacing(SPACE["xs"])
        keys = {Qt.Key_Left: -1, Qt.Key_Up: -1, Qt.Key_Right: 1, Qt.Key_Down: 1, Qt.Key_Home: _FIRST, Qt.Key_End: _LAST}
        for value, label in options:
            button = _Choice(label, self._move, keys)
            button.setProperty("choice", True)
            button.clicked.connect(lambda checked=False, value=value: self._choose(value))
            row.addWidget(button, 1)
            self.buttons[value] = button
        self.set_value("")

    def value(self) -> str:
        return self._value

    def set_value(self, value: str) -> None:
        self._value = value if value in self.buttons else ""
        stop = self._value or next(iter(self.buttons), "")  # nothing chosen yet: the first one can be reached
        for name, button in self.buttons.items():
            button.setChecked(name == self._value)
            button.setFocusPolicy(Qt.StrongFocus if name == stop else Qt.ClickFocus)
        if stop:
            self.setFocusProxy(self.buttons[stop])

    def _choose(self, value: str) -> None:
        if value != self._value:
            self.set_value(value)
            self.changed.emit(value)

    def _move(self, button: QPushButton, step: int) -> None:
        target = _neighbour(self.buttons.values(), button, step)
        target.setFocus(Qt.TabFocusReason)
        target.click()


class Stepper(QFrame):
    """[giảm] value [tăng] over a fixed list of (value, label); emits the neighbouring value, never past the ends."""

    def __init__(self, options: list[tuple[float, str]], emit: Callable[[float], None], parent=None):
        super().__init__(parent)
        self.setObjectName("stepper")
        self._options = options
        self._emit = emit
        self._index = 0
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACE["s"])
        self.down = QPushButton()
        self.down.setIcon(outline_icon("remove"))
        self.up = QPushButton()
        self.up.setIcon(outline_icon("add"))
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
        self.setAccessibleName("")

    def setAccessibleName(self, name: str) -> None:
        """The buttons only show an icon: each says what it changes."""
        super().setAccessibleName(name)
        self.down.setAccessibleName(f"Giảm: {name}" if name else "Giảm")
        self.up.setAccessibleName(f"Tăng: {name}" if name else "Tăng")

    def set_value(self, value: float) -> None:
        self._index = nearest(self._options, value)
        self.label.setText(self._options[self._index][1])
        self.down.setEnabled(self._index > 0)
        self.up.setEnabled(self._index < len(self._options) - 1)

    def _step(self, direction: int) -> None:
        new = max(0, min(len(self._options) - 1, self._index + direction))
        if new != self._index:
            self._emit(self._options[new][0])


def field(label: str, control: QWidget, *notes: QWidget) -> QWidget:
    """A form row: the label, the control on a full row under it, then its notes (warning, "Đang dùng: …")."""
    row = QWidget()
    box = QVBoxLayout(row)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(SPACE["xs"])
    caption = QLabel(label)
    caption.setObjectName("field")
    caption.setBuddy(control)
    if not control.accessibleName():
        control.setAccessibleName(label)
    for widget in (caption, control, *notes):
        box.addWidget(widget)
    return row


class ElidedLabel(QLabel):
    """One line of plain text (or up to `lines`), cut with "…" at the label's width; the full text is in the tooltip and
    in text()."""

    def __init__(self, text: str = "", parent=None, lines: int = 1):
        super().__init__(parent)
        self._full, self._lines = "", lines
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setText(text)

    def text(self) -> str:
        return self._full

    def setText(self, text: str) -> None:
        self._full = text
        self.setAccessibleName(text)
        self._elide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._elide()

    def _elide(self) -> None:
        line = " ".join(self._full.split())
        width = self.contentsRect().width()
        if self._lines == 1:
            shown = self.fontMetrics().elidedText(line, Qt.ElideRight, width)
            whole = shown == line
        else:
            rows = _wrap(line, self.font(), width, self._lines)
            shown = "\n".join(rows)
            whole = "".join(rows).replace(" ", "") == line.replace(" ", "")
        super().setText(shown)
        self.setToolTip("" if whole else plain_tooltip(self._full))


def _icon(label: QLabel, name: str, colour: str) -> None:
    if label.property("shown") == [name, colour]:
        return  # rendered from its SVG only when it changes: the page is drawn again with every download tick
    label.setProperty("shown", [name, colour])
    label.setPixmap(tinted_icon(name, COLORS[colour], COLORS[colour]).pixmap(KIND_ICON_SIZE, KIND_ICON_SIZE))


def _sending_icon(status: TranslatorStatus) -> tuple[str, str]:
    """The same icon wherever the app says where the text goes. A lock only when none leaves this computer by the
    user's own choice; during a fallback the next sentence may still be sent."""
    if status.kind == "offline":
        return "lock", "success_text"
    if status.stopped:
        return "block", "text_secondary"
    return "upload", "warning" if status.fallback else "primary"


def wrapped_label(name: str = "") -> QLabel:
    """Plain text that wraps, and never widens its page when one word is wider than the page."""
    label = QLabel()
    label.setObjectName(name)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setMinimumWidth(1)
    return label


class OpenedSelect(QComboBox):
    """A select whose choice acts at once: while it is closed the keys open the list instead of choosing the next item."""

    def keyPressEvent(self, event) -> None:
        opens = event.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Home, Qt.Key_End)
        if opens or event.text().strip():  # a letter would jump to an item that starts with it
            self.showPopup()
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event) -> None:
        event.ignore()


class TranslatorPicker(QWidget):
    """The one translator of a game: "Ngoại tuyến" | "Trực tuyến", the translators of that kind, and a line that says
    where the text goes. It shows only what render() was given: a click asks (`chosen`, or `setup_requested` for a
    translator that cannot be used yet), and the owner renders the answer."""

    chosen = Signal(str, str)           # provider, model
    setup_requested = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[CatalogItem] = []
        self._current, self._kind = ("", ""), "offline"
        self._targets: dict[str, tuple[str, str]] = {}
        self.kinds = Segmented([("offline", "Ngoại tuyến"), ("online", "Trực tuyến")])
        self.kinds.setAccessibleName("Dịch ngoại tuyến hay trực tuyến")
        self.kinds.changed.connect(self._choose_kind)
        self.combo = OpenedSelect()
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)  # long names never widen
        self.combo.setMinimumContentsLength(12)
        self.combo.setAccessibleName("Bộ dịch")
        self.combo.activated.connect(lambda row: self._ask(self.combo.itemData(row)))
        self.line_icon, self.line = QLabel(), wrapped_label("muted")
        line = QHBoxLayout()
        line.setSpacing(SPACE["s"])
        line.addWidget(self.line_icon, 0, Qt.AlignTop)
        line.addWidget(self.line, 1)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(SPACE["s"])
        box.addWidget(self.kinds)
        box.addWidget(field("Model", self.combo))
        box.addLayout(line)

    def render(self, items: Iterable[CatalogItem], current: tuple[str, str], kind: str,
               targets: dict[str, tuple[str, str]] | None = None, status: TranslatorStatus | None = None) -> None:
        """`items`: catalog.with_models; `current`: the game's (provider, model), of `kind`; `targets`: the translator
        each kind leads to (its first one when left out); `status`: what really happens (left out: it works)."""
        self._items, self._current, self._kind = list(items), tuple(current), kind
        self._targets = dict(targets or {})
        rows = [item for item in self._items if item.group == kind]
        keys = [(item.provider, item.model) for item in rows]
        if keys != [self.combo.itemData(row) for row in range(self.combo.count())]:
            self.combo.hidePopup()
            self.combo.clear()
            for item, key in zip(rows, keys):
                add_status_item(self.combo, item.label, key, item.status)
        else:
            for row, item in enumerate(rows):
                set_status_item(self.combo, row, item.label, item.status)
        self.combo.setAccessibleName("Bộ dịch ngoại tuyến" if kind == "offline" else "Bộ dịch trực tuyến")
        self._show_current()
        self.combo.setToolTip(plain_tooltip(self.combo.currentText()))
        status = status or TranslatorStatus(kind, NAMES.get(self._current[0], self._current[0]))
        _icon(self.line_icon, *_sending_icon(status))
        self.line.setText(status.line)

    def _show_current(self) -> None:
        self.kinds.set_value(self._kind)
        keys = [self.combo.itemData(row) for row in range(self.combo.count())]
        self.combo.setCurrentIndex(keys.index(self._current) if self._current in keys else -1)

    def _choose_kind(self, kind: str) -> None:
        first = next(((item.provider, item.model) for item in self._items if item.group == kind), None)
        self._ask(self._targets.get(kind, first))

    def _ask(self, choice: tuple[str, str] | None) -> None:
        self._show_current()  # until the owner confirms it
        if choice is None or choice == self._current:
            return
        ready = any(item.ready for item in self._items if (item.provider, item.model) == choice)
        # the on-device model the app falls back to may still have to be downloaded: that happens by itself
        usable = ready or (choice == self._targets.get("offline"))
        (self.chosen if usable else self.setup_requested).emit(*choice)


class _BadgeText(ElidedLabel):
    """As wide as its text, up to a limit."""

    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        width = self.fontMetrics().horizontalAdvance(self.text()) + 2
        return QSize(min(width, BADGE_TEXT_WIDTH), super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


class TranslatorBadge(QFrame):
    """What translates right now, next to the game's name: "Ngoại tuyến", "Trực tuyến · Gemini", or "Tạm dùng ngoại
    tuyến". `note` (the model that stands in, and why) is a line of its own: the page places it under the name. Where
    the text goes is said by TranslatorPicker, on the same page."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("badge")
        self.icon, self.label, self.note = QLabel(), _BadgeText(), ElidedLabel(lines=2)
        self.note.setObjectName("muted")
        self.note.hide()
        row = QHBoxLayout(self)
        row.setContentsMargins(SPACE["s"], SPACE["xs"], SPACE["m"], SPACE["xs"])
        row.setSpacing(SPACE["s"])
        row.addWidget(self.icon)
        row.addWidget(self.label)

    def show_status(self, status: TranslatorStatus) -> None:
        _icon(self.icon, *_sending_icon(status))
        self.label.setText(status.label)
        self.note.setText(status.cause)
        self.note.setVisible(bool(status.cause))
        self.setAccessibleName(" ".join(filter(None, ("Bộ dịch:", status.label + ".", status.note))))


class _Sentences(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[Entry] = []

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        entry = self.rows[index.row()]
        if role == Qt.UserRole:
            return entry
        if role == Qt.DisplayRole:
            return entry.translation
        if role == Qt.AccessibleTextRole:
            return " ".join(filter(None, (entry.translation, entry.source, _tag(entry))))
        if role == Qt.ToolTipRole:
            return plain_tooltip(f"{entry.source}\n{entry.translation}")
        return None

    def replace(self, rows: list[Entry]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


def _tag(entry: Entry) -> str:
    return "Phụ đề" if entry.kind == "subtitle" else "Đã sửa" if entry.edited else ""


def _wrap(text: str, font: QFont, width: int, count: int) -> list[str]:
    """The first `count` lines of a text at this width; "…" ends the last one when there is more."""
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    raw = text.encode("utf-16-le", "surrogatepass")  # Qt counts UTF-16 units
    lines, end = [], 0
    layout.beginLayout()
    while len(lines) < count and (line := layout.createLine()).isValid():
        line.setLineWidth(max(width, 1))
        start, end = line.textStart(), line.textStart() + line.textLength()
        lines.append(raw[2 * start:2 * end].decode("utf-16-le", "replace").rstrip())
    layout.endLayout()
    if 2 * end < len(raw):
        rest = raw[2 * start:].decode("utf-16-le", "replace")
        lines[-1] = QFontMetrics(font).elidedText(rest, Qt.ElideRight, width)
    return lines


def same_sentence(a: Entry, b: Entry) -> bool:
    """One row of the history store, whatever its translation is now."""
    return (a.game, a.kind, normalize(a.source)) == (b.game, b.kind, normalize(b.source))


class _SentenceDelegate(QStyledItemDelegate):
    """Translation over source, or source | translation in two columns; a tag at the right; a line under each row.
    In columns the texts wrap, and the rows share the height of the list between them."""

    def __init__(self, columns: bool, parent=None):
        super().__init__(parent)
        self._columns = columns

    @staticmethod
    def _fonts(base: QFont) -> tuple[QFont, QFont]:
        body, caption = QFont(base), QFont(base)
        body.setPixelSize(TYPE["body"])
        caption.setPixelSize(TYPE["caption"])
        return body, caption

    def sizeHint(self, option, index) -> QSize:
        if self._columns:
            low, high = self.row_heights(option.font)
            return QSize(0, max(low, min(high, option.widget.viewport().height() // index.model().rowCount())))
        heights = [QFontMetrics(font).height() for font in self._fonts(option.font)]
        return QSize(0, sum(heights) + SPACE["xs"] // 2 + 2 * SPACE["s"])

    @classmethod
    def row_heights(cls, base: QFont) -> tuple[int, int]:
        """The smallest and the largest height of a row in columns."""
        line = QFontMetrics(cls._fonts(base)[0]).height()
        return tuple(count * line + 2 * SPACE["s"] for count in ROW_LINES)

    def paint(self, painter: QPainter, option, index) -> None:
        entry: Entry = index.data(Qt.UserRole)
        body, caption = self._fonts(option.font)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        box = option.rect
        ground = ("bg_surface_elevated" if option.state & QStyle.State_Selected else
                  "bg_surface" if option.state & QStyle.State_MouseOver else "")
        focused = option.state & QStyle.State_HasFocus
        if ground or focused:
            painter.setBrush(QColor(COLORS[ground]) if ground else Qt.NoBrush)
            painter.setPen(QPen(QColor(COLORS["text_secondary"])) if focused else Qt.NoPen)
            painter.drawRoundedRect(box.adjusted(1, 1, -1, -2), RADIUS["control"], RADIUS["control"])
        painter.fillRect(QRect(box.left(), box.bottom(), box.width(), 1), QColor(COLORS["border"]))
        area = box.adjusted(SPACE["s"], SPACE["s"], -SPACE["s"], -SPACE["s"])
        half = (area.width() - SPACE["l"]) // 2  # before the tag: the columns of all rows line up
        tag = _tag(entry)
        if tag:
            painter.setFont(caption)
            painter.setPen(QColor(COLORS["text_secondary"]))
            painter.drawText(area, Qt.AlignRight | (Qt.AlignVCenter if self._columns else Qt.AlignTop), tag)
            area.setRight(area.right() - painter.fontMetrics().horizontalAdvance(tag) - SPACE["m"])
        if self._columns:
            self._paint_columns(painter, entry, body, area, half)
        else:
            for text, font, colour, align in ((entry.translation, body, "text_primary", Qt.AlignTop),
                                              (entry.source, caption, "text_secondary", Qt.AlignBottom)):
                painter.setFont(font)
                painter.setPen(QColor(COLORS[colour]))
                line = painter.fontMetrics().elidedText(" ".join(text.split()), Qt.ElideRight, area.width())
                painter.drawText(area, Qt.AlignLeft | align | Qt.TextSingleLine, line)
        painter.restore()

    @staticmethod
    def _paint_columns(painter: QPainter, entry: Entry, font: QFont, area: QRect, half: int) -> None:
        height = QFontMetrics(font).height()
        right = area.left() + half + SPACE["l"]
        columns = [(left, width, colour, _wrap(" ".join(text.split()), font, width, area.height() // height))
                   for text, colour, left, width in (
                       (entry.source, "text_secondary", area.left(), half),
                       (entry.translation, "text_primary", right, area.right() + 1 - right))]
        painter.setFont(font)
        top = area.top() + (area.height() - height * max(len(lines) for *_, lines in columns)) // 2
        for left, width, colour, lines in columns:  # both begin on the same line
            painter.setPen(QColor(COLORS[colour]))
            for row, line in enumerate(lines):
                painter.drawText(QRect(left, top + row * height, width, height), Qt.AlignLeft | Qt.TextSingleLine, line)


class _SentenceView(QListView):
    chosen = Signal(object)

    def __init__(self, follow: bool = False, parent=None):
        super().__init__(parent)
        self._follow = follow
        self.clicked.connect(self._choose)

    def _choose(self, index) -> None:
        if index.isValid():
            self.chosen.emit(index.data(Qt.UserRole))

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            if not event.isAutoRepeat():
                self._choose(self.currentIndex())
        else:
            before = self.currentIndex().row()
            super().keyPressEvent(event)
            if self._follow and self.currentIndex().row() != before:
                self._choose(self.currentIndex())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.scheduleDelayedItemsLayout()  # rows in columns share the new height


class SentenceList(QWidget):
    """Translated sentences (history.Entry), in the given order. `activated` gives the entry the user clicked, or
    chose with Enter / Space. `columns`: source and translation side by side, for a short list that is part of a page:
    it is as high as its rows and never scrolls itself. `follow`: the arrow keys choose too, for a list with the chosen
    sentence beside it."""

    activated = Signal(object)

    def __init__(self, columns: bool = False, follow: bool = False, parent=None):
        super().__init__(parent)
        self.view = _SentenceView(follow)
        self.view.setObjectName("sentences")
        self.view.setAccessibleName("Danh sách câu đã dịch")
        self.view.setFrameShape(QFrame.NoFrame)
        self.view.setUniformItemSizes(not columns)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        if columns:
            self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.viewport().setAttribute(Qt.WA_Hover)
        self._columns = columns
        self._model = _Sentences(self)
        self.view.setModel(self._model)
        self.view.setItemDelegate(_SentenceDelegate(columns, self.view))
        self.view.chosen.connect(self.activated)
        self.setFocusProxy(self.view)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.view)

    def entries(self) -> list[Entry]:
        return list(self._model.rows)

    def set_entries(self, entries: list[Entry]) -> None:
        """Show other rows; the chosen sentence and the place the user scrolled to stay."""
        entries = list(entries)
        if entries == self._model.rows:
            return
        view, bar = self.view, self.view.verticalScrollBar()
        chosen = view.currentIndex().data(Qt.UserRole)
        anchor = None
        if bar.value() > 0:
            rows = {entry: row for row, entry in enumerate(entries)}
            first = view.indexAt(view.viewport().rect().topLeft()).row()
            for entry in self._model.rows[max(first, 0):]:  # a sentence met again has moved to the top: not that one
                if entry in rows:
                    old = self._model.index(self._model.rows.index(entry), 0)
                    anchor = rows[entry], view.visualRect(old).top()
                    break
        self._model.replace(entries)
        self._fit()
        if chosen is not None:
            self.select(chosen)
        if anchor is None:
            view.scrollToTop()
        else:
            view.scrollTo(self._model.index(anchor[0], 0), QAbstractItemView.PositionAtTop)
            bar.setValue(bar.value() - anchor[1])

    def select(self, entry: Entry) -> None:
        """Choose the row of this sentence, when it is listed."""
        row = next((r for r, e in enumerate(self._model.rows) if same_sentence(e, entry)), -1)
        if row >= 0:
            self.view.setCurrentIndex(self._model.index(row, 0))

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._fit()

    def _fit(self) -> None:
        if self._columns:
            low, high = _SentenceDelegate.row_heights(self.view.font())
            self.setMinimumHeight(low * len(self._model.rows))
            self.setMaximumHeight(high * len(self._model.rows))


class EmptyState(QWidget):
    """What a page shows while it has no data: what is missing, what to do next, and (with `action`) its button."""

    clicked = Signal()

    def __init__(self, title: str, text: str, action: str = "", parent=None):
        super().__init__(parent)
        self.title, self.text, self.button = QLabel(title), QLabel(text), QPushButton(action)
        self.title.setObjectName("section")
        self.text.setObjectName("muted")
        self.button.setProperty("role", "primary")
        self.button.clicked.connect(self.clicked)
        box = QVBoxLayout(self)
        box.setSpacing(SPACE["s"])
        box.addStretch(1)
        for label in (self.title, self.text):
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)
            label.setMaximumWidth(EMPTY_TEXT_WIDTH)
            row = QHBoxLayout()  # centred, and as wide as the page allows up to that width
            row.addStretch(1)
            row.addWidget(label, 100)
            row.addStretch(1)
            box.addLayout(row)
        box.addSpacing(SPACE["s"])
        box.addWidget(self.button, 0, Qt.AlignHCenter)
        box.addStretch(1)
        self.button.setVisible(bool(action))


class SaveRow(QWidget):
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


def page_form(title: str, width: int | None = None) -> tuple[QWidget, QVBoxLayout]:
    """The content of a page (for a PageArea) and the column its rows go in: the title, then rows, up to this wide."""
    content, form = QWidget(), QWidget()
    content.setObjectName("content")
    if width is not None:
        form.setMaximumWidth(width)
    across = QHBoxLayout(content)
    across.setContentsMargins(SPACE["xl"], SPACE["l"], SPACE["xl"], SPACE["l"])
    across.addWidget(form, 100)
    across.addStretch(1)
    box = QVBoxLayout(form)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(SPACE["m"])
    box.addWidget(heading(title, "title"))
    return content, box


def heading(text: str, kind: str = "section") -> QLabel:
    label = QLabel(text)
    label.setObjectName(kind)
    return label


def note(text: str = "", kind: str = "muted") -> QLabel:
    """A line of help or of what happened."""
    label = wrapped_label(kind)
    label.setText(text)
    return label


def name_game(line: QLabel, game: str) -> None:
    """Says on a page of whose settings, terms or subtitles it is."""
    line.setText(f"Riêng của game: {game}")
    line.setToolTip(plain_tooltip(game))


class PageArea(QScrollArea):
    """What a page of the window scrolls in. Its bar always has its place and is drawn only when there is something to
    scroll: heights that follow the width (a picture, wrapped text) and a bar that comes and goes with the height would
    send each other round in circles. Nothing is wider than the page."""

    def __init__(self, content: QWidget | None = None, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)  # only what can be used is a Tab stop
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(lambda low, high: bar.setEnabled(high > low))  # disabled: not drawn
        bar.setEnabled(False)
        if content is not None:
            self.setWidget(content)

    def focusNextPrevChild(self, forward: bool) -> bool:
        """Tab, or a control that had the focus and is disabled or hidden now (often by its own click): the page then
        stays where it is instead of going on to the next control, and to wherever that is."""
        held = self.focusWidget()
        if held is not None and held is not self and (not held.isEnabled() or held.isHidden()):
            self.setFocus(Qt.OtherFocusReason)
            return True
        return super().focusNextPrevChild(forward)


# The typeface is a rule of its own: under a stylesheet a widget that joins the window later, moves or is styled again
# loses a font it only inherits.
_STYLE = Template("""
    QWidget { font-family: "$font"; font-size: ${points}pt; }
    QMainWindow, QScrollArea, QWidget#content { background: $bg_page; color: $text_primary; }
    QFrame#card { background: transparent; border: 0; border-bottom: 1px solid $border; }
    QLabel { color: $text_primary; background: transparent; }
    QLabel#title { font-size: ${title}px; font-weight: 700; }
    QLabel#status { font-size: ${body}px; color: $text_secondary; }
    QLabel#status[tone="live"] { color: $success_text; font-weight: 600; }
    QLabel#status[tone="problem"] { color: $warning; font-weight: 600; }
    QLabel#step { color: $text_secondary; border: 1px solid $border; border-radius: 13px; font-weight: 600; }
    QLabel#muted { color: $text_secondary; font-size: ${caption}px; }
    QLabel#warning { color: $warning; font-size: ${caption}px; }
    QLabel#previewNote { background: $bg_page; font-weight: 600; border-radius: ${control}px; padding: ${s}px; }
    QLabel#field { color: $text_primary; }
    QLabel#value { font-weight: 700; }
    QLabel#section { font-size: ${section}px; font-weight: 700; }

    QPushButton { background: $bg_surface_elevated; color: $text_primary; border: 1px solid $border;
                  border-radius: ${control}px; padding: 7px 10px; }
    QPushButton:hover { background: $bg_glow; border-color: $secondary; }
    QPushButton:focus, QComboBox:focus { border-color: $primary; }
    QPushButton:disabled { color: $text_secondary; background: $bg_surface; }
    QPushButton[action="true"] { font-size: ${body}px; font-weight: 700; text-align: center; padding: 0 14px; }
    QPushButton[role="primary"] { background: $primary; color: $text_on_primary; border-color: $primary;
                                  font-weight: 700; }
    QPushButton[role="primary"]:hover { background: $accent_hover; border-color: $accent_hover; }
    QPushButton[role="primary"]:focus { border: 2px solid $text_primary; }
    QPushButton[role="primary"]:pressed { background: $primary; border-color: $secondary; }
    QPushButton[role="primary"]:disabled { background: $bg_surface; color: $text_secondary; border-color: $border; }
    QPushButton[role="live"][running="true"] { color: $success_text; border-color: $success_text; }
    QPushButton[role="live"][running="true"]:focus { border-color: $primary; }
    QFrame#badge { background: $bg_surface; border: 1px solid $border; border-radius: ${control}px; }
    QFrame#badge QLabel { font-weight: 600; }
    QFrame#side { background: transparent; border: 0; border-top: 1px solid $border; }
    QFrame#side[beside="true"] { border-top: 0; border-left: 1px solid $border; }
    QFrame#stepper { background: $bg_surface_elevated; border: 1px solid $border; border-radius: ${control}px; }
    QPushButton[step="true"] { background: transparent; border-color: transparent; padding: 0; }
    QPushButton[step="true"]:hover { background: $border; }
    QPushButton[step="true"]:focus { border-color: $primary; }
    QPushButton[tile="true"] { background: transparent; border-color: transparent; padding: 0; }
    QPushButton[tile="true"]:hover { background: $bg_surface; border-color: $border; }
    QPushButton[tile="true"]:focus { border-color: $primary; }

    QFrame#nav, QFrame#groups { background: $bg_page; border: 0; border-right: 1px solid $border; }
    QPushButton[nav="true"] { background: transparent; color: $text_secondary; border: 1px solid transparent;
                              text-align: left; padding: ${s}px; font-size: ${body}px; }
    QPushButton[nav="true"]:hover { background: $bg_surface; color: $text_primary; }
    QPushButton[nav="true"]:checked { background: $bg_glow; color: $primary; font-weight: 600; }
    QFrame#groups QPushButton[nav="true"]:checked { background: $bg_surface_elevated; color: $text_primary; }
    QPushButton[nav="true"]:focus { border-color: $text_secondary; }

    QFrame#segmented { background: $bg_surface; border: 1px solid $border; border-radius: ${control}px; }
    QPushButton[choice="true"] { background: transparent; color: $text_secondary; border: 1px solid transparent;
                                 padding: 5px ${s}px; }
    QPushButton[choice="true"]:hover { color: $text_primary; }
    QPushButton[choice="true"]:checked { background: $border; color: $text_primary; font-weight: 600; }
    QPushButton[choice="true"]:focus { border-color: $text_secondary; }

    QComboBox { background: $bg_surface_elevated; color: $text_primary; border: 1px solid $border;
                border-radius: ${control}px; padding: 7px 10px; }
    QComboBox::drop-down { background: transparent; border: 0; width: 28px; }
    QComboBox::down-arrow { image: url("$arrow"); width: 18px; height: 18px; }
    QComboBox QAbstractItemView { background: $bg_surface_elevated; color: $text_primary;
                                  selection-background-color: $primary; selection-color: $text_on_primary; }
    QLineEdit, QPlainTextEdit, QSpinBox { background: $bg_surface; color: $text_primary; border: 1px solid $border;
                                          border-radius: ${control}px; padding: 5px 7px;
                                          selection-background-color: $primary; selection-color: $text_on_primary; }
    QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus { border-color: $primary; }
    QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: $text_secondary; }
    QCheckBox { color: $text_primary; border: 1px solid transparent; border-radius: ${control}px; padding: 2px; }
    QCheckBox:focus { border-color: $text_secondary; }
    QCheckBox { spacing: ${s}px; }
    QCheckBox::indicator { width: 16px; height: 16px; background: $bg_surface; border: 1px solid $text_secondary;
                           border-radius: 4px; }
    QCheckBox::indicator:checked { background: $bg_surface_elevated; image: url("$check"); }

    QListView#sentences { background: transparent; border: 0; outline: 0; }
    QTableWidget, QListWidget { background: $bg_surface; color: $text_primary; alternate-background-color: $bg_page;
                                gridline-color: $border; border: 1px solid $border; border-radius: ${control}px;
                                selection-background-color: $bg_glow; selection-color: $text_primary; outline: 0; }
    QListWidget::item { padding: 6px; }
    QListWidget::item:hover, QTableWidget::item:hover { background: $bg_surface_elevated; }
    QListWidget::item:selected { background: $bg_glow; color: $text_primary; }
    QTableWidget::item:selected { background: transparent; color: $text_primary; }  /* the row itself is lit */
    QTableWidget QLineEdit { border-radius: 0; padding: 0 3px; }
    QLabel#sourcePreview { background: $bg_surface; border: 1px solid $border; border-radius: ${control}px; }
    QTableWidget:focus, QListWidget:focus { border-color: $primary; }
    QHeaderView::section { background: $bg_surface_elevated; color: $text_primary; border: 0; padding: 5px 2px; }
    QProgressBar { background: $bg_surface; color: $text_primary; border: 0; border-radius: 3px; text-align: center; }
    QProgressBar::chunk { background: $primary; border-radius: 3px; }
    QDialog { background: $bg_page; }

    QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 2px 2px 0; border: 0; }
    QScrollBar::handle:vertical { background: $border; border-radius: 3px; min-height: 32px; margin: 0 2px; }
    QScrollBar::handle:vertical:disabled { background: transparent; }
    QScrollBar::handle:vertical:hover { background: $secondary; margin: 0; border-radius: 4px; }
    QScrollBar::handle:vertical:pressed { background: $primary; margin: 0; border-radius: 4px; }
    QScrollBar:horizontal { background: transparent; height: 10px; margin: 0 2px 2px 2px; border: 0; }
    QScrollBar::handle:horizontal { background: $border; border-radius: 3px; min-width: 32px; margin: 2px 0; }
    QScrollBar::handle:horizontal:hover { background: $secondary; }
    QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: 0; background: none; }
    QScrollBar::add-page, QScrollBar::sub-page { background: none; }
""")


def stylesheet() -> str:
    """The dark theme of the main window and of our own dialogs."""
    return _STYLE.substitute(COLORS, arrow=(ASSETS / "expand_more.svg").as_posix(),
                             check=(ASSETS / "check.svg").as_posix(), font=FONT, points=FONT_POINTS, **TYPE, **SPACE, **RADIUS)
