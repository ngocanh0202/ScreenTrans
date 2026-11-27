"""ScreenTrans tray app: Ctrl+Alt+T translates a dragged region, Ctrl+Alt+F the whole screen,
Ctrl+Alt+L toggles Live (translate automatically whenever the text in the Live region changes)."""
import argparse
import copy
import itertools
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QProcess, QRect, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from app import factory
from app.capture import capture_region
from app.config import Config, load_config
from app.glossary import COMMON_GLOSSARY, Glossary, games_dir
from app.gui.floating_button import FloatingButton
from app.gui.fullscreen import FullscreenOverlay
from app.gui.hotkeys import HotkeyManager
from app.gui.live_overlay import AreaOverlay
from app.gui.main_window import MainWindow, MainWindowState
from app.gui.overlay import ResultOverlay, physical_to_logical
from app.gui.selector import RegionSelector
from app.gui.win32 import cursor_pos_physical, monitor_rect_at
from app.gui.worker import SUPERSEDED, Job, start_worker
from app.live.controller import LiveController
from app.live.machine import LiveParams
from app.cache import normalize
from app.gui.correct_dialog import CorrectDialog
from app.gui.models_dialog import ModelsDialog
from app.gui.terms_dialog import TermsDialog
from app.gui.update_dialog import UpdateDialog
from app.gui.settings_dialog import OPACITIES, SCALES, SettingsDialog, SettingsValues, load_settings, save_settings
from app.gui.foreground import current_game, game_window, window_at as window_at_point
from app.profiles import DEFAULT_ID, Profile, ProfileStore, _rel, to_rel
from app.paths import default_config_path
from app.build_info import BUILD_SHA
from app.update import UpdateError, UpdateState, check_for_update, download_update, prepare_apply, should_check

MODELS = ["vinai-en2vi", "opus-mt-en-vi"]
HOTKEYS = [("translate_region", "translate_region"), ("translate_fullscreen", "translate_fullscreen"),
           ("toggle_live", "toggle_live"), ("edit_last", "edit_last")]
LIVE_SCOPES = [("screen", "Toàn màn hình"), ("region", "Vùng")]
LIVE_STYLE = "classic"  # the only translation look: white text on a dark background ("Dễ đọc")
TRANSLATING_DELAY_MS = 300
CAPTURE_DELAY_MS = 80  # let the selector shade disappear from the screen before capturing
QUIT_WAIT_MS = 3000
LOADING = "Đang tải model…"
TRANSLATING = "Đang dịch…"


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
    pix = QPixmap(64, 64)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(37, 99, 235))
    p.setPen(QColor(37, 99, 235))
    p.drawRoundedRect(2, 2, 60, 60, 14, 14)
    p.setPen(QColor(255, 255, 255))
    p.setFont(QFont("Segoe UI", 30, QFont.Bold))
    p.drawText(pix.rect(), 0x84, "T")  # Qt.AlignCenter
    p.end()
    return QIcon(pix)


def screen_for_physical(x: int, y: int):
    """QScreen whose physical area contains (x, y), physical pixels. On Windows Qt keeps each screen's NATIVE
    (physical) origin and only its size is logical (see overlay.physical_to_logical): the area is
    [left, left + width * dpr). Scaling the origin too put secondary monitors in the wrong place."""
    for screen in QGuiApplication.screens():
        g, dpr = screen.geometry(), screen.devicePixelRatio()
        if g.left() <= x < g.left() + g.width() * dpr and g.top() <= y < g.top() + g.height() * dpr:
            return screen
    return QGuiApplication.primaryScreen()


def game_glossaries() -> list[Path]:
    return sorted(games_dir().glob("*.json"))


class TrayApp(QObject):
    # Nightly update: worker threads only emit; the slots touch Qt state on the GUI thread.
    update_found = Signal(object)
    analysis_done = Signal(str, object)  # game id, Proposal | None (auto-analysis thread)
    update_progress = Signal(int, int)
    update_done = Signal()
    update_failed = Signal(str)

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
        self._ids = itertools.count(1)
        self._thread = None
        self.worker = None
        self._retired = []
        self.ready = False
        self.error: str | None = None
        self.last_message = ""
        self.region_overlay: ResultOverlay | None = None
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
        self._worker_game: str | None = None  # profile whose glossary/overrides the worker uses
        self._select_ctx = None
        self._last_segments: list = []   # last one-shot result, for "edit the last translation"
        self._dialog_factory = CorrectDialog
        self._settings_dialog_game = ""
        self._settings_factory = lambda values: SettingsDialog(values, self._settings_dialog_game or self._profile().name,
                                                               on_terms=self.edit_terms, models=self._model_ids(),
                                                               on_models=self.open_models,
                                                               on_analysis=lambda: self.open_analysis())
        self._terms_factory = TermsDialog
        self._models_factory = ModelsDialog
        from app.gui.analysis_page import AnalysisPage

        self._analysis_factory = AnalysisPage
        self._analysis_runner = None   # tests: a fake runner (engine, include, images, progress, stop) -> Proposal
        self._auto_running = False
        self._auto_ticks = 0
        self.analysis_done.connect(self._on_analysis_done)
        self._update = UpdateState()
        self._update_zip: Path | None = None
        self.update_found.connect(self._on_update_found)
        self.update_progress.connect(self._on_update_progress)
        self.update_done.connect(self._on_update_done)
        self.update_failed.connect(self._on_update_failed)
        self._apply_saved_settings()
        self._build_tray()
        self._build_window()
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
        menu.addAction("Thuật ngữ của game…", self.edit_terms)
        menu.addAction("Phân tích game…", lambda: self.open_analysis())
        self.analysis_action = menu.addAction("🔍 Có kết quả phân tích mới — bấm để xem", lambda: self.open_analysis())
        self.analysis_action.setVisible(False)
        self.game_action = menu.addAction("Game: —")
        self.game_action.setEnabled(False)
        menu.addSeparator()
        self.status_action = menu.addAction(LOADING)
        self.status_action.setEnabled(False)
        self.retry_action = menu.addAction("Thử lại", self.restart_worker)
        self.retry_action.setVisible(False)
        self.models_menu = menu.addMenu("Model")
        self.model_actions: dict[str, QAction] = {}
        self._fill_model_menu()
        self.update_action = menu.addAction("", self._on_update_clicked)
        self.update_action.setVisible(False)
        menu.addAction("Cài đặt…", self.open_settings)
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
        self.window = MainWindow(app_icon(), options)
        self.window.translate_region.connect(lambda: self._run_from_window(self.translate_region))
        self.window.translate_fullscreen.connect(lambda: self._run_from_window(self.translate_fullscreen))
        self.window.toggle_live.connect(lambda: self._run_from_window(self.toggle_live))
        self.window.open_settings.connect(self.open_window_settings)
        self.window.edit_terms.connect(self.edit_terms)
        self.window.open_models.connect(self.open_models)
        self.window.open_data_dir.connect(self._open_data_dir)
        self.window.quit_requested.connect(self.quit)
        self.window.update_clicked.connect(self._on_update_clicked)
        self.window.select_live_region.connect(lambda: self._run_from_window(self.select_live_region))
        self.window.edit_last.connect(self.edit_last)
        self.window.open_analysis.connect(lambda: self.open_analysis())
        self.window.live_scope_changed.connect(self.set_window_scope)
        self.window.scale_changed.connect(self.set_text_scale)
        self.window.opacity_changed.connect(self.set_opacity)
        self.window.ocr_changed.connect(self.set_ocr)
        self.window.ocr_scale_changed.connect(self.set_ocr_scale)
        self.window.visibilityChanged.connect(self._on_window_visibility_changed)
        self._floating_button: FloatingButton | None = None
        if getattr(self.config, "floating_button", True):
            self._floating_button = FloatingButton()
            self._floating_button.clicked.connect(self.show_window)
        self.refresh_window()

    def show_window(self) -> None:
        self.refresh_window()
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()
        if self._floating_button is not None:
            self._floating_button.hide()

    def _on_window_visibility_changed(self, visible: bool) -> None:
        """Show the floating button when the main window disappears (close, Esc, minimize→hide)."""
        if not visible and self._floating_button is not None:
            self._floating_button.show()
            self._floating_button.move_to_current_position()
        elif visible and self._floating_button is not None:
            self._floating_button.hide()

    def _window_state(self) -> MainWindowState:
        from app.translate.remote import NAMES

        live_running = self.live is not None and self.live.running
        p = self._window_profile()
        hk = self.config.hotkeys
        engine = NAMES.get(p.engine, p.engine) if p.engine != "local" else "Máy"  # the model has its own tile
        return MainWindowState(
            status=self.status_action.text(), game=p.name or p.id, model=self.config.translator.model, engine=engine,
            live_running=live_running, live_scope=p.scope, text_scale=self.config.overlay.text_scale,
            opacity=self.config.overlay.opacity, ocr=p.ocr if p.ocr != "auto" else "windows",
            ocr_scale=self.config.ocr.upscale,
            region_hotkey=display_combo(hk.translate_region), fullscreen_hotkey=display_combo(hk.translate_fullscreen),
            live_hotkey=display_combo(hk.toggle_live), edit_hotkey=display_combo(hk.edit_last),
        )

    def refresh_window(self) -> None:
        self.window.render(self._window_state())

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_window()

    def _run_from_window(self, action: Callable[[], None]) -> None:
        """Any capture entry point: hide a visible control window first; preserve the old path when already hidden."""
        self._remember_game()  # same game context as the hotkey path; our own window is ignored by current_game
        if not self.window.isVisible():
            action()
            return
        self.window.hide()
        if self._capture_delay_ms <= 0:
            action()
        else:
            QTimer.singleShot(self._capture_delay_ms, action)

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

    # ---- nightly update -------------------------------------------------------------------------
    def _deferred_sha_path(self) -> Path:
        return self._data_dir() / "update" / "deferred_sha"

    def _get_deferred_sha(self) -> str:
        try:
            return self._deferred_sha_path().read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            return ""

    def _set_deferred_sha(self, sha: str) -> None:
        try:
            self._deferred_sha_path().parent.mkdir(parents=True, exist_ok=True)
            self._deferred_sha_path().write_text(sha, encoding="utf-8")
        except OSError:
            pass

    def _maybe_check_update(self) -> None:
        """At startup: surface a previous apply error, then check the nightly tag at most once/24h."""
        marker = self._data_dir() / "update" / "update-error.txt"
        if marker.is_file():
            self.notify("Cập nhật lần trước lỗi; hãy tải bản mới từ trang phát hành.")
            marker.unlink(missing_ok=True)
        stamp = self._data_dir() / "update" / "last_check"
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
            info = check_for_update(BUILD_SHA)
            if info is not None:
                self.update_found.emit(info)
        threading.Thread(target=run, name="update-check", daemon=True).start()

    def _render_update(self) -> None:
        s = self._update
        if s.phase == "idle":
            text = None
        elif s.phase == "available":
            text = f"⬆  Có bản mới {s.info.sha[:7]} — Tải cập nhật"
        elif s.phase == "downloading":
            text = f"Đang tải cập nhật… {s.percent}%"
        else:
            text = f"⬆  Cập nhật & khởi động lại ({s.info.sha[:7]})"
        self.update_action.setVisible(text is not None)
        self.update_action.setEnabled(s.phase != "downloading")
        if text:
            self.update_action.setText(text)
        self.window.show_update(text)

    @Slot(object)
    def _on_update_found(self, info) -> None:
        """A newer nightly: the ⬆ button always appears (update any time); the dialog asks once per build unless the
        user chose "Để sau" for this build."""
        self._update.on_found(info)
        self._render_update()
        if self._get_deferred_sha() == info.sha or getattr(self, "_update_dialog", None) is not None:
            return

        def closed() -> None:
            self._update_dialog = None

        dlg = UpdateDialog(info.sha, parent=None,
                           on_confirm=lambda: (closed(), self._start_download(info)),
                           on_defer=lambda: (closed(), self._set_deferred_sha(info.sha)))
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

    def _start_download(self, info) -> None:
        """"Cập nhật ngay" in the dialog, or the ⬆ button while an update is available."""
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

    def _on_update_clicked(self) -> None:
        """The ⬆ button: download an available update (also after "Để sau" or a failed try), apply a ready one."""
        if self._update.phase == "available" and self._update.info is not None:
            self._start_download(self._update.info)
        elif self._update.can_apply:
            self._apply_update()

    def _apply_update(self) -> None:
        if not getattr(sys, "frozen", False):
            self.notify("Chỉ bản đóng gói (exe) mới cập nhật được.")
            return
        try:
            plan = prepare_apply(self._update_zip, Path(sys.executable).resolve().parent, self._data_dir())
        except UpdateError as e:
            self.notify(f"Cập nhật: {e}")
            return
        start_apply(plan)
        self.quit()

    def restart_worker(self) -> None:
        self._worker_game = None  # a new pipeline starts with the default glossary
        if self._thread is not None:
            self._thread.quit()
            # keep the old worker alive until its thread ends; its signals are ignored (see _current)
            self._retired.append((self._thread, self.worker))
        self.ready, self.error = False, None
        self.status_action.setText(LOADING)
        self.retry_action.setVisible(False)
        self.refresh_window()
        cfg = copy.deepcopy(self.config)
        glossaries = game_glossaries()

        def pipeline_factory(progress):
            return factory.build_pipeline(cfg, None, glossaries, progress)

        self._thread, self.worker = self._worker_factory(pipeline_factory, connect=self._connect)
        self._restart_live()  # jobs of the retired worker never come back: restart on the new one, same game

    def _connect(self, worker) -> None:
        # Connected before the worker thread starts, to bound methods of this UI-thread object.
        worker.ready.connect(self._on_ready)
        worker.failed.connect(self._on_failed)
        worker.progress.connect(self._on_progress)
        worker.segment.connect(self._on_segment)
        worker.job_done.connect(self._on_job_done)
        worker.job_failed.connect(self._on_job_failed)
        worker.ocr_done.connect(self._on_live_ocr_done)
        worker.partial.connect(self._on_live_partial)
        worker.notice.connect(self._on_notice)

    def switch_model(self, model_id: str) -> None:
        if model_id == self.config.translator.model and self.error is None:
            return
        self.config.translator.model = model_id
        if model_id not in self.model_actions:  # e.g. chosen in "Quản lý model"
            self._fill_model_menu()
        self.model_actions[model_id].setChecked(True)
        self.restart_worker()

    def _model_ids(self) -> list[str]:
        """The models to choose from: the usual ones, every model on disk, and the one in use."""
        from app.models import installed

        return list(dict.fromkeys([*MODELS, *installed(self._data_dir()), self.config.translator.model]))

    def _fill_model_menu(self) -> None:
        menu = self.models_menu
        menu.clear()
        group = QActionGroup(menu)
        self.model_actions = {}
        for model_id in self._model_ids():
            action = menu.addAction(model_id)
            action.setCheckable(True)
            action.setChecked(model_id == self.config.translator.model)
            action.triggered.connect(lambda checked=False, m=model_id: self.switch_model(m))
            group.addAction(action)
            self.model_actions[model_id] = action
        menu.addSeparator()
        menu.addAction("Quản lý model…", self.open_models)

    def _present(self, dialog, key: str, title: str, on_accept: Callable[[], None] | None = None,
                 on_close: Callable[[], None] | None = None) -> None:
        """Show a dialog as a page of the main window (one window, nothing stacked on top); on_accept after Save,
        on_close after any close. Test doubles (not widgets) behave like the old modal exec()."""
        def finished(result: int) -> None:
            if result and on_accept is not None:
                on_accept()
            if on_close is not None:
                on_close()

        if isinstance(dialog, QWidget):
            self.window.push_page(dialog, key, title, finished)
        else:
            finished(dialog.exec())

    def open_models(self) -> None:
        """Cài đặt → Quản lý model: download / update / delete / use, or add an exported model from a folder."""
        from app.secrets import KeyStore

        def save_repo(repo: str) -> None:  # not a secret: settings.json (the token stays in the key store)
            values = load_settings(self._data_dir())
            values["private_models_repo"] = repo
            save_settings(self._data_dir(), values)

        repo = load_settings(self._data_dir()).get("private_models_repo")
        dialog = self._models_factory(self._data_dir(), self.config.models.manifest_url,
                                      self.config.translator.model, self.switch_model,
                                      token_store=KeyStore(self._data_dir()),
                                      private_repo=repo if isinstance(repo, str) else "", save_repo=save_repo)

        def closed() -> None:
            self._fill_model_menu()
            self.refresh_window()

        self._present(dialog, "models", "🧠  Quản lý model", on_close=closed)

    def _current(self) -> bool:
        """Only the active worker may change app state; a retired one (model switch) is ignored."""
        return self.sender() is self.worker

    def quit(self) -> None:
        self.stop_live()
        closer = getattr(self.hotkeys, "close", None)
        if callable(closer):
            closer()
        self.tray.hide()
        threads = [t for t in [self._thread, *(t for t, _ in self._retired)] if t is not None]
        for t in threads:
            t.quit()
        # Destroying a running QThread aborts the process: wait, and if a thread is stuck in a
        # download or model load, end the process directly instead of crashing on exit.
        stuck = [t for t in threads if not t.wait(QUIT_WAIT_MS)]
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
        self.status_action.setText(f"Sẵn sàng: {self.config.translator.model}")
        self.refresh_window()

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        if not self._current():
            return
        self.error = message
        self.status_action.setText(f"Lỗi: {message[:80]}")
        self.retry_action.setVisible(True)
        self.notify(message)
        self.refresh_window()

    @Slot(int, int)
    def _on_progress(self, done: int, total: int) -> None:
        if not self._current():
            return
        self.status_action.setText(f"{LOADING} {done / 1e6:.0f}/{total / 1e6:.0f} MB")
        self.refresh_window()

    @Slot(int, object)
    def _on_segment(self, job_id: int, segment) -> None:
        if not self._current():
            return
        if job_id == self._fullscreen_job and self.fullscreen_overlay is not None:
            self.fullscreen_overlay.add_segment(segment, self._fullscreen_origin)
            self._last_segments.append(segment)

    @Slot(str)
    def _on_notice(self, message: str) -> None:
        if self._current():
            self.notify(message)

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
        if self.live is not None and self.live.owns(job_id):
            self.live.on_job_done(job_id, segments)
            return
        if job_id == self._region_job:
            self._region_job = None
            self._last_segments = list(segments)
            self.region_overlay.show_segments(segments, self.config.overlay.show_source)
            self._present_region()
        elif job_id == self._fullscreen_job and self.fullscreen_overlay is not None:
            self._fullscreen_job = None
            self.fullscreen_overlay.finish()

    @Slot(int, str)
    def _on_job_failed(self, job_id: int, why: str) -> None:
        if not self._current():
            return
        if job_id == self._set_game_job:  # e.g. a broken user glossary: the game was not applied, try again later
            self._worker_game = self._set_game_job = None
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
        if self.region_overlay is not None:
            self.region_overlay.close()
        if self.fullscreen_overlay is not None:
            self.fullscreen_overlay.close()

    def translate_region(self) -> None:
        self._close_overlays()
        self._selecting_live = False
        self.selector.begin()

    @Slot(tuple)
    def _on_region_selected(self, rect) -> None:
        if self._selecting_live:
            self._selecting_live = False
            self._on_live_region_selected(tuple(rect))
            return
        QTimer.singleShot(self._capture_delay_ms, lambda r=tuple(rect): self._run_region(r))

    def _run_region(self, rect: tuple[int, int, int, int]) -> None:
        image = self._capture(*rect)
        self._send_set_game(self._profile())  # the game's glossary and the user's corrections
        job = Job(next(self._ids), "region", image, (rect[0], rect[1]))
        self._region_job, self._region_rect = job.id, rect
        if self.region_overlay is None:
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

    def translate_fullscreen(self) -> None:
        self._close_overlays()
        mon = self._monitor_at(*self._cursor())
        image = self._capture(*mon)
        screen = screen_for_physical(mon[0] + mon[2] // 2, mon[1] + mon[3] // 2)
        self.fullscreen_overlay = FullscreenOverlay(self.config.overlay, QRect(screen.geometry()),
                                                    screen.devicePixelRatio())
        self.fullscreen_overlay.present()
        self._last_segments = []
        self._send_set_game(self._profile())
        job = Job(next(self._ids), "fullscreen", image, (mon[0], mon[1]))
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
        if self.live is not None and self.live.running:
            self.start_live(game_id=self._live_game)

    def _frame_of(self, gw) -> tuple[int, int, int, int]:
        """Regions are relative to the game window's client area (or the monitor under the mouse)."""
        return gw.client if gw is not None else self._monitor_at(*self._cursor())

    def _check_foreground(self) -> None:
        """Every second: follow the game in front; with Live on, switch to another game that has a profile."""
        self._auto_ticks += 1
        if self._auto_ticks % 60 == 0:  # once a minute: an auto-analysis that is due
            self.maybe_auto_analyse()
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
        if self.live is not None and self.live.running:
            self.stop_live()
            return
        p = self._profile()
        if p.scope == "region" and not p.regions:
            self.select_live_region()
        else:
            self.start_live()

    def _begin_select(self, purpose: str) -> None:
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
        self.profiles.save(p)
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
        p = self._profile()
        p.regions, p.ignore = [], []
        self.profiles.save(p)
        if self.live is not None and self.live.running and p.scope == "region":
            self.stop_live()

    def set_live_scope(self, scope: str) -> None:
        p = self._profile()
        p.scope = scope
        self.profiles.save(p)
        if self.live is not None and self.live.running:
            self.start_live()  # restart with the new scope
        self.refresh_window()

    def set_window_scope(self, scope: str) -> None:
        """Live scope from the main window: the profile it shows (Live's game while Live runs)."""
        if scope not in [sc for sc, _ in LIVE_SCOPES]:
            raise ValueError(f"Unknown Live scope: {scope}")
        p = self._window_profile()
        p.scope = scope
        self.profiles.save(p)
        for sc, action in self.live_scope_actions.items():
            action.setChecked(sc == p.scope)
        if p.scope == "region" and not p.regions:
            self.refresh_window()
            self._run_from_window(self.select_live_region)  # nothing to watch yet: pick the region now
            return
        self._restart_live()
        self.refresh_window()

    def start_live(self, game_id: str | None = None) -> None:
        gw = self._game
        p = self._profile(gw) if game_id is None else self.profiles.get_or_default(game_id)
        if p.scope == "region" and not p.regions:
            self.select_live_region()
            return
        self.stop_live()
        exe = (gw.exe if gw is not None else None) if game_id is None else game_id
        fixed = None if exe is not None else self._monitor_at(*self._cursor())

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
            params, capture=self._capture, submit=lambda job, gid=p.id: self._submit_live(gid, job),
            next_id=lambda: next(self._ids), notify=self.notify, overlay_factory=self._live_overlay,
            scope=p.scope, area_min_interval_ms=lc.area_min_interval_ms,
            area_max_blocks=lc.area_max_blocks, use_timer=self._live_timer_enabled, on_screen=self._on_screen,
            style=LIVE_STYLE)
        rel = p.regions if p.scope == "region" else [(0.0, 0.0, 1.0, 1.0)]
        self.live.start_relative(rel, frame, p.ignore)
        self._live_game = p.id
        self._send_set_game(p)
        self.live_action.setChecked(True)
        self.refresh_window()

    # ---- settings window ----------------------------------------------------------------------------
    def _save_display_settings(self) -> None:
        """Merge quick display choices; never discard the remote-engine settings beside them."""
        values = load_settings(self._data_dir())
        values.pop("long_text", None)  # removed option
        values.update({"text_scale": self.config.overlay.text_scale, "opacity": self.config.overlay.opacity,
                       "ocr_scale": self.config.ocr.upscale, "model": self.config.translator.model})
        save_settings(self._data_dir(), values)

    def set_text_scale(self, value: float) -> None:
        if value not in [scale for scale, _ in SCALES]:
            raise ValueError(f"Unknown text scale: {value}")
        self.config.overlay.text_scale = float(value)
        self._save_display_settings()
        self._restart_live()
        self.refresh_window()

    def set_opacity(self, value: float) -> None:
        if value not in [v for v, _ in OPACITIES]:
            raise ValueError(f"Unknown background darkness: {value}")
        self.config.overlay.opacity = float(value)
        self._save_display_settings()
        self._restart_live()
        self.refresh_window()

    def set_ocr_scale(self, value: float) -> None:
        from app.ocr.windows_ocr import OCR_SCALES

        if value not in [v for v, _ in OCR_SCALES]:
            raise ValueError(f"Unknown OCR scale: {value}")
        self.config.ocr.upscale = float(value)
        self._save_display_settings()
        self._send_ocr_scale()
        self.refresh_window()

    def _send_ocr_scale(self) -> None:
        setter = getattr(self.worker, "set_ocr_scale", None)  # test fakes may not have it
        if callable(setter):
            setter(self.config.ocr.upscale)

    def set_ocr(self, engine: str) -> None:
        from app.ocr import engines

        if engine not in [e.name for e in engines.WINDOWS] or not engines.available(engine):
            engine = "windows"
        p = self._window_profile()
        p.ocr = engine
        self.profiles.save(p)
        self._worker_game = None
        if self.live is not None and self.live.running:
            self._restart_live()
        else:
            self._send_set_game(p)
        self.refresh_window()

    def _apply_saved_settings(self) -> None:
        """data_dir/settings.json (written by the settings window) overrides config.yaml."""
        s = load_settings(self._data_dir())
        o = self.config.overlay
        if isinstance(s.get("text_scale"), (int, float)) and 0.5 <= s["text_scale"] <= 2:
            o.text_scale = float(s["text_scale"])
        if isinstance(s.get("opacity"), (int, float)) and 0.5 <= s["opacity"] <= 1:
            o.opacity = float(s["opacity"])
        if isinstance(s.get("ocr_scale"), (int, float)) and 1 <= s["ocr_scale"] <= 3:
            self.config.ocr.upscale = float(s["ocr_scale"])
        if isinstance(s.get("model"), str) and s["model"] in self._model_ids():
            self.config.translator.model = s["model"]

    def _llm_settings(self) -> dict:
        """Non-secret remote-engine settings from settings.json: models, Custom server URL, daily limit."""
        from app.gui.settings_dialog import DAILY_LIMIT

        llm = load_settings(self._data_dir()).get("llm")
        llm = llm if isinstance(llm, dict) else {}
        models = llm.get("models") if isinstance(llm.get("models"), dict) else {}
        limit = llm.get("daily_limit")
        return {"models": {k: v for k, v in models.items() if isinstance(k, str) and isinstance(v, str)},
                "kaggle_url": llm.get("kaggle_url") if isinstance(llm.get("kaggle_url"), str) else "",
                "daily_limit": limit if isinstance(limit, int) and limit > 0 else DAILY_LIMIT,
                "live_models": {k: v for k, v in (llm.get("live_models") or {}).items()
                                if isinstance(k, str) and isinstance(v, str)} if isinstance(llm.get("live_models"), dict) else {}}

    def _llm_payload(self, p: Profile) -> dict:
        llm = self._llm_settings()
        return {"model": llm["models"].get(p.engine, ""), "url": llm["kaggle_url"] if p.engine == "kaggle" else "",
                "daily_limit": llm["daily_limit"], "data_dir": str(self._data_dir()), "notes": p.llm_notes,
                "live_model": llm["live_models"].get(p.engine, "")}

    def open_window_settings(self) -> None:
        self.open_settings(use_live_profile=True)

    def open_settings(self, use_live_profile: bool = False) -> None:
        from app.secrets import KeyStore
        from app.translate.remote import NAMES
        from app.usage import Usage

        hk = self.config.hotkeys
        p0 = self._window_profile() if use_live_profile else self._profile()
        self._settings_dialog_game = p0.name
        llm = self._llm_settings()
        keys = KeyStore(self._data_dir())
        shown = SettingsValues(self.config.overlay.text_scale, self.config.translator.model,
                               {"Dịch vùng": display_combo(hk.translate_region),
                                "Toàn màn hình": display_combo(hk.translate_fullscreen),
                                "Bật/tắt Live": display_combo(hk.toggle_live),
                                "Sửa bản dịch": display_combo(hk.edit_last)},
                               p0.ocr if p0.ocr != "auto" else "windows",
                               engine=p0.engine, llm_models=llm["models"], llm_live_models=llm["live_models"],
                               kaggle_url=llm["kaggle_url"],
                               daily_limit=llm["daily_limit"],
                               saved_keys=tuple(e for e in NAMES if keys.get(e)),
                               used_today=Usage(self._data_dir()).used(), llm_notes=p0.llm_notes,
                               opacity=self.config.overlay.opacity, ocr_scale=self.config.ocr.upscale,
                               auto_every=self._auto_every(p0.id),
                               floating_button=getattr(self.config, "floating_button", True))
        dialog = self._settings_factory(shown)
        self._present(dialog, "settings", "⚙  Cài đặt", lambda: self._apply_settings(dialog.values(), p0, llm, keys))

    def _auto_every(self, game_id: str) -> int:
        from app.analysis.analyser import load_state

        return load_state(self._data_dir(), game_id).auto_every

    def _apply_settings(self, v: SettingsValues, p: Profile, llm: dict, keys) -> None:
        """Save what the settings page returned, to the profile that filled it (even if the game in front changed)."""
        if v.auto_every != self._auto_every(p.id):
            from app.analysis.analyser import load_state, save_state

            st = load_state(self._data_dir(), p.id)
            st.auto_every = max(0, int(v.auto_every))
            save_state(self._data_dir(), p.id, st)
        for engine in v.delete_keys:
            keys.set(engine, "")
        for engine, key in v.keys.items():  # encrypted, never in settings.json
            keys.set(engine, key)
        new_llm = {"models": dict(v.llm_models), "kaggle_url": v.kaggle_url, "daily_limit": v.daily_limit,
                   "live_models": dict(v.llm_live_models)}
        engine_changed = (v.engine != p.engine or bool(v.keys) or bool(v.delete_keys) or new_llm != llm
                          or v.llm_notes != p.llm_notes)
        ocr_changed = v.ocr != (p.ocr if p.ocr != "auto" else "windows") or engine_changed
        if ocr_changed:
            p.ocr, p.engine, p.llm_notes = v.ocr, v.engine, v.llm_notes
            self.profiles.save(p)
            self._worker_game = None  # send the game (with its OCR engine) to the worker again
        self.config.overlay.text_scale, self.config.overlay.opacity = v.text_scale, v.opacity
        scale_changed = v.ocr_scale != self.config.ocr.upscale
        self.config.ocr.upscale = v.ocr_scale
        self.config.floating_button = v.floating_button
        if v.floating_button and self._floating_button is None:
            self._floating_button = FloatingButton()
            self._floating_button.clicked.connect(self.show_window)
            self.window.visibilityChanged.connect(self._on_window_visibility_changed)
        elif not v.floating_button and self._floating_button is not None:
            self._floating_button.close()
            self._floating_button = None
        values = load_settings(self._data_dir())  # keep keys this page does not edit (e.g. private_models_repo)
        values.pop("long_text", None)
        values.update({"text_scale": v.text_scale, "opacity": v.opacity, "ocr_scale": v.ocr_scale, "model": v.model,
                       "llm": new_llm, "floating_button": v.floating_button})
        save_settings(self._data_dir(), values)
        if scale_changed:
            self._send_ocr_scale()
        if v.model != self.config.translator.model:
            if v.model in self.model_actions:
                self.model_actions[v.model].setChecked(True)
            self.switch_model(v.model)  # restarts the worker, and Live with it
        elif self.live is not None and self.live.running:
            self._restart_live()
        elif ocr_changed:
            self._send_set_game(p)
        self.refresh_window()

    # ---- game-context analyser (docs/superpowers/specs/2026-11-25-game-context-analyser-design.md) -------
    def _analysis_runner_for(self, p: Profile, ctx, llm: dict):
        if self._analysis_runner is not None:
            return self._analysis_runner
        from app.analysis.analyser import pick_retranslate, run
        from app.secrets import KeyStore
        from app.translate.remote import make_client
        from app.usage import Usage

        data_dir = self._data_dir()
        auto = ctx.auto.as_dict()

        def runner(engine, include_existing, send_images, progress, stop):
            client = make_client(engine, KeyStore(data_dir).get(engine), model=llm["models"].get(engine, ""),
                                 url=llm["kaggle_url"] if engine == "kaggle" else "")
            retranslate = pick_retranslate(ctx.rows, p.overrides, auto, include_existing)
            images = self._recent_images(p.id) if send_images else []
            return run(client, ctx.new, retranslate, ctx.terms, p.llm_notes, ctx.state.characters,
                       old_text=lambda src: auto.get(normalize(src), ""), usage=Usage(data_dir),
                       daily_limit=llm["daily_limit"], progress=progress, stop=stop, images=images)
        return runner

    LIVE_IMAGES = 3          # dialogue captures kept per game for "Gửi kèm ảnh" (memory only, never on disk)
    LIVE_IMAGE_GAP_S = 5.0   # at most one every few seconds: the last ones show different lines

    def _submit_live(self, game_id: str, job) -> None:
        if job.mode == "live_ocr":
            image = next((i for i in job.images or [] if i is not None), None)
            self._remember_live_image(game_id, image)
        self.worker.submit(job)

    def _remember_live_image(self, game_id: str, image, now: float | None = None) -> None:
        if image is None:
            return
        now = time.monotonic() if now is None else now
        if not hasattr(self, "_live_images"):
            self._live_images, self._live_image_ts = {}, {}
        if now - self._live_image_ts.get(game_id, -1e9) < self.LIVE_IMAGE_GAP_S:
            return
        buf = self._live_images.setdefault(game_id, [])
        buf.append(image)
        del buf[:-self.LIVE_IMAGES]
        self._live_image_ts[game_id] = now

    def _recent_images(self, game_id: str) -> list[bytes]:
        """The last Live dialogue captures of the game as PNG, for multimodal engines; [] when none."""
        import io

        out = []
        for image in getattr(self, "_live_images", {}).get(game_id, []):
            buf = io.BytesIO()
            image.convert("RGB").save(buf, "PNG")
            out.append(buf.getvalue())
        return out

    def open_analysis(self) -> None:
        """🔍 Phân tích game: a page of the main window for the game it shows."""
        from app.analysis import session
        from app.analysis.analyser import estimate, pick_retranslate
        from app.secrets import KeyStore
        from app.usage import Usage

        p = self._window_profile()
        data_dir = self._data_dir()
        ctx = session.gather(data_dir, p)
        llm = self._llm_settings()
        engines = session.engines(KeyStore(data_dir).get, llm["kaggle_url"])
        default = p.engine if p.engine in dict(engines) else (engines[0][0] if engines else "")
        auto = ctx.auto.as_dict()

        def retranslate_for(include: bool):
            return pick_retranslate(ctx.rows, p.overrides, auto, include)

        def chars(engine: str, include: bool) -> int:
            return estimate(ctx.new, retranslate_for(include), ctx.terms, p.llm_notes, ctx.state.characters)

        pending = session.load_pending(data_dir, p.id)
        if ctx.state.auto_error:
            self.notify(f"Lần tự phân tích trước không thành công: {ctx.state.auto_error}")
        page = self._analysis_factory(
            p.name or p.id, engines, default, ctx.new, retranslate_for, chars,
            max(0, llm["daily_limit"] - Usage(data_dir).used()), self._analysis_runner_for(p, ctx, llm),
            pending=pending, can_images=lambda e: e != "kaggle" or "/v1" in llm["kaggle_url"])
        applied = []
        page.apply_requested.connect(lambda choice: applied.append(self._apply_analysis(p, page.proposal(), choice)))

        def closed() -> None:
            if pending is not None:  # a waiting result was seen (applied or skipped): it no longer waits
                session.clear_pending(data_dir, p.id)
                self._show_analysis_notice(None)
            if pending is not None and not applied:  # skipped: do not analyse the same lines again
                from app.analysis.analyser import load_state, save_state

                st = load_state(data_dir, p.id)
                st.analysed_until = max(st.analysed_until, pending.analysed_until)
                save_state(data_dir, p.id, st)

        self._present(page, "analysis", f"🔍  Phân tích game — {p.name or p.id}", on_close=closed)

    def _apply_analysis(self, p: Profile, proposal, choice) -> dict:
        from app.analysis import session
        from app.analysis.apply import apply_proposal

        counts = apply_proposal(self._data_dir(), p.id, p, self.profiles, proposal, choice)
        session.clear_pending(self._data_dir(), p.id)
        self._show_analysis_notice(None)
        self._worker_game = None  # the worker reloads the glossary, auto translations and speakers
        self._send_set_game(p)
        self.notify(f"Đã áp dụng: {counts['terms_added']} thuật ngữ, {counts['auto_saved']} câu dịch theo ngữ cảnh.")
        return counts

    def _show_analysis_notice(self, text: str | None) -> None:
        self.window.show_analysis_notice(text)
        self.analysis_action.setVisible(bool(text))

    def maybe_auto_analyse(self) -> None:
        """"Tự phân tích khi có N câu mới": run in the background when due; the result waits for review."""
        import threading

        from app.analysis import session
        from app.analysis.analyser import estimate, pick_retranslate
        from app.secrets import KeyStore
        from app.usage import Usage

        if self._auto_running:
            return
        p = self._window_profile()
        data_dir = self._data_dir()
        if not session.auto_due(data_dir, p):
            return
        llm = self._llm_settings()
        engines = session.engines(KeyStore(data_dir).get, llm["kaggle_url"])
        if not engines:
            return
        engine = p.engine if p.engine in dict(engines) else engines[0][0]
        ctx = session.gather(data_dir, p)
        retranslate = pick_retranslate(ctx.rows, p.overrides, ctx.auto.as_dict(), False)
        need = estimate(ctx.new, retranslate, ctx.terms, p.llm_notes, ctx.state.characters)
        if need > llm["daily_limit"] - Usage(data_dir).used():
            return  # over today's limit: tried again with more lines / tomorrow
        runner = self._analysis_runner_for(p, ctx, llm)
        self._auto_running = True

        def work() -> None:
            try:
                proposal = runner(engine, False, False, lambda msg: None, threading.Event())
            except Exception:  # never a crash or a stream of messages from a background run
                proposal = None
            self.analysis_done.emit(p.id, proposal)

        threading.Thread(target=work, daemon=True).start()

    def _on_analysis_done(self, game_id: str, proposal) -> None:
        from app.analysis import session
        from app.analysis.analyser import load_state, save_state
        from app.analysis.speakers import SpeakerBook
        from app.glossary import load_common_words

        self._auto_running = False
        data_dir = self._data_dir()
        st = load_state(data_dir, game_id)
        if proposal is None or not (proposal.notes or proposal.terms or proposal.retranslations or proposal.speakers):
            # failed (bad reply / engine error / quota): no retry every minute — wait for N more lines (spec)
            st.auto_retry_after = session.new_count(data_dir, game_id, st)
            st.auto_error = (proposal.error if proposal is not None and proposal.error else
                             "Tự phân tích không thành công.")
            save_state(data_dir, game_id, st)
            return
        st.auto_retry_after, st.auto_error = 0, ""
        save_state(data_dir, game_id, st)
        session.save_pending(data_dir, game_id, proposal)
        book = SpeakerBook.load(data_dir, game_id, load_common_words())  # names: applied at once (spec)
        book.add(proposal.speakers)
        book.save()
        if proposal.characters:
            st = load_state(data_dir, game_id)
            st.characters = proposal.characters
            save_state(data_dir, game_id, st)
        p = self._window_profile()
        if p.id == game_id:  # the worker reloads the speaker list now ("applied at once")
            self._worker_game = None
            self._send_set_game(p)
        self._show_analysis_notice("🔍 Có kết quả phân tích mới — bấm để xem")

    def _send_set_game(self, p: Profile) -> None:
        if self.worker is None or self._worker_game == p.id:
            return
        user = self._user_glossary(p.id)
        glossaries = ([str(user)] if user.exists() else []) + [str(g) for g in game_glossaries()] + [str(COMMON_GLOSSARY)]
        self._set_game_job = next(self._ids)
        self.worker.submit(Job(self._set_game_job, "set_game", None, (0, 0),
                               payload={"game": p.id, "glossaries": glossaries, "overrides": dict(p.overrides),
                                        "ocr": p.ocr, "engine": p.engine, "llm": self._llm_payload(p),
                                        "auto_overrides": self._auto_overrides(p.id), "data_dir": str(self._data_dir())}))
        self._worker_game = p.id

    def _auto_overrides(self, game_id: str) -> dict[str, str]:
        from app.analysis.auto_overrides import AutoOverrides

        return AutoOverrides.load(self._data_dir(), game_id).as_dict()

    def _user_glossary(self, game_id: str) -> Path:
        return self._data_dir() / "glossary" / "games" / f"{game_id}.json"

    def stop_live(self) -> None:
        if self.live is not None:
            self.live.stop()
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
        x, y, w, h = region
        screen = screen_for_physical(x + w // 2, y + h // 2)
        return AreaOverlay(self.config.overlay, QRect(screen.geometry()), screen.devicePixelRatio())

    # ---- corrections ------------------------------------------------------------------------------
    def edit_last(self) -> None:
        live_on = self.live is not None and self.live.running
        segments = self.live.shown_segments() if live_on else []
        segments = segments or self._last_segments
        if not [s for s in segments if s.kind == "text" and s.translation]:
            self.notify("Chưa có bản dịch nào để sửa.")
            return
        p_now = self._live_profile() if live_on else self._profile()
        dialog = self._dialog_factory(segments, known=self._known_terms(p_now.id))
        self._present(dialog, "correct", "✏  Sửa bản dịch", lambda: self._apply_corrections(dialog, live_on))

    def _apply_corrections(self, dialog, live_on: bool) -> None:
        fixes, terms = dialog.corrections(), dialog.parsed_terms()
        if not fixes and not terms:
            return
        p = self._live_profile() if live_on else self._profile()
        for f in fixes:
            p.overrides[normalize(f.source)] = f.corrected
        self.profiles.save(p)
        if terms:
            self._save_terms(p.id, terms)
        self.worker.submit(Job(next(self._ids), "correct", None, (0, 0), payload={
            "corrections": [[f.source, f.machine, f.corrected] for f in fixes],
            "terms": [[src, target] for src, target in terms]}))
        fixed = {f.source: f.corrected for f in fixes}
        if live_on:
            for src, text in fixed.items():
                self.live.apply_correction(src, text)
        if fixed and self._last_segments:
            self._last_segments = [replace_translation(s, fixed) for s in self._last_segments]
            if self.region_overlay is not None and self.region_overlay.isVisible():
                self.region_overlay.show_segments(self._last_segments, self.config.overlay.show_source)
                self._present_region()

    def edit_terms(self) -> None:
        """Cài đặt → Thuật ngữ: the game's own terms, saved to its glossary file and applied at once."""
        from app.text.term_edit import parse

        live_on = self.live is not None and self.live.running
        p = self._live_profile() if live_on else self._profile()
        path = self._user_glossary(p.id)
        rows: list = []
        if path.exists():
            try:
                parsed = parse(path.read_text(encoding="utf-8"))
            except OSError:
                parsed = None
            if parsed is None:  # keep the broken file for the user, start a new one
                try:
                    os.replace(path, path.with_name(path.name + ".bad"))
                except OSError:
                    pass
                self.notify(f"File thuật ngữ hỏng, đã đổi tên thành {path.name}.bad.")
            else:
                rows = parsed
        from app.analysis.auto_overrides import AutoOverrides
        from app.analysis.speakers import SpeakerBook
        from app.glossary import load_common_words

        speakers = sorted(SpeakerBook.load(self._data_dir(), p.id, load_common_words()).known())
        dialog = self._terms_factory(rows, p.name or p.id, speakers=speakers,
                                     auto_count=len(AutoOverrides.load(self._data_dir(), p.id)))
        before = list(rows)
        self._present(dialog, "terms", f"📖  Thuật ngữ — {p.name or p.id}",
                      lambda: self._save_term_rows(dialog, p, path, before))

    def _save_term_rows(self, dialog, p: Profile, path: Path, before: list | None = None) -> None:
        from app.analysis.apply import terms_changed
        from app.analysis.auto_overrides import AutoOverrides
        from app.analysis.speakers import SpeakerBook
        from app.glossary import load_common_words

        auto = AutoOverrides.load(self._data_dir(), p.id)
        changed = terms_changed(before or [], dialog.rows())
        dropped = auto.remove_with_terms(changed) if changed else 0  # a term changed: its context translations go
        if getattr(dialog, "clear_auto", lambda: False)():
            auto.clear()
            dropped = 1
        if dropped:
            auto.save()
        removed = getattr(dialog, "removed_speakers", lambda: [])()
        if removed:
            book = SpeakerBook.load(self._data_dir(), p.id, load_common_words())
            for name in removed:
                book.remove(name)
            book.save()
        from app.text.term_edit import dump

        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(dump(dialog.rows()), ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        if self._worker_game == p.id:  # reload the game's glossaries in the worker
            self._worker_game = None
            self._send_set_game(p)
        self.refresh_window()

    def _known_terms(self, game_id: str) -> set[str]:
        """Terms already in the game's own glossary (not suggested again in the correction window)."""
        import json

        try:
            data = json.loads(self._user_glossary(game_id).read_text(encoding="utf-8"))
            return {e["source"] for e in data.get("entries", []) if isinstance(e, dict) and isinstance(e.get("source"), str)}
        except (OSError, ValueError, AttributeError):
            return set()

    def _save_terms(self, game_id: str, terms: list[tuple[str, str | None]]) -> None:
        import json

        path = self._user_glossary(game_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError:
            data = {"entries": []}
        except ValueError:
            data = None
        if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
            if path.exists():  # keep the broken file for the user instead of overwriting their terms
                try:
                    os.replace(path, path.with_name(path.name + ".bad"))
                except OSError:
                    pass
            data = {"entries": []}
        for src, target in terms:
            entry = {"source": src, "type": "map" if target else "keep", "case_sensitive": True}
            if target:
                entry["target"] = target
            data["entries"].append(entry)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def replace_translation(seg, fixed: dict[str, str]):
    """A one-shot segment after the user corrected some of its sentences (whole-segment match)."""
    if seg.kind != "text" or seg.source not in fixed:
        return seg
    return type(seg)(seg.kind, seg.source, fixed[seg.source], seg.box)


def self_test(model_dir: Path | None = None) -> int:
    """Packaging check: every heavy runtime import must resolve inside the frozen app; with a model
    directory, also load it and translate one sentence (AutoTokenizer imports modules lazily)."""
    import ctranslate2  # noqa: F401
    import mss  # noqa: F401
    from transformers import MarianTokenizer, MBartTokenizerFast  # noqa: F401

    from app.ocr.windows_ocr import language_available

    Glossary.load(*game_glossaries(), COMMON_GLOSSARY)
    app_icon()
    sample = ""
    if model_dir is not None:
        from app.translate.ct2 import Ct2Translator

        sample = ", sample: " + Ct2Translator(model_dir).translate(["Good morning."])[0]
    from app.ocr import engines

    print(f"OK (ctranslate2 {ctranslate2.__version__}, english ocr: {language_available('en')}, "
          f"rapidocr: {engines.available('rapid')}, build {BUILD_SHA[:7]}{sample})")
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
    tray = TrayApp(config)
    server = single_instance.listen(name, tray.show_window)  # noqa: F841 (kept alive until exit)
    tray.start()
    return app.exec()
