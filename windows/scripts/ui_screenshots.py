"""Pictures of every page and dialog of the Windows app, to look at after a change of the interface.

    python scripts/ui_screenshots.py --out <folder>

The real app with invented data in a folder of its own that is deleted afterwards. Nothing of the user's is read, no
network is used, and nothing opens on the desktop: Qt draws in memory ("offscreen"), with the fonts of Windows. Each
size and scale is a process of its own; they run side by side.
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIZES = ("900x600", "1120x720")
SCALES = ("1", "1.5")
GAME, NAME = "lantern-road.exe", "Lantern Road"
SENTENCES = (("Bring a lantern.", "Mang theo cây đèn."), ("Who left the gate open?", "Ai để cổng mở vậy?"),
             ("The harbour is quiet tonight, and the ferryman has not come back since the storm.",
              "Đêm nay bến cảng yên ắng, và từ sau cơn bão người lái đò vẫn chưa trở lại."),
             ("Ask Old Tobin about the key.", "Hỏi bác Old Tobin về chiếc chìa khóa."),
             ("The last boat leaves at dawn.", "Chuyến đò cuối rời bến lúc rạng đông."))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--size", choices=SIZES, help="only this size, in this process")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.size:
        shoot(args.out, args.size)
        return 0
    runs = [subprocess.Popen([sys.executable, __file__, "--out", str(args.out), "--size", size],
                             env={**os.environ, "QT_SCALE_FACTOR": scale}) for size in SIZES for scale in SCALES]
    return max(run.wait() for run in runs)


class Game:
    """The capture backend and the OCR of a window that is never on a screen."""

    def __init__(self):
        from app.gui.settings_page import sample_scene

        self.image, self.segments = sample_scene()
        self.bounds = (0, 0, *self.image.size)

    def list_sources(self):
        from app.screen_session import CaptureSource

        return [CaptureSource("game", "window", NAME, self.bounds, app_id=GAME),
                CaptureSource("notes", "window", "Ghi chú hành trình và danh sách những việc còn phải làm", self.bounds,
                              app_id="notes.exe"),
                CaptureSource("screen", "monitor", "Màn hình 1 · 1920 × 1080", (0, 0, 1920, 1080))]

    def preview(self, token):
        return self.image

    def open(self, token):
        return token

    def read(self, source_id, *, wait=0, after=0.0):
        from app.wgc_capture import CaptureFrame

        return "ready", CaptureFrame(source_id, 1, self.bounds, 1, self.image)

    snapshot = read

    def close(self, source_id):
        pass

    def recognize(self, image):
        from app.ocr.base import Line

        return [Line(s.source, s.box[0], s.box[1], s.box[2] - s.box[0], s.box[3] - s.box[1]) for s in self.segments]


class Translator:
    model_id = "opus-mt-en-vi"

    def __init__(self, segments):
        self._known = {s.source: s.translation for s in segments}

    def translate(self, texts):
        return [self._known.get(text, text) for text in texts]


class Hub:
    """The shared subtitles, as Hugging Face would list them."""
    DEFAULT_REPO = "example/subtitles"

    def __init__(self):
        self.error = ""

    def fetch_index(self, repo):
        from app.subtitles.hub import HubError, Listing

        if self.error:
            raise HubError(self.error)
        return [Listing(f"{exe}/{version}", title, exe, version, "", size, entries, "", "2026-12-20")
                for exe, title, version, size, entries in (
                    (GAME, NAME, "1.2", 350_000, 340), ("harbour.exe", "Harbour Lights", "2.0.1", 1_200_000, 2150))]


def shoot(out: Path, size: str) -> None:
    fonts = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Fonts"
    os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QPA_FONTDIR=str(fonts))  # whatever was set: never a real window
    sys.path.insert(0, str(ROOT))
    from PySide6.QtWidgets import QApplication

    qt = QApplication([])
    qt.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory(prefix="screentrans-shots-", ignore_cleanup_errors=True) as folder:
        os.environ["LOCALAPPDATA"] = folder
        _Shots(out, size, Path(folder) / "data").run()


class _Shots:
    def __init__(self, out: Path, size: str, data: Path):
        self.out, self.size, self.data = out, tuple(map(int, size.split("x"))), data
        self.prefix = f"{size}@{os.environ.get('QT_SCALE_FACTOR', '1')}"

    def run(self) -> None:
        self.start_app()
        self.home()
        self.history()
        self.terms()
        self.subtitles()
        self.models()
        self.settings()
        self.dialogs()
        self.app.window.hide()
        self.app.selected_capture.shutdown()
        self.app.worker.shutdown()
        self.app._thread.quit()
        self.app._thread.wait(5000)
        self.app.history.close()

    # ---- the app -------------------------------------------------------------------------------------------------
    def start_app(self) -> None:
        from PySide6.QtCore import QObject, QRect, Signal

        from app import factory
        from app.cache import TranslationCache
        from app.config import Config
        from app.glossary import Glossary
        from app.main import TrayApp
        from app.pipeline import Pipeline

        class Hotkeys(QObject):
            triggered = Signal(str)

            def register(self, name, combo):
                return True

        self.game, self.hub = Game(), Hub()
        factory.build_pipeline = lambda *args, **kwargs: Pipeline(
            self.game, Translator(self.game.segments), Glossary([]), TranslationCache(100, None))
        cfg = Config()
        cfg.paths.data_dir = str(self.data)
        model = self.data / "models" / cfg.translator.model / "1"
        model.mkdir(parents=True)
        (model / ".complete").write_text("1", encoding="utf-8")
        app = self.app = TrayApp(cfg, hotkeys=Hotkeys(), capture=lambda *_: self.game.image, capture_backend=self.game,
                                 foreground=lambda: None, window_of=lambda exe: None, timers=False)
        app._ours_in_front = lambda: True
        self.lists = [{"id": cfg.translator.model, "version": "2", "label": "Opus MT (nhanh)", "files": [{"size": 78_000_000}]},
                      {"id": "lantern-en-vi", "version": "1", "label": "Lantern, dịch sát văn cảnh", "files": [{"size": 312_000_000}]}]
        app._models_page.fetch, app._models_page.background = lambda url, **_: self.lists, False
        app._subtitles_page.hub = self.hub
        app.window._available = lambda: QRect(0, 0, 3000, 2000)
        app.start()
        self.wait(lambda: app.ready)
        app.window.resize(*self.size)

    def wait(self, ready, seconds: float = 10) -> None:
        from PySide6.QtWidgets import QApplication

        end = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > end:
                raise TimeoutError("the page did not get to the state to be shown")
            QApplication.processEvents()
            time.sleep(0.005)

    def settle(self, seconds: float = 0.15) -> None:
        end = time.monotonic() + seconds
        self.wait(lambda: time.monotonic() > end)

    def shot(self, name: str, widget=None) -> None:
        self.settle()
        path = self.out / f"{self.prefix} {name}.png"
        if not (widget or self.app.window).grab().save(str(path)):
            raise OSError(f"not written: {path}")

    def page(self, name: str):
        self.app.window.nav.buttons[name].click()
        self.settle()
        return self.app.window.stack.currentWidget()

    def to_end(self, area, name: str) -> None:
        """The rest of a page that is longer than the window."""
        bar = area.verticalScrollBar()
        if bar.maximum() > 0:
            bar.setValue(bar.maximum())
            self.shot(name)
            bar.setValue(0)

    # ---- the pages -------------------------------------------------------------------------------------------------
    def home(self) -> None:
        app, window = self.app, self.app.window
        self.settle(0.5)
        self.shot("home start")
        self.page("history")
        self.shot("history empty")
        self.page("home")
        for source, translation in SENTENCES:
            app.history.add(GAME, source, translation, "", "one_shot")
        app.selected_capture.use(app.selected_capture.backend.list_sources()[0])
        self.wait(lambda: app.selected_capture.source is not None)
        profile = app._window_profile()
        profile.name = NAME
        app.profiles.save(profile)
        app.refresh_window()
        self.shot("home source")
        app.set_window_scope("screen")
        app._translate_selected()
        self.wait(lambda: bool(app._last_segments))
        for overlay in app._selected_overlays.values():
            self.shot("overlay", overlay)
        app._close_overlays()
        self.shot("home translated")
        app.toggle_live()
        self.settle(1)
        self.shot("home live")
        app.toggle_live()
        app.worker.stage.emit("Đang tải model")
        app._loading = (120_000_000, 300_000_000)
        app.refresh_window()
        self.shot("home loading")
        app._loading = None
        app.worker.failed.emit("Không tải được model: kiểm tra kết nối mạng rồi thử lại.")
        self.shot("home error")
        app.restart_worker()
        self.wait(lambda: app.ready)

    def history(self) -> None:
        page = self.page("history")
        self.shot("history")
        page.select(self.app.history.entries(GAME)[2])
        self.shot("history sentence")
        page.search.setText("không có câu này")
        self.shot("history nothing found")
        page.search.clear()

    def terms(self) -> None:
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit

        page = self.page("terms")
        self.shot("terms empty")
        page.show_terms(GAME, NAME, [("Old Tobin", None, True), ("ferryman", "người lái đò", False),
                                     ("Harbour Lights", "Ánh đèn bến cảng", True)])
        self.shot("terms")
        page.table.selectRow(1)
        page.add_row()
        QTest.keyClicks(page.table.findChild(QLineEdit), "lantern")
        self.shot("terms typing")
        self.app.window.nav.buttons["home"].click()
        self.shot("terms question", page._guard.question)
        page._guard.question.reject()
        page.discard()
        page.show_unread(GAME, NAME)
        self.shot("terms not read")

    def subtitles(self) -> None:
        from app.subtitles import Entry, SubtitleFile

        page = self.page("subtitles")
        self.wait(lambda: page.listing.count() > 0)
        self.shot("subtitles empty")
        self.to_end(page, "subtitles empty end")
        page.show_game(GAME, NAME, SubtitleFile(NAME, GAME, "1.2", [Entry(*pair) for pair in SENTENCES]))
        self.shot("subtitles")
        run, page._run = page._run, lambda work, done: None
        page.refresh_list()
        self.shot("subtitles loading")
        page._loading, page._run = False, run
        self.hub.error = "Không kết nối được Hugging Face."
        page.refresh_list()
        self.wait(lambda: not page._loading)
        self.shot("subtitles error")
        self.to_end(page, "subtitles error end")

    def models(self) -> None:
        from app.models import ModelDownloadError

        page = self.page("models")
        self.shot("models")
        self.to_end(page, "models end")
        page._busy, page._percent = "lantern-en-vi", 42
        page.update_catalog()
        self.shot("models downloading")
        page._on_finished("lantern-en-vi", "Lantern", "mất kết nối khi đang tải, hãy thử lại")
        self.shot("models download failed")
        page.background, page.fetch = True, lambda url, **_: time.sleep(1.5) or self.lists
        page.refresh()
        self.shot("models loading")
        self.wait(lambda: not page._reading)

        def offline(url, **_):
            raise ModelDownloadError("no network")

        page.background, page.fetch = False, offline
        page.refresh()
        self.shot("models list kept")
        page._shown = ([], [])  # as it is when no list was ever read
        page.refresh()
        self.shot("models offline")

    def settings(self) -> None:
        page = self.page("settings")
        for group, button in page.groups.buttons.items():
            button.click()
            self.shot(f"settings {group}")
            self.to_end(page.stack.currentWidget(), f"settings {group} end")

    def dialogs(self) -> None:
        from app.gui.source_picker import RegionPicker, SourcePicker
        from app.gui.update_dialog import UpdateDialog

        window = self.app.window
        self.page("home")
        picker = SourcePicker(window)
        picker.open()
        self.shot("dialog source loading", picker)
        picker.set_sources(self.game.list_sources())
        picker.sources.setCurrentRow(1)
        self.settle(0.3)
        picker.show_preview(picker.selection(), self.game.image)
        self.shot("dialog source", picker)
        picker.set_sources([])
        self.shot("dialog source empty", picker)
        picker.reject()
        region = RegionPicker(self.game.read("game")[1], window)
        region.resize(*self.size)
        region.show()
        self.shot("dialog region", region)
        region.reject()
        update = UpdateDialog("a1b2c3d", lambda: None, lambda: None, window,
                              notes="\n".join(f"- Thay đổi số {n} của bản này" for n in range(1, 14)))
        update.open()
        self.shot("dialog update", update)
        update.reject()


if __name__ == "__main__":
    sys.exit(main())
