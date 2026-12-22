from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QCloseEvent, QIcon, QWheelEvent
from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea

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
        window.scope_region_button.click()
    with qtbot.waitSignal(window.ocr_changed) as ocr:
        window.one_shot_ocr_combo.setCurrentIndex(window.one_shot_ocr_combo.findData("rapid"))
    with qtbot.waitSignal(window.opacity_changed) as opacity:
        window.opacity_stepper.up.click()

    assert scope.args == ["region"]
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
    window.showNormal()  # what show_window does
    qtbot.waitUntil(window.isVisible)
    assert not window.isMinimized()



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
