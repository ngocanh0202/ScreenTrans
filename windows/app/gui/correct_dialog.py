"""Correct a translation (AGENT.md §9): what a correction is, and the editor of terms taken from a source sentence.

Terms are picked, not typed: select words of the sentence (click, shift-click, drag, or the arrow keys), then
"Giữ nguyên" or "Dịch cố định" (only the Vietnamese is typed). Likely names are suggested.
"""
from dataclasses import dataclass

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from app.gui.icons import outline_icon
from app.gui.theme import SPACE
from app.gui.widgets import field, wrapped_label
from app.gui.word_picker import WordPicker

ROLE = Qt.UserRole
PICK_HINT = "Chọn chữ trong câu gốc (bấm, Shift+bấm hoặc kéo) để giữ nguyên hoặc đặt cách dịch cố định."


@dataclass
class Correction:
    source: str
    machine: str
    corrected: str


def parse_terms(text: str) -> list[tuple[str, str | None]]:
    """One term per line, `source = target`; an empty target means keep the source unchanged."""
    out = []
    for line in text.splitlines():
        if "=" not in line:
            continue
        source, target = (part.strip() for part in line.split("=", 1))
        if source:
            out.append((source, target or None))
    return out


class _Chips(QListWidget):
    """A few words side by side; a click, Enter or Space takes one."""

    taken = Signal(QListWidgetItem)

    def __init__(self, name: str):
        super().__init__()
        self.setAccessibleName(name)
        self.setFlow(QListWidget.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListWidget.Adjust)
        self.setSpacing(3)
        self.setFixedHeight(56)
        self.itemClicked.connect(self.taken)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            if self.currentItem() is not None and not event.isAutoRepeat():
                self.taken.emit(self.currentItem())
        else:
            super().keyPressEvent(event)


class TermEditor(QWidget):
    """Terms from one source sentence. `picker` (the sentence itself) is placed by the page, where it shows the source."""

    changed = Signal()  # something was selected, typed, added or removed

    def __init__(self, common: set[str] | None = None, parent=None):
        super().__init__(parent)
        self._common = common  # None: the app's list, read when it is needed
        self._terms: list[tuple[str, str | None]] = []
        self.picker = WordPicker("")
        self.picker.selectionChanged.connect(self._on_pick)

        # selected words -> keep / fixed translation
        self.selected_label = wrapped_label("muted")
        self.keep_button = QPushButton("Giữ nguyên")
        self.keep_button.setIcon(outline_icon("block"))
        self.target = QLineEdit()
        self.fixed_button = QPushButton("Dịch cố định")
        self.fixed_button.setIcon(outline_icon("edit"))
        self.keep_button.clicked.connect(lambda: self._add_picked(None))
        self.fixed_button.clicked.connect(lambda: self._add_picked(self.target.text().strip()))
        self.target.textChanged.connect(self.changed)
        self.target.installEventFilter(self)  # Enter adds the term
        buttons = QHBoxLayout()
        buttons.setSpacing(SPACE["s"])
        for button in (self.keep_button, self.fixed_button):
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)  # shares the row, never widens the page
            buttons.addWidget(button, 1)

        self.term_list = _Chips("Thuật ngữ đã thêm, chọn để xóa")
        self.term_list.taken.connect(self.remove_term)
        self.suggestions = _Chips("Gợi ý tên riêng, chọn để giữ nguyên")
        self.suggestions.taken.connect(self.add_suggestion)
        self._added = field("Thuật ngữ đã thêm (bấm để xóa)", self.term_list)
        self._suggested = field("Gợi ý tên riêng (bấm để giữ nguyên)", self.suggestions)
        for row in (self._added, self._suggested):
            row.findChild(QLabel).setWordWrap(True)  # a long caption never widens the page
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE["s"])
        layout.addWidget(self.selected_label)
        layout.addWidget(field("Bản dịch cố định", self.target))
        layout.addLayout(buttons)
        layout.addWidget(self._added)
        layout.addWidget(self._suggested)
        self.set_sentence("")

    def set_sentence(self, source: str, known: set[str] = frozenset()) -> None:
        """Start with another sentence; `known`: terms of the game, which are not suggested again."""
        if self._common is None:
            from app.glossary import load_common_words

            self._common = load_common_words()
        from app.text.terms import suggest_names

        self.picker.set_sentence(source)
        self.target.clear()
        self._terms = []
        self.suggestions.clear()
        for name in suggest_names([source], self._common, set(known)):
            item = QListWidgetItem(name)
            item.setIcon(outline_icon("add"))
            item.setData(ROLE, name)
            self.suggestions.addItem(item)
        self._on_pick("")
        self._show_terms()

    def eventFilter(self, obj, event):
        if obj is self.target and event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.fixed_button.click()
            return True
        return super().eventFilter(obj, event)

    # ---- picking ------------------------------------------------------------------------------------------
    def _on_pick(self, text: str) -> None:
        self.selected_label.setText(f"Đã chọn: “{text}”" if text else PICK_HINT)
        for widget in (self.keep_button, self.target, self.fixed_button):
            widget.setEnabled(bool(text))
        self.changed.emit()

    def _add_picked(self, target: str | None) -> None:
        source = self.picker.selection()
        if not source or target == "":  # "Dịch cố định" needs the Vietnamese
            return
        self.target.clear()
        self.picker.clear_selection()
        self._add_term(source, target)

    def _add_term(self, source: str, target: str | None) -> None:
        self._terms = [t for t in self._terms if t[0].lower() != source.lower()] + [(source, target)]
        self._show_terms()

    def _show_terms(self) -> None:
        self.term_list.clear()
        for src, dst in self._terms:
            item = QListWidgetItem(f"{src} (giữ nguyên)" if dst is None else f"{src} → {dst}")
            item.setIcon(outline_icon("close"))
            item.setData(ROLE, src)
            self.term_list.addItem(item)
        self._added.setVisible(bool(self._terms))
        self._suggested.setVisible(self.suggestions.count() > 0)
        self.changed.emit()

    def remove_term(self, item: QListWidgetItem) -> None:
        src = item.data(ROLE)
        self._terms = [t for t in self._terms if t[0] != src]
        self._show_terms()

    def add_suggestion(self, item: QListWidgetItem) -> None:
        name = item.data(ROLE)
        self.suggestions.takeItem(self.suggestions.row(item))
        self._add_term(name, None)

    # ---- results ------------------------------------------------------------------------------------------
    def typed(self) -> bool:
        """A fixed translation stands there for the selected words, and was not added yet."""
        return bool(self.picker.selection() and self.target.text().strip())

    def add_typed(self) -> None:
        if self.typed():
            self._add_picked(self.target.text().strip())

    def parsed_terms(self) -> list[tuple[str, str | None]]:
        return list(self._terms)

    def clear_terms(self) -> None:
        self._terms = []
        self._show_terms()
