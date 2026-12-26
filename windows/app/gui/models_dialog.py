"""Cài đặt → Quản lý model: one list of every translator — the Marian models (Hugging Face manifest, private list, this
PC), Hy-MT and Firefox, then the cloud ones — each with a small status line (app/translate/catalog.py). Download /
update (with progress), delete, use for the selected game, configure an online one, or add an exported model from a
folder."""
import re
import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QVBoxLayout)

from app import models as store
from app.gui.icons import outline_icon
from app.gui.overlay import FONT
from app.gui.model_choices import CONNECTION_HEADING, STATUS_ROLE, use_status_delegate
from app.model_catalog import ModelRow, catalog
from app.translate.catalog import CatalogItem, build_catalog

TOKEN_NAME = "hf"  # the Hugging Face read token in the encrypted key store
PRIVATE_FAILED = "Không đọc được danh sách riêng tư (token sai / hết hạn / mất mạng)."
NO_SOURCE = "Chọn nguồn chụp ở trang chính để dùng một bộ dịch cho game đó."


class _Bridge(QObject):
    progress = Signal(int, int)
    finished = Signal(str, str)  # model id, error ("" = ok)
    lists = Signal(int, object, object, str, str)  # generation, public list, private list, note, private repo


class ModelsDialog(QDialog):
    def __init__(self, data_dir: Path, manifest_url: str, active: str, on_use: Callable[[str, str], None],
                 parent=None, fetch=store.fetch_manifest, download=store.ensure_model, pick_folder=None,
                 token_store=None, private_repo: str = "", save_repo: Callable[[str], None] | None = None,
                 background: bool = True, catalog_inputs: Callable[[], dict] | None = None,
                 on_download: Callable[[str, str], None] | None = None, on_configure: Callable[[str], None] | None = None,
                 games_using: Callable[[str], list[str]] | None = None, confirm: Callable[[str], bool] | None = None):
        """`on_use(provider, model)` chooses for the selected game; `catalog_inputs()` gives the other
        translators and the game's choice (translate.catalog); `on_download(provider, model)` fetches a non-Marian
        one; `games_using(model)` names the games that would lose a model before it is deleted."""
        super().__init__(parent, Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Quản lý model — ScreenTrans")
        self.setFont(QFont(FONT, 10))
        self.resize(640, 460)
        self.data_dir, self.manifest_url, self.active, self.on_use = Path(data_dir), manifest_url, active, on_use
        self._fetch, self._download = fetch, download
        self._pick_folder = pick_folder or (lambda: QFileDialog.getExistingDirectory(self, "Thư mục model (CTranslate2)"))
        self._inputs = catalog_inputs or (lambda: {})
        self._on_download, self._on_configure = on_download, on_configure
        self._games_using = games_using or (lambda model_id: [])
        self._confirm = confirm or (lambda text: QMessageBox.question(self, "Xóa model", text) == QMessageBox.Yes)
        self.rows: list[ModelRow] = []
        self.items: list[CatalogItem] = []
        self._shown = ([], [])  # the last manifest / private list: the rows are rebuilt from them without a fetch
        self._wanted: tuple[str, str] | None = None  # select() of a row that is still to come from the lists
        self._busy: str | None = None
        self._percent = 0
        self._failed: set[str] = set()
        self._tokens, self._save_repo = token_store, save_repo
        self._background = background  # the lists are read off the UI thread (up to 2 x 30 s when offline)
        self._generation = 0
        self._loaded_repo = ""  # the private repo the shown rows came from (downloads use it, not the edited field)
        self._private_ids: set[str] = set()
        self._list_note = ""
        self._reading = False
        self._bridge = _Bridge()
        self._bridge.progress.connect(self._on_progress)
        self._bridge.finished.connect(self._on_finished)
        self._bridge.lists.connect(self._apply_lists)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.list = QListWidget()
        self.list.setAccessibleName("Bộ dịch")
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        use_status_delegate(self.list)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.get_button = QPushButton("Tải về")
        self.get_button.setIcon(outline_icon("download"))
        self.get_button.clicked.connect(self.download_selected)
        self.use_button = QPushButton("Dùng")
        self.use_button.setIcon(outline_icon("check"))
        self.use_button.clicked.connect(self.use_selected)
        self.configure_button = QPushButton("Cấu hình…")
        self.configure_button.setIcon(outline_icon("settings"))
        self.configure_button.clicked.connect(self.configure_selected)
        self.delete_button = QPushButton("Xóa")
        self.delete_button.setIcon(outline_icon("delete"))
        self.delete_button.clicked.connect(self.delete_selected)
        self.import_button = QPushButton("Thêm từ thư mục…")
        self.import_button.setIcon(outline_icon("folder"))
        self.import_button.clicked.connect(self.import_folder)
        close = QPushButton("Đóng")
        close.setIcon(outline_icon("close"))
        close.clicked.connect(self.accept)
        tools = QGridLayout()
        tools.setSpacing(6)
        for i, button in enumerate((self.use_button, self.get_button, self.delete_button, self.import_button,
                                    self.configure_button)):
            tools.addWidget(button, i // 2, i % 2)
        closing = QHBoxLayout()
        closing.addStretch(1)
        closing.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(self.note)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.progress)
        layout.addLayout(tools)
        if token_store is not None:
            self._private_row(layout, private_repo)
        layout.addLayout(closing)
        self.refresh()

    def done(self, result: int) -> None:
        if self._busy is not None:  # the download thread still reports here: close once it is over
            self.note.setText("Đang tải model, chờ tải xong rồi đóng.")
            return
        super().done(result)

    def closeEvent(self, event) -> None:
        if self._busy is not None:
            self.note.setText("Đang tải model, chờ tải xong rồi đóng.")
            event.ignore()
            return
        super().closeEvent(event)

    # ---- private model list (docs/superpowers/specs/2026-11-25-private-model-list-design.md) -----------
    def _private_row(self, layout: QVBoxLayout, repo: str) -> None:
        title = QLabel("Model riêng tư")
        title.setStyleSheet("font-weight: 700;")
        self.repo_edit = QLineEdit(repo or "anhbui02/screentrans-models-private")
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_save = QPushButton("Lưu token")
        self.token_save.setIcon(outline_icon("check"))
        self.token_save.clicked.connect(self.save_token)
        self.token_delete = QPushButton("Xóa token")
        self.token_delete.setIcon(outline_icon("delete"))
        self.token_delete.clicked.connect(self.delete_token)
        self._hint = QLabel()
        self._hint.setWordWrap(True)
        buttons = QHBoxLayout()  # each box has its own row, the token buttons go under them
        buttons.addWidget(self.token_save, 1)
        buttons.addWidget(self.token_delete, 1)
        layout.addWidget(title)
        for caption, edit in (("Kho", self.repo_edit), ("Token Hugging Face", self.token_edit)):
            layout.addWidget(QLabel(caption))
            layout.addWidget(edit)
        layout.addLayout(buttons)
        layout.addWidget(self._hint)
        self._show_token_state()

    def _token(self) -> str:
        return (self._tokens.get(TOKEN_NAME) or "") if self._tokens is not None else ""

    def _repo(self) -> str:
        return self.repo_edit.text().strip() if hasattr(self, "repo_edit") else ""

    def _show_token_state(self) -> None:
        saved = bool(self._token())
        self.token_edit.setPlaceholderText("•••• (đã lưu — nhập để thay)" if saved else
                                           "Dán token Hugging Face (chỉ đọc)")
        self.token_delete.setEnabled(saved)
        self._hint.setText(f"Tạo token fine-grained, chỉ đọc, chỉ cho kho {self._repo()} tại "
                           "huggingface.co/settings/tokens. Token được mã hóa trên máy này.")

    def save_token(self) -> None:
        token = "".join(self.token_edit.text().split())
        if token:
            self._tokens.set(TOKEN_NAME, token)
        self.token_edit.clear()
        if self._save_repo is not None and self._repo():
            self._save_repo(self._repo())
        self._show_token_state()
        self.refresh()

    def delete_token(self) -> None:
        self._tokens.set(TOKEN_NAME, "")
        self.token_edit.clear()
        self._show_token_state()
        self.refresh()

    def _private_manifest(self, token: str, repo: str) -> list[dict]:
        """The private list, marked by a lock icon in the table (raises ModelDownloadError); [] without a token."""
        if not token or not repo:
            return []
        rows = self._fetch(store.private_manifest_url(repo), token=token)
        return [{**m, "label": m.get("label") or m["id"]} for m in rows]

    # ---- data ------------------------------------------------------------------------------------
    def refresh(self) -> None:
        """Read the public and private lists (in the background by default) and show them."""
        self._generation += 1
        gen, token, repo = self._generation, self._token(), self._repo()
        if not self._background:
            self._apply_lists(gen, *self._read_lists(token, repo), repo)
            return
        self._reading = True
        self.note.setText("Đang đọc danh sách model…")
        self._show_rows([], [])  # the models on this PC meanwhile
        bridge = self._bridge
        threading.Thread(target=lambda: bridge.lists.emit(gen, *self._read_lists(token, repo), repo),
                         daemon=True).start()

    def _read_lists(self, token: str, repo: str) -> tuple[list[dict], list[dict], str]:
        try:
            manifest = self._fetch(self.manifest_url)
            note = ("Model đã tải nằm trong thư mục dữ liệu của app. Model mới hơn được tải khi bấm "
                    "\"Cập nhật\" (hoặc tự động khi mở app với model đang dùng).")
        except store.ModelDownloadError:
            manifest = []
            note = "Không đọc được danh sách model trên mạng: chỉ hiện model đã có trên máy."
        try:
            private = self._private_manifest(token, repo)
        except store.ModelDownloadError:  # its message may name the URL; the note never shows it (nor the token)
            private = []
            note += "\n" + PRIVATE_FAILED
        return manifest, private, note

    def _apply_lists(self, gen: int, manifest: list, private: list, note: str, repo: str) -> None:
        if gen != self._generation:  # a newer refresh is on its way
            return
        self._loaded_repo = repo
        self._list_note = note
        self._reading = False
        self._show_rows(manifest, private)

    def _show_rows(self, manifest: list, private: list) -> None:
        public_ids = {m["id"] for m in manifest}
        private = [m for m in private if m["id"] not in public_ids]  # a public model keeps its id
        self._shown = manifest, private
        self._private_ids = {m["id"] for m in private}
        self.rows = catalog(manifest + private, store.installed(self.data_dir), {}, self.active)
        self.update_catalog()

    def update_catalog(self) -> None:
        """Rebuild the list from the rows already read and the app's current state (a download, a new choice)."""
        inputs = self._inputs()
        downloading = dict(inputs.get("downloading") or {})
        if self._busy is not None:
            downloading[f"local/{self._busy}"] = self._percent
        self.items = build_catalog(model_rows=self.rows, offline=list(inputs.get("offline") or []),
                                   online=list(inputs.get("online") or []), downloading=downloading,
                                   failed=set(inputs.get("failed") or ()) | self._failed,
                                   choices=inputs.get("choices"))
        self._has_source = bool(inputs.get("has_source"))
        current = self.selected_item()
        wanted = self._wanted or ((current.provider, current.model) if current is not None else ("local", self.active))
        with QSignalBlocker(self.list):
            self.list.clear()
            for title, group in (("Ngoại tuyến", "offline"), ("Trực tuyến", "online")):
                heading = QListWidgetItem(title)
                heading.setFlags(Qt.NoItemFlags)
                heading.setData(CONNECTION_HEADING, True)
                self.list.addItem(heading)
                for item in self.items:
                    if item.group != group:
                        continue
                    row = QListWidgetItem(item.label)
                    row.setData(Qt.UserRole, item)
                    row.setData(STATUS_ROLE, item.status)
                    if item.provider == "local" and item.model in self._private_ids:
                        row.setIcon(outline_icon("lock"))
                    self.list.addItem(row)
            row = self.row_of(*wanted)
            if row < 0 and current is not None:  # not in the list yet
                row = self.row_of(current.provider, current.model)
            elif row >= 0 or not self._reading:
                self._wanted = None
            if row >= 0:
                self.list.setCurrentRow(row)
        notes = [self._list_note] if self._list_note else []
        if not self._has_source:
            notes.append(NO_SOURCE)
        if self._busy is None and not self._reading:
            self.note.setText("\n".join(notes))
        self._update_buttons()

    def row_of(self, provider: str, model: str) -> int:
        for row in range(self.list.count()):
            item = self.list.item(row).data(Qt.UserRole)
            if item is not None and (item.provider, item.model) == (provider, model):
                return row
        return -1

    def select(self, provider: str, model: str) -> None:
        """Select a translator's row, as soon as it is there (an online one has a single row for all its models)."""
        model = model if provider == "local" else ""
        row = self.row_of(provider, model)
        self._wanted = (provider, model) if row < 0 else None
        if row >= 0:
            self.list.setCurrentRow(row)

    def selected_item(self) -> CatalogItem | None:
        current = self.list.currentItem()
        return current.data(Qt.UserRole) if current is not None and current.isSelected() else None

    def selected(self) -> ModelRow | None:
        """The selected Marian model row, None for anything else."""
        item = self.selected_item()
        if item is None or item.provider != "local":
            return None
        return next((row for row in self.rows if row.id == item.model), None)

    def _update_buttons(self) -> None:
        item, row = self.selected_item(), self.selected()
        idle = self._busy is None
        update = row is not None and row.status == "update"
        self.get_button.setText("Cập nhật" if update else "Tải về")
        self.get_button.setIcon(outline_icon("update" if update else "download"))
        offline = item is not None and item.group == "offline"
        self.get_button.setEnabled(idle and offline and item.state in ("missing", "update", "failed"))
        self.use_button.setEnabled(idle and item is not None and self._has_source and not item.in_use
                                   and self._usable(item))
        self.configure_button.setVisible(item is not None and item.group == "online")
        self.configure_button.setEnabled(item is not None and item.group == "online")
        self.delete_button.setEnabled(idle and row is not None and row.deletable and row.id != self.active)
        self.import_button.setEnabled(idle)

    def _usable(self, item: CatalogItem) -> bool:
        """It can translate now; the app's default model counts, it is downloaded by itself when it is needed."""
        return item.ready or (item.provider == "local" and item.model == self.active)

    # ---- actions ---------------------------------------------------------------------------------
    def download_selected(self) -> None:
        """Download the selected item: a Marian model here (with the private token if it is a private one), anything
        else through the app. It is not chosen by that."""
        item = self.selected_item()
        if item is None or self._busy is not None:
            return
        if item.provider != "local":
            if self._on_download is not None:
                self._on_download(item.provider, item.model)
            return
        r = self.selected()
        if r is None:
            return
        self._busy, self._percent = r.id, 0
        self._failed.discard(f"local/{r.id}")
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.note.setText(f"Đang tải {r.label}…")
        self.update_catalog()

        private = r.id in self._private_ids
        url = store.private_manifest_url(self._loaded_repo) if private else self.manifest_url
        extra = {"token": self._token()} if private else {}  # public models: never the token

        def run(model_id: str) -> None:
            try:
                self._download(model_id, url, self.data_dir,
                               progress=lambda done, total: self._bridge.progress.emit(done, total), **extra)
                self._bridge.finished.emit(model_id, "")
            except Exception as e:  # shown to the user; the dialog stays usable
                self._bridge.finished.emit(model_id, str(e))

        threading.Thread(target=run, args=(r.id,), daemon=True).start()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(done)
        percent = int(done * 100 / total) if total else 0
        if percent != self._percent:
            self._percent = percent
            self.update_catalog()

    def _on_finished(self, model_id: str, error: str) -> None:
        self._busy = None
        self.progress.setVisible(False)
        if error:
            self._failed.add(f"local/{model_id}")
        self.refresh()
        if error:
            self.note.setText(f"Không tải được: {error}")

    def use_selected(self) -> None:
        """Use the selected item for the selected game, for one-shot and Live alike."""
        item = self.selected_item()
        if item is None or not self._has_source or not self._usable(item):
            return
        self.on_use(item.provider, item.model)
        self.update_catalog()

    def configure_selected(self) -> None:
        item = self.selected_item()
        if item is not None and item.group == "online" and self._on_configure is not None:
            self._on_configure(item.provider)

    def delete_selected(self) -> None:
        r = self.selected()
        if r is None or r.id == self.active or not r.deletable:
            return
        games = self._games_using(r.id)
        if games and not self._confirm(f"{r.label} đang được dùng cho: {', '.join(games)}. Các game này sẽ dùng "
                                       f"model mặc định. Vẫn xóa?"):
            return
        store.delete_model(self.data_dir, r.id)
        self.refresh()

    def import_folder(self) -> None:
        folder = self._pick_folder()
        if not folder:
            return
        model_id = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(folder).name).strip("-.") or "my-model"
        try:
            store.import_folder(Path(folder), self.data_dir, model_id)
        except store.ModelDownloadError as e:
            self.note.setText(str(e))
            return
        self.refresh()
        self.note.setText(f"Đã thêm \"{model_id}\". Chọn nó rồi bấm \"Dùng\".")
