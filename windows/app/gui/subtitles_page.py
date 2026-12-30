"""The subtitles page: this game's prepared subtitles (import a file, remove them), the shared list on Hugging Face
(download for this game) and sharing this game's file (Windows only). Network calls run in the background, and only once
the page is opened."""
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QWidget)

from app.gui.icons import outline_icon
from app.gui.leave_guard import LeaveGuard, confirm_delete
from app.gui.theme import SPACE
from app.gui.widgets import EmptyState, PageArea, field, heading, name_game, note, page_form, wrapped_label
from app.subtitles import SubtitleError, SubtitleFile, parse

CONTENT_WIDTH = 760
LIST_HEIGHT = 160
TOKEN_NAME = "hf_write"
NO_GAME = "Chưa chọn game: phụ đề được gắn cho game ghi trong file (game.exe)."
NOT_WRITTEN = "Không lưu được phụ đề. Hãy thử lại."
REPO_NOT_SAVED = "Không lưu được tên kho cho lần sau."


def summary(f: SubtitleFile) -> str:
    """One line for a game's subtitles."""
    return " · ".join(x for x in (f.title or f.exe, f.version, f"{len(f.entries)} đoạn") if x)


class _Bridge(QObject):
    done = Signal(object, object, object)  # callback, result, error


def _thread_runner(bridge: _Bridge):
    def run(work: Callable, done: Callable) -> None:
        def target():
            try:
                result, error = work(), None
            except Exception as e:  # noqa: BLE001 — shown to the user
                result, error = None, e
            try:
                bridge.done.emit(done, result, error)
            except RuntimeError:
                pass  # the app was closed meanwhile

        threading.Thread(target=target, daemon=True).start()
    return run


class SubtitlesPage(PageArea):
    def __init__(self, *, on_attach: Callable[[str, SubtitleFile], None], on_remove: Callable[[str], None], hub=None,
                 repo: str = "", token_store=None, save_repo: Callable[[str], bool] | None = None,
                 pick_file: Callable[[], str] | None = None, run=None, parent=None):
        """`on_attach(game, file)`: "" is no game, the file names its own; it may raise SubtitleError or OSError."""
        content, box = page_form("Phụ đề", CONTENT_WIDTH)
        super().__init__(content, parent)
        if hub is None:
            from app.subtitles import hub
        self.hub, self._tokens, self._save_repo = hub, token_store, save_repo or (lambda repo: True)
        self._on_attach, self._on_remove = on_attach, on_remove
        self.game, self._name = "", ""
        self._current: SubtitleFile | None = None
        self._listings: list = []
        self._repo = repo or hub.DEFAULT_REPO  # as it is saved
        self._about = ("", "")  # title and version as the page last put them in their boxes
        self._loading = self._uploading = False
        self._guard = LeaveGuard(self, "Chưa chia sẻ", lambda: "Phần Chia sẻ phụ đề có nội dung chưa gửi.",
                                 self.unsaved, drop=self._discard)
        self._pick = pick_file or (lambda: QFileDialog.getOpenFileName(
            self, "File phụ đề", "", "Phụ đề ScreenTrans (*.json);;Tất cả (*)")[0])
        self._bridge = _Bridge(self)
        self._bridge.done.connect(lambda done, result, error: done(result, error))
        self._run = run or _thread_runner(self._bridge)

        self.game_line, self.current_label, self.note = note(), wrapped_label("value"), note()
        self.empty = EmptyState("Game này chưa có phụ đề.", "Nhập file hoặc tải từ danh sách.", "Nhập từ file…")
        self.empty.button.setIcon(outline_icon("folder", on_primary=True))
        self.empty.clicked.connect(self.import_file)
        self.import_button = self._button("Nhập từ file…", "folder", self.import_file)
        self.remove_button = self._button("Bỏ phụ đề", "delete", self._ask_to_remove)
        self._attached = self._row(self.import_button, self.remove_button)
        about_these = note("Đoạn nào có trong phụ đề được hiện bản dịch sẵn. Chữ khác vẫn dùng bộ dịch.")
        for widget in (self.game_line, about_these, self.empty, self.current_label, self._attached, self.note):
            box.addWidget(widget)

        self.listing = QListWidget()
        self.listing.setAccessibleName("Phụ đề được chia sẻ")
        self.listing.setFixedHeight(LIST_HEIGHT)
        self.listing.currentRowChanged.connect(lambda _: self._render())
        self.list_note = note()
        self.download_button = self._button("Tải về cho game này", "download", self.download_selected)
        self.refresh_button = self._button("Làm mới", "refresh", self.refresh_list)
        for widget in (heading("Danh sách trên Hugging Face"), note("Phụ đề người dùng khác đã chia sẻ."), self.listing,
                       self.list_note, self._row(self.download_button, self.refresh_button)):
            box.addWidget(widget)

        self.title_edit, self.version_edit = QLineEdit(), QLineEdit()
        self.repo_edit, self.token_edit = QLineEdit(self._repo), QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.Password)
        self.upload_button = self._button("Tải lên Hugging Face", "upload", self.upload_current)
        self.upload_note = note()
        about = note("Token có quyền ghi, tạo tại huggingface.co/settings/tokens. Token được mã hóa trên máy này.")
        for widget in (heading("Chia sẻ phụ đề của game này"), field("Tên game", self.title_edit),
                       field("Phiên bản game", self.version_edit), field("Kho (dataset)", self.repo_edit),
                       field("Token ghi", self.token_edit, about), self._row(self.upload_button), self.upload_note):
            box.addWidget(widget)
        box.addStretch(1)
        self._show_token_state()
        self._render()

    # ---- layout helpers ------------------------------------------------------------------------------
    @staticmethod
    def _button(text: str, icon: str, do: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setIcon(outline_icon(icon))
        button.clicked.connect(lambda: do())
        return button

    @staticmethod
    def _row(*buttons: QPushButton) -> QWidget:
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(SPACE["s"])
        for button in buttons:
            box.addWidget(button)
        box.addStretch(1)
        return row

    @staticmethod
    def _say(label: QLabel, text: str) -> None:
        label.setText(text)
        label.setVisible(bool(text))

    # ---- what it shows -----------------------------------------------------------------------------------
    def show_game(self, game: str, name: str, current: SubtitleFile | None) -> None:
        """The subtitles of this game ("" = none is chosen). What is typed about the same game stays."""
        typed = game == self.game and self._about_typed()
        if game != self.game:
            self._say(self.note, "")
        self.game, self._name, self._current = game, name, current
        if not typed:
            self._put_about()
        self._render()

    def _put_about(self) -> None:
        self._about = (self._current.title, self._current.version) if self._current is not None else ("", "")
        self.title_edit.setText(self._about[0])
        self.version_edit.setText(self._about[1])

    def _about_typed(self) -> bool:
        return (self.title_edit.text(), self.version_edit.text()) != self._about

    def _render(self) -> None:
        has = self._current is not None
        if self.game:
            name_game(self.game_line, self._name)
        else:
            self.game_line.setText(NO_GAME)
        self.empty.title.setText("Game này chưa có phụ đề." if self.game else "Chưa chọn game.")
        self.empty.setVisible(not has)
        self.current_label.setText(summary(self._current) if has else "")
        self.current_label.setVisible(has)
        self._attached.setVisible(has)
        self.remove_button.setVisible(bool(self.game))
        self.note.setVisible(bool(self.note.text()))
        self.listing.setVisible(bool(self._listings))
        self.list_note.setVisible(bool(self.list_note.text()))
        self.download_button.setEnabled(not self._loading and 0 <= self.listing.currentRow() < len(self._listings))
        self.refresh_button.setEnabled(not self._loading)
        self.upload_button.setEnabled(has and not self._uploading)
        self.upload_note.setVisible(bool(self.upload_note.text()))

    def _show_token_state(self) -> None:
        saved = self._tokens is not None and bool(self._tokens.get(TOKEN_NAME))
        self.token_edit.setPlaceholderText("Đã lưu, nhập để thay" if saved else "Dán token vào đây")

    # ---- what is typed ------------------------------------------------------------------------------------
    def _typed_repo(self) -> str:
        return self.repo_edit.text().strip() or self.hub.DEFAULT_REPO

    def unsaved(self) -> bool:
        return self._about_typed() or bool(self.token_edit.text().strip()) or self._typed_repo() != self._repo

    def _discard(self) -> None:
        self._put_about()
        self.token_edit.clear()
        self.repo_edit.setText(self._repo)

    def leave_for(self, go: Callable[[], None]) -> None:
        """The app quits: ask first about what was typed."""
        self._guard.leave_for(go)

    def leave_game(self, go: Callable[[], None]) -> None:
        """Another game is to be shown: ask first about the name and version typed for this one."""
        if self._about_typed():
            self._guard.leave(go)
        else:
            go()

    # ---- this game's file ------------------------------------------------------------------------------------
    def _attach(self, game: str, name: str, f: SubtitleFile, how: str, said: QLabel) -> None:
        try:
            self._on_attach(game, f)
        except SubtitleError as e:  # e.g. no game chosen and the file names none
            self._say(said, str(e))
            return
        except OSError:
            self._say(said, NOT_WRITTEN)
            return
        if game == self.game:
            self.show_game(game, name, f)
        self._say(said, f"Đã gắn phụ đề {how} cho {name if game else f.title or f.exe}: {summary(f)}.")

    def import_file(self) -> None:
        path = self._pick()
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as stream:
                f = parse(stream.read())
        except (OSError, UnicodeDecodeError):
            self._say(self.note, "File phụ đề không đọc được.")
        except SubtitleError as e:
            self._say(self.note, str(e))
        else:
            self._attach(self.game, self._name, f, "từ file", self.note)

    def _ask_to_remove(self) -> None:
        game, name = self.game, self._name

        def remove() -> None:
            try:
                self._on_remove(game)
            except OSError:
                self._say(self.note, "Không xóa được phụ đề. Hãy thử lại.")
                return
            if game == self.game:
                self.show_game(game, name, None)
            self._say(self.note, f"Đã bỏ phụ đề của {name}.")

        confirm_delete(self, "Bỏ phụ đề", f"Bỏ phụ đề của {name}? Bản app đang giữ sẽ bị xóa.", "Bỏ phụ đề", remove)

    # ---- the shared list ---------------------------------------------------------------------------------------
    def refresh_list(self) -> None:
        if self._loading:
            return
        repo, self._loading = self._typed_repo(), True
        self._say(self.list_note, "Đang đọc danh sách phụ đề…")
        self._render()
        self._run(lambda: self.hub.fetch_index(repo), self._listed)

    def _listed(self, listings, error) -> None:
        from app.subtitles.hub import size_text

        self._loading, self._listings = False, list(listings or [])
        self.listing.clear()
        for x in self._listings:
            head = " · ".join(v for v in (x.title, x.version) if v)
            QListWidgetItem(f"{head}\n{size_text(x.size)} · {x.entries} đoạn · {x.updated}", self.listing)
        if self._listings:
            self.listing.setCurrentRow(0)
        self._say(self.list_note, str(error) if error else "" if self._listings else "Chưa có phụ đề nào được chia sẻ.")
        self._render()

    def download_selected(self) -> None:
        row = self.listing.currentRow()
        if self._loading or not 0 <= row < len(self._listings):
            return
        listing, repo, game, name, self._loading = self._listings[row], self._typed_repo(), self.game, self._name, True
        self._say(self.list_note, f"Đang tải {listing.title}…")
        self._render()

        def done(f, error) -> None:
            self._loading = False
            self._render()
            if error:
                self._say(self.list_note, str(error))
            else:  # for the game it was asked for, whichever the page shows now
                self._attach(game, name, f, "từ Hugging Face", self.list_note)

        self._run(lambda: self.hub.download(listing, repo), done)

    # ---- sharing -------------------------------------------------------------------------------------------------
    def upload_current(self) -> None:
        if self._current is None or self._uploading:
            return
        typed, repo = self.token_edit.text().strip(), self._typed_repo()
        token = typed or (self._tokens.get(TOKEN_NAME) if self._tokens else "")
        if not token:
            self._say(self.upload_note, "Nhập token ghi của Hugging Face trước.")
            return
        if typed and self._tokens is not None:
            try:
                self._tokens.set(TOKEN_NAME, typed)  # encrypted (secrets.KeyStore), never in settings.json
            except OSError:
                self._say(self.upload_note, "Không lưu được token. Hãy thử lại.")
                return
            self.token_edit.clear()
            self._show_token_state()
        not_kept = ""
        if repo != self._repo:
            if self._save_repo(repo):
                self._repo = repo
            else:
                not_kept = f"\n{REPO_NOT_SAVED}"
        about = self.title_edit.text(), self.version_edit.text()
        f = SubtitleFile(about[0].strip() or self._current.title, self._current.exe, about[1].strip(),
                         self._current.entries, self._current.generator)
        self._uploading = True
        self._say(self.upload_note, "Đang tải lên Hugging Face…")
        self._render()

        def done(listing, error) -> None:
            self._uploading = False
            if error:
                self._say(self.upload_note, f"{error}{not_kept}")
                self._render()
                return
            if about == (self.title_edit.text(), self.version_edit.text()):
                self._about = about  # sent: no longer something that would be lost
            self._say(self.upload_note, f"Đã tải lên: {listing.title} · {listing.version or 'latest'}.{not_kept}")
            self._render()
            self.refresh_list()

        self._run(lambda: self.hub.upload(f, repo, token), done)
