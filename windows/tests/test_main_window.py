import json
from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QCloseEvent, QIcon, QWheelEvent
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QScrollArea, QVBoxLayout

from app.gui import theme
from app.gui.main_window import MainWindow, MainWindowState
from app.gui.settings_dialog import SettingsDialog, SettingsValues
from app.translate.catalog import CatalogItem


BASE = MainWindowState(
    status="Sẵn sàng: vinai-en2vi",
    game="Reverse: 1999",
    model="vinai-en2vi",
    engine="Gemini",
    live_running=True,
    live_scope="region",
    text_scale=1.25,
    opacity=0.94,
    ocr="windows",
    ocr_scale=1.0,
    region_hotkey="Ctrl+Alt+T",
    fullscreen_hotkey="Ctrl+Alt+F",
    live_hotkey="Ctrl+Alt+L",
    edit_hotkey="Ctrl+Alt+E",
)
OCR_OPTIONS = [("windows", "Windows OCR", True), ("rapid", "RapidOCR", True), ("missing", "Missing OCR", False)]
CATALOG = (
    CatalogItem("local", "opus-mt-en-vi", "offline", "opus-mt-en-vi", "installed", "Đã tải · Đang dùng cho cả hai",
                ("one_shot", "live")),
    CatalogItem("local", "vinai-en2vi", "offline", "vinai-en2vi", "missing", "Chưa tải · 300 MB"),
    CatalogItem("hy-mt", "", "offline", "Tencent Hy-MT2-1.8B", "downloading", "Đang tải 40%"),
    CatalogItem("gemini", "", "online", "Gemini", "no_key", "Chưa có khóa API"),
)
CAPTURE = replace(BASE, capture_enabled=True, catalog=CATALOG,
                  in_use_ocr={"one_shot": "Windows OCR", "live": "Windows OCR — RapidOCR · PP-OCRv6 Small: no onnxruntime"},
                  in_use_translator={"one_shot": "opus-mt-en-vi", "live": "opus-mt-en-vi"})
SLOW = "Chậm khoảng 5 giây mỗi lượt đọc trên CPU, Live sẽ trễ so với lời thoại."


def _window(qtbot, state=BASE, data_dir=None):
    window = MainWindow(QIcon(), OCR_OPTIONS, data_dir=data_dir)
    qtbot.addWidget(window)
    window.render(state)
    return window


def test_render_populates_mobile_style_controls(qtbot):
    window = _window(qtbot)

    assert window.status_label.text() == "Sẵn sàng: vinai-en2vi"
    assert window.game_label.text() == "Game: Reverse: 1999"
    assert "vinai-en2vi" in window.model_button.full_text
    assert "Gemini" in window.engine_button.full_text
    assert "Dừng Live" in window.live_button.text()
    assert "Vùng" in window.live_button.text()
    assert "Ctrl+Alt+T" in window.region_button.text()
    assert "Ctrl+Alt+F" in window.fullscreen_button.text()
    assert "Ctrl+Alt+E" in window.edit_button.toolTip()
    assert window.scope_choice.value() == "region"
    assert window.scale_stepper.label.text() == "125%"
    assert window.opacity_stepper.label.text() == "94%"
    assert window.one_shot_ocr_combo.currentData() == "windows"
    assert window.live_ocr_combo.currentData() == "windows"


def test_main_window_explains_source_font_and_uses_the_brand_palette(qtbot):
    from PySide6.QtWidgets import QLabel, QPushButton

    window = _window(qtbot)
    texts = [w.text() for w in window.findChildren(QLabel) + window.findChildren(QPushButton)]
    assert any("100% theo cỡ chữ gốc" in text and "bản dịch dài" in text for text in texts)
    assert "#FF9800" in window.styleSheet() and "#121212" in window.styleSheet()


def test_dashboard_group_order_and_keyboard_activation(qtbot):
    from PySide6.QtCore import Qt

    window = _window(qtbot)
    layout = window.home.widget().layout()
    groups = (window.capture_group, window.translation_group, window.engine_group)
    indices = [layout.indexOf(group) for group in groups]
    assert 0 < indices[0] < indices[1] < indices[2]
    assert window.one_shot_ocr_combo.accessibleName() == "Bộ OCR cho Dịch một lần"
    assert window.live_ocr_combo.accessibleName() == "Bộ OCR cho Live"
    assert window.quit_button.accessibleName() == "Thoát"
    assert window.region_button.nextInFocusChain() is window.fullscreen_button
    window.show()
    with qtbot.waitSignal(window.quit_requested):
        qtbot.keyClick(window.quit_button, Qt.Key_Return)


@pytest.mark.parametrize(("button_name", "signal_name"), [
    ("region_button", "translate_region"),
    ("fullscreen_button", "translate_fullscreen"),
    ("live_button", "toggle_live"),
    ("select_region_button", "select_live_region"),
    ("edit_button", "edit_last"),
    ("engine_button", "open_settings"),
    ("terms_button", "edit_terms"),
    ("model_button", "open_models"),
    ("data_button", "open_data_dir"),
    ("settings_button", "open_settings"),
    ("quit_button", "quit_requested"),
])
def test_action_and_tool_buttons_emit_signals(qtbot, button_name, signal_name):
    window = _window(qtbot)

    with qtbot.waitSignal(getattr(window, signal_name)):
        getattr(window, button_name).click()


def test_quick_controls_emit_values(qtbot):
    window = _window(qtbot)

    with qtbot.waitSignal(window.live_scope_changed) as scope:
        window.scope_choice.buttons["screen"].click()
    with qtbot.waitSignal(window.ocr_changed) as ocr:
        window.one_shot_ocr_combo.setCurrentIndex(window.one_shot_ocr_combo.findData("rapid"))
    with qtbot.waitSignal(window.opacity_changed) as opacity:
        window.opacity_stepper.up.click()

    assert scope.args == ["screen"]
    assert ocr.args == ["one_shot", "rapid"]
    assert opacity.args == [1.0]


def test_scale_buttons_emit_adjacent_values_and_respect_bounds(qtbot):
    window = _window(qtbot, replace(BASE, text_scale=1.0))

    with qtbot.waitSignal(window.scale_changed) as smaller:
        window.scale_stepper.down.click()
    window.render(replace(BASE, text_scale=1.0))
    with qtbot.waitSignal(window.scale_changed) as larger:
        window.scale_stepper.up.click()

    assert smaller.args == [0.8]
    assert larger.args == [1.25]

    emitted = []
    window.scale_changed.connect(emitted.append)
    window.render(replace(BASE, text_scale=0.8))
    window.scale_stepper.down.click()
    assert not window.scale_stepper.down.isEnabled()
    window.render(replace(BASE, text_scale=1.5))
    window.scale_stepper.up.click()
    assert not window.scale_stepper.up.isEnabled()
    assert emitted == []


def test_an_opacity_from_a_hand_edited_config_shows_the_nearest_step(qtbot):
    window = _window(qtbot, replace(BASE, opacity=0.85))
    assert window.opacity_stepper.label.text() == "88%"


def test_render_does_not_emit_change_signals(qtbot):
    window = _window(qtbot)
    emitted = []
    for signal in (window.scale_changed, window.opacity_changed, window.ocr_changed, window.translation_changed,
                   window.live_scope_changed):
        signal.connect(lambda *args: emitted.append(args))

    window.render(replace(CAPTURE, live_scope="region", text_scale=0.8, opacity=1.0, one_shot_ocr="rapid",
                          live_ocr="rapid", in_use_translator={"one_shot": "Gemini", "live": "Gemini"}))

    assert emitted == []


def test_select_region_button_disabled_when_live_scope_is_screen(qtbot):
    """When live scope is 'screen' (full screen), the 'Chọn vùng Live' button should be disabled."""
    window = _window(qtbot)
    # Default BASE has live_scope="region", so button should be enabled
    assert window.select_region_button.isEnabled()

    # Switch to screen scope
    window.render(replace(BASE, live_scope="screen"))
    assert not window.select_region_button.isEnabled()

    # Switch back to region scope
    window.render(replace(BASE, live_scope="region"))
    assert window.select_region_button.isEnabled()


def _wheel_down(widget):
    pos = QPointF(widget.rect().center())
    event = QWheelEvent(pos, QPointF(widget.mapToGlobal(pos.toPoint())), QPoint(0, 0), QPoint(0, -120),
                        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)


class _WheelRecorder(QObject):
    def __init__(self):
        super().__init__()
        self.count = 0

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel:
            self.count += 1
        return False


def test_home_has_scrollable_content(qtbot):
    window = _window(qtbot)
    assert isinstance(window.home, QScrollArea) and window.home.widgetResizable()


def test_wheel_over_home_combo_scrolls_without_changing_the_ocr(qtbot):
    window = _window(qtbot)
    window.show()
    window.home.widget().setMinimumHeight(2000)
    qtbot.waitUntil(lambda: window.home.verticalScrollBar().maximum() > 0)
    window.one_shot_ocr_combo.setFocus()
    qtbot.waitUntil(window.one_shot_ocr_combo.hasFocus)
    before = window.one_shot_ocr_combo.currentIndex()

    _wheel_down(window.one_shot_ocr_combo)

    assert window.one_shot_ocr_combo.currentIndex() == before
    assert window.home.verticalScrollBar().value() > 0


def test_wheel_over_combo_popup_reaches_the_popup(qtbot):
    window = _window(qtbot)
    window.show()
    window.one_shot_ocr_combo.showPopup()
    popup = window.one_shot_ocr_combo.view().parentWidget()
    qtbot.waitUntil(popup.isVisible)
    recorder = _WheelRecorder()
    popup.installEventFilter(recorder)

    _wheel_down(popup)

    assert recorder.count == 1
    window.one_shot_ocr_combo.hidePopup()


def test_wheel_over_settings_spinbox_scrolls_without_changing_its_value(qtbot):
    window = _window(qtbot)
    page = SettingsDialog(SettingsValues(text_scale=1.0, model="opus-mt-en-vi", hotkeys={}, ocr="windows",
                                         engine="gemini", daily_limit=50_000))  # a cloud engine: the limit is on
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
    page = SettingsDialog(SettingsValues(text_scale=1.0, model="opus-mt-en-vi", hotkeys={}, ocr="windows",
                                         engine="gemini"))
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


def test_long_status_and_subtitles_have_their_full_text_in_a_tooltip(qtbot):
    window = _window(qtbot, replace(BASE, status="Lỗi <b> " * 40, subtitles="Tệp phụ đề " * 40))
    assert "Lỗi &lt;b&gt;" in window.status_label.toolTip()
    assert "Tệp phụ đề" in window.subtitles_label.toolTip()


@pytest.mark.parametrize("state", [BASE, CAPTURE])
def test_long_names_never_overflow_the_smallest_window(qtbot, monkeypatch, state):
    _screen(monkeypatch, 1920, 1040)
    name = "MộtTênRấtDàiKhôngCóDấuCách" * 12
    window = _window(qtbot, replace(state, game=name, capture_label=name, status=name, subtitles=name, model=name,
                                    in_use_ocr={"one_shot": name, "live": name},
                                    in_use_translator={"one_shot": name, "live": name}))
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    assert window.size() == QSize(900, 600)
    assert window.home.widget().width() == window.home.viewport().width()
    assert name in window.game_label.toolTip()


def test_at_most_one_filled_button(qtbot):
    for state in (BASE, CAPTURE):
        window = _window(qtbot, state)
        filled = [b for b in window.home.findChildren(QPushButton)
                  if b.property("role") == "primary" and b.isVisibleTo(window.home)]
        assert len(filled) == 1


def test_loading_bar_shows_progress_and_hides_when_idle(qtbot):
    window = _window(qtbot, replace(BASE, loading=(50, 100)))
    window.show()
    assert window.loading_bar.isVisible()
    assert window.loading_bar.value() == 50 and window.loading_bar.maximum() == 100
    window.render(replace(BASE, loading=(0, 0)))
    assert window.loading_bar.isVisible() and window.loading_bar.maximum() == 0
    window.render(BASE)
    assert not window.loading_bar.isVisible()


def _rows(combo):
    from app.gui.model_choices import STATUS_ROLE

    return [(combo.itemText(row), combo.itemData(row), combo.itemData(row, STATUS_ROLE)) for row in range(combo.count())]


def test_two_rows_per_mode(qtbot):
    window = _window(qtbot, CAPTURE)
    assert not hasattr(window, "translation_mode")  # no "Chế độ" switch: one row per mode
    assert window.one_shot_model.currentData() == ("local", "opus-mt-en-vi")
    assert window.live_model.currentData() == ("local", "opus-mt-en-vi")
    row = next(row for row in range(window.live_model.count()) if window.live_model.itemData(row) == ("hy-mt", ""))
    with qtbot.waitSignal(window.translation_changed) as chosen:
        window.live_model.setCurrentIndex(row)
        window.live_model.activated.emit(row)
    assert chosen.args == ["live", "hy-mt", ""]
    with qtbot.waitSignal(window.ocr_changed) as ocr:
        window.live_ocr_combo.setCurrentIndex(window.live_ocr_combo.findData("rapid"))
    assert ocr.args == ["live", "rapid"]


def test_missing_items_are_listed_with_status(qtbot):
    window = _window(qtbot, CAPTURE)
    rows = _rows(window.one_shot_model)
    assert [text for text, data, _ in rows if data is None] == ["Ngoại tuyến", "Trực tuyến"]
    status = {data: line for _, data, line in rows if data is not None}
    assert status[("local", "vinai-en2vi")] == "Chưa tải · 300 MB"
    assert status[("hy-mt", "")] == "Đang tải 40%"
    assert status[("gemini", "")] == "Chưa có khóa API"


def test_rapid_for_live_shows_the_slow_warning(qtbot):
    window = _window(qtbot, replace(CAPTURE, live_ocr="rapid"))
    assert window.live_ocr_warning.isVisibleTo(window) and window.live_ocr_warning.text() == SLOW
    window.render(replace(CAPTURE, one_shot_ocr="rapid", live_ocr="windows"))
    assert not window.live_ocr_warning.isVisibleTo(window)


def test_in_use_shows_under_each_choice(qtbot):
    window = _window(qtbot, CAPTURE)
    labels = window.in_use_labels
    assert labels[("ocr", "one_shot")].text() == "Đang dùng: Windows OCR"
    assert labels[("ocr", "live")].text() == "Đang dùng: Windows OCR — RapidOCR · PP-OCRv6 Small: no onnxruntime"
    assert labels[("translator", "one_shot")].text() == "Đang dùng: opus-mt-en-vi"
    moved = {"hy-mt": ("live",), "local": ("one_shot",)}  # Live now on Hy-MT, still downloading
    window.render(replace(CAPTURE, catalog=tuple(replace(item, used_for=moved[item.provider]) if item.used_for or
                                                 item.provider == "hy-mt" else item for item in CATALOG),
                          in_use_translator={"one_shot": "opus-mt-en-vi", "live": "opus-mt-en-vi — Hy-MT chưa tải xong"}))
    assert labels[("translator", "live")].text() == "Đang dùng: opus-mt-en-vi — Hy-MT chưa tải xong · Đang tải 40%"


def test_home_has_no_ocr_scale(qtbot):
    from PySide6.QtWidgets import QComboBox, QLabel

    window = _window(qtbot)
    assert not hasattr(window, "ocr_scale_combo")
    assert all("nhận diện" not in combo.accessibleName().lower() for combo in window.findChildren(QComboBox))
    assert any("Độ nhận diện chữ" in label.text() and "Cài đặt" in label.text() for label in window.findChildren(QLabel))


def test_cloud_translators_list_their_models(qtbot):
    opus = replace(CATALOG[0], status="Đã tải · Đang dùng cho Dịch một lần", used_for=("one_shot",))
    catalog = (opus,) + CATALOG[1:3] + (CatalogItem("gemini", "", "online", "Gemini", "ready", "Đã có khóa · Đang dùng cho Live",
                                         ("live",)),)
    state = replace(CAPTURE, catalog=catalog, cloud_models={"gemini": ("gemini-2.5-flash", "gemini-2.5-pro")},
                    translator_choice={"one_shot": ("local", "opus-mt-en-vi"), "live": ("gemini", "gemini-2.5-pro")})
    window = _window(qtbot, state)
    rows = [window.live_model.itemData(i) for i in range(window.live_model.count())]
    assert ("gemini", "gemini-2.5-flash") in rows and ("gemini", "gemini-2.5-pro") in rows  # spec decision 1
    assert window.live_model.currentData() == ("gemini", "gemini-2.5-pro")
    assert window.one_shot_model.currentData() == ("local", "opus-mt-en-vi")


def test_home_shows_the_games_subtitles_and_opens_their_page(qtbot):
    window = _window(qtbot, replace(BASE, subtitles="Reverse: 1999 · 2.3.0 · 340 đoạn"))
    assert window.subtitles_label.text() == "Reverse: 1999 · 2.3.0 · 340 đoạn"
    window.render(BASE)
    assert window.subtitles_label.text() == "Chưa có (dùng bộ dịch)"
    opened = []
    window.open_subtitles.connect(lambda: opened.append(1))
    window.subtitles_button.click()
    assert opened == [1]


def test_background_darkness_has_the_same_steps_as_android(qtbot):
    window = _window(qtbot, replace(BASE, opacity=0.8))
    with qtbot.waitSignal(window.opacity_changed) as lighter:
        window.opacity_stepper.down.click()
    assert lighter.args == [0.65]
    window.render(replace(BASE, opacity=0.5))
    assert window.opacity_stepper.label.text() == "50%" and not window.opacity_stepper.down.isEnabled()


def _content_margins(button):
    """Left and right gap (px) between the button's edge and its icon + label, read from a render."""
    image = button.grab().toImage()
    w, h = image.width(), image.height()
    ratio = image.devicePixelRatio()
    bg = image.pixelColor(int(8 * ratio), h // 2)
    def ink(x):
        return any(max(abs(c.red() - bg.red()), abs(c.green() - bg.green()), abs(c.blue() - bg.blue())) > 60
                   for c in (image.pixelColor(x, y) for y in range(h // 4, 3 * h // 4)))
    edge = int(6 * ratio)
    xs = [x for x in range(edge, w - edge) if ink(x)]
    return xs[0] - edge, (w - edge) - xs[-1]


@pytest.mark.parametrize("button_name", ["region_button", "live_button", "terms_button", "engine_button"])
def test_icon_and_label_are_centered_in_buttons(qtbot, button_name):
    """The user's rule: an icon button or a text button shows its icon + text together in the middle."""
    window = _window(qtbot)
    window.show()
    qtbot.waitExposed(window)
    button = getattr(window, button_name)
    left, right = _content_margins(button)
    assert abs(left - right) <= 8 * button.devicePixelRatioF(), (button_name, left, right)
