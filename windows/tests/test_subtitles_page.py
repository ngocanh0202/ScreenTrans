"""The subtitles page: this game's subtitles (import / remove), the Hugging Face list (download), upload."""
from PySide6.QtWidgets import QMessageBox

from app.gui.subtitles_page import SubtitlesPage
from app.subtitles import Entry, SubtitleFile, dumps
from app.subtitles.hub import HubError, Listing

FILE = SubtitleFile("Lantern Road", "lantern.exe", "2.3.0", [Entry("Hello there.", "Xin chào.")])
LISTING = Listing("lantern.exe/2.3.0", "Lantern Road", "lantern.exe", "2.3.0",
                  "files/lantern.exe/2.3.0.json.gz", 350_000, 340, "ab", "2026-12-22")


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


def make(qtbot, current=None, game="lantern.exe", hub=None, tokens=None, pick=None, attach=None, run=_now):
    """The page as it is after its menu entry was chosen."""
    attached, removed, repos = [], [], []
    page = SubtitlesPage(on_attach=attach or (lambda game, f: attached.append((game, f))), on_remove=removed.append,
                         hub=hub or FakeHub(), token_store=tokens or Tokens(),
                         save_repo=lambda repo: repos.append(repo) or True, pick_file=pick or (lambda: ""), run=run)
    qtbot.addWidget(page)
    page.show_game(game, "Lantern Road", current)
    page.resize(728, 600)
    page.show()
    page.refresh_list()
    return page, attached, removed, repos


def _answer(page, text):
    box = next(b for b in page.findChildren(QMessageBox) if b.isVisible())
    assert [b.text() for b in box.buttons() if b.text() == "Lưu"] == []  # nothing here is saved by itself
    next(b for b in box.buttons() if b.text() == text).click()


def test_shows_this_games_subtitles_and_removes_them(qtbot):
    page, _, removed, _ = make(qtbot, FILE)
    assert page.game_line.text() == "Game: Lantern Road"
    assert page.current_label.text() == "Lantern Road · 2.3.0 · 1 đoạn" and not page.empty.isVisible()
    page.remove_button.click()
    _answer_delete(page)
    assert removed == ["lantern.exe"] and page.empty.isVisible() and not page.remove_button.isVisible()


def _answer_delete(page):
    box = next(b for b in page.findChildren(QMessageBox) if b.isVisible())
    next(b for b in box.buttons() if b.text() == "Bỏ phụ đề").click()


def test_a_game_without_subtitles_says_what_to_do(qtbot):
    asked = []
    page, *_ = make(qtbot, pick=lambda: asked.append(1) or "")
    assert page.empty.isVisible() and not page.current_label.isVisible()
    assert page.empty.title.text() == "Game này chưa có phụ đề."
    assert page.empty.text.text() == "Nhập file hoặc tải từ danh sách."
    page.empty.button.click()
    assert asked == [1]


def test_import_from_a_file(qtbot, tmp_path):
    path = tmp_path / "subs.json"
    path.write_text(dumps(FILE), encoding="utf-8")
    page, attached, _, _ = make(qtbot, pick=lambda: str(path))
    page.empty.button.click()
    assert [(g, f.title, f.version, f.entries) for g, f in attached] == [
        ("lantern.exe", FILE.title, FILE.version, FILE.entries)]
    assert "1 đoạn" in page.current_label.text() and not page.empty.isVisible()
    path.write_text("{broken", encoding="utf-8")
    page.import_button.click()
    assert len(attached) == 1 and "không đọc được" in page.note.text()


def test_the_hugging_face_list_shows_name_version_and_size_and_downloads(qtbot):
    hub = FakeHub()
    page, attached, _, _ = make(qtbot, hub=hub)
    item = page.listing.item(0).text()
    assert "Lantern Road · 2.3.0" in item and "342 KB" in item and "340 đoạn" in item
    page.listing.setCurrentRow(0)
    page.download_button.click()
    assert attached == [("lantern.exe", FILE)] and ("download", LISTING.id, hub.DEFAULT_REPO) in hub.calls


def test_the_network_waits_until_the_page_is_opened(qtbot):
    hub = FakeHub()
    SubtitlesPage(on_attach=lambda *a: None, on_remove=lambda g: None, hub=hub, run=_now)
    assert hub.calls == []


def test_a_list_error_is_shown_at_the_list(qtbot):
    page, *_ = make(qtbot, hub=FakeHub(fail="Không kết nối được Hugging Face."))
    assert not page.listing.isVisible() and "Không kết nối" in page.list_note.text()
    page, *_ = make(qtbot, hub=FakeHub(listings=()))
    assert not page.listing.isVisible() and "Chưa có phụ đề nào" in page.list_note.text()


def test_a_late_download_goes_to_the_game_it_was_asked_for(qtbot):
    pending = []
    page, attached, _, _ = make(qtbot, run=lambda work, done: pending.append((work, done)))

    def finish():
        work, done = pending.pop(0)
        done(work(), None)

    finish()  # the list
    page.download_button.click()
    page.show_game("harbor.exe", "Harbor", None)  # the user went on to another game meanwhile
    finish()
    assert attached == [("lantern.exe", FILE)] and page.empty.isVisible()
    assert "Lantern Road" in page.list_note.text()  # said, but not as this game's subtitles


def test_subtitles_that_cannot_be_written_are_told(qtbot, tmp_path):
    def refuse(game, f=None):
        raise PermissionError("held")

    page, *_ = make(qtbot, FILE, attach=refuse)
    page.download_button.click()
    assert "Không lưu được" in page.list_note.text()
    page._on_remove = refuse
    page.remove_button.click()
    _answer_delete(page)
    assert "Không xóa được" in page.note.text() and page.current_label.isVisible()


def test_without_a_game_the_file_names_its_game(qtbot, tmp_path):
    from app.subtitles import SubtitleError

    path = tmp_path / "subs.json"
    path.write_text(dumps(FILE), encoding="utf-8")
    page, attached, _, _ = make(qtbot, game="", pick=lambda: str(path))
    assert "game.exe" in page.game_line.text() and page.download_button.isEnabled()
    page.empty.button.click()
    assert [(g, f.exe) for g, f in attached] == [("", FILE.exe)]
    assert not page.remove_button.isVisible()  # removing is done from that game's page

    def refuse(game, f):
        raise SubtitleError("File không ghi game.exe: chọn game (nguồn chụp) trước.")

    page._on_attach = refuse
    page.listing.setCurrentRow(0)
    page.download_button.click()
    assert "chọn game" in page.list_note.text()


def test_upload_saves_the_token_and_the_repo(qtbot):
    hub, tokens = FakeHub(), Tokens()
    page, _, _, repos = make(qtbot, FILE, hub=hub, tokens=tokens)
    assert page.title_edit.text() == "Lantern Road" and page.version_edit.text() == "2.3.0"
    page.repo_edit.setText("me/subs")
    page.token_edit.setText("hf_secret")
    page.version_edit.setText("2.4")
    page.upload_button.click()
    assert ("upload", "Lantern Road", "2.4", "me/subs", "hf_secret") in hub.calls
    assert tokens.get("hf_write") == "hf_secret" and repos == ["me/subs"]
    assert page.token_edit.text() == "" and not page.unsaved()
    assert "Đã tải lên" in page.upload_note.text() and ("index", "me/subs") in hub.calls  # the list is read again


def test_an_upload_tells_that_its_repo_could_not_be_saved(qtbot):
    page, *_ = make(qtbot, FILE, tokens=Tokens("saved"))
    page._save_repo = lambda repo: False
    page.repo_edit.setText("me/subs")
    page.upload_button.click()
    assert "Đã tải lên" in page.upload_note.text() and "Không lưu được tên kho" in page.upload_note.text()
    assert page.unsaved() and page.repo_edit.text() == "me/subs"


def test_upload_needs_a_file_and_a_token(qtbot):
    page, *_ = make(qtbot)
    assert not page.upload_button.isEnabled()  # nothing to upload
    hub = FakeHub()
    page, *_ = make(qtbot, FILE, hub=hub)
    page.upload_button.click()
    assert not any(c[0] == "upload" for c in hub.calls) and "token" in page.upload_note.text()
    page, *_ = make(qtbot, FILE, hub=hub, tokens=Tokens("saved"))
    assert "đã lưu" in page.token_edit.placeholderText().lower()
    page.upload_button.click()
    assert hub.calls[-2][0] == "upload" and hub.calls[-2][-1] == "saved"


def test_a_token_that_cannot_be_saved_stops_the_upload(qtbot):
    hub, tokens = FakeHub(), Tokens()

    def refuse(name, value):
        raise PermissionError("held")

    tokens.set = refuse
    page, *_ = make(qtbot, FILE, hub=hub, tokens=tokens)
    page.token_edit.setText("hf_secret")
    page.upload_button.click()
    assert not any(c[0] == "upload" for c in hub.calls) and page.token_edit.text() == "hf_secret"
    assert "Không lưu được token" in page.upload_note.text()


def test_what_is_typed_for_the_upload_is_not_lost_without_a_question(qtbot):
    page, *_ = make(qtbot, FILE)
    done = []
    page.leave_game(lambda: done.append("game"))
    page.leave_for(lambda: done.append("quit"))
    assert done == ["game", "quit"]
    page.token_edit.setText("hf_secret")
    page.leave_game(lambda: done.append("token is for every game"))
    page.leave_for(lambda: done.append("quit again"))
    _answer(page, "Ở lại")
    assert len(done) == 3 and page.token_edit.text() == "hf_secret"
    page.version_edit.setText("2.4")
    page.leave_game(lambda: done.append("other"))
    _answer(page, "Bỏ thay đổi")
    assert done[-1] == "other" and page.version_edit.text() == "2.3.0"
