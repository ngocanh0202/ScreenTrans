"""Protocol and geometry checks for the out-of-process Windows capture backend."""

from io import BytesIO
import os
import subprocess
import sys
import threading
from time import monotonic, sleep

import pytest
from PIL import Image

from app.screen_session import NormalizedRegion, ScreenSession
from app.wgc_capture import CaptureFrame, ProtocolError, read_message, write_message


def test_protocol_round_trips_metadata_and_separate_pixels():
    stream = BytesIO()
    pixels = bytes([8, 9, 10, 255]) * 2
    write_message(stream, {"id": 7, "status": "ready"}, pixels)
    stream.seek(0)
    header, body = read_message(stream)
    assert header["id"] == 7 and header["status"] == "ready"
    assert body == pixels


def test_protocol_rejects_invalid_and_truncated_lengths():
    with pytest.raises(ProtocolError):
        read_message(BytesIO(b"\xff\xff\xff\xff"))
    stream = BytesIO()
    write_message(stream, {"id": 1}, b"pixels")
    with pytest.raises(ProtocolError):
        read_message(BytesIO(stream.getvalue()[:-1]))


def test_bgra_stride_and_scaled_region_map_to_original_content():
    row = bytes([30, 20, 10, 255, 60, 50, 40, 255, 0, 0, 0, 0])
    frame = CaptureFrame.decode({"id": 1, "source_id": "source", "geometry_revision": 2,
                                 "bounds": [-300, 60, 2, 1], "timestamp": 7.0, "stride": 12}, row)
    assert frame.image.getpixel((1, 0)) == (40, 50, 60)
    region = NormalizedRegion(0.5, 0, 1, 1)
    assert region.pixels(2, 1) == (1, 0, 1, 1)
    assert region.pixels(100, 80) == (50, 0, 50, 80)
    with pytest.raises(ProtocolError):
        CaptureFrame.decode({"id": 1, "source_id": "source", "geometry_revision": 2,
                             "bounds": [0, 0, 2, 1], "timestamp": 7.0, "stride": 7}, row)


def test_ticket_rejects_late_result_after_geometry_or_provider_changes():
    session = ScreenSession(2, "a", "region", "live", "default", "windows", "local", "v1")
    ticket = session.issue(1)
    assert session.accepts(ticket, 1)
    session.geometry_revision += 1
    assert not session.accepts(ticket, 1)
    ticket = session.issue(2)
    session.provider = "firefox"
    assert not session.accepts(ticket, 2)


def test_source_filter_and_preview_follow_the_selected_window(qtbot):
    from app.gui.source_picker import SourcePicker
    from app.screen_session import CaptureSource

    monitor = CaptureSource("m", "monitor", "Màn hình 1", (0, 0, 1920, 1080))
    mail = CaptureSource("w", "window", "Mail", (40, 60, 640, 480))
    picker = SourcePicker()
    qtbot.addWidget(picker)
    picker.show()
    picker.set_sources([monitor, mail])
    picker.source_filter.setCurrentIndex(picker.source_filter.findData("window"))
    assert picker.sources.item(0).isHidden()
    with qtbot.waitSignal(picker.preview_requested, check_params_cb=lambda source: source == mail):
        picker.sources.setCurrentRow(1)
    picker.show_preview(monitor, Image.new("RGB", (200, 100), "red"))
    assert picker.preview_image.pixmap().isNull()
    picker.show_preview(mail, Image.new("RGB", (200, 100), "blue"))
    assert picker.preview_image.pixmap().toImage().pixelColor(30, 30).name() == "#0000ff"


def test_fullscreen_region_selection_maps_back_to_the_source(qtbot):
    from PySide6.QtCore import QPoint, Qt
    from app.gui.source_picker import RegionPicker

    frame = CaptureFrame("w", 1, (40, 60, 320, 200), 1, Image.new("RGB", (320, 200)))
    picker = RegionPicker(frame)
    qtbot.addWidget(picker)
    picker.open_fullscreen()
    assert picker.isFullScreen()
    area = picker.surface._image_rect()
    start = area.topLeft() + QPoint(area.width() // 4, area.height() // 4)
    end = area.topLeft() + QPoint(area.width() * 3 // 4 - 1, area.height() * 3 // 4 - 1)
    qtbot.mousePress(picker.surface, Qt.LeftButton, pos=start)
    qtbot.mouseRelease(picker.surface, Qt.LeftButton, pos=end)
    with qtbot.waitSignal(picker.accepted):
        qtbot.keyClick(picker.confirm, Qt.Key_Return)
    assert picker.region.pixels(320, 200) == pytest.approx((80, 50, 160, 100), abs=1)


@pytest.mark.local
@pytest.mark.skipif(sys.platform != "win32", reason="requires the Windows desktop")
def test_native_captures_exact_window_even_when_occluded():
    from app.process_lifecycle import HelperProcesses
    from app.wgc_capture import CaptureError, WindowsCaptureBackend

    script = """
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget
app = QApplication([])
windows = []
for name, color in [('A', 'red'), ('B', 'blue')]:
    window = QWidget()
    window.setWindowTitle('ScreenTrans WGC Fixture ' + name)
    window.setGeometry(80, 80, 280, 200)
    window.setStyleSheet('background: ' + color)
    window.show()
    windows.append(window)
windows[-1].raise_()
QTimer.singleShot(10000, app.quit)
app.exec()
"""
    env = {**os.environ, "QT_QPA_PLATFORM": "windows"}
    with subprocess.Popen([sys.executable, "-c", script], env=env) as fixture:
        helpers = HelperProcesses()
        backend = WindowsCaptureBackend(helpers)
        try:
            candidates = {}
            deadline = monotonic() + 4
            while monotonic() < deadline and len(candidates) < 2:
                candidates = {s.label.split("  ·", 1)[0][-1]: s for s in backend.list_sources()
                              if s.label.startswith("ScreenTrans WGC Fixture ")}
                if len(candidates) < 2:
                    sleep(0.15)
            assert set(candidates) == {"A", "B"}
            with pytest.raises(CaptureError, match="chọn lại nguồn"):
                backend.open("expired-token")
            for key, expected in (("A", (255, 0, 0)), ("B", (0, 0, 255))):
                preview = backend.preview(candidates[key].source_id)
                assert preview is not None and preview.width <= 384 and preview.height <= 240
                assert preview.getpixel((preview.width // 2, preview.height // 2)) == expected
                source_id = backend.open(candidates[key].source_id)
                status, frame = backend.read(source_id, wait=1.8)
                assert status == "ready" and frame is not None
                assert frame.image.getpixel((frame.image.width // 2, frame.image.height // 2)) == expected
                if key == "A":
                    assert candidates["B"].bounds in frame.covered
                status, snapshot = backend.snapshot(source_id)
                assert status == "ready" and snapshot.source_id == source_id
                assert snapshot.timestamp >= frame.timestamp and snapshot.bounds == frame.bounds
                assert snapshot.image.getpixel((snapshot.image.width // 2, snapshot.image.height // 2)) == expected
                backend.close(source_id)
                backend.close(source_id)
                assert backend.read(source_id) == ("expired", None)
        finally:
            helpers.close(monotonic() + 1)
            fixture.terminate()


# ---- a source picked on the home page ----------------------------------------------------------------------------
class Desk:
    """A capture backend that treats its tokens like the real helper: they last until the next list, and opening a
    source uses its token up."""

    def __init__(self, *windows, monitors=1):
        from app.screen_session import CaptureSource

        self.windows = [CaptureSource("", "window", f"{name.title()}  ·  {name}.exe", (0, 0, 320, 180),
                                      app_id=f"{name}.exe") for name in windows]
        self.monitors = [CaptureSource("", "monitor", f"Màn hình {n + 1} · 640 × 360", (0, 0, 640, 360))
                         for n in range(monitors)]
        self.tokens, self.opened, self.closed = {}, {}, []
        self.lists = self.active = self.most_active = 0
        self.previewed, self.threads = [], set()
        self.hold = threading.Event()  # a preview waits for it
        self.hold.set()
        self.without_picture = set()

    def _named(self, label):
        return next((s for s in self.windows + self.monitors if s.label == label), None)

    def list_sources(self):
        from dataclasses import replace

        self.threads.add(threading.get_ident())
        self.lists += 1
        listed = [replace(s, source_id=f"{self.lists}/{s.label}") for s in self.monitors + self.windows]
        self.tokens = {s.source_id: s.label for s in listed}
        return listed

    def _target(self, label):
        if label is None or self._named(label) is None:
            raise RuntimeError("Nguồn đã thay đổi.")
        return self._named(label)

    def preview(self, token):
        self.threads.add(threading.get_ident())
        self.active += 1
        self.most_active = max(self.most_active, self.active)
        try:
            assert self.hold.wait(5)
            source = self._target(self.tokens.get(token))
            self.previewed.append(source.label)
            if source.app_id in self.without_picture:
                raise RuntimeError("Nguồn tạm thời không có ảnh xem trước.")
            return Image.new("RGB", (32, 18), "blue")
        finally:
            self.active -= 1

    def open(self, token):
        self.threads.add(threading.get_ident())
        source = self._target(self.tokens.pop(token, None))
        session = f"session-{len(self.opened)}"
        self.opened[session] = source
        return session

    def read(self, source_id, *, wait=0.0, after=0.0):
        source = self.opened[source_id]
        return "ready", CaptureFrame(source_id, 1, source.bounds, 1, Image.new("RGB", source.bounds[2:], "red"))

    snapshot = read

    def close(self, source_id):
        self.closed.append(source_id)


@pytest.fixture
def capturing(qtbot):
    from app.gui.source_picker import SelectedCapture

    made = []

    def make(desk):
        capture = SelectedCapture(desk)
        made.append(capture)
        return capture

    yield make
    for capture in made:
        capture.shutdown()
        capture.backend.hold.set()


def _tiles(qtbot, capture, kind="window", known=()):
    """The last list that was given, once every picture has been asked for."""
    given = []
    capture.list_tiles(kind, set(known), given.append)
    qtbot.waitUntil(lambda: bool(given) and not capture._listing)
    return given[-1]


def _names(tiles):
    return [(source.app_id or source.label).removesuffix(".exe") for source, _ in tiles]


def test_the_tiles_are_at_most_six_and_known_games_come_first(qtbot, capturing):
    capture = capturing(Desk(*"abcdefgh"))
    tiles = _tiles(qtbot, capture, known={"h.exe", "c.exe", "gone.exe"})
    assert _names(tiles) == ["c", "h", "a", "b", "d", "e"]
    assert all(image.size == (32, 18) for _, image in tiles)
    assert capture.backend.previewed == [source.label for source, _ in tiles]  # nothing is captured for the others


def test_the_tiles_are_of_one_kind(qtbot, capturing):
    capture = capturing(Desk("a", monitors=2))
    assert [source.kind for source, _ in _tiles(qtbot, capture)] == ["window"]
    assert [source.kind for source, _ in _tiles(qtbot, capture, "monitor")] == ["monitor"] * 2


def test_the_tiles_are_there_before_their_pictures(qtbot, capturing):
    desk = Desk("a", "b")
    desk.hold.clear()
    capture, given = capturing(desk), []
    capture.list_tiles("window", set(), given.append)
    qtbot.waitUntil(lambda: bool(given))
    assert _names(given[0]) == ["a", "b"] and [image for _, image in given[0]] == [None, None]
    desk.hold.set()
    qtbot.waitUntil(lambda: not capture._listing)
    assert [sum(image is not None for _, image in tiles) for tiles in given] == [0, 1, 2]
    assert threading.get_ident() not in desk.threads  # the page never waits for the helper


def test_a_source_without_a_picture_is_a_tile_all_the_same(qtbot, capturing):
    desk = Desk("a", "b")
    desk.without_picture = {"a.exe"}
    tiles = _tiles(qtbot, capturing(desk))
    assert _names(tiles) == ["a", "b"] and tiles[0][1] is None and tiles[1][1] is not None


def test_a_newer_list_replaces_the_one_that_runs(qtbot, capturing):
    desk = Desk(*"abcd")
    desk.hold.clear()
    capture, old, new = capturing(desk), [], []
    capture.list_tiles("window", set(), old.append)
    qtbot.waitUntil(lambda: desk.active == 1)
    given = len(old)
    for _ in range(3):
        capture.list_tiles("monitor", set(), new.append)
    assert desk.lists == 1  # not beside the first
    desk.hold.set()
    qtbot.waitUntil(lambda: bool(new) and not capture._listing)
    assert len(old) == given and desk.lists == 2 and desk.most_active == 1
    assert desk.previewed == [desk.windows[0].label, desk.monitors[0].label]


def test_a_list_that_fails_says_so_and_can_be_asked_for_again(qtbot, capturing, monkeypatch):
    desk = Desk("a")
    capture, said = capturing(desk), []
    capture.message.connect(said.append)
    with monkeypatch.context() as broken:
        broken.setattr(desk, "list_sources", lambda: 1 / 0)
        assert _tiles(qtbot, capture) == [] and said == ["division by zero"]
    assert _names(_tiles(qtbot, capture)) == ["a"]


def test_a_tile_is_used_at_once_and_keeps_the_scope(qtbot, capturing):
    for scope in ("region", "whole"):
        capture, done = capturing(Desk("a", "b")), []
        capture.scope = scope
        capture.use(_tiles(qtbot, capture)[1][0], lambda: done.append(1))
        assert capture.source is None  # opened in the background
        qtbot.waitUntil(lambda: done == [1])
        assert (capture.source.app_id, capture.scope, capture.regions) == ("b.exe", scope, [])
        assert capture.dialog is None and capture.last_frame is not None


def test_another_source_starts_without_the_old_regions(qtbot, capturing):
    capture = capturing(Desk("a", "b"))
    tiles = _tiles(qtbot, capture)
    capture.use(tiles[0][0])
    qtbot.waitUntil(lambda: capture.source is not None)
    capture.regions, first = [NormalizedRegion(0, 0, 1, 1)], capture.source
    capture.use(_tiles(qtbot, capture)[1][0])
    qtbot.waitUntil(lambda: capture.source != first)
    assert capture.regions == [] and capture.source.app_id == "b.exe"
    qtbot.waitUntil(lambda: capture.backend.closed == [first.source_id])


def test_a_tile_still_works_when_its_token_is_too_old(qtbot, capturing):
    """The helper forgets them after a while, or once the full picker has listed again: the window is still there."""
    desk = Desk("a", "b")
    capture, said = capturing(desk), []
    capture.message.connect(said.append)
    tiles = _tiles(qtbot, capture)
    desk.tokens = {}
    capture.use(tiles[1][0])
    qtbot.waitUntil(lambda: capture.source is not None)
    assert capture.source.app_id == "b.exe" and said == []


def test_a_source_closed_before_the_click_is_reported_and_the_tiles_are_listed_again(qtbot, capturing):
    desk = Desk("a", "b")
    capture, said, given = capturing(desk), [], []
    capture.message.connect(said.append)
    capture.list_tiles("window", set(), given.append)
    qtbot.waitUntil(lambda: bool(given) and not capture._listing)
    gone = given[-1][0][0]
    del desk.windows[0]
    capture.use(gone)
    qtbot.waitUntil(lambda: _names(given[-1]) == ["b"] and not capture._listing)
    assert said == ["Cửa sổ đó đã đóng. Hãy chọn nguồn khác."] and capture.source is None
    capture.use(given[-1][0][0])
    qtbot.waitUntil(lambda: capture.source is not None)


def test_a_screen_that_is_gone_is_not_called_a_window(qtbot, capturing):
    desk = Desk(monitors=2)
    capture, said = capturing(desk), []
    capture.message.connect(said.append)
    gone = _tiles(qtbot, capture, "monitor")[1][0]
    del desk.monitors[1]
    capture.use(gone)
    qtbot.waitUntil(lambda: bool(said))
    assert said == ["Màn hình đó không còn nữa. Hãy chọn nguồn khác."]


@pytest.mark.parametrize("twins", [False, True])
def test_a_window_that_moved_is_not_called_closed(qtbot, capturing, twins):
    """Its tile is old enough that the token is gone. Of two windows with one title neither may be taken by chance."""
    from dataclasses import replace

    desk = Desk("a", "b")
    capture, said = capturing(desk), []
    capture.message.connect(said.append)
    tile = _tiles(qtbot, capture)[0][0]
    desk.tokens = {}
    desk.windows[0] = replace(desk.windows[0], bounds=(50, 60, 320, 180))
    if twins:
        desk.windows.append(replace(desk.windows[0], bounds=(90, 90, 320, 180)))
    capture.use(tile)
    qtbot.waitUntil(lambda: bool(said) or capture.source is not None)
    assert said == (["Nguồn đã thay đổi."] if twins else []) and (capture.source is None) == twins


def test_a_click_does_not_wait_for_the_other_pictures(qtbot, capturing):
    desk = Desk(*"abcdef")
    desk.hold.clear()
    capture, given = capturing(desk), []
    capture.list_tiles("window", set(), given.append)
    qtbot.waitUntil(lambda: desk.active == 1)
    count = len(given)
    capture.use(given[0][3][0])
    desk.hold.set()
    qtbot.waitUntil(lambda: capture.source is not None)
    qtbot.wait(50)
    assert len(desk.previewed) == 1 and len(given) == count and not capture._listing


@pytest.mark.parametrize("ends", ["left", "quit"])
def test_pictures_that_come_too_late_are_dropped(qtbot, capturing, ends):
    desk = Desk("a", "b")
    desk.hold.clear()
    capture, given = capturing(desk), []
    capture.list_tiles("window", set(), given.append)
    qtbot.waitUntil(lambda: desk.active == 1)
    count = len(given)
    (capture.stop_tiles if ends == "left" else capture.shutdown)()
    desk.hold.set()
    qtbot.wait(80)
    assert len(given) == count and desk.previewed == [desk.windows[0].label]
    if ends == "left":
        assert _names(_tiles(qtbot, capture)) == ["a", "b"]  # and the page can come back


def _picker(qtbot, capture, row):
    from app.gui.source_picker import SourcePicker

    qtbot.waitUntil(lambda: isinstance(capture.dialog, SourcePicker) and capture.dialog.sources.count() > row)
    capture.dialog.sources.setCurrentRow(row)
    return capture.dialog


def test_the_full_picker_uses_the_source_without_asking_for_a_region(qtbot, capturing):
    capture = capturing(Desk("a"))
    capture.choose_source(None)
    _picker(qtbot, capture, 1).accept()
    qtbot.waitUntil(lambda: capture.source is not None)
    qtbot.wait(50)
    assert capture.dialog is None and (capture.scope, capture.regions) == ("region", [])


def test_the_tiles_are_listed_again_after_the_full_picker_is_cancelled(qtbot, capturing):
    """It has listed too, and with that the tokens of the tiles are gone."""
    desk = Desk("a", "b")
    desk.hold.clear()
    capture, given = capturing(desk), []
    capture.list_tiles("window", set(), given.append)
    qtbot.waitUntil(lambda: desk.active == 1)
    capture.choose_source(None)
    capture.dialog.reject()
    desk.hold.set()
    qtbot.waitUntil(lambda: given and all(image is not None for _, image in given[-1]))
    assert _names(given[-1]) == ["a", "b"]


@pytest.mark.parametrize("confirmed", [True, False])
def test_a_translation_without_a_source_asks_for_the_source_and_then_for_the_region(qtbot, capturing, confirmed):
    from app.gui.source_picker import RegionPicker

    capture, done = capturing(Desk("a")), []
    capture.scope = "whole"  # the hotkey of the region asks for one whatever the page says
    capture.require("region", None, lambda: done.append(1))
    _picker(qtbot, capture, 1).accept()
    qtbot.waitUntil(lambda: isinstance(capture.dialog, RegionPicker))
    capture.dialog._selected(NormalizedRegion(0.25, 0.25, 0.75, 0.75))
    (capture.dialog.accept if confirmed else capture.dialog.reject)()
    qtbot.wait(20)
    assert capture.source.app_id == "a.exe" and capture.source.source_id not in capture.backend.closed
    assert done == ([1] if confirmed else []) and len(capture.regions) == confirmed
    assert capture.scope == ("region" if confirmed else "whole")


@pytest.mark.skipif(sys.platform != "win32", reason="requires the Windows desktop")
def test_the_windows_of_the_app_itself_are_never_listed():
    script = """
import ctypes, os, sys
from ctypes import wintypes as W
from app.wgc_worker import Desktop
create = ctypes.windll.user32.CreateWindowExW
create.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, *[ctypes.c_int] * 4, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
create.restype = W.HWND
assert create(0x08000080, 'STATIC', 'ScreenTrans list fixture', 0x90000000, -3000, -3000, 2, 2, None, None, None, None)
listed = lambda app: [t.label for t in Desktop(app).list() if 'ScreenTrans list fixture' in t.label]
os.getpid, own = lambda: -1, os.getpid()  # here the app and the helper are one process
print(len(listed(0)), len(listed(own)))
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60,
                            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert result.stdout.split() == ["1", "0"], result.stderr
