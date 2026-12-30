"""ScreenTrans tray app: Ctrl+Alt+T translates a dragged region, Ctrl+Alt+F the whole screen,
Ctrl+Alt+L toggles Live (translate automatically whenever the text in the Live region changes)."""
import argparse
import copy
import itertools
import json
import logging
import os
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QProcess, QRect, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from app import factory, loading
from app.capture import capture_region
from app.config import Config, load_config
from app.glossary import COMMON_GLOSSARY, Glossary, games_dir
from app.gui.floating_button import FloatingButton
from app.gui.fullscreen import FullscreenOverlay
from app.gui.home_page import RECENT, MainWindowState
from app.gui.hotkeys import HotkeyManager
from app.gui.live_overlay import AreaOverlay, DesktopAreaOverlay
from app.gui.main_window import EXCLUDED, MainWindow
from app.gui.overlay import ResultOverlay, physical_to_logical, screen_for_physical, source_is_covered
from app.gui.theme import MENU_STYLE
from app.gui.selector import RegionSelector
from app.gui.source_picker import READABLE, SelectedCapture
from app.gui.win32 import cursor_pos_physical, monitor_rect_at
from app.gui.worker import SUPERSEDED, Job, start_worker
from app.live.controller import LiveController
from app.live.machine import LiveParams
from app.cache import normalize
from app.gui.correct_dialog import Correction
from app.gui.history_page import HistoryPage
from app.gui.models_dialog import ModelsPage
from app.gui.subtitles_page import SubtitlesPage
from app.gui.terms_dialog import TermsPage
from app.gui.update_dialog import UpdateDialog
from app.gui.settings_dialog import (
    LONG_TEXT_MODES, OPACITIES, OVERLAY_STYLES, SCALES, SettingsValues, load_settings, update_settings,
)
from app.gui.settings_page import SettingsPage
from app.gui.foreground import current_game, game_window, window_at as window_at_point
from app.history import Entry, HistoryStore
from app.ocr.deskew import shifted
from app.pipeline import sentence_segments
from app.profiles import DEFAULT_ID, Profile, ProfileStore, _rel, set_aside, to_rel
from app.process_lifecycle import HelperProcesses, remaining_ms
from app.screen_session import CaptureSource, ScreenSession
from app.wgc_capture import WindowsCaptureBackend
from app.paths import default_config_path, inside
from app.translate.providers import (DAILY_LIMIT, HY_MT, NAMES, NO_ADDRESS, NO_KEY, ON_DEVICE, WRONG_KEY,
                                      TranslatorStatus, kind)
from app.translate.remote import DEFAULT_MODELS as LLM_PROVIDERS
from app.usage import Usage
from app.build_info import BUILD_SHA, BUILD_VERSION
from app.update import (UpdateError, UpdateState, check_for_update, cleanup_after_update, download_update, prepare_apply,
                        should_check)

log = logging.getLogger(__name__)

MODELS = ["vinai-en2vi", "opus-mt-en-vi"]
MODES = ("one_shot", "live")
HOTKEYS = [("translate_region", "translate_region"), ("translate_fullscreen", "translate_fullscreen"),
           ("toggle_live", "toggle_live"), ("edit_last", "edit_last")]
LIVE_SCOPES = [("screen", "Toàn màn hình"), ("region", "Vùng")]
TRANSLATING_DELAY_MS = 300
CAPTURE_DELAY_MS = 80  # let the selector shade disappear from the screen before capturing
QUIT_WAIT_MS = 3000
LOADING = "Đang tải model…"
TRANSLATING = "Đang dịch…"
LIVE_RUNS = "Live đang chạy"
LIVE_NEEDS_REGION = "Live đang đợi vùng dịch."
OPENING = "Đang mở nguồn…"
ONE_SHOT_STOPPED = "Đã dừng lần dịch vì bộ dịch vừa đổi."


def start_apply(plan) -> bool:
    """Run apply.cmd detached: paths in its environment; its own folder as the working directory (the install
    folder as cwd would stop it from being renamed); /s /c with the whole quoted path, so a path with spaces or
    non-ASCII characters reaches cmd unchanged."""
    from PySide6.QtCore import QProcessEnvironment

    proc = QProcess()
    proc.setProgram("cmd.exe")
    env = QProcessEnvironment.systemEnvironment()
    for key, value in plan.env.items():
        env.insert(key, value)
    proc.setProcessEnvironment(env)
    proc.setWorkingDirectory(str(plan.cmd.parent))
    if hasattr(proc, "setNativeArguments"):  # Windows
        proc.setNativeArguments(f'/d /s /c ""{plan.cmd}""')
    else:
        proc.setArguments(["/d", "/c", str(plan.cmd)])
    ok = proc.startDetached()
    return bool(ok[0] if isinstance(ok, tuple) else ok)


def display_combo(combo: str) -> str:
    return "+".join(p.strip().capitalize() for p in combo.split("+"))


def app_icon() -> QIcon:
    """The app icon (window, tray, dialogs): app/gui/assets/brand/app.svg, the same drawing as the exe's app.ico."""
    from app.gui.icons import ASSETS

    return QIcon(str(ASSETS / "brand" / "app.svg"))


def game_glossaries() -> list[Path]:
    return sorted(games_dir().glob("*.json"))


class TrayApp(QObject):
    # Update workers only emit; the slots touch Qt state on the GUI thread.
    update_found = Signal(object)
    update_progress = Signal(int, int)
    update_done = Signal()
    update_failed = Signal(str)
    update_notice = Signal(str)
    manual_check_done = Signal()
    download_progress = Signal(str, int)  # "<provider>/<model>", percent
    download_done = Signal(str, str)      # "<provider>/<model>", error ("" = ok)
    history_changed = Signal(str)         # game id: sentences of that game were added or corrected
    history_cleared = Signal()            # a deletion was tried: _pending_clears() tells what is still on the disk

    def __init__(
        self,
        config: Config,
        worker_factory=start_worker,
        hotkeys=None,
        selector=None,
        capture: Callable[[int, int, int, int], object] = capture_region,
        monitor_at: Callable[[int, int], tuple[int, int, int, int]] = monitor_rect_at,
        cursor: Callable[[], tuple[int, int]] = cursor_pos_physical,
        capture_delay_ms: int = CAPTURE_DELAY_MS,
        foreground: Callable = current_game,
        window_of: Callable = game_window,
        timers: bool = True,
        window_at: Callable | None = None,
        capture_backend=None,
    ):
        super().__init__()
        self.config = config
        self._worker_factory = worker_factory
        self.hotkeys = hotkeys if hotkeys is not None else HotkeyManager()
        self.selector = selector if selector is not None else RegionSelector()
        self._capture = capture
        self._monitor_at = monitor_at
        self._cursor = cursor
        self._capture_delay_ms = capture_delay_ms
        self._exit = os._exit  # last resort when a worker thread is stuck in a download / model load
        self._closing = False
        self._helpers = HelperProcesses()
        if capture_backend is None and capture is capture_region and os.name == "nt":
            capture_backend = WindowsCaptureBackend(self._helpers)
        self.selected_capture = SelectedCapture(capture_backend, self) if capture_backend is not None else None
        self._selected_live = False
        self._live_key: tuple[str, int, int] | None = None
        self._selected_one_shot = None
        self._selected_ticket = None
        self._selected_so_far: list = []  # what a slow translator has shown of that job
        self._selected_overlays = {}
        self._capture_message = ""
        self._capture_failed = False  # the message is an error
        self._capture_seen = False  # it was on the home page while that was in sight
        self._load_error: str | None = None  # why the translator / OCR did not load; "Thử lại" is shown
        self._loading: tuple[int, int] | None = None  # worker loading: (done, total) bytes, (0, 0) busy, None idle
        self._prepare_jobs: dict[int, tuple] = {}     # unfinished prepare job -> (mode, set_game id, provider)
        self._prepared: set[tuple] = set()            # those keys the current worker has loaded
        self._ocr_used = {mode: "" for mode in MODES}  # what the worker says it read with, per mode
        self._ocr_fallback: dict[str, tuple[str, str, str]] = {}  # mode -> (wanted, used, reason)
        self._translator_used = ""  # what the worker's last result came from, in either mode
        self._translator_fallback: tuple[str, str, str] | None = None  # (wanted, used, reason) while it lasts
        self._in_use_game: str | None = None  # the game the in-use state is about
        self._stale_until: int | None = None  # the set_game job before which reports are about an older choice
        self._downloads: dict[str, int] = {}  # "<provider>/<model>" -> percent
        self._download_failed: set[str] = set()
        self.download_progress.connect(self._on_download_progress)
        self.download_done.connect(self._on_download_done)
        self._ids = itertools.count(1)
        self._thread = None
        self.worker = None
        self._retired = []
        self.ready = False
        self.error: str | None = None
        self.last_message = ""
        self.region_overlay: ResultOverlay | FullscreenOverlay | None = None
        self.fullscreen_overlay: FullscreenOverlay | None = None
        self._region_job: int | None = None
        self._region_rect: tuple[int, int, int, int] | None = None
        self._fullscreen_job: int | None = None
        self._fullscreen_origin = (0, 0)
        self.live: LiveController | None = None
        self._live_timer_enabled = True
        self._selecting_live = False
        self._foreground = foreground
        self._hwnd_cache: dict = {}
        self._window_of = window_of if window_of is not game_window else (lambda exe: game_window(exe, cache=self._hwnd_cache))
        # the window under a selected Live region (real Win32 only with the real foreground detection; fakes: none)
        self._window_at = window_at or (window_at_point if foreground is current_game else (lambda x, y: None))
        self._set_game_job: int | None = None
        self.profiles = ProfileStore(self._data_dir() / "profiles")
        try:
            self.profiles.migrate_phase4a(self._data_dir(), self._monitor_at(0, 0))
        except OSError:
            pass
        self._game = None            # last game window seen in the foreground (GameWindow)
        self._live_game: str | None = None
        self._live_monitor: tuple[int, int, int, int] | None = None
        self._worker_game: str | None = None  # profile whose glossary/overrides the worker uses
        self._select_ctx = None
        self._last_segments: list = []   # last one-shot result, drawn again after a correction
        self._last_game: str | None = None  # the game it belongs to
        # one-shot job -> the game it was sent for, and that game's corrections saved while it runs: its rows come later
        self._one_shots: dict[int, tuple[str, dict[str, str]]] = {}
        self._history_failed = False
        self._clears: set[str | None] = set()  # games (None: all) whose deletion may still have to reach the disk
        self._off_until_restart: set[str] = set()  # save_history / save_pairs: off, which could not be saved
        self._subtitle_cache: dict = {}  # game id -> ((mtime, size), app.subtitles.Index | None)
        self._settings_profile = self._profile()  # whose settings the settings page shows
        self._update = UpdateState()
        self._update_zip: Path | None = None
        self._manual_checking = False
        self.update_found.connect(self._on_update_found)
        self.update_progress.connect(self._on_update_progress)
        self.update_done.connect(self._on_update_done)
        self.update_failed.connect(self._on_update_failed)
        self.update_notice.connect(self._on_update_notice)
        self.manual_check_done.connect(self._on_manual_check_done)
        self._apply_saved_settings()
        self.history = HistoryStore(self._data_dir() / "history", enabled=self.config.logging.save_history)
        self._build_tray()
        self._build_window()
        if self.selected_capture is not None:
            self.selected_capture.selection_changed.connect(self._selected_source_changed)
            self.selected_capture.frame_changed.connect(self._selected_geometry_changed)
            self.selected_capture.message.connect(self._capture_problem)
            if isinstance(self.selected_capture.backend, WindowsCaptureBackend):
                self.selected_capture.can_read = self._clean_selected_capture
        if timers:
            self._game_timer = QTimer(self)
            self._game_timer.timeout.connect(self._check_foreground)
            self._game_timer.start(1000)
        self.hotkeys.triggered.connect(self._on_hotkey)
        self.selector.selected.connect(self._on_region_selected)

    # ---- tray -------------------------------------------------------------------------------
    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(app_icon())
        self.tray.setToolTip("ScreenTrans")
        menu = QMenu()
        menu.setStyleSheet(MENU_STYLE)
        hk = self.config.hotkeys
        self.open_action = menu.addAction("Mở ScreenTrans", self.show_window)
        menu.addAction(f"Dịch vùng ({display_combo(hk.translate_region)})",
                       lambda: self._run_from_window(self.translate_region))
        menu.addAction(f"Toàn màn hình ({display_combo(hk.translate_fullscreen)})",
                       lambda: self._run_from_window(self.translate_fullscreen))
        self.live_action = menu.addAction(f"Live ({display_combo(hk.toggle_live)})",
                                          lambda: self._run_from_window(self.toggle_live))
        self.live_action.setCheckable(True)
        scopes = menu.addMenu("Live dịch")
        scope_group = QActionGroup(menu)
        self.live_scope_actions: dict[str, QAction] = {}
        for scope, label in LIVE_SCOPES:
            action = scopes.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda checked=False, sc=scope: self.set_live_scope(sc))
            scope_group.addAction(action)
            self.live_scope_actions[scope] = action
        regions = menu.addMenu("Vùng Live")
        regions.addAction("Chọn vùng Live…", lambda: self._run_from_window(self.select_live_region))
        regions.addAction("Thêm vùng Live", lambda: self._run_from_window(self.add_live_region))
        regions.addAction("Thêm vùng bỏ qua", lambda: self._run_from_window(self.add_ignore_region))
        regions.addAction("Xóa vùng Live", self.clear_live_regions)
        menu.addAction(f"Sửa bản dịch gần nhất ({display_combo(hk.edit_last)})", self.edit_last)
        menu.addAction("Thuật ngữ của game…", lambda: self.open_page("terms"))
        menu.addAction("Phụ đề dịch sẵn…", lambda: self.open_page("subtitles"))
        self.game_action = menu.addAction("Game: —")
        self.game_action.setEnabled(False)
        menu.addSeparator()
        self.status_action = menu.addAction(LOADING)
        self.status_action.setEnabled(False)
        self.retry_action = menu.addAction("Thử lại", self.restart_worker)
        self.retry_action.setVisible(False)
        self.models_menu = menu.addMenu("Model")
        self.model_actions: dict[tuple[str, str], QAction] = {}  # (provider, model) -> its entry
        self._model_menu_rows: list = []
        self._fill_model_menu([], ("", ""))
        menu.addAction("Cài đặt…", lambda: self.open_settings())
        menu.addAction("Mở thư mục dữ liệu", self._open_data_dir)
        menu.addSeparator()
        menu.addAction("Thoát", self.quit)
        self._menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)

    def _build_window(self) -> None:
        from app.ocr import engines

        options = [(e.name, e.label + ("" if engines.available(e.name) else " — chưa cài"), engines.available(e.name))
                   for e in engines.WINDOWS]
        self.window = MainWindow(app_icon(), options, data_dir=self._data_dir(),
                                 overlay=self.config.overlay)
        self.window.select_source.connect(self._choose_source)
        self.window.use_source.connect(self._use_source)
        self.window.refresh_sources.connect(self._refresh_sources)
        self.window.translate_selected.connect(lambda: self._run_from_window(self._translate_selected))
        self.window.translator_chosen.connect(self.select_translator)
        self.window.toggle_live.connect(lambda: self._run_from_window(self.toggle_live))
        self.window.select_live_region.connect(lambda: self._run_from_window(self.select_live_region))
        self.window.retry.connect(self.restart_worker)
        self.window.open_entry.connect(self._open_entry)
        self.window.live_scope_changed.connect(self.set_window_scope)
        self.window.scale_changed.connect(self.set_text_scale)
        self.window.style_changed.connect(self.set_style)
        self.window.ocr_changed.connect(self.select_ocr)
        self.window.page_requested.connect(self._on_page_requested)
        self._previewed = ""  # the source whose picture the home page has
        self._live_previewed: list | None = None  # Live's translations it was given last
        self._preview_timer = QTimer(self, interval=self.PREVIEW_EVERY_MS)
        self._preview_timer.timeout.connect(self._refresh_preview)
        self.window.home.in_sight.connect(self._on_home_in_sight)
        self._build_history()
        self._build_terms()
        self._build_subtitles()
        self._build_models()
        self._build_settings()
        self._recent_id = ""  # the game whose sentences the home page shows
        self._recent_timer = QTimer(self, singleShot=True, interval=self.RECENT_AFTER_MS)
        self._recent_timer.timeout.connect(self._refresh_recent)
        self.history_changed.connect(self._on_history_changed)
        self.window.visibilityChanged.connect(self._on_window_visibility_changed)
        self._floating_button: FloatingButton | None = None
        if self.config.floating_button:
            self._add_floating_button()
        # another app in front (the game clicked): the window goes to the "T" button instead of staying behind it
        QApplication.instance().applicationStateChanged.connect(self._on_application_state)
        self.refresh_window()

    # ---- the picture of the source on the home page ---------------------------------------------------
    PREVIEW_EVERY_MS = 500

    def _on_home_in_sight(self, in_sight: bool) -> None:
        if in_sight:
            self._refresh_preview()
            self._preview_timer.start()
            self._refresh_recent()
            self._drop_seen_message()
            self._list_sources()
        else:
            self._preview_timer.stop()
            if self.selected_capture is not None:
                self.selected_capture.stop_tiles()

    def _refresh_preview(self) -> None:
        """Hand on what the capture and Live have anyway: nothing is captured or read for the preview."""
        capture = self.selected_capture
        if capture is not None and capture.last_frame is not None:
            self.window.home.preview.set_frame(capture.last_frame.image)
        self._preview_live()

    def _preview_live(self) -> None:
        """Live's translations, once they change: until then a one-shot made meanwhile is the newest. While Live has no
        regions it waits for a source that cannot be read, and has cleared its blocks; the last picture keeps them."""
        if not self._selected_live or self.live is None or not self.live.running or not self.live.regions:
            return
        shown = self.live.preview_segments()
        if shown != self._live_previewed:
            self._live_previewed = shown
            self.window.home.preview.set_segments(shown)

    def _preview_one_shot(self, segments: list, frame) -> None:
        self._refresh_preview()  # the picture (this window may be hidden), and what Live had shown before
        dx, dy = self._fullscreen_origin[0] - frame.bounds[0], self._fullscreen_origin[1] - frame.bounds[1]
        self.window.home.preview.set_segments([replace(s, box=shifted(s.box, s.angle, dx, dy)) for s in segments])

    def _forget_preview(self) -> None:
        """Another source or region was chosen: the old translations go, with another source its picture too."""
        source = self.selected_capture.source
        preview = self.window.home.preview
        if source is None or source.source_id != self._previewed:
            self._previewed = source.source_id if source is not None else ""
            preview.set_frame(None)
        preview.set_segments([])
        self._live_previewed = None

    # ---- "Vừa dịch" on the home page ------------------------------------------------------------------
    RECENT_AFTER_MS = 200  # sentences that come close together are one refresh

    def _recent(self, p: Profile, has_source: bool) -> tuple[tuple[Entry, ...], str]:
        """(sentences, game's name): the game of the window; without a source the game played last."""
        self._recent_id = p.id if has_source else next(iter(self.history.games()), "")
        if not self._recent_id:
            return (), ""
        shown = p if has_source else self.profiles.get_or_default(self._recent_id)
        return tuple(self.history.entries(self._recent_id)[:RECENT]), shown.name or shown.id

    def _on_history_changed(self, game: str) -> None:
        if self.window.home.isVisible() and (game == self._recent_id or not self._recent_id):
            if not self._recent_timer.isActive():  # not started again: a steady stream must not postpone it
                self._recent_timer.start()

    def _refresh_recent(self) -> None:
        if self.window.home.isVisible():  # Live adds sentences all the time: a hidden page catches up when it is shown
            has_source = self.selected_capture is not None and self.selected_capture.source is not None
            self.window.home.show_recent(*self._recent(self._window_profile(), has_source), has_source)

    def _open_entry(self, entry: Entry) -> None:
        """The history of its game, with this sentence chosen."""
        self.window.show_page("history", lambda: self._history_page.select(entry))
        self.window.bring_up()

    def _build_history(self) -> None:
        self._history_page = page = HistoryPage(self.history, lambda game: self._game_profile(game).name,
                                                self._known_terms)
        page.go_home.connect(lambda: self.window.show_page("home"))

        def apply(game: str, fixes: list[Correction], terms: list) -> None:
            if not self._apply_corrections(game, fixes, terms):
                page.not_saved()

        page.corrected.connect(lambda game, entry, text: apply(
            game, [Correction(entry.source, entry.translation, text)], []))
        page.terms_added.connect(lambda game, terms: apply(game, [], terms))
        self.window.set_page("history", page)
        self.history_changed.connect(page.history_changed)

    def _show_history(self) -> None:
        """Its menu entry: the current game, unless something is still being typed there."""
        if not self._history_page.unsaved():
            self._history_page.show_game(self._played_game())

    def _played_game(self) -> str:
        """The current game; the one played last while none is known."""
        game = self._window_profile().id
        if game == DEFAULT_ID and not self.history.entries(game):
            return next(iter(self.history.games()), game)
        return game

    def _on_page_requested(self, page: str) -> None:
        """A menu entry was chosen: its page is filled."""
        handlers = {"history": self._show_history, "terms": self._show_terms, "subtitles": self._show_subtitles,
                    "models": self._models_page.refresh, "settings": self._show_settings}
        if page in handlers:
            handlers[page]()

    def open_page(self, page: str) -> None:
        """A menu entry of the window, chosen from outside it."""
        self.window.show_page(page)
        self.window.bring_up()

    def show_window(self) -> None:
        self.refresh_window()
        self.window.bring_up()
        if self._floating_button is not None:
            self._floating_button.hide()

    HIDE_AFTER_MS = 300  # "inactive" must last this long before the window goes to the "T" button

    def _on_application_state(self, state) -> None:
        """Our app lost the front: hide the window (the floating button / tray brings it back). Checked again a
        moment later: reopening from the floating button hands the focus from the button to the window, and Qt
        reports the app inactive in between (the window was hidden again at once: "click to open does nothing")."""
        if state == Qt.ApplicationInactive and not self._closing:
            QTimer.singleShot(self.HIDE_AFTER_MS, self._hide_if_behind)

    def _ours_in_front(self) -> bool:
        return QApplication.applicationState() == Qt.ApplicationActive or QApplication.activeWindow() is not None

    def _hide_if_behind(self) -> None:
        """Not while one of our own dialogs is open (a question, a file picker): those keep the app's place."""
        if self._closing or not self.window.isVisible() or self._ours_in_front():
            return
        if QApplication.activeModalWidget() is not None:
            return
        self.window.hide()

    def _on_window_visibility_changed(self, visible: bool) -> None:
        """Show the floating button when the main window closes to the tray."""
        if not visible and self._floating_button is not None and not self._closing:
            self._floating_button.show()
            self._floating_button.move_to_current_position()
        elif visible and self._floating_button is not None:
            self._floating_button.hide()

    def _status_line(self, busy: bool, live_running: bool) -> tuple[str, str]:
        """(text, tone) of the home page's status: everything that is true now, the most important first."""
        if busy:
            return self.status_action.text(), ""
        source, source_failed = self._source_message()
        if live_running and not source and self._needs_region():
            source, source_failed = LIVE_NEEDS_REGION, False
        said = []  # (text, whether it is a problem)
        if self._capture_message:
            said.append((self._capture_message, self._capture_failed))
        elif source:
            said.append((source, source_failed))
        if self._load_error is not None:  # "Thử lại" stands beside it. A press that failed for it says nothing new
            said = [(self._ready_status(), True), *(part for part in said
                                                      if not self._load_error or self._load_error not in part[0])]
        elif live_running and not source and self.status_action.text() == loading.READY:
            if not said:
                return LIVE_RUNS, "live"
            said.insert(0, (LIVE_RUNS, False))
        if not said:
            return self.status_action.text(), ""
        return " · ".join(text for text, _ in said), "problem" if any(failed for _, failed in said) else ""

    def _window_state(self) -> MainWindowState:
        live_running = self._selected_live or (self.live is not None and self.live.running)
        selected = self.selected_capture
        source = selected.source if selected is not None else None
        p = self._window_profile()
        hk = self.config.hotkeys
        bar = None
        if self._loading is not None:  # bytes -> whole MB for the bar; (0, 0) stays busy
            bar = (round(self._loading[0] / 1e6), round(self._loading[1] / 1e6))
        status, tone = self._status_line(bar is not None, live_running)
        source_state = "" if source is None else {"ready": "live", "expired": "lost"}.get(selected.status, "waiting")
        recent, recent_game = self._recent(p, source is not None)
        rows, choice, choice_kind, targets = self._translator_view(p)
        return MainWindowState(
            status=status, tone=tone, loading=bar, can_retry=self.retry_action.isVisible(),
            live_running=live_running,
            live_scope=("screen" if selected.scope == "whole" else "region") if selected is not None else p.scope,
            style=p.style, text_scale=self.config.overlay.text_scale,
            region_hotkey=display_combo(hk.translate_region), fullscreen_hotkey=display_combo(hk.translate_fullscreen),
            live_hotkey=display_combo(hk.toggle_live),
            capture_kind=source.kind if source else "", capture_label=source.label if source else "",
            source_state=source_state, source_reason=self._source_reason(),
            regions=tuple(selected.regions) if source is not None and selected.scope == "region" else (),
            needs_region=self._needs_region(),
            recent=recent, recent_game=recent_game,
            translators=tuple(rows), translator=choice, translator_kind=choice_kind, translator_targets=targets,
            translator_status=self.translator_status(p),
            one_shot_ocr=self._ocr_choice(p, "one_shot"), live_ocr=self._ocr_choice(p, "live"),
            in_use_ocr=self._ocr_lines(p),
        )

    @staticmethod
    def _ocr_choice(p: Profile, mode: str) -> str:
        engine = p.ocr_for(mode)
        return engine if engine not in ("auto", "", None) else "windows"

    def _model_ready(self, model_id: str) -> bool:
        """The app's default model is always usable (loaded, downloaded if needed, on Prepare); others once on disk."""
        from app.models import installed

        return model_id == self.config.translator.model or model_id in installed(self._data_dir())

    # ---- the game's translator: one choice, for one-shot and Live alike ------------------------------------------
    def _unusable(self, provider: str, model: str) -> str:
        """Why this translator cannot be used now (one of our own fixed texts), "" when it can."""
        from app.secrets import KeyStore
        from app.translate import assets

        data_dir = self._data_dir()
        if kind(provider) == "online":
            if provider == "kaggle" and not self._llm_settings()["kaggle_url"]:
                return NO_ADDRESS
            return "" if KeyStore(data_dir).get(provider) else NO_KEY
        ready = {"hy-mt": lambda: assets.hy_mt_ready(data_dir),
                 "hy-mt3": lambda: assets.hy_mt_ready(data_dir, "hy-mt3"),
                 "firefox": lambda: assets.firefox_model(data_dir) is not None,
                 "local": lambda: not model or self._model_ready(model)}[provider]()
        return "" if ready else "chưa tải xong"

    def _resolve(self, p: Profile) -> tuple[str, str, str]:
        """(provider, model, reason) the worker uses: the game's choice, or an on-device model with the reason while
        that choice cannot be used."""
        provider, model = p.translator()
        reason = self._unusable(provider, model)
        return ("local", self._fallback_model(), reason) if reason else (provider, model, "")

    def _fallback_model(self) -> str:
        """The Marian model that works in place of a translator that cannot: the one chosen last, if it is on this
        computer, else the app's default ("")."""
        last = self._last_translators()
        provider, model = last.get("local") or last.get("offline", ("", ""))
        return model if provider == "local" and model and self._model_ready(model) else ""

    def _last_translators(self) -> dict[str, tuple[str, str]]:
        """kind -> the translator of that kind that was used last (settings.json `last_translator`); "local" -> the
        last Marian model, also after another offline translator was chosen."""
        saved = load_settings(self._data_dir()).get("last_translator")
        found = {}
        for of_kind, choice in saved.items() if isinstance(saved, dict) else ():
            if (isinstance(choice, list) and len(choice) == 2 and all(isinstance(part, str) for part in choice)
                    and choice[0] in NAMES and (kind(choice[0]) == of_kind or of_kind == choice[0] == "local")):
                found[of_kind] = tuple(choice)
        return found

    def _named(self, provider: str, model: str) -> tuple[str, str]:
        """The choice with its model spelled out where the profile leaves it to the app."""
        return provider, model or (self.config.translator.model if provider == "local" else self._cloud_model(provider))

    def _translator_view(self, p: Profile) -> tuple[list, tuple[str, str], str, dict[str, tuple[str, str]]]:
        """What TranslatorPicker.render shows for the game: rows, the choice, its kind, and where each kind leads."""
        from app.translate.catalog import with_models
        from app.translate.remote import SUGGESTED_MODELS

        choice = self._named(*p.translator())
        models = {e: tuple(filter(None, (self._cloud_model(e), *names))) for e, names in SUGGESTED_MODELS.items()}
        rows = with_models(self._catalog(p), models, choice)
        last = self._last_translators()
        offline, online = last.get("offline"), last.get("online")
        if offline is None or self._unusable(*offline):
            offline = ("local", "")
        if online is None or self._unusable(*online):
            others = [row for row in rows if row.group == "online"]
            row = next((row for row in others if row.ready), None)
            if row is not None:
                online = (row.provider, row.model)
            elif online is None:
                online = (others[0].provider, others[0].model)
        return rows, choice, kind(choice[0]), {"offline": self._named(*offline), "online": self._named(*online)}

    def _render_picker(self, picker, p: Profile) -> None:
        picker.render(*self._translator_view(p), self.translator_status(p))

    def translator_status(self, p: Profile | None = None) -> TranslatorStatus:
        """The game's translator, and the on-device model that works in its place while it cannot."""
        p = p or self._window_profile()
        choice = p.translator()
        chosen_kind, name = kind(choice[0]), self._translator_name(*choice)
        reason = self._resolve(p)[2]
        if reason:  # known before anything runs
            return TranslatorStatus(chosen_kind, name, self._translator_name("local", self._fallback_model()), reason)
        fallback = self._translator_fallback
        if choice[0] in LLM_PROVIDERS:  # as the worker counts it: the day may have turned since its last report
            if not Usage(self._data_dir()).allows(1, self._llm_settings()["daily_limit"]):
                return TranslatorStatus(chosen_kind, name, self._translator_name("local", self._fallback_model()),
                                        DAILY_LIMIT)
            if fallback is not None and fallback[2] == DAILY_LIMIT:
                fallback = None
        if fallback is not None and fallback[0] == name:
            return TranslatorStatus(chosen_kind, name, *fallback[1:])
        return TranslatorStatus(chosen_kind, name)

    def _catalog(self, p: Profile) -> list:
        """Every translator with its state, one row for each provider."""
        from app.model_catalog import ModelRow, catalog
        from app.models import installed
        from app.translate.catalog import build_catalog

        data_dir = self._data_dir()
        default = self.config.translator.model
        rows = catalog([], installed(data_dir), {}, default)
        known = {row.id for row in rows}
        provider, model = p.translator()
        chosen = [model] if provider == "local" and model else []  # listed even when its files are gone
        rows += [ModelRow(mid, mid, "missing", None, None, 0, False, mid == default)
                 for mid in dict.fromkeys([*self._model_ids(), *chosen]) if mid not in known]
        return build_catalog(model_rows=rows, **{k: v for k, v in self._catalog_inputs(p).items() if k != "has_source"})

    def _cloud_model(self, engine: str) -> str:
        """An online translator's app-wide model (Cài đặt → Tên model); "" when it has no such name."""
        from app.translate.remote import DEFAULT_MODELS

        default = "" if engine == "kaggle" else DEFAULT_MODELS.get(engine, "")  # the server knows its own model
        return self._llm_settings()["models"].get(engine, "") or default

    def _catalog_inputs(self, p: Profile) -> dict:
        """Everything but the Marian models for translate.catalog (the model page reads those itself)."""
        from app.secrets import KeyStore
        from app.translate import assets
        from app.translate.catalog import OfflineProvider, OnlineProvider

        data_dir = self._data_dir()
        keys = KeyStore(data_dir)._load()  # one decrypt for every provider
        llm = self._llm_settings()
        offline = [*(OfflineProvider(name, NAMES[name], assets.hy_mt_ready(data_dir, name),
                                     assets.HY_MT_MODELS[name][1].size) for name in HY_MT),
                   OfflineProvider("firefox", NAMES["firefox"], assets.firefox_model(data_dir) is not None, 0)]
        online = [OnlineProvider(e, label, bool(keys.get(e)), e == "kaggle", bool(llm["kaggle_url"]))
                  for e, label in NAMES.items() if e not in ON_DEVICE]
        has_source = self.selected_capture is not None and self.selected_capture.source is not None
        choices = self._named(*p.translator()) if has_source else None  # no source chosen, no game: nothing "in use"
        return {"offline": offline, "online": online, "downloading": dict(self._downloads),
                "failed": set(self._download_failed), "choices": choices, "has_source": has_source}

    def _games_using(self, model_id: str) -> list[str]:
        """The games whose translator is this Marian model."""
        return [p.name or p.id for p in self.profiles.all() if p.translator() == ("local", model_id)]

    def _ocr_lines(self, p: Profile) -> dict[str, str]:
        """What each mode really reads with: the worker's last report, else the choice; " — <why>" on a fallback."""
        from app.ocr import engines

        labels = {engine.name: engine.label for engine in engines.WINDOWS}
        lines = {}
        for mode in MODES:
            wanted = labels.get(self._ocr_choice(p, mode), "Windows OCR")
            used, fallback = self._ocr_used[mode], self._ocr_fallback.get(mode)
            if fallback is not None and fallback[0] == wanted and used in ("", fallback[1]):  # not an older choice's
                lines[mode] = f"{fallback[1]} — {fallback[0]}: {fallback[2]}"
            else:
                lines[mode] = used or wanted
        return lines

    def _translator_name(self, provider: str, model: str) -> str:
        return (model or self.config.translator.model) if provider == "local" else NAMES[provider]

    def _profile_translator(self, p: Profile) -> str:
        return self._translator_name(*self._resolve(p)[:2])

    def _game_profile(self, game: str) -> Profile:
        """The game's profile; the window's own, or the settings page's, when it is that game (it may not be saved
        yet)."""
        p = self._window_profile()
        if p.id != game and self._settings_profile.id == game:
            return self.profiles.fresh(self._settings_profile)
        return p if p.id == game else self.profiles.get_or_default(game, "Mặc định" if game == DEFAULT_ID else "")

    def _save_profile(self, p: Profile) -> bool:
        """False: it could not be saved, the user was told, and the window shows again what holds."""
        try:
            self.profiles.save(p)
        except OSError as e:
            log.warning("profile: not saved (%s)", type(e).__name__)
            self.notify("Không lưu được thiết lập của game. Hãy thử lại.")
            scope = self._window_profile().scope
            for sc, action in self.live_scope_actions.items():
                action.setChecked(sc == scope)
            self.refresh_window()
            return False
        return True

    def select_translator(self, provider: str, model: str = "", game: str = "") -> None:
        """Choose the translator of a game ("" = the one the window shows), for one-shot and Live alike. One that
        cannot be used yet changes nothing: the place where it is set up opens instead."""
        if provider not in NAMES:
            return
        if kind(provider) == "online" and model == self._cloud_model(provider):
            model = ""  # the app-wide model: the game keeps following it
        if self._unusable(provider, model):
            self._set_up_translator(provider, model, game)
            self.refresh_window()
            return
        p = self._game_profile(game) if game else self._window_profile()
        old = p.translator()
        if self._named(*old) == self._named(provider, model) and not p.unread:  # defaults are not its choice
            self.refresh_window()  # the tray unchecked the entry that was clicked again
            return
        p = p.with_translator(provider, model)
        if not self._save_profile(p):
            return
        last = {of_kind: list(choice) for of_kind, choice in {
            **self._last_translators(), kind(old[0]): old, kind(provider): (provider, model),
            **{"local": choice for choice in (old, (provider, model)) if choice[0] == "local"}}.items()}
        self._save_settings(lambda s: s.update(last_translator=last), tell=False)  # the choice itself is saved
        self._stop_sending(p.id)  # at once, also when the worker has gone on to another game since
        if p.id in (self._window_profile().id, self._worker_game):
            self._translator_fallback = None
            self._worker_game = None
            self._capture_message = ""  # what a press with the old translator said
            stopped = bool(self._one_shots)
            self._close_overlays()
            if self._selected_live or (self.live is not None and self.live.running):
                self._restart_live()
            else:
                self._send_set_game(p)
            if self._load_error != self.error:  # a prepare that failed; whether it does with this one is found out now
                self._end_loading()
                self._prepare_selected_source()
            if stopped:
                self._capture_status(ONE_SHOT_STOPPED)
        self.refresh_window()

    def _stop_sending(self, game: str | None = None) -> None:
        """No further request with text of this game (None: of any game) until it is sent to the worker again."""
        if self.worker is not None:
            self.worker.stop_sending(game)

    def _set_up_translator(self, provider: str, model: str = "", game: str = "") -> None:
        """Open the place where this translator is made usable: its row on the model page, or its key."""
        if kind(provider) == "offline":
            self.open_models((provider, model))
        else:
            self.open_settings(self._game_profile(game) if game else self._window_profile(), provider)

    def refresh_window(self) -> None:
        state = self._window_state()
        self.window.render(state)
        self._fill_model_menu(state.translators, state.translator)
        self._models_page.update_catalog()  # a download or a new choice shows there too
        if self._settings_page.isVisible():  # a hidden one catches up when it is shown
            self._render_settings()

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_window()

    def _run_from_window(self, action: Callable[[], None]) -> None:
        if self._closing:
            return
        self._remember_game()  # same game context as the hotkey path; our own window is ignored by current_game
        action()

    def notify(self, message: str) -> None:
        self.last_message = message
        self.tray.showMessage("ScreenTrans", message)

    def _data_dir(self) -> Path:
        return Path(self.config.paths.data_dir)

    def _open_data_dir(self) -> None:
        path = self._data_dir()
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # ---- lifecycle ----------------------------------------------------------------------------
    def start(self) -> None:
        self.tray.show()
        self.show_window()
        # an update replaces the app: whatever an earlier update left (old backup, staged copy, zip) goes, in the
        # background (hundreds of MB)
        install = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None
        threading.Thread(target=cleanup_after_update, args=(install, self._data_dir()), daemon=True,
                         name="update-cleanup").start()
        failed = []
        for name, attr in HOTKEYS:
            combo = getattr(self.config.hotkeys, attr)
            try:
                ok = self.hotkeys.register(name, combo)
            except ValueError:
                ok = False
            if not ok:
                failed.append(display_combo(combo))
        if failed:
            self.notify("Không đăng ký được " + ", ".join(failed) + " (phím đang bị app khác dùng?)")
        self.restart_worker()
        self._maybe_check_update()

    # ---- stable release updates -----------------------------------------------------------------
    def _deferred_version_path(self) -> Path:
        return self._data_dir() / "update" / "deferred_version"

    def _get_deferred_version(self) -> str:
        try:
            return self._deferred_version_path().read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            return ""

    def _set_deferred_version(self, version: str) -> None:
        try:
            self._deferred_version_path().parent.mkdir(parents=True, exist_ok=True)
            self._deferred_version_path().write_text(version, encoding="utf-8")
        except OSError:
            pass

    def _maybe_check_update(self) -> None:
        """Surface a previous installation failure and check stable releases at most once per day."""
        marker = self._data_dir() / "update" / "update-error.txt"
        if marker.is_file():
            self.notify("Cập nhật lần trước lỗi; hãy tải bản mới từ trang phát hành.")
            marker.unlink(missing_ok=True)
        self._render_update()  # manual entry stays visible even when the automatic check is skipped
        if BUILD_VERSION == "dev":
            return
        stamp = self._data_dir() / "update" / ("last_check_" + BUILD_VERSION)
        try:
            last = float(stamp.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            last = 0.0
        if not should_check(time.time(), last):
            return
        def run() -> None:
            try:
                stamp.parent.mkdir(parents=True, exist_ok=True)
                stamp.write_text(str(time.time()), encoding="utf-8")
            except OSError:
                pass
            info = check_for_update(BUILD_VERSION)
            if info is not None:
                self.update_found.emit(info)
        threading.Thread(target=run, name="update-check", daemon=True).start()

    def _update_button_state(self) -> tuple[str | None, bool]:
        s = self._update
        if s.phase == "idle":
            text = "Kiểm tra cập nhật"
        elif s.phase == "available":
            text = f"Có bản mới {s.info.version} — Tải cập nhật"
        elif s.phase == "downloading":
            text = f"Đang tải cập nhật… {s.percent}%"
        else:
            text = f"Cập nhật & khởi động lại ({s.info.version})"
        return text, s.phase != "downloading"

    def _render_update(self) -> None:
        self._settings_page.set_update(*self._update_button_state())

    @Slot(object)
    def _on_update_found(self, info) -> None:
        """Keep the update available after the confirmation is deferred."""
        self._update.on_found(info)
        self._render_update()
        if self._get_deferred_version() == info.version or getattr(self, "_update_dialog", None) is not None:
            return

        def closed() -> None:
            self._update_dialog = None

        dlg = UpdateDialog(info.version, parent=None,
                           on_confirm=lambda: (closed(), self._start_download(info)),
                           on_defer=lambda: (closed(), self._set_deferred_version(info.version)),
                           notes=info.notes)
        dlg.rejected.connect(closed)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        self._update_dialog = dlg
        dlg.open()  # never exec(): a nested event loop at startup blocked hotkeys / Live behind the dialog
        dlg.raise_()
        dlg.activateWindow()

    @Slot(int, int)
    def _on_update_progress(self, done: int, total: int) -> None:
        self._update.on_progress(done, total)
        self._render_update()

    @Slot()
    def _on_update_done(self) -> None:
        self._update.on_downloaded()
        self._render_update()

    @Slot(str)
    def _on_update_failed(self, message: str) -> None:
        self._update.on_error(message)
        self._render_update()
        self.notify(f"Cập nhật: {message}")

    @Slot(str)
    def _on_update_notice(self, message: str) -> None:
        self.notify(message)

    @Slot()
    def _on_manual_check_done(self) -> None:
        self._manual_checking = False

    def _start_download(self, info) -> None:
        """"Cập nhật ngay" in the dialog, or the update button while an update is available."""
        if self._update.phase != "available" or self._update.info is None:
            return  # already downloading / downloaded: never two downloads into the same file
        self._update.on_progress(0, 0)
        self._render_update()

        def run() -> None:
            try:
                self._update_zip = download_update(
                    info, self._data_dir() / "update",
                    progress=lambda done, total: self.update_progress.emit(done, total))
            except UpdateError as e:
                self.update_failed.emit(str(e))
                return
            self.update_done.emit()
        threading.Thread(target=run, name="update-download", daemon=True).start()

    def _check_now(self) -> None:
        if BUILD_VERSION == "dev" or self._manual_checking:
            return
        self._manual_checking = True

        def run() -> None:
            try:
                info = check_for_update(BUILD_VERSION)
                if info is not None:
                    self.update_found.emit(info)
                else:
                    self.update_notice.emit("Bạn đang dùng phiên bản mới nhất.")
            finally:
                self.manual_check_done.emit()
        threading.Thread(target=run, name="update-check-manual", daemon=True).start()

    def _on_update_clicked(self) -> None:
        """Download an available update, apply a ready one, or check only from the idle phase."""
        if self._update.phase == "available" and self._update.info is not None:
            self._start_download(self._update.info)
            return
        if self._update.can_apply:
            self._apply_update()
            return
        if self._update.phase == "idle":
            self._check_now()

    def _apply_update(self) -> None:
        if not getattr(sys, "frozen", False):
            self.notify("Chỉ bản đóng gói (exe) mới cập nhật được.")
            return

        def apply() -> None:
            try:
                plan = prepare_apply(self._update_zip, Path(sys.executable).resolve().parent, self._data_dir())
            except UpdateError as e:
                self.notify(f"Cập nhật: {e}")
                return
            start_apply(plan)
            self._quit_now()

        self._ask_before_quitting(apply)  # the update waits for the app to end: nothing starts before the answer

    def restart_worker(self) -> None:
        self._worker_game = None  # a new pipeline starts with the default glossary
        if self._thread is not None:
            shutdown = getattr(self.worker, "shutdown", None)
            if shutdown is not None:
                shutdown()
            self._thread.quit()
            # keep the old worker alive until its thread ends; its signals are ignored (see _current)
            self._retired.append((self._thread, self.worker))
            self._one_shots.clear()  # their results are never shown
            self._capture_message = ""
        self.ready, self.error, self._load_error = False, None, None
        # the retired worker's prepares never report back; the new one has loaded nothing yet
        self._loading, self._prepare_jobs, self._prepared = None, {}, set()
        self.status_action.setText(LOADING)
        self.retry_action.setVisible(False)
        self.refresh_window()
        cfg = copy.deepcopy(self.config)
        glossaries = game_glossaries()

        def pipeline_factory(progress):
            return factory.build_pipeline(cfg, None, glossaries, progress, lazy=self.selected_capture is not None)

        self._thread, self.worker = self._worker_factory(pipeline_factory, connect=self._connect)
        self._restart_live()  # jobs of the retired worker never come back: restart on the new one (prepares Live)
        if self.selected_capture is not None and self.selected_capture.source is not None:
            self._send_prepare("live" if self._selected_live else "one_shot")  # e.g. "Thử lại": load it again

    def _send_prepare(self, mode: str) -> None:
        """Have the worker load the game's translator and the mode's OCR now (Live / Dịch pressed, a source chosen)."""
        if self.worker is None:
            return
        profile = self._profile()
        self._send_set_game(profile)  # first: the worker picks the translator from this context
        # any game / provider / model change sends set_game again (new id): then the mode loads again
        key = (mode, self._set_game_job, self._resolve(profile)[0])
        if key in self._prepared or key in self._prepare_jobs.values():
            return  # already loaded (or loading) for this context: no flashing stages, no extra OCR call
        job_id = next(self._ids)
        self._prepare_jobs[job_id] = key
        self.worker.submit(Job(job_id, "prepare", None, (0, 0), payload={"mode": mode}))

    def _ready_status(self) -> str:
        """What the status line says when nothing is loading."""
        if self._load_error is not None:
            return f"Lỗi: {self._load_error[:80]}"
        return loading.READY

    def _connect(self, worker) -> None:
        self._forget_in_use()  # a new worker: nothing has run on it yet
        self._translator_used = ""
        # Connected before the worker thread starts, to bound methods of this UI-thread object.
        worker.ready.connect(self._on_ready)
        worker.failed.connect(self._on_failed)
        worker.progress.connect(self._on_progress)
        worker.stage.connect(self._on_stage)
        worker.prepared.connect(self._on_prepared)
        worker.segment.connect(self._on_segment)
        worker.job_done.connect(self._on_job_done)
        worker.job_failed.connect(self._on_job_failed)
        worker.ocr_done.connect(self._on_live_ocr_done)
        worker.partial.connect(self._on_live_partial)
        worker.notice.connect(self._on_notice)
        if hasattr(worker, "provider_used"):
            worker.helpers = self._helpers
        if hasattr(worker, "used"):
            worker.so_far.connect(self._on_so_far)
            worker.used.connect(self._on_used)
            worker.fallback.connect(self._on_fallback)
            worker.translator_works.connect(self._on_translator_works)
        if hasattr(worker, "local_factory"):
            from app.factory import local_translator

            worker.local_factory = lambda model_id: local_translator(self.config, model_id, worker.progress.emit)

    def _model_ids(self) -> list[str]:
        """The models to choose from: the usual ones, every model on disk, and the default one."""
        from app.models import installed

        return list(dict.fromkeys([*MODELS, *installed(self._data_dir()), self.config.translator.model]))

    def _fill_model_menu(self, rows, current: tuple[str, str]) -> None:
        """The tray's "Model" menu: the same rows and the same choice as TranslatorPicker."""
        from app.translate.catalog import IN_USE

        entries = [(row.group, (row.provider, row.model),
                    # its state unless it is ready; no percentage, the menu may be open while a download runs
                    row.label if row.ready else f"{row.label} — "
                    + ("Đang tải" if row.state == "downloading" else row.status.removesuffix(f" · {IN_USE}")))
                   for row in rows]
        if entries != self._model_menu_rows or not self.models_menu.actions():
            self._model_menu_rows = entries
            menu = self.models_menu
            menu.clear()
            group = QActionGroup(menu)
            self.model_actions = {}
            for of_kind, title in (("offline", "Ngoại tuyến"), ("online", "Trực tuyến")):
                heading = menu.addAction(title)
                heading.setEnabled(False)
                for row_kind, key, text in entries:
                    if row_kind != of_kind:
                        continue
                    action = menu.addAction(text)
                    action.setCheckable(True)
                    action.triggered.connect(lambda checked=False, key=key: self.select_translator(*key))
                    group.addAction(action)
                    self.model_actions[key] = action
                menu.addSeparator()
            menu.addAction("Quản lý model…", self.open_models)
        for key, action in self.model_actions.items():
            action.setChecked(key == current)

    def _build_models(self) -> None:
        from app.secrets import KeyStore

        def save_repo(repo: str) -> bool:  # not a secret: settings.json (the token stays in the key store)
            return self._save_settings(lambda s: s.update(private_models_repo=repo))

        def inputs() -> dict:
            p = self._window_profile()
            return {**self._catalog_inputs(p), "game": p.name or p.id}

        def changed(said: str) -> None:
            """Models came or went: the games that use them fall back, or go on with them."""
            if self._closing:
                return
            self._worker_game = None
            self._send_set_game(self._window_profile())
            self.refresh_window()
            if said and not self._models_page.isVisible():
                self.notify(said)

        repo = load_settings(self._data_dir()).get("private_models_repo")
        self._models_page = ModelsPage(self._data_dir(), self.config.models.manifest_url, self.config.translator.model,
                                       self.select_translator, token_store=KeyStore(self._data_dir()),
                                       private_repo=repo if isinstance(repo, str) else "", save_repo=save_repo,
                                       catalog_inputs=inputs, on_download=self._download_provider,
                                       on_configure=self._set_up_translator, games_using=self._games_using,
                                       on_change=changed)
        self.window.set_page("models", self._models_page)

    def open_models(self, select: tuple[str, str] | None = None) -> None:
        """The model page; `select`: the translator whose row to show."""
        self.window.show_page("models", (lambda: self._models_page.select(*select)) if select else None)
        self.window.bring_up()

    def _current(self) -> bool:
        """Only the active worker may change app state; a retired one (model switch) is ignored."""
        return not self._closing and self.sender() is self.worker

    def quit(self) -> None:
        """The user wants to quit. The end of the Windows session does not come through here and is not held up."""
        if not self._closing:
            self._ask_before_quitting(self._quit_now)

    def _ask_before_quitting(self, go: Callable[[], None]) -> None:
        """First about what was typed on each page, one after the other."""
        def ask(pages: list) -> None:
            if not pages:
                go()
                return
            (key, page), *others = pages
            if page.unsaved():
                self.window.show_page(key)
                self.window.bring_up()
            page.leave_for(lambda: ask(others))

        ask([("terms", self._terms_page), ("settings", self._settings_page), ("models", self._models_page),
             ("subtitles", self._subtitles_page), ("history", self._history_page)])

    def _quit_now(self) -> None:
        if self._closing:
            return
        self._closing = True
        deadline = time.monotonic() + QUIT_WAIT_MS / 1000
        self.stop_live()
        self._close_overlays()
        if self.selected_capture is not None:
            self.selected_capture.shutdown()
        cancel = getattr(self.selector, "cancel", None)
        if cancel is not None:
            cancel()
        closer = getattr(self.hotkeys, "close", None)
        if callable(closer):
            closer()
        self.tray.hide()
        self.window.hide()
        if self._floating_button is not None:
            self._floating_button.close()
        threads = [(t, worker) for t, worker in [(self._thread, self.worker), *self._retired] if t is not None]
        for thread, worker in threads:
            shutdown = getattr(worker, "shutdown", None)
            if shutdown is not None:
                shutdown()
            thread.quit()
        self._helpers.close(deadline)
        # Destroying a running QThread aborts the process: wait, and if a thread is stuck in a
        # download or model load, end the process directly instead of crashing on exit.
        stuck = [thread for thread, _ in threads if not thread.wait(remaining_ms(deadline))]
        self.history.close()  # before the hard exit below: it writes what is still queued
        if stuck:
            self._exit(0)
            return
        QApplication.quit()

    # ---- worker signals -----------------------------------------------------------------------
    @Slot()
    def _on_ready(self) -> None:
        if not self._current():
            return
        self.ready = True
        self._loading = None  # an eager pipeline downloads before ready: the download is over
        self.status_action.setText(loading.READY)
        self.refresh_window()

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        if not self._current():
            return
        self.error = self._load_error = message
        self._loading = None
        self.status_action.setText(self._ready_status())
        self.retry_action.setVisible(True)
        self.notify(message)
        self.refresh_window()

    @Slot(int, int)
    def _on_progress(self, done: int, total: int) -> None:
        if not self._current():
            return
        if total > 0 and done >= total:  # the download is over
            if self._prepare_jobs or not self.ready:  # the model now loads into memory: busy, no known progress
                self._loading = (0, 0)
                self.status_action.setText(loading.MODEL)
                self.refresh_window()
            else:  # a download inside a translation (e.g. an online provider's local fallback): nothing else follows
                self._end_download()
            return
        self._loading = (done, total)
        self.status_action.setText(loading.download_text(done, total))
        self.refresh_window()

    def _end_download(self) -> None:
        """A download outside any prepare is over: drop the bar so capture messages show again."""
        if self._loading is None or self._prepare_jobs or not self.ready:
            return
        self._loading = None
        self.status_action.setText(self._ready_status())
        self.refresh_window()

    @Slot(str)
    def _on_stage(self, text: str) -> None:
        """A prepare step: loading the model, starting OCR (busy, no known progress), then ready."""
        if not self._current():
            return
        if text == loading.READY:
            self._end_loading()
            return
        self._loading = (0, 0)
        self.status_action.setText(text)
        self.refresh_window()

    @Slot(str)
    def _on_prepared(self, mode: str) -> None:
        if self._current():
            self._end_loading()

    def _end_loading(self) -> None:
        """A prepare succeeded: hide the bar, drop an earlier prepare error, show the usual ready line."""
        self._loading = None
        self._load_error = self.error
        self.retry_action.setVisible(self.error is not None)
        self.status_action.setText(self._ready_status())
        self.refresh_window()

    def _on_prepare_failed(self, why: str) -> None:
        """Shown with "Thử lại", but one-shot still runs: only a pipeline-build error (self.error) blocks it."""
        self._loading = None
        self._capture_message = ""
        self._load_error = why
        self.status_action.setText(self._ready_status())
        self.retry_action.setVisible(True)
        if why != self.error:  # a broken pipeline fails every queued prepare too: _on_failed told the user already
            self.notify(why)
        self.refresh_window()

    @Slot(int, object)
    def _on_segment(self, job_id: int, segment) -> None:
        if not self._current():
            return
        if self._selected_accepts(job_id):
            return
        if job_id == self._fullscreen_job and self.fullscreen_overlay is not None:
            segment, = self._corrected(self._one_shots.get(job_id), [segment])
            self.fullscreen_overlay.add_segment(segment, self._fullscreen_origin)
            self._last_segments.append(segment)

    @Slot(int, object)
    def _on_so_far(self, job_id: int, segments) -> None:
        """A slow translator: show what is ready, the rest follows."""
        if not self._current():
            return
        segments = self._corrected(self._one_shots.get(job_id), segments)
        if self._selected_accepts(job_id):
            self._selected_so_far = segments
            self._show_selected(segments)
        elif job_id == self._region_job and isinstance(self.region_overlay, ResultOverlay):
            self.region_overlay.show_segments(segments, self.config.overlay.show_source)
            self._present_region()

    @Slot(str)
    def _on_notice(self, message: str) -> None:
        if self._current():
            self.notify(message)

    @Slot(str, str, str)
    def _on_used(self, mode: str, ocr: str, translator: str) -> None:
        if not self._current() or mode not in MODES:
            return
        before = self._ocr_used[mode], self._translator_used
        self._ocr_used[mode] = ocr
        if translator:  # "": that job only read the screen
            self._translator_used = translator  # what the history names for the result that follows
        if before != (self._ocr_used[mode], self._translator_used):  # Live reports all the time
            self.refresh_window()

    @Slot(str)
    def _on_translator_works(self, name: str) -> None:
        """The chosen translator really answered: what was said about its failure is over."""
        fallback = self._translator_fallback
        if self._current() and self._stale_until is None and fallback is not None and fallback[0] == name:
            self._translator_fallback = None
            self.refresh_window()

    @Slot(str, str, str, str)
    def _on_fallback(self, mode: str, wanted: str, used: str, reason: str) -> None:
        if not self._current() or mode not in MODES:
            return
        if used == "Windows OCR":
            self._ocr_fallback[mode] = (wanted, used, reason)
        elif self._stale_until is None:
            self._translator_fallback = (wanted, used, reason)
        self.refresh_window()

    @Slot(int, object)
    def _on_live_ocr_done(self, job_id: int, per_region) -> None:
        if self._current() and self.live is not None:
            self.live.on_ocr_done(job_id, per_region)

    @Slot(int, object)
    def _on_live_partial(self, job_id: int, per_region) -> None:
        if self._current() and self.live is not None:
            self.live.on_partial(job_id, per_region)

    @Slot(int, object)
    def _on_job_done(self, job_id: int, segments) -> None:
        if not self._current():
            return
        if job_id in self._prepare_jobs:  # loaded: its empty result is not a "no text found"
            self._prepared.add(self._prepare_jobs.pop(job_id))
            return
        if job_id == self._stale_until:
            self._stale_until = None  # what the worker reports from here on is about the current choice
        self._end_download()  # a download this job started (e.g. a local fallback) is over with it
        job = self._one_shots.pop(job_id, None)
        segments = self._corrected(job, segments)
        if self._selected_accepts(job_id):
            self._finish_selected(segments)
            self._record_one_shot(job, segments)
            return
        if self.live is not None and self.live.owns(job_id):
            self.live.on_job_done(job_id, segments)
            return
        if job_id == self._region_job:
            self._region_job = None
            self._last_segments, self._last_game = list(segments), job[0] if job else None
            if any(segment.translation for segment in self._last_segments):
                self.region_overlay.close()
                left, top, width, height = self._region_rect
                screen = screen_for_physical(left + width // 2, top + height // 2)
                result = self._new_translation_overlay(screen)
                result.set_segments(self._last_segments, (left, top))
                result.finish()
                result.present()
                self.region_overlay = result
            else:
                self.region_overlay.show_segments(self._last_segments, self.config.overlay.show_source)
                self._present_region()
            self._record_one_shot(job, segments)
        elif job_id == self._fullscreen_job and self.fullscreen_overlay is not None:
            self._fullscreen_job = None
            self.fullscreen_overlay.finish()
            self._record_one_shot(job, segments)

    @Slot(int, str)
    def _on_job_failed(self, job_id: int, why: str) -> None:
        if not self._current():
            return
        if job_id in self._prepare_jobs:  # the model / OCR did not load: show it on the status line, offer "Thử lại"
            del self._prepare_jobs[job_id]
            self._on_prepare_failed(why)
            return
        self._end_download()
        job = self._one_shots.pop(job_id, None)
        if self._selected_accepts(job_id):
            if self._selected_so_far and why != SUPERSEDED:  # what is ready stays on screen
                ready = self._selected_so_far
                self._finish_selected(ready)
                self._record_one_shot(job, ready)
            else:
                self._close_overlays()
            if why == SUPERSEDED:
                self._capture_status("")
            else:
                self._capture_problem(f"Lỗi dịch: {why}")
            return
        if job_id == self._set_game_job:  # e.g. a broken user glossary: the game was not applied, try again later
            self._worker_game = self._set_game_job = self._stale_until = None
            return
        if self.live is not None and self.live.owns(job_id):
            self.live.on_job_failed(job_id, why)
            return
        if why == SUPERSEDED:  # a newer job replaced it: drop its pending indicator
            if job_id == self._region_job:
                self._region_job = None
                if self.region_overlay is not None:
                    self.region_overlay.close()
            elif job_id == self._fullscreen_job and self.fullscreen_overlay is not None:
                self._fullscreen_job = None
                self.fullscreen_overlay.close()
            return
        if job_id == self._region_job:
            self._region_job = None
            self.region_overlay.show_error(why)
            self._present_region()
        elif job_id == self._fullscreen_job and self.fullscreen_overlay is not None:
            self._fullscreen_job = None
            self.fullscreen_overlay.finish()
            self._record_one_shot(job, self._last_segments)  # what was translated before stays on screen
            self.notify(why)

    # ---- hotkeys --------------------------------------------------------------------------------
    @Slot(str)
    def _on_hotkey(self, name: str) -> None:
        if name == "translate_region":
            self._run_from_window(self.translate_region)
        elif name == "translate_fullscreen":
            self._run_from_window(self.translate_fullscreen)
        elif name == "toggle_live":
            self._run_from_window(self.toggle_live)
        elif name == "edit_last":
            self._remember_game()  # the game is in the foreground when its hotkey is pressed
            self.edit_last()

    def _close_overlays(self) -> None:
        """Results from the previous press must not grab input or end up in the next capture."""
        self._region_job = self._fullscreen_job = None
        self._one_shots.clear()
        if self._capture_message == TRANSLATING:
            self._capture_message = ""
        self._selected_one_shot = self._selected_ticket = None
        self._selected_so_far = []
        self._selected_style_image = None
        for overlay in self._selected_overlays.values():
            overlay.close()
        self._selected_overlays.clear()
        if self.region_overlay is not None:
            self.region_overlay.close()
        if self.fullscreen_overlay is not None:
            self.fullscreen_overlay.close()

    def _choose_source(self) -> None:
        if self.selected_capture is not None:
            self.selected_capture.choose_source(self.window)

    # ---- the sources offered on the home page ----------------------------------------------------------
    def _list_sources(self) -> None:
        """Only while there is none; the page is in sight."""
        capture, home = self.selected_capture, self.window.home
        if capture is None or capture.source is not None:
            return
        known = {p.id for p in self.profiles.all()}
        capture.list_tiles(home.kind_choice.value(), known, lambda tiles: home.show_tiles(tiles, known))

    def _drop_seen_message(self) -> None:
        """The page comes back with a new list: what was said about a source of the old one is over."""
        capture = self.selected_capture
        if capture is None or capture.source is not None or self._capture_message in ("", OPENING):
            return
        if self._capture_seen:
            self._capture_status("")
        self._capture_seen = True

    def _refresh_sources(self) -> None:
        if self._capture_message:  # e.g. that a source was closed: the new list no longer has it
            self._capture_status("")
        self._list_sources()

    def _use_source(self, source: CaptureSource) -> None:
        self._capture_status(OPENING)  # until it is chosen, or could not be opened
        self.selected_capture.use(source)

    def _needs_region(self) -> bool:
        capture = self.selected_capture
        return (capture is not None and capture.source is not None and capture.scope == "region"
                and not capture.regions)

    def _capture_problem(self, message: str) -> None:
        self._capture_status(message, failed=True)

    def _capture_status(self, message: str, failed: bool = False) -> None:
        self._capture_message, self._capture_failed = message, failed
        self._capture_seen = self.window.home.isVisible()
        if message and not self.window.isVisible():
            self.notify(message)
        self.refresh_window()

    def _selected_source_changed(self) -> None:
        self._close_overlays()
        self._capture_message = ""
        self._forget_preview()
        if self.selected_capture.source is not None:
            self.window.home.show_tiles(None)  # pictures of windows that have nothing to do with this one
        if self._selected_live:
            self._start_selected_live()
        self._refresh_preview()
        # Load now, before the first Live / Dịch press. Decided once the commit is over: a Live press with no
        # source yet turns Live on in the commit's done callback, right after this signal, and loads only Live. When
        # it still has to ask for a region, one-shot loads meanwhile: both modes share the translator.
        QTimer.singleShot(0, self._prepare_selected_source)
        self.refresh_window()

    def _prepare_selected_source(self) -> None:
        if self.selected_capture is not None and self.selected_capture.source is not None:
            self._send_prepare("live" if self._selected_live else "one_shot")

    def _selected_geometry_changed(self) -> None:
        source = self.selected_capture
        if source.status not in READABLE:
            self._refresh_preview()  # the last there is, before Live clears its blocks; the window may be hidden
        self._close_overlays()
        self._live_previewed = None  # another size drops the translations from the preview
        if self._selected_live and (self.live is None or not self.live.running
                                    or self._live_key != self._selected_live_key()):
            self._start_selected_live()
        self._capture_status(*self._source_message())

    def _source_message(self) -> tuple[str, bool]:
        """(why the chosen source cannot be read now, whether that is a problem); waiting for a picture is not one."""
        source = self.selected_capture
        if source is None or source.source is None:
            return "", False
        return {
            "expired": "Nguồn đã đóng hoặc mất kết nối. Hãy chọn lại nguồn.",
            "paused": "Không thể đọc nguồn lúc này. Live sẽ tiếp tục khi nguồn khả dụng.",
            "waiting": "Đang đợi ảnh mới từ nguồn…",
            "blocked": "Live tạm dừng vì Windows chưa loại được lớp phủ khỏi ảnh chụp. Hãy thử lại hoặc chọn cửa sổ.",
        }.get(source.status, ""), source.status != "waiting"

    def _source_reason(self) -> str:
        """The same for the picture, which stands under the status line: short, without what to do."""
        source = self.selected_capture
        if source is None or source.source is None:
            return ""
        return {"expired": "Nguồn đã đóng.", "paused": "Chưa đọc được nguồn.",
                "blocked": "Đang tạm dừng chụp."}.get(source.status, "")

    @staticmethod
    def _clean_selected_capture(source) -> bool:
        if source.kind != "monitor":
            return True
        modern = sys.getwindowsversion().build >= 19041
        for window in QApplication.topLevelWidgets():
            control = ((isinstance(window, MainWindow) or window.property(EXCLUDED) is not None)
                       and QGuiApplication.platformName() == "windows")
            if (control or isinstance(window, (AreaOverlay, FullscreenOverlay, ResultOverlay))) and window.isVisible():
                if not modern or not (getattr(window, "capture_excluded", False) or window.property(EXCLUDED)):
                    return False
        return True

    def _translate_selected(self, scope=None) -> None:
        source = self.selected_capture
        if source is not None:
            source.require(scope or source.scope, self.window, self._read_selected_once)

    def _read_selected_once(self) -> None:
        capture = self.selected_capture
        if capture.source is not None and not capture.can_read(capture.source):
            capture.require_fresh_frame()
        self._close_overlays()
        self._send_prepare("one_shot")  # a control job: loads before this frame's translation runs
        self._capture_status("Đang chụp nguồn…")
        self.selected_capture.read_once(self._submit_selected_frame)

    def _submit_selected_frame(self, frame, error) -> None:
        capture = self.selected_capture
        if frame is None:
            self._capture_problem(str(error) if error else "Không thể chụp nguồn. Hãy mở lại nguồn và thử lại.")
            return
        if self.error is not None:
            self._capture_problem(f"Lỗi dịch: {self.error}")
            return
        left, top, width, height = frame.bounds
        image, origin, mode = frame.image, (left, top), "fullscreen"
        if capture.scope == "region":
            if not capture.regions:
                return
            x, y, w, h = capture.regions[0].pixels(width, height)
            image, origin, mode = image.crop((x, y, x + w, y + h)), (left + x, top + y), "region"
        job = Job(next(self._ids), mode, image, origin, desktop=mode == "fullscreen")
        profile = self._profile()
        session = ScreenSession(job.id, frame.source_id, capture.scope, "one_shot", profile.id, profile.ocr_for("one_shot"),
                                *self._named(*self._resolve(profile)[:2]), capture.revision,
                                frame.geometry_revision, "translating")
        self._selected_one_shot, self._selected_ticket = session, session.issue(job.id)
        self._selected_style_image = image if profile.style == "match" else None
        self._fullscreen_origin = origin
        self._last_segments, self._last_game = [], profile.id
        self._one_shots[job.id] = profile.id, {}
        self._send_set_game(profile)
        self._capture_status(TRANSLATING)
        self.worker.submit(job)

    def _selected_accepts(self, job_id: int) -> bool:
        session, ticket = self._selected_one_shot, self._selected_ticket
        if session is None or ticket is None or not session.accepts(ticket, job_id):
            return False
        capture = self.selected_capture
        frame = capture.frame
        return (frame is not None and frame.source_id == ticket.source_id and capture.revision == ticket.revision
                and frame.geometry_revision == ticket.geometry_revision)

    def _finish_selected(self, segments) -> None:
        self._selected_ticket = None
        self._selected_so_far = []
        self._preview_one_shot(segments, self.selected_capture.frame)
        if not segments:
            self._close_overlays()
            self._capture_status("Không tìm thấy chữ trong phần nguồn đã chọn.")
            return
        self._last_segments = list(segments)
        self._show_selected(segments)
        self._selected_style_image = None
        for overlay in self._selected_overlays.values():
            overlay.finish()
        self._capture_status("" if self._selected_overlays else "Không có bản dịch ở phần nguồn đang hiển thị.")

    def _show_selected(self, segments) -> None:
        """Draw them over the source. An overlay that the user closed while the rest was translated stays closed."""
        from app.ocr.deskew import bounds

        frame = self.selected_capture.frame
        left, top = self._fullscreen_origin
        layouts = {}
        for segment in segments:
            if not segment.translation and segment.kind != "name":
                continue
            projected = bounds(segment.box, segment.angle)
            if source_is_covered(projected, self._fullscreen_origin, frame.covered):
                continue
            x0, y0, x1, y1 = projected
            screen = screen_for_physical(left + (x0 + x1) / 2, top + (y0 + y1) / 2, fallback=False)
            if screen is not None:
                layouts.setdefault(screen, []).append(segment)
        for screen, blocks in layouts.items():
            overlay = self._selected_overlays.get(screen)
            if overlay is not None:
                overlay.set_segments(blocks, self._fullscreen_origin)
                continue
            overlay = self._new_translation_overlay(screen, frame.bounds, frame.covered,
                                                    style_image=self._selected_style_image)
            self._selected_overlays[screen] = overlay
            overlay.set_segments(blocks, self._fullscreen_origin)
            overlay.present()

    def _enable_selected_live(self) -> None:
        self._selected_live = True
        self._capture_message = ""  # what an earlier press said is over
        self._send_prepare("live")  # Live's jobs wait in the worker and run once this has loaded
        if self.selected_capture.status == "blocked":
            self.selected_capture.read_once(lambda frame, error: self._start_selected_live() if frame else None)
            return
        self._start_selected_live()

    def _selected_live_key(self) -> tuple[str, int, int] | None:
        """What a running selected Live is bound to; status flips alone never change it."""
        source = self.selected_capture
        frame = source.frame
        return (frame.source_id, frame.geometry_revision, source.revision) if frame is not None else None

    def _start_selected_live(self) -> None:
        source = self.selected_capture
        if self.live is not None:
            self.live.stop()
        self._live_key = self._selected_live_key()
        if source.frame is None or (source.scope == "region" and not source.regions):
            self.live_action.setChecked(self._selected_live)
            self.refresh_window()
            return
        profile = self._profile()
        lc = self.config.live
        params = LiveParams(profile.interval_ms, lc.active_interval_ms, profile.settle_ms, lc.max_wait_ms,
                            profile.change_threshold, lc.partial_interval_ms)

        def crop(left, top, width, height):
            current = source.frame
            x, y = max(0, left - current.bounds[0]), max(0, top - current.bounds[1])
            return current.image.crop((x, y, min(current.image.width, x + width), min(current.image.height, y + height)))

        self.live = LiveController(
            params, capture=crop, submit=lambda job: self.worker.submit(job),
            next_id=lambda: next(self._ids), notify=self.notify, overlay_factory=self._live_overlay,
            scope="screen" if source.scope == "whole" else "region", area_min_interval_ms=lc.area_min_interval_ms,
            area_max_blocks=lc.area_max_blocks, use_timer=self._live_timer_enabled, on_screen=self._on_screen,
            style=profile.style, desktop=source.scope == "whole", on_sentence=self._live_recorder(profile),
        )
        rel = [(r.left, r.top, r.right - r.left, r.bottom - r.top) for r in source.regions]
        ignore = [(r.left, r.top, r.right - r.left, r.bottom - r.top) for r in source.ignore]
        self.live.start_relative(rel if source.scope == "region" else [(0.0, 0.0, 1.0, 1.0)],
                                 lambda: source.frame.bounds if source.frame and source.status in READABLE else None,
                                 ignore)
        self._live_game = profile.id
        self.live.subtitles = self._subtitle_index(profile.id)
        self._send_set_game(profile)
        self.live_action.setChecked(True)
        self.refresh_window()

    def translate_region(self) -> None:
        if self.selected_capture is not None:
            self._translate_selected("region")
            return
        self._close_overlays()
        self._selecting_live = False
        self.selector.begin()

    @Slot(tuple)
    def _on_region_selected(self, rect) -> None:
        if self._closing:
            return
        if self._selecting_live:
            self._selecting_live = False
            self._on_live_region_selected(tuple(rect))
            return
        QTimer.singleShot(self._capture_delay_ms, lambda r=tuple(rect): self._run_region(r))

    def _run_region(self, rect: tuple[int, int, int, int]) -> None:
        image = self._capture(*rect)
        profile = self._profile()
        self._send_set_game(profile)  # the game's glossary and the user's corrections
        job = Job(next(self._ids), "region", image, (rect[0], rect[1]))
        self._one_shots[job.id] = profile.id, {}
        self._region_job, self._region_rect = job.id, rect
        if not isinstance(self.region_overlay, ResultOverlay):
            self.region_overlay = ResultOverlay(self.config.overlay)
            self.region_overlay.edit_requested.connect(self.edit_last)
        if self.error is not None:
            self.region_overlay.show_error(self.error)
            self._present_region()
        elif not self.ready:
            self.region_overlay.show_loading(LOADING)
            self._present_region()
        else:
            QTimer.singleShot(TRANSLATING_DELAY_MS, lambda jid=job.id: self._show_translating(jid))
        self.worker.submit(job)

    def _show_translating(self, job_id: int) -> None:
        if self._region_job == job_id:
            self.region_overlay.show_loading(TRANSLATING)
            self._present_region()

    def _present_region(self) -> None:
        x, y, w, h = self._region_rect
        screen = screen_for_physical(x + w // 2, y + h // 2)
        region = physical_to_logical(self._region_rect, screen.geometry(), screen.devicePixelRatio())
        self.region_overlay.present(region, screen.geometry())

    def _new_translation_overlay(self, screen, capture_bounds=None, covered=(), *, style_image=None) -> FullscreenOverlay:
        result = FullscreenOverlay(self.config.overlay, QRect(screen.geometry()), screen.devicePixelRatio(),
                                   capture_bounds, covered, style_image=style_image)
        result.edit_requested.connect(self._edit_segment)
        return result

    def translate_fullscreen(self) -> None:
        if self.selected_capture is not None:
            self._translate_selected("whole")
            return
        self._close_overlays()
        mon = self._monitor_at(*self._cursor())
        image = self._capture(*mon)
        screen = screen_for_physical(mon[0] + mon[2] // 2, mon[1] + mon[3] // 2)
        profile = self._profile()
        style_image = image if profile.style == "match" else None
        self.fullscreen_overlay = self._new_translation_overlay(screen, style_image=style_image)
        self.fullscreen_overlay.present()
        self._last_segments, self._last_game = [], profile.id
        self._send_set_game(profile)
        job = Job(next(self._ids), "fullscreen", image, (mon[0], mon[1]))
        self._one_shots[job.id] = profile.id, {}
        self._fullscreen_job, self._fullscreen_origin = job.id, job.origin
        if self.error is not None:
            self.fullscreen_overlay.finish()
            self.notify(self.error)
            return
        self.worker.submit(job)


    # ---- games & profiles ----------------------------------------------------------------------------
    def _remember_game(self):
        gw = self._foreground()
        if gw is not None:
            self._game = gw
            self.game_action.setText(f"Game: {gw.title or gw.exe}")
            p = self._profile()
            for sc, action in self.live_scope_actions.items():
                action.setChecked(sc == p.scope)
            self.refresh_window()
        return self._game

    def _profile(self, gw=None) -> Profile:
        if self.selected_capture is not None:
            source = self.selected_capture.source
            if source is not None and source.app_id:
                return self.profiles.get_or_default(source.app_id, source.app_id)
            return self.profiles.get_or_default(DEFAULT_ID, "Mặc định")
        gw = gw or self._game
        if gw is None:
            return self.profiles.get_or_default(DEFAULT_ID, "Mặc định")
        return self.profiles.get_or_default(gw.exe, gw.title)

    def _live_profile(self) -> Profile:
        return self.profiles.get_or_default(self._live_game or DEFAULT_ID)

    def _window_profile(self) -> Profile:
        """The profile the main window shows and edits: active Live first, then the foreground/default game."""
        return self._live_profile() if self.live is not None and self.live.running else self._profile()

    def _restart_live(self) -> None:
        """Restart for settings/model changes without moving Live to whichever game is now in front."""
        if self.selected_capture is not None and self._selected_live:
            if self.selected_capture.source is not None:  # e.g. another Live provider: load it with its stages
                self._send_prepare("live")
            self._start_selected_live()
        elif self.live is not None and self.live.running:
            self.start_live(game_id=self._live_game)

    def _frame_of(self, gw) -> tuple[int, int, int, int]:
        """Regions are relative to the game window's client area (or the monitor under the mouse)."""
        return gw.client if gw is not None else self._monitor_at(*self._cursor())

    def _check_foreground(self) -> None:
        """Every second: follow the game in front; with Live on, switch to another game that has a profile."""
        if self.selected_capture is not None:
            return
        before = self._game.exe if self._game else None
        gw = self._remember_game()
        if gw is None or gw.exe == before:
            return
        p = self.profiles.get(gw.exe)
        if self.live is not None and self.live.running and gw.exe != self._live_game and p is not None \
                and (p.scope == "screen" or p.regions):  # never pop the region selector up mid-game
            self.start_live()

    # ---- live -------------------------------------------------------------------------------------
    def toggle_live(self) -> None:
        if self.selected_capture is not None:
            if self._selected_live:
                self.stop_live()
            else:
                self.selected_capture.require(self.selected_capture.scope, self.window, self._enable_selected_live)
            return
        if self.live is not None and self.live.running:
            self.stop_live()
            return
        p = self._profile()
        if p.scope == "region" and not p.regions:
            self.select_live_region()
        else:
            self.start_live()

    def _begin_select(self, purpose: str) -> None:
        if self.selected_capture is not None:
            self.selected_capture.choose_region(self.window, purpose)
            return
        was_live = self.live is not None and self.live.running
        self.stop_live()
        self._close_overlays()
        self._select_ctx = (self._game, purpose, was_live)
        self._selecting_live = True
        self.selector.begin()

    def select_live_region(self) -> None:
        self._begin_select("replace")

    def add_live_region(self) -> None:
        self._begin_select("add")

    def add_ignore_region(self) -> None:
        self._begin_select("ignore")

    def _on_live_region_selected(self, rect: tuple[int, int, int, int]) -> None:
        gw, purpose, was_live = self._select_ctx or (self._game, "replace", False)
        self._select_ctx = None
        gw = self._region_owner(rect, gw)
        p = self._profile(gw)
        frame = gw.client if gw is not None else self._monitor_at(rect[0] + rect[2] // 2, rect[1] + rect[3] // 2)
        rel = _rel(list(to_rel(rect, frame)))
        if rel is None:
            return
        if purpose == "replace":
            p.regions, p.scope = [rel], "region"
        elif purpose == "add":
            p.regions.append(rel)
        else:
            p.ignore.append(rel)
        if not self._save_profile(p):
            return
        if purpose == "replace" or was_live:
            self.start_live()

    def _region_owner(self, rect: tuple[int, int, int, int], gw):
        """The game a selected Live region belongs to: the window under its centre. The window that happened to be
        in front before (the taskbar, a browser, another game) gave regions relative to the wrong window, so Live
        read and drew outside the chosen area. Off every window: relative to the monitor (default profile)."""
        cx, cy = rect[0] + rect[2] // 2, rect[1] + rect[3] // 2
        hit = self._window_at(cx, cy)
        if hit is not None:
            gw = hit
        elif gw is not None:
            x, y, w, h = gw.client
            if not (w > 0 and h > 0 and x <= cx < x + w and y <= cy < y + h):
                gw = None
        if gw is not self._game:
            self._game = gw  # start_live() below uses the same window / profile
            if gw is not None:
                self.game_action.setText(f"Game: {gw.title or gw.exe}")
        return gw

    def clear_live_regions(self) -> None:
        if self.selected_capture is not None:
            self.selected_capture.clear_regions()
            return
        p = self._profile()
        p.regions, p.ignore = [], []
        if not self._save_profile(p):
            return
        if self.live is not None and self.live.running and p.scope == "region":
            self.stop_live()

    def set_live_scope(self, scope: str) -> None:
        if self.selected_capture is not None:
            self.set_window_scope(scope)
            return
        p = self._profile()
        p.scope = scope
        if not self._save_profile(p):
            return
        if self.live is not None and self.live.running:
            self.start_live()  # restart with the new scope
        self.refresh_window()

    def set_window_scope(self, scope: str) -> None:
        """Live scope from the main window: the profile it shows (Live's game while Live runs)."""
        if scope not in [sc for sc, _ in LIVE_SCOPES]:
            raise ValueError(f"Unknown Live scope: {scope}")
        if self.selected_capture is not None:
            self.selected_capture.set_scope("whole" if scope == "screen" else "region", self.window)
            self.refresh_window()
            return
        p = self._window_profile()
        p.scope = scope
        if not self._save_profile(p):
            return
        for sc, action in self.live_scope_actions.items():
            action.setChecked(sc == p.scope)
        if p.scope == "region" and not p.regions:
            self.refresh_window()
            self._run_from_window(self.select_live_region)  # nothing to watch yet: pick the region now
            return
        self._restart_live()
        self.refresh_window()

    def start_live(self, game_id: str | None = None) -> None:
        if self.selected_capture is not None:
            self.selected_capture.require(self.selected_capture.scope, self.window, self._enable_selected_live)
            return
        gw = self._game
        p = self._profile(gw) if game_id is None else self.profiles.get_or_default(game_id)
        if p.scope == "region" and not p.regions:
            self.select_live_region()
            return
        self.stop_live()
        exe = (gw.exe if gw is not None else None) if game_id is None else game_id
        if exe == DEFAULT_ID:
            exe = None
        if exe is not None:
            self._live_monitor = None
        elif game_id is None or self._live_monitor is None:
            self._live_monitor = self._monitor_at(*self._cursor())
        fixed = self._live_monitor

        def frame():
            if exe is None:
                return fixed
            w = self._window_of(exe)
            if w is None or w.minimized:
                return None
            if p.scope == "screen":
                x, y, cw, ch = w.client
                return self._monitor_at(x + cw // 2, y + ch // 2)
            return w.client

        lc = self.config.live
        params = LiveParams(p.interval_ms, lc.active_interval_ms, p.settle_ms, lc.max_wait_ms, p.change_threshold,
                            lc.partial_interval_ms)
        self.live = LiveController(
            params, capture=self._capture, submit=lambda job: self.worker.submit(job),
            next_id=lambda: next(self._ids), notify=self.notify, overlay_factory=self._live_overlay,
            scope=p.scope, area_min_interval_ms=lc.area_min_interval_ms,
            area_max_blocks=lc.area_max_blocks, use_timer=self._live_timer_enabled, on_screen=self._on_screen,
            style=p.style, on_sentence=self._live_recorder(p))
        rel = p.regions if p.scope == "region" else [(0.0, 0.0, 1.0, 1.0)]
        self.live.start_relative(rel, frame, p.ignore)
        self._live_game = p.id
        self.live.subtitles = self._subtitle_index(p.id)
        self._send_set_game(p)
        self.live_action.setChecked(True)
        self.refresh_window()

    # ---- settings page ------------------------------------------------------------------------------
    def _save_settings(self, change: Callable[[dict], None], tell: bool = True) -> bool:
        """Change settings.json, and only what `change` changes. False: it could not be saved, the user was told
        (`tell`), and the window shows again what holds."""
        def changed(values: dict) -> None:
            values.pop("long_text", None)  # removed option
            change(values)

        try:
            update_settings(self._data_dir(), changed)
        except OSError as e:
            log.warning("settings: not saved (%s)", type(e).__name__)
            if tell:
                self.notify("Không lưu được cài đặt. Hãy thử lại.")
                self.refresh_window()
            return False
        return True

    def set_style(self, style: str, game: str = "") -> None:
        """How translations are drawn in a game ("" = the one the window shows)."""
        shown = self._window_profile()
        profile = self._game_profile(game) if game else shown
        if style not in dict(OVERLAY_STYLES) or (style == profile.style and not profile.unread):
            return
        profile.style = style
        if not self._save_profile(profile):
            return
        if profile.id == shown.id:
            self._close_overlays()
            self._restart_live()
        self.refresh_window()

    def set_text_scale(self, value: float) -> None:
        if value not in dict(SCALES):
            raise ValueError(f"Unknown text scale: {value}")
        if self._save_settings(lambda s: s.update(text_scale=value)):
            self.config.overlay.text_scale = float(value)
            self._restart_live()
            self.refresh_window()

    def set_opacity(self, value: float) -> None:
        if value not in dict(OPACITIES):
            raise ValueError(f"Unknown background darkness: {value}")
        if self._save_settings(lambda s: s.update(opacity=value)):
            self.config.overlay.opacity = float(value)
            self._restart_live()
            self.refresh_window()

    def set_long_text(self, mode: str) -> None:
        if mode not in dict(LONG_TEXT_MODES):
            raise ValueError(f"Unknown long text mode: {mode}")
        if self._save_settings(lambda s: s.update(long_text_mode=mode)):
            self.config.overlay.long_text = mode
            self._restart_live()
            self.refresh_window()

    def set_ocr_scale(self, value: float) -> None:
        from app.ocr.windows_ocr import OCR_SCALES

        if value not in dict(OCR_SCALES):
            raise ValueError(f"Unknown OCR scale: {value}")
        if self._save_settings(lambda s: s.update(ocr_scale=value, ocr_scale_version=1)):
            self.config.ocr.upscale = float(value)
            self._send_ocr_scale()
            self.refresh_window()

    def set_floating_button(self, on: bool) -> None:
        """The "T" button that stands in for the hidden window."""
        if not self._save_settings(lambda s: s.update(floating_button=on)):
            return
        self.config.floating_button = on
        if self._floating_button is not None:
            self._floating_button.close()
            self._floating_button = None
        if on:
            self._add_floating_button()
        self.refresh_window()

    def _add_floating_button(self) -> None:
        self._floating_button = FloatingButton()
        self._floating_button.clicked.connect(self.show_window)

    def _send_ocr_scale(self) -> None:
        setter = getattr(self.worker, "set_ocr_scale", None)  # test fakes may not have it
        if callable(setter):
            setter(self.config.ocr.upscale)

    def select_ocr(self, mode: str, engine: str, game: str = "") -> None:
        """The OCR engine of a game ("" = the one the window shows) for one mode; the other mode keeps its own."""
        from app.ocr import engines

        if mode not in MODES:
            return
        if engine not in [e.name for e in engines.WINDOWS] or not engines.available(engine):
            engine = "windows"
        shown = self._window_profile()
        p = (self._game_profile(game) if game else shown).with_choice(mode, ocr=engine)
        if mode == "one_shot":
            p.ocr = engine  # read by older builds
        if not self._save_profile(p):
            return
        if p.id in (shown.id, self._worker_game):
            self._ocr_used[mode] = ""
            self._ocr_fallback.pop(mode, None)
            self._worker_game = None
        if p.id == shown.id:
            if self.live is not None and self.live.running:
                self._restart_live()
            else:
                self._send_set_game(p)
        self.refresh_window()

    def set_save_history(self, on: bool) -> None:
        """Off: new sentences stay in memory for this session; what is on the disk stays until the user deletes it."""
        if self._save_log_choice("save_history", "Lưu lịch sử", on):
            self.config.logging.save_history = on
            self.history.set_enabled(on)
            self.refresh_window()

    def _save_log_choice(self, key: str, name: str, on: bool) -> bool:
        """Whether the choice holds now. "Off" does at once even if it cannot be saved: the user wants nothing kept."""
        if self._save_settings(lambda s: s.update({key: on}), tell=on):
            self._off_until_restart.discard(key)
            return True
        if not on:
            self._off_until_restart.add(key)
            self.notify(f"Không lưu được cài đặt: “{name}” chỉ tắt đến khi thoát app, mở lại app thì lại bật.")
        return not on

    def set_save_pairs(self, on: bool) -> None:
        """translations.jsonl and corrections.jsonl ("Ghi dữ liệu dịch"), also for a replaced worker that is
        still finishing a job."""
        if not self._save_log_choice("save_pairs", "Ghi dữ liệu dịch", on):
            return
        self.config.logging.save_pairs = on
        for worker in [self.worker, *(worker for _, worker in self._retired)]:
            setter = getattr(worker, "set_save_pairs", None)  # test fakes may not have it
            if callable(setter):
                setter(on)
        self.refresh_window()

    def _apply_saved_settings(self) -> None:
        """data_dir/settings.json (written by the settings page) overrides config.yaml."""
        s = load_settings(self._data_dir())
        o = self.config.overlay
        if isinstance(s.get("text_scale"), (int, float)) and 0.5 <= s["text_scale"] <= 2:
            o.text_scale = float(s["text_scale"])
        if isinstance(s.get("opacity"), (int, float)) and 0.5 <= s["opacity"] <= 1:
            o.opacity = float(s["opacity"])
        mode = s.get("long_text_mode")
        if isinstance(mode, str) and mode in dict(LONG_TEXT_MODES):
            o.long_text = mode
        scale = s.get("ocr_scale")
        if type(scale) in (int, float) and (scale == 0 or 1 <= scale <= 3):
            self.config.ocr.upscale = 0.0 if scale == 1 and not s.get("ocr_scale_version") else float(scale)
        if isinstance(s.get("model"), str) and s["model"] in self._model_ids():
            self.config.translator.model = s["model"]
        for key in ("save_history", "save_pairs"):
            if isinstance(s.get(key), bool):
                setattr(self.config.logging, key, s[key])
        if isinstance(s.get("floating_button"), bool):
            self.config.floating_button = s["floating_button"]

    def _llm_settings(self) -> dict:
        """Non-secret remote-engine settings from settings.json: models, Custom server URL, daily limit."""
        from app.gui.settings_dialog import DAILY_LIMIT

        llm = load_settings(self._data_dir()).get("llm")
        llm = llm if isinstance(llm, dict) else {}
        models = llm.get("models") if isinstance(llm.get("models"), dict) else {}
        limit = llm.get("daily_limit")
        return {"models": {k: v for k, v in models.items() if isinstance(k, str) and isinstance(v, str)},
                "kaggle_url": llm.get("kaggle_url") if isinstance(llm.get("kaggle_url"), str) else "",
                "daily_limit": limit if isinstance(limit, int) and limit > 0 else DAILY_LIMIT}

    def _llm_payload(self, p: Profile) -> dict:
        """What an online translator of the game needs, without its key (the worker reads that itself)."""
        llm = self._llm_settings()
        provider, model = p.translator()
        return {"model": model or llm["models"].get(provider, ""), "url": llm["kaggle_url"] if provider == "kaggle" else "",
                "daily_limit": llm["daily_limit"], "data_dir": str(self._data_dir()), "notes": p.llm_notes}

    def _read_provider_key(self, provider: str) -> str:
        from app.secrets import KeyStore

        return KeyStore(self._data_dir()).get(provider)

    def _download_provider(self, provider: str, model: str = "") -> None:
        """Download the files of Hy-MT / Firefox on a thread; progress and the end come back as signals
        (`download_progress`, `download_done`). Marian models are downloaded by the model page itself."""
        from app.translate import assets

        key = f"{provider}/"
        if key in self._downloads or self._closing:
            return
        self._downloads[key] = 0
        self._download_failed.discard(key)

        def progress(done: int, total: int) -> None:
            self.download_progress.emit(key, int(done * 100 / total) if total else 0)

        def run() -> None:
            error = ""
            try:
                assets.prepare(provider, self._data_dir(), progress)
            except Exception as reason:  # network, disk, a missing package: shown, the app keeps running
                error = str(reason) or type(reason).__name__
            self.download_done.emit(key, error)

        threading.Thread(target=run, name=f"download-{key}", daemon=True).start()
        self.refresh_window()

    @Slot(str, int)
    def _on_download_progress(self, key: str, percent: int) -> None:
        if key in self._downloads and self._downloads[key] != percent:
            self._downloads[key] = percent
            self.refresh_window()

    @Slot(str, str)
    def _on_download_done(self, key: str, error: str) -> None:
        self._downloads.pop(key, None)
        provider = key.split("/", 1)[0]
        if error:
            self._download_failed.add(key)
        else:
            p = self._window_profile()
            if p.translator()[0] == provider:  # the game chose it before (its files were gone): it works again
                self._worker_game = None
                if self._selected_live:
                    self._restart_live()
                else:
                    self._send_set_game(p)
        self.notify(f"Tải {NAMES[provider]} lỗi: {error}" if error else f"Đã tải {NAMES[provider]}.")
        self.refresh_window()

    def _build_settings(self) -> None:
        def games() -> list[tuple[str, str]]:
            return [(game, p.name or p.id) for game in self.history.games() for p in [self._game_profile(game)]]

        def apply(values: SettingsValues) -> None:
            if not self._apply_settings(values, self._settings_profile, self._settings_llm):
                page.not_saved()

        self._settings_page = page = SettingsPage(self._settings_values(self._settings_profile),
                                                  self._settings_profile.name, self._read_provider_key, games,
                                                  self._pending_clears)
        for asked, do in ((page.scale_changed, self.set_text_scale), (page.opacity_changed, self.set_opacity),
                          (page.long_text_changed, self.set_long_text), (page.ocr_scale_changed, self.set_ocr_scale),
                          (page.floating_button_changed, self.set_floating_button),
                          (page.save_history_changed, self.set_save_history),
                          (page.save_pairs_changed, self.set_save_pairs), (page.credentials_saved, apply),
                          (page.clear_history, self.clear_history),
                          (page.clear_again, self._finish_clearing), (page.open_data_dir, self._open_data_dir),
                          (page.update_clicked, self._on_update_clicked), (page.quit_requested, self.quit),
                          (page.read_again, self._render_settings), (page.in_sight, self._render_settings)):
            asked.connect(do)
        # of the game the page shows, whichever is in front meanwhile
        page.style_changed.connect(lambda style: self.set_style(style, self._settings_profile.id))
        page.ocr_changed.connect(lambda mode, engine: self.select_ocr(mode, engine, self._settings_profile.id))
        page.translator_chosen.connect(
            lambda provider, model: self.select_translator(provider, model, self._settings_profile.id))
        self.history_cleared.connect(self._on_history_cleared)
        self.window.set_page("settings", page)
        self._render_update()

    def _settings_values(self, p: Profile) -> SettingsValues:
        from app.secrets import KeyStore

        hk, overlay = self.config.hotkeys, self.config.overlay
        self._settings_llm = llm = self._llm_settings()  # what the page was filled with
        keys = KeyStore(self._data_dir())._load()  # one decrypt for every provider
        saved_keys = tuple(e for e in NAMES if e not in ON_DEVICE and keys.get(e))
        provider = p.translator()[0]
        return SettingsValues(
            overlay.text_scale,
            {"Dịch vùng": display_combo(hk.translate_region), "Toàn màn hình": display_combo(hk.translate_fullscreen),
             "Bật/tắt Live": display_combo(hk.toggle_live), "Sửa bản dịch": display_combo(hk.edit_last)},
            opacity=overlay.opacity, long_text_mode=overlay.long_text, ocr_scale=self.config.ocr.upscale,
            floating_button=self.config.floating_button, save_history=self.config.logging.save_history,
            save_pairs=self.config.logging.save_pairs,
            off_until_restart=tuple(self._off_until_restart), game_read=not p.unread, style=p.style,
            ocr=self._ocr_choice(p, "one_shot"), live_ocr=self._ocr_choice(p, "live"), llm_notes=p.llm_notes,
            key_provider=provider if kind(provider) == "online" else (*saved_keys, "gemini")[0],
            llm_models=llm["models"], kaggle_url=llm["kaggle_url"], daily_limit=llm["daily_limit"],
            used_today=Usage(self._data_dir()).used(), saved_keys=saved_keys)

    def _render_settings(self) -> None:
        """Fill the page with what holds now, for the game it shows."""
        p = self.profiles.fresh(self._settings_profile)
        if not p.unread or self._settings_profile.unread:  # out of reach for a moment: what was read last stays
            self._settings_profile = p
        p = self._settings_profile
        self._settings_page.render(self._settings_values(p), p.name or p.id)
        self._render_picker(self._settings_page.translator_picker, p)

    def _show_settings(self) -> None:
        """Its menu entry: the game of the window, unless notes are still being typed for another."""
        if not self._settings_page.notes_unsaved():
            self._settings_profile = self._window_profile()
        self._render_settings()

    def open_settings(self, p: Profile | None = None, key_provider: str = "") -> None:
        """The settings with those of this game (None: the one in front, also while Live runs on another).
        `key_provider`: an online translator whose key (or server) the page shows at once, ready to be typed."""
        p, page = p or self._profile(), self._settings_page
        def go() -> None:
            if not page.notes_unsaved():
                self._settings_profile = p
                self._render_settings()
            if key_provider:
                page.show_provider(key_provider)

        self.window.show_page("settings", lambda: go() if p.id == self._settings_profile.id else page.leave_game(go))
        self.window.bring_up()

    def _apply_settings(self, v: SettingsValues, p: Profile, llm: dict) -> bool:
        """Save what was typed on the settings page: keys, servers, or the notes, those to the profile that filled the
        page. `llm`: what it was filled with, only what differs from that is saved. False: not all of it was saved,
        and the user was told."""
        from app.secrets import KeyStore

        online, saved = False, True
        models = {e: v.llm_models.get(e) for e in {**llm["models"], **v.llm_models}
                  if v.llm_models.get(e) != llm["models"].get(e)}
        plain = {name: value for name, value in (("kaggle_url", v.kaggle_url), ("daily_limit", v.daily_limit))
                 if value != llm[name]}
        if models or plain:
            def change(settings: dict) -> None:
                # older builds also keep a model per provider for Live there: ignored, not deleted
                old = settings.get("llm") if isinstance(settings.get("llm"), dict) else {}
                names = {**(old["models"] if isinstance(old.get("models"), dict) else {}), **models}
                settings["llm"] = {**old, **plain, "models": {e: name for e, name in names.items() if name}}

            if not self._save_settings(change):
                return False
            online = True
        if v.keys or v.delete_keys:
            keys = KeyStore(self._data_dir())
            try:
                for engine, key in {**dict.fromkeys(v.delete_keys, ""), **v.keys}.items():
                    keys.set(engine, key)  # encrypted, never in settings.json
                online = True
                if v.delete_keys:
                    self._stop_sending()  # nothing more with a deleted key; each game is sent to the worker again
            except OSError as e:
                log.warning("keys: not saved (%s)", type(e).__name__)
                self.notify("Không lưu được khóa API. Hãy thử lại.")
                saved = False
        notes = v.llm_notes != p.llm_notes
        if notes and not self._save_profile(replace(self.profiles.fresh(p), llm_notes=v.llm_notes)):
            notes = saved = False
        shown = self._window_profile()
        if online or (notes and p.id in (shown.id, self._worker_game)):
            self._worker_game = None
        if online or (notes and p.id == shown.id):
            self._close_overlays()
            self._translator_fallback = None  # the status waits for the first result with the new key / server
            if self._selected_live or (self.live is not None and self.live.running):
                self._restart_live()
            else:
                self._send_set_game(shown)
        self.refresh_window()
        return saved

    def clear_history(self, game: str | None = None) -> None:
        """Delete the sentences of one game, or of all; whether they are off the disk is told once that is known."""
        games = self.history.games() if game is None else [game]
        self._clears.add(game)
        self.history.clear(game)
        for cleared in games:
            self.history_changed.emit(cleared)
        self._finish_clearing()

    def _finish_clearing(self) -> None:
        """Wait for the disk, which is tried once more where it failed before."""
        def run() -> None:
            self.history.flush()
            try:
                self.history_cleared.emit()
            except RuntimeError:
                pass  # the app was closed meanwhile

        threading.Thread(target=run, name="history-clear", daemon=True).start()

    def _pending_clears(self) -> str:
        """The names of the games whose deleted sentences are still on the disk."""
        self._clears = {game for game in self._clears if self.history.clear_pending(game)}
        if None in self._clears:
            return "mọi game"
        profiles = [self._game_profile(game) for game in sorted(self._clears)]
        return ", ".join(p.name or p.id for p in profiles)

    @Slot()
    def _on_history_cleared(self) -> None:
        self._settings_page.history_cleared()
        pending = self._pending_clears()
        if pending:
            self.notify(f"Chưa xóa được file lịch sử của {pending} trên máy. Vào Cài đặt → Dữ liệu để thử lại.")

    def _forget_in_use(self) -> None:
        self._ocr_used = {mode: "" for mode in MODES}
        self._ocr_fallback.clear()
        self._translator_fallback, self._stale_until = None, None

    def _send_set_game(self, p: Profile) -> None:
        if self.worker is None or self._worker_game == p.id:
            return
        if self._in_use_game != p.id:  # another game: the last one's runs say nothing about it
            self._forget_in_use()
            self._in_use_game = p.id
        try:
            user = self._user_glossary(p.id)
            own = [str(user)] if user.exists() else []
        except OSError:  # an id that is no file name
            own = []
        glossaries = own + [str(g) for g in game_glossaries()] + [str(COMMON_GLOSSARY)]
        self._set_game_job = self._stale_until = next(self._ids)
        provider, model, _ = self._resolve(p)
        payload = {"game": p.id, "glossaries": glossaries, "overrides": dict(p.overrides), "ocr": p.ocr_for("one_shot"),
                   "provider": provider, "local_model": model if provider == "local" else self._fallback_model(),
                   "llm": self._llm_payload(p),
                   "data_dir": str(self._data_dir()), "ocr_modes": {mode: p.ocr_for(mode) for mode in MODES},
                   "subtitles": self._subtitle_index(p.id)}
        self.worker.submit(Job(self._set_game_job, "set_game", None, (0, 0), payload=payload))
        self._worker_game = p.id
        if self._translator_fallback is not None and self._translator_fallback[2] == WRONG_KEY:
            self._translator_fallback = None  # from this job on the key is tried again: "not sent" is over
            self.refresh_window()

    # ---- phụ đề dịch sẵn (docs/superpowers/specs/2026-12-22-prebuilt-subtitles-design.md) -------------------------
    def _subtitles_path(self, game_id: str) -> Path:
        return inside(self._data_dir() / "subtitles", f"{game_id}.json")

    def _subtitle_index(self, game_id: str):
        """The game's subtitles, matched against OCR reads (built once per file version); None: none or unreadable."""
        from app.subtitles import Index, SubtitleError, parse

        try:
            path = self._subtitles_path(game_id)
            stat = path.stat()
        except OSError:
            return None
        stamp = (stat.st_mtime_ns, stat.st_size)
        cache = self._subtitle_cache
        hit = cache.get(game_id)
        if hit is not None and hit[0] == stamp:
            return hit[1]
        try:
            index = Index(parse(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError, SubtitleError):
            index = None
        cache[game_id] = (stamp, index)
        return index

    def _build_subtitles(self) -> None:
        from app.secrets import KeyStore

        def save_repo(value: str) -> bool:  # not a secret: settings.json (the token stays in the key store)
            return self._save_settings(lambda s: s.update(subtitles_repo=value))

        repo = load_settings(self._data_dir()).get("subtitles_repo")
        self._subtitles_page = SubtitlesPage(
            on_attach=lambda game, f: self._attach_subtitles(self._game_profile(game) if game else None, f),
            on_remove=lambda game: self._remove_subtitles(self._game_profile(game)),
            repo=repo if isinstance(repo, str) else "", token_store=KeyStore(self._data_dir()), save_repo=save_repo)
        self.window.set_page("subtitles", self._subtitles_page)

    def _show_subtitles(self) -> None:
        """Its menu entry: the subtitles of the current game, and the shared list."""
        p, page = self._window_profile(), self._subtitles_page
        game = "" if p.id == DEFAULT_ID else p.id  # no game: a file goes to the game its game.exe names

        def show() -> None:
            index = self._subtitle_index(game) if game else None
            page.show_game(game, p.name or p.id, index.file if index is not None else None)

        if game == page.game:
            show()
        else:
            page.leave_game(show)
        page.refresh_list()

    def _attach_subtitles(self, p: Profile | None, f) -> None:
        """Save the file as the game's subtitles; p None (no game chosen): the game the file's game.exe names."""
        from app.subtitles import SubtitleError, dumps

        if p is None:
            if not f.exe:
                raise SubtitleError("File phụ đề không ghi game.exe: chọn game (nguồn chụp) trước rồi gắn lại.")
            p = self.profiles.get_or_default(f.exe, f.title)
        path = self._subtitles_path(p.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(dumps(f), encoding="utf-8")
        os.replace(tmp, path)
        self._subtitles_changed(p)

    def _remove_subtitles(self, p: Profile) -> None:
        self._subtitles_path(p.id).unlink(missing_ok=True)
        self._subtitles_changed(p)

    def _subtitles_changed(self, p: Profile) -> None:
        """Live and the worker use the game's new subtitles at once."""
        self._subtitle_cache.pop(p.id, None)
        index = self._subtitle_index(p.id)
        if self.live is not None and self.live.running and self._live_game == p.id:
            self.live.subtitles = index
        if self._worker_game == p.id:
            self._worker_game = None
            self._send_set_game(p)
        self.refresh_window()

    def _user_glossary(self, game_id: str) -> Path:
        return inside(self._data_dir() / "glossary" / "games", f"{game_id}.json")

    def stop_live(self) -> None:
        self._refresh_preview()  # its last translations: the window may have been hidden all the time
        self._selected_live = False
        if self.live is not None:
            self.live.stop()
        if self.selected_capture is not None:
            self._close_overlays()
        self._capture_message = ""
        self.live_action.setChecked(False)
        self.refresh_window()

    @staticmethod
    def _on_screen(region: tuple[int, int, int, int]) -> bool:
        """Region in physical pixels; screens keep their native origin (see screen_for_physical)."""
        x, y, w, h = region
        for screen in QGuiApplication.screens():
            g, dpr = screen.geometry(), screen.devicePixelRatio()
            if x < g.left() + g.width() * dpr and x + w > g.left() and y < g.top() + g.height() * dpr and y + h > g.top():
                return True
        return False

    def _live_overlay(self, region: tuple[int, int, int, int]):
        if self.selected_capture is not None:
            frame = self.selected_capture.frame
            return DesktopAreaOverlay(self.config.overlay, lambda x, y: screen_for_physical(x, y, fallback=False),
                                      frame.bounds, frame.covered)
        x, y, w, h = region
        screen = screen_for_physical(x + w // 2, y + h // 2)
        return AreaOverlay(self.config.overlay, QRect(screen.geometry()), screen.devicePixelRatio())

    # ---- history --------------------------------------------------------------------------------------
    def _record(self, game: str, mode: str, rows: list[tuple[str, str, str]], translator: Callable[[], str]) -> None:
        """Add (source, translation, kind) rows; `translator` names the engine until the worker has reported one.
        Whatever goes wrong here must not stop a translation, and the log must not say which text it was."""
        if not rows:
            return
        try:
            engine = self._translator_used or translator()
            for source, translation, kind in rows:
                self.history.add(game, source, translation, "" if kind == "subtitle" else engine, mode, kind)
        except Exception as e:
            self._history_error(e)
            return
        self.history_changed.emit(game)

    def _edit_history(self, game: str, fixes: dict[str, str]) -> None:
        try:
            edited = [self.history.edit(game, source, text) for source, text in fixes.items()]
        except Exception as e:
            self._history_error(e)
            return
        if any(edited):
            self.history_changed.emit(game)

    def _history_error(self, error: Exception) -> None:
        if not self._history_failed:  # once: Live would log every sentence
            self._history_failed = True
            log.warning("history: failed (%s)", type(error).__name__)

    def _record_one_shot(self, job: tuple[str, dict[str, str]] | None, segments: list) -> None:
        if job is None:
            return
        game, fixes = job
        rows = []
        for seg in segments:
            if seg.passage is not None:
                rows.append((*seg.passage, "subtitle"))
            else:  # names are dropped here
                rows += [(s.source, s.translation, "text") for s in sentence_segments([seg]) if s.translation]
        self._record(game, "one_shot", rows,
                     lambda: self._profile_translator(self.profiles.get_or_default(game)))
        self._edit_history(game, fixes)

    def _live_recorder(self, p: Profile) -> Callable[[str, str, str], None]:
        """on_sentence of one Live run: bound to its game, whatever Live or the user turns to later."""
        game, translator = p.id, self._profile_translator(p)
        return lambda source, translation, kind: self._record(game, "live", [(source, translation, kind)],
                                                              lambda: translator)

    # ---- corrections ------------------------------------------------------------------------------
    def edit_last(self) -> None:
        """The history of the current game, with the newest sentence that can be corrected chosen."""
        newest = next((e for e in self.history.entries(self._played_game()) if e.kind == "text"), None)
        if newest is None:
            self.notify("Chưa có bản dịch nào để sửa.")
        else:
            self._open_entry(newest)

    def _edit_segment(self, segment) -> None:
        """"Sửa" on one block of a result: its first sentence, which may not be recorded yet."""
        said = [segment.passage] if segment.passage is not None else [
            (s.source, s.translation) for s in sentence_segments([segment]) if s.translation]
        if not said:
            self.edit_last()
            return
        game = self._last_game or self._played_game()
        self._open_entry(Entry(time.time(), game, *said[0], kind="subtitle" if segment.passage is not None else "text"))

    @staticmethod
    def _corrected(job: tuple[str, dict[str, str]] | None, segments: list) -> list:
        """What a one-shot job translated, with the corrections of its game that were saved while it ran."""
        return [replace_translation(s, job[1]) for s in segments] if job is not None and job[1] else segments

    def _apply_corrections(self, game: str, fixes: list[Correction], terms: list) -> bool:
        """Save them to the game they belong to, whichever is current now, and draw again what shows them.
        False: they could not be saved, and the user was told (the page sends texts and terms one at a time)."""
        if not fixes and not terms:
            return True
        p = self._game_profile(game)
        before = dict(p.overrides)
        try:
            if terms:
                self._save_terms(game, terms)
            if fixes:
                for fix in fixes:
                    p.overrides.pop(normalize(fix.source), None)  # newest last
                    p.overrides[normalize(fix.source)] = fix.corrected
                self.profiles.save(p)
        except OSError as e:
            p.overrides = before
            log.warning("corrections: not saved (%s)", type(e).__name__)
            self.notify("Không lưu được bản sửa. Hãy thử lại.")
            return False
        self.worker.submit(Job(next(self._ids), "correct", None, (0, 0), payload={
            "game": game, "corrections": [[f.source, f.machine, f.corrected] for f in fixes],
            "terms": [[src, target] for src, target in terms]}))
        fixed = {normalize(f.source): f.corrected for f in fixes}
        self._edit_history(game, fixed)
        for job_game, late in self._one_shots.values():
            if job_game == game:
                late.update(fixed)
        if self.live is not None and self.live.running and self._live_game == game:
            for fix in fixes:
                self.live.apply_correction(fix.source, fix.corrected)
        if self._window_profile().id == game:
            preview = self.window.home.preview
            preview.set_segments([replace_translation(s, fixed) for s in preview.segments()])
        if fixed and self._last_segments and self._last_game == game:
            self._last_segments = [replace_translation(s, fixed) for s in self._last_segments]
            self._redraw_result(fixed)
        return True

    def _redraw_result(self, fixed: dict[str, str]) -> None:
        for overlay in self._selected_overlays.values():
            overlay.set_segments([replace_translation(s, fixed) for s in overlay.segments], self._fullscreen_origin)
        if self.region_overlay is not None and self.region_overlay.isVisible():
            if isinstance(self.region_overlay, FullscreenOverlay):
                self.region_overlay.set_segments(self._last_segments, self._region_rect[:2])
            else:
                self.region_overlay.show_segments(self._last_segments, self.config.overlay.show_source)
                self._present_region()
        elif self.fullscreen_overlay is not None and self.fullscreen_overlay.isVisible():
            self.fullscreen_overlay.set_segments(self._last_segments, self._fullscreen_origin)

    def _build_terms(self) -> None:
        def save(game: str, rows: list) -> None:
            if not self._save_term_rows(game, rows):
                page.not_saved()

        self._terms_page = page = TermsPage()
        page.saved.connect(save)
        page.read_again.connect(self._show_terms)
        self.window.set_page("terms", page)

    def _show_terms(self) -> None:
        """Its menu entry: the current game's own terms, unless they are being changed there."""
        p, page = self._window_profile(), self._terms_page
        if p.id != page.game or not page.unsaved():
            page.leave_for(lambda: self._load_terms(p))

    def _load_terms(self, p: Profile) -> None:
        from app.text.term_edit import parse

        name = p.name or p.id
        try:
            path = self._user_glossary(p.id)
        except OSError:  # an id that is no file name
            self._terms_page.show_unread(p.id, name)
            return
        rows: list = []
        if path.exists():
            try:
                try:
                    parsed = parse(path.read_text(encoding="utf-8-sig"))
                except UnicodeDecodeError:
                    parsed = None
                if parsed is None:  # keep the broken file for the user, start a new one
                    self.notify(f"File thuật ngữ hỏng, đã đổi tên thành {set_aside(path).name}.")
            except OSError as e:
                log.warning("terms: not opened (%s)", type(e).__name__)
                self._terms_page.show_unread(p.id, name)
                return
            rows = parsed or []
        self._terms_page.show_terms(p.id, name, rows)

    def _save_term_rows(self, game: str, rows: list) -> bool:
        """The game's own glossary file, in effect at once. False: it could not be written, the page tells the user."""
        from app.text.term_edit import dump

        try:
            path = self._user_glossary(game)
            tmp = path.with_name(path.name + ".tmp")
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(dump(rows), ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as e:
            log.warning("terms: not saved (%s)", type(e).__name__)
            return False
        if self._worker_game == game:  # reload the game's glossaries in the worker
            self._worker_game = None
            self._send_set_game(self._game_profile(game))
        self.refresh_window()
        return True

    def _known_terms(self, game_id: str) -> set[str]:
        """Terms already in the game's own glossary (not suggested again in the correction window)."""
        import json

        try:
            data = json.loads(self._user_glossary(game_id).read_text(encoding="utf-8-sig"))
            return {e["source"] for e in data.get("entries", []) if isinstance(e, dict) and isinstance(e.get("source"), str)}
        except (OSError, ValueError, AttributeError):
            return set()

    def _save_terms(self, game_id: str, terms: list[tuple[str, str | None]]) -> None:
        import json

        path = self._user_glossary(game_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:  # any other error is not "no terms yet": they would be overwritten
            data = {"entries": []}
        except ValueError:
            data = None
        if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
            if path.exists():  # keep the broken file for the user instead of overwriting their terms
                set_aside(path)
            data = {"entries": []}
        for src, target in terms:
            entry = {"source": src, "type": "map" if target else "keep", "case_sensitive": True}
            if target:
                entry["target"] = target
            data["entries"].append(entry)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)


def replace_translation(seg, fixed: dict[str, str]):
    """A one-shot segment after the user corrected some of its sentences (`fixed`: by normalized source)."""
    if seg.kind != "text" or seg.passage is not None:  # a ready-made subtitle is never corrected
        return seg
    if not seg.sentences:  # one sentence as a whole
        text = fixed.get(normalize(seg.source))
        return seg if text is None else replace(seg, translation=text)
    if not any(normalize(source) in fixed for source, _ in seg.sentences):
        return seg
    sentences = tuple((source, fixed.get(normalize(source), text)) for source, text in seg.sentences)
    return replace(seg, translation=" ".join(text for _, text in sentences), sentences=sentences)


def self_test(model_dir: Path | None = None) -> int:
    """Packaging check: every heavy runtime import must resolve inside the frozen app; with a model
    directory, also load it and translate one sentence (AutoTokenizer imports modules lazily)."""
    import anthropic
    import ctranslate2  # noqa: F401
    import mss  # noqa: F401
    from transformers import MarianTokenizer, MBartTokenizerFast  # noqa: F401

    from app.gui.icons import validate_icons
    from app.ocr.windows_ocr import language_available
    from app.translate.remote import make_client

    make_client("claude", "self-test")  # no request
    Glossary.load(*game_glossaries(), COMMON_GLOSSARY)
    app_icon()
    icon_count = validate_icons()
    sample = ""
    if model_dir is not None:
        from app.translate.ct2 import Ct2Translator

        sample = ", sample: " + Ct2Translator(model_dir).translate(["Good morning."])[0]
    from app.ocr import engines

    ppocr_status = "chưa cài"
    if engines.available("rapid"):
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("RGB", (320, 100), "white")
        ImageDraw.Draw(image).text((20, 20), "Hello world", font=ImageFont.load_default(size=36), fill="black")
        lines = engines.create("rapid").recognize(image)
        if " ".join(line.text for line in lines).casefold() != "hello world":
            raise RuntimeError(f"PP-OCRv6 failed to recognize the sample: {lines}")
        ppocr_status = "OK"

    print(f"OK (ctranslate2 {ctranslate2.__version__}, anthropic {anthropic.__version__}, "
          f"english ocr: {language_available('en')}, ppocr-v6: {ppocr_status}, icons: {icon_count}, build {BUILD_SHA[:7]}{sample})")
    return 0


def _run_self_test(report: str, model_dir: Path | None = None) -> int:
    """The packaged app has no console and shows a dialog on uncaught errors: never let one escape."""
    import io
    import traceback
    from contextlib import redirect_stdout

    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            code = self_test(model_dir)
    except Exception:
        buf.write("FAIL\n" + traceback.format_exc())
        code = 1
    if report == "-":
        if sys.stdout is not None:
            sys.stdout.write(buf.getvalue())
    else:
        Path(report).write_text(buf.getvalue(), encoding="utf-8")
    return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ScreenTrans")
    ap.add_argument("--config", type=Path, default=default_config_path())
    ap.add_argument("--self-test", nargs="?", const="-", metavar="REPORT",
                    help="load resources and exit (CI check); write the result to REPORT (default stdout)")
    ap.add_argument("--model-dir", type=Path, help="with --self-test: also load this model and translate")
    args = ap.parse_args(argv)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    config = load_config(args.config)
    if args.self_test:
        return _run_self_test(args.self_test, args.model_dir)
    from app import single_instance

    name = single_instance.instance_name()
    if single_instance.signal_running(name):  # already running: its window comes up, no second app
        return 0
    tray = None

    def show() -> None:
        if tray is not None:  # else start() is about to show the window anyway
            tray.show_window()

    # before the app is built, which takes seconds: a second start in that time must find this one
    server = single_instance.listen(name, show)  # noqa: F841 (kept alive until exit)
    tray = TrayApp(config)
    tray.start()
    return app.exec()
