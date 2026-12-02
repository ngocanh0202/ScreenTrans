"""Cài đặt → Quản lý model: the published models (Hugging Face manifest) and the ones on this PC; download / update
(with progress), delete, use, or add an exported model from a folder. Rows: app/model_catalog.py."""
import re
import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from app import models as store
from app.gui.icons import outline_icon
from app.gui.overlay import FONT
from app.model_catalog import ModelRow, catalog

TOKEN_NAME = "hf"  # the Hugging Face read token in the encrypted key store
PRIVATE_FAILED = "Không đọc được danh sách riêng tư (token sai / hết hạn / mất mạng)."
STATUS = {"installed": "Đã tải", "missing": "Chưa tải", "update": "Có bản mới", "bundled": "Có sẵn"}


class _Bridge(QObject):
    progress = Signal(int, int)
    finished = Signal(str, str)  # model id, error ("" = ok)
    lists = Signal(int, object, object, str, str)  # generation, public list, private list, note, private repo


def _mb(n: int) -> str:
    return f"{n / 1e6:.0f} MB" if n else ""


class ModelsDialog(QDialog):
    def __init__(self, data_dir: Path, manifest_url: str, active: str, on_use: Callable[[str], None], parent=None,
                 fetch=store.fetch_manifest, download=store.ensure_model, pick_folder=None, token_store=None,
                 private_repo: str = "", save_repo: Callable[[str], None] | None = None, background: bool = True):
        super().__init__(parent, Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Quản lý model — ScreenTrans")
        self.setFont(QFont(FONT, 10))
        self.resize(640, 380)
        self.data_dir, self.manifest_url, self.active, self.on_use = Path(data_dir), manifest_url, active, on_use
        self._fetch, self._download = fetch, download
        self._pick_folder = pick_folder or (lambda: QFileDialog.getExistingDirectory(self, "Thư mục model (CTranslate2)"))
        self.rows: list[ModelRow] = []
        self._busy: str | None = None
        self._tokens, self._save_repo = token_store, save_repo
        self._background = background  # the lists are read off the UI thread (up to 2 x 30 s when offline)
        self._generation = 0
        self._loaded_repo = ""  # the private repo the shown rows came from (downloads use it, not the edited field)
        self._private_ids: set[str] = set()
        self._bridge = _Bridge()
        self._bridge.progress.connect(self._on_progress)
        self._bridge.finished.connect(self._on_finished)
        self._bridge.lists.connect(self._apply_lists)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Model", "Trạng thái", "Phiên bản", "Cần tải"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.get_button = QPushButton("Tải về")
        self.get_button.setIcon(outline_icon("download"))
        self.get_button.clicked.connect(self.download_selected)
        self.use_button = QPushButton("Dùng model này")
        self.use_button.setIcon(outline_icon("check"))
        self.use_button.clicked.connect(self.use_selected)
        self.delete_button = QPushButton("Xóa")
        self.delete_button.setIcon(outline_icon("delete"))
        self.delete_button.clicked.connect(self.delete_selected)
        self.import_button = QPushButton("Thêm từ thư mục…")
        self.import_button.setIcon(outline_icon("folder"))
        self.import_button.clicked.connect(self.import_folder)
        close = QPushButton("Đóng")
        close.setIcon(outline_icon("close"))
        close.clicked.connect(self.accept)
        tools = QHBoxLayout()
        for b in (self.get_button, self.use_button, self.delete_button, self.import_button):
            tools.addWidget(b)
        tools.addStretch(1)
        tools.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(self.note)
        layout.addWidget(self.table, 1)
        if token_store is not None:
            self._private_row(layout, private_repo)
        layout.addWidget(self.progress)
        layout.addLayout(tools)
        self.refresh()

    def add_hy_mt_download(self, on_download: Callable[[], None]) -> None:
        from app.translate.providers import NAMES

        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        title = QLabel(NAMES["hy-mt"])
        title.setObjectName("section")
        details = QLabel("GGUF Q4_K_M · khoảng 1,13 GB · Dịch một lần và Live")
        details.setObjectName("muted")
        details.setWordWrap(True)
        self.hy_mt_status = QLabel()
        self.hy_mt_status.setTextFormat(Qt.PlainText)
        self.hy_mt_status.setWordWrap(True)
        self.hy_mt_download = QPushButton("Tải Hy-MT2-1.8B")
        self.hy_mt_download.setIcon(outline_icon("download"))
        self.hy_mt_download.clicked.connect(on_download)
        for widget in (title, details, self.hy_mt_status, self.hy_mt_download):
            layout.addWidget(widget)
        self.layout().insertWidget(0, card)

    def set_hy_mt_state(self, installed: bool, downloading: bool = False, error: str = "") -> None:
        if not hasattr(self, "hy_mt_download"):
            return
        if downloading:
            status = "Đang tải và xác minh mô hình…"
        elif error:
            status = f"Tải mô hình thất bại. {error}"
        elif installed:
            status = "Đã tải. Có thể chọn trong Bộ dịch. Độ trễ Live phụ thuộc CPU."
        else:
            status = "Chưa tải."
        self.hy_mt_status.setText(status)
        self.hy_mt_download.setEnabled(not installed and not downloading)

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
        row = QHBoxLayout()
        row.addWidget(QLabel("Kho:"))
        row.addWidget(self.repo_edit, 1)
        row.addWidget(self.token_edit, 1)
        row.addWidget(self.token_save)
        row.addWidget(self.token_delete)
        layout.addWidget(title)
        layout.addLayout(row)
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
        self.note.setText(note)
        self._show_rows(manifest, private)

    def _show_rows(self, manifest: list, private: list) -> None:
        public_ids = {m["id"] for m in manifest}
        private = [m for m in private if m["id"] not in public_ids]  # a public model keeps its id
        self._private_ids = {m["id"] for m in private}
        self.rows = catalog(manifest + private, store.installed(self.data_dir), {}, self.active)
        selected = self.selected().id if self.selected() else self.active
        self.table.setRowCount(0)
        for r in self.rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            name = r.label + (" · đang dùng" if r.active else "")
            for col, text in enumerate([name, STATUS[r.status], r.version or "", _mb(r.download)]):
                item = QTableWidgetItem(text)
                if col == 0 and r.id in self._private_ids:
                    item.setIcon(outline_icon("lock"))
                elif col == 0 and r.active:
                    item.setIcon(outline_icon("check"))
                self.table.setItem(i, col, item)
            if r.id == selected:
                self.table.selectRow(i)
        self._update_buttons()

    def selected(self) -> ModelRow | None:
        rows = {i.row() for i in self.table.selectedIndexes()}
        return self.rows[min(rows)] if rows and min(rows) < len(self.rows) else None

    def _update_buttons(self) -> None:
        r = self.selected()
        idle = self._busy is None
        self.get_button.setText("Cập nhật" if r and r.status == "update" else "Tải về")
        self.get_button.setIcon(outline_icon("update" if r and r.status == "update" else "download"))
        self.get_button.setEnabled(idle and r is not None and r.status in ("missing", "update"))
        self.use_button.setEnabled(idle and r is not None and not r.active)
        self.delete_button.setEnabled(idle and r is not None and r.deletable and not r.active)
        self.import_button.setEnabled(idle)

    # ---- actions ---------------------------------------------------------------------------------
    def download_selected(self, then_use: bool = False) -> None:
        r = self.selected()
        if r is None or self._busy is not None:
            return
        self._busy = r.id
        self._then_use = then_use
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.note.setText(f"Đang tải {r.label}…")
        self._update_buttons()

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

    def _on_finished(self, model_id: str, error: str) -> None:
        self._busy = None
        self.progress.setVisible(False)
        self.refresh()
        if error:
            self.note.setText(f"Không tải được: {error}")
        elif getattr(self, "_then_use", False):
            self._use(model_id)

    def use_selected(self) -> None:
        r = self.selected()
        if r is None:
            return
        if r.status == "missing":  # download first, then switch
            self.download_selected(then_use=True)
            return
        self._use(r.id)

    def _use(self, model_id: str) -> None:
        self.active = model_id
        self.on_use(model_id)
        self.refresh()

    def delete_selected(self) -> None:
        r = self.selected()
        if r is None or r.active or not r.deletable:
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
        self.note.setText(f"Đã thêm \"{model_id}\". Chọn nó rồi bấm \"Dùng model này\".")
