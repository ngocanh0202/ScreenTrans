from dataclasses import replace

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCloseEvent, QIcon, QWindowStateChangeEvent
from PySide6.QtWidgets import QScrollArea

from app.gui.main_window import MainWindow, MainWindowState


BASE = MainWindowState(
    status="Sẵn sàng: vinai-en2vi",
    game="Reverse: 1999",
    model="vinai-en2vi",
    engine="Gemini",
    live_running=True,
    live_scope="screen",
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
    assert "Cả màn hình" in window.live_button.text()
    assert "Ctrl+Alt+T" in window.region_button.text()
    assert "Ctrl+Alt+F" in window.fullscreen_button.text()
    assert "Ctrl+Alt+E" in window.edit_button.toolTip()
    assert window.scope_screen_button.isChecked() and not window.scope_region_button.isChecked()
    assert window.scale_stepper.label.text() == "125%"
    assert window.opacity_stepper.label.text() == "94%"
    assert window.ocr_combo.currentData() == "windows"
    assert window.ocr_scale_combo.currentData() == 1.0


def test_style_and_long_text_choices_are_gone(qtbot):
    from PySide6.QtWidgets import QLabel, QPushButton

    window = _window(qtbot)
    texts = [w.text() for w in window.findChildren(QLabel) + window.findChildren(QPushButton)]
    assert not any("Giống game" in t or "Kiểu bản dịch" in t or "bản dịch dài" in t for t in texts)
    assert not hasattr(window, "style_changed") and not hasattr(window, "long_text_changed")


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


def test_window_has_scrollable_content_and_reasonable_minimum(qtbot):
    window = _window(qtbot)
    scroll = window.findChild(QScrollArea)

    assert scroll is not None and scroll.widgetResizable()
    assert window.size() == QSize(460, 700)
    assert window.minimumWidth() <= 460 and window.minimumHeight() <= 700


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
    window.showMinimized()
    assert window.isMinimized()
    # Qt's offscreen platform changes the state but does not deliver WindowStateChange itself.
    window.changeEvent(QWindowStateChangeEvent(Qt.WindowNoState))
    qtbot.waitUntil(lambda: not window.isVisible())
    window.showNormal()
    qtbot.waitUntil(window.isVisible)


def test_window_can_shrink_and_scroll_on_low_screen(qtbot):
    window = _window(qtbot)
    window.show()

    window.resize(420, 320)
    qtbot.waitUntil(lambda: window.height() == 320)
    scroll = window.findChild(QScrollArea)

    assert window.width() == 420
    assert scroll.height() <= window.height()
    assert scroll.verticalScrollBar().maximum() > 0
