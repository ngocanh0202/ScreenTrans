"""The history page: the translated sentences of a game, and the one that is chosen with its translation and its terms.

It reads the HistoryStore and asks through its signals; TrayApp saves the corrections. Nothing typed is lost without a
question, whatever happens around it: new sentences, another sentence or game chosen, here or from outside.
"""
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QModelIndex, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from app.cache import normalize
from app.gui.correct_dialog import TermEditor
from app.gui.icons import outline_icon
from app.gui.theme import SPACE
from app.gui.widgets import EmptyState, OpenedSelect, SentenceList, field, same_sentence, wrapped_label
from app.history import Entry, HistoryStore

SIDE_WIDTH = 320
EDIT_HEIGHT = 96
SAVE_NOTE = "Lần sau gặp đúng câu này sẽ dùng bản của bạn."
SAVED = "Đã lưu. " + SAVE_NOTE
NOT_SAVED = "Không lưu được. Nội dung vẫn còn ở đây, hãy thử lại."


class HistoryPage(QWidget):
    corrected = Signal(str, object, str)  # game, the Entry as it was, its new translation
    terms_added = Signal(str, list)       # game, [(source, target or None: keep it as it is)]
    go_home = Signal()

    REFRESH_AFTER_MS = 200  # sentences that come close together are one refresh

    def __init__(self, store: HistoryStore, name_of: Callable[[str], str], known_terms: Callable[[str], set[str]],
                 parent=None):
        super().__init__(parent)
        self._store, self._name_of, self._known_terms = store, name_of, known_terms
        self.game = ""
        self._entry: Entry | None = None  # the sentence that is being corrected
        self._given = self._shown = ""  # the translation the page last put in the box, and how the box shows it
        self._refused = False
        self._question: QMessageBox | None = None
        self._after_question: Callable[[], None] | None = None
        self._refresh_timer = QTimer(self, singleShot=True, interval=self.REFRESH_AFTER_MS)
        self._refresh_timer.timeout.connect(self._refresh_seen)
        columns = QHBoxLayout(self)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        self.main, self.side = self._build_main(), self._build_side()
        columns.addWidget(self.main, 1)
        columns.addWidget(self.side)
        self._edit(None)

    def _build_main(self) -> QWidget:
        page = QWidget()
        title = QLabel("Lịch sử")
        title.setObjectName("title")
        self.game_combo = OpenedSelect()
        self.game_combo.setSizeAdjustPolicy(OpenedSelect.AdjustToMinimumContentsLengthWithIcon)  # long names never widen
        self.game_combo.setMinimumContentsLength(12)
        self.game_combo.activated.connect(lambda row: self.show_game(self.game_combo.itemData(row)))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm trong câu gốc hoặc bản dịch")
        self.search.textChanged.connect(self._fill)
        self._search_row = field("Tìm câu", self.search)
        self.list = SentenceList(follow=True)
        self.list.activated.connect(self._choose)
        self.nothing_found = EmptyState("Không tìm thấy câu nào", "Thử chữ khác hoặc xóa ô tìm.")
        self.empty = EmptyState("Chưa có câu nào", "Câu đã dịch của game này sẽ hiện ở đây.", "Về Trang chính")
        self.empty.button.setIcon(outline_icon("home", on_primary=True))
        self.empty.clicked.connect(self.go_home)
        self.privacy = wrapped_label("muted")
        self.privacy.setText("Lịch sử chỉ nằm trên máy này. Đổi trong Cài đặt → Dữ liệu.")
        box = QVBoxLayout(page)
        box.setContentsMargins(SPACE["xl"], SPACE["l"], SPACE["xl"], SPACE["l"])
        box.setSpacing(SPACE["m"])
        for widget in (title, field("Game", self.game_combo), self._search_row):
            box.addWidget(widget)
        for widget in (self.list, self.nothing_found, self.empty):
            box.addWidget(widget, 1)
        box.addWidget(self.privacy)
        return page

    def _build_side(self) -> QFrame:
        side = QFrame()
        side.setObjectName("side")
        side.setProperty("beside", True)
        side.setFixedWidth(SIDE_WIDTH)
        self.choose_hint = wrapped_label("muted")
        self.choose_hint.setText("Chọn một câu để sửa bản dịch hoặc thêm thuật ngữ.")
        self.choose_hint.setContentsMargins(SPACE["l"], SPACE["l"], SPACE["l"], SPACE["l"])

        self.terms = TermEditor()
        self.edit = QPlainTextEdit()
        self.edit.setTabChangesFocus(True)
        self.edit.setFixedHeight(EDIT_HEIGHT)
        self.read_only_note = wrapped_label("muted")
        self.read_only_note.setText("Phụ đề dịch sẵn, chỉ đọc. Bản dịch này lấy từ file phụ đề của game.")
        self.save_button, self.discard_button = QPushButton("Lưu bản sửa"), QPushButton("Bỏ thay đổi")
        self.save_button.setProperty("role", "primary")
        self.save_button.setIcon(outline_icon("check", on_primary=True))
        self.save_button.clicked.connect(self.save)
        self.discard_button.setIcon(outline_icon("close"))
        self.discard_button.clicked.connect(self._discard)
        self.save_note = wrapped_label("muted")
        self.edit.textChanged.connect(self._changed)
        self.terms.changed.connect(self._changed)
        self._heading, self._terms_heading = QLabel("Sửa bản dịch"), QLabel("Thuật ngữ")
        for heading in (self._heading, self._terms_heading):
            heading.setObjectName("section")
        self._correcting = (self.save_button, self.discard_button, self.save_note, self._terms_heading, self.terms)

        content = QWidget()
        content.setObjectName("content")
        box = QVBoxLayout(content)
        box.setContentsMargins(SPACE["l"], SPACE["l"], SPACE["l"], SPACE["l"])
        box.setSpacing(SPACE["m"])
        for widget in (self._heading, self.read_only_note, field("Câu gốc", self.terms.picker),
                       field("Bản dịch", self.edit), self.save_button, self.discard_button, self.save_note,
                       self._terms_heading, self.terms):
            box.addWidget(widget)
        box.addStretch(1)
        self.side_area = QScrollArea()
        self.side_area.setWidgetResizable(True)
        self.side_area.setFrameShape(QFrame.NoFrame)
        self.side_area.setFocusPolicy(Qt.NoFocus)  # only what can be used is a Tab stop
        self.side_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.side_area.setWidget(content)
        outer = QVBoxLayout(side)
        outer.setContentsMargins(1, 0, 0, 0)  # its line at the left stays free
        outer.addWidget(self.choose_hint, 0, Qt.AlignTop)
        outer.addWidget(self.side_area, 1)
        return side

    # ---- what it shows ---------------------------------------------------------------------------------------
    def show_game(self, game: str) -> None:
        """The sentences of this game; what is being typed for another one is asked about first."""
        if game == self.game:
            self.refresh()
        else:
            self._leave(lambda: self._switch(game))

    def select(self, entry: Entry) -> None:
        """Show this sentence in the list of its game, ready to be corrected."""
        def go() -> None:
            self.search.clear()
            self._switch(entry.game, entry)
            self.list.select(entry)

        if self._is_open(entry):
            self.list.select(entry)
        else:
            self._leave(go)

    def history_changed(self, game: str) -> None:
        """Live adds sentences all the time: only a page somebody sees is worth filling."""
        if self.isVisible() and (game == self.game or self.game_combo.findData(game) < 0):
            if not self._refresh_timer.isActive():  # not started again: a steady stream must not postpone it
                self._refresh_timer.start()

    def _refresh_seen(self) -> None:
        if self.isVisible():
            self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()  # it was not kept up to date while it was hidden

    def refresh(self) -> None:
        """Read the history again. The text that is being typed, the selection and the place in the list stay."""
        self._show_games()
        self._fill()

    def _switch(self, game: str, entry: Entry | None = None) -> None:
        self.game = game
        self._edit(entry)
        self.refresh()

    def _show_games(self) -> None:
        games = self._store.games()
        if self.game and self.game not in games:
            games.insert(0, self.game)
        combo = self.game_combo
        shown = {combo.itemData(row): combo.itemText(row) for row in range(combo.count())}
        wanted = {game: self._name_of(game) or game for game in games}
        if shown != wanted:  # not for another order: the list may be open
            combo.hidePopup()
            combo.clear()
            for game, name in wanted.items():
                combo.addItem(name, game)
        combo.setCurrentIndex(combo.findData(self.game))

    def _fill(self) -> None:
        entries = self._store.entries(self.game)
        found = self._store.entries(self.game, self.search.text())
        self._follow_store(entries)
        self.list.set_entries(found)
        self._highlight()
        self._search_row.setVisible(bool(entries))
        self.list.setVisible(bool(found))
        self.nothing_found.setVisible(bool(entries) and not found)
        self.empty.setVisible(not entries)
        self.side.setVisible(bool(entries) or self._entry is not None)

    def _highlight(self) -> None:
        """The row of the open sentence, without scrolling back to it when it is highlighted already."""
        lit = self.list.view.currentIndex().data(Qt.UserRole)
        if self._question is not None or (lit is not None and self._is_open(lit)):
            return  # while there is a question: the row that is asked about
        self.list.view.setCurrentIndex(QModelIndex())
        if self._entry is not None:
            self.list.select(self._entry)

    def _follow_store(self, entries: list[Entry]) -> None:
        """The chosen sentence was translated again, corrected, or is gone."""
        if self._entry is None or self.edit.textCursor().block().layout().preeditAreaText():
            return  # or an input method is composing: its letters are not in the text yet, and would be lost
        now = next((e for e in entries if same_sentence(e, self._entry)), None)
        if now is None:
            if not self.unsaved() and self._listed:
                self._edit(None)
            return
        self._entry, self._listed = now, True
        if self.edit.toPlainText() == self._shown and now.translation != self._given:
            self._put(now.translation)
        self._changed_buttons()

    def _put(self, translation: str) -> None:
        """Into the box, which forgets its cursor and what can be undone: only for another text."""
        self.edit.setPlainText(translation)
        self._given, self._shown = translation, self.edit.toPlainText()
        self._changed_buttons()

    # ---- the chosen sentence -----------------------------------------------------------------------------------
    def _is_open(self, entry: Entry) -> bool:
        return self._entry is not None and same_sentence(entry, self._entry)

    def _choose(self, entry: Entry) -> None:
        if not self._is_open(entry):
            self._leave(lambda: self._edit(entry, listed=True))

    def _edit(self, entry: Entry | None, listed: bool = False) -> None:
        """`listed`: the store has it. What a running translation shows is recorded only when that is done."""
        self._entry, self._listed = entry, listed
        self.choose_hint.setVisible(entry is None)
        self.side_area.setVisible(entry is not None)
        if entry is None:
            self._put("")
            self.terms.set_sentence("")
            return
        read_only = entry.kind == "subtitle"  # drawn before any correction is looked up
        self._heading.setText("Phụ đề" if read_only else "Sửa bản dịch")
        self.read_only_note.setVisible(read_only)
        self.edit.setReadOnly(read_only)
        self._put(entry.translation)
        self.terms.picker.setEnabled(not read_only)
        self.terms.set_sentence(entry.source, self._known_terms(entry.game))
        for widget in self._correcting:
            widget.setVisible(not read_only)
        self.side_area.verticalScrollBar().setValue(0)

    def _new_text(self) -> str:
        """The corrected translation; "" while there is none."""
        text = normalize(self.edit.toPlainText())
        return "" if self._entry is None or text in ("", "…", normalize(self._entry.translation)) else text

    def unsaved(self) -> bool:
        return bool(self._new_text() or self.terms.parsed_terms() or self.terms.typed())

    def _changed(self) -> None:
        self.save_note.setText(SAVE_NOTE)
        self._changed_buttons()

    def _changed_buttons(self) -> None:
        unsaved = self.unsaved()
        self.save_button.setEnabled(unsaved)
        self.discard_button.setEnabled(unsaved or self.edit.toPlainText() != self._shown)

    def not_saved(self) -> None:
        """Answers `corrected` or `terms_added`, while it is emitted: that could not be saved."""
        self._refused = True

    def _ask_to_save(self, signal, *args) -> bool:
        self._refused = False
        signal.emit(*args)
        return not self._refused

    def save(self) -> bool:
        """Whether all of it was saved; what was not stays as it was typed."""
        entry, text = self._entry, self._new_text()
        self.terms.add_typed()
        terms = self.terms.parsed_terms()
        text_saved = not text or self._ask_to_save(self.corrected, entry.game, entry, text)
        terms_saved = not terms or self._ask_to_save(self.terms_added, entry.game, terms)
        if text and text_saved:
            self._entry = replace(entry, translation=text, edited=True)
            self._put(text)
            self._fill()
        if terms_saved:
            self.terms.clear_terms()
        saved = text_saved and terms_saved
        self.save_note.setText(SAVED if saved else NOT_SAVED)
        return saved

    def _discard(self) -> None:
        self._edit(self._entry, self._listed)
        self._fill()

    def leave_for(self, go: Callable[[], None]) -> None:
        """As for another sentence, for something that ends the page, such as quitting: it takes over an open question."""
        if self._question is not None:
            self._after_question = go
        self._leave(go)

    def _leave(self, go: Callable[[], None]) -> None:
        """Do what leaves the chosen sentence; first ask what becomes of something that was typed for it."""
        if self._question is not None:  # one question is enough
            self._question.raise_()
            return
        if not self.unsaved():
            go()
            return
        self._after_question = go
        box = self._question = QMessageBox(QMessageBox.NoIcon, "Bản sửa chưa lưu",
                                           "Câu đang sửa có thay đổi chưa lưu.", parent=self)
        save = box.addButton("Lưu", QMessageBox.AcceptRole)
        drop = box.addButton("Bỏ thay đổi", QMessageBox.DestructiveRole)
        stay = box.addButton("Ở lại", QMessageBox.RejectRole)
        for button, icon in ((save, "check"), (drop, "delete"), (stay, "arrow_back")):
            button.setIcon(outline_icon(icon))
        box.setEscapeButton(stay)
        box.setDefaultButton(save)

        def answered() -> None:
            then, self._question, self._after_question = self._after_question, None, None
            clicked = box.clickedButton()
            box.deleteLater()
            if clicked is drop or (clicked is save and self.save()):
                then()
            if self.isVisible():  # not after quitting
                self.refresh()  # with the sentence that is open now highlighted

        box.finished.connect(answered)
        box.open()  # never exec(): translations go on behind it
