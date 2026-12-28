import json

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QCloseEvent, QIcon, QWheelEvent
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QScrollArea, QVBoxLayout

from app.gui import theme
from app.gui.main_window import MainWindow, MainWindowState
from app.gui.settings_dialog import SettingsDialog, SettingsValues

BASE = MainWindowState(status="Sẵn sàng", game="Lantern Road", live_running=False, live_scope="region", text_scale=1.25,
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


def test_wheel_over_settings_spinbox_scrolls_without_changing_its_value(qtbot):
    window = _window(qtbot)
    page = SettingsDialog(SettingsValues(text_scale=1.0, hotkeys={}, ocr="windows",
                                         key_provider="gemini", daily_limit=50_000))  # a cloud engine: the limit is on
    qtbot.addWidget(page)
    window.push_page(page, "settings", "Cài đặt", lambda _: None)
    scroll = next(w for w in window.stack.currentWidget().findChildren(QScrollArea))
    qtbot.waitUntil(lambda: scroll.verticalScrollBar().maximum() > 0)
    page.limit.setFocus()
    qtbot.waitUntil(page.limit.hasFocus)

    _wheel_down(page.limit)

    assert page.limit.value() == 50_000
    assert scroll.verticalScrollBar().value() > 0


def test_wheel_over_editable_combo_scrolls_without_changing_the_model(qtbot):
    window = _window(qtbot)
    page = SettingsDialog(SettingsValues(text_scale=1.0, hotkeys={}, ocr="windows",
                                         key_provider="gemini"))
    qtbot.addWidget(page)
    window.push_page(page, "settings", "Cài đặt", lambda _: None)
    scroll = next(w for w in window.stack.currentWidget().findChildren(QScrollArea))
    qtbot.waitUntil(lambda: scroll.verticalScrollBar().maximum() > 0)
    page.model_combo.setFocus()
    qtbot.waitUntil(page.model_combo.lineEdit().hasFocus)
    before = page.llm_model.text()

    _wheel_down(page.model_combo.lineEdit())

    assert page.llm_model.text() == before
    assert scroll.verticalScrollBar().value() > 0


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



# ---- one window: dialogs open as pages inside it ----------------------------------------------------------
def _dialog():
    d = QDialog()
    QVBoxLayout(d).addWidget(QLabel("page body"))
    return d


def test_a_page_opens_inside_the_window_and_back_closes_it(qtbot):
    window = _window(qtbot)
    window.show()
    results = []
    page = _dialog()
    window.push_page(page, "settings", "⚙  Cài đặt", results.append)
    assert window.pages() == [page] and not page.isWindow()  # drawn inside, not a window of its own
    assert window.stack.currentWidget() is not window.home
    back = next(b for b in window.stack.currentWidget().findChildren(QPushButton) if b.objectName() == "back")
    back.click()
    assert results == [0] and window.pages() == []
    assert window.stack.currentWidget() is window.home and window.isVisible()


def test_pages_stack_and_the_same_page_is_never_opened_twice(qtbot):
    window = _window(qtbot)
    window.show()
    done = []
    settings, again, models = _dialog(), _dialog(), _dialog()
    window.push_page(settings, "settings", "Cài đặt", lambda r: done.append(("settings", r)))
    window.push_page(again, "settings", "Cài đặt", lambda r: done.append(("again", r)))
    assert window.pages() == [settings]
    window.push_page(models, "models", "Model", lambda r: done.append(("models", r)))
    assert window.pages() == [settings, models]
    models.accept()
    assert done == [("models", 1)] and window.pages() == [settings]
    assert window.stack.currentWidget().page is settings  # back to the page below
    settings.accept()
    assert done == [("models", 1), ("settings", 1)] and window.stack.currentWidget() is window.home


def test_a_page_opened_while_hidden_leaves_the_window_visible(qtbot):
    window = _window(qtbot)
    assert not window.isVisible()  # e.g. Ctrl+Alt+E while the game is in front
    page = _dialog()
    window.push_page(page, "correct", "Sửa bản dịch", lambda r: None)
    assert window.isVisible()
    page.reject()
    assert window.isVisible() and window.stack.currentWidget() is window.home


def test_a_wide_page_never_widens_the_window(qtbot, monkeypatch):
    monkeypatch.setattr(MainWindow, "_available", lambda self: QRect(0, 0, 1920, 1040))
    window = _window(qtbot)
    window.show()
    before = window.size()
    page = _dialog()
    page.setMinimumWidth(before.width() + 200)
    window.push_page(page, "terms", "Thuật ngữ " * 60, lambda r: None)
    assert window.size() == before  # the page scrolls inside it
    page.reject()
    assert window.size() == before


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


def test_a_menu_entry_without_a_page_asks_its_owner_to_open_it(qtbot):
    window = _window(qtbot)
    opened = []

    def open_it(page):
        dialog = _dialog()
        opened.append(dialog)
        window.push_page(dialog, page, page, lambda r: None)

    window.page_requested.connect(lambda page: open_it(page) if page != "home" else None)
    window.nav.buttons["terms"].click()
    assert window.pages() == opened and window.current_page() == "terms" and _highlighted(window) == ["terms"]
    window.nav.buttons["terms"].click()  # already open: what the user typed there is not thrown away
    assert len(opened) == 1 and window.pages() == opened
    opened[0].reject()
    assert window.current_page() == "home" and _highlighted(window) == ["home"]


def test_choosing_a_menu_entry_closes_the_open_pages_like_cancel(qtbot):
    window = _window(qtbot)
    results = []
    window.push_page(_dialog(), "settings", "Cài đặt", lambda r: results.append(("settings", r)))
    window.push_page(_dialog(), "correct", "Sửa bản dịch", lambda r: results.append(("correct", r)))
    assert _highlighted(window) == ["settings"]  # a page that is no menu entry keeps the highlight below it
    window.nav.buttons["settings"].click()
    assert results == [("correct", 0)] and _highlighted(window) == ["settings"]  # back to the open settings page
    window.nav.buttons["home"].click()
    assert results == [("correct", 0), ("settings", 0)] and window.pages() == []
    assert window.stack.currentWidget() is window.home and _highlighted(window) == ["home"]


def test_a_page_that_refuses_to_close_stays_with_its_highlight(qtbot):
    class Busy(QDialog):  # "Quản lý model" while it downloads
        def reject(self):
            pass

    window = _window(qtbot)
    page = Busy()
    window.push_page(page, "models", "Model", lambda r: None)
    asked = []
    window.page_requested.connect(asked.append)
    window.nav.buttons["home"].click()
    assert window.pages() == [page] and asked == []
    assert window.current_page() == "models" and _highlighted(window) == ["models"]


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


def test_escape_closes_the_open_page_also_from_the_menu(qtbot):
    window = _window(qtbot)
    window.show()
    results = []
    window.push_page(_dialog(), "terms", "Thuật ngữ", results.append)
    window.nav.buttons["terms"].setFocus()
    qtbot.keyClick(window.nav.buttons["terms"], Qt.Key_Escape)
    assert results == [0] and window.isVisible()
    qtbot.keyClick(window.nav.buttons["terms"], Qt.Key_Escape)
    assert window.isVisible() and window.current_page() == "home"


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
    window.push_page(_dialog(), "settings", "Cài đặt", lambda r: None)  # used to go through showNormal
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
