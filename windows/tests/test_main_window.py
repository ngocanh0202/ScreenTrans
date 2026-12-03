from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QCloseEvent, QIcon, QWheelEvent
from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea

from app.gui.main_window import MainWindow, MainWindowState
from app.gui.settings_dialog import SettingsDialog, SettingsValues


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


def _window(qtbot, state=BASE):
    window = MainWindow(QIcon(), OCR_OPTIONS)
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
    assert window.scope_region_button.isChecked() and not window.scope_screen_button.isChecked()
    assert window.scale_stepper.label.text() == "125%"
    assert window.opacity_stepper.label.text() == "94%"
    assert window.ocr_combo.currentData() == "windows"
    assert window.ocr_scale_combo.currentData() == 1.0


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
    assert window.ocr_combo.accessibleName() == "Bộ OCR"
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
        window.scope_region_button.click()
    with qtbot.waitSignal(window.ocr_changed) as ocr:
        window.ocr_combo.setCurrentIndex(window.ocr_combo.findData("rapid"))
    with qtbot.waitSignal(window.ocr_scale_changed) as ocr_scale:
        window.ocr_scale_combo.setCurrentIndex(window.ocr_scale_combo.findData(2.0))
    with qtbot.waitSignal(window.opacity_changed) as opacity:
        window.opacity_stepper.up.click()

    assert scope.args == ["region"]
    assert ocr.args == ["rapid"]
    assert ocr_scale.args == [2.0]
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
    for signal in (window.scale_changed, window.opacity_changed, window.ocr_changed, window.ocr_scale_changed,
                   window.live_scope_changed):
        signal.connect(lambda *args: emitted.append(args))

    window.render(replace(BASE, live_scope="region", text_scale=0.8, opacity=1.0, ocr="rapid", ocr_scale=2.0))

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


def test_window_has_scrollable_content(qtbot):
    window = _window(qtbot)
    scroll = window.findChild(QScrollArea)

    assert scroll is not None and scroll.widgetResizable()
    assert window.size() == QSize(520, 740)
    # fixed-size: minimum and maximum are the same
    assert window.minimumWidth() == 520 and window.minimumHeight() == 740
    assert window.maximumWidth() == 520 and window.maximumHeight() == 740


def test_wheel_over_home_combo_scrolls_without_changing_the_ocr(qtbot):
    window = _window(qtbot)
    window.show()
    window.home.widget().setMinimumHeight(2000)
    qtbot.waitUntil(lambda: window.home.verticalScrollBar().maximum() > 0)
    window.ocr_combo.setFocus()
    qtbot.waitUntil(window.ocr_combo.hasFocus)
    before = window.ocr_combo.currentIndex()

    _wheel_down(window.ocr_combo)

    assert window.ocr_combo.currentIndex() == before
    assert window.home.verticalScrollBar().value() > 0


def test_wheel_over_combo_popup_reaches_the_popup(qtbot):
    window = _window(qtbot)
    window.show()
    window.ocr_combo.showPopup()
    popup = window.ocr_combo.view().parentWidget()
    qtbot.waitUntil(popup.isVisible)
    recorder = _WheelRecorder()
    popup.installEventFilter(recorder)

    _wheel_down(popup)

    assert recorder.count == 1
    window.ocr_combo.hidePopup()


def test_wheel_over_settings_spinbox_scrolls_without_changing_its_value(qtbot):
    window = _window(qtbot)
    page = SettingsDialog(SettingsValues(text_scale=1.0, model="opus-mt-en-vi", hotkeys={}, ocr="windows",
                                         auto_every=300))
    qtbot.addWidget(page)
    window.push_page(page, "settings", "Cài đặt", lambda _: None)
    scroll = next(w for w in window.stack.currentWidget().findChildren(QScrollArea))
    qtbot.waitUntil(lambda: scroll.verticalScrollBar().maximum() > 0)
    page.auto_every.setFocus()
    qtbot.waitUntil(page.auto_every.hasFocus)

    _wheel_down(page.auto_every)

    assert page.auto_every.value() == 300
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


def test_only_close_hides_without_destroying(qtbot):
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
    window.showMinimized()
    assert not window.isMinimized() and window.isVisible()



# ---- one window: dialogs open as pages inside it ----------------------------------------------------------
def _dialog():
    from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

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


def test_a_wide_page_stays_inside_the_fixed_window(qtbot):
    from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

    window = _window(qtbot)
    window.show()
    before = window.size()
    page = QDialog()
    page.setMinimumWidth(before.width() + 200)
    QVBoxLayout(page).addWidget(QLabel("wide content"))
    window.push_page(page, "terms", "Thuật ngữ", lambda r: None)
    # fixed-size: the window does NOT widen; pages scroll inside it
    assert window.size() == before
    page.reject()
    assert window.size() == before


def test_loading_bar_shows_progress_and_hides_when_idle(qtbot):
    window = _window(qtbot, replace(BASE, loading=(50, 100)))
    window.show()
    assert window.loading_bar.isVisible()
    assert window.loading_bar.value() == 50 and window.loading_bar.maximum() == 100
    window.render(replace(BASE, loading=(0, 0)))
    assert window.loading_bar.isVisible() and window.loading_bar.maximum() == 0
    window.render(BASE)
    assert not window.loading_bar.isVisible()
