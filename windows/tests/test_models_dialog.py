"""The model page (Windows)."""
import threading

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QLabel, QMessageBox

from app.gui.models_dialog import ModelsPage
from app.models import ModelDownloadError

MANIFEST = [
    {"id": "opus-mt-en-vi", "version": "1", "label": "opus-mt (nhanh)", "files": [{"size": 78_000_000}]},
    {"id": "screentrans-en-vi", "version": "2", "label": "ScreenTrans", "files": [{"size": 80_000_000}]},
]


def _installed(tmp_path, model_id, version):
    d = tmp_path / "models" / model_id / version
    d.mkdir(parents=True)
    (d / "model.bin").write_bytes(b"w")
    (d / ".complete").write_text(version, encoding="utf-8")


SOURCE = {"choices": ("local", "opus-mt-en-vi"), "has_source": True}


def _page(qtbot, tmp_path, used=None, fetch=lambda url: MANIFEST, download=None, inputs=None, **kw):
    """The page as it is after its menu entry was chosen."""
    def fake_download(model_id, url, data_dir, progress=None):
        progress(5, 10)
        _installed(tmp_path, model_id, next(m["version"] for m in MANIFEST if m["id"] == model_id))

    page = ModelsPage(tmp_path, "https://hf/manifest.json", "opus-mt-en-vi",
                      lambda *choice: used.append(choice) if used is not None else None, fetch=fetch,
                      download=download or fake_download, background=False,
                      catalog_inputs=lambda: dict(inputs if inputs is not None else SOURCE), **kw)
    qtbot.addWidget(page)
    page.resize(728, 600)
    page.show()
    qtbot.waitExposed(page)
    page.refresh()
    qtbot.wait(20)  # laid out
    return page


def _lines(page):
    return [(row.name.text(), row.status.text()) for row in page.rows.values()]


def _answer(page, text):
    """The open question of the page: its text, after the button was pressed."""
    box = next(b for b in page.findChildren(QMessageBox) if b.isVisible())
    said = box.text()
    next(b for b in box.buttons() if b.text() == text).click()
    return said


OPUS, OTHER = ("local", "opus-mt-en-vi"), ("local", "screentrans-en-vi")


def test_every_translator_is_a_row_under_offline_or_online_with_its_own_use_button(qtbot, tmp_path):
    _installed(tmp_path, "opus-mt-en-vi", "1")
    page = _page(qtbot, tmp_path, inputs=_everything(("claude", "claude-haiku-5-5")))
    assert _lines(page) == [("opus-mt (nhanh)", "Đã tải"),
                            ("ScreenTrans", "Chưa tải · 80 MB"),
                            ("Tencent Hy-MT2-1.8B", "Chưa tải · 1,13 GB"),
                            ("Firefox Translations", "Đã tải"),
                            ("Gemini", "Chưa có khóa API"),
                            ("Claude", "Đã có khóa · Đang dùng")]
    headings = {w.text(): w.mapTo(page, QPoint(0, 0)).y() for w in page.findChildren(QLabel)
                if w.objectName() == "section"}
    tops = [row.mapTo(page, QPoint(0, 0)).y() for row in page.rows.values()]
    assert all(row.height() >= row.sizeHint().height() for row in page.rows.values())  # none is squeezed
    assert headings["Ngoại tuyến"] < tops[0] < tops[3] < headings["Trực tuyến"] < tops[4]
    for row in page.rows.values():
        assert row.use_button.isVisible() and row.use_button.accessibleName().endswith(f"ùng: {row.name.text()}")
    in_use = page.rows[("claude", "")].use_button
    assert in_use.text() == "Đang dùng" and not in_use.isEnabled()


def test_a_missing_model_is_downloaded_first_and_used_only_when_asked(qtbot, tmp_path):
    _installed(tmp_path, "opus-mt-en-vi", "1")
    used, told = [], []
    page = _page(qtbot, tmp_path, used, on_change=told.append)
    row = page.rows[OTHER]
    assert not row.use_button.isEnabled()  # not on this computer yet
    row.get_button.click()
    qtbot.waitUntil(lambda: row.status.text() == "Đã tải", timeout=3000)
    assert used == [] and row.use_button.isEnabled() and not row.get_button.isVisible()
    assert told == ["Đã tải ScreenTrans."]
    row.use_button.click()
    assert used == [OTHER]


def test_a_download_shows_how_far_it_is_and_the_page_can_be_left_meanwhile(qtbot, tmp_path):
    gate, half = threading.Event(), threading.Event()

    def slow(model_id, url, data_dir, progress=None):
        progress(5, 10)
        half.set()
        gate.wait(5)
        _installed(tmp_path, model_id, "2")

    page = _page(qtbot, tmp_path, download=slow)
    row = page.rows[OTHER]
    row.get_button.click()
    qtbot.waitUntil(lambda: row.progress.value() == 50, timeout=3000)
    assert row.progress.isVisible() and "50" in row.status.text()
    assert not page.rows[OPUS].get_button.isEnabled()  # one at a time
    page.hide()
    gate.set()
    qtbot.waitUntil(lambda: page.downloading() is None, timeout=3000)
    page.show()
    assert page.rows[OTHER] is row and row.status.text() == "Đã tải" and not row.progress.isVisible()


def test_the_default_model_can_be_used_before_it_is_downloaded(qtbot, tmp_path):
    used = []
    page = _page(qtbot, tmp_path, used, inputs=_everything(("claude", "")))
    page.rows[OPUS].use_button.click()  # the app downloads it when it is needed
    assert used == [OPUS]


def test_a_row_asked_for_before_the_lists_are_read_is_reached_when_it_comes(qtbot, tmp_path):
    _installed(tmp_path, "opus-mt-en-vi", "1")
    lists = [[], MANIFEST]
    page = _page(qtbot, tmp_path, fetch=lambda url: lists.pop(0))
    page.activateWindow()
    page.select(*OTHER)
    assert OTHER not in page.rows
    page.refresh()
    row = page.rows[OTHER]
    qtbot.waitUntil(lambda: page.window().focusWidget() is row.get_button)
    page.select("claude", "claude-haiku-5-5")  # unknown here: nothing happens
    page.select(*OPUS)
    qtbot.wait(20)
    assert page.rows[OPUS].first_button() is None  # in use already: only shown


def test_deleting_asks_and_names_the_games_that_use_the_model(qtbot, tmp_path):
    _installed(tmp_path, "opus-mt-en-vi", "1")
    _installed(tmp_path, "screentrans-en-vi", "2")
    told = []
    page = _page(qtbot, tmp_path, games_using=lambda model_id: ["Lantern Road"], on_change=told.append)
    assert not page.rows[OPUS].delete_button.isVisible()  # the app's default model stays
    page.rows[OTHER].delete_button.click()
    assert "Lantern Road" in _answer(page, "Không xóa") and page.rows[OTHER].status.text() == "Đã tải"
    page.rows[OTHER].delete_button.click()
    _answer(page, "Xóa")
    assert page.rows[OTHER].status.text().startswith("Chưa tải") and told == [""]  # still published


def test_a_model_that_cannot_be_deleted_is_told(qtbot, tmp_path, monkeypatch):
    _installed(tmp_path, "screentrans-en-vi", "2")
    page = _page(qtbot, tmp_path)
    monkeypatch.setattr("app.models.delete_model", lambda data_dir, model_id: None)  # in use: Windows keeps the files
    page.rows[OTHER].delete_button.click()
    _answer(page, "Xóa")
    assert "Chưa xóa được" in page.rows[OTHER].status.text()


def test_offline_the_models_on_this_computer_are_shown(qtbot, tmp_path):
    _installed(tmp_path, "opus-mt-en-vi", "1")
    _installed(tmp_path, "screentrans-en-vi", "2")
    online = []

    def fetch(url):
        if not online:
            raise ModelDownloadError("no network")
        return MANIFEST

    page = _page(qtbot, tmp_path, fetch=fetch)
    assert "Không đọc được danh sách model" in page.list_note.text() and page.again_button.isVisible()
    assert [model for _, model in page.rows] == ["opus-mt-en-vi", "screentrans-en-vi"]
    online.append(1)
    page.again_button.click()
    assert not page.again_button.isVisible() and page.rows[OTHER].name.text() == "ScreenTrans"


def test_a_failure_is_forgotten_once_the_version_came_from_elsewhere(qtbot, tmp_path):
    page, row = _failed_update(qtbot, tmp_path)
    _installed(tmp_path, "screentrans-en-vi", "2")  # another download of it, e.g. by the app
    page.update_catalog()
    assert row.status.text() == "Đã tải" and not row.get_button.isVisible()


def test_an_update_that_brought_nothing_is_not_told_as_done(qtbot, tmp_path):
    """ensure_model() gives the version on this computer when the list cannot be read."""
    _installed(tmp_path, "screentrans-en-vi", "1")
    told = []
    page = _page(qtbot, tmp_path, on_change=told.append,
                 download=lambda model_id, url, data_dir, progress=None: data_dir / "models" / model_id / "1")
    page.rows[OTHER].get_button.click()
    qtbot.waitUntil(lambda: bool(told), timeout=3000)
    assert "Chưa tải được bản mới" in told[0] and "Chưa tải được bản mới" in page.rows[OTHER].status.text()


def test_a_list_that_cannot_be_read_again_stays_as_it_was(qtbot, tmp_path):
    offline = set()

    def fetch(url, token=None):
        if url in offline:
            raise ModelDownloadError("no network")
        return PRIVATE if url == PRIVATE_URL else MANIFEST

    page = _private_page(qtbot, tmp_path, _Tokens("hf_read"))
    page.fetch, shown = fetch, _lines(page)
    offline |= {PRIVATE_URL, page.manifest_url}
    page.refresh()
    assert _lines(page) == shown and page.rows[SECRET].lock.isVisible() and page.again_button.isVisible()
    assert "lần trước" in page.list_note.text() and "chỉ hiện model đã có trên máy" not in page.list_note.text()
    offline.remove(page.manifest_url)
    page.refresh()
    assert _lines(page) == shown and "riêng tư" in page.list_note.text()
    page.repo_edit.setText("me/other")  # another repo: the old one's models are not its models
    offline.add("https://huggingface.co/me/other/resolve/main/manifest.json")
    page.save()
    assert SECRET not in page.rows and OTHER in page.rows


def test_a_failed_download_is_reported_in_its_row(qtbot, tmp_path):
    def broken(model_id, url, data_dir, progress=None):
        raise ModelDownloadError("SHA-256 mismatch")

    told = []
    page = _page(qtbot, tmp_path, download=broken, on_change=told.append)
    row = page.rows[OTHER]
    row.get_button.click()
    qtbot.waitUntil(lambda: "SHA-256" in row.status.text(), timeout=3000)
    assert row.get_button.isEnabled() and "SHA-256" in told[0]


def _failed_update(qtbot, tmp_path, used=None, **kw):
    """Version 1 is on this computer, version 2 is listed, and its download failed."""
    def broken(model_id, url, data_dir, progress=None):
        raise ModelDownloadError("no network")

    _installed(tmp_path, "screentrans-en-vi", "1")
    page = _page(qtbot, tmp_path, used, download=broken, **kw)
    row = page.rows[OTHER]
    row.get_button.click()
    qtbot.waitUntil(lambda: "no network" in row.status.text(), timeout=3000)
    return page, row


def test_a_failed_update_leaves_the_installed_version_usable(qtbot, tmp_path):
    used = []
    page, row = _failed_update(qtbot, tmp_path, used)
    assert row.get_button.isEnabled() and row.get_button.text() == "Cập nhật"
    row.use_button.click()
    assert used == [OTHER]


def test_a_deleted_model_is_no_longer_a_failed_one(qtbot, tmp_path):
    page, row = _failed_update(qtbot, tmp_path)
    row.delete_button.click()
    _answer(page, "Xóa")
    assert row.status.text() == "Chưa tải · 80 MB" and row.get_button.text() == "Tải về"


def test_a_model_added_from_a_folder_is_no_longer_a_failed_one(qtbot, tmp_path):
    src, used = tmp_path / "src" / "screentrans-en-vi", []
    src.mkdir(parents=True)
    (src / "model.bin").write_bytes(b"w")
    page, row = _failed_update(qtbot, tmp_path, used, pick_folder=lambda: str(src))
    page.import_button.click()
    assert "lỗi" not in row.status.text() and "no network" not in row.status.text()
    row.use_button.click()
    assert used == [OTHER]


def test_add_a_model_from_a_folder(qtbot, tmp_path):
    src = tmp_path / "src" / "my fine-tune"
    src.mkdir(parents=True)
    (src / "model.bin").write_bytes(b"w")
    folders = [str(src), str(tmp_path), ""]
    page = _page(qtbot, tmp_path / "data", fetch=lambda url: [], pick_folder=lambda: folders.pop(0))
    page.import_button.click()
    assert ("local", "my-fine-tune") in page.rows and "my-fine-tune" in page.import_note.text()
    assert (tmp_path / "data" / "models" / "my-fine-tune" / "local" / "model.bin").is_file()
    page.import_button.click()
    assert "model.bin" in page.import_note.text()  # what a folder needs
    page.import_button.click()  # cancelled


# ---- private model list ---------------------------------------------------------------------------------------
PRIVATE_URL = "https://huggingface.co/me/screentrans-models-private/resolve/main/manifest.json"
PRIVATE = [{"id": "screentrans-lantern-v2-3", "version": "20261125-0454", "label": "Lantern v2.3 (riêng tư)",
            "files": [{"size": 75_000_000}]}]


class _Tokens:
    def __init__(self, token=""):
        self.values = {"hf": token}

    def get(self, name):
        return self.values.get(name, "")

    def set(self, name, value):
        self.values[name] = value


def _private_page(qtbot, tmp_path, tokens, private=PRIVATE, private_error=None, downloads=None, fetches=None,
                  background=False, gate=None, save_repo=None):
    def fetch(url, token=None):
        (fetches if fetches is not None else []).append((url, token))
        if gate is not None:
            gate.wait(5)
        if url == PRIVATE_URL:
            assert token == tokens.get("hf")
            if private_error:
                raise private_error
            return private
        return MANIFEST

    def download(model_id, url, data_dir, progress=None, token=None):
        (downloads if downloads is not None else []).append((model_id, url, token))
        progress(1, 1)
        _installed(tmp_path, model_id, "1")

    _installed(tmp_path, "opus-mt-en-vi", "1")
    page = ModelsPage(tmp_path, "https://hf/manifest.json", "opus-mt-en-vi", lambda *choice: None, fetch=fetch,
                      download=download, token_store=tokens, private_repo="me/screentrans-models-private",
                      background=background, save_repo=save_repo)
    qtbot.addWidget(page)
    page.resize(728, 600)
    page.show()
    page.refresh()
    qtbot.wait(20)  # laid out
    return page


SECRET = ("local", "screentrans-lantern-v2-3")


def test_private_rows_marked_and_downloaded_with_token(qtbot, tmp_path):
    downloads = []
    page = _private_page(qtbot, tmp_path, _Tokens("hf_read"), downloads=downloads)
    row = page.rows[SECRET]
    assert row.name.text() == "Lantern v2.3 (riêng tư)" and row.lock.isVisible() and not page.rows[OPUS].lock.isVisible()
    row.get_button.click()
    qtbot.waitUntil(lambda: page.downloading() is None and bool(downloads), timeout=3000)
    assert downloads == [("screentrans-lantern-v2-3", PRIVATE_URL, "hf_read")]
    page.rows[OTHER].get_button.click()  # a public model: never the token
    qtbot.waitUntil(lambda: page.downloading() is None and len(downloads) == 2, timeout=3000)
    assert downloads[1] == ("screentrans-en-vi", "https://hf/manifest.json", None)


def test_private_list_error_keeps_public(qtbot, tmp_path):
    page = _private_page(qtbot, tmp_path, _Tokens("hf_read"), private_error=ModelDownloadError("HTTP Error 401 for hf_read"))
    assert list(page.rows)[:2] == [OPUS, OTHER]
    assert "Không đọc được danh sách riêng tư" in page.list_note.text() and "hf_read" not in page.list_note.text()


def test_public_wins_on_same_id(qtbot, tmp_path):
    clash = [{"id": "screentrans-en-vi", "version": "9", "label": "Fake", "files": [{"size": 1}]}]
    page = _private_page(qtbot, tmp_path, _Tokens("hf_read"), private=clash)
    assert _lines(page)[1] == ("ScreenTrans", "Chưa tải · 80 MB")


def test_token_saved_encrypted_and_never_shown(qtbot, tmp_path):
    tokens, repos = _Tokens(""), []
    page = _private_page(qtbot, tmp_path, tokens, save_repo=lambda repo: repos.append(repo) or True)
    assert page.token_edit.echoMode() == page.token_edit.EchoMode.Password and page.token_edit.text() == ""
    assert not page.unsaved() and not page.save_row.save_button.isEnabled()
    page.token_edit.setText("  hf_new\n")
    assert page.unsaved()
    page.save_row.save_button.click()
    assert tokens.values["hf"] == "hf_new" and page.token_edit.text() == "" and not page.unsaved()
    assert "đã lưu" in page.token_edit.placeholderText().lower() and repos == []
    assert SECRET in page.rows  # the private list appears at once
    page.token_delete.click()
    _answer(page, "Xóa token")
    assert tokens.values["hf"] == "" and SECRET not in page.rows
    page.repo_edit.setText("me/other")
    page.save_row.save_button.click()
    assert repos == ["me/other"] and not page.unsaved()


def test_a_token_that_cannot_be_saved_stays_and_is_told(qtbot, tmp_path):
    tokens = _Tokens("")
    page = _private_page(qtbot, tmp_path, tokens, save_repo=lambda repo: False)

    def refuse(name, value):
        raise PermissionError("held")

    tokens.set = refuse
    page.token_edit.setText("hf_new")
    page.save_row.save_button.click()
    assert page.token_edit.text() == "hf_new" and "Không lưu được" in page.save_row.note.text()
    page.token_edit.clear()
    page.repo_edit.setText("me/other")
    assert page.save() is False and page.unsaved() and page.repo_edit.text() == "me/other"


def test_quitting_asks_about_a_typed_token(qtbot, tmp_path):
    tokens, gone = _Tokens(""), []
    page = _private_page(qtbot, tmp_path, tokens)
    page.token_edit.setText("hf_new")
    page.leave_for(lambda: gone.append(1))
    assert gone == [] and "hf_new" not in _answer(page, "Ở lại")
    page.leave_for(lambda: gone.append(1))
    _answer(page, "Lưu")
    assert gone == [1] and tokens.values["hf"] == "hf_new"


def test_no_token_no_private_request(qtbot, tmp_path):
    fetches = []
    _private_page(qtbot, tmp_path, _Tokens(""), fetches=fetches)
    assert [u for u, _ in fetches] == ["https://hf/manifest.json"]


def test_lists_load_in_the_background(qtbot, tmp_path):
    """Reading the lists never freezes the window (2 x 30 s timeouts when offline)."""
    gate = threading.Event()
    page = _private_page(qtbot, tmp_path, _Tokens("hf_read"), background=True, gate=gate)
    assert "Đang đọc" in page.list_note.text()  # refresh() returned while the lists are still loading
    assert OPUS in page.rows  # what is on this computer meanwhile
    gate.set()
    qtbot.waitUntil(lambda: SECRET in page.rows, timeout=5000)


def test_download_uses_the_repo_the_list_came_from(qtbot, tmp_path):
    downloads = []
    page = _private_page(qtbot, tmp_path, _Tokens("hf_read"), downloads=downloads)
    page.repo_edit.setText("someone/else")  # edited, not saved
    page.rows[SECRET].get_button.click()
    qtbot.waitUntil(lambda: bool(downloads) and page.downloading() is None, timeout=3000)
    assert downloads[0][1] == PRIVATE_URL
    page.refresh()  # nor is the list read from it before it is saved
    assert SECRET in page.rows


# ---- one list: Marian models, Hy-MT / Firefox and the cloud translators ------------------------------------------
def _everything(choices=SOURCE["choices"], has_source=True):
    from app.translate.catalog import OfflineProvider, OnlineProvider

    return {"offline": [OfflineProvider("hy-mt", "Tencent Hy-MT2-1.8B", False, 1_130_000_000),
                        OfflineProvider("firefox", "Firefox Translations", True, 0)],
            "online": [OnlineProvider("gemini", "Gemini", False, False, False),
                       OnlineProvider("claude", "Claude", True, False, False)],
            "downloading": {}, "failed": set(), "choices": choices, "has_source": has_source}


def test_other_downloads_and_the_keys_belong_to_the_app(qtbot, tmp_path):
    downloads, configured = [], []
    page = _page(qtbot, tmp_path, inputs=_everything(), on_download=lambda *a: downloads.append(a),
                 on_configure=configured.append)
    hy_mt, gemini = page.rows[("hy-mt", "")], page.rows[("gemini", "")]
    assert not hy_mt.configure_button.isVisible()
    hy_mt.get_button.click()
    assert downloads == [("hy-mt", "")]
    assert not gemini.get_button.isVisible() and not gemini.delete_button.isVisible()
    gemini.configure_button.click()
    assert configured == ["gemini"]


def test_nothing_can_be_used_without_a_source(qtbot, tmp_path):
    _installed(tmp_path, "opus-mt-en-vi", "1")
    page = _page(qtbot, tmp_path, inputs=_everything(choices=None, has_source=False))
    assert not any(row.use_button.isEnabled() for row in page.rows.values())
    assert "Chọn nguồn chụp" in page.game_line.text()


def test_the_page_names_the_game_it_chooses_for(qtbot, tmp_path):
    page = _page(qtbot, tmp_path, inputs={**_everything(), "game": "Lantern Road"})
    assert "Lantern Road" in page.game_line.text()


def test_a_hidden_page_waits_until_it_is_shown(qtbot, tmp_path):
    inputs = _everything()
    page = _page(qtbot, tmp_path, inputs=inputs)
    page.hide()
    inputs["choices"] = ("claude", "")
    asked = []
    page._inputs = lambda: asked.append(1) or dict(inputs)
    page.update_catalog()
    assert asked == []
    page.show()
    assert page.rows[("claude", "")].use_button.text() == "Đang dùng"
