import pytest
from PIL import Image
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QSystemTrayIcon

from app.config import Config
from app.gui.worker import Job
from app.pipeline import Segment


class FakeWorker(QObject):
    ready = Signal()
    failed = Signal(str)
    progress = Signal(int, int)
    job_started = Signal(int)
    segment = Signal(int, object)
    job_done = Signal(int, object)
    job_failed = Signal(int, str)
    ocr_done = Signal(int, object)
    partial = Signal(int, object)
    notice = Signal(str)
    stage = Signal(str)
    prepared = Signal(str)
    so_far = Signal(int, object)
    used = Signal(str, str, str)
    fallback = Signal(str, str, str, str)
    translator_works = Signal(str)

    def __init__(self):
        super().__init__()
        self.answers = True  # False: busy, a set_game job is not done yet
        self.jobs: list[Job] = []
        self.all_jobs: list[Job] = []
        self.stopped: list[str | None] = []

    def stop_sending(self, game=None):
        self.stopped.append(game)

    def submit(self, job):
        self.all_jobs.append(job)
        if job.mode not in ("set_game", "correct"):  # control jobs: see all_jobs
            self.jobs.append(job)
        if job.mode == "set_game" and self.answers:
            self.job_done.emit(job.id, [])


class FakeThread:
    def __init__(self):
        self.stopped = False

    def quit(self):
        self.stopped = True

    def wait(self, ms=0):
        return True


class WorkerFactory:
    def __init__(self):
        self.workers: list[FakeWorker] = []

    def __call__(self, pipeline_factory, connect=None):
        w = FakeWorker()
        if connect:
            connect(w)
        self.workers.append(w)
        return FakeThread(), w


class FakeHotkeys(QObject):
    triggered = Signal(str)

    def __init__(self, ok=True):
        super().__init__()
        self.ok = ok
        self.registered = []

    def register(self, name, combo):
        self.registered.append((name, combo))
        return self.ok

    def close(self):
        pass


class FakeSelector(QObject):
    selected = Signal(tuple)
    cancelled = Signal()

    def __init__(self):
        super().__init__()
        self.begun = 0

    def begin(self):
        self.begun += 1


class Foreground:
    """Fake foreground-window lookup: `.game` is what current_game() returns; windows by exe for game_window()."""

    def __init__(self):
        self.game = None
        self.windows = {}

    def current(self):
        return self.game

    def window(self, exe):
        return self.windows.get(exe)


def game(exe="game.exe", client=(0, 0, 1920, 1080), title="Game", minimized=False):
    from app.gui.foreground import GameWindow

    return GameWindow(1, exe, title, client, minimized)


def _app(qtbot, ok=True, tmp_path=None, fg=None, window_at=None, capture_backend=None):
    from app.main import TrayApp

    cfg = Config()
    if tmp_path is not None:
        cfg.paths.data_dir = str(tmp_path)
    factory, hotkeys, selector = WorkerFactory(), FakeHotkeys(ok), FakeSelector()
    captures = []

    def capture(x, y, w, h):
        captures.append((x, y, w, h))
        return Image.new("RGB", (max(w, 1), max(h, 1)))

    fg = fg or Foreground()
    app = TrayApp(cfg, worker_factory=factory, hotkeys=hotkeys, selector=selector, capture=capture,
                  monitor_at=lambda x, y: (0, 0, 1920, 1080), cursor=lambda: (500, 500), capture_delay_ms=0,
                  foreground=fg.current, window_of=fg.window, timers=False, window_at=window_at,
                  capture_backend=capture_backend)
    # no test asks Hugging Face for its lists
    app._models_page.fetch, app._models_page.background = lambda url, **_: [], False
    app._subtitles_page.hub = NoHub()
    app.start()
    return app, factory, hotkeys, selector, captures


class NoHub:
    DEFAULT_REPO = "me/subtitles"

    def fetch_index(self, repo):
        return []


SEGS = [Segment("name", "Druvis III", None, (0, 0, 10, 10)),
        Segment("text", "Hello.", "Xin chào.", (0, 20, 100, 40))]


def test_registers_both_hotkeys(qtbot):
    _, _, hotkeys, _, _ = _app(qtbot)
    assert [n for n, _ in hotkeys.registered] == ["translate_region", "translate_fullscreen", "toggle_live", "edit_last"]


def test_region_flow_loading_then_result(qtbot):
    app, factory, hotkeys, selector, captures = _app(qtbot)
    hotkeys.triggered.emit("translate_region")
    assert selector.begun == 1
    selector.selected.emit((10, 10, 200, 100))
    qtbot.waitUntil(lambda: bool(factory.workers[0].jobs), timeout=2000)
    job = factory.workers[0].jobs[0]
    assert job.mode == "region" and captures == [(10, 10, 200, 100)]
    assert "Đang tải model…" in app.region_overlay.text()
    factory.workers[0].ready.emit()
    factory.workers[0].job_done.emit(job.id, SEGS)
    assert "[Druvis III]" in app.region_overlay.text() and "Xin chào." in app.region_overlay.text()


def test_stale_job_result_is_ignored(qtbot):
    app, factory, hotkeys, selector, _ = _app(qtbot)
    factory.workers[0].ready.emit()
    hotkeys.triggered.emit("translate_region")
    selector.selected.emit((10, 10, 200, 100))
    qtbot.waitUntil(lambda: len(factory.workers[0].jobs) == 1, timeout=2000)
    hotkeys.triggered.emit("translate_region")
    selector.selected.emit((20, 20, 200, 100))
    qtbot.waitUntil(lambda: len(factory.workers[0].jobs) == 2, timeout=2000)
    first, second = factory.workers[0].jobs
    factory.workers[0].job_done.emit(first.id, SEGS)
    assert "Xin chào." not in app.region_overlay.text()
    factory.workers[0].job_done.emit(second.id, SEGS)
    assert "Xin chào." in app.region_overlay.text()


def test_fullscreen_flow(qtbot):
    app, factory, hotkeys, _, captures = _app(qtbot)
    factory.workers[0].ready.emit()
    hotkeys.triggered.emit("translate_fullscreen")
    qtbot.waitUntil(lambda: bool(factory.workers[0].jobs), timeout=2000)
    job = factory.workers[0].jobs[0]
    assert job.mode == "fullscreen" and job.origin == (0, 0) and captures == [(0, 0, 1920, 1080)]
    factory.workers[0].segment.emit(job.id, SEGS[1])
    assert len(app.fullscreen_overlay.blocks) == 1 and app.fullscreen_overlay.translating
    factory.workers[0].job_done.emit(job.id, SEGS)
    assert not app.fullscreen_overlay.translating


def test_worker_failure_offers_retry(qtbot):
    app, factory, _, _, _ = _app(qtbot)
    factory.workers[0].failed.emit("No translation model in X")
    assert app.retry_action.isVisible() and "Lỗi" in app.status_action.text()
    app.retry_action.trigger()
    assert len(factory.workers) == 2


def test_job_failure_shows_error(qtbot):
    app, factory, hotkeys, selector, _ = _app(qtbot)
    factory.workers[0].ready.emit()
    hotkeys.triggered.emit("translate_region")
    selector.selected.emit((10, 10, 200, 100))
    qtbot.waitUntil(lambda: bool(factory.workers[0].jobs), timeout=2000)
    factory.workers[0].job_failed.emit(factory.workers[0].jobs[0].id, "boom")
    assert "boom" in app.region_overlay.text()


def test_choosing_a_model_in_the_tray_keeps_the_worker(qtbot, monkeypatch):
    app, factory, _, _, _ = _app(qtbot)
    monkeypatch.setattr(app, "_model_ready", lambda model_id: True)
    before = app.config.translator.model
    other = next(key for key in app.model_actions if key[0] == "local" and key[1] != before)
    app.model_actions[other].trigger()
    assert app._window_profile().translator() == other and len(factory.workers) == 1
    assert app.config.translator.model == before  # the app-wide model stays: the one to fall back to


def test_progress_updates_status(qtbot):
    app, factory, _, _, _ = _app(qtbot)
    factory.workers[0].progress.emit(120_000_000, 439_000_000)
    assert "120/439 MB" in app.status_action.text()
    factory.workers[0].ready.emit()
    assert "Sẵn sàng" in app.status_action.text()


def test_hotkey_failure_notifies(qtbot):
    app, _, _, _, _ = _app(qtbot, ok=False)
    assert "Ctrl+Alt+T" in app.last_message and "Ctrl+Alt+F" in app.last_message


def test_self_test(capsys):
    from app.main import main

    assert main(["--self-test"]) == 0
    assert "OK" in capsys.readouterr().out


def test_self_test_builds_the_claude_client_without_a_request(monkeypatch, capsys):
    import socket

    import anthropic

    from app.main import main

    built, real = [], anthropic.Anthropic.__init__
    monkeypatch.setattr(anthropic.Anthropic, "__init__", lambda self, **kw: (built.append(1), real(self, **kw))[1])
    monkeypatch.setattr(socket.socket, "connect", lambda *a: pytest.fail("the self-test asked a server"))
    assert main(["--self-test"]) == 0
    assert built == [1] and f"anthropic {anthropic.__version__}" in capsys.readouterr().out


def test_the_app_listens_for_a_second_start_before_it_is_built(monkeypatch):
    """Building it takes seconds; a start in that time must find it instead of becoming a second app."""
    import app.main as m
    from app import single_instance

    order, shown = [], []

    class Tray:
        def __init__(self, config):
            order.append("build")
            shown.append(on_show[0]())  # a second start already asks for the window

        def show_window(self):
            order.append("show")

        def start(self):
            order.append("start")

    on_show = []
    monkeypatch.setattr(single_instance, "signal_running", lambda name: False)
    monkeypatch.setattr(single_instance, "listen", lambda name, show: (order.append("listen"), on_show.append(show)))
    monkeypatch.setattr(m, "TrayApp", Tray)
    monkeypatch.setattr(m.QApplication, "exec", lambda *a: on_show[0]() or 0)
    assert m.main([]) == 0
    assert order == ["listen", "build", "start", "show"]  # start() shows the window; later starts show it again


def test_self_test_writes_report_file(tmp_path):
    from app.main import main

    report = tmp_path / "r.txt"
    assert main(["--self-test", str(report)]) == 0
    assert report.read_text(encoding="utf-8").startswith("OK")


def test_self_test_failure_is_reported_not_raised(tmp_path, monkeypatch):
    import app.main as m

    def boom(model_dir=None):
        raise ImportError("ctranslate2 missing")

    monkeypatch.setattr(m, "self_test", boom)
    report = tmp_path / "r.txt"
    assert m.main(["--self-test", str(report)]) == 1
    assert "ctranslate2 missing" in report.read_text(encoding="utf-8")


def test_retired_worker_signals_are_ignored(qtbot):
    app, factory, _, _, _ = _app(qtbot)
    old = factory.workers[0]
    app.restart_worker()
    old.progress.emit(1, 2)
    old.ready.emit()
    assert not app.ready and "1/0 MB" not in app.status_action.text()
    old.failed.emit("old model broke")
    assert app.error is None and not app.retry_action.isVisible()
    factory.workers[1].ready.emit()
    assert app.ready and "Sẵn sàng" in app.status_action.text()


def test_quit_waits_for_threads_and_force_exits_if_stuck(qtbot, monkeypatch):
    import app.main as m

    app, factory, _, _, _ = _app(qtbot)
    exits = []
    monkeypatch.setattr(m.QApplication, "quit", staticmethod(lambda: None))
    app._exit = lambda code: exits.append(code)
    waited = []
    app._thread.wait = lambda ms=0: (waited.append(ms), False)[1]  # still loading a model
    app.quit()
    assert waited and waited[0] > 0
    assert exits == [0]


def test_quit_from_tray_shares_deadline_and_clears_overlays(qtbot, monkeypatch):
    import app.main as m

    app, _, hotkeys, _, _ = _app(qtbot)
    calls = []
    hotkeys.close = lambda: calls.append("hotkeys")
    overlay = type("Overlay", (), {"close": lambda self: calls.append("overlay")})()
    app.region_overlay = overlay
    retired = FakeThread()
    app._retired.append((retired, None))
    app._thread.wait = lambda ms: calls.append(("active", ms)) or True
    retired.wait = lambda ms: calls.append(("retired", ms)) or True
    remaining = iter((1200, 40))
    monkeypatch.setattr(m, "remaining_ms", lambda deadline: next(remaining), raising=False)
    monkeypatch.setattr(m.QApplication, "quit", staticmethod(lambda: calls.append("quit")))

    next(action for action in app.tray.contextMenu().actions() if action.text() == "Thoát").trigger()
    next(a for a in app._menu.actions() if a.text() == "Thoát").trigger()

    assert calls == ["overlay", "hotkeys", ("active", 1200), ("retired", 40), "quit"]
    assert not app.tray.isVisible() and not app.window.isVisible()


class FakeCaptureBackend:
    def __init__(self):
        from app.screen_session import CaptureSource

        self.sources = [CaptureSource("target-a", "window", "Window A", (20, 30, 160, 100)),
                        CaptureSource("target-b", "monitor", "Monitor B", (60, 40, 200, 150))]
        self.closed = []
        self.frame_state = "ready"
        self.revision = 1
        self.snapshots = 0

    def list_sources(self):
        return self.sources

    def open(self, token):
        return f"session-{token}"

    def read(self, source_id, *, wait=0, after=0.0):
        from app.wgc_capture import CaptureFrame

        if self.frame_state != "ready":
            return self.frame_state, None
        return self._ready(source_id)

    def snapshot(self, source_id):
        self.snapshots += 1
        return self._ready(source_id)

    def _ready(self, source_id):
        from app.wgc_capture import CaptureFrame

        target = next(s for s in self.sources if source_id.endswith(s.source_id))
        bounds = target.bounds
        return "ready", CaptureFrame(source_id, self.revision, bounds, 1, Image.new("RGB", bounds[2:], "red"))

    def close(self, source_id):
        self.closed.append(source_id)


def test_selected_window_is_cropped_and_not_replaced_by_foreground(qtbot, tmp_path):
    from app.gui.source_picker import RegionPicker, SourcePicker
    from app.screen_session import NormalizedRegion

    fg = Foreground()
    backend = FakeCaptureBackend()
    app, factory, hotkeys, _, old_captures = _app(qtbot, tmp_path=tmp_path, fg=fg, capture_backend=backend)
    source = app.selected_capture
    app._live_timer_enabled = False
    factory.workers[0].ready.emit()
    hotkeys.triggered.emit("translate_region")
    qtbot.waitUntil(lambda: isinstance(source.dialog, SourcePicker) and source.dialog.sources.count() == 2)
    source.dialog.sources.setCurrentRow(0)
    source.dialog.accept()
    qtbot.waitUntil(lambda: isinstance(source.dialog, RegionPicker))
    source.dialog._selected(NormalizedRegion(0.25, 0.2, 0.75, 0.8))
    source.dialog.accept()
    qtbot.waitUntil(lambda: any(job.mode == "region" for job in factory.workers[0].jobs))
    job = next(job for job in factory.workers[0].jobs if job.mode == "region")
    assert job.image.size == (80, 60) and job.origin == (60, 50) and not old_captures
    fg.game = game(exe="different.exe")
    app._check_foreground()
    assert source.source.label == "Window A"
    ticket = app._selected_ticket
    backend.frame_state = "waiting"
    source._poll_frame()
    qtbot.waitUntil(lambda: source.status == "waiting")
    assert app._selected_ticket is ticket
    backend.frame_state = "ready"
    backend.revision += 1
    source._poll_frame()
    qtbot.waitUntil(lambda: app._selected_ticket is None)
    factory.workers[0].segment.emit(job.id, SEGS[1])
    assert not app._selected_overlays
    source.shutdown()


def test_selected_monitor_live_survives_cancel_then_pauses_and_resumes(qtbot, tmp_path):
    from app.gui.source_picker import SourcePicker

    backend = FakeCaptureBackend()
    app, factory, _, _, old_captures = _app(qtbot, tmp_path=tmp_path, capture_backend=backend)
    source = app.selected_capture
    app._live_timer_enabled = False
    factory.workers[0].ready.emit()
    app.set_window_scope("screen")
    app.toggle_live()
    qtbot.waitUntil(lambda: isinstance(source.dialog, SourcePicker) and source.dialog.sources.count() == 2)
    source.dialog.sources.setCurrentRow(1)
    source.dialog.accept()
    qtbot.waitUntil(lambda: app.live is not None and app.live.running)
    original = app.live
    app._choose_source()
    source.dialog.reject()
    assert app.live is original and app.live.running and source.source.kind == "monitor"
    assert app.live.regions == [(60, 40, 200, 150)] and not old_captures
    backend.frame_state = "paused"
    source._poll_frame()
    qtbot.waitUntil(lambda: source.status == "paused")
    assert app.live is original and app._selected_live
    backend.frame_state = "ready"
    source._poll_frame()
    qtbot.waitUntil(lambda: source.status == "ready")
    assert app.live is original and app.live.running
    assert app.live.regions == [(60, 40, 200, 150)]
    app.stop_live()
    assert not app._selected_live
    source.shutdown()


def _selected_monitor_live(qtbot, tmp_path):
    from app.gui.source_picker import SourcePicker

    backend = FakeCaptureBackend()
    app, factory, _, _, _ = _app(qtbot, tmp_path=tmp_path, capture_backend=backend)
    source = app.selected_capture
    app._live_timer_enabled = False
    factory.workers[0].ready.emit()
    app.set_window_scope("screen")
    app.toggle_live()
    qtbot.waitUntil(lambda: isinstance(source.dialog, SourcePicker) and source.dialog.sources.count() == 2)
    source.dialog.sources.setCurrentRow(1)
    source.dialog.accept()
    qtbot.waitUntil(lambda: app.live is not None and app.live.running)
    return app, backend, source


def test_waiting_status_never_restarts_live(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    original = app.live
    backend.frame_state = "waiting"
    source._poll_frame()
    qtbot.waitUntil(lambda: source.status == "waiting")
    assert app.live is original and app.live.running and source.frame is not None
    backend.frame_state = "ready"
    source._poll_frame()
    qtbot.waitUntil(lambda: source.status == "ready")
    assert app.live is original and app.live.running and source.frame is not None
    source.shutdown()


def test_minimized_source_pauses_the_same_live_and_resumes_it(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    original = app.live
    backend.frame_state = "paused"
    source._poll_frame()
    qtbot.waitUntil(lambda: source.status == "paused")
    assert app.live is original and app.live._frame_provider() is None
    backend.frame_state = "ready"
    source._poll_frame()
    qtbot.waitUntil(lambda: app.live._frame_provider() is not None)
    assert app.live is original
    source.shutdown()


def test_unblocked_still_screen_reads_a_snapshot(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    original = app.live
    backend.frame_state = "waiting"
    source.can_read = lambda s: False
    source._poll_frame()
    assert source.status == "blocked" and app.live is original and app.live._frame_provider() is None
    source.can_read = lambda s: True
    source._poll_frame()
    qtbot.waitUntil(lambda: backend.snapshots == 1 and source.status == "ready")
    assert source._poll.isActive() and app.live is original and app.live._frame_provider() is not None
    source.shutdown()


def test_live_recovers_from_block_on_its_own_with_one_snapshot(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    original = app.live
    backend.frame_state = "waiting"
    source.can_read = lambda s: False
    qtbot.waitUntil(lambda: source.status == "blocked")
    assert source._poll.isActive() and app.live._frame_provider() is None
    qtbot.wait(800)
    assert backend.snapshots == 0
    source.can_read = lambda s: True
    source.read_once(lambda frame, error: None)
    source._poll.timeout.emit()
    qtbot.waitUntil(lambda: backend.snapshots == 1 and source.status in ("ready", "waiting"))
    qtbot.waitUntil(lambda: app.live._frame_provider() is not None)
    qtbot.wait(800)
    assert backend.snapshots == 1 and app.live is original and app.live.running
    source.shutdown()


def test_blocked_source_recovers_by_timer_alone(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    original = app.live
    backend.frame_state = "waiting"
    source.can_read = lambda s: False
    qtbot.waitUntil(lambda: source.status == "blocked")
    source.can_read = lambda s: True
    qtbot.waitUntil(lambda: backend.snapshots == 1 and app.live._frame_provider() is not None)
    qtbot.wait(800)
    assert backend.snapshots == 1 and app.live is original and app.live.running
    source.shutdown()


def test_tray_hide_reopen_and_exit_repeatedly(qtbot, monkeypatch, tmp_path):
    import app.main as main
    from time import monotonic

    exits = []
    monkeypatch.setattr(main.QApplication, "quit", staticmethod(lambda: exits.append(True)))
    for index in range(10):
        app, factory, hotkeys, selector, _ = _app(qtbot, tmp_path=tmp_path / str(index))
        app._live_timer_enabled = False
        app.set_window_scope("screen")
        app.start_live()
        factory.workers[0].ready.emit()
        assert app.live.running
        if index < 5:
            app.live.tick(1000)
        start = monotonic()
        app.window.close()
        assert not app.window.isVisible() and app.tray.isVisible() and monotonic() - start < 2
        start = monotonic()
        app.open_action.trigger()
        assert app.window.isVisible() and monotonic() - start < 2
        start = monotonic()
        next(a for a in app._menu.actions() if a.text() == "Thoát").trigger()
        assert not app.window.isVisible() and not app.tray.isVisible() and monotonic() - start < 5
        assert app.live is None or not app.live.running
    assert len(exits) == 10


def test_capture_scope_matrix(qtbot, tmp_path):
    from dataclasses import replace
    from itertools import product
    from app.screen_session import NormalizedRegion

    for i, (source_index, scope, live) in enumerate(product((0, 1), ("region", "whole"), (False, True))):
        backend = FakeCaptureBackend()
        app, factory, _, _, desktop_reads = _app(qtbot, tmp_path=tmp_path / str(i), capture_backend=backend)
        app._live_timer_enabled = False
        factory.workers[0].ready.emit()
        candidate = backend.sources[source_index]
        source = replace(candidate, source_id=backend.open(candidate.source_id))
        status, frame = backend.read(source.source_id)
        region = NormalizedRegion(0.25, 0.2, 0.75, 0.8) if scope == "region" else None
        app.selected_capture._commit(source, status, frame, scope, None)
        app.selected_capture.regions = [region] if region else []
        left, top, width, height = frame.bounds
        x, y, w, h = region.pixels(width, height) if region else (0, 0, width, height)
        if live:
            app.toggle_live()
            app.live.tick(1000)
            job = next(job for job in factory.workers[0].jobs if job.mode == "live_ocr")
            assert app.live.regions == [(left + x, top + y, w, h)]
            assert job.images[0].size == (w, h)
        else:
            app._translate_selected()
            mode = "region" if region else "fullscreen"
            qtbot.waitUntil(lambda: any(job.mode == mode for job in factory.workers[0].jobs))
            job = next(job for job in factory.workers[0].jobs if job.mode == mode)
            assert job.origin == (left + x, top + y) and job.image.size == (w, h)
        assert not desktop_reads
        app.stop_live()
        app.selected_capture.shutdown()


def _committed_source(qtbot, tmp_path):
    from dataclasses import replace

    backend = FakeCaptureBackend()
    app, factory, _, _, _ = _app(qtbot, tmp_path=tmp_path, capture_backend=backend)
    app._live_timer_enabled = False
    factory.workers[0].ready.emit()
    candidate = backend.sources[1]
    selected = replace(candidate, source_id=backend.open(candidate.source_id))
    status, frame = backend.read(selected.source_id)
    app.selected_capture._commit(selected, status, frame, "whole", None)
    qtbot.waitUntil(lambda: any(j.mode == "prepare" for j in factory.workers[0].jobs))  # sent once the commit is over
    return app, factory


def test_live_press_prepares_and_shows_stages_until_ready(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    app.show_window()
    app.toggle_live()
    worker = factory.workers[0]
    assert any(j.mode == "prepare" and j.payload == {"mode": "live"} for j in worker.jobs)
    modes = [j.mode for j in worker.all_jobs]
    last_prepare = len(modes) - 1 - modes[::-1].index("prepare")
    assert "set_game" in modes[:last_prepare]  # the mode context reaches the worker first
    worker.progress.emit(120_400_000, 300_000_000)
    assert app.window.home.status_label.text() == "Đang tải model dịch… 120/300 MB"
    assert app.window.home.loading_bar.isVisible() and app.window.home.loading_bar.value() == 120
    worker.stage.emit("Đang khởi động OCR…")
    assert app.window.home.status_label.text() == "Đang khởi động OCR…"
    assert app.window.home.loading_bar.maximum() == 0                     # busy, no total
    worker.stage.emit("Sẵn sàng")
    assert not app.window.home.loading_bar.isVisible()
    job = next(j for j in worker.jobs if j.mode == "prepare" and j.payload == {"mode": "live"})
    worker.job_done.emit(job.id, [])
    assert app._selected_live and app.live is not None and app.live.running
    app.stop_live()
    app.selected_capture.shutdown()


def test_a_failed_prepare_shows_the_error_and_retry(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    app.show_window()
    app.toggle_live()
    worker = factory.workers[0]
    job = next(j for j in worker.jobs if j.mode == "prepare" and j.payload == {"mode": "live"})
    worker.stage.emit("Đang nạp model dịch…")
    assert app.window.home.loading_bar.isVisible()
    worker.job_failed.emit(job.id, "mạng lỗi")
    assert "mạng lỗi" in app.window.home.status_label.text() and app.retry_action.isVisible()
    assert not app.window.home.loading_bar.isVisible()
    app.stop_live()
    app.selected_capture.shutdown()


def test_a_later_successful_prepare_clears_the_prepare_error_and_one_shot_runs(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    app.show_window()
    worker = factory.workers[0]
    first = next(j for j in worker.jobs if j.mode == "prepare")
    worker.job_failed.emit(first.id, "mạng lỗi")
    assert "mạng lỗi" in app.window.home.status_label.text() and app.retry_action.isVisible()
    assert app.error is None  # a failed prepare is not a broken pipeline: nothing is blocked
    app._read_selected_once()
    again = [j for j in worker.jobs if j.mode == "prepare" and j.id != first.id]
    assert len(again) == 1 and again[0].payload == {"mode": "one_shot"}
    worker.stage.emit("Đang nạp model dịch…")
    worker.stage.emit("Sẵn sàng")
    worker.prepared.emit("one_shot")
    worker.job_done.emit(again[0].id, [])
    assert not app.retry_action.isVisible() and "mạng lỗi" not in app.status_action.text()
    qtbot.waitUntil(lambda: any(j.mode in ("region", "fullscreen") for j in worker.jobs))
    app.selected_capture.shutdown()


def test_a_second_translate_press_sends_no_prepare(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    worker = factory.workers[0]
    first = next(j for j in worker.jobs if j.mode == "prepare")
    worker.job_done.emit(first.id, [])
    app._read_selected_once()
    app._read_selected_once()
    assert [j.id for j in worker.jobs if j.mode == "prepare"] == [first.id]
    app.selected_capture.shutdown()


def test_ready_stage_restores_the_ready_line(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    worker = factory.workers[0]
    worker.stage.emit("Đang nạp model dịch…")
    worker.stage.emit("Sẵn sàng")
    assert app.status_action.text() == "Sẵn sàng"
    app.selected_capture.shutdown()


def test_one_shot_prepare_done_is_not_a_no_text_result(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    app._read_selected_once()
    worker = factory.workers[0]
    job = next(j for j in worker.jobs if j.mode == "prepare" and j.payload == {"mode": "one_shot"})
    worker.job_done.emit(job.id, [])
    assert "Không tìm thấy chữ" not in app.window.home.status_label.text()
    app.selected_capture.shutdown()


def test_choosing_a_source_prepares_one_shot(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    assert any(j.mode == "prepare" and j.payload == {"mode": "one_shot"} for j in factory.workers[0].jobs)
    app.selected_capture.shutdown()


def test_live_pressed_with_no_source_prepares_only_live(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    qtbot.wait(20)  # anything deferred past the source commit has run
    prepares = [j.payload["mode"] for j in app.worker.all_jobs if j.mode == "prepare"]
    assert prepares == ["live"]  # never a one-shot load (e.g. CT2) ahead of an online Live
    app.stop_live()
    source.shutdown()


def test_a_download_outside_prepare_ends_the_loading_bar(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    app.show_window()
    worker = app.worker
    for job in [j for j in worker.jobs if j.mode == "prepare"]:
        worker.job_done.emit(job.id, [])
    # an online provider falling back to the local model downloads it inside a translation job
    worker.progress.emit(120_000_000, 300_000_000)
    assert app.window.home.loading_bar.isVisible()
    worker.progress.emit(300_000_000, 300_000_000)
    assert not app.window.home.loading_bar.isVisible()
    app._capture_status("Không có bản dịch.")
    assert app.window.home.status_label.text() == "Live đang chạy · Không có bản dịch."
    app.stop_live()
    source.shutdown()


def test_a_translation_job_that_ends_mid_download_ends_the_loading_bar(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    app.show_window()
    worker = factory.workers[0]
    first = next(j for j in worker.jobs if j.mode == "prepare")
    worker.job_done.emit(first.id, [])
    app._read_selected_once()
    qtbot.waitUntil(lambda: any(j.mode in ("region", "fullscreen") for j in worker.jobs))
    job = next(j for j in worker.jobs if j.mode in ("region", "fullscreen"))
    worker.progress.emit(120_000_000, 300_000_000)
    assert app.window.home.loading_bar.isVisible()
    worker.job_failed.emit(job.id, "mạng lỗi")
    assert not app.window.home.loading_bar.isVisible()
    app.selected_capture.shutdown()


def test_a_finished_download_inside_prepare_shows_the_model_stage(qtbot, tmp_path):
    from app import loading

    app, factory = _committed_source(qtbot, tmp_path)
    app.show_window()
    worker = factory.workers[0]
    worker.progress.emit(300_000_000, 300_000_000)
    assert app.window.home.status_label.text() == loading.MODEL  # CT2 now loads into memory
    assert app.window.home.loading_bar.isVisible() and app.window.home.loading_bar.maximum() == 0
    app.selected_capture.shutdown()


def test_retry_after_a_failed_one_shot_prepare_prepares_again(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    first = next(j for j in factory.workers[0].jobs if j.mode == "prepare")
    factory.workers[0].job_failed.emit(first.id, "mạng lỗi")
    app.restart_worker()
    assert [j.payload for j in factory.workers[1].jobs if j.mode == "prepare"] == [{"mode": "one_shot"}]
    app.selected_capture.shutdown()


def test_a_broken_pipeline_is_announced_once(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    worker = factory.workers[0]
    told = []
    app.notify = told.append
    first = next(j for j in worker.jobs if j.mode == "prepare")
    worker.failed.emit("không dựng được pipeline")
    worker.job_failed.emit(first.id, "không dựng được pipeline")
    assert told == ["không dựng được pipeline"]
    app.selected_capture.shutdown()


def test_changing_the_translator_while_live_runs_prepares_live_again(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    worker = app.worker
    for job in [j for j in worker.jobs if j.mode == "prepare"]:
        worker.job_done.emit(job.id, [])
    before = [j.id for j in worker.jobs if j.mode == "prepare"]
    from app.secrets import KeyStore

    KeyStore(tmp_path).set("gemini", "AIza-1")  # a cloud translator that is ready: no download, no settings page
    assert app._window_profile().translator() == ("local", "")
    app.select_translator("gemini", "")
    again = [j for j in worker.jobs if j.mode == "prepare" and j.id not in before]
    assert [j.payload for j in again] == [{"mode": "live"}]
    app.stop_live()
    source.shutdown()


def test_paused_then_blocked_shows_the_blocked_guidance_on_the_same_live(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    original = app.live
    backend.frame_state = "paused"
    source._poll_frame()
    qtbot.waitUntil(lambda: source.status == "paused")
    assert "Live sẽ tiếp tục" in app._capture_message
    source.can_read = lambda _: False
    source._poll_frame()
    assert source.status == "blocked"
    assert "chọn cửa sổ" in app._capture_message
    assert app.live is original
    app.stop_live()
    source.shutdown()


def test_full_source_batches_overlay_positions_and_skips_the_covered_text(qtbot, tmp_path):
    from dataclasses import replace

    backend = FakeCaptureBackend()
    app, factory, _, _, _ = _app(qtbot, tmp_path=tmp_path, capture_backend=backend)
    capture = app.selected_capture
    worker = factory.workers[0]
    worker.ready.emit()
    candidate = backend.sources[0]
    selected = replace(candidate, source_id=backend.open(candidate.source_id))
    status, frame = backend.read(selected.source_id)
    capture._commit(selected, status, frame, "whole", None)
    app._translate_selected()
    qtbot.waitUntil(lambda: any(job.mode == "fullscreen" for job in worker.jobs))
    job = next(job for job in worker.jobs if job.mode == "fullscreen")
    assert job.desktop
    capture.frame = replace(capture.frame, covered=((120, 40, 50, 40),))
    mail = Segment("text", "Mail", "Thư", (12, 14, 48, 28))
    tasks = Segment("text", "Tasks", "Việc", (70, 14, 98, 28))
    covered = Segment("text", "Archive", "Lưu trữ", (105, 14, 148, 28))
    worker.segment.emit(job.id, mail)
    assert not app._selected_overlays
    worker.so_far.emit(job.id, [mail])  # Hy-MT: what is ready so far
    overlay, = app._selected_overlays.values()
    assert overlay.segments == [mail] and overlay.translating and overlay.isVisible()
    assert app._capture_message == "Đang dịch…" and not app._last_segments
    overlay.hide()  # closed by the user: it does not come back
    worker.job_done.emit(job.id, [mail, tasks, covered])
    assert list(app._selected_overlays.values()) == [overlay] and not overlay.isVisible() and not overlay.translating
    assert overlay.segments == [mail, tasks]
    assert [block.source.x() for block in overlay.blocks] == [32, 90]
    app._close_overlays()
    capture.shutdown()


def test_sentences_that_are_shown_stay_when_the_next_one_fails(qtbot, tmp_path):
    from dataclasses import replace

    backend = FakeCaptureBackend()
    app, factory, _, _, _ = _app(qtbot, tmp_path=tmp_path, capture_backend=backend)
    capture, worker = app.selected_capture, factory.workers[0]
    worker.ready.emit()
    candidate = backend.sources[0]
    selected = replace(candidate, source_id=backend.open(candidate.source_id))
    capture._commit(selected, *backend.read(selected.source_id), "whole", None)

    def press(n):
        app._translate_selected()
        qtbot.waitUntil(lambda: sum(job.mode == "fullscreen" for job in worker.all_jobs) == n)
        return [job for job in worker.all_jobs if job.mode == "fullscreen"][-1]

    job = press(1)
    mail = Segment("text", "Mail. Gone.", "Thư. …", (12, 14, 48, 28), sentences=(("Mail.", "Thư."),))
    worker.so_far.emit(job.id, [mail])
    worker.job_failed.emit(job.id, "hỏng")
    overlay, = app._selected_overlays.values()
    assert overlay.isVisible() and not overlay.translating and overlay.segments == [mail]
    assert app._capture_message == "Lỗi dịch: hỏng" and app._capture_failed
    assert [(e.source, e.translation) for g in app.history.games() for e in app.history.entries(g)] == [("Mail.", "Thư.")]
    job = press(2)  # nothing of the last press is left for one that fails at once
    worker.job_failed.emit(job.id, "hỏng")
    assert not app._selected_overlays
    capture.shutdown()


def test_home_switches_between_offline_and_online(qtbot, tmp_path, monkeypatch):
    from app.gui.settings_dialog import load_settings
    from app.secrets import KeyStore
    from app.translate import assets

    installed = False
    monkeypatch.setattr(assets, "hy_mt_ready", lambda _, provider="hy-mt": provider == "hy-mt" and installed)
    def prepare(provider, _, progress=None):
        nonlocal installed
        assert provider == "hy-mt"
        installed = True

    monkeypatch.setattr(assets, "prepare", prepare)
    app, factory, _, _, _ = _app(qtbot, tmp_path=tmp_path, capture_backend=FakeCaptureBackend())
    factory.workers[0].ready.emit()
    window = app.window

    def rows(combo):
        return [combo.itemData(row) for row in range(combo.count())]

    assert ("hy-mt", "") in rows(window.home.translator_picker.combo)  # listed before it is downloaded, with its status
    app.open_models()
    row = app._models_page.rows[("hy-mt", "")]  # Hy-MT is a row of the list, with its status
    row.get_button.click()
    qtbot.waitUntil(lambda: row.status.text().startswith("Đã tải"))
    assert not row.get_button.isVisible()

    def choose(provider, model):
        combo = window.home.translator_picker.combo
        combo.activated.emit(rows(combo).index((provider, model)))

    assert app._profile().translator() == ("local", "")  # downloaded, not chosen
    choose("hy-mt", "")
    assert app._profile().translator() == ("hy-mt", "")
    from app.translate.remote import DEFAULT_MODELS

    KeyStore(tmp_path).set("gemini", "AIza-1")
    app.refresh_window()
    window.home.translator_picker.kinds.buttons["online"].click()
    assert app._profile().translator() == ("gemini", "")
    assert window.home.translator_picker.combo.currentData() == ("gemini", DEFAULT_MODELS["gemini"])
    other = next(m for p, m in rows(window.home.translator_picker.combo) if p == "gemini" and m != DEFAULT_MODELS["gemini"])
    choose("gemini", other)  # one row per suggested model (spec decision 1)
    assert app._profile().translator() == ("gemini", other)
    assert "llm" not in load_settings(tmp_path)  # the game's choice, nothing app-wide
    window.home.translator_picker.kinds.buttons["offline"].click()
    assert app._profile().translator() == ("hy-mt", "")
    assert window.isVisible()
    app.selected_capture.shutdown()


def test_new_selection_closes_previous_result(qtbot):
    app, factory, hotkeys, selector, _ = _app(qtbot)
    factory.workers[0].ready.emit()
    hotkeys.triggered.emit("translate_region")
    selector.selected.emit((10, 10, 200, 100))
    qtbot.waitUntil(lambda: bool(factory.workers[0].jobs), timeout=2000)
    factory.workers[0].job_done.emit(factory.workers[0].jobs[0].id, SEGS)
    assert app.region_overlay.isVisible()
    hotkeys.triggered.emit("translate_region")
    assert not app.region_overlay.isVisible() and selector.begun == 2


def test_fullscreen_closes_overlays_before_capturing(qtbot):
    app, factory, hotkeys, selector, captures = _app(qtbot)
    factory.workers[0].ready.emit()
    hotkeys.triggered.emit("translate_fullscreen")
    first = app.fullscreen_overlay
    seen_visible = []
    original = app._capture
    app._capture = lambda *r: (seen_visible.append(first.isVisible()), original(*r))[1]
    hotkeys.triggered.emit("translate_fullscreen")
    assert seen_visible == [False]


def test_superseded_region_job_clears_its_popup(qtbot):
    app, factory, hotkeys, selector, _ = _app(qtbot)
    hotkeys.triggered.emit("translate_region")
    selector.selected.emit((10, 10, 200, 100))
    qtbot.waitUntil(lambda: bool(factory.workers[0].jobs), timeout=2000)
    region_job = factory.workers[0].jobs[0]
    # Worker not ready yet -> overlay shows "Đang tải model…"
    factory.workers[0].ready.emit()
    assert "Đang tải model…" in app.region_overlay.text()
    hotkeys.triggered.emit("translate_fullscreen")
    factory.workers[0].job_failed.emit(region_job.id, "superseded")
    assert app._region_job is None and not app.region_overlay.isVisible()


def _live_app(qtbot, tmp_path, current=None):
    fg = Foreground()
    fg.game = current
    if current is not None:
        fg.windows[current.exe] = current
    app, factory, hotkeys, selector, captures = _app(qtbot, tmp_path=tmp_path, fg=fg)
    app._live_timer_enabled = False
    return app, factory, hotkeys, selector, captures, fg


def _saved(tmp_path, exe="game.exe", **kw):
    from app.profiles import Profile, ProfileStore

    store = ProfileStore(tmp_path / "profiles")
    store.save(Profile(exe, "Game", **kw))
    return store


def test_toggle_live_without_regions_opens_selector_and_saves_the_game_profile(qtbot, tmp_path):
    from app.profiles import ProfileStore

    app, factory, hotkeys, selector, _, _ = _live_app(qtbot, tmp_path, game(client=(0, 0, 1000, 500)))
    hotkeys.triggered.emit("toggle_live")
    assert selector.begun == 1 and app.live is None
    selector.selected.emit((100, 400, 800, 100))
    p = ProfileStore(tmp_path / "profiles").get("game.exe")
    assert p.name == "Game" and p.regions == [(0.1, 0.8, 0.8, 0.2)]
    assert app.live.running and app.live_action.isChecked() and app.live.regions == [(100, 400, 800, 100)]
    assert [j.mode for j in factory.workers[0].all_jobs] == ["set_game"]  # the game's glossary + overrides
    hotkeys.triggered.emit("toggle_live")
    assert not app.live.running and not app.live_action.isChecked()


def test_toggle_live_with_a_saved_profile_starts_directly(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.1, 0.8, 0.8, 0.2)])
    app, _, hotkeys, selector, _, _ = _live_app(qtbot, tmp_path, game(client=(0, 0, 1000, 500)))
    hotkeys.triggered.emit("toggle_live")
    assert selector.begun == 0 and app.live.running and app.live.regions == [(100, 400, 800, 100)]


def test_add_region_and_ignore_region_from_the_tray(qtbot, tmp_path):
    from app.profiles import ProfileStore

    _saved(tmp_path, regions=[(0.1, 0.8, 0.8, 0.2)])
    app, _, hotkeys, selector, _, _ = _live_app(qtbot, tmp_path, game(client=(0, 0, 1000, 500)))
    app._remember_game()
    app.add_live_region()
    selector.selected.emit((0, 0, 500, 50))
    app.add_ignore_region()
    selector.selected.emit((950, 450, 50, 50))
    p = ProfileStore(tmp_path / "profiles").get("game.exe")
    assert p.regions == [(0.1, 0.8, 0.8, 0.2), (0.0, 0.0, 0.5, 0.1)] and p.ignore == [(0.95, 0.9, 0.05, 0.1)]
    app.clear_live_regions()
    assert ProfileStore(tmp_path / "profiles").get("game.exe").regions == []


def test_live_results_reach_the_controller_and_quit_stops_it(qtbot, tmp_path):
    from app.text.postprocess import Paragraph

    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    w = factory.workers[0]
    w.ready.emit()
    hotkeys.triggered.emit("toggle_live")
    app.live.ocr_job = 900
    app.live._ocr_final[900] = True
    w.ocr_done.emit(900, [[Paragraph("text", "Hello.", ["Hello."], 0, 0, 300, 40)]])
    tr = w.jobs[-1]
    assert tr.mode == "live_translate"
    seg = Segment("text", "Hello.", "Xin chào.", (0, 0, 300, 40))
    w.partial.emit(tr.id, [[seg]])
    assert [b.text for b in app.live._overlays[0].blocks.values()] == ["Xin chào."]
    w.job_done.emit(tr.id, [[seg]])
    assert app.live.translate_job is None
    app._exit = lambda code: None
    app.quit()
    assert not app.live.running


def test_screen_scope_needs_no_selection(qtbot, tmp_path):
    from app.profiles import ProfileStore

    app, _, hotkeys, selector, _, _ = _live_app(qtbot, tmp_path, game(client=(100, 100, 800, 600)))
    app._remember_game()
    app.live_scope_actions["screen"].trigger()
    assert ProfileStore(tmp_path / "profiles").get("game.exe").scope == "screen"
    hotkeys.triggered.emit("toggle_live")
    assert selector.begun == 0 and app.live.running and app.live.regions == [(0, 0, 1920, 1080)]
    assert app.live.scope == "screen"


def test_switching_to_another_game_restarts_live_with_its_profile(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    _saved(tmp_path, exe="b.exe", regions=[(0.5, 0.5, 0.5, 0.5)])
    a = game()
    app, factory, hotkeys, _, _, fg = _live_app(qtbot, tmp_path, a)
    hotkeys.triggered.emit("toggle_live")
    old = app.live._overlays[0]
    b = game("b.exe", client=(0, 0, 1000, 1000))
    fg.game, fg.windows["b.exe"] = b, b
    app._check_foreground()
    assert app.live.running and app.live.regions == [(500, 500, 500, 500)]
    assert not old.isVisible()
    sets = [j for j in factory.workers[0].all_jobs if j.mode == "set_game"]
    assert [j.payload["game"] for j in sets] == ["game.exe", "b.exe"]
    fg.game = None  # our own window / the desktop: Live stays on b.exe
    app._check_foreground()
    assert app.live.regions == [(500, 500, 500, 500)]


def test_minimized_game_pauses_live(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, _, captures, fg = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("toggle_live")
    fg.windows["game.exe"] = game(minimized=True)
    n = len(captures)
    app.live.tick(0)
    assert len(captures) == n and "thu nhỏ" in app.last_message


def test_edit_last_without_results_says_so(qtbot, tmp_path):
    app, _, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("edit_last")
    assert app.last_message == "Chưa có bản dịch nào để sửa."


@pytest.mark.parametrize("style", ["match", "classic"])
def test_live_uses_the_profile_style(qtbot, tmp_path, style):
    from app.profiles import ProfileStore

    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    store = ProfileStore(tmp_path / "profiles")
    p = store.get("game.exe")
    p.style = style
    store.save(p)
    app, _, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("toggle_live")
    assert app.live.style == style


def test_changing_style_keeps_default_monitor_live(qtbot, tmp_path):
    from app.profiles import DEFAULT_ID, ProfileStore

    _saved(tmp_path, exe=DEFAULT_ID, scope="screen", style="classic")
    app, _, hotkeys, _, _, _ = _live_app(qtbot, tmp_path)
    hotkeys.triggered.emit("toggle_live")
    original_regions = app.live.regions
    assert original_regions

    app._monitor_at = lambda *_: (1920, 0, 1920, 1080)
    app.set_style("match")

    assert app.live.running and app.live.regions == original_regions
    assert app.live.style == "match"
    assert ProfileStore(tmp_path / "profiles").get(DEFAULT_ID).style == "match"


def test_i3_a_new_worker_restarts_live_so_no_job_stays_stuck(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("toggle_live")
    app.live.ocr_job = 900
    app.restart_worker()
    assert app.live.running and app.live.ocr_job is None
    assert [j.mode for j in factory.workers[1].all_jobs] == ["set_game"]


def test_i4_one_shot_translation_uses_the_game_profile(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)], overrides={"Hello.": "Chào."})
    app, factory, hotkeys, selector, _, _ = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("translate_region")
    selector.selected.emit((10, 10, 200, 100))
    qtbot.waitUntil(lambda: any(j.mode == "region" for j in factory.workers[0].jobs), timeout=2000)
    modes = [j.mode for j in factory.workers[0].all_jobs]
    assert modes.index("set_game") < modes.index("region")


def test_i5_switching_to_a_game_without_regions_keeps_live_and_no_selector(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    _saved(tmp_path, exe="b.exe")  # no regions
    app, _, hotkeys, selector, _, fg = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("toggle_live")
    b = game("b.exe")
    fg.game, fg.windows["b.exe"] = b, b
    app._check_foreground()
    assert selector.begun == 0 and app.live.running and app._live_game == "game.exe"


def test_settings_page_applies_and_remembers(qtbot, tmp_path, monkeypatch):
    import json

    from app.ocr import engines
    from app.profiles import ProfileStore

    monkeypatch.setattr(engines, "available", lambda name: True)
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("toggle_live")
    app.open_settings()
    page = app._settings_page
    page.scale_changed.emit(1.25)
    page.opacity_changed.emit(1.0)
    page.ocr_scale_changed.emit(2.0)
    page.ocr_changed.emit("one_shot", "rapid")
    assert (app.config.overlay.text_scale, app.config.overlay.opacity, app.config.ocr.upscale) == (1.25, 1.0, 2.0)
    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert (saved["opacity"], saved["ocr_scale"]) == (1.0, 2.0) and "long_text" not in saved
    assert "model" not in saved and len(factory.workers) == 1  # the app-wide model is no setting any more
    assert app.live.running and app.live.style == "match"
    assert ProfileStore(tmp_path / "profiles").get("game.exe").ocr == "rapid"
    sets = [j for j in factory.workers[-1].all_jobs if j.mode == "set_game"]
    assert sets and sets[-1].payload["ocr"] == "rapid"
    factory.workers[-1].notice.emit("RapidOCR không tải được")
    assert app.last_message == "RapidOCR không tải được"


def test_settings_page_saves_the_remote_engine_and_its_key_apart(qtbot, tmp_path):
    import json

    from app.profiles import ProfileStore
    from app.secrets import KeyStore

    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, *_ = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("toggle_live")  # the game is now known
    app.profiles.save(app.profiles.get("game.exe").with_translator("claude"))  # chosen before its key was deleted
    app.open_settings()
    page = app._settings_page
    page.notes.setPlainText("Mira: nữ.")
    page.save_notes()
    page.show_group("keys")
    page.key.setText("sk-ant-SECRET")
    page.model.setCurrentText("claude-haiku-5-5")
    page.limit.setValue(1000)
    page.save_keys()
    assert ProfileStore(tmp_path / "profiles").get("game.exe").translator() == ("claude", "")
    assert KeyStore(tmp_path).get("claude") == "sk-ant-SECRET"
    saved = (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert "SECRET" not in saved and json.loads(saved)["llm"]["models"]["claude"] == "claude-haiku-5-5"
    job = [j for j in factory.workers[-1].all_jobs if j.mode == "set_game"][-1]
    assert job.payload["provider"] == "claude" and "SECRET" not in str(job.payload)
    assert job.payload["llm"] == {"model": "claude-haiku-5-5", "url": "", "daily_limit": 1000, "data_dir": str(tmp_path),
                                  "notes": "Mira: nữ."}
    assert ProfileStore(tmp_path / "profiles").get("game.exe").llm_notes == "Mira: nữ."
    app.window.show_page("home")
    app.open_settings()  # shown again: the key is known to be saved, the provider is the game's
    page.show_group("translator"), page.show_group("keys")
    assert page.provider.currentData() == "claude" and page.delete_key.isEnabled() and page.limit.value() == 1000


def test_m2_a_corrupt_user_glossary_is_kept_aside_not_overwritten(qtbot, tmp_path):
    import json

    app, *_ = _live_app(qtbot, tmp_path, game())
    path = tmp_path / "glossary" / "games" / "game.exe.json"
    path.parent.mkdir(parents=True)
    path.write_text("[1, 2", encoding="utf-8")
    app._save_terms("game.exe", [("Lamplighter", None)])
    assert (path.parent / "game.exe.json.bad").read_text(encoding="utf-8") == "[1, 2"
    assert json.loads(path.read_text(encoding="utf-8"))["entries"][0]["source"] == "Lamplighter"


def test_terms_saved_by_notepad_with_a_byte_order_mark_stay_in_effect(qtbot, tmp_path):
    import json

    from app.glossary import Glossary

    app, *_ = _live_app(qtbot, tmp_path, game())
    path = tmp_path / "glossary" / "games" / "game.exe.json"
    path.parent.mkdir(parents=True)
    text = json.dumps({"entries": [{"source": "Mira", "type": "keep", "case_sensitive": True}]})
    path.write_text(text, encoding="utf-8-sig")
    app._check_foreground()
    app.open_page("terms")
    assert app._terms_page.rows() == [("Mira", None, True)]
    assert app._known_terms("game.exe") == {"Mira"}
    assert Glossary.load(path).protect("Mira waits.") == Glossary.load(_plain(tmp_path, text)).protect("Mira waits.")
    app._save_terms("game.exe", [("Lamplighter", None)])
    assert [e["source"] for e in json.loads(path.read_text(encoding="utf-8"))["entries"]] == ["Mira", "Lamplighter"]
    assert [p.name for p in path.parent.iterdir()] == ["game.exe.json"]  # nothing was set aside


def _plain(tmp_path, text):
    path = tmp_path / "plain.json"
    path.write_text(text, encoding="utf-8")
    return path


def test_m3_a_failed_set_game_is_sent_again(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    w = factory.workers[0]
    hotkeys.triggered.emit("toggle_live")
    first = [j for j in w.all_jobs if j.mode == "set_game"][-1]
    w.job_failed.emit(first.id, "bad glossary")
    hotkeys.triggered.emit("toggle_live")
    hotkeys.triggered.emit("toggle_live")
    assert len([j for j in w.all_jobs if j.mode == "set_game"]) == 2


def test_the_terms_page_edits_the_game_glossary_and_reloads_it(qtbot, tmp_path):
    """The game's own terms are listed, edited, saved, and the worker reloads them."""
    import json

    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    path = tmp_path / "glossary" / "games" / "game.exe.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"entries": [{"source": "Mira", "type": "keep", "case_sensitive": True},
                                            {"source": "storm", "type": "map", "target": "Bão", "case_sensitive": False}]}),
                    encoding="utf-8")
    factory.workers[0].ready.emit()
    app._check_foreground()  # the game is in front
    app._send_set_game(app._profile())
    jobs_before = len(factory.workers[0].all_jobs)
    app.open_page("terms")
    page = app._terms_page
    assert page.rows() == [("Mira", None, True), ("storm", "Bão", False)] and "Game" in page.game_line.text()
    page.table.item(1, 1).setText("Cơn bão")
    page.table.selectRow(0)
    page.remove_button.click()
    page.add_row()
    page.table.item(1, 0).setText("Lamplighter")
    page.save_row.save_button.click()
    assert json.loads(path.read_text(encoding="utf-8"))["entries"] == [
        {"source": "storm", "type": "map", "target": "Cơn bão", "case_sensitive": False},
        {"source": "Lamplighter", "type": "keep", "case_sensitive": True}]
    reload = factory.workers[0].all_jobs[jobs_before:]
    assert [j.mode for j in reload] == ["set_game"] and str(path) in reload[0].payload["glossaries"]


def test_terms_that_cannot_be_written_stay_on_the_page(qtbot, tmp_path, monkeypatch):
    app, *_ = _live_app(qtbot, tmp_path, game())
    app._check_foreground()
    app.open_page("terms")
    page = app._terms_page
    page.empty.button.click()
    page.table.item(0, 0).setText("Mira")

    def refuse(*args):
        raise PermissionError("held")

    with monkeypatch.context() as held:
        held.setattr("os.replace", refuse)
        assert page.save() is False
    assert page.unsaved() and page.rows() == [("Mira", None, True)] and "Không lưu được" in page.save_row.note.text()
    assert page.save() and (tmp_path / "glossary" / "games" / "game.exe.json").is_file()


def test_terms_that_are_being_typed_are_not_lost_to_another_page_game_or_quitting(qtbot, tmp_path):
    fg = Foreground()
    fg.game = game()
    app, _, hotkeys, _, _ = _app(qtbot, tmp_path=tmp_path, fg=fg)
    app._check_foreground()
    app._record("game.exe", "one_shot", [("Hello.", "Xin chào.", "text")], lambda: "opus-mt")
    app.open_page("terms")
    page, window = app._terms_page, app.window
    page.add_row()
    page.table.item(0, 0).setText("Mira")

    def answer(text):
        box = page._guard.question
        next(b for b in box.buttons() if b.text() == text).click()

    app.open_page("terms")  # the same game: nothing happens
    assert page._guard.question is None and page.unsaved()
    window.hide()
    hotkeys.triggered.emit("edit_last")  # wants the history
    assert window.isVisible() and window.current_page() == "terms"
    answer("Ở lại")
    assert window.current_page() == "terms" and page.unsaved()
    quits = []
    app._quit_now = lambda: quits.append(1)
    app.quit()
    assert quits == []
    answer("Ở lại")
    assert page.rows() == [("Mira", None, True)]
    fg.game = game("other.exe", title="Other")
    app._check_foreground()
    app.open_page("terms")  # another game now
    answer("Lưu")
    assert (tmp_path / "glossary" / "games" / "game.exe.json").is_file()
    assert page.game == "other.exe" and page.rows() == []
    app.quit()
    assert quits == [1]


def test_a_broken_terms_file_is_kept_aside(qtbot, tmp_path):
    app, factory, _, _, _, _ = _live_app(qtbot, tmp_path, game())
    path = tmp_path / "glossary" / "games" / "game.exe.json"
    path.parent.mkdir(parents=True)
    path.write_text("{oops", encoding="utf-8")
    app._check_foreground()
    app.open_page("terms")
    assert (path.parent / "game.exe.json.bad").read_text(encoding="utf-8") == "{oops" and not path.exists()
    assert app._terms_page.empty.isVisible() and "game.exe.json.bad" in app.last_message


def test_the_model_page_lists_a_new_model_in_the_tray(qtbot, tmp_path):
    app, factory, _, _, _, _ = _live_app(qtbot, tmp_path, game())
    app.open_models()
    page, choice = app._models_page, ("local", "screentrans-en-vi")
    page.fetch = lambda url, **_: [{"id": choice[1], "version": "2", "files": []}]
    page.refresh()

    def download(model_id, url, data_dir, progress=None):
        assert "huggingface.co" in url
        d = tmp_path / "models" / model_id / "2"
        d.mkdir(parents=True)
        (d / "model.bin").write_bytes(b"weights")
        (d / ".complete").write_text("2", encoding="utf-8")

    page._download = download
    page.rows[choice].get_button.click()
    app.window.show_page("home")  # the download goes on
    qtbot.waitUntil(lambda: choice in app.model_actions and page.downloading() is None)
    assert app.last_message == "Đã tải screentrans-en-vi."
    app.model_actions[choice].trigger()  # the same single choice as on the home page
    assert app._window_profile().translator() == choice and app.model_actions[choice].isChecked()
    assert "Quản lý model…" in [a.text() for a in app.models_menu.actions()]


def test_startup_close_and_tray_reopen(qtbot):
    app, *_ = _app(qtbot)

    assert app.window.isVisible()
    app.window.close()
    assert not app.window.isVisible() and app.tray.isVisible()
    app.show_window()
    assert app.window.isVisible()

    app.window.hide()
    app.open_action.trigger()
    assert app.window.isVisible()

    app.window.hide()
    app.tray.activated.emit(QSystemTrayIcon.Trigger)
    assert app.window.isVisible()


def test_region_hotkey_keeps_window_visible(qtbot):
    app, factory, hotkeys, selector, captures = _app(qtbot)

    hotkeys.triggered.emit("translate_region")

    qtbot.waitUntil(lambda: selector.begun == 1)
    assert app.window.isVisible()
    selector.selected.emit((10, 10, 200, 100))
    qtbot.waitUntil(lambda: bool(factory.workers[0].jobs))
    assert factory.workers[0].jobs[0].mode == "region"
    assert captures == [(10, 10, 200, 100)]


def test_without_a_capture_backend_starting_live_drops_the_last_message_too(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, *_ = _live_app(qtbot, tmp_path, game())
    factory.workers[0].ready.emit()
    app._capture_status("Đã dừng lần dịch vì bộ dịch vừa đổi.")
    app.window.toggle_live.emit()
    qtbot.waitUntil(lambda: app.live is not None and app.live.running)
    assert app.window.home.status_label.text() == "Live đang chạy"


def test_fullscreen_hotkey_keeps_window_visible(qtbot):
    app, factory, hotkeys, _, _ = _app(qtbot)
    factory.workers[0].ready.emit()
    visible_at_capture = []
    original = app._capture
    app._capture = lambda *rect: (visible_at_capture.append(app.window.isVisible()), original(*rect))[1]

    hotkeys.triggered.emit("translate_fullscreen")

    qtbot.waitUntil(lambda: bool(factory.workers[0].jobs))
    assert visible_at_capture == [True]
    assert factory.workers[0].jobs[0].mode == "fullscreen"


def test_live_button_keeps_window_visible_and_starts_live(qtbot, tmp_path):
    from app.profiles import ProfileStore

    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, *_ = _live_app(qtbot, tmp_path, game())

    app.window.toggle_live.emit()

    qtbot.waitUntil(lambda: app.live is not None and app.live.running)
    assert app.window.isVisible() and app.live_action.isChecked()
    assert ProfileStore(tmp_path / "profiles").get("game.exe").regions == [(0.0, 0.0, 0.5, 0.5)]


def test_worker_and_settings_changes_refresh_window(qtbot, tmp_path, monkeypatch):
    from app.ocr import engines
    from app.profiles import ProfileStore

    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    _saved(tmp_path, exe="b.exe", regions=[(0.0, 0.0, 0.5, 0.5)])
    store = ProfileStore(tmp_path / "profiles")
    second_profile = store.get("b.exe")
    second_profile.name = "Second Game"
    store.save(second_profile)
    first = game()
    app, factory, _, _, _, fg = _live_app(qtbot, tmp_path, first)

    factory.workers[0].progress.emit(120_000_000, 439_000_000)
    assert "120/439 MB" in app.window.home.status_label.text()
    factory.workers[0].ready.emit()
    assert app._window_state().status == "Sẵn sàng"

    app.restart_worker()
    factory.workers[-1].failed.emit("boom")
    assert app.window.home.status_label.text() == "Lỗi: boom"

    second = game("b.exe", title="Second Game")
    fg.game, fg.windows["b.exe"] = second, second
    app._check_foreground()
    assert app._window_profile().name == "Second Game"

    app.start_live()
    assert app._window_state().live_running and app._window_state().live_scope == "region"
    app.stop_live()
    assert not app._window_state().live_running

    monkeypatch.setattr(engines, "available", lambda name: True)
    app.open_settings()
    page = app._settings_page
    page.scale_changed.emit(1.25)
    page.opacity_changed.emit(0.8)
    page.ocr_scale_changed.emit(1.5)
    page.long_text_changed.emit("shrink")
    page.ocr_changed.emit("one_shot", "rapid")
    state = app._window_state()
    assert (state.text_scale, state.one_shot_ocr) == (1.25, "rapid")
    assert (app.config.overlay.opacity, app.config.ocr.upscale) == (0.8, 1.5)
    assert app.window.home.scale_stepper.label.text() == "125%"
    assert app.config.overlay.long_text == "shrink"


def test_self_test_does_not_create_main_window(monkeypatch):
    import app.main as m

    def forbidden_window(*args, **kwargs):
        raise AssertionError("self-test must stay headless")

    monkeypatch.setattr(m, "MainWindow", forbidden_window)
    assert m.main(["--self-test"]) == 0


def test_quick_display_settings_preserve_llm_and_restart_live(qtbot, tmp_path):
    import json

    llm = {"models": {"gemini": "gemini-test"}, "live_models": {}, "kaggle_url": "", "daily_limit": 1234}
    (tmp_path / "settings.json").write_text(json.dumps({
        "text_scale": 1.0, "long_text": "grow", "model": "vinai-en2vi", "llm": llm,
    }), encoding="utf-8")
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("toggle_live")
    assert app.live.running
    scales = []
    factory.workers[-1].set_ocr_scale = scales.append

    app.window.scale_changed.emit(1.25)
    app.set_opacity(1.0)
    app.set_ocr_scale(2.0)

    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert app.live.running
    assert (app.config.overlay.text_scale, app.config.overlay.opacity, app.config.ocr.upscale) == (1.25, 1.0, 2.0)
    assert app._window_state().text_scale == 1.25
    assert saved["llm"] == llm and saved["model"] == "vinai-en2vi"
    assert (saved["text_scale"], saved["opacity"], saved["ocr_scale"]) == (1.25, 1.0, 2.0)
    assert "long_text" not in saved  # the removed option is dropped from the file
    assert scales == [2.0]  # the running worker reads small text harder at once


def test_saved_display_settings_are_applied_at_start(qtbot, tmp_path):
    import json

    (tmp_path / "settings.json").write_text(json.dumps({"opacity": 0.8, "ocr_scale": 1.5}), encoding="utf-8")
    app, *_ = _live_app(qtbot, tmp_path, game())
    assert (app.config.overlay.opacity, app.config.ocr.upscale) == (0.8, 1.5)
    (tmp_path / "settings.json").write_text(json.dumps({"opacity": 7, "ocr_scale": "x"}), encoding="utf-8")
    app2, *_ = _live_app(qtbot, tmp_path, game())
    assert (app2.config.overlay.opacity, app2.config.ocr.upscale) == (0.94, 0.0)  # junk: the defaults


def test_legacy_ocr_default_migrates_but_explicit_normal_scale_survives(qtbot, tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text('{"ocr_scale": 1.0}', encoding="utf-8")
    app, *_ = _live_app(qtbot, tmp_path, game())
    assert app.config.ocr.upscale == 0.0
    app.set_ocr_scale(1.0)

    restarted, *_ = _live_app(qtbot, tmp_path, game())
    assert restarted.config.ocr.upscale == 1.0


def test_quick_ocr_updates_profile_and_worker(qtbot, tmp_path, monkeypatch):
    from app.ocr import engines
    from app.profiles import ProfileStore

    monkeypatch.setattr(engines, "available", lambda name: name in ("windows", "rapid"))
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, _, _, _, _ = _live_app(qtbot, tmp_path, game())
    app._remember_game()
    app._send_set_game(app._profile())
    jobs_before = len(factory.workers[0].all_jobs)

    app.window.ocr_changed.emit("one_shot", "rapid")

    profile = ProfileStore(tmp_path / "profiles").get("game.exe")
    assert profile.ocr == "rapid"
    reload_jobs = factory.workers[0].all_jobs[jobs_before:]
    assert [job.mode for job in reload_jobs] == ["set_game"]
    assert reload_jobs[0].payload["ocr"] == "rapid"
    assert app._window_state().one_shot_ocr == "rapid"
    assert app.window.home.one_shot_ocr_combo.currentData() == "rapid"


def test_unavailable_ocr_falls_back_to_windows(qtbot, tmp_path, monkeypatch):
    from app.ocr import engines
    from app.profiles import ProfileStore

    monkeypatch.setattr(engines, "available", lambda name: name == "windows")
    app, *_ = _live_app(qtbot, tmp_path, game())
    app._remember_game()

    app.select_ocr("one_shot", "rapid")

    assert ProfileStore(tmp_path / "profiles").get("game.exe").ocr == "windows"
    assert app._window_state().one_shot_ocr == "windows"


def test_invalid_quick_values_are_rejected(qtbot, tmp_path):
    app, *_ = _app(qtbot, tmp_path=tmp_path)
    path = tmp_path / "settings.json"
    before = path.read_bytes() if path.exists() else None

    with pytest.raises(ValueError):
        app.set_text_scale(1.1)
    with pytest.raises(ValueError):
        app.set_opacity(0.3)  # 0.5 is a step since the Android-matching list
    with pytest.raises(ValueError):
        app.set_ocr_scale(4.0)
    with pytest.raises(ValueError):
        app.set_window_scope("everywhere")

    after = path.read_bytes() if path.exists() else None
    assert after == before


def test_fullscreen_hotkey_keeps_open_window_visible(qtbot):
    app, factory, hotkeys, _, _ = _app(qtbot)
    factory.workers[0].ready.emit()
    visible_at_capture = []
    original = app._capture
    app._capture = lambda *rect: (visible_at_capture.append(app.window.isVisible()), original(*rect))[1]
    app.show_window()

    hotkeys.triggered.emit("translate_fullscreen")

    qtbot.waitUntil(lambda: bool(factory.workers[0].jobs))
    assert visible_at_capture == [True]


def test_region_tray_action_keeps_open_window_visible(qtbot):
    app, _, _, selector, _ = _app(qtbot)
    app.show_window()
    action = next(a for a in app._menu.actions() if a.text().startswith("Dịch vùng"))

    action.trigger()

    qtbot.waitUntil(lambda: selector.begun == 1)
    assert app.window.isVisible()


def _live_a_foreground_b(qtbot, tmp_path):
    from app.profiles import Profile, ProfileStore

    store = ProfileStore(tmp_path / "profiles")
    store.save(Profile("a.exe", "Live Game", regions=[(0.0, 0.0, 0.5, 0.5)]))
    store.save(Profile("b.exe", "Other Game"))  # no regions: existing logic keeps Live on a.exe
    a = game("a.exe", title="Live Game")
    app, factory, hotkeys, selector, captures, fg = _live_app(qtbot, tmp_path, a)
    hotkeys.triggered.emit("toggle_live")
    qtbot.waitUntil(lambda: app.live is not None and app.live.running)
    b = game("b.exe", title="Other Game")
    fg.game, fg.windows["b.exe"] = b, b
    app._check_foreground()
    assert app.live.running and app._live_game == "a.exe"
    app.show_window()
    return app, factory, selector


def test_window_scope_and_scale_keep_live_profile_when_foreground_changes(qtbot, tmp_path):
    from app.profiles import ProfileStore

    app, _, selector = _live_a_foreground_b(qtbot, tmp_path)

    app.window.live_scope_changed.emit("screen")
    app.window.scale_changed.emit(1.25)

    store = ProfileStore(tmp_path / "profiles")
    assert store.get("a.exe").scope == "screen"
    assert store.get("b.exe").scope == "region"
    assert app.live.running and app._live_game == "a.exe" and selector.begun == 0
    assert app.live.scope == "screen"
    assert app.config.overlay.text_scale == 1.25


def test_window_region_scope_without_a_region_asks_for_one(qtbot, tmp_path):
    from app.profiles import Profile, ProfileStore

    ProfileStore(tmp_path / "profiles").save(Profile("game.exe", "Game", scope="screen"))
    app, _, _, selector, _, _ = _live_app(qtbot, tmp_path, game())
    app._remember_game()

    app.window.live_scope_changed.emit("region")

    qtbot.waitUntil(lambda: selector.begun == 1)


def test_window_select_region_button_and_edit_last(qtbot, tmp_path):
    app, _, _, selector, _, _ = _live_app(qtbot, tmp_path, game())
    app.show_window()
    app.window.home.preview.region_button.click()
    qtbot.waitUntil(lambda: selector.begun == 1)
    assert app.window.isVisible()
    app.edit_last()
    assert app.last_message == "Chưa có bản dịch nào để sửa."


def test_window_ocr_keeps_live_profile_when_foreground_changes(qtbot, tmp_path, monkeypatch):
    from app.ocr import engines
    from app.profiles import ProfileStore

    monkeypatch.setattr(engines, "available", lambda name: name in ("windows", "rapid"))
    app, _, selector = _live_a_foreground_b(qtbot, tmp_path)

    app.window.ocr_changed.emit("one_shot", "rapid")

    store = ProfileStore(tmp_path / "profiles")
    assert store.get("a.exe").ocr == "rapid"
    assert store.get("b.exe").ocr == "auto"
    assert app.live.running and app._live_game == "a.exe" and selector.begun == 0


def test_the_menus_settings_edit_live_profile_when_foreground_changes(qtbot, tmp_path):
    from app.profiles import ProfileStore

    app, _, selector = _live_a_foreground_b(qtbot, tmp_path)
    app.window.nav.buttons["settings"].click()
    app._settings_page.notes.setPlainText("Live profile notes")
    app._settings_page.save_notes()

    store = ProfileStore(tmp_path / "profiles")
    assert store.get("a.exe").llm_notes == "Live profile notes"
    assert store.get("b.exe").llm_notes == ""
    assert app.live.running and app._live_game == "a.exe" and selector.begun == 0


def test_settings_terms_and_models_open_as_pages_of_the_one_window(qtbot, tmp_path):
    from PySide6.QtWidgets import QApplication, QDialog

    app, *_ = _live_app(qtbot, tmp_path, game())
    app.show_window()
    app.open_settings()
    app.open_settings()  # clicked again (tray / window): still one settings page
    page = app._settings_page
    assert app.window.stack.currentWidget() is page
    page.notes.setPlainText("Mira: nữ")
    app.open_models()
    app.open_page("terms")
    app.open_settings()
    assert app.window.stack.currentWidget() is page and page.notes.toPlainText() == "Mira: nữ"  # it was only hidden
    shown = [w for w in QApplication.topLevelWidgets() if w.isVisible() and isinstance(w, QDialog)]
    assert shown == []  # no dialog window on top of another


def test_models_page_gets_the_encrypted_token_store_and_the_private_repo(qtbot, tmp_path):
    import json

    from app.secrets import KeyStore

    (tmp_path / "settings.json").write_text(json.dumps({"private_models_repo": "me/private-models"}), encoding="utf-8")
    app, *_ = _live_app(qtbot, tmp_path, game())
    page = app._models_page
    assert isinstance(page._tokens, KeyStore) and page.repo_edit.text() == "me/private-models"
    page.repo_edit.setText("me/other")
    page.token_edit.setText("hf_secret")
    assert page.save()
    saved = (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert json.loads(saved)["private_models_repo"] == "me/other" and "hf_secret" not in saved
    assert KeyStore(tmp_path).get("hf") == "hf_secret"


def test_saving_settings_keeps_the_private_models_repo(qtbot, tmp_path):
    import json

    (tmp_path / "settings.json").write_text(json.dumps({"private_models_repo": "me/my-private"}), encoding="utf-8")
    app, *_ = _live_app(qtbot, tmp_path, game())
    app.open_settings()
    page = app._settings_page
    page.show_group("keys")
    page.limit.setValue(2000)
    page.save_keys()
    page.opacity_changed.emit(1.0)
    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert saved == {"private_models_repo": "me/my-private", "llm": {"models": {}, "daily_limit": 2000}, "opacity": 1.0}


def test_a_live_region_belongs_to_the_window_under_it_not_the_last_one_in_front(qtbot, tmp_path):
    """The window in front before (taskbar, browser) gave regions relative to the wrong window: Live read and drew
    outside the chosen area. The window under the selection's centre owns the region."""
    from app.profiles import ProfileStore

    fg = Foreground()
    fg.game = game("browser.exe", client=(0, 0, 400, 300), title="Browser")
    real = game("real.exe", client=(100, 100, 1280, 720), title="Real game")
    fg.windows = {"real.exe": real, "browser.exe": fg.game}
    app, _, _, selector, _ = _app(qtbot, tmp_path=tmp_path, fg=fg,
                                  window_at=lambda x, y: real if 100 <= x < 1380 and 100 <= y < 820 else None)
    app.select_live_region()
    selector.selected.emit((740, 600, 640, 120))
    p = ProfileStore(tmp_path / "profiles").get("real.exe")
    assert p is not None and p.regions == [(0.5, 0.694444, 0.5, 0.166667)]
    assert ProfileStore(tmp_path / "profiles").get("browser.exe") is None or not \
        ProfileStore(tmp_path / "profiles").get("browser.exe").regions
    assert app.live is not None and app.live.running
    assert app.live.regions == [(740, 600, 640, 120)]
    app.stop_live()


def test_update_found_asks_once_and_the_button_downloads_after_defer(qtbot, tmp_path, monkeypatch):
    """The dialog crashed (wrong arguments) and the ⬆ button did nothing while an update was available."""
    import app.main as main_mod
    from app.update import UpdateInfo

    downloads = []
    monkeypatch.setattr(main_mod, "download_update", lambda info, d, progress: downloads.append(info.version) or d / "x.zip")
    app, *_ = _app(qtbot, tmp_path=tmp_path)
    info = UpdateInfo("v0.6.0", "ScreenTrans-windows.zip", "https://dl/zip", 100, None)
    app._on_update_found(info)
    dlg = app._update_dialog
    assert dlg is not None and dlg.isVisible()
    assert app._update.phase == "available"  # the button is there too
    dlg.defer_button.click()
    assert app._update_dialog is None
    assert app._get_deferred_version() == info.version
    app._on_update_found(info)  # the same build again: no dialog
    assert app._update_dialog is None
    app._on_update_clicked()  # but the ⬆ button still updates
    qtbot.waitUntil(lambda: downloads == [info.version])
    qtbot.waitUntil(lambda: app._update.phase == "ready")


def test_update_dialog_confirm_starts_the_download(qtbot, tmp_path, monkeypatch):
    import app.main as main_mod
    from app.update import UpdateInfo

    downloads = []
    monkeypatch.setattr(main_mod, "download_update", lambda info, d, progress: downloads.append(info.version) or d / "x.zip")
    app, *_ = _app(qtbot, tmp_path=tmp_path)
    info = UpdateInfo("v0.7.0", "ScreenTrans-windows.zip", "https://dl/zip", 100, None)
    app._on_update_found(info)
    app._update_dialog.update_button.click()
    qtbot.waitUntil(lambda: app._update.phase == "ready")
    assert downloads == [info.version]
    app._on_update_clicked()  # while ready the button applies; a second download never starts
    assert downloads == [info.version]


def test_no_update_button_on_main_screen_or_tray(qtbot, tmp_path):
    app, *_ = _app(qtbot, tmp_path=tmp_path)

    assert not hasattr(app, "update_action")
    assert not hasattr(app.window, "update_button")
    assert all("cập nhật" not in a.text().lower() for a in app._menu.actions())


def test_update_button_in_the_settings(qtbot, tmp_path):
    app, *_ = _app(qtbot, tmp_path=tmp_path)
    clicked = []
    app._check_now = lambda: clicked.append(True)

    app.open_settings()
    app._settings_page.show_group("update")
    button = app._settings_page.update_button
    assert button.isVisible() and button.text() == "Kiểm tra cập nhật"
    button.click()
    assert clicked == [True]


def test_settings_show_the_current_version(qtbot, tmp_path):
    from app.build_info import BUILD_VERSION

    app, *_ = _app(qtbot, tmp_path=tmp_path)
    app.open_settings()
    assert app._settings_page.version_label.text() == f"Phiên bản {BUILD_VERSION}"


def test_update_click_is_ignored_while_downloading(qtbot, tmp_path, monkeypatch):
    from app.update import UpdateInfo

    app, *_ = _app(qtbot, tmp_path=tmp_path)
    app._update.on_found(UpdateInfo("v0.8.0", "ScreenTrans-windows.zip", "https://dl/zip", 100, None))
    app._update.on_progress(10, 100)
    checks = []
    monkeypatch.setattr(app, "_check_now", lambda: checks.append("check"))

    app._on_update_clicked()

    assert checks == []


def test_manual_check_reports_up_to_date_on_the_gui_thread(qtbot, tmp_path, monkeypatch):
    import threading
    import app.main as main_mod

    app, *_ = _app(qtbot, tmp_path=tmp_path)
    monkeypatch.setattr(main_mod, "BUILD_VERSION", "v0.7.0")
    monkeypatch.setattr(main_mod, "check_for_update", lambda version: None)
    shown = []
    monkeypatch.setattr(app.tray, "showMessage", lambda title, message: shown.append(
        (message, threading.current_thread() is threading.main_thread())))

    app._on_update_clicked()

    qtbot.waitUntil(lambda: bool(shown))
    assert shown == [("Bạn đang dùng phiên bản mới nhất.", True)]


def test_dev_build_never_starts_a_manual_update_check(qtbot, tmp_path, monkeypatch):
    import app.main as main_mod

    monkeypatch.setattr(main_mod, "BUILD_VERSION", "dev")
    started = []

    class RecordingThread:
        def __init__(self, target, **kwargs):
            self.target = target

        def start(self):
            started.append(self.target)

    app, *_ = _app(qtbot, tmp_path=tmp_path)
    monkeypatch.setattr(main_mod.threading, "Thread", RecordingThread)

    app._on_update_clicked()

    assert started == []


def test_repeated_manual_clicks_share_the_in_flight_check(qtbot, tmp_path, monkeypatch):
    import app.main as main_mod

    app, *_ = _app(qtbot, tmp_path=tmp_path)
    monkeypatch.setattr(main_mod, "BUILD_VERSION", "v0.7.0")
    started = []

    class RecordingThread:
        def __init__(self, target, **kwargs):
            self.target = target

        def start(self):
            started.append(self.target)

    monkeypatch.setattr(main_mod.threading, "Thread", RecordingThread)

    app._on_update_clicked()
    app._on_update_clicked()

    assert len(started) == 1


def test_dev_build_manual_check_never_contacts_the_release_server(qtbot, tmp_path, monkeypatch):
    import app.main as main_mod

    class InlineThread:
        def __init__(self, target, **kwargs):
            self.target = target

        def start(self):
            self.target()

    app, *_ = _app(qtbot, tmp_path=tmp_path)
    calls = []
    monkeypatch.setattr(main_mod, "BUILD_VERSION", "dev")
    monkeypatch.setattr(main_mod, "check_for_update", lambda version: calls.append(version))
    monkeypatch.setattr(main_mod.threading, "Thread", InlineThread)

    app._on_update_clicked()

    assert calls == []


def test_an_update_found_while_the_settings_are_hidden_opens_its_dialog_and_shows_there_later(qtbot, tmp_path, monkeypatch):
    import app.main as main_mod
    from app.update import UpdateInfo

    app, *_ = _app(qtbot, tmp_path=tmp_path)
    monkeypatch.setattr(main_mod, "BUILD_VERSION", "v0.7.0")
    app.open_settings()
    app.window.show_page("home")

    info = UpdateInfo("v0.8.0", "ScreenTrans-windows.zip", "https://dl/zip", 100, None)
    app.update_found.emit(info)  # auto-found still opens the update dialog
    qtbot.waitUntil(lambda: app._update_dialog is not None)
    assert app._update.phase == "available"
    assert app._settings_page.update_button.text() == "Có bản mới v0.8.0 — Tải cập nhật"


def test_update_dialog_shows_release_notes_when_present(qtbot, tmp_path, monkeypatch):
    import app.main as main_mod
    from app.update import UpdateInfo

    app, *_ = _app(qtbot, tmp_path=tmp_path)
    monkeypatch.setattr(main_mod, "BUILD_VERSION", "v0.7.0")
    info = UpdateInfo("v0.8.0", "ScreenTrans-windows.zip", "https://dl/zip", 100, None,
                      notes="- Nút cập nhật chuyển vào Cài đặt\n- Version ở header")
    app.update_found.emit(info)
    qtbot.waitUntil(lambda: app._update_dialog is not None)
    dlg = app._update_dialog
    from PySide6.QtWidgets import QLabel
    blob = " ".join(w.text() for w in dlg.findChildren(QLabel))
    assert "Nút cập nhật chuyển vào Cài đặt" in blob


# ---- phụ đề dịch sẵn -------------------------------------------------------------------------------------------
SUBS_JSON = ('{"format": "screentrans-subtitles", "version": 1, "game": {"title": "Game", "exe": "game.exe"},'
             ' "entries": [{"en": "Hello there, how are you today?", "vi": "Chào cậu, hôm nay thế nào?"}]}')


def test_a_games_subtitles_reach_live_and_the_worker(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    (tmp_path / "subtitles").mkdir()
    (tmp_path / "subtitles" / "game.exe.json").write_text(SUBS_JSON, encoding="utf-8")
    _saved(tmp_path, exe="b.exe", regions=[(0.5, 0.5, 0.5, 0.5)])
    app, factory, hotkeys, _, _, fg = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("toggle_live")
    assert app.live.subtitles is not None and app.live.subtitles.match("hello there how are you").entry == 0
    sets = [j for j in factory.workers[0].all_jobs if j.mode == "set_game"]
    assert sets[-1].payload["subtitles"] is app.live.subtitles  # built once, shared
    b = game("b.exe", client=(0, 0, 1000, 1000))
    fg.game, fg.windows["b.exe"] = b, b
    app._check_foreground()
    assert app.live.subtitles is None  # b.exe has none
    sets = [j for j in factory.workers[0].all_jobs if j.mode == "set_game"]
    assert sets[-1].payload["game"] == "b.exe" and sets[-1].payload["subtitles"] is None


def test_a_broken_subtitle_file_is_ignored(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    (tmp_path / "subtitles").mkdir()
    (tmp_path / "subtitles" / "game.exe.json").write_text("{broken", encoding="utf-8")
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    hotkeys.triggered.emit("toggle_live")
    assert app.live.running and app.live.subtitles is None


def test_subtitles_attached_on_their_page_reach_the_worker(qtbot, tmp_path):
    from app.subtitles import Entry, SubtitleFile, dumps

    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    app._remember_game()
    hotkeys.triggered.emit("toggle_live")
    f = SubtitleFile("Game", "game.exe", "1.0", [Entry("Hello there, how are you today?", "Chào cậu, hôm nay thế nào?")])
    (tmp_path / "given.json").write_text(dumps(f), encoding="utf-8")
    app.open_page("subtitles")
    page = app._subtitles_page
    page._pick = lambda: str(tmp_path / "given.json")
    assert page.empty.isVisible() and page.game == "game.exe"
    page.empty.button.click()
    assert (tmp_path / "subtitles" / "game.exe.json").is_file()
    assert app.live.subtitles is not None and app.live.subtitles.match("hello there how are you").entry == 0
    sets = [j for j in factory.workers[0].all_jobs if j.mode == "set_game"]
    assert sets[-1].payload["subtitles"] is app.live.subtitles
    app.open_page("home")
    app.open_page("subtitles")
    assert "1 đoạn" in page.current_label.text()  # the page shows the attached file
    page._on_remove("game.exe")
    assert not (tmp_path / "subtitles" / "game.exe.json").exists() and app.live.subtitles is None


def test_without_a_game_subtitles_go_to_the_game_the_file_names(qtbot, tmp_path):
    from app.subtitles import Entry, SubtitleFile, dumps

    app, *_ = _live_app(qtbot, tmp_path, None)
    entries = [Entry("Hello there, how are you today?", "Chào cậu, hôm nay thế nào?")]
    app.open_page("subtitles")
    page = app._subtitles_page
    page._pick = lambda: str(tmp_path / "given.json")
    (tmp_path / "given.json").write_text(dumps(SubtitleFile("Story", "", "1", entries)), encoding="utf-8")
    page.import_file()
    assert "game.exe" in page.note.text() and not (tmp_path / "subtitles").exists()
    (tmp_path / "given.json").write_text(dumps(SubtitleFile("Story", "story.exe", "1", entries)), encoding="utf-8")
    page.import_file()
    assert (tmp_path / "subtitles" / "story.exe.json").is_file()
    assert not (tmp_path / "subtitles" / "_default.json").exists()


def _tree(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("current", [None, game()], ids=["no game", "a game"])
@pytest.mark.parametrize("exe", ["..\\settings", "../settings", "<full path>", "sub/x", "x.exe:y", ".."])
def test_a_subtitle_file_cannot_write_outside_its_folder(qtbot, tmp_path, exe, current):
    import json

    data = tmp_path / "data"
    data.mkdir()
    (data / "settings.json").write_text("{}", encoding="utf-8")
    app, *_ = _live_app(qtbot, data, current)
    app._remember_game()
    app.open_page("subtitles")
    page, given = app._subtitles_page, tmp_path / "given.json"
    exe = exe.replace("<full path>", str(data / "settings"))
    given.write_text(json.dumps({**json.loads(SUBS_JSON), "game": {"title": "Story", "exe": exe}}), encoding="utf-8")
    before = _tree(tmp_path)
    page._pick = lambda: str(given)
    page.import_file()
    assert "game.exe" in page.note.text() and _tree(tmp_path) == before


def test_a_game_id_that_is_no_file_name_stays_in_its_folders(qtbot, tmp_path):
    """The second guard: a profile of that id, whatever way it came, with nothing but an answer to the user."""
    from app.profiles import Profile, ProfileStore
    from app.subtitles import SubtitleFile, parse

    data, bad = tmp_path / "data", "..\\..\\settings"
    data.mkdir()
    (data / "settings.json").write_text("{}", encoding="utf-8")
    ProfileStore(data / "profiles").save(Profile(bad, "Story"))
    app, factory, *_ = _live_app(qtbot, data)
    before, p = _tree(tmp_path), app.profiles.get(bad)
    assert p is not None
    subtitles = parse(SUBS_JSON)
    with pytest.raises(OSError):
        app._attach_subtitles(None, SubtitleFile("Story", bad, "1", subtitles.entries))
    with pytest.raises(OSError):
        app._attach_subtitles(p, subtitles)
    with pytest.raises(OSError):
        app._remove_subtitles(p)
    assert app._save_term_rows(bad, []) is False and app._known_terms(bad) == set()
    assert app._apply_corrections(bad, [], [("Mira", None)]) is False
    app._load_terms(p)
    assert app._terms_page.game == bad and app._terms_page.rows() == []
    assert app._subtitle_index(bad) is None
    app._send_set_game(p)  # it still translates, without terms or subtitles of its own
    job = [j for j in factory.workers[0].all_jobs if j.mode == "set_game"][-1]
    assert job.payload["game"] == bad and not any("settings" in g for g in job.payload["glossaries"])
    assert _tree(tmp_path) == before


def test_the_window_goes_to_the_floating_button_when_another_app_comes_in_front(qtbot):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    while QApplication.activeModalWidget() is not None:  # a dialog an earlier test left open
        QApplication.activeModalWidget().close()
    app, *_ = _app(qtbot)
    in_front = {"ours": False}
    app._ours_in_front = lambda: in_front["ours"]
    qtbot.waitUntil(app.window.isVisible)
    app._on_application_state(Qt.ApplicationInactive)  # the game (or any other app) was clicked
    qtbot.waitUntil(lambda: not app.window.isVisible())
    assert app._floating_button.isVisible()
    app.show_window()
    qtbot.waitUntil(app.window.isVisible)
    assert not app._floating_button.isVisible()
    app._on_application_state(Qt.ApplicationActive)
    assert app.window.isVisible()
    box = QMessageBox(app.window)  # one of our own dialogs is open: the window stays
    box.setModal(True)
    box.show()
    qtbot.waitUntil(box.isVisible)
    app._on_application_state(Qt.ApplicationInactive)
    qtbot.wait(app.HIDE_AFTER_MS + 100)
    assert app.window.isVisible()
    box.close()


def test_reopening_from_the_floating_button_is_not_undone_by_the_focus_hand_over(qtbot):
    """Clicking the "T" button shows the window and hides the button: for a moment none of our windows has the
    focus and Qt says the app is inactive. That moment must not hide the window again (it did: "click to open
    does nothing")."""
    from PySide6.QtCore import Qt

    app, *_ = _app(qtbot)
    in_front = {"ours": False}
    app._ours_in_front = lambda: in_front["ours"]
    app._on_application_state(Qt.ApplicationInactive)
    qtbot.waitUntil(lambda: not app.window.isVisible())
    app.show_window()  # the floating button was clicked
    app._on_application_state(Qt.ApplicationInactive)  # the hand-over between the button and the window
    in_front["ours"] = True  # ... then the window has the focus
    qtbot.wait(app.HIDE_AFTER_MS + 100)
    assert app.window.isVisible()


def test_startup_cleans_what_an_update_left(qtbot, tmp_path, monkeypatch):
    import app.main as m

    calls = []
    monkeypatch.setattr(m, "cleanup_after_update", lambda install, data: calls.append((install, data)))
    _app(qtbot, tmp_path=tmp_path)
    qtbot.waitUntil(lambda: bool(calls))
    assert calls == [(None, tmp_path)]  # not a packaged app: only the data folder's leftovers


# ---- history (docs/superpowers/specs/2026-12-26-ui-redesign-design.md, "Lịch sử") --------------------------------
PARAGRAPH = Segment("text", "Hello there. Go north.", "Xin chào. Đi bắc.", (0, 20, 100, 40),
                    sentences=(("Hello there.", "Xin chào."), ("Go north.", "Đi bắc.")))
PASSAGE = Segment("text", "The lamp turned", "Ngọn đèn xoay", (0, 50, 100, 70),
                  passage=("The lamp turned above the sea.", "Ngọn đèn xoay trên biển."))


def _rows(app, game_id="game.exe"):
    """Oldest first."""
    return [(e.source, e.translation, e.kind) for e in reversed(app.history.entries(game_id))]


def _region_job(qtbot, worker, hotkeys, selector):
    before = len(worker.jobs)
    hotkeys.triggered.emit("translate_region")
    selector.selected.emit((10, 10, 200, 100))
    qtbot.waitUntil(lambda: len(worker.jobs) > before, timeout=2000)
    return worker.jobs[-1]


def _live_translation(app, worker, text="Hello.", translation="Xin chào."):
    """Live reads one line: returns the translate job and what the worker answers."""
    from app.text.postprocess import Paragraph

    app.live._ocr_final[9000] = True
    worker.ocr_done.emit(9000, [[Paragraph("text", text, [text], 0, 0, 300, 40)]])
    return worker.jobs[-1], [[Segment("text", text, translation, (0, 0, 300, 40))]]


def test_region_result_is_recorded_one_row_per_sentence(qtbot, tmp_path):
    app, factory, hotkeys, selector, _, _ = _live_app(qtbot, tmp_path, game())
    worker, changed = factory.workers[0], []
    app.history_changed.connect(changed.append)
    worker.ready.emit()
    app._check_foreground()
    job = _region_job(qtbot, worker, hotkeys, selector)
    worker.used.emit("one_shot", "Windows OCR", "Firefox Translations")
    assert _rows(app) == []
    worker.job_done.emit(job.id, [SEGS[0], PARAGRAPH, PASSAGE])  # SEGS[0]: a name standing alone
    assert _rows(app) == [("Hello there.", "Xin chào.", "text"), ("Go north.", "Đi bắc.", "text"),
                          ("The lamp turned above the sea.", "Ngọn đèn xoay trên biển.", "subtitle")]
    engines = [(e.kind, e.engine, e.mode) for e in app.history.entries("game.exe")]
    assert engines == [("subtitle", "", "one_shot"), *[("text", "Firefox Translations", "one_shot")] * 2]
    assert changed == ["game.exe"]
    app.history.flush()
    assert [p.name for p in (tmp_path / "history").iterdir()] == ["game.exe.jsonl"]


def test_result_without_text_changes_no_history(qtbot, tmp_path):
    app, factory, hotkeys, selector, _, _ = _live_app(qtbot, tmp_path, game())
    changed = []
    app.history_changed.connect(changed.append)
    factory.workers[0].ready.emit()
    job = _region_job(qtbot, factory.workers[0], hotkeys, selector)
    factory.workers[0].job_done.emit(job.id, [SEGS[0]])
    assert changed == [] and app.history.games() == []


def test_fullscreen_result_is_recorded_when_the_job_is_done(qtbot, tmp_path):
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()
    hotkeys.triggered.emit("translate_fullscreen")
    job = worker.jobs[-1]
    worker.segment.emit(job.id, PARAGRAPH)
    assert _rows(app) == []
    worker.job_done.emit(job.id, [PARAGRAPH, SEGS[1]])
    assert [row[0] for row in _rows(app)] == ["Hello there.", "Go north.", "Hello."]
    assert app.history.entries("game.exe")[0].engine == app.config.translator.model  # not reported: the profile's


def test_fullscreen_sentences_shown_before_a_failure_are_recorded(qtbot, tmp_path):
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()
    hotkeys.triggered.emit("translate_fullscreen")
    worker.segment.emit(worker.jobs[-1].id, SEGS[1])
    worker.job_failed.emit(worker.jobs[-1].id, "boom")
    assert [row[0] for row in _rows(app)] == ["Hello."]


def _selected_job(qtbot, tmp_path):
    """A running one-shot job on a chosen window of game.exe (what the real app always uses)."""
    from dataclasses import replace

    backend = FakeCaptureBackend()
    app, factory, _, _, _ = _app(qtbot, tmp_path=tmp_path, capture_backend=backend)
    capture, worker = app.selected_capture, factory.workers[0]
    worker.ready.emit()
    candidate = backend.sources[0]
    selected = replace(candidate, source_id=backend.open(candidate.source_id), app_id="game.exe")
    status, frame = backend.read(selected.source_id)
    capture._commit(selected, status, frame, "whole", None)
    app._translate_selected()
    qtbot.waitUntil(lambda: any(job.mode == "fullscreen" for job in worker.jobs))
    return app, worker, next(job for job in worker.jobs if job.mode == "fullscreen")


def test_selected_source_result_is_recorded(qtbot, tmp_path):
    app, worker, job = _selected_job(qtbot, tmp_path)
    worker.job_done.emit(job.id, [PARAGRAPH, PASSAGE])
    assert [row[0] for row in _rows(app)] == ["Hello there.", "Go north.", "The lamp turned above the sea."]
    app._close_overlays()
    app.selected_capture.shutdown()


@pytest.mark.parametrize("mode", ["region", "fullscreen"])
def test_one_shot_belongs_to_the_game_it_was_sent_for(qtbot, tmp_path, mode):
    app, factory, hotkeys, selector, _, fg = _live_app(qtbot, tmp_path, game())
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()
    if mode == "region":
        job = _region_job(qtbot, worker, hotkeys, selector)
    else:
        hotkeys.triggered.emit("translate_fullscreen")
        job = worker.jobs[-1]
    fg.game = game(exe="other.exe")
    app._check_foreground()
    worker.job_done.emit(job.id, SEGS)
    assert app.history.games() == ["game.exe"] and _rows(app) == [("Hello.", "Xin chào.", "text")]


def test_live_sentences_are_recorded_for_the_live_game(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, _, _, fg = _live_app(qtbot, tmp_path, game())
    worker, changed = factory.workers[0], []
    app.history_changed.connect(changed.append)
    worker.ready.emit()
    app._check_foreground()
    hotkeys.triggered.emit("toggle_live")
    job, answer = _live_translation(app, worker)
    fg.game = game(exe="other.exe")  # another window comes to the front (no profile: Live stays)
    app._check_foreground()
    worker.partial.emit(job.id, answer)
    worker.used.emit("live", "Windows OCR", "Firefox Translations")
    worker.job_done.emit(job.id, answer)
    assert app.history.games() == ["game.exe"] and changed == ["game.exe"]
    entry, = app.history.entries("game.exe")
    assert (entry.source, entry.mode, entry.engine) == ("Hello.", "live", app.config.translator.model)
    job, answer = _live_translation(app, worker, "Go north.", "Đi bắc.")
    worker.partial.emit(job.id, answer)
    assert app.history.entries("game.exe")[0].engine == "Firefox Translations"


def test_live_switching_games_records_each_sentence_for_its_own_game(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    _saved(tmp_path, exe="other.exe", regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, _, _, fg = _live_app(qtbot, tmp_path, game())
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()
    hotkeys.triggered.emit("toggle_live")
    job, answer = _live_translation(app, worker)
    worker.partial.emit(job.id, answer)
    late, late_answer = _live_translation(app, worker, "Too late.", "Muộn.")
    fg.game = fg.windows["other.exe"] = game(exe="other.exe")
    app._check_foreground()
    assert app._live_game == "other.exe"
    worker.partial.emit(late.id, late_answer)  # never shown
    job, answer = _live_translation(app, worker, "Go north.", "Đi bắc.")
    worker.partial.emit(job.id, answer)
    app.stop_live()
    assert [r[0] for r in _rows(app)] == ["Hello."] and [r[0] for r in _rows(app, "other.exe")] == ["Go north."]


def _correct(app, source, corrected, game_id="game.exe"):
    """On the history page, as the user does it."""
    entry = next(e for e in app.history.entries(game_id) if e.source == source)
    app._open_entry(entry)
    app._history_page.edit.setPlainText(corrected)
    app._history_page.save_button.click()


def test_one_shot_correction_changes_the_row_of_its_own_game(qtbot, tmp_path):
    app, factory, hotkeys, selector, _, fg = _live_app(qtbot, tmp_path, game())
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()
    app.history.add("other.exe", "Hello.", "Chào.", "", "one_shot")
    job = _region_job(qtbot, worker, hotkeys, selector)
    worker.job_done.emit(job.id, SEGS)
    fg.game = game(exe="other.exe")  # in front before the page is even opened
    app._check_foreground()
    changed = []
    app.history_changed.connect(changed.append)
    app.region_overlay.edit_requested.emit(SEGS[1])  # "Sửa" on the result
    app._history_page.edit.setPlainText("Chào cậu.")
    app._history_page.save_button.click()
    entry, = app.history.entries("game.exe")
    assert (entry.translation, entry.edited) == ("Chào cậu.", True) and changed == ["game.exe"]
    assert _rows(app, "other.exe") == [("Hello.", "Chào.", "text")]


def test_live_correction_changes_the_row_of_its_own_game(qtbot, tmp_path):
    for exe in ("game.exe", "other.exe"):
        _saved(tmp_path, exe=exe, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, _, _, fg = _live_app(qtbot, tmp_path, game())
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()
    app.history.add("other.exe", "Hello.", "Chào.", "", "live")
    hotkeys.triggered.emit("toggle_live")
    job, answer = _live_translation(app, worker)
    worker.partial.emit(job.id, answer)
    app.edit_last()
    app._history_page.edit.setPlainText("Chào cậu.")
    fg.game = fg.windows["other.exe"] = game(exe="other.exe")
    app._check_foreground()  # Live moves on while it is typed
    assert app._live_game == "other.exe"
    app._history_page.save_button.click()
    assert _rows(app) == [("Hello.", "Chào cậu.", "text")] and _rows(app, "other.exe") == [("Hello.", "Chào.", "text")]


@pytest.mark.parametrize("known", [False, True])
def test_a_sentence_corrected_while_the_full_screen_is_still_translating(qtbot, tmp_path, known):
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()
    if known:  # an older row must not hide that the job's own row is still to come
        app.history.add("game.exe", "Hello.", "Chào.", "", "one_shot")
    hotkeys.triggered.emit("translate_fullscreen")
    job = worker.jobs[-1]
    worker.segment.emit(job.id, SEGS[1])
    app.fullscreen_overlay.edit_requested.emit(SEGS[1])
    app._history_page.edit.setPlainText("Chào cậu.")
    app._history_page.save_button.click()
    worker.job_done.emit(job.id, [SEGS[1], PARAGRAPH])
    rows = {e.source: (e.translation, e.edited) for e in app.history.entries("game.exe")}
    assert rows == {"Hello.": ("Chào cậu.", True), "Hello there.": ("Xin chào.", False), "Go north.": ("Đi bắc.", False)}


@pytest.mark.parametrize("ends", ["done", "failed"])
@pytest.mark.parametrize("mode", ["region", "selected"])
def test_a_correction_saved_while_a_job_runs_stays(qtbot, tmp_path, mode, ends):
    """It was made on an earlier result; the running job still brings the old translation."""
    if mode == "selected":
        app, worker, job = _selected_job(qtbot, tmp_path)
    else:
        app, factory, hotkeys, selector, _, _ = _live_app(qtbot, tmp_path, game())
        worker = factory.workers[0]
        worker.ready.emit()
        app._check_foreground()
        job = _region_job(qtbot, worker, hotkeys, selector)
    app.history.add("game.exe", "Hello.", "Xin chào.", "", "one_shot")
    _correct(app, "Hello.", "Chào cậu.")
    if ends == "done":
        worker.job_done.emit(job.id, SEGS)
    else:
        worker.job_failed.emit(job.id, "boom")
    entry, = app.history.entries("game.exe")
    assert (entry.translation, entry.edited) == ("Chào cậu.", True)
    app._close_overlays()
    if mode == "selected":
        app.selected_capture.shutdown()


def test_live_subtitle_rows_name_no_translator(qtbot, tmp_path):
    from app.text.postprocess import Paragraph

    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    (tmp_path / "subtitles").mkdir()
    (tmp_path / "subtitles" / "game.exe.json").write_text(SUBS_JSON, encoding="utf-8")
    app, factory, hotkeys, _, _, _ = _live_app(qtbot, tmp_path, game())
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()
    hotkeys.triggered.emit("toggle_live")
    worker.used.emit("live", "Windows OCR", "Firefox Translations")
    text = app.live.subtitles.file.entries[0].en
    app.live._ocr_final[9000] = True
    worker.ocr_done.emit(9000, [[Paragraph("text", text, [text], 0, 0, 300, 40)]])
    entry, = app.history.entries("game.exe")
    assert (entry.kind, entry.engine, entry.mode) == ("subtitle", "", "live")


def test_history_failure_never_breaks_a_translation_or_leaks_text(qtbot, tmp_path, monkeypatch, caplog, capfd):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, factory, hotkeys, selector, _, _ = _live_app(qtbot, tmp_path, game())
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()

    def broken(game_id, source, *args, **kw):
        raise RuntimeError(f"{game_id}: {source}")

    monkeypatch.setattr(app.history, "add", broken)
    monkeypatch.setattr(app.history, "edit", broken)
    job = _region_job(qtbot, worker, hotkeys, selector)
    worker.job_done.emit(job.id, SEGS)
    assert "Xin chào." in app.region_overlay.text()
    app.region_overlay.edit_requested.emit(SEGS[1])  # it was not recorded, and can be corrected all the same
    app._history_page.edit.setPlainText("Chào cậu.")
    app._history_page.save_button.click()
    assert "Chào cậu." in app.region_overlay.text()
    hotkeys.triggered.emit("toggle_live")
    job, answer = _live_translation(app, worker)
    worker.partial.emit(job.id, answer)
    assert [b.text for b in app.live._overlays[0].blocks.values()] == ["Xin chào."]
    out, err = capfd.readouterr()
    assert [r.getMessage() for r in caplog.records if r.name == "app.main"] == ["history: failed (RuntimeError)"]
    assert not [s for s in ("Hello.", "game.exe") if s in caplog.text + out + err]


def test_history_turned_off_keeps_new_sentences_in_this_session_only(qtbot, tmp_path):
    app, factory, hotkeys, selector, _, _ = _live_app(qtbot, tmp_path, game())
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()
    worker.job_done.emit(_region_job(qtbot, worker, hotkeys, selector).id, SEGS)
    app.set_text_scale(1.25)
    app.set_save_history(False)
    worker.job_done.emit(_region_job(qtbot, worker, hotkeys, selector).id, [PARAGRAPH])
    assert [r[0] for r in _rows(app)] == ["Hello.", "Hello there.", "Go north."]
    app._exit = lambda code: None
    app.quit()
    again, _, _, _, _, _ = _live_app(qtbot, tmp_path, game())
    assert [r[0] for r in _rows(again)] == ["Hello."]
    assert again.config.logging.save_history is False and again.config.overlay.text_scale == 1.25
    again.history.add("game.exe", "New.", "Mới.", "", "one_shot")
    again.set_save_history(True)
    again.history.add("game.exe", "Newer.", "Mới hơn.", "", "one_shot")
    again.quit()
    last, _, _, _, _, _ = _live_app(qtbot, tmp_path, game())
    assert [r[0] for r in _rows(last)] == ["Hello.", "Newer."] and last.config.logging.save_history is True


@pytest.mark.parametrize("values", [{}, {"save_history": None, "save_pairs": "no"}, {"text_scale": 1.0}])
def test_both_logs_are_on_by_default(qtbot, tmp_path, values):
    from app.gui.settings_dialog import save_settings

    save_settings(tmp_path, values)
    app, _, _, _, _ = _app(qtbot, tmp_path=tmp_path)
    assert app.config.logging.save_history is True and app.config.logging.save_pairs is True


def test_save_pairs_reaches_every_running_worker_and_is_remembered(qtbot, tmp_path):
    app, factory, _, _, _ = _app(qtbot, tmp_path=tmp_path)
    app.restart_worker()  # the old worker may still finish a job
    seen = []
    for i, worker in enumerate(factory.workers):
        worker.set_save_pairs = lambda on, i=i: seen.append((i, on))
    app.set_save_pairs(False)
    assert sorted(seen) == [(0, False), (1, False)] and app.config.logging.save_pairs is False
    again, _, _, _, _ = _app(qtbot, tmp_path=tmp_path)
    assert again.config.logging.save_pairs is False and again.config.logging.save_history is True


def test_quit_writes_the_history(qtbot, tmp_path):
    from app.history import HistoryStore

    app, _, _, _, _ = _app(qtbot, tmp_path=tmp_path)
    app._exit = lambda code: None
    app.history.add("game.exe", "Hello.", "Xin chào.", "", "one_shot")
    app.quit()
    assert not app.history._thread.is_alive()
    assert [e.source for e in HistoryStore(tmp_path / "history").entries("game.exe")] == ["Hello."]


# ---- the menu of the main window --------------------------------------------------------------------------------
def test_every_menu_entry_shows_its_own_page(qtbot, tmp_path):
    app, *_ = _live_app(qtbot, tmp_path, game())
    app.show_window()
    window = app.window
    pages = {"terms": app._terms_page, "subtitles": app._subtitles_page, "models": app._models_page,
             "settings": app._settings_page, "history": app._history_page, "home": window.home}
    for name, page in pages.items():
        window.nav.buttons[name].click()
        assert window.current_page() == name and window.stack.currentWidget() is page and page.isVisible()


def test_quitting_asks_about_what_is_typed_on_every_page(qtbot, tmp_path):
    app, *_ = _live_app(qtbot, tmp_path, game())
    app.show_window()
    quits = []
    app._quit_now = lambda: quits.append(1)
    app._models_page.token_edit.setText("hf_secret")
    app._subtitles_page.token_edit.setText("hf_other")
    app._settings_page.notes.setPlainText("Mira: nữ")

    def answer(page, text):
        assert page.isVisible() and quits == []
        next(b for b in page._guard.question.buttons() if b.text() == text).click()

    app.quit()
    answer(app._settings_page, "Lưu")
    answer(app._models_page, "Lưu")
    answer(app._subtitles_page, "Ở lại")
    assert quits == [] and app._subtitles_page.token_edit.text() == "hf_other"
    app.quit()
    answer(app._subtitles_page, "Bỏ thay đổi")
    assert quits == [1]


def test_the_window_size_goes_to_the_apps_settings(qtbot, tmp_path):
    import json

    app, *_ = _live_app(qtbot, tmp_path, game())
    app.set_opacity(1.0)
    app.show_window()
    app.window.resize(app.window.width() + 20, app.window.height() + 10)
    size = [app.window.width(), app.window.height()]
    app.window.hide()
    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert saved["window_size"] == size and saved["opacity"] == 1.0
