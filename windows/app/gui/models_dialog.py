"""The model page: every translator, those of this computer and then the online ones, a row each with its state
(app/translate/catalog.py) and its buttons: use it for the current game, download or update, delete, configure. The
Marian models come from a public list and the user's private one (Hugging Face), from this computer, or from a folder.

A download goes on while another page is shown.
"""
import re
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
                               QVBoxLayout)

from app import models as store
from app.gui.icons import outline_icon
from app.gui.leave_guard import LeaveGuard, confirm_delete
from app.gui.theme import SPACE
from app.gui.widgets import ElidedLabel, PageArea, SaveRow, field, heading, note, page_form
from app.model_catalog import catalog
from app.translate.catalog import CatalogItem, build_catalog

CONTENT_WIDTH = 760
TOKEN_NAME = "hf"  # the Hugging Face read token in the encrypted key store
DEFAULT_REPO = "anhbui02/screentrans-models-private"
READING = "Đang đọc danh sách model…"
LISTED = "Model mới hơn chỉ được tải khi bấm “Cập nhật”. Model đang dùng chuyển sang bản mới từ lần mở app sau."
PUBLIC_FAILED = "Không đọc được danh sách model trên mạng: chỉ hiện model đã có trên máy."
PUBLIC_KEPT = "Không đọc được danh sách model trên mạng: đang hiện danh sách đọc lần trước."
PRIVATE_FAILED = "Không đọc được danh sách riêng tư (token sai, hết hạn hoặc mất mạng)."
NOTHING_NEW = "Chưa tải được bản mới, bản trên máy vẫn dùng được. Hãy thử lại."
NO_SOURCE = "Chọn nguồn chụp ở Trang chính để dùng một bộ dịch cho game đó."
SAVED = "Đã lưu."
NOT_SAVED = "Không lưu được. Nội dung vẫn còn ở đây, hãy thử lại."
NOT_DELETED = "Chưa xóa được hết file, có thể đang được dùng. Hãy thoát app rồi thử lại."


class _Bridge(QObject):
    progress = Signal(int, int)
    finished = Signal(str, str, str)  # model id, its label, error ("" = ok)
    lists = Signal(int, object, object, str)  # generation, public list, private list (None: not read), private repo


class _Row(QFrame):
    """One translator."""

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.lock = QLabel()  # a private model
        self.lock.setPixmap(outline_icon("lock").pixmap(16, 16))
        self.lock.setToolTip("Model riêng tư")
        self.name, self.status = ElidedLabel(), ElidedLabel(lines=2)
        self.name.setObjectName("value")
        self.status.setObjectName("muted")
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(SPACE["xs"])
        self.get_button, self.delete_button = QPushButton("Tải về"), QPushButton("Xóa")
        self.configure_button, self.use_button = QPushButton("Cấu hình…"), QPushButton("Dùng")
        self.get_button.setIcon(outline_icon("download"))
        self.delete_button.setIcon(outline_icon("delete"))
        self.configure_button.setIcon(outline_icon("settings"))
        self.use_button.setIcon(outline_icon("check"))
        title = QHBoxLayout()
        title.setSpacing(SPACE["xs"])
        title.addWidget(self.lock)
        title.addWidget(self.name, 1)
        texts = QVBoxLayout()
        texts.setSpacing(SPACE["xs"])
        texts.addLayout(title)
        texts.addWidget(self.status)
        texts.addWidget(self.progress)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, SPACE["s"], 0, SPACE["m"])
        row.setSpacing(SPACE["s"])
        row.addLayout(texts, 1)
        for button in (self.get_button, self.delete_button, self.configure_button, self.use_button):
            row.addWidget(button)

    def show_item(self, item: CatalogItem, percent: int | None, trouble: str, private: bool, update: bool,
                  can_get: bool, can_use: bool, can_delete: bool) -> None:
        self.lock.setVisible(private)
        self.name.setText(item.label)
        self.status.setText(f"{item.status}: {trouble}" if trouble else item.status)
        self.progress.setVisible(percent is not None)
        self.progress.setValue(percent or 0)
        self.get_button.setVisible(item.state in ("missing", "update", "failed", "downloading"))
        self.get_button.setEnabled(can_get and item.state != "downloading")
        self.get_button.setText("Cập nhật" if update else "Tải về")
        self.get_button.setIcon(outline_icon("update" if update else "download"))
        self.delete_button.setVisible(can_delete)
        self.configure_button.setVisible(item.group == "online")
        self.use_button.setText("Đang dùng" if item.in_use else "Dùng")
        self.use_button.setEnabled(can_use and not item.in_use)
        for button in (self.get_button, self.delete_button, self.configure_button, self.use_button):
            button.setAccessibleName(f"{button.text().rstrip('…')}: {item.label}")

    def first_button(self) -> QPushButton | None:
        """The one to go on with."""
        return next((b for b in (self.get_button, self.use_button, self.configure_button)
                     if b.isVisibleTo(self) and b.isEnabled()), None)


class ModelsPage(PageArea):
    def __init__(self, data_dir: Path, manifest_url: str, active: str, on_use: Callable[[str, str], None], *,
                 parent=None, fetch=None, download=None, pick_folder=None, token_store=None, private_repo: str = "",
                 save_repo: Callable[[str], bool] | None = None, background: bool = True,
                 catalog_inputs: Callable[[], dict] | None = None,
                 on_download: Callable[[str, str], None] | None = None, on_configure: Callable[[str], None] | None = None,
                 games_using: Callable[[str], list[str]] | None = None, on_change: Callable[[str], None] | None = None):
        """`active`: the app's default model; `on_use(provider, model)` chooses for the current game; `catalog_inputs()`
        gives the other translators, the game and its choice (translate.catalog); `on_download(provider, model)` fetches
        a non-Marian one; `games_using(model)` names the games that would lose a model; `on_change(said)`: models came
        or went, `said` for a download that ended, well or not. The lists are read by refresh(), not before."""
        content, box = page_form("Model", CONTENT_WIDTH)
        super().__init__(content, parent)
        self.data_dir, self.manifest_url, self.active, self.on_use = Path(data_dir), manifest_url, active, on_use
        self.fetch, self._download = fetch or store.fetch_manifest, download or store.ensure_model
        self._pick_folder = pick_folder or (
            lambda: QFileDialog.getExistingDirectory(self, "Thư mục model (CTranslate2)"))
        self._inputs = catalog_inputs or (lambda: {})
        self._on_download, self._on_configure = on_download or (lambda *_: None), on_configure or (lambda _: None)
        self._games_using, self._on_change = games_using or (lambda model_id: []), on_change or (lambda said: None)
        self._tokens, self._save_repo = token_store, save_repo or (lambda repo: True)
        self.background = background  # the lists are read off the UI thread (up to 2 x 30 s when offline)
        self.rows: dict[tuple[str, str], _Row] = {}
        self.items: list[CatalogItem] = []
        self._shown = ([], [])  # the public and the private list as they were read last
        self._loaded_repo = ""  # the private repo the shown list came from (downloads use it, not a newer one)
        self._private_ids: set[str] = set()
        self._reading, self._generation = False, 0
        self._busy: str | None = None  # the model that is being downloaded here
        self._percent = 0
        self._trouble: dict[str, str] = {}  # "local/<id>" -> why its download or deletion failed
        self._failed: set[str] = set()      # those of a download
        self._wanted: tuple[str, str] | None = None  # select() of a row that is still to come from the lists
        self._target: tuple[str, str] | None = None
        self._reveal_timer = QTimer(self, singleShot=True)
        self._reveal_timer.timeout.connect(self._reveal)
        self._bridge = _Bridge()
        self._bridge.progress.connect(self._on_progress)
        self._bridge.finished.connect(self._on_finished)
        self._bridge.lists.connect(self._apply_lists)
        self._guard = LeaveGuard(self, "Chưa lưu", lambda: "Phần Model riêng tư có thay đổi chưa lưu.", self.unsaved,
                                 self.save, self.discard)

        self.game_line, self.list_note = note(), note()
        self.again_button = QPushButton("Đọc lại")
        self.again_button.setIcon(outline_icon("refresh"))
        self.again_button.clicked.connect(self.refresh)
        self.again_button.hide()
        self.import_button, self.import_note = QPushButton("Thêm từ thư mục…"), note()
        self.import_button.setIcon(outline_icon("folder"))
        self.import_button.clicked.connect(self.import_folder)
        self.import_note.hide()
        self._lists = {"offline": QVBoxLayout(), "online": QVBoxLayout()}
        for rows in self._lists.values():
            rows.setSpacing(0)
        box.addWidget(self.game_line)
        box.addWidget(heading("Ngoại tuyến"))
        box.addWidget(note("Dịch trên máy này, chữ trong game không gửi đi đâu."))
        box.addLayout(self._lists["offline"])
        box.addWidget(self.list_note)
        for widget in (self.again_button, self.import_button):
            box.addWidget(widget, 0, Qt.AlignLeft)
        box.addWidget(self.import_note)
        box.addWidget(heading("Trực tuyến"))
        box.addWidget(note("Chữ trong game được gửi tới nhà cung cấp để dịch. Cần khóa hoặc server của bạn."))
        box.addLayout(self._lists["online"])
        self._build_private(box, private_repo or DEFAULT_REPO)
        box.addStretch(1)
        self.update_catalog()

    def _build_private(self, box: QVBoxLayout, repo: str) -> None:
        self._repo = repo
        self.repo_edit, self.token_edit = QLineEdit(repo), QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_delete = QPushButton("Xóa token đã lưu")
        self.token_delete.setIcon(outline_icon("delete"))
        self.token_delete.clicked.connect(self._ask_to_delete_token)
        self.save_row = SaveRow(self.save, self.discard)
        for edit in (self.repo_edit, self.token_edit):
            edit.textChanged.connect(self._typed)
        about = note("Token loại fine-grained, chỉ đọc, chỉ cho kho này, tạo tại huggingface.co/settings/tokens. "
                     "Token được mã hóa trên máy này.")
        for widget in (heading("Model riêng tư"), field("Kho", self.repo_edit),
                       field("Token Hugging Face", self.token_edit, about)):
            box.addWidget(widget)
        box.addWidget(self.token_delete, 0, Qt.AlignLeft)
        box.addWidget(self.save_row)
        self._show_token_state()
        self._typed()

    # ---- the private list: where it is, and the token to read it with ------------------------------------------------
    def _token(self) -> str:
        return (self._tokens.get(TOKEN_NAME) or "") if self._tokens is not None else ""

    def _typed_repo(self) -> str:
        return self.repo_edit.text().strip() or DEFAULT_REPO

    def _show_token_state(self) -> None:
        saved = bool(self._token())
        self.token_edit.setPlaceholderText("Đã lưu, nhập để thay" if saved else "Dán token vào đây")
        self.token_delete.setEnabled(saved)

    def unsaved(self) -> bool:
        return bool(self.token_edit.text().strip()) or self._typed_repo() != self._repo

    def _typed(self) -> None:
        self.save_row.set_unsaved(self.unsaved())

    def _set_token(self, token: str) -> bool:
        try:
            self._tokens.set(TOKEN_NAME, token)  # encrypted, never in settings.json
        except OSError:
            return False
        self.token_edit.clear()
        self._show_token_state()
        return True

    def save(self) -> bool:
        """Whether all of it was saved; what was not stays as it was typed."""
        token, repo = "".join(self.token_edit.text().split()), self._typed_repo()
        saved = not token or self._set_token(token)
        if repo != self._repo:
            if self._save_repo(repo):
                self._repo = repo
            else:
                saved = False
        self._typed()
        self.save_row.tell(SAVED if saved else NOT_SAVED)
        self.refresh()
        return saved

    def discard(self) -> None:
        self.token_edit.clear()
        self.repo_edit.setText(self._repo)

    def _ask_to_delete_token(self) -> None:
        def delete() -> None:
            deleted = self._set_token("")
            self.save_row.tell("Đã xóa token." if deleted else "Không xóa được token. Hãy thử lại.")
            self.refresh()

        confirm_delete(self, "Xóa token đã lưu", "Xóa token Hugging Face đã lưu? Danh sách model riêng tư sẽ không "
                       "đọc được nữa; model đã tải vẫn còn.", "Xóa token", delete)

    def leave_for(self, go: Callable[[], None]) -> None:
        """The app quits: ask first about what was typed."""
        self._guard.leave_for(go)

    # ---- the lists ---------------------------------------------------------------------------------------------------
    def refresh(self) -> None:
        """Read the public and the private list; what was read before stays meanwhile."""
        self._generation += 1
        self._reading = True
        gen, token, repo, bridge = self._generation, self._token(), self._repo, self._bridge
        self.list_note.setText(READING)
        self.again_button.hide()
        self.update_catalog()

        def run() -> None:
            lists = self._read_lists(token, repo)
            try:
                bridge.lists.emit(gen, *lists, repo)
            except RuntimeError:
                pass  # the app was closed meanwhile

        if self.background:
            threading.Thread(target=run, name="model-lists", daemon=True).start()
        else:
            run()

    def _read_lists(self, token: str, repo: str) -> tuple[list[dict] | None, list[dict] | None]:
        """The public and the private list; None for one that could not be read."""
        manifest, private = None, None if token else []
        try:
            manifest = self.fetch(self.manifest_url)
        except store.ModelDownloadError:
            pass
        if token:
            try:
                private = [{**m, "label": m.get("label") or m["id"]}
                           for m in self.fetch(store.private_manifest_url(repo), token=token)]
            except store.ModelDownloadError:  # its message may name the URL: neither that nor the token is shown
                pass
        return manifest, private

    def _apply_lists(self, gen: int, manifest: list | None, private: list | None, repo: str) -> None:
        if gen != self._generation:  # a newer refresh is on its way
            return
        failed, (public_before, private_before) = [], self._shown
        if manifest is None:  # what was read before still holds
            manifest = public_before
            failed.append(PUBLIC_KEPT if manifest else PUBLIC_FAILED)
        if private is None:
            private = private_before if repo == self._loaded_repo else []
            failed.append(PRIVATE_FAILED)
        self._reading, self._loaded_repo = False, repo
        public_ids = {m["id"] for m in manifest}
        private = [m for m in private if m["id"] not in public_ids]  # a public model keeps its id
        self._shown, self._private_ids = (manifest, private), {m["id"] for m in private}
        self.list_note.setText("\n".join(failed) or LISTED)
        self.again_button.setVisible(bool(failed))
        self.update_catalog()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.update_catalog()  # it was not kept up to date while it was hidden

    def update_catalog(self) -> None:
        """Show the lists as they were read last, with what holds now (a download, a new choice)."""
        if not self.isVisible():
            return
        inputs = self._inputs()
        models = {row.id: row for row in catalog([*self._shown[0], *self._shown[1]], store.installed(self.data_dir), {},
                                                 self.active)}
        for row in models.values():  # e.g. downloaded by the app meanwhile; NOT_DELETED is not one of _failed
            if row.status == "installed" and f"local/{row.id}" in self._failed:
                self._forget_trouble(row.id)
        downloading = dict(inputs.get("downloading") or {})
        if self._busy is not None:
            downloading[f"local/{self._busy}"] = self._percent
        self.items = build_catalog(model_rows=list(models.values()), offline=list(inputs.get("offline") or []),
                                   online=list(inputs.get("online") or []), downloading=downloading,
                                   failed=set(inputs.get("failed") or ()) | self._failed, choices=inputs.get("choices"))
        has_source = bool(inputs.get("has_source"))
        self.game_line.setText(f"Nút Dùng chọn bộ dịch cho game: {inputs.get('game', '')}" if has_source else NO_SOURCE)
        self._place_rows()
        for item in self.items:
            key, model = f"{item.provider}/{item.model}", models.get(item.model) if item.provider == "local" else None
            # A version on this computer can be used whatever became of the download of a newer one; the app's default
            # model is downloaded by itself when it is needed.
            usable = item.ready or (model is not None and (model.id == self.active or model.status != "missing"))
            self.rows[item.provider, item.model].show_item(
                item, downloading.get(key), self._trouble.get(key, ""),
                private=model is not None and model.id in self._private_ids,
                update=model is not None and model.status == "update",
                can_get=model is None or self._busy is None, can_use=has_source and usable,
                can_delete=model is not None and model.deletable and model.id not in (self.active, self._busy))
        self.import_button.setEnabled(self._busy is None)
        if self._wanted in self.rows:
            self._target, self._wanted = self._wanted, None
            self._reveal_timer.start(0)

    def _place_rows(self) -> None:
        """A row stays the same widget while its translator is listed: the page is updated with every download tick."""
        wanted = [(item.provider, item.model) for item in self.items]
        if wanted == list(self.rows):
            return
        old, self.rows = self.rows, {}
        for item, key in zip(self.items, wanted):
            self.rows[key] = old.pop(key, None) or self._new_row(*key)
            self._lists[item.group].removeWidget(self.rows[key])
            self._lists[item.group].addWidget(self.rows[key])
        for row in old.values():
            row.hide()
            row.deleteLater()

    def _new_row(self, provider: str, model: str) -> _Row:
        row = _Row()
        row.get_button.clicked.connect(lambda: self._get(provider, model))
        row.use_button.clicked.connect(lambda: self._use(provider, model))
        row.configure_button.clicked.connect(lambda: self._on_configure(provider))
        row.delete_button.clicked.connect(lambda: self._ask_to_delete(model))
        return row

    def select(self, provider: str, model: str) -> None:
        """Go to a translator's row, as soon as it is there (an online one has a single row for all its models)."""
        self._wanted = provider, model if provider == "local" else ""
        self.update_catalog()

    def _reveal(self) -> None:
        """Once the page is laid out: it may have come into view just now."""
        row = self.rows.get(self._target)
        if row is not None:
            self.ensureWidgetVisible(row, 0, 80)
            if row.first_button() is not None:
                row.first_button().setFocus(Qt.OtherFocusReason)

    def _label(self, model_id: str) -> str:
        return next((item.label for item in self.items if (item.provider, item.model) == ("local", model_id)), model_id)

    # ---- what the user does ------------------------------------------------------------------------------------------
    def downloading(self) -> str | None:
        """The model that is being downloaded here."""
        return self._busy

    def _get(self, provider: str, model: str) -> None:
        """Download it: a Marian model here (with the private token if it is a private one), anything else through the
        app. It is not chosen by that."""
        if provider != "local":
            self._on_download(provider, model)
            return
        if self._busy is not None:
            return
        self._busy, self._percent = model, 0
        self._forget_trouble(model)
        self.update_catalog()
        private, label, bridge, download = model in self._private_ids, self._label(model), self._bridge, self._download
        url = store.private_manifest_url(self._loaded_repo) if private else self.manifest_url
        extra = {"token": self._token()} if private else {}  # public models: never the token
        before = store.installed(self.data_dir).get(model, [])
        progress = lambda done, total: bridge.progress.emit(done, total)  # noqa: E731

        def run() -> None:
            error = ""
            try:
                try:
                    got = download(model, url, self.data_dir, progress=progress, **extra)
                    if got is not None and got.name in before:
                        error = NOTHING_NEW
                except Exception as reason:  # shown to the user; the page stays usable
                    error = str(reason) or type(reason).__name__
                bridge.finished.emit(model, label, error)
            except RuntimeError:
                pass  # the app was closed meanwhile

        threading.Thread(target=run, name="model-download", daemon=True).start()

    def _forget_trouble(self, model_id: str) -> None:
        self._failed.discard(f"local/{model_id}")
        self._trouble.pop(f"local/{model_id}", None)

    def _on_progress(self, done: int, total: int) -> None:
        percent = int(done * 100 / total) if total else 0
        if percent != self._percent:
            self._percent = percent
            self.update_catalog()

    def _on_finished(self, model_id: str, label: str, error: str) -> None:
        self._busy = None
        if error:
            self._failed.add(f"local/{model_id}")
            self._trouble[f"local/{model_id}"] = error
        self.update_catalog()
        self._on_change(f"Tải {label} lỗi: {error}" if error else f"Đã tải {label}.")

    def _use(self, provider: str, model: str) -> None:
        """Use it for the current game, for one-shot and Live alike."""
        self.on_use(provider, model)
        self.update_catalog()

    def _ask_to_delete(self, model_id: str) -> None:
        label, games = self._label(model_id), self._games_using(model_id)
        used = f"{label} đang được dùng cho: {', '.join(games)}. Các game này sẽ dùng model mặc định. " if games else ""

        def delete() -> None:
            store.delete_model(self.data_dir, model_id)
            left = (self.data_dir / "models" / model_id).exists()
            self._forget_trouble(model_id)
            if left:  # its row may be gone with the file that marked it as complete
                self._trouble[f"local/{model_id}"] = NOT_DELETED
                self._tell_import(f"{label}: {NOT_DELETED}" if model_id not in store.installed(self.data_dir) else "")
            self.update_catalog()
            self._on_change("")

        confirm_delete(self, "Xóa model", f"{used}Xóa {label} khỏi máy này?", "Xóa", delete)

    def _tell_import(self, text: str) -> None:
        self.import_note.setText(text)
        self.import_note.setVisible(bool(text))

    def import_folder(self) -> None:
        folder = self._pick_folder()
        if not folder:
            return
        model_id = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(folder).name).strip("-.") or "my-model"
        try:
            store.import_folder(Path(folder), self.data_dir, model_id)
        except store.ModelDownloadError as e:
            self._tell_import(str(e))
            return
        except OSError as e:
            self._tell_import(f"Không chép được thư mục model ({type(e).__name__}).")
            return
        self._forget_trouble(model_id)
        self._tell_import(f"Đã thêm “{model_id}”. Bấm Dùng để dịch bằng model đó.")
        self.update_catalog()
        self._on_change("")
