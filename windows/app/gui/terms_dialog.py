"""The terms page: view, add, change and delete the game's own glossary (rules: app/text/term_edit.py).

It shows only what show_terms() was given and asks through its signals; TrayApp reads and writes the file. What is typed
waits for "Lưu", and is not lost without a question.
"""
from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QPushButton, QStyledItemDelegate,
                               QTableWidget, QTableWidgetItem)

from app.gui.icons import outline_icon
from app.gui.leave_guard import LeaveGuard
from app.gui.theme import SPACE
from app.gui.widgets import EmptyState, PageArea, SaveRow, name_game, note, page_form
from app.text.term_edit import Row, clean

CS_ROLE = Qt.UserRole + 1  # the row's case_sensitive flag, kept as loaded
TABLE_HEIGHT = 200  # at least
SAVED = "Đã lưu. Áp dụng từ câu tiếp theo."
NOT_SAVED = "Không lưu được. Các dòng vẫn còn ở đây, hãy thử lại."
NO_SOURCE = "Có dòng chưa có “Từ gốc”. Điền thêm hoặc xóa dòng đó rồi lưu lại."


class _Cells(QStyledItemDelegate):
    """Knows the box a cell is being typed in: its text is not in the table before Enter."""
    typed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.box, self.cell = None, None

    def createEditor(self, parent, option, index):
        self.box, self.cell = super().createEditor(parent, option, index), (index.row(), index.column())
        self.box.textEdited.connect(lambda _: self.typed.emit())
        return self.box

    def destroyEditor(self, editor, index) -> None:
        if editor is self.box:
            self.box = self.cell = None
        super().destroyEditor(editor, index)

    def finish(self) -> None:
        if self.box is not None:
            box = self.box
            self.commitData.emit(box)
            self.closeEditor.emit(box)


class TermsPage(PageArea):
    ASKS_WHEN_LEFT = True  # see MainWindow.show_page

    saved = Signal(str, list)  # game, its rows cleaned; answered with not_saved() when that failed
    read_again = Signal()      # the file that could not be read

    def __init__(self, parent=None):
        content, box = page_form("Thuật ngữ")
        super().__init__(content, parent)
        self.game = ""
        self._kept: list[tuple[str, str, bool]] = []  # the rows as they are in the file
        self._refused = False
        self._guard = LeaveGuard(self, "Thuật ngữ chưa lưu", lambda: "Thuật ngữ có thay đổi chưa lưu.", self.unsaved,
                                 self.save, self.discard)
        self.game_line = note()
        self.help = note("Từ gốc tiếng Anh và cách dịch. Để trống cột “Dịch thành” để giữ nguyên, ví dụ tên riêng.")
        self.table = QTableWidget(0, 2)
        self.table.setAccessibleName("Thuật ngữ của game")
        self.table.setHorizontalHeaderLabels(["Từ gốc", "Dịch thành"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setTabKeyNavigation(False)  # Tab goes on to the buttons
        self.table.setMinimumHeight(TABLE_HEIGHT)
        self._cells = _Cells(self.table)
        self.table.setItemDelegate(self._cells)
        self._cells.typed.connect(self._changed)
        self._cells.closeEditor.connect(lambda *_: self._changed())  # Esc: what was typed is gone
        self.table.itemChanged.connect(lambda _: self._changed())
        self.table.itemSelectionChanged.connect(self._changed)
        self.add_button, self.remove_button = QPushButton("Thêm"), QPushButton("Xóa dòng đã chọn")
        self.add_button.setIcon(outline_icon("add"))
        self.add_button.clicked.connect(self.add_row)
        self.remove_button.setIcon(outline_icon("delete"))
        self.remove_button.clicked.connect(self.remove_selected)
        tools = QHBoxLayout()
        tools.setSpacing(SPACE["s"])
        tools.addWidget(self.add_button)
        tools.addWidget(self.remove_button)
        tools.addStretch(1)
        self.save_row = SaveRow(self.save, self.discard)
        self.empty = EmptyState("Game này chưa có thuật ngữ.", "Thêm tên riêng để giữ nguyên khi dịch.", "Thêm")
        self.empty.button.setIcon(outline_icon("add", on_primary=True))
        self.empty.clicked.connect(self.add_row)
        self.unread = EmptyState("Chưa đọc được thuật ngữ của game này.",
                                 "File đang bị chương trình khác giữ. Hãy thử lại.", "Đọc lại")
        self.unread.button.setIcon(outline_icon("refresh", on_primary=True))
        self.unread.clicked.connect(self.read_again)
        for widget in (self.game_line, self.help):
            box.addWidget(widget)
        for widget in (self.table, self.empty, self.unread):
            box.addWidget(widget, 1)
        box.addLayout(tools)
        box.addWidget(self.save_row)
        self._readable = True
        self._put([])

    # ---- what it shows ---------------------------------------------------------------------------------------
    def show_terms(self, game: str, name: str, rows: list[Row]) -> None:
        self.game, self._readable = game, True
        name_game(self.game_line, name)
        self._put(rows)
        self.save_row.tell("")

    def show_unread(self, game: str, name: str) -> None:
        """An empty page would be saved over the user's terms."""
        self.game, self._readable = game, False
        name_game(self.game_line, name)
        self._put([])

    def _put(self, rows: list[Row]) -> None:
        self.table.setRowCount(0)
        for source, target, cs in rows:
            self._append(source, target or "", cs)
        self._kept = self._typed()
        self._changed()

    def _append(self, source: str, target: str, cs: bool = True) -> int:
        r = self.table.rowCount()
        self.table.insertRow(r)
        src = QTableWidgetItem(source)
        src.setData(CS_ROLE, cs)
        self.table.setItem(r, 0, src)
        self.table.setItem(r, 1, QTableWidgetItem(target))
        return r

    def _text(self, row: int, column: int) -> str:
        if self._cells.box is not None and self._cells.cell == (row, column):
            return self._cells.box.text().strip()
        item = self.table.item(row, column)
        return item.text().strip() if item is not None else ""

    def _typed(self) -> list[tuple[str, str, bool]]:
        """Every row with something in it."""
        rows = [(self._text(r, 0), self._text(r, 1), self.table.item(r, 0).data(CS_ROLE) is not False)
                for r in range(self.table.rowCount()) if self.table.item(r, 0) is not None]
        return [row for row in rows if row[0] or row[1]]

    def rows(self) -> list[Row]:
        """What to save: cleaned (trimmed, no empty sources, duplicates merged)."""
        return clean(self._typed())

    def unsaved(self) -> bool:
        return self._typed() != self._kept

    def _changed(self) -> None:
        nothing = not self.table.rowCount() and not self._kept
        for widget, shown in ((self.unread, not self._readable), (self.empty, self._readable and nothing),
                              *((w, self._readable and not nothing) for w in (
                                  self.help, self.table, self.add_button, self.remove_button, self.save_row))):
            widget.setVisible(shown)
        self.remove_button.setEnabled(bool(self.table.selectedIndexes()))
        self.save_row.set_unsaved(self.unsaved())

    # ---- what the user does ------------------------------------------------------------------------------------
    def add_row(self) -> None:
        r = self._append("", "")
        self._changed()
        self.table.setCurrentCell(r, 0)
        self.table.scrollToItem(self.table.item(r, 0))
        self.table.setFocus()
        self.table.editItem(self.table.item(r, 0))

    def remove_selected(self) -> None:
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)
        self._changed()

    def not_saved(self) -> None:
        """Answers `saved`, while it is emitted: the file could not be written."""
        self._refused = True

    def save(self) -> bool:
        """Whether all of it was saved; what was not stays as it was typed."""
        self._cells.finish()
        if any(not source for source, _, _ in self._typed()):
            self.save_row.tell(NO_SOURCE)
            return False
        rows, self._refused = self.rows(), False
        self.saved.emit(self.game, rows)
        if not self._refused:
            self._put(rows)
        self.save_row.tell(NOT_SAVED if self._refused else SAVED)
        return not self._refused

    def discard(self) -> None:
        self._put(self._kept)

    def leave_for(self, go: Callable[[], None]) -> None:
        """Another page is wanted, or the app quits: ask first about what was typed."""
        self._guard.leave_for(go)
