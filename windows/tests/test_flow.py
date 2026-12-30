"""The whole way through the app as a person goes it: choose a source, translate once, Live, correct a sentence, hide
and come back. The real app, worker thread and pipeline; only the screen, the OCR, the model and the global hotkeys are
stand-ins, and nothing opens on the desktop."""
import json

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from app.cache import TranslationCache
from app.config import Config
from app.glossary import Glossary
from app.gui.fullscreen import FullscreenOverlay
from app.ocr.base import Line
from app.pipeline import Pipeline
from app.screen_session import CaptureSource
from app.wgc_capture import CaptureFrame
from fakes import FakeTranslator
from test_app import FakeHotkeys, NoHub

SAYS = {"The boat leaves at dawn.": "Thuyền rời bến lúc rạng đông.", "Bring a lantern.": "Mang theo đèn."}
FIRST, SECOND = SAYS


class Game:
    """A window with one sentence in it: a capture backend, and the OCR that reads that sentence."""
    bounds = (0, 0, 640, 360)

    def __init__(self):
        self.says, self.closed = FIRST, []

    def list_sources(self):
        return [CaptureSource("lantern", "window", "Lantern Road", self.bounds, app_id="lantern.exe")]

    def preview(self, token):
        return self._image()

    def open(self, token):
        return f"open-{token}"

    def read(self, source_id, *, wait=0, after=0.0):
        return "ready", CaptureFrame(source_id, 1, self.bounds, 1, self._image())

    snapshot = read

    def close(self, source_id):
        self.closed.append(source_id)

    def _image(self):
        return Image.new("RGB", self.bounds[2:], "white" if self.says == FIRST else "navy")

    def recognize(self, image):
        return [Line(self.says, 20, 20, 400, 24)] if image.width > 1 and image.height > 40 else []


@pytest.fixture
def played(qtbot, tmp_path, monkeypatch):
    from app import factory
    from app.main import TrayApp

    game, translator = Game(), FakeTranslator(SAYS.__getitem__, "opus-mt-en-vi")
    monkeypatch.setattr(factory, "build_pipeline", lambda *args, **kwargs: Pipeline(
        game, translator, Glossary([]), TranslationCache(100, None)))
    cfg, hotkeys = Config(), FakeHotkeys()
    cfg.paths.data_dir = str(tmp_path)
    app = TrayApp(cfg, hotkeys=hotkeys, capture=lambda *_: Image.new("RGB", (1, 1)), capture_backend=game,
                  foreground=lambda: None, window_of=lambda exe: None, timers=False)
    app._models_page.fetch, app._subtitles_page.hub = lambda url, **_: [], NoHub()
    app._ours_in_front = lambda: True
    done = []
    monkeypatch.setattr(QApplication, "quit", lambda *_: done.append("quit"))
    app._exit = lambda code: done.append(f"exit {code}")
    app.start()
    yield app, game, hotkeys, translator, done
    if not done:
        app._quit_now()


def _results():
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, FullscreenOverlay) and w.isVisible()]


def _shown():
    return [s.translation for w in _results() for s in w.segments]


def test_from_choosing_a_source_to_hiding_and_coming_back(qtbot, played, tmp_path):
    app, game, hotkeys, translator, done = played
    window, home, capture = app.window, app.window.home, app.selected_capture
    qtbot.waitUntil(lambda: app.ready, timeout=5000)
    assert window.isVisible()

    # ---- choose the source, in the dialog with all of them
    home.start_button.click()
    qtbot.waitUntil(lambda: capture.dialog is not None and capture.dialog.sources.count() == 1)
    capture.dialog.sources.setCurrentRow(0)
    capture.dialog.confirm.click()
    qtbot.waitUntil(lambda: capture.source is not None and home.translate_button.isVisible())
    assert app._window_profile().id == "lantern.exe"

    # ---- translate once: drag the region over the picture, then the result
    home.translate_button.click()
    if not _results():
        qtbot.waitUntil(lambda: capture.dialog is not None or bool(_results()), timeout=5000)
    if capture.dialog is not None:
        surface = capture.dialog.surface
        area = surface._image_rect()
        qtbot.mousePress(surface, Qt.LeftButton, pos=area.topLeft() + QPoint(2, 2))
        qtbot.mouseMove(surface, area.center())
        qtbot.mouseRelease(surface, Qt.LeftButton, pos=area.bottomRight() - QPoint(2, 2))
        capture.dialog.confirm.click()
    qtbot.waitUntil(lambda: _shown() == [SAYS[FIRST]], timeout=5000)
    qtbot.waitUntil(lambda: [e.source for e in app.history.entries("lantern.exe")] == [FIRST])

    # ---- Live, with its hotkey: it follows the game
    app._close_overlays()
    hotkeys.triggered.emit("toggle_live")
    qtbot.waitUntil(lambda: app.live is not None and app.live.running, timeout=5000)
    game.says = SECOND
    qtbot.waitUntil(lambda: any(s.translation == SAYS[SECOND] for s in app.live.preview_segments()), timeout=8000)
    qtbot.waitUntil(lambda: app.history.entries("lantern.exe")[0].source == SECOND)
    assert home.live_button.property("running")

    # ---- correct the newest sentence
    hotkeys.triggered.emit("edit_last")
    page = app._history_page
    assert window.current_page() == "history" and page._entry.source == SECOND
    page.edit.setPlainText("Nhớ cầm đèn theo.")
    page.save_button.click()
    saved = json.loads((tmp_path / "profiles" / "lantern.exe.json").read_text(encoding="utf-8"))
    assert list(saved["overrides"].values()) == ["Nhớ cầm đèn theo."]
    qtbot.waitUntil(lambda: any(s.translation == "Nhớ cầm đèn theo." for s in app.live.preview_segments()))

    # ---- the pages in between lose nothing, Live goes on
    for name in ("terms", "subtitles", "models", "settings", "home"):
        window.nav.buttons[name].click()
        assert window.current_page() == name
    assert app.live.running

    # ---- hide to the T button, come back with it, then with the tray
    window.close()
    button = app._floating_button
    assert not window.isVisible() and button.isVisible() and app.live.running
    qtbot.mouseClick(button, Qt.LeftButton)
    assert window.isVisible() and not button.isVisible()
    window.close()
    app.tray.activated.emit(QSystemTrayIcon.Trigger)
    assert window.isVisible() and not button.isVisible()

    # ---- stop Live, and once more: the correction is what comes now, the model is not asked again
    hotkeys.triggered.emit("toggle_live")
    assert not app.live.running
    asked = len(translator.calls)
    hotkeys.triggered.emit("translate_region")
    qtbot.waitUntil(lambda: _shown() == ["Nhớ cầm đèn theo."], timeout=5000)
    assert len(translator.calls) == asked
    app.quit()
    assert done == ["quit"] and not window.isVisible() and not button.isVisible()
