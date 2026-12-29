"""Desktop main window: a side menu (theme.NAV) and the page it shows, over TrayApp's real state.

A menu entry either has a page of its own (set_page) or is opened by TrayApp (page_requested). The app has one
window: dialogs open as child pages inside it (push_page), never as windows stacked on top of each other.
"""
import json
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QComboBox, QHBoxLayout, QLineEdit, QMainWindow,
                               QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from app.config import Overlay as OverlayCfg
from app.gui.home_page import HomePage, MainWindowState
from app.gui.icons import outline_icon
from app.gui.settings_dialog import FILE as SETTINGS_FILE, save_settings
from app.gui.theme import FONT, FONT_POINTS, NAV, SPACE
from app.gui.widgets import ElidedLabel, NavRail, PageArea, stylesheet
from app.gui.win32 import exclude_from_capture

FIRST_SIZE = QSize(1120, 720)  # logical pixels, like every size here: Qt applies the screen's scaling
SMALLEST_SIZE = QSize(900, 600)
LARGEST_SIDE = 16384  # a saved side above this is a broken file, not a screen
OVERHANG = 8  # the invisible borders of a snapped window may reach this far outside the screen
EXCLUDED = "captureExcluded"  # on a list, menu or tooltip that was shown: whether Windows keeps it out of captures


HOME_SIGNALS = ("select_source", "use_source", "refresh_sources", "translate_selected", "toggle_live",
                "select_live_region", "retry", "open_entry", "translator_chosen", "live_scope_changed", "ocr_changed",
                "style_changed", "scale_changed")


class MainWindow(QMainWindow):
    # HOME_SIGNALS: what the home page asks for (see HomePage), passed on
    select_source = Signal()
    use_source = Signal(object)
    refresh_sources = Signal()
    translate_selected = Signal()
    toggle_live = Signal()
    select_live_region = Signal()
    retry = Signal()
    open_entry = Signal(object)
    translator_chosen = Signal(str, str)
    live_scope_changed = Signal(str)
    ocr_changed = Signal(str, str)
    style_changed = Signal(str)
    scale_changed = Signal(float)

    visibilityChanged = Signal(bool)
    page_requested = Signal(str)      # a menu entry (theme.NAV id) was chosen: fill its page, or open it

    def __init__(self, icon: QIcon, ocr_options: list[tuple[str, str, bool]], parent=None,
                 data_dir: Path | None = None, overlay: OverlayCfg | None = None):
        super().__init__(parent)
        self._visible = False
        self.setWindowTitle("ScreenTrans")
        self.setWindowIcon(icon)
        self.setFont(QFont(FONT, FONT_POINTS))
        self._data_dir = data_dir                # where settings.json keeps the window's size; None: not kept
        self.setMinimumSize(SMALLEST_SIZE)
        self.resize((self.load_window_size() or FIRST_SIZE).expandedTo(SMALLEST_SIZE))
        self._known_size = self.size()           # the size the user did not choose just now
        self._placed = False
        self._place = self.geometry()            # where the last show put it

        self._pages: list[QWidget] = []          # open child pages, the top one shown; [] = the menu's page
        self._tabs: dict[str, QWidget] = {}      # menu entry -> its own page
        self._current = "home"
        self.nav = NavRail(NAV)
        self.nav.selected.connect(self.show_page)
        self.stack = QStackedWidget()
        frame = QWidget()
        columns = QHBoxLayout(frame)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        columns.addWidget(self.nav)
        columns.addWidget(self.stack, 1)
        self.setCentralWidget(frame)
        self.home = HomePage(ocr_options, overlay)
        for name in HOME_SIGNALS:
            getattr(self.home, name).connect(getattr(self, name))
        self.set_page("home", self.home)
        self._show_top()
        self.setStyleSheet(stylesheet())
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, watched, event):
        """Wheel over a value control scrolls its page instead of silently changing the setting. The lists, menus and
        tooltips of this window are windows of their own: like this one they stay out of what is captured."""
        kind = event.type()
        if kind == QEvent.Show and isinstance(watched, QWidget) and watched.isWindow() and self._owns(watched):
            # kept as a Qt property: Python's object for a list that Qt made does not last as long as the list
            watched.setProperty(EXCLUDED, exclude_from_capture(int(watched.winId())))
        if kind != QEvent.KeyPress and kind != QEvent.Wheel:  # every event of the app comes through here
            return False
        if (kind == QEvent.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter)
                and isinstance(watched, QPushButton) and self.isAncestorOf(watched) and watched.isEnabled()):
            if not event.isAutoRepeat():
                watched.click()
            return True
        if kind == QEvent.Wheel:
            control = watched
            if isinstance(watched, QLineEdit):
                control = watched.parentWidget()  # editable combo / spin box: their line edit receives the wheel
            if isinstance(control, (QComboBox, QAbstractSpinBox)) and self.isAncestorOf(control):
                area = control.parentWidget()
                while area is not None and not isinstance(area, QScrollArea):
                    area = area.parentWidget()
                if area is not None:
                    QApplication.sendEvent(area.viewport(), event)
                    return True
        return False

    def _owns(self, window: QWidget) -> bool:
        """Not the T button or the tray's menu. Only this window has tooltips; on Windows Qt gives them no parent."""
        if window.windowType() == Qt.ToolTip:
            return True
        parent = window.parentWidget()
        while parent is not None and parent is not self:
            parent = parent.parentWidget()
        return parent is not None

    def showEvent(self, event) -> None:
        self.capture_excluded = exclude_from_capture(int(self.winId()))
        if not event.spontaneous():
            self._fit_to_screen()
            self._place = self.geometry()
        if not self._visible:
            self._visible = True
            self.visibilityChanged.emit(True)

    def hideEvent(self, event) -> None:
        if self._visible:
            self._visible = False
            self.save_window_size()
            self.visibilityChanged.emit(False)

    def closeEvent(self, event) -> None:
        """Closing the control surface leaves the tray app, Live and hotkeys running."""
        event.ignore()
        self.hide()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and self.isMinimized():
            # minimize hides to the floating "T" button / tray, like X (spec 2026-11-22); bring_up() shows it
            # again. Hidden after Windows has finished minimizing: hidden during it, Windows showed it again
            QTimer.singleShot(0, self._hide_if_minimized)

    def _hide_if_minimized(self) -> None:
        if self.isMinimized():
            self.hide()

    def keyPressEvent(self, event) -> None:
        """Esc closes the open child page also while the focus is on the menu (inside the page it does so itself)."""
        if event.key() == Qt.Key_Escape and self._pages:
            self._pages[-1].page.reject()
        else:
            super().keyPressEvent(event)

    def bring_up(self) -> None:
        """Show the window in front, as large as it was: a maximised one stays maximised."""
        hidden = not self.isVisible()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        if hidden and not (self.isMaximized() or self.isFullScreen()):
            # Windows shows a snapped window where it was before the snap. Through the handle: the widget still
            # believes it is in its place, and would do nothing
            self.windowHandle().setGeometry(self._place)
        self.raise_()
        self.activateWindow()

    # ---- size: remembered in settings.json, always inside the screen ---------------------------------------
    def load_window_size(self) -> QSize | None:
        """The size the user left the window at; None when there is none, or it makes no sense."""
        saved = (self._settings() or {}).get("window_size")
        if (isinstance(saved, list) and len(saved) == 2
                and all(type(side) is int and 0 < side <= LARGEST_SIDE for side in saved)):
            return QSize(*saved)
        return None

    def save_window_size(self) -> None:
        """Keep a size the user chose. Of a maximised window this is the size it goes back to."""
        if self.isMaximized() or self.isMinimized() or self.isFullScreen():
            size = self.normalGeometry().size()
        else:
            size = self.size()
        if self._data_dir is None or size.isEmpty() or size == self._known_size:
            return
        settings = self._settings()
        if settings is None:  # unreadable now: the user may still repair it
            return
        try:
            save_settings(self._data_dir, {**settings, "window_size": [size.width(), size.height()]})
        except OSError:
            return  # only a size: not worth a message, the next hide tries again
        self._known_size = size

    def _settings(self) -> dict | None:
        """settings.json; {} when there is none yet, None when it cannot be read."""
        if self._data_dir is None:
            return {}
        try:
            data = json.loads((Path(self._data_dir) / SETTINGS_FILE).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _available(self) -> QRect:
        """The screen without its task bar, in logical pixels."""
        return self.screen().availableGeometry()

    def _fit_to_screen(self) -> None:
        """The screen can be smaller than last time, elsewhere, or (small laptop, 150 %) below the smallest size."""
        if self.isMaximized() or self.isFullScreen():
            return
        area = self._available()
        frame = self.frameGeometry()
        room = area.size() - (frame.size() - self.size())
        self.setMinimumSize(SMALLEST_SIZE.boundedTo(room))
        if self._placed and area.adjusted(-OVERHANG, -OVERHANG, OVERHANG, OVERHANG).contains(frame):
            return
        if self.width() > room.width() or self.height() > room.height():
            self.resize(self.size().boundedTo(room))
            self._known_size = self.size()  # not the user's choice: the larger size stays saved
            frame.setSize(frame.size().boundedTo(area.size()))
        if not self._placed:
            frame.moveCenter(area.center())
        self.move(max(area.left(), min(frame.left(), area.right() + 1 - frame.width())),
                  max(area.top(), min(frame.top(), area.bottom() + 1 - frame.height())))
        self._placed = True

    def render(self, state: MainWindowState) -> None:
        self.home.render(state)

    # ---- the menu and its pages ----------------------------------------------------------------------------
    def set_page(self, page: str, widget: QWidget) -> None:
        """Give a menu entry its own page (instead of the one it had)."""
        old = self._tabs.get(page)
        self._tabs[page] = widget
        self.stack.addWidget(widget)
        if old is not None:
            self._show_top()
            self.stack.removeWidget(old)
            old.deleteLater()

    def current_page(self) -> str:
        """The menu entry that is highlighted: the open child page's, else the one of the page below it."""
        for container in reversed(self._pages):
            if container.property("page_key") in self.nav.buttons:
                return container.property("page_key")
        return self._current

    def show_page(self, page: str) -> None:
        """What a click on the menu does: child pages close like Hủy, then the page is shown or asked for. Nothing
        else happens when that page is already open as a child page, or a child page refuses to close."""
        if page not in self.nav.buttons:
            raise ValueError(f"Unknown page: {page}")
        while self._pages:
            top = self._pages[-1]
            if top.property("page_key") == page:
                return
            top.page.reject()
            if top in self._pages:  # e.g. a model is being downloaded
                return
        if page in self._tabs:
            self._current = page
        self._show_top()
        self.page_requested.emit(page)

    def _show_top(self) -> None:
        self.stack.setCurrentWidget(self._pages[-1] if self._pages else self._tabs[self._current])
        self.nav.set_current(self.current_page())

    # ---- child pages: one window, no stacked dialogs -------------------------------------------------------
    def push_page(self, page: QWidget, key: str, title: str, on_finished: Callable[[int], None]) -> None:
        """Show `page` (a QDialog) inside this window with a ← Quay lại header. Its accept/reject (Save, Cancel,
        Đóng, Esc, ←) closes the page and calls on_finished(result). A page with the same key already open is
        brought back instead of a second copy."""
        for open_page in self._pages:
            if open_page.property("page_key") == key:
                page.deleteLater()
                self.bring_up()
                return
        page.setWindowFlags(Qt.Widget)  # a QDialog drawn inside the window, not a window of its own
        container = QWidget()
        container.setObjectName("page")
        container.setProperty("page_key", key)
        box = QVBoxLayout(container)
        box.setContentsMargins(SPACE["l"], SPACE["m"], SPACE["l"], SPACE["m"])
        box.setSpacing(SPACE["s"])
        header = QHBoxLayout()
        back = QPushButton("Quay lại")
        back.setIcon(outline_icon("arrow_back"))
        back.setObjectName("back")
        back.clicked.connect(page.reject)
        heading = ElidedLabel(title)
        heading.setObjectName("section")
        header.addWidget(back)
        header.addWidget(heading, 1)
        box.addLayout(header)
        area = PageArea(page)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)  # some dialogs are wider than the smallest window
        box.addWidget(area, 1)
        container.page = page
        page.finished.connect(lambda result, c=container: self._page_finished(c, result, on_finished))
        self._pages.append(container)
        self.stack.addWidget(container)
        self._show_top()
        self.bring_up()

    def pages(self) -> list[QWidget]:
        """The dialogs shown as pages, bottom to top (for tests and the tray)."""
        return [c.page for c in self._pages]

    def child_page(self, key: str) -> QWidget | None:
        """The open child page with this key, None when there is none."""
        return next((c.page for c in self._pages if c.property("page_key") == key), None)

    def _page_finished(self, container: QWidget, result: int, on_finished: Callable[[int], None]) -> None:
        if container in self._pages:
            self._pages.remove(container)
            self.stack.removeWidget(container)
            container.deleteLater()
        self._show_top()
        on_finished(result)

    def show_update(self, text: str | None) -> None:
        """Update button lives in Settings now; kept for caller compatibility."""
        return
