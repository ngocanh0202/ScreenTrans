"""Phụ đề dịch sẵn page: this game's subtitles (import a file, remove), the shared list on Hugging Face (download
for this game) and uploading this game's file (Windows only). Network calls run in the background."""
import threading
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QVBoxLayout)

from app.gui.icons import outline_icon
from app.gui.overlay import FONT
from app.subtitles import SubtitleError, SubtitleFile, parse

TOKEN_NAME = "hf_write"


def summary(f: SubtitleFile | None) -> str:
    """One line for a game's subtitles (home card and this page)."""
    if f is None:
        return "Chưa có (dùng bộ dịch)"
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
            bridge.done.emit(done, result, error)

        threading.Thread(target=target, daemon=True).start()
    return run


class SubtitlesPage(QDialog):
    def __init__(self, game: str, current: SubtitleFile | None, *, can_attach: bool,
                 on_attach: Callable[[SubtitleFile], None], on_remove: Callable[[], None], hub=None,
                 repo: str = "", token_store=None, save_repo: Callable[[str], None] | None = None,
                 pick_file: Callable[[], str] | None = None, run=None, parent=None):
        super().__init__(parent, Qt.WindowStaysOnTopHint)
        if hub is None:
            from app.subtitles import hub
        self._hub, self._tokens, self._save_repo = hub, token_store, save_repo
        self._on_attach, self._on_remove, self._can_attach = on_attach, on_remove, can_attach
        self._current = current
        self._listings: list = []
        self._pick = pick_file or (lambda: QFileDialog.getOpenFileName(
            self, "File phụ đề", "", "Phụ đề ScreenTrans (*.json);;Tất cả (*)")[0])
        self._bridge = _Bridge(self)
        self._bridge.done.connect(lambda done, result, error: done(result, error))
        self._run = run or _thread_runner(self._bridge)
        self.setWindowTitle(f"Phụ đề dịch sẵn — {game}")
        self.setFont(QFont(FONT, 10))
        layout = QVBoxLayout(self)

        box = self._card(layout, f"Game này: {game}",
                         "Có phụ đề thì đoạn nào nằm trong file được hiện bản dịch sẵn, cuộn theo khung chữ của game; "
                         "chữ khác vẫn dùng bộ dịch.")
        self.current_label = QLabel()
        self.current_label.setWordWrap(True)
        box.addWidget(self.current_label)
        self.import_button = QPushButton("Nhập từ file…")
        self.import_button.setIcon(outline_icon("folder"))
        self.import_button.clicked.connect(self.import_file)
        self.remove_button = QPushButton("Bỏ phụ đề")
        self.remove_button.setIcon(outline_icon("delete"))
        self.remove_button.clicked.connect(self.remove)
        box.addLayout(self._row(self.import_button, self.remove_button))

        box = self._card(layout, "Tải về từ Hugging Face", "Phụ đề người dùng khác đã chia sẻ. Tải về sẽ gắn vào game này.")
        self.listing = QListWidget()
        self.listing.setMinimumHeight(140)
        box.addWidget(self.listing)
        self.refresh_button = QPushButton("Làm mới")
        self.refresh_button.setIcon(outline_icon("refresh"))
        self.refresh_button.clicked.connect(lambda: self.refresh_list())
        self.download_button = QPushButton("Tải về cho game này")
        self.download_button.setIcon(outline_icon("download"))
        self.download_button.clicked.connect(self.download_selected)
        box.addLayout(self._row(self.refresh_button, self.download_button))

        box = self._card(layout, "Tải lên Hugging Face", "Chia sẻ phụ đề của game này. Cần token có quyền ghi "
                                                          "(huggingface.co → Settings → Access Tokens).")
        self.repo_edit = QLineEdit(repo or hub.DEFAULT_REPO)
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.Password)
        saved = token_store.get(TOKEN_NAME) if token_store is not None else ""
        self.token_edit.setPlaceholderText("•••• (đã lưu — nhập để thay)" if saved else "Dán token ghi vào đây")
        self.title_edit = QLineEdit(current.title if current else "")
        self.version_edit = QLineEdit(current.version if current else "")
        for label, edit in (("Repo (dataset)", self.repo_edit), ("Token ghi", self.token_edit),
                            ("Tên game", self.title_edit), ("Phiên bản game", self.version_edit)):
            caption = QLabel(label)
            caption.setObjectName("muted")
            box.addWidget(caption)
            box.addWidget(edit)
        self.upload_button = QPushButton("Tải lên Hugging Face")
        self.upload_button.setIcon(outline_icon("upload"))
        self.upload_button.setProperty("role", "primary")
        self.upload_button.clicked.connect(self.upload_current)
        box.addWidget(self.upload_button)

        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setIcon(outline_icon("close"))
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._render()
        self.refresh_list()

    # ---- layout helpers ------------------------------------------------------------------------------
    @staticmethod
    def _card(parent: QVBoxLayout, title: str, hint: str) -> QVBoxLayout:
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        heading = QLabel(title)
        heading.setObjectName("section")
        box.addWidget(heading)
        note = QLabel(hint)
        note.setObjectName("muted")
        note.setWordWrap(True)
        box.addWidget(note)
        parent.addWidget(card)
        return box

    @staticmethod
    def _row(*widgets) -> QHBoxLayout:
        row = QHBoxLayout()
        for w in widgets:
            row.addWidget(w, 1)
        return row

    def _render(self) -> None:
        # no game chosen: a file is attached to the game its game.exe names (on_attach refuses one without)
        self.current_label.setText(summary(self._current) if self._can_attach
                                   else "Chưa chọn game: phụ đề được gắn cho game ghi trong file (game.exe).")
        self.import_button.setEnabled(True)
        self.remove_button.setEnabled(self._can_attach and self._current is not None)
        self.download_button.setEnabled(bool(self._listings))
        self.upload_button.setEnabled(self._current is not None)

    def _say(self, text: str) -> None:
        self.note.setText(text)

    def _attach(self, f: SubtitleFile, how: str) -> None:
        try:
            self._on_attach(f)
        except SubtitleError as e:  # e.g. no game chosen and the file names none
            self._say(str(e))
            return
        self._current = f
        if not self.title_edit.text():
            self.title_edit.setText(f.title)
        if not self.version_edit.text():
            self.version_edit.setText(f.version)
        self._say(f"Đã gắn phụ đề {how}: {summary(f)}.")
        self._render()

    # ---- actions -------------------------------------------------------------------------------------
    def import_file(self) -> None:
        path = self._pick()
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as stream:
                f = parse(stream.read())
        except (OSError, UnicodeDecodeError):
            self._say("File phụ đề không đọc được.")
            return
        except SubtitleError as e:
            self._say(str(e))
            return
        self._attach(f, "từ file")

    def remove(self) -> None:
        self._on_remove()
        self._current = None
        self._say("Đã bỏ phụ đề của game này.")
        self._render()

    def refresh_list(self, note: str = "") -> None:
        """Read the list again; note: what to show once it is read (e.g. that an upload went through)."""
        repo = self.repo_edit.text().strip() or self._hub.DEFAULT_REPO
        self._say(note or "Đang đọc danh sách phụ đề…")
        self.refresh_button.setEnabled(False)
        self._run(lambda: self._hub.fetch_index(repo), lambda listings, error: self._listed(listings, error, note))

    def _listed(self, listings, error, note: str = "") -> None:
        self.refresh_button.setEnabled(True)
        self._listings = list(listings or [])
        self.listing.clear()
        from app.subtitles.hub import size_text

        for x in self._listings:
            head = " · ".join(v for v in (x.title, x.version) if v)
            QListWidgetItem(f"{head}\n{size_text(x.size)} · {x.entries} đoạn · {x.updated}", self.listing)
        if self._listings:
            self.listing.setCurrentRow(0)
        self._say(str(error) if error else note or ("" if self._listings else "Chưa có phụ đề nào được chia sẻ."))
        self._render()

    def download_selected(self) -> None:
        row = self.listing.currentRow()
        if not 0 <= row < len(self._listings):
            return
        listing = self._listings[row]
        repo = self.repo_edit.text().strip() or self._hub.DEFAULT_REPO
        self._say(f"Đang tải {listing.title}…")
        self.download_button.setEnabled(False)

        def done(f, error):
            self._render()
            if error:
                self._say(str(error))
            else:
                self._attach(f, "từ Hugging Face")

        self._run(lambda: self._hub.download(listing, repo), done)

    def upload_current(self) -> None:
        if self._current is None:
            return
        token = self.token_edit.text().strip() or (self._tokens.get(TOKEN_NAME) if self._tokens else "")
        if not token:
            self._say("Nhập token ghi của Hugging Face trước.")
            return
        repo = self.repo_edit.text().strip() or self._hub.DEFAULT_REPO
        if self.token_edit.text().strip() and self._tokens is not None:
            self._tokens.set(TOKEN_NAME, token)  # encrypted (secrets.KeyStore), never in settings.json
        if self._save_repo is not None:
            self._save_repo(repo)
        f = SubtitleFile(self.title_edit.text().strip() or self._current.title, self._current.exe,
                         self.version_edit.text().strip(), self._current.entries, self._current.generator)
        self._say("Đang tải lên Hugging Face…")
        self.upload_button.setEnabled(False)

        def done(listing, error):
            self._render()
            if error:
                self._say(str(error))
                return
            self.refresh_list(f"Đã tải lên: {listing.title} · {listing.version or 'latest'}.")

        self._run(lambda: self._hub.upload(f, repo, token), done)
