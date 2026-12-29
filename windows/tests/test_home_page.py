"""The home page: what it says, what its controls ask for, and that it stays whole at every size and with every text."""
import itertools
import threading
from dataclasses import replace

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QEventLoop, QObject, QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QIcon, QWheelEvent
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QScrollArea

from app.gui import theme
from app.gui.home_page import HomePage
from app.gui.main_window import MainWindow, MainWindowState
from app.gui.widgets import BADGE_TEXT_WIDTH, plain_tooltip
from app.history import Entry
from app.screen_session import CaptureSource, NormalizedRegion
from app.translate.catalog import CatalogItem
from app.translate.providers import TranslatorStatus
from test_capture_session import Desk
from test_app import SEGS, _app, _committed_source, _selected_monitor_live, FakeCaptureBackend

CATALOG = (
    CatalogItem("local", "opus-mt-en-vi", "offline", "opus-mt-en-vi", "installed", "Đã tải · Đang dùng", True),
    CatalogItem("local", "vinai-en2vi", "offline", "vinai-en2vi", "missing", "Chưa tải · 300 MB"),
    CatalogItem("hy-mt", "", "offline", "Tencent Hy-MT2-1.8B", "downloading", "Đang tải 40%"),
    CatalogItem("gemini", "gemini-3.8-flash", "online", "Gemini · gemini-3.8-flash", "no_key", "Chưa có khóa API"),
)
RECENT = tuple(Entry(float(10 - i), "lantern", source, translation) for i, (source, translation) in enumerate((
    ("The bridge is out. We'll have to take the forest road.", "Cây cầu sập rồi. Ta phải đi đường rừng thôi."),
    ("Nobody walks that road after dark.", "Không ai đi đường đó sau khi trời tối đâu."),
    ("Then we leave before sunset.", "Vậy thì ta đi trước lúc mặt trời lặn."),
    ("Take my lantern. You'll need it.", "Cầm đèn của ta theo. Rồi cháu sẽ cần đến nó."),
    ("We should ask the ferryman first.", "Ta nên hỏi bác lái đò trước đã."),
)))
START = MainWindowState(
    status="Sẵn sàng", live_running=False, live_scope="region", text_scale=1.25,
    region_hotkey="Ctrl+Alt+T", fullscreen_hotkey="Ctrl+Alt+F", live_hotkey="Ctrl+Alt+L",
    translators=CATALOG, translator=("local", "opus-mt-en-vi"),
    translator_status=TranslatorStatus("offline", "opus-mt-en-vi"))
READY = replace(START, source_state="live", capture_kind="window", capture_label="Lantern Road",
                recent=RECENT, recent_game="Lantern Road",
                in_use_ocr={"one_shot": "Windows OCR", "live": "Windows OCR — RapidOCR · PP-OCRv6 Small: no onnxruntime"})
FALLBACK = TranslatorStatus("online", "Gemini", "opus-mt-en-vi", "không kết nối được")
OCR_OPTIONS = [("windows", "Windows OCR", True), ("rapid", "RapidOCR", True), ("missing", "Missing OCR", False)]
CLOSED = "Cửa sổ đó đã đóng. Hãy chọn nguồn khác."
SLOW = "Chậm khoảng 5 giây mỗi lượt đọc trên CPU, Live sẽ trễ so với lời thoại."
NEXT_STEPS = ["Chọn cửa sổ game.", "Chọn vùng có lời thoại, hoặc dịch toàn bộ.",
              "Bấm Dịch một lần, hoặc bật Live để tự dịch."]


def _sources(count, kind="window"):
    """What SelectedCapture.list_tiles gives: every second one has a picture."""
    names = ["Lantern Road", "Ashfall Keep", "Notes", "Paper Boats", "Radio", "Weather"][:count]
    return [(CaptureSource(name, kind, f"{name}  ·  {name.split()[0].lower()}.exe", (0, 0, 1600, 900),
                           app_id=f"{name.split()[0].lower()}.exe"),
             None if index % 2 else Image.new("RGB", (384, 216), "white")) for index, name in enumerate(names)]


def _window(qtbot, state=READY, size=None, tiles=None):
    window = MainWindow(QIcon(), OCR_OPTIONS)
    qtbot.addWidget(window)
    window.home.show_tiles(tiles)
    window.render(state)
    if size is not None:
        window._available = lambda: QRect(0, 0, 1920, 1040)
        window.resize(*size)
        window.show()
        qtbot.waitExposed(window)
        QApplication.processEvents()
        assert window.size() == QSize(*size)
    return window


def _in_sight(home, widget):
    """Wholly inside the page as it stands, without scrolling."""
    place = QRect(widget.mapTo(home.viewport(), QPoint(0, 0)), widget.size())
    return widget.isVisible() and home.viewport().rect().contains(place)


def _button(home, name):
    """A button of the page, or one of those that lie over the picture."""
    return getattr(home, name, None) or getattr(home.preview, name)


def _steps(home):
    return [step.text.text() for step in home.guide.steps]


# ---- what it says ----------------------------------------------------------------------------------------------
def test_with_a_source_it_shows_the_game_the_status_and_the_two_actions(qtbot):
    home = _window(qtbot).home
    assert home.game_label.text() == "Lantern Road" and home.status_label.text() == "Sẵn sàng"
    assert "Dịch một lần" in home.translate_button.text() and "Bật Live" in home.live_button.text()
    assert "Ctrl+Alt+L" in home.live_button.text()
    assert home.scope_choice.value() == "region" and home.scale_stepper.label.text() == "125%"
    assert home.one_shot_ocr_combo.currentData() == home.live_ocr_combo.currentData() == "windows"
    assert home.start.isHidden() and not home.source_button.isHidden()


@pytest.mark.parametrize("scope, hotkey", [("region", "Ctrl+Alt+T"), ("screen", "Ctrl+Alt+F")])
def test_the_one_shot_button_names_the_hotkey_that_does_the_same(qtbot, scope, hotkey):
    assert hotkey in _window(qtbot, replace(READY, live_scope=scope)).home.translate_button.text()


def test_the_two_main_buttons_have_the_same_font(qtbot):
    window = _window(qtbot, size=(1120, 720))
    first, second = window.home.translate_button, window.home.live_button
    for state in (READY, replace(READY, live_running=True, tone="live"),
                  replace(READY, can_retry=True, tone="problem")):
        window.render(state)
        for enabled in (True, False):
            first.setEnabled(enabled)
            second.setEnabled(enabled)
            assert first.font() == second.font() and first.font().weight() == 700


def test_a_running_live_can_be_stopped(qtbot):
    home = _window(qtbot, replace(READY, live_running=True, status="Live đang chạy", tone="live")).home
    assert "Dừng Live" in home.live_button.text() and "Bật" not in home.live_button.text()
    assert home.status_label.property("tone") == "live"


@pytest.mark.parametrize("kind, label", [("window", "Toàn cửa sổ"), ("monitor", "Toàn màn hình")])
def test_the_whole_scope_is_named_after_the_source(qtbot, kind, label):
    home = _window(qtbot, replace(READY, capture_kind=kind)).home
    assert [b.text() for b in home.scope_choice.buttons.values()] == ["Vùng", label]


def test_without_a_source_the_page_is_about_choosing_one(qtbot):
    home = _window(qtbot, START, tiles=_sources(2)).home
    assert home.game_label.text() == "Chọn cửa sổ game để bắt đầu"
    assert home.start_button.isVisibleTo(home) and home.start_button.text() == "Xem tất cả nguồn"
    assert [tile.isVisibleTo(home) for tile in home.grid.tiles] == [True, True] + [False] * 4
    for useless in (home.translate_button, home.live_button, home.source_button, home.preview):
        assert not useless.isVisibleTo(home)
    with qtbot.waitSignal(home.select_source):
        home.start_button.click()
    assert home.translator_picker.isVisibleTo(home)


def test_loading_bar_shows_progress_and_hides_when_idle(qtbot):
    window = _window(qtbot, replace(READY, loading=(50, 100)))
    bar = window.home.loading_bar
    assert bar.isVisibleTo(window) and (bar.value(), bar.maximum()) == (50, 100)
    window.render(replace(READY, loading=(0, 0)))
    assert bar.isVisibleTo(window) and bar.maximum() == 0
    window.render(READY)
    assert not bar.isVisibleTo(window)


def test_a_load_error_offers_to_try_again(qtbot):
    failed = replace(READY, status="Lỗi: mạng lỗi", can_retry=True, tone="problem")
    window = _window(qtbot, failed)
    home = window.home
    assert home.retry_button.isVisibleTo(home) and home.retry_button.text() == "Thử lại"
    assert home.status_label.property("tone") == "problem"
    with qtbot.waitSignal(window.retry):
        home.retry_button.click()
    window.render(replace(failed, loading=(0, 0)))  # it is trying
    assert not home.retry_button.isVisibleTo(home)
    window.render(READY)
    assert not home.retry_button.isVisibleTo(home) and home.status_label.property("tone") == ""


def test_a_lost_source_stands_out(qtbot):
    home = _window(qtbot, replace(READY, source_state="lost", status="Nguồn đã đóng.", tone="problem")).home
    assert home.status_label.property("tone") == "problem" and home.source_button.isVisibleTo(home)


def _filled(window):
    return [b for b in window.findChildren(QPushButton) if b.property("role") == "primary" and b.isVisibleTo(window)]


@pytest.mark.parametrize("state", [
    READY, replace(READY, live_running=True), replace(READY, needs_region=True),
    replace(READY, status="Lỗi: x", can_retry=True), replace(READY, recent=()), replace(READY, source_state="lost")])
def test_exactly_one_filled_button(qtbot, state):
    window = _window(qtbot, state, tiles=[])
    assert _filled(window) == [window.home.translate_button]


def test_among_the_sources_no_button_is_filled(qtbot):
    window = _window(qtbot, START, tiles=_sources(6))
    assert _filled(window) == []  # the tiles are what to press
    window.home.show_tiles([])
    assert _filled(window) == [window.home.empty.button]


# ---- translator ------------------------------------------------------------------------------------------------
def _rows(combo):
    from app.gui.model_choices import STATUS_ROLE

    return [(combo.itemText(row), combo.itemData(row), combo.itemData(row, STATUS_ROLE)) for row in range(combo.count())]


def test_one_translator_and_one_ocr_per_mode(qtbot):
    window = _window(qtbot)
    home = window.home
    picker = home.translator_picker
    assert picker.combo.currentData() == ("local", "opus-mt-en-vi") and picker.isVisibleTo(window)
    row = next(row for row in range(picker.combo.count()) if picker.combo.itemData(row) == ("hy-mt", ""))
    with qtbot.waitSignal(window.translator_chosen) as chosen:  # not ready: the app is asked all the same
        picker.combo.activated.emit(row)
    assert chosen.args == ["hy-mt", ""]
    with qtbot.waitSignal(window.ocr_changed) as ocr:
        home.live_ocr_combo.setCurrentIndex(home.live_ocr_combo.findData("rapid"))
    assert ocr.args == ["live", "rapid"]


def test_missing_translators_are_listed_with_status(qtbot):
    window = _window(qtbot)
    combo = window.home.translator_picker.combo
    assert {data: line for _, data, line in _rows(combo)} == {
        ("local", "opus-mt-en-vi"): "Đã tải · Đang dùng", ("local", "vinai-en2vi"): "Chưa tải · 300 MB",
        ("hy-mt", ""): "Đang tải 40%"}
    window.render(replace(READY, translator=("gemini", "gemini-3.8-flash"), translator_kind="online"))
    assert _rows(combo) == [("Gemini · gemini-3.8-flash", ("gemini", "gemini-3.8-flash"), "Chưa có khóa API")]


def test_the_badge_says_offline_online_or_offline_for_now(qtbot):
    window = _window(qtbot)
    badge = window.home.translator_badge
    seen = []
    for status, label, note in (
            (TranslatorStatus("offline", "opus-mt-en-vi"), "Ngoại tuyến", ""),
            (TranslatorStatus("online", "Gemini"), "Trực tuyến · Gemini", ""),
            (replace(FALLBACK, reason="quá thời gian"), "Tạm dùng ngoại tuyến",
             "Đang dùng opus-mt-en-vi. Gemini: quá thời gian.")):
        window.render(replace(READY, translator_status=status))
        assert (badge.label.text(), badge.note.text(), badge.note.isHidden()) == (label, note, not note)
        assert label in badge.accessibleName() and note in badge.accessibleName()
        assert window.home.translator_picker.line.text() == status.line  # the same truth in both places,
        assert status.line not in badge.note.text()  # and each of its sentences only once
        seen.append(badge.icon.pixmap().toImage())
    assert seen[0] != seen[1] and seen[1] != seen[2] and seen[0] != seen[2]  # not told by the words alone


@pytest.mark.parametrize("status, icon", [
    (TranslatorStatus("offline", "opus-mt-en-vi"), "lock"),
    (TranslatorStatus("offline", "vinai-en2vi", "opus-mt-en-vi", "chưa tải xong"), "lock"),
    (TranslatorStatus("online", "Gemini"), "upload"),
    (FALLBACK, "upload"),  # the next sentence is sent again: never a lock
    (replace(FALLBACK, reason="đã tới giới hạn hôm nay"), "block"),
    (replace(FALLBACK, reason="chưa có khóa API"), "block"),
])
def test_the_icon_tells_whether_text_is_sent_in_both_places(qtbot, status, icon):
    home = _window(qtbot, replace(READY, translator_status=status, translator_kind=status.kind)).home
    shown = [label.property("shown") for label in (home.translator_badge.icon, home.translator_picker.line_icon)]
    assert shown[0] == shown[1] and shown[0][0] == icon
    if icon == "block":
        assert shown[0][1] == "text_secondary"


# ---- quick settings ----------------------------------------------------------------------------------------------
def test_rapid_for_live_shows_the_slow_warning(qtbot):
    window = _window(qtbot, replace(READY, live_ocr="rapid"))
    warning = window.home.live_ocr_warning
    assert warning.isVisibleTo(window) and warning.text() == SLOW
    window.render(replace(READY, one_shot_ocr="rapid", live_ocr="windows"))
    assert not warning.isVisibleTo(window)


def test_in_use_shows_under_each_choice(qtbot):
    home = _window(qtbot, size=(1120, 720)).home
    assert home.in_use_labels["one_shot"].text() == "Đang dùng: Windows OCR"
    assert home.in_use_labels["live"].text() == "Đang dùng: Windows OCR — RapidOCR · PP-OCRv6 Small: no onnxruntime"
    for combo, mode in ((home.one_shot_ocr_combo, "one_shot"), (home.live_ocr_combo, "live")):
        label = home.in_use_labels[mode]
        assert label.isVisible() and label.mapTo(home, QPoint()).y() >= combo.mapTo(home, QPoint()).y() + combo.height()


@pytest.mark.parametrize(("button", "signal"), [
    ("translate_button", "translate_selected"), ("live_button", "toggle_live"), ("source_button", "select_source"),
    ("region_button", "select_live_region")])
def test_buttons_ask_through_the_window(qtbot, button, signal):
    window = _window(qtbot)
    with qtbot.waitSignal(getattr(window, signal)):
        _button(window.home, button).click()


def test_quick_controls_emit_values(qtbot):
    window = _window(qtbot)
    home = window.home
    with qtbot.waitSignal(window.live_scope_changed) as scope:
        home.scope_choice.buttons["screen"].click()
    with qtbot.waitSignal(window.ocr_changed) as ocr:
        home.one_shot_ocr_combo.setCurrentIndex(home.one_shot_ocr_combo.findData("rapid"))
    with qtbot.waitSignal(window.style_changed) as style:
        home.style_combo.activated.emit(home.style_combo.findData("classic"))
    assert (scope.args, ocr.args, style.args) == (["screen"], ["one_shot", "rapid"], ["classic"])


def test_scale_buttons_emit_adjacent_values_and_respect_bounds(qtbot):
    window = _window(qtbot, replace(READY, text_scale=1.0))
    stepper, emitted = window.home.scale_stepper, []
    window.scale_changed.connect(emitted.append)
    stepper.down.click()
    window.render(replace(READY, text_scale=1.0))
    stepper.up.click()
    assert emitted == [0.8, 1.25]
    window.render(replace(READY, text_scale=0.8))
    stepper.down.click()
    assert not stepper.down.isEnabled()
    window.render(replace(READY, text_scale=1.5))
    stepper.up.click()
    assert not stepper.up.isEnabled() and emitted == [0.8, 1.25]


def test_render_does_not_emit_change_signals(qtbot):
    window = _window(qtbot)
    emitted = []
    for name in ("scale_changed", "style_changed", "ocr_changed", "translator_chosen", "live_scope_changed", "open_entry",
                 "select_source", "toggle_live", "translate_selected", "select_live_region", "retry",
                 "use_source", "refresh_sources"):
        for owner in (window, window.home):
            getattr(owner, name).connect(lambda *args, name=name: emitted.append((name, args)))
    window.render(replace(READY, live_scope="screen", text_scale=0.8, style="classic", one_shot_ocr="rapid",
                          live_ocr="rapid", translator=("gemini", "gemini-3.8-flash"), translator_kind="online",
                          recent=RECENT[1:], live_running=True))
    window.render(START)
    assert emitted == []


def test_background_darkness_is_only_in_the_settings(qtbot):
    from app.gui.settings_dialog import SettingsDialog, SettingsValues

    window = _window(qtbot)
    assert not [w for w in window.findChildren(QLabel) if "Độ tối nền" in w.text()]
    page = SettingsDialog(SettingsValues(1.0, opacity=0.85))  # a hand-edited value: the nearest step
    qtbot.addWidget(page)
    assert "Độ tối nền" in [w.text() for w in page.findChildren(QLabel)]
    assert page.opacity.currentText() == "88%"
    assert [page.opacity.itemData(i) for i in range(page.opacity.count())][:3] == [0.5, 0.65, 0.8]  # as on Android
    page.opacity.setCurrentIndex(page.opacity.findData(0.65))
    assert page.values().opacity == 0.65


def test_ocr_scale_is_explained_in_the_settings(qtbot):
    from app.gui.settings_dialog import SettingsDialog, SettingsValues

    window = _window(qtbot)
    assert all("nhận diện" not in combo.accessibleName().lower() for combo in window.findChildren(QComboBox))
    page = SettingsDialog(SettingsValues(1.0))
    qtbot.addWidget(page)
    assert any("Bỏ sót chữ nhỏ" in label.text() for label in page.findChildren(QLabel))


# ---- "Vừa dịch" ----------------------------------------------------------------------------------------------------
def test_recent_sentences_open_in_the_history(qtbot):
    window = _window(qtbot, size=(1120, 720))
    home = window.home
    assert home.recent_title.text() == "Vừa dịch" and home.recent_list.entries() == list(RECENT)
    assert home.recent_list.isVisible() and not home.guide.isVisible()
    view = home.recent_list.view
    with qtbot.waitSignal(window.open_entry) as opened:
        qtbot.mouseClick(view.viewport(), Qt.LeftButton, pos=view.visualRect(view.model().index(2, 0)).center())
    assert opened.args == [RECENT[2]]
    assert view.verticalScrollBar().maximum() == 0  # all of them are in the page, which scrolls as a whole


def test_without_a_source_it_shows_the_game_played_last(qtbot):
    home = _window(qtbot, replace(START, recent=RECENT, recent_game="Lantern Road")).home
    assert home.recent_title.text() == "Lần chơi trước, Lantern Road"
    assert home.recent_list.isVisibleTo(home) and not home.guide.isVisibleTo(home)


def test_the_first_time_it_says_what_to_do(qtbot):
    home = _window(qtbot, START).home
    assert home.guide.isVisibleTo(home) and not home.recent_list.isVisibleTo(home)
    assert _steps(home) == NEXT_STEPS and [step.done for step in home.guide.steps] == [False] * 3


@pytest.mark.parametrize("needs_region", [True, False])
def test_a_game_without_sentences_says_what_is_left_to_do(qtbot, needs_region):
    home = _window(qtbot, replace(READY, recent=(), needs_region=needs_region)).home
    assert home.guide.isVisibleTo(home) and _steps(home) == NEXT_STEPS
    assert [step.done for step in home.guide.steps] == [True, not needs_region, False]
    assert home.recent_note.isVisibleTo(home) and "Chưa có câu nào" in home.recent_note.text()


# ---- sizes and long texts ---------------------------------------------------------------------------------------------
LONG_NAME = "Tên<b>&Rất-Dài" * 22


def _long(state, translator_status):
    name = LONG_NAME
    assert len(name) > 300
    return replace(state, status=name, capture_label=name, recent_game=name,
                   translators=(CatalogItem("local", name, "offline", name, "installed", name, True),),
                   translator=("local", name), translator_status=translator_status,
                   in_use_ocr={"one_shot": name, "live": name},
                   recent=(Entry(9.0, "g", "word " * 400, "chữ " * 500), Entry(8.0, "g", "x" * 2000, "W" * 2000),
                           *RECENT[:3]))


@pytest.mark.parametrize("size", [(900, 600), (1120, 720)])
@pytest.mark.parametrize("state", [READY, START])
@pytest.mark.parametrize("translator_status", [
    TranslatorStatus("offline", LONG_NAME), TranslatorStatus("online", LONG_NAME),
    TranslatorStatus("online", LONG_NAME, LONG_NAME, LONG_NAME)], ids=["offline", "online", "fallback"])
def test_long_names_do_not_widen(qtbot, state, size, translator_status):
    window = _window(qtbot, _long(state, translator_status), size,
                     [(CaptureSource("", "window", f"{LONG_NAME}  ·  {n}.exe", (0, 0, 9, 9), app_id=f"{n}.exe"), None)
                      for n in range(6)])
    home = window.home
    assert home.translator_badge.label.width() <= BADGE_TEXT_WIDTH
    assert home.translator_badge.note.isVisible() == bool(translator_status.fallback)
    assert home.widget().width() == home.viewport().width() and home.horizontalScrollBar().maximum() == 0
    buttons = [home.grid.tiles[0]] if state is START else [home.translate_button, home.live_button]
    assert all(_in_sight(home, button) for button in buttons)
    name = window.home.recent_title.text().removeprefix("Lần chơi trước, ")
    if state is READY:
        assert home.game_label.toolTip() == plain_tooltip(home.game_label.text()) != ""
    else:
        assert plain_tooltip(name).removeprefix("<qt>") in home.recent_title.toolTip()
    assert home.translator_picker.combo.toolTip()
    for child in home.widget().findChildren(QLabel) + home.widget().findChildren(QPushButton):
        if child.isVisible():
            right = child.mapTo(home.widget(), QPoint(child.width(), 0)).x()
            assert right <= home.widget().width(), child


def test_game_text_is_never_read_as_markup(qtbot):
    text = "<b>Fish</b> & <i>chips</i>"
    window = _window(qtbot, replace(START, status=text, recent_game=text,
                                    recent=(Entry(1.0, "g", text, text),)))
    home = window.home
    for label in home.widget().findChildren(QLabel):
        if "<b>" in label.text():
            assert label.textFormat() == Qt.PlainText
    assert home.status_label.text() == text and "&lt;b&gt;" in home.status_label.toolTip()
    assert "&lt;b&gt;" in home.recent_list.view.model().index(0, 0).data(Qt.ToolTipRole)


@pytest.mark.parametrize("width, beside", [(1039, False), (1040, True)])
def test_quick_settings_are_beside_the_page_from_1040_on(qtbot, width, beside):
    home = _window(qtbot, size=(width, 720)).home
    main, side = (QRect(w.mapTo(home.widget(), QPoint(0, 0)), w.size()) for w in (home.main, home.side))
    if beside:
        assert side.left() >= main.right() and side.top() == main.top() and side.width() == 280
    else:
        assert side.top() >= main.bottom() and side.left() == main.left() and side.width() == main.width()


def test_the_columns_change_back_and_forth(qtbot):
    window = _window(qtbot, size=(1120, 720))
    home = window.home
    for width, beside in ((900, False), (1200, True), (900, False)):
        window.resize(width, 720)
        QApplication.processEvents()
        assert (home.side.mapTo(home.widget(), QPoint(0, 0)).x() > 0) == beside
        assert home.translator_picker.isVisible() and home.side.isAncestorOf(home.translator_picker) == beside
        assert home.translator_picker.combo.font() == home.live_ocr_combo.font()  # the move does not change its looks


def test_the_focus_stays_where_it_is_when_the_columns_change(qtbot):
    window = _window(qtbot, size=(1120, 720))
    home = window.home
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    for widget in (home.translator_picker.combo, home.translator_picker.kinds.buttons["offline"], home.live_ocr_combo):
        widget.setFocus()
        qtbot.waitUntil(widget.hasFocus)
        for width in (900, 1120):
            window.resize(width, 720)
            QApplication.processEvents()
            assert QApplication.focusWidget() is widget


@pytest.mark.parametrize("size", [(900, 600), (1120, 720), (1040, 600)])
def test_where_the_text_goes_is_in_sight_without_scrolling(qtbot, size):
    for status in (TranslatorStatus("offline", "opus-mt-en-vi"), FALLBACK):
        home = _window(qtbot, replace(READY, translator_status=status, translator_kind=status.kind,
                                      loading=(40, 100)), size).home
        for widget in (home.translator_badge, home.translator_picker.kinds, home.translator_picker.combo,
                       home.translator_picker.line):
            assert _in_sight(home, widget), widget


# ---- the picture of the source ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("size", [(900, 600), (1040, 600), (1120, 720), (1900, 1000)])
@pytest.mark.parametrize("picture", [(1920, 1080), (1000, 1000), (600, 1300)])
def test_the_picture_leaves_the_main_buttons_in_sight(qtbot, size, picture):
    window = _window(qtbot, size=size)
    home = window.home
    home.preview.set_frame(Image.new("RGB", picture, "white"))
    for state in (READY, replace(READY, translator_status=FALLBACK, translator_kind="online", loading=(40, 100)),
                  replace(READY, source_state="lost", source_reason="Nguồn đã đóng.", tone="problem"), READY):
        window.render(state)
        QApplication.processEvents()
        assert _in_sight(home, home.preview) and home.preview.height() >= 120
        assert _in_sight(home, home.translate_button) and _in_sight(home, home.live_button)
        area = home.preview.image_rect()
        assert home.preview.rect().contains(area)
        assert abs(area.width() * picture[1] / picture[0] - area.height()) <= 2
        assert home.preview.mapTo(home.main, QPoint()).y() < home.translate_button.mapTo(home.main, QPoint()).y()


def _at_rest(monkeypatch):
    """A check that nothing on the page is fitted any more once the events of a change are done."""
    fits, real = [], HomePage._fit_preview
    monkeypatch.setattr(HomePage, "_fit_preview", lambda self: (fits.append(1), real(self)))

    def rests():
        fits.clear()
        for _ in range(12):
            QApplication.processEvents(QEventLoop.AllEvents, 5)
            if len(fits) > 30:
                break
        fits.clear()
        for _ in range(4):
            QApplication.processEvents(QEventLoop.AllEvents, 5)
        return fits == []

    return rests


@pytest.mark.parametrize("width", [900, 1120])
def test_the_picture_follows_the_height_of_the_window(qtbot, monkeypatch, width):
    def fresh(height):
        home = _window(qtbot, size=(width, height)).home
        home.preview.set_frame(Image.new("RGB", (1600, 900), "white"))
        QApplication.processEvents()
        return home.preview.height()

    expected = {height: fresh(height) for height in (600, 1000)}
    assert expected[600] < expected[1000]
    rests = _at_rest(monkeypatch)
    window = _window(qtbot, size=(width, 600))
    window.home.preview.set_frame(Image.new("RGB", (1600, 900), "white"))
    for height in (1000, 600, 1000):
        window.resize(width, height)
        assert rests() and window.home.preview.height() == expected[height]


@pytest.mark.parametrize("width", [900, 1040, 1120, 1300, 1500])
def test_the_page_comes_to_rest_at_every_height(qtbot, monkeypatch, width):
    """Whether the page scrolls must not change its own height: the scroll bar came and went for ever."""
    rests = _at_rest(monkeypatch)
    window = _window(qtbot, size=(width, 600))
    window.home.preview.set_frame(Image.new("RGB", (1600, 900), "white"))
    for height in range(700, 960, 2):
        window.resize(width, height)
        assert rests(), height


def test_the_scroll_bar_has_its_place_and_shows_only_when_needed(qtbot):
    window = _window(qtbot, size=(1120, 600))
    home, width = window.home, window.home.viewport().width()
    assert home.verticalScrollBar().maximum() > 0 and home.verticalScrollBar().isEnabled()
    window._available = lambda: QRect(0, 0, 3000, 2000)
    window.resize(1120, 1200)
    qtbot.waitUntil(lambda: home.verticalScrollBar().maximum() == 0)
    assert home.viewport().width() == width and not home.verticalScrollBar().isEnabled()


def test_the_page_follows_the_shape_of_the_picture(qtbot):
    preview = _window(qtbot, size=(1120, 720)).home.preview
    for picture, height in (((1600, 900), 9 / 16), ((1600, 500), 5 / 16), ((1600, 900), 9 / 16)):
        preview.set_frame(Image.new("RGB", picture, "white"))
        QApplication.processEvents()
        assert abs(preview.height() - preview.width() * height) <= 1 and preview.image_rect().width() == preview.width()


def test_the_state_reaches_the_picture(qtbot):
    region = NormalizedRegion(0.1, 0.2, 0.9, 0.8)
    window = _window(qtbot, replace(READY, regions=(region,)), (1120, 720))
    preview = window.home.preview
    assert preview.isVisible() and preview.regions() == [region]
    window.render(replace(READY, source_state="lost", source_reason="Nguồn đã đóng."))
    assert preview.note.text() == "Nguồn đã đóng." and preview.source_button.isVisible()
    with qtbot.waitSignal(window.select_source):
        preview.source_button.click()
    window.render(START)
    assert not preview.isVisible()


# ---- choosing a source on the page ---------------------------------------------------------------------------------------
def test_a_tile_says_what_it_is_and_asks_for_its_source(qtbot):
    window = _window(qtbot, START, (1120, 720))
    home, sources = window.home, _sources(3)
    home.show_tiles(sources, {"ashfall.exe"})
    tiles = home.grid.tiles
    assert [tile.name.text() for tile in tiles[:3]] == ["Lantern Road", "Ashfall Keep", "Notes"]
    assert [tile.note.text() for tile in tiles[:3]] == ["Chưa có hồ sơ", "Đã có hồ sơ", "Chưa có hồ sơ"]
    assert tiles[1].accessibleName() == "Ashfall Keep  ·  ashfall.exe, Đã có hồ sơ"
    for tile, (source, picture) in zip(tiles, sources):  # with a picture or without one
        with qtbot.waitSignal(window.use_source) as asked:
            qtbot.mouseClick(tile, Qt.LeftButton, pos=tile.name.geometry().center())
        assert asked.args == [source]
        tile.setFocus()
        with qtbot.waitSignal(window.use_source):
            qtbot.keyClick(tile, Qt.Key_Return)
    white = [tile.grab().toImage().pixelColor(tile.thumb.geometry().center()).name() == "#ffffff" for tile in tiles[:3]]
    assert white == [True, False, True]


def test_a_list_that_arrives_during_the_press_does_not_change_what_was_pressed(qtbot):
    window = _window(qtbot, START, (1120, 720), _sources(2))
    home = window.home
    tile, pressed = home.grid.tiles[0], home.grid.tiles[0].source
    middle = tile.rect().center()
    qtbot.mousePress(tile, Qt.LeftButton, pos=middle)
    home.show_tiles(_sources(2)[::-1])
    assert tile.source != pressed
    with qtbot.waitSignal(window.use_source) as asked:
        qtbot.mouseRelease(tile, Qt.LeftButton, pos=middle)
    assert asked.args == [pressed]


def test_a_tile_that_is_not_shown_keeps_nothing_of_its_window(qtbot):
    home = _window(qtbot, START, (1120, 720), _sources(3)).home
    home.show_tiles(_sources(1))
    assert home.grid.tiles[0].thumb.image is not None
    assert all((tile.source, tile.thumb.image, tile.name.text(), tile.toolTip(), tile.accessibleName())
               == (None, None, "", "", "") for tile in home.grid.tiles[1:])


def test_a_screen_is_named_without_a_profile(qtbot):
    home = _window(qtbot, START, (1120, 720)).home
    home.show_tiles([(CaptureSource("m", "monitor", "Màn hình 1 · 1920 × 1080", (0, 0, 1920, 1080)), None)])
    tile = home.grid.tiles[0]
    assert (tile.name.text(), tile.note.text()) == ("Màn hình 1 · 1920 × 1080", "")
    assert tile.accessibleName() == "Màn hình 1 · 1920 × 1080"


def test_no_window_says_what_to_do(qtbot):
    window = _window(qtbot, START, (1120, 720), [])
    home = window.home
    assert f"{home.empty.title.text()} {home.empty.text.text()}" == "Chưa thấy cửa sổ nào. Mở game rồi bấm Làm mới."
    assert home.empty.isVisible() and not home.grid.isVisible() and home.start_button.isVisible()
    with qtbot.waitSignal(window.refresh_sources):
        home.empty.button.click()
    assert [b.text() for b in home.start.findChildren(QPushButton) if b.isVisible()].count("Làm mới") == 1


def test_before_the_first_list_it_says_that_it_looks(qtbot):
    home = _window(qtbot, START, (1120, 720)).home
    assert home.looking.isVisible() and not home.empty.isVisible() and not home.grid.isVisible()
    home.show_tiles(_sources(1))
    assert not home.looking.isVisible() and home.grid.isVisible()


def test_another_kind_of_source_is_asked_for(qtbot):
    window = _window(qtbot, START, (1120, 720), _sources(2))
    home = window.home
    assert home.kind_choice.value() == "window"
    with qtbot.waitSignal(window.refresh_sources):
        home.kind_choice.buttons["monitor"].click()
    assert home.kind_choice.value() == "monitor"
    assert home.looking.isVisible() and not home.grid.isVisible()  # no window is offered as a screen
    home.show_tiles([])
    assert "màn hình" in home.empty.title.text()


def test_a_picture_stays_until_the_new_one_is_there(qtbot):
    home = _window(qtbot, START, (1120, 720), _sources(1)).home
    listed = [(replace(source, source_id="new"), None) for source, _ in _sources(2)]
    home.show_tiles(listed)
    assert home.grid.tiles[0].thumb.image is not None and home.grid.tiles[1].thumb.image is None
    assert home.grid.tiles[0].source.source_id == "new"


@pytest.mark.parametrize("size, columns", [((900, 600), 3), ((1120, 720), 3), ((1900, 1000), 6)])
def test_the_tiles_stand_side_by_side_inside_the_page(qtbot, size, columns):
    home = _window(qtbot, START, size, _sources(6)).home
    places = [tile.geometry() for tile in home.grid.tiles]
    assert len({place.top() for place in places}) == 6 // columns and len({place.size().toTuple() for place in places}) == 1
    assert all(home.grid.rect().contains(place) for place in places)
    assert not any(a.intersects(b) for a, b in itertools.combinations(places, 2))
    assert all(_in_sight(home, part) for part in (*home.grid.tiles, home.start_button, home.refresh_button))


@pytest.mark.parametrize("width", [900, 1039, 1040, 1120, 1300, 1400, 1500])
@pytest.mark.parametrize("count", [2, 6])
def test_the_page_with_tiles_comes_to_rest_at_every_size(qtbot, width, count):
    """Its scroll bar must not start the circle again that the picture of the source once had."""
    window = _window(qtbot, replace(START, recent=RECENT, recent_game="Lantern Road"), (width, 600), _sources(count))

    class Changes(QObject):
        count = 0

        def eventFilter(self, watched, event):
            self.count += event.type() in (QEvent.Resize, QEvent.LayoutRequest)
            return False

    changes = Changes()
    for part in (window.home.main, window.home.start, window.home.grid, window.home.viewport()):
        part.installEventFilter(changes)
    for wide, height in [*((width, h) for h in range(600, 1000, 6)), *((width + w, 700) for w in range(0, 60, 3))]:
        window.resize(wide, height)
        for _ in range(8):
            QApplication.processEvents(QEventLoop.AllEvents, 5)
        changes.count = 0
        for _ in range(3):
            QApplication.processEvents(QEventLoop.AllEvents, 5)
        assert changes.count == 0, (wide, height)


@pytest.mark.parametrize("size", [(900, 600), (1120, 720)])
def test_a_missing_region_is_asked_for_over_the_picture(qtbot, size):
    window = _window(qtbot, replace(READY, needs_region=True), size)
    preview = window.home.preview
    preview.set_frame(Image.new("RGB", (1600, 900), "white"))
    QApplication.processEvents()
    button = preview.region_button
    assert preview.note.isVisible() and "vùng" in preview.note.text()
    assert abs(button.geometry().center().x() - preview.width() // 2) <= 1 and button.y() > preview.note.y()
    with qtbot.waitSignal(window.select_live_region):
        button.click()
    window.render(replace(READY, regions=(NormalizedRegion(0, 0, 1, 1),)))
    QApplication.processEvents()
    assert not preview.note.isVisible() and button.geometry().right() > preview.width() - 20 and button.y() < 20


def test_trouble_with_the_source_comes_before_the_missing_region(qtbot):
    home = _window(qtbot, replace(READY, needs_region=True, source_state="lost", source_reason="Nguồn đã đóng.")).home
    assert home.preview.note.text().startswith("Nguồn đã đóng.") and not home.preview.region_button.isVisibleTo(home)


def _tab_walk(qtbot, window):
    first = window.nav.buttons["settings"]
    window.activateWindow()
    first.setFocus(Qt.TabFocusReason)
    qtbot.waitUntil(first.hasFocus)
    seen = []
    while len(seen) < 60:
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
        widget = QApplication.focusWidget()
        if widget in window.nav.buttons.values():
            return seen
        seen.append(widget)
    raise AssertionError("Tab never came back to the menu")


@pytest.mark.parametrize("size", [(900, 600), (1120, 720)])
@pytest.mark.parametrize("state, tiles", [(replace(READY, can_retry=True), None), (START, 5), (START, 0)])
def test_tab_reaches_every_control_in_the_order_of_the_page(qtbot, state, tiles, size):
    window = _window(qtbot, state, size, None if tiles is None else _sources(tiles))
    for width in (900, 1120, size[0]):  # the order follows the shape of the page, however often it changes
        window.resize(width, size[1])
        QApplication.processEvents()
    home, seen = window.home, _tab_walk(qtbot, window)
    source = state is not START
    picker = [home.translator_picker.kinds.buttons["offline"], home.translator_picker.combo]
    main = ([home.retry_button, home.preview.region_button, home.translate_button, home.live_button] if source
            else [home.kind_choice.buttons["window"], *home.grid.tiles[:tiles],
                  *([home.start_button, home.refresh_button] if tiles else [home.empty.button, home.start_button])])
    recent = [home.recent_list.view] if source else []
    place = [*([home.source_button] if source else []), home.scope_choice.buttons["region"]]
    rest = [home.one_shot_ocr_combo, home.live_ocr_combo, home.style_combo, home.scale_stepper.down,
            home.scale_stepper.up]
    wide = size[0] >= 1040
    assert seen == ([*main, *recent, *place, *picker, *rest] if wide else [*main, *picker, *recent, *place, *rest])
    for widget in seen:
        assert widget.accessibleName() or getattr(widget, "text", str)(), widget


# ---- the wheel ---------------------------------------------------------------------------------------------------------
def _wheel_down(widget):
    pos = QPointF(widget.rect().center())
    event = QWheelEvent(pos, QPointF(widget.mapToGlobal(pos.toPoint())), QPoint(0, 0), QPoint(0, -120),
                        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)
    return event


class _WheelRecorder(QObject):
    count = 0

    def eventFilter(self, watched, event):
        self.count += event.type() == QEvent.Wheel
        return False


def test_wheel_scrolls_the_page_and_changes_nothing(qtbot):
    home = _window(qtbot, size=(900, 600)).home
    assert isinstance(home, QScrollArea) and home.verticalScrollBar().maximum() > 0
    before = home.one_shot_ocr_combo.currentIndex()
    _wheel_down(home.one_shot_ocr_combo)
    assert home.one_shot_ocr_combo.currentIndex() == before and home.verticalScrollBar().value() > 0
    view = home.recent_list.view
    qtbot.waitUntil(lambda: view.verticalScrollBar().maximum() == 0)  # Qt lays the rows out a moment later
    assert not _wheel_down(view.viewport()).isAccepted()  # left to the page (a real one goes there)


def test_wheel_over_combo_popup_reaches_the_popup(qtbot):
    combo = _window(qtbot, size=(1120, 720)).home.one_shot_ocr_combo
    combo.showPopup()
    popup = combo.view().parentWidget()
    qtbot.waitUntil(popup.isVisible)
    recorder = _WheelRecorder()
    popup.installEventFilter(recorder)
    _wheel_down(popup)
    assert recorder.count == 1
    combo.hidePopup()


# ---- icon and text together ----------------------------------------------------------------------------------------------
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


@pytest.mark.parametrize("name", ["translate_button", "live_button", "source_button", "region_button",
                                  "start_button", "refresh_button", "retry_button"])
def test_icon_and_label_are_centered_in_buttons(qtbot, name):
    """The user's rule: an icon button or a text button shows its icon + text together in the middle."""
    state = START if name in ("start_button", "refresh_button") else replace(READY, can_retry=True)
    button = _button(_window(qtbot, state, (1120, 720), _sources(3)).home, name)
    assert not button.icon().isNull()
    left, right = _content_margins(button)
    assert abs(left - right) <= 8 * button.devicePixelRatioF(), (name, left, right)


# ---- with the app behind it -------------------------------------------------------------------------------------------------
def _record(app, game, *texts):
    for text in texts:
        app._record(game, "one_shot", [(f"{text}.", f"Câu {text}.", "text")], lambda: "opus-mt")


@pytest.fixture
def desk(qtbot, tmp_path):
    """The app without a source, and three open windows; the game "b" has a profile."""
    from app.profiles import Profile, ProfileStore

    ProfileStore(tmp_path / "profiles").save(Profile("b.exe", "Game B"))
    backend = Desk("a", "b", "c")
    app, factory, *_ = _app(qtbot, tmp_path=tmp_path, capture_backend=backend)
    app._live_timer_enabled = False
    factory.workers[0].ready.emit()
    app.window.hide()  # the start shows it; each test does so itself
    qtbot.waitUntil(lambda: not app.selected_capture._listing)
    backend.lists, backend.previewed = 0, []
    yield app, backend
    app.selected_capture.shutdown()
    backend.hold.set()


def _offered(app):
    return [tile.name.text() for tile in app.window.home.grid.tiles if not tile.isHidden()]


def _listed(qtbot, app):
    qtbot.waitUntil(lambda: bool(_offered(app)) and not app.selected_capture._listing)


def test_the_page_offers_the_open_windows_and_known_games_first(qtbot, desk):
    app, backend = desk
    assert backend.lists == 0  # nobody sees the page yet
    app.show_window()
    _listed(qtbot, app)
    assert _offered(app) == ["B", "A", "C"] and backend.lists == 1
    assert [tile.note.text() for tile in app.window.home.grid.tiles[:3]] == ["Đã có hồ sơ"] + ["Chưa có hồ sơ"] * 2


def test_the_list_is_new_when_the_page_or_the_window_comes_back(qtbot, desk):
    app, backend = desk
    app.show_window()
    _listed(qtbot, app)
    app.window.hide()
    del backend.windows[0]
    app.show_window()
    qtbot.waitUntil(lambda: _offered(app) == ["B", "C"] and not app.selected_capture._listing)
    app.window.show_page("history")
    del backend.windows[0]
    app.window.show_page("home")
    qtbot.waitUntil(lambda: _offered(app) == ["C"] and not app.selected_capture._listing)
    assert backend.lists == 3 and backend.most_active == 1


def test_nothing_is_captured_for_a_page_that_was_left(qtbot, desk):
    app, backend = desk
    backend.hold.clear()
    app.show_window()
    qtbot.waitUntil(lambda: backend.active == 1)
    app.window.hide()
    backend.hold.set()
    qtbot.wait(80)
    assert len(backend.previewed) == 1


@pytest.mark.parametrize("scope", ["region", "screen"])
def test_a_click_on_a_tile_is_enough(qtbot, desk, scope):
    app, backend = desk
    app.set_window_scope(scope)
    app.show_window()
    _listed(qtbot, app)
    home, capture = app.window.home, app.selected_capture
    home.grid.tiles[1].click()
    assert home.status_label.text() == "Đang mở nguồn…"
    qtbot.waitUntil(lambda: capture.source is not None)
    assert capture.dialog is None and home.start.isHidden() and home.preview.isVisible()
    assert home.game_label.text().startswith("A") and app._profile().id == "a.exe"
    assert "Đang mở" not in home.status_label.text()
    assert home.preview.picture() is not None and ("vùng" in home.preview.note.text()) == (scope == "region")
    lists = backend.lists
    app.window.hide()
    app.show_window()
    qtbot.wait(50)
    assert backend.lists == lists  # a source is chosen: there is nothing to offer


@pytest.mark.parametrize("press", ["translate_button", "live_button"])
def test_both_main_buttons_ask_for_the_missing_region(qtbot, desk, press):
    from app.gui.source_picker import RegionPicker

    app, backend = desk
    app.show_window()
    _listed(qtbot, app)
    home, capture = app.window.home, app.selected_capture
    home.grid.tiles[0].click()
    qtbot.waitUntil(lambda: capture.source is not None)
    for confirmed in (False, True):
        getattr(home, press).click()
        qtbot.waitUntil(lambda: isinstance(capture.dialog, RegionPicker))
        capture.dialog._selected(NormalizedRegion(0, 0.5, 1, 1))
        (capture.dialog.accept if confirmed else capture.dialog.reject)()
        assert capture.source is not None and app._window_state().needs_region == (not confirmed)
        assert app._selected_live == (confirmed and press == "live_button")
    if press == "translate_button":
        qtbot.waitUntil(lambda: any(job.mode == "region" for job in app.worker.jobs))
    else:
        assert app.live.running


def test_a_window_closed_before_the_click(qtbot, desk):
    app, backend = desk
    app.show_window()
    _listed(qtbot, app)
    backend.windows = [w for w in backend.windows if w.app_id != "b.exe"]
    app.window.home.grid.tiles[0].click()
    qtbot.waitUntil(lambda: _offered(app) == ["A", "C"] and not app.selected_capture._listing)
    assert _status(app) == (CLOSED, "problem") and app.selected_capture.source is None
    app.window.home.refresh_button.click()
    assert _status(app)[1] == ""  # it was said, and the list is new
    _listed(qtbot, app)


@pytest.mark.parametrize("away", ["another page", "hidden"])
def test_what_was_said_about_a_source_is_over_when_the_page_comes_back(qtbot, desk, away):
    app, backend = desk
    app.show_window()
    _listed(qtbot, app)
    del backend.windows[1]
    app.window.home.grid.tiles[0].click()
    qtbot.waitUntil(lambda: _status(app)[0] == CLOSED)
    if away == "hidden":
        app.window.hide()
        app.show_window()
    else:
        app.window.show_page("history")
        app.window.show_page("home")
    assert CLOSED not in _status(app)[0] and _status(app)[1] == ""


def test_an_error_that_nobody_saw_waits_for_the_page(qtbot, desk):
    app, backend = desk
    app.show_window()
    _listed(qtbot, app)
    app.window.show_page("history")
    app.selected_capture.message.emit("Không mở được.")
    app.window.show_page("home")
    assert _status(app) == ("Không mở được.", "problem")
    app.window.show_page("history")
    app.window.show_page("home")
    assert "Không mở được." not in _status(app)[0]


def test_a_source_that_is_being_opened_is_still_said_when_the_page_comes_back(qtbot, desk, monkeypatch):
    app, backend = desk
    app.show_window()
    _listed(qtbot, app)
    go, real = threading.Event(), backend.open
    monkeypatch.setattr(backend, "open", lambda token: (go.wait(5), real(token))[1])
    app.window.home.grid.tiles[0].click()
    app.window.show_page("history")
    app.window.show_page("home")
    assert _status(app)[0] == "Đang mở nguồn…"
    go.set()
    qtbot.waitUntil(lambda: app.selected_capture.source is not None)


def test_the_pictures_of_the_other_windows_go_once_a_source_is_chosen(qtbot, desk):
    app, backend = desk
    app.show_window()
    _listed(qtbot, app)
    tiles = app.window.home.grid.tiles
    app.window.home.scope_choice.buttons["screen"].click()  # there is no source yet: they stay
    assert sum(tile.thumb.image is not None for tile in tiles) == 3 and len(_offered(app)) == 3
    tiles[0].click()
    qtbot.waitUntil(lambda: app.selected_capture.source is not None)
    assert not [tile for tile in tiles if tile.thumb.image is not None or tile.source is not None]


def test_the_screens_are_offered_too(qtbot, desk):
    app, backend = desk
    app.show_window()
    _listed(qtbot, app)
    app.window.home.kind_choice.buttons["monitor"].click()
    qtbot.waitUntil(lambda: _offered(app) == ["Màn hình 1 · 640 × 360"])


def test_live_waits_for_the_region_of_another_source(qtbot, desk):
    app, backend = desk
    app.set_window_scope("screen")
    app.show_window()
    _listed(qtbot, app)
    capture = app.selected_capture
    capture.use(app.window.home.grid.tiles[0].source)
    qtbot.waitUntil(lambda: capture.source is not None)
    capture.scope, capture.regions = "region", [NormalizedRegion(0, 0.5, 1, 1)]
    app.toggle_live()
    _loaded(app)
    assert _status(app) == ("Live đang chạy", "live")
    first = capture.source
    capture.use(backend.list_sources()[1])
    qtbot.waitUntil(lambda: capture.source != first)
    qtbot.wait(20)
    _loaded(app)
    assert _status(app) == ("Live đang đợi vùng dịch.", "") and "Dừng Live" in app.window.home.live_button.text()
    capture.regions = [NormalizedRegion(0, 0, 1, 1)]
    capture._changed()
    qtbot.wait(20)
    _loaded(app)
    assert _status(app) == ("Live đang chạy", "live") and app.live.running


@pytest.fixture
def played(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    app.show_window()
    yield app
    app.selected_capture.shutdown()


def _shown(app):
    return [entry.source for entry in app.window.home.recent_list.entries()]


def test_new_sentences_of_the_game_appear_together(qtbot, played, monkeypatch):
    home, shown = played.window.home, []
    real = home.show_recent
    monkeypatch.setattr(home, "show_recent", lambda *args: (shown.append(args), real(*args)))
    _record(played, played._profile().id, *"abcdefg")
    assert shown == [] and _shown(played) == []  # a burst of Live sentences is one refresh
    qtbot.waitUntil(lambda: bool(shown), timeout=1000)
    assert _shown(played) == ["g.", "f.", "e.", "d.", "c."]
    qtbot.wait(250)
    assert len(shown) == 1


def test_a_steady_stream_does_not_postpone_the_refresh(qtbot, played):
    game = played._profile().id
    for text in "abcdef":  # every 60 ms: a timer started again each time would never fire
        _record(played, game, text)
        qtbot.wait(60)
    assert _shown(played)


def test_sentences_of_another_game_do_not_refresh_the_list(qtbot, played, monkeypatch):
    shown = []
    monkeypatch.setattr(played.window.home, "show_recent", lambda *args: shown.append(args))
    _record(played, "other.exe", "a")
    qtbot.wait(250)
    assert shown == []


def test_a_hidden_window_catches_up_when_it_is_shown(qtbot, played, monkeypatch):
    home = played.window.home
    played.window.hide()
    with monkeypatch.context() as hidden:
        shown = []
        hidden.setattr(home, "show_recent", lambda *args: shown.append(args))
        _record(played, played._profile().id, "a")
        qtbot.wait(250)
        assert shown == []
    played.window.bring_up()  # e.g. a page opened from the tray, without show_window()
    assert _shown(played) == ["a."]


def test_the_state_follows_the_source(qtbot, played):
    capture = played.selected_capture
    state = played._window_state()
    assert (state.source_state, state.needs_region, state.recent) == ("live", False, ())
    capture.scope = "region"
    assert played._window_state().needs_region
    capture.status = "waiting"
    assert played._window_state().source_state == "waiting"
    capture.status = "expired"
    assert played._window_state().source_state == "lost"


def test_without_a_source_the_app_shows_the_last_game(qtbot, tmp_path):
    from app.profiles import Profile, ProfileStore

    ProfileStore(tmp_path / "profiles").save(Profile("lantern.exe", "Lantern Road"))
    app, *_ = _app(qtbot, tmp_path=tmp_path, capture_backend=FakeCaptureBackend())
    state = app._window_state()
    assert (state.source_state, state.recent, state.recent_game) == ("", (), "")
    app.history._clock = itertools.count(1.0).__next__  # the clock of Windows is too coarse to tell them apart
    _record(app, "older.exe", "x")
    _record(app, "lantern.exe", *"abcdef")
    state = app._window_state()
    assert [e.source for e in state.recent] == ["f.", "e.", "d.", "c.", "b."] and state.recent_game == "Lantern Road"
    app.show_window()
    app.window.home.recent_list.activated.emit(state.recent[1])
    assert app.window.current_page() == "history"
    page = app._history_page
    assert page.game_combo.currentText() == "Lantern Road"  # that sentence's game, although no source is chosen
    assert page.list.view.currentIndex().data(Qt.UserRole) == state.recent[1]
    assert page.edit.toPlainText() == state.recent[1].translation
    app.window.nav.buttons["home"].click()
    app.window.nav.buttons["history"].click()
    assert page.game_combo.currentText() == "Lantern Road"  # no game is known: the one of "Lần chơi trước"
    _record(app, app._window_profile().id, "y")
    app.window.nav.buttons["history"].click()
    assert page.game_combo.currentText() == app._window_profile().name  # now there is something of the current one
    app.selected_capture.shutdown()


def test_the_status_says_that_live_runs(qtbot, tmp_path):
    app, _, source = _selected_monitor_live(qtbot, tmp_path)
    for job in [j for j in app.worker.jobs if j.mode == "prepare"]:
        app.worker.job_done.emit(job.id, [])
    app.refresh_window()
    home = app.window.home
    assert home.status_label.text() == "Live đang chạy" and "Dừng Live" in home.live_button.text()
    app.stop_live()
    assert home.status_label.text() == "Sẵn sàng" and "Bật Live" in home.live_button.text()
    source.shutdown()


def _status(app):
    """What the status line says, and how it looks."""
    label = app.window.home.status_label
    return label.text(), label.property("tone")


def _loaded(app):
    """Everything that was asked to load has loaded."""
    for job in [j for j in app.worker.jobs if j.mode == "prepare"]:
        app.worker.job_done.emit(job.id, [])


@pytest.mark.parametrize("before", ["nothing found", "stopped", "failed"])
def test_starting_live_drops_what_the_last_press_said(qtbot, played, tmp_path, before):
    _with_key(played, tmp_path)
    job = _one_shot(qtbot, played)
    if before == "stopped":
        played.select_translator("gemini", "")
    elif before == "failed":
        played.worker.job_failed.emit(job, "boom")
    else:
        played.worker.job_done.emit(job, [])
    _loaded(played)
    assert _status(played)[0] not in ("Sẵn sàng", "")
    played.toggle_live()
    _loaded(played)
    assert _status(played) == ("Live đang chạy", "live")


@pytest.mark.parametrize("live", [False, True])
def test_a_failed_translation_looks_like_an_error(qtbot, played, live):
    if live:
        played.toggle_live()
    job = _one_shot(qtbot, played)
    _loaded(played)
    live_too = "Live đang chạy · " if live else ""  # what a press says never hides that Live goes on
    assert _status(played) == (live_too + "Đang dịch…", "")
    played.worker.job_failed.emit(job, "boom")
    assert _status(played) == (live_too + "Lỗi dịch: boom", "problem")
    played.worker.job_done.emit(_one_shot(qtbot, played), [])
    _loaded(played)
    assert _status(played) == (live_too + NOTHING_FOUND, "")


@pytest.mark.parametrize("source, tone", [("paused", "problem"), ("expired", "problem"), ("waiting", "")])
def test_live_is_green_only_while_it_can_read_the_source(qtbot, played, source, tone):
    played.toggle_live()
    _loaded(played)
    capture = played.selected_capture
    capture.status = source
    played._selected_geometry_changed()
    text, shown = _status(played)
    assert text not in ("Live đang chạy", "Sẵn sàng") and shown == tone
    capture.status = "ready"
    played._selected_geometry_changed()
    assert _status(played) == ("Live đang chạy", "live")


def test_starting_live_does_not_hide_that_the_source_cannot_be_read(qtbot, played):
    played.selected_capture.status = "paused"
    played._selected_geometry_changed()
    said = _status(played)
    played._enable_selected_live()
    _loaded(played)
    assert _status(played) == said and said[1] == "problem"


def test_try_again_loads_again(qtbot, played):
    worker = played.worker
    job = next(j for j in worker.jobs if j.mode == "prepare")
    worker.job_failed.emit(job.id, "mạng lỗi")
    home = played.window.home
    assert home.retry_button.isVisible() and "mạng lỗi" in home.status_label.text()
    home.retry_button.click()
    assert played.worker is not worker and any(j.mode == "prepare" for j in played.worker.jobs)
    assert not home.retry_button.isVisible()
    played.worker.ready.emit()
    _loaded(played)
    assert _status(played) == ("Sẵn sàng", "")


def test_try_again_after_a_broken_pipeline_drops_what_the_last_press_said(qtbot, played):
    played.worker.failed.emit("pipeline boom")
    played._read_selected_once()  # "Dịch một lần" cannot run
    qtbot.waitUntil(lambda: played._capture_message == "Lỗi dịch: pipeline boom")
    assert "pipeline boom" in _status(played)[0] and _status(played)[1] == "problem"
    played.window.home.retry_button.click()
    played.worker.ready.emit()
    _loaded(played)
    assert played.error is None and not played.window.home.retry_button.isVisible()
    assert _status(played) == ("Sẵn sàng", "")


def test_the_button_to_try_again_always_stands_beside_its_error(qtbot, played):
    job = next(j for j in played.worker.jobs if j.mode == "prepare")
    played.worker.job_failed.emit(job.id, "mạng lỗi")
    played.worker.job_done.emit(_one_shot(qtbot, played), [])  # it still runs: nothing was found
    assert played.window.home.retry_button.isVisible()
    assert _status(played) == ("Lỗi: mạng lỗi · " + NOTHING_FOUND, "problem")
    played._prepare_jobs.clear()
    played.worker.progress.emit(1_000_000, 2_000_000)  # a download inside a translation, and its end
    played.worker.progress.emit(2_000_000, 2_000_000)
    assert played.window.home.retry_button.isVisible()
    assert _status(played) == ("Lỗi: mạng lỗi · " + NOTHING_FOUND, "problem")


def test_a_load_error_does_not_hide_a_lost_source(qtbot, played):
    job = next(j for j in played.worker.jobs if j.mode == "prepare")
    played.worker.job_failed.emit(job.id, "mạng lỗi")
    assert _status(played) == ("Lỗi: mạng lỗi", "problem")
    played.selected_capture._receive("expired", None)
    assert _status(played) == ("Lỗi: mạng lỗi · Nguồn đã đóng hoặc mất kết nối. Hãy chọn lại nguồn.", "problem")


def test_a_load_error_without_a_text_hides_nothing(qtbot, played):
    job = next(j for j in played.worker.jobs if j.mode == "prepare")
    played.worker.job_failed.emit(job.id, "")
    played.selected_capture._receive("expired", None)
    assert "Nguồn đã đóng" in _status(played)[0]


def test_a_broken_pipeline_is_named_once(qtbot, played):
    played.worker.failed.emit("pipeline boom")
    played._read_selected_once()
    qtbot.waitUntil(lambda: played._capture_message == "Lỗi dịch: pipeline boom")
    assert _status(played) == ("Lỗi: pipeline boom", "problem")


NOTHING_FOUND = "Không tìm thấy chữ trong phần nguồn đã chọn."
STOPPED = "Đã dừng lần dịch vì bộ dịch vừa đổi."


def _one_shot(qtbot, app):
    app._read_selected_once()
    qtbot.waitUntil(lambda: bool(app._one_shots))
    return next(iter(app._one_shots))


def _with_key(app, tmp_path):
    from app.secrets import KeyStore

    KeyStore(tmp_path).set("gemini", "k-1")


def test_a_one_shot_stopped_by_another_translator_says_so(qtbot, played, tmp_path):
    _with_key(played, tmp_path)
    job = _one_shot(qtbot, played)
    played.select_translator("gemini", "")
    assert played.window.home.status_label.text() == STOPPED
    played.worker.job_failed.emit(job, "superseded")  # the worker's own word for it changes nothing
    assert played.window.home.status_label.text() == STOPPED


def test_only_a_one_shot_that_was_really_stopped_is_reported(qtbot, played, tmp_path):
    _with_key(played, tmp_path)
    status = played.window.home.status_label
    played.select_translator("gemini", "")  # nothing runs
    assert status.text() != STOPPED
    _one_shot(qtbot, played)
    played.select_translator("gemini", "")  # the same one again: it goes on
    assert played._one_shots and status.text() != STOPPED
    first = next(iter(played._one_shots))
    played._read_selected_once()  # a newer press replaces it
    played.worker.job_failed.emit(first, "superseded")
    assert status.text() != STOPPED
    qtbot.waitUntil(lambda: bool(played._one_shots))
    played.worker.job_done.emit(next(iter(played._one_shots)), SEGS)
    played.select_translator("local", "")  # it was done
    assert status.text() != STOPPED
    _one_shot(qtbot, played)
    played.restart_worker()  # "Thử lại": what the old worker was doing is over
    played.select_translator("gemini", "")
    assert status.text() != STOPPED


@pytest.mark.parametrize("live", [False, True])
def test_another_translator_drops_what_the_old_one_said(qtbot, played, tmp_path, live):
    _with_key(played, tmp_path)
    _loaded(played)
    if live:
        played.toggle_live()
        _loaded(played)
    played.worker.job_failed.emit(_one_shot(qtbot, played), "boom")
    played.select_translator("local", "")  # the same one: its error stands
    assert "Lỗi dịch: boom" in _status(played)[0]
    played.select_translator("gemini", "")
    _loaded(played)
    assert _status(played) == (("Live đang chạy", "live") if live else ("Sẵn sàng", ""))


def test_another_translator_drops_an_old_load_error_and_is_loaded(qtbot, played, tmp_path):
    _with_key(played, tmp_path)
    job = next(j for j in played.worker.jobs if j.mode == "prepare")
    played.worker.job_failed.emit(job.id, "mạng lỗi")
    played.select_translator("gemini", "")
    assert _status(played) == ("Sẵn sàng", "") and not played.window.home.retry_button.isVisible()
    new = [j for j in played.worker.jobs if j.mode == "prepare" and j.id > job.id]
    assert len(new) == 1  # whether this one loads, and the OCR with it, is found out now
    played.worker.job_failed.emit(new[0].id, "OCR hỏng")
    assert _status(played) == ("Lỗi: OCR hỏng", "problem") and played.window.home.retry_button.isVisible()


def test_another_translator_does_not_mend_a_broken_pipeline(qtbot, played, tmp_path):
    _with_key(played, tmp_path)
    played.worker.failed.emit("pipeline boom")
    played.select_translator("gemini", "")
    assert _status(played) == ("Lỗi: pipeline boom", "problem") and played.window.home.retry_button.isVisible()


def test_the_stylesheet_keeps_the_brand_palette(qtbot):
    css = _window(qtbot).styleSheet()
    assert theme.COLORS["primary"] in css and theme.COLORS["bg_page"] in css
