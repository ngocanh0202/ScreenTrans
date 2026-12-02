"""Settings → Quản lý model (Windows)."""
from app.gui.models_dialog import ModelsDialog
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


def _dialog(qtbot, tmp_path, used, fetch=lambda url: MANIFEST, download=None, pick=None):
    def fake_download(model_id, url, data_dir, progress=None):
        progress(5, 10)
        _installed(tmp_path, model_id, next(m["version"] for m in MANIFEST if m["id"] == model_id))

    d = ModelsDialog(tmp_path, "https://hf/manifest.json", "opus-mt-en-vi", used.append, fetch=fetch,
                     download=download or fake_download, pick_folder=pick, background=False)
    qtbot.addWidget(d)
    return d


def test_rows_show_status_and_the_active_model(qtbot, tmp_path):
    _installed(tmp_path, "opus-mt-en-vi", "1")
    d = _dialog(qtbot, tmp_path, [])
    assert [(r.id, r.status, r.active) for r in d.rows] == [("opus-mt-en-vi", "installed", True),
                                                            ("screentrans-en-vi", "missing", False)]
    assert "đang dùng" in d.table.item(0, 0).text() and d.table.item(1, 3).text() == "80 MB"
    d.table.selectRow(0)
    assert not d.delete_button.isEnabled() and not d.use_button.isEnabled()  # the model in use stays


def test_use_a_missing_model_downloads_it_then_switches(qtbot, tmp_path):
    _installed(tmp_path, "opus-mt-en-vi", "1")
    used = []
    d = _dialog(qtbot, tmp_path, used)
    d.table.selectRow(1)
    d.use_selected()
    qtbot.waitUntil(lambda: used == ["screentrans-en-vi"], timeout=3000)
    assert d.rows[1].status == "installed" and d.rows[1].active


def test_delete_and_offline(qtbot, tmp_path):
    _installed(tmp_path, "opus-mt-en-vi", "1")
    _installed(tmp_path, "screentrans-en-vi", "2")

    def offline(url):
        raise ModelDownloadError("no network")

    d = _dialog(qtbot, tmp_path, [], fetch=offline)
    assert "Không đọc được" in d.note.text() and [r.id for r in d.rows] == ["opus-mt-en-vi", "screentrans-en-vi"]
    d.table.selectRow(1)
    d.delete_selected()
    assert [r.id for r in d.rows] == ["opus-mt-en-vi"]


def test_a_failed_download_is_reported(qtbot, tmp_path):
    def broken(model_id, url, data_dir, progress=None):
        raise ModelDownloadError("SHA-256 mismatch")

    d = _dialog(qtbot, tmp_path, [], download=broken)
    d.table.selectRow(1)
    d.download_selected()
    qtbot.waitUntil(lambda: "SHA-256" in d.note.text(), timeout=3000)
    assert d.get_button.isEnabled()


def test_add_a_model_from_a_folder(qtbot, tmp_path):
    src = tmp_path / "src" / "my fine-tune"
    src.mkdir(parents=True)
    (src / "model.bin").write_bytes(b"w")
    data = tmp_path / "data"
    used = []
    d = ModelsDialog(data, "u", "opus-mt-en-vi", used.append, fetch=lambda url: [], pick_folder=lambda: str(src))
    qtbot.addWidget(d)
    d.import_folder()
    assert [r.id for r in d.rows] == ["my-fine-tune"] and (data / "models" / "my-fine-tune" / "local" / "model.bin").is_file()


def test_the_window_does_not_close_while_downloading(qtbot, tmp_path):
    import threading

    gate = threading.Event()

    def slow(model_id, url, data_dir, progress=None):
        gate.wait(5)
        raise ModelDownloadError("stopped")

    d = _dialog(qtbot, tmp_path, [], download=slow)
    d.show()
    d.table.selectRow(1)
    d.download_selected()
    d.accept()
    assert d.isVisible() and "chờ tải xong" in d.note.text()
    gate.set()
    qtbot.waitUntil(lambda: d._busy is None, timeout=3000)
    d.accept()
    assert not d.isVisible()


# ---- private model list ---------------------------------------------------------------------------------------
PRIVATE_URL = "https://huggingface.co/me/screentrans-models-private/resolve/main/manifest.json"
PRIVATE = [{"id": "screentrans-reverse1999-v2-3", "version": "20261125-0454", "label": "Reverse1999 v2.3 (riêng tư)",
            "files": [{"size": 75_000_000}]}]


class _Tokens:
    def __init__(self, token=""):
        self.values = {"hf": token}

    def get(self, name):
        return self.values.get(name, "")

    def set(self, name, value):
        self.values[name] = value


def _private_dialog(qtbot, tmp_path, tokens, private=PRIVATE, private_error=None, downloads=None, fetches=None,
                    background=False, gate=None):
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
    d = ModelsDialog(tmp_path, "https://hf/manifest.json", "opus-mt-en-vi", [].append, fetch=fetch, download=download,
                     token_store=tokens, private_repo="me/screentrans-models-private", background=background)
    qtbot.addWidget(d)
    return d


def test_private_rows_marked_and_downloaded_with_token(qtbot, tmp_path):
    downloads = []
    d = _private_dialog(qtbot, tmp_path, _Tokens("hf_read"), downloads=downloads)
    labels = [d.table.item(i, 0).text() for i in range(d.table.rowCount())]
    row = [r.id for r in d.rows].index("screentrans-reverse1999-v2-3")
    assert labels[row] == "Reverse1999 v2.3 (riêng tư)"
    assert not d.table.item(row, 0).icon().isNull()  # private rows carry a lock icon, not an emoji
    d.table.selectRow(row)
    d.download_selected()
    qtbot.waitUntil(lambda: bool(downloads), timeout=3000)
    assert downloads == [("screentrans-reverse1999-v2-3", PRIVATE_URL, "hf_read")]
    qtbot.waitUntil(lambda: d._busy is None, timeout=3000)
    d.table.selectRow([r.id for r in d.rows].index("screentrans-en-vi"))
    d.download_selected()  # a public model: never the token
    qtbot.waitUntil(lambda: len(downloads) == 2, timeout=3000)
    assert downloads[1] == ("screentrans-en-vi", "https://hf/manifest.json", None)


def test_private_list_error_keeps_public(qtbot, tmp_path):
    d = _private_dialog(qtbot, tmp_path, _Tokens("hf_read"),
                        private_error=ModelDownloadError("HTTP Error 401 for hf_read"))
    assert [r.id for r in d.rows][:2] == ["opus-mt-en-vi", "screentrans-en-vi"]
    assert "Không đọc được danh sách riêng tư" in d.note.text() and "hf_read" not in d.note.text()


def test_public_wins_on_same_id(qtbot, tmp_path):
    clash = [{"id": "screentrans-en-vi", "version": "9", "label": "Fake", "files": [{"size": 1}]}]
    d = _private_dialog(qtbot, tmp_path, _Tokens("hf_read"), private=clash)
    row = next(r for r in d.rows if r.id == "screentrans-en-vi")
    assert row.label == "ScreenTrans" and row.latest == "2"


def test_token_saved_encrypted_and_never_shown(qtbot, tmp_path):
    tokens = _Tokens("")
    d = _private_dialog(qtbot, tmp_path, tokens)
    assert d.token_edit.echoMode() == d.token_edit.EchoMode.Password and d.token_edit.text() == ""
    d.token_edit.setText("  hf_new\n")
    d.token_save.click()
    assert tokens.values["hf"] == "hf_new" and d.token_edit.text() == ""
    assert "đã lưu" in d.token_edit.placeholderText()
    assert "screentrans-reverse1999-v2-3" in d._private_ids  # the private list appears at once
    d.token_delete.click()
    assert tokens.values["hf"] == "" and "screentrans-reverse1999-v2-3" not in d._private_ids


def test_no_token_no_private_request(qtbot, tmp_path):
    fetches = []
    _private_dialog(qtbot, tmp_path, _Tokens(""), fetches=fetches)
    assert [u for u, _ in fetches] == ["https://hf/manifest.json"]


def test_lists_load_in_the_background(qtbot, tmp_path):
    """Reading the lists never freezes the window (2 x 30 s timeouts when offline)."""
    import threading

    gate = threading.Event()
    d = _private_dialog(qtbot, tmp_path, _Tokens("hf_read"), background=True, gate=gate)
    assert "Đang đọc" in d.note.text()  # the constructor returned while the lists are still loading
    gate.set()
    qtbot.waitUntil(lambda: "screentrans-reverse1999-v2-3" in d._private_ids, timeout=5000)


def test_download_uses_the_repo_the_list_came_from(qtbot, tmp_path):
    downloads = []
    d = _private_dialog(qtbot, tmp_path, _Tokens("hf_read"), downloads=downloads)
    d.repo_edit.setText("someone/else")  # edited, not saved
    d.table.selectRow([r.id for r in d.rows].index("screentrans-reverse1999-v2-3"))
    d.download_selected()
    qtbot.waitUntil(lambda: bool(downloads), timeout=3000)
    assert downloads[0][1] == PRIVATE_URL
