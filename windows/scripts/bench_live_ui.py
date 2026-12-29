"""What the history and the capture preview cost Live: from "the translation is there" to "its block is painted".

Runs the real LiveController, AreaOverlay, HistoryStore and home page with a fake OCR and a fake translator, sentences
of invented text, by turns with and without history + preview. Nothing is shown on the screen or read from it.

Usage (from the repo root, under a minute):
  .venv\\Scripts\\python windows/scripts/bench_live_ui.py [--sentences 200] [--frame 1920x1080] [--blocks 1]

--blocks 30: a screen full of text, of which one block changes with every sentence.
"""
import argparse
import itertools
import os
import random
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402
from PySide6.QtCore import QEventLoop, QObject, QRect, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import Overlay  # noqa: E402
from app.gui.live_overlay import AreaOverlay  # noqa: E402
from app.gui.main_window import MainWindow, MainWindowState  # noqa: E402
from app.history import HistoryStore  # noqa: E402
from app.live.controller import LiveController  # noqa: E402
from app.live.machine import LiveParams  # noqa: E402
from app.pipeline import Segment  # noqa: E402
from app.text.postprocess import Paragraph  # noqa: E402

LIMIT_MS = 2.0
TURN = 20             # sentences with, then as many without
PREVIEW_EVERY_MS = 500  # as TrayApp
PAUSE_S = (0.03, 0.09)  # between two sentences: the results fall anywhere between two refreshes of the preview
BOX = (120, 960, 1100, 1010)


class Results(QObject):
    """The worker thread's results, delivered to the GUI thread as the real worker's are."""
    partial = Signal(int, object, float)


class TimedOverlay(AreaOverlay):
    painted_at = 0.0

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.blocks:
            self.painted_at = time.perf_counter()


def frames(size: tuple[int, int]):
    """Pictures of a scene that moves, made beforehand: the capture is not what is measured."""
    made = []
    for step in range(6):
        image = Image.effect_noise((size[0] // 8, size[1] // 8), 60).convert("RGB").resize(size)
        image.paste((20, 20, 30), (80, size[1] * 2 // 3, size[0] - 80 - step, size[1] - 40))
        made.append(image)
    return itertools.cycle(made)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--sentences", type=int, default=200, help="for each of the two ways")
    ap.add_argument("--frame", default="1920x1080")
    ap.add_argument("--blocks", type=int, default=1, help="on the screen at a time, 1 to 30")
    args = ap.parse_args()
    size = tuple(int(side) for side in args.frame.split("x"))
    qt = QApplication([])
    pictures, rng = frames(size), random.Random(9)
    with tempfile.TemporaryDirectory() as folder:
        store = HistoryStore(Path(folder) / "history")
        try:
            times, refreshes = run(qt, store, pictures, size, rng, args.sentences, args.blocks)
        finally:
            store.close()
    medians = {}
    for extra, label in ((False, "without"), (True, "with history + preview")):
        values = sorted(times[extra])
        medians[extra] = statistics.median(values)
        print(f"{label:24} n={len(values)}  median {medians[extra]:.2f} ms  "
              f"p95 {values[int(0.95 * (len(values) - 1))]:.2f} ms  max {values[-1]:.2f} ms")
    print(f"one refresh of the preview: n={len(refreshes)}  median {statistics.median(refreshes):.2f} ms  "
          f"max {max(refreshes):.2f} ms")
    difference = medians[True] - medians[False]
    print(f"frame {args.frame}, blocks {args.blocks}: median difference {difference:+.2f} ms (limit {LIMIT_MS:g} ms)")
    return 0 if difference <= LIMIT_MS else 1


def run(qt, store, pictures, size, rng, count, blocks):
    cfg, jobs, extra = Overlay(), [], False
    window = MainWindow(QIcon(), [("windows", "Windows OCR", True)], overlay=cfg)
    window.render(MainWindowState(status="Live đang chạy", tone="live", live_running=True, live_scope="screen",
                                  text_scale=1.0, region_hotkey="", fullscreen_hotkey="", live_hotkey="",
                                  source_state="live", capture_label="Bench"))
    window.show()
    overlay = TimedOverlay(cfg, QRect(0, 0, *size), 1.0)

    def on_sentence(source, translation, kind):
        if extra:
            store.add("bench.exe", source, translation, "fake", "live", kind)

    clock = itertools.count(0, 5000)
    live = LiveController(LiveParams(), capture=lambda x, y, w, h: next(pictures), submit=jobs.append,
                          next_id=itertools.count(1).__next__, notify=print, overlay_factory=lambda region: overlay,
                          scope="screen", use_timer=False, desktop=True, on_sentence=on_sentence)
    live.start_relative([(0.0, 0.0, 1.0, 1.0)], lambda: (0, 0, *size))
    results, preview, refreshes = Results(), window.home.preview, []

    # the rest of the screen, translated before the measuring starts: four columns above the dialogue
    still = []
    for index in range(blocks - 1):
        left, top = 40 + index % 4 * 460, 30 + index // 4 * 90
        text = f"Sign {index} points to the harbour."
        still.append(Paragraph("text", text, [text], left, top, left + 400, top + 36, line_height=30))
    if still:
        live._pending = True
        live.tick(next(clock))
        live.on_ocr_done(jobs[-1].id, [still])
        done = [Segment("text", p.text, f"Biển {index} chỉ đường ra bến cảng.", (0, 0, 1, 1))
                for index, p in enumerate(still)]
        live.on_partial(jobs[-1].id, [done])
        live.on_job_done(jobs[-1].id)
        qt.processEvents()

    def refresh():
        started = time.perf_counter()
        preview.set_frame(next(pictures))
        preview.set_segments(live.preview_segments())
        preview.repaint()  # at once, to measure it; in the app Qt does it with the next events
        refreshes.append((time.perf_counter() - started) * 1000)

    timer = QTimer(interval=PREVIEW_EVERY_MS)
    timer.timeout.connect(refresh)
    times, waiting = {False: [], True: []}, QEventLoop()

    def arrived(job_id, segments, sent):
        overlay.painted_at = 0.0
        live.on_partial(job_id, segments)
        live.on_job_done(job_id)
        check(sent)

    def check(sent):
        if overlay.painted_at:
            times[extra].append((overlay.painted_at - sent) * 1000)
            waiting.quit()
        else:
            QTimer.singleShot(0, lambda: check(sent))

    results.partial.connect(arrived, Qt.QueuedConnection)
    for number in range(2 * count):
        if number % TURN == 0:
            extra = number // TURN % 2 == 1
            if extra:
                refresh()
                timer.start()
            else:
                timer.stop()
        text = f"The ferry number {number} leaves at dawn."
        live._pending = True
        live.tick(next(clock))
        live.on_ocr_done(jobs[-1].id, [[*still, Paragraph("text", text, [text], *BOX, line_height=40)]])
        job = jobs[-1]

        def translate(job=job, text=text, number=number, pause=rng.uniform(*PAUSE_S)):
            time.sleep(pause)
            done = [[Segment("text", text, f"Chuyến phà số {number} rời bến lúc bình minh.", BOX)]]
            results.partial.emit(job.id, done, time.perf_counter())

        threading.Thread(target=translate, daemon=True).start()
        waiting.exec()
        qt.processEvents()
        assert len(live.preview_segments()) == blocks
        jobs.clear()
    timer.stop()
    live.stop()
    window.hide()
    return times, refreshes


if __name__ == "__main__":
    raise SystemExit(main())
