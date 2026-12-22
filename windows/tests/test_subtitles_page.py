"""The Phụ đề page: this game's subtitles (import / remove), the Hugging Face list (download), upload."""
from app.gui.subtitles_page import SubtitlesPage
from app.subtitles import Entry, SubtitleFile, dumps
from app.subtitles.hub import HubError, Listing

FILE = SubtitleFile("Reverse: 1999", "reverse1999.exe", "2.3.0", [Entry("Hello there.", "Xin chào.")])
LISTING = Listing("reverse1999.exe/2.3.0", "Reverse: 1999", "reverse1999.exe", "2.3.0",
                  "files/reverse1999.exe/2.3.0.json.gz", 350_000, 340, "ab", "2026-12-22")


class FakeHub:
    DEFAULT_REPO = "anhbui02/screentrans-subtitles"

    def __init__(self, listings=(LISTING,), fail=None):
        self.listings = list(listings)
        self.fail = fail
        self.calls = []

    def fetch_index(self, repo):
        self.calls.append(("index", repo))
        if self.fail:
            raise HubError(self.fail)
        return self.listings

    def download(self, listing, repo):
        self.calls.append(("download", listing.id, repo))
        return FILE

    def upload(self, f, repo, token):
        self.calls.append(("upload", f.title, f.version, repo, token))
        return LISTING


class Tokens:
    def __init__(self, saved=""):
        self.values = {"hf_write": saved} if saved else {}

    def get(self, name):
        return self.values.get(name, "")

    def set(self, name, value):
        self.values[name] = value


def _now(work, done):  # the background runner, synchronous in tests
    try:
        result = work()
    except Exception as e:  # noqa: BLE001
        done(None, e)
    else:
        done(result, None)


def make(qtbot, current=None, can_attach=True, hub=None, tokens=None, pick=None):
    attached, removed, repos = [], [], []
    page = SubtitlesPage("Reverse: 1999", current, can_attach=can_attach, on_attach=attached.append,
                         on_remove=lambda: removed.append(1), hub=hub or FakeHub(), token_store=tokens or Tokens(),
                         save_repo=repos.append, pick_file=pick or (lambda: ""), run=_now)
    qtbot.addWidget(page)
    return page, attached, removed, repos


def test_shows_this_games_subtitles_and_removes_them(qtbot):
    page, _, removed, _ = make(qtbot, FILE)
    assert page.current_label.text() == "Reverse: 1999 · 2.3.0 · 1 đoạn"
    page.remove_button.click()
    assert removed == [1] and "Chưa có" in page.current_label.text() and not page.remove_button.isEnabled()


def test_import_from_a_file(qtbot, tmp_path):
    path = tmp_path / "subs.json"
    path.write_text(dumps(FILE), encoding="utf-8")
    page, attached, _, _ = make(qtbot, pick=lambda: str(path))
    page.import_button.click()
    assert [(f.title, f.version, f.entries) for f in attached] == [(FILE.title, FILE.version, FILE.entries)]
    assert "1 đoạn" in page.current_label.text()
    path.write_text("{broken", encoding="utf-8")
    page.import_button.click()
    assert len(attached) == 1 and "không đọc được" in page.note.text()


def test_the_hugging_face_list_shows_name_version_and_size_and_downloads(qtbot):
    hub = FakeHub()
    page, attached, _, _ = make(qtbot, hub=hub)
    item = page.listing.item(0).text()
    assert "Reverse: 1999 · 2.3.0" in item and "342 KB" in item and "340 đoạn" in item
    page.listing.setCurrentRow(0)
    page.download_button.click()
    assert attached == [FILE] and ("download", LISTING.id, hub.DEFAULT_REPO) in hub.calls


def test_a_list_error_is_shown(qtbot):
    page, *_ = make(qtbot, hub=FakeHub(fail="Không kết nối được Hugging Face."))
    assert page.listing.count() == 0 and "Không kết nối" in page.note.text()


def test_without_a_game_the_file_names_its_game(qtbot, tmp_path):
    from app.subtitles import SubtitleError

    path = tmp_path / "subs.json"
    path.write_text(dumps(FILE), encoding="utf-8")
    page, attached, _, _ = make(qtbot, can_attach=False, pick=lambda: str(path))
    assert page.import_button.isEnabled() and page.download_button.isEnabled()
    assert "game.exe" in page.current_label.text()
    page.import_button.click()
    assert [f.exe for f in attached] == [FILE.exe] and not page.remove_button.isEnabled()  # removing is done from that game's page

    def refuse(f):
        raise SubtitleError("File không ghi game.exe: chọn game (nguồn chụp) trước.")

    page._on_attach = refuse
    page.listing.setCurrentRow(0)
    page.download_button.click()
    assert "chọn game" in page.note.text()


def test_upload_saves_the_token_and_the_repo(qtbot):
    hub, tokens = FakeHub(), Tokens()
    page, _, _, repos = make(qtbot, FILE, hub=hub, tokens=tokens)
    assert page.title_edit.text() == "Reverse: 1999" and page.version_edit.text() == "2.3.0"
    page.repo_edit.setText("me/subs")
    page.token_edit.setText("hf_secret")
    page.version_edit.setText("2.4")
    page.upload_button.click()
    assert ("upload", "Reverse: 1999", "2.4", "me/subs", "hf_secret") in hub.calls
    assert tokens.get("hf_write") == "hf_secret" and repos == ["me/subs"]
    assert "Đã tải lên" in page.note.text() and ("index", "me/subs") in hub.calls  # the list is read again


def test_upload_needs_a_file_and_a_token(qtbot):
    page, *_ = make(qtbot)
    assert not page.upload_button.isEnabled()  # nothing to upload
    hub = FakeHub()
    page, *_ = make(qtbot, FILE, hub=hub)
    page.upload_button.click()
    assert not any(c[0] == "upload" for c in hub.calls) and "token" in page.note.text()
    page, *_ = make(qtbot, FILE, hub=hub, tokens=Tokens("saved"))
    assert "đã lưu" in page.token_edit.placeholderText()
    page.upload_button.click()
    assert hub.calls[-2][0] == "upload" and hub.calls[-2][-1] == "saved"


def test_the_upload_note_stays_after_the_list_is_read_again(qtbot):
    pending = []
    page = SubtitlesPage("Reverse: 1999", FILE, can_attach=True, on_attach=lambda f: None, on_remove=lambda: None,
                         hub=FakeHub(), token_store=Tokens("hf_secret"), save_repo=lambda r: None,
                         run=lambda work, done: pending.append((work, done)))  # finishes later, as a thread would
    qtbot.addWidget(page)
    page.upload_button.click()
    while pending:
        work, done = pending.pop(0)
        done(work(), None)
    assert "Đã tải lên" in page.note.text() and page.listing.count() == 1
