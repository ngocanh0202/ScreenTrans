import json

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QCloseEvent, QIcon, QWheelEvent
from PySide6.QtWidgets import QApplication, QLabel

from app.gui import theme
from app.gui.main_window import MainWindow, MainWindowState
from app.gui.settings_dialog import SettingsValues
from app.gui.settings_page import SettingsPage

BASE = MainWindowState(status="Sẵn sàng", live_running=False, live_scope="region", text_scale=1.25,
                       region_hotkey="Ctrl+Alt+T", fullscreen_hotkey="Ctrl+Alt+F", live_hotkey="Ctrl+Alt+L")
OCR_OPTIONS = [("windows", "Windows OCR", True), ("rapid", "RapidOCR", True)]


def _window(qtbot, state=BASE, data_dir=None):
    window = MainWindow(QIcon(), OCR_OPTIONS, data_dir=data_dir)
    qtbot.addWidget(window)
    window.render(state)
    return window


def _wheel_down(widget):
    pos = QPointF(widget.rect().center())
    event = QWheelEvent(pos, QPointF(widget.mapToGlobal(pos.toPoint())), QPoint(0, 0), QPoint(0, -120),
                        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)


def _keys(qtbot):
    """The keys of an online translator in the smallest window: the group is longer than that."""
    window = _window(qtbot)
    page = SettingsPage(SettingsValues(1.0, daily_limit=50_000), "Lantern Road")
    window.set_page("settings", page)
    window.show_page("settings")
    window.resize(900, 600)
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    page.show_group("keys")
    scroll = page.stack.currentWidget().verticalScrollBar()
    qtbot.waitUntil(lambda: scroll.maximum() > 0)
    return page, scroll


def test_wheel_over_settings_spinbox_scrolls_without_changing_its_value(qtbot):
    page, scroll = _keys(qtbot)
    page.limit.setFocus()
    qtbot.waitUntil(page.limit.hasFocus)
    scroll.setValue(0)

    _wheel_down(page.limit)

    assert page.limit.value() == 50_000
    assert scroll.value() > 0


def test_wheel_over_editable_combo_scrolls_without_changing_the_model(qtbot):
    page, scroll = _keys(qtbot)
    page.model.setFocus()
    qtbot.waitUntil(page.model.lineEdit().hasFocus)
    before = page.model.currentText()
    scroll.setValue(0)

    _wheel_down(page.model.lineEdit())

    assert page.model.currentText() == before
    assert scroll.value() > 0


def test_close_and_minimize_hide_without_destroying(qtbot):
    window = _window(qtbot)
    window.show()
    qtbot.waitUntil(window.isVisible)

    close_event = QCloseEvent()
    window.closeEvent(close_event)

    assert not close_event.isAccepted()
    assert not window.isVisible()
    assert window.render is not None

    window.showNormal()
    qtbot.waitUntil(window.isVisible)
    window.showMinimized()  # minimize goes to the floating "T" button too (spec 2026-11-22: X / minimize hide)
    qtbot.waitUntil(lambda: not window.isVisible())
    qtbot.wait(200)
    assert not window.isVisible()  # stays hidden (Windows used to show it again)
    window.bring_up()  # what show_window does
    qtbot.waitUntil(window.isVisible)
    assert not window.isMinimized()



# ---- the menu --------------------------------------------------------------------------------------------------
def _highlighted(window):
    return [i for i, button in window.nav.buttons.items() if button.isChecked()]


def test_the_menu_has_the_shared_entries(qtbot):
    window = _window(qtbot)
    assert [(i, b.text()) for i, b in window.nav.buttons.items()] == theme.NAV
    assert window.current_page() == "home" and _highlighted(window) == ["home"]


def test_a_menu_entry_with_a_page_shows_it(qtbot):
    window = _window(qtbot)
    history = QLabel("history")
    window.set_page("history", history)
    asked = []
    window.page_requested.connect(asked.append)
    window.nav.buttons["history"].click()
    assert window.stack.currentWidget() is history and asked == ["history"]
    assert window.current_page() == "history" and _highlighted(window) == ["history"]
    newer = QLabel("newer")
    window.set_page("history", newer)  # replaced while it is shown
    assert window.stack.currentWidget() is newer
    window.show_page("home")
    assert window.stack.currentWidget() is window.home and _highlighted(window) == ["home"]


class _Typed(QLabel):
    """A page with something typed on it that asks before it is left."""
    ASKS_WHEN_LEFT = True

    def __init__(self):
        super().__init__("typed")
        self.typed, self.asked = True, []

    def unsaved(self):
        return self.typed

    def leave_for(self, go):
        self.asked.append(go) if self.typed else go()


def test_a_page_with_something_typed_is_left_only_after_its_question(qtbot):
    window = _window(qtbot)
    page, done, requested = _Typed(), [], []
    window.set_page("terms", page)
    window.show_page("terms")
    window.page_requested.connect(requested.append)
    window.nav.buttons["terms"].click()  # already there: nothing to ask
    assert page.asked == [] and requested == ["terms"]
    window.show_page("home", lambda: done.append(window.current_page()))
    assert window.current_page() == "terms" and _highlighted(window) == ["terms"]
    assert requested == ["terms"] and done == []
    assert window.isVisible()  # it was asked for from the tray or a hotkey: the question is seen
    page.asked.pop()()  # answered: leave it
    assert window.current_page() == "home" and requested == ["terms", "home"] and done == ["home"]
    page.typed = False
    window.show_page("terms")
    window.nav.buttons["home"].click()
    assert window.current_page() == "home" and page.asked == []


def test_tab_goes_through_the_menu_and_enter_opens_the_page(qtbot):
    window = _window(qtbot)
    window.set_page("history", QLabel("history"))
    window.show()
    window.activateWindow()
    window.nav.buttons["home"].setFocus()
    qtbot.waitUntil(window.nav.buttons["home"].hasFocus)
    qtbot.keyClick(window.nav.buttons["home"], Qt.Key_Tab)
    assert window.nav.buttons["history"].hasFocus()
    qtbot.keyClick(window.nav.buttons["history"], Qt.Key_Return)
    assert window.current_page() == "history"


def test_escape_goes_back_to_the_home_page(qtbot):
    window = _window(qtbot)
    window.set_page("history", QLabel("history"))
    window.show()
    window.show_page("history")
    window.nav.buttons["history"].setFocus()
    qtbot.keyClick(window.nav.buttons["history"], Qt.Key_Escape)
    assert window.current_page() == "home" and window.isVisible()
    qtbot.keyClick(window.nav.buttons["history"], Qt.Key_Escape)
    assert window.current_page() == "home" and window.isVisible()


# ---- the size of the window -------------------------------------------------------------------------------------
def _screen(monkeypatch, width, height, left=0, top=0):
    area = QRect(left, top, width, height)
    monkeypatch.setattr(MainWindow, "_available", lambda self: area)
    return area


def _saved(folder, value):
    (folder / "settings.json").write_text(json.dumps({"text_scale": 1.25, "window_size": value}), encoding="utf-8")


def test_the_first_size_and_the_smallest_size(qtbot, tmp_path, monkeypatch):
    _screen(monkeypatch, 1920, 1040)
    window = _window(qtbot, data_dir=tmp_path)
    window.show()
    assert window.size() == QSize(1120, 720)
    assert window.minimumSize() == QSize(900, 600) and window.maximumWidth() > 1920
    window.hide()
    assert not (tmp_path / "settings.json").exists()  # nothing was resized: nothing to remember


def test_the_size_is_remembered_next_to_the_other_settings(qtbot, tmp_path, monkeypatch):
    _screen(monkeypatch, 1920, 1040)
    (tmp_path / "settings.json").write_text(json.dumps({"text_scale": 1.25}), encoding="utf-8")
    window = _window(qtbot, data_dir=tmp_path)
    window.show()
    window.resize(1000, 650)
    window.close()
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8")) == {
        "text_scale": 1.25, "window_size": [1000, 650]}
    again = _window(qtbot, data_dir=tmp_path)
    again.show()
    assert again.size() == QSize(1000, 650)


def test_a_maximised_window_keeps_its_state_and_saves_its_normal_size(qtbot, tmp_path, monkeypatch):
    _screen(monkeypatch, 1920, 1040)
    window = _window(qtbot, data_dir=tmp_path)
    window.show()
    window.resize(1000, 650)
    window.showMaximized()
    qtbot.waitUntil(window.isMaximized)
    window.bring_up()  # used to go through showNormal
    assert window.isMaximized()
    window.hide()
    assert window.load_window_size() == QSize(1000, 650)
    window.bring_up()
    assert window.isVisible() and window.isMaximized()


@pytest.mark.parametrize("value", [None, "1000x650", [], [1000], [1000, 650, 1], [True, 650], [1000.5, 650], ["1000", 650],
                                   [0, 0], [-1000, 650], [10 ** 9, 650], {"width": 1000}])
def test_a_broken_saved_size_is_ignored(qtbot, tmp_path, monkeypatch, value):
    _screen(monkeypatch, 1920, 1040)
    _saved(tmp_path, value)
    window = _window(qtbot, data_dir=tmp_path)
    window.show()
    assert window.size() == QSize(1120, 720)


def test_a_broken_settings_file_is_left_for_the_user(qtbot, tmp_path, monkeypatch):
    _screen(monkeypatch, 1920, 1040)
    (tmp_path / "settings.json").write_text('{"text_scale": 1.25,', encoding="utf-8")
    window = _window(qtbot, data_dir=tmp_path)
    window.show()
    window.resize(1000, 650)
    window.hide()
    assert (tmp_path / "settings.json").read_text(encoding="utf-8") == '{"text_scale": 1.25,'


def test_a_saved_size_is_pulled_into_a_smaller_screen(qtbot, tmp_path, monkeypatch):
    _screen(monkeypatch, 1280, 680)
    _saved(tmp_path, [1800, 1000])
    window = _window(qtbot, data_dir=tmp_path)
    window.show()
    assert QRect(0, 0, 1280, 680).contains(window.frameGeometry())
    window.hide()
    assert window.load_window_size() == QSize(1800, 1000)  # the big screen may come back


def test_a_screen_smaller_than_the_smallest_size(qtbot, tmp_path, monkeypatch):
    _screen(monkeypatch, 853, 440)  # 1280 x 720 at 150 %, with the task bar
    window = _window(qtbot, data_dir=tmp_path)
    window.show()
    assert QRect(0, 0, 853, 440).contains(window.frameGeometry())


@pytest.mark.parametrize("left, top, width, height", [
    (0, 0, 1366, 728),        # undocked, or a lower resolution
    (-1920, 0, 1920, 1040),   # a second monitor on the left
    (0, 48, 1920, 1032),      # the task bar at the top
    (62, 0, 1858, 1080),      # the task bar on the left
])
@pytest.mark.parametrize("place", [(1900, 500), (-4000, -900), (0, 0)])
def test_a_window_outside_the_screen_comes_back(qtbot, monkeypatch, place, left, top, width, height):
    _screen(monkeypatch, 2560, 1400)
    window = _window(qtbot)
    window.bring_up()
    window.move(*place)
    window.hide()
    area = _screen(monkeypatch, width, height, left, top)
    window.bring_up()
    assert area.contains(window.frameGeometry())
    assert window.size() == QSize(1120, 720)


def test_a_window_inside_the_screen_stays_where_it_is(qtbot, monkeypatch):
    _screen(monkeypatch, 1920, 1040, left=-1920)
    window = _window(qtbot)
    window.bring_up()
    window.move(-1800, 90)
    window.hide()
    window.bring_up()
    assert window.pos() == QPoint(-1800, 90)


def test_a_window_that_only_overhangs_by_its_borders_keeps_its_place(qtbot, monkeypatch):
    _screen(monkeypatch, 1920, 1040)
    window = _window(qtbot)
    window.bring_up()
    borders = window.frameGeometry().size() - window.size()
    window.resize(QSize(974, 1047) - borders)  # half of the screen with the invisible borders of Windows
    window.move(-5, 0)
    window.hide()
    window.bring_up()
    assert window.frameGeometry() == QRect(-5, 0, 974, 1047)


def test_a_window_too_large_for_the_screen_shrinks_without_being_centred(qtbot, monkeypatch):
    _screen(monkeypatch, 2560, 1400)
    window = _window(qtbot)
    window.bring_up()
    window.resize(1000, 1200)
    window.move(100, 50)
    window.hide()
    area = _screen(monkeypatch, 1920, 1040)
    window.bring_up()
    assert area.contains(window.frameGeometry())
    assert window.frameGeometry().left() == 100


def test_the_place_survives_windows_ending_the_snap_on_show(qtbot, monkeypatch):
    """Showing a snapped window, Windows puts it back where it was before the snap."""
    _screen(monkeypatch, 1920, 1040)
    window = _window(qtbot)
    window.bring_up()
    window.setGeometry(0, 40, 958, 1000)
    window.hide()
    show = MainWindow.show

    def unsnapped(self):
        show(self)
        self.windowHandle().setGeometry(400, 200, 1120, 720)

    monkeypatch.setattr(MainWindow, "show", unsnapped)
    window.bring_up()
    assert window.geometry() == QRect(0, 40, 958, 1000)


def test_a_maximised_window_is_still_maximised_after_a_hide(qtbot, monkeypatch):
    _screen(monkeypatch, 1920, 1040)
    window = _window(qtbot)
    window.bring_up()
    window.showMaximized()
    qtbot.waitUntil(window.isMaximized)
    before = window.geometry()
    window.hide()
    window.bring_up()
    assert window.isMaximized() and window.geometry() == before


def test_a_size_that_could_not_be_written_is_tried_again(qtbot, tmp_path, monkeypatch):
    _screen(monkeypatch, 1920, 1040)
    window = _window(qtbot, data_dir=tmp_path)
    window.show()
    window.resize(1000, 650)

    def refused(*args):
        raise OSError("disk full")

    with monkeypatch.context() as broken:
        broken.setattr("app.gui.main_window.save_settings", refused)
        window.hide()
    window.show()
    window.hide()
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["window_size"] == [1000, 650]
