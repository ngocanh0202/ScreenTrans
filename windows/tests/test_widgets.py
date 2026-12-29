"""The reusable widgets of the new window: menu, segmented choice, stepper, form row, sentence list, empty state."""
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontMetrics
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QVBoxLayout, QWidget

from app.gui import theme
from app.gui.widgets import (ElidedLabel, EmptyState, NavRail, Segmented, SentenceList, Stepper, _wrap, field,
                             stylesheet)
from app.history import Entry

LONG = "Cửa sổ có tên rất dài " * 20
ROWS = [Entry(3.0, "g", "The third line.", "Câu thứ ba."), Entry(2.0, "g", "The second line.", "Câu thứ hai.", edited=True),
        Entry(1.0, "g", "The first line.", "Câu thứ nhất.", kind="subtitle")]


def _shown(qtbot, widget, width=400, height=300):
    while QApplication.activeModalWidget() is not None:  # a dialog an earlier test left open keeps the focus
        QApplication.activeModalWidget().close()
    host = QWidget()
    host.setStyleSheet(stylesheet())
    QVBoxLayout(host).addWidget(widget)
    qtbot.addWidget(host)
    widget.keep = host  # qtbot holds no reference: the window lives as long as the widget under test
    host.resize(width, height)
    host.show()
    qtbot.waitExposed(host)
    host.activateWindow()
    qtbot.waitUntil(host.isActiveWindow)
    return host


def _emitted(signal):
    got = []
    signal.connect(got.append)
    return got


# ---- menu ---------------------------------------------------------------------------------------------------
def test_nav_rail_lists_the_entries_with_the_last_one_at_the_bottom(qtbot):
    rail = NavRail(theme.NAV)
    host = _shown(qtbot, rail, height=600)
    assert [(i, b.text()) for i, b in rail.buttons.items()] == theme.NAV
    tops = [b.mapTo(host, b.rect().topLeft()).y() for b in rail.buttons.values()]
    gaps = [b - a for a, b in zip(tops, tops[1:])]
    assert tops == sorted(tops) and gaps[-1] > 3 * gaps[0]  # Cài đặt sits apart, at the bottom
    assert all(not b.icon().isNull() for b in rail.buttons.values())


def test_nav_rail_reports_a_click_and_leaves_the_highlight_to_its_owner(qtbot):
    rail = NavRail(theme.NAV)
    _shown(qtbot, rail)
    rail.set_current("home")
    got = _emitted(rail.selected)
    rail.buttons["terms"].click()
    assert got == ["terms"]
    assert [i for i, b in rail.buttons.items() if b.isChecked()] == ["home"]  # the page may refuse to change
    rail.set_current("terms")
    assert [i for i, b in rail.buttons.items() if b.isChecked()] == ["terms"] and got == ["terms"]


def test_nav_rail_keyboard(qtbot):
    rail = NavRail(theme.NAV)
    _shown(qtbot, rail, height=600)
    rail.set_current("home")
    got = _emitted(rail.selected)
    ids = list(rail.buttons)
    rail.buttons["home"].setFocus()
    for expected in ids[1:]:
        qtbot.keyClick(rail.window().focusWidget(), Qt.Key_Tab)
        assert rail.buttons[expected].hasFocus()
    qtbot.keyClick(rail.buttons["settings"], Qt.Key_Down)
    assert rail.buttons["settings"].hasFocus()  # the last one: stays
    qtbot.keyClick(rail.buttons["settings"], Qt.Key_Up)
    assert rail.buttons["models"].hasFocus()
    qtbot.keyClick(rail.buttons["models"], Qt.Key_Home)
    assert rail.buttons["home"].hasFocus()
    qtbot.keyClick(rail.buttons["home"], Qt.Key_End)
    assert rail.buttons["settings"].hasFocus()
    assert got == []  # moving the focus opens nothing
    qtbot.keyClick(rail.buttons["settings"], Qt.Key_Space)
    assert got == ["settings"]


# ---- segmented choice ------------------------------------------------------------------------------------------
def test_segmented_emits_only_a_change_made_by_the_user(qtbot):
    choice = Segmented([("region", "Vùng"), ("screen", "Cả màn hình")])
    _shown(qtbot, choice)
    got = _emitted(choice.changed)
    choice.set_value("region")
    assert choice.value() == "region" and got == []
    choice.buttons["region"].click()
    assert got == [] and choice.buttons["region"].isChecked()
    choice.buttons["screen"].click()
    assert got == ["screen"] and choice.value() == "screen"
    choice.set_value("nonsense")  # e.g. a hand-edited file: nothing chosen, nothing raised
    assert not any(b.isChecked() for b in choice.buttons.values())


def test_segmented_is_one_tab_stop_with_arrow_keys(qtbot):
    choice = Segmented([("a", "Một"), ("b", "Hai"), ("c", "Ba")])
    after = QPushButton("sau")
    host = QWidget()
    box = QVBoxLayout(host)
    box.addWidget(choice)
    box.addWidget(after)
    _shown(qtbot, host)
    choice.set_value("b")
    got = _emitted(choice.changed)
    choice.setFocus()
    assert choice.buttons["b"].hasFocus()
    qtbot.keyClick(choice.buttons["b"], Qt.Key_Right)
    assert got == ["c"] and choice.buttons["c"].hasFocus()
    qtbot.keyClick(choice.buttons["c"], Qt.Key_Right)
    assert got == ["c"]
    qtbot.keyClick(choice.buttons["c"], Qt.Key_Left)
    assert got == ["c", "b"]
    qtbot.keyClick(choice.buttons["b"], Qt.Key_Tab)
    assert after.hasFocus()
    qtbot.keyClick(after, Qt.Key_Backtab)
    assert choice.buttons["b"].hasFocus()


def test_segmented_without_a_value_can_still_be_reached(qtbot):
    choice = Segmented([("a", "Một"), ("b", "Hai")])
    _shown(qtbot, choice)
    choice.setFocus()
    assert choice.buttons["a"].hasFocus()


# ---- stepper, form row -----------------------------------------------------------------------------------------
def test_stepper_moves_one_step_and_names_its_buttons(qtbot):
    got = []
    stepper = Stepper([(0.8, "80%"), (1.0, "100%"), (1.25, "125%")], got.append)
    _shown(qtbot, stepper)
    stepper.set_value(1.0)
    stepper.up.click()
    assert got == [1.25] and stepper.label.text() == "100%"  # the owner shows the new value once it is applied
    stepper.set_value(1.25)
    assert not stepper.up.isEnabled() and stepper.down.isEnabled()
    stepper.setAccessibleName("Cỡ chữ")
    assert stepper.down.accessibleName() == "Giảm: Cỡ chữ" and stepper.up.accessibleName() == "Tăng: Cỡ chữ"


def test_field_puts_the_label_above_and_the_notes_below(qtbot):
    combo, note = QComboBox(), QLabel("Đang dùng: opus-mt")
    row = field("Bộ dịch", combo, note)
    host = _shown(qtbot, row)
    caption = next(w for w in row.findChildren(QLabel) if w.text() == "Bộ dịch")
    top = [w.mapTo(host, w.rect().topLeft()).y() for w in (caption, combo, note)]
    assert top == sorted(top) and len(set(top)) == 3
    assert combo.width() == row.width()
    assert combo.accessibleName() == "Bộ dịch" and caption.buddy() is combo


def test_field_keeps_a_more_precise_accessible_name(qtbot):
    combo = QComboBox()
    combo.setAccessibleName("Bộ dịch cho Live")
    row = field("Live", combo)
    qtbot.addWidget(row)
    assert combo.accessibleName() == "Bộ dịch cho Live"


# ---- elided text -----------------------------------------------------------------------------------------------
def test_elided_label_keeps_the_full_text_in_a_tooltip(qtbot):
    label = ElidedLabel(LONG)
    host = _shown(qtbot, label, 200, 60)
    assert host.width() == 200  # a long text never widens the window
    shown = QLabel.text(label)
    assert shown.endswith("…") and label.fontMetrics().horizontalAdvance(shown) <= label.width()
    assert label.text() == LONG and LONG in label.toolTip() and label.accessibleName() == LONG
    label.setText("Ngắn")
    assert QLabel.text(label) == "Ngắn" and label.toolTip() == ""


def test_elided_label_never_reads_markup_from_a_window_title(qtbot):
    title = "<b>game</b> " * 40
    label = ElidedLabel(title)
    _shown(qtbot, label, 200, 60)
    assert label.textFormat() == Qt.PlainText and QLabel.text(label).startswith("<b>")
    assert "&lt;b&gt;" in label.toolTip()  # Qt guesses the format of a tooltip


# ---- sentences ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("columns", [False, True])
def test_sentence_list_opens_a_sentence_by_mouse_and_by_keyboard(qtbot, columns):
    sentences = SentenceList(columns=columns)
    _shown(qtbot, sentences)
    sentences.set_entries(ROWS)
    got = _emitted(sentences.activated)
    view = sentences.view
    index = view.model().index(1, 0)
    qtbot.mouseClick(view.viewport(), Qt.LeftButton, pos=view.visualRect(index).center())
    assert got == [ROWS[1]]
    sentences.setFocus()
    qtbot.keyClick(view, Qt.Key_Down)
    assert got == [ROWS[1]]
    qtbot.keyClick(view, Qt.Key_Return)
    assert got == [ROWS[1], ROWS[2]]


def test_sentence_list_describes_a_row_to_a_screen_reader(qtbot):
    sentences = SentenceList()
    qtbot.addWidget(sentences)
    sentences.set_entries(ROWS)
    model = sentences.view.model()
    spoken = [model.index(row, 0).data(Qt.AccessibleTextRole) for row in range(3)]
    assert spoken == ["Câu thứ ba. The third line.", "Câu thứ hai. The second line. Đã sửa",
                      "Câu thứ nhất. The first line. Phụ đề"]
    assert sentences.view.accessibleName()


def test_sentence_list_keeps_its_place_when_a_sentence_is_added(qtbot):
    rows = [Entry(float(100 - i), "g", f"Line {i}.", f"Câu {i}.") for i in range(100)]
    sentences = SentenceList()
    _shown(qtbot, sentences)
    sentences.set_entries(rows)
    view = sentences.view
    view.setCurrentIndex(view.model().index(40, 0))
    view.scrollTo(view.model().index(40, 0), view.ScrollHint.PositionAtTop)
    top = view.indexAt(view.viewport().rect().topLeft()).data(Qt.UserRole)
    sentences.set_entries([Entry(200.0, "g", "New.", "Mới."), *rows])
    assert view.currentIndex().data(Qt.UserRole) == rows[40]
    assert view.indexAt(view.viewport().rect().topLeft()).data(Qt.UserRole) == top
    view.scrollToTop()
    sentences.set_entries([Entry(300.0, "g", "Newer.", "Mới hơn."), *rows])
    assert view.verticalScrollBar().value() == 0  # at the top the newest sentence stays in sight


def test_sentence_list_never_scrolls_sideways(qtbot):
    sentences = SentenceList()
    _shown(qtbot, sentences, 240, 200)
    sentences.set_entries([Entry(1.0, "g", LONG, "<i>" + LONG)])
    assert sentences.view.horizontalScrollBar().maximum() == 0
    index = sentences.view.model().index(0, 0)
    assert "&lt;i&gt;" in index.data(Qt.ToolTipRole)
    sentences.set_entries([])
    assert sentences.view.model().rowCount() == 0


def test_rows_in_columns_make_the_list_as_high_as_they_need(qtbot):
    sentences = SentenceList(columns=True)
    _shown(qtbot, sentences, 500, 900)
    sentences.set_entries([Entry(1.0, "g", LONG, LONG), *ROWS])
    view = sentences.view
    assert view.verticalScrollBar().maximum() == 0 and view.horizontalScrollBar().maximum() == 0
    line = view.fontMetrics().height()
    heights = {view.visualRect(view.model().index(row, 0)).height() for row in range(4)}
    assert len(heights) == 1 and 2 * line < heights.pop() < 6 * line


def test_long_text_wraps_and_only_the_last_line_is_cut(qtbot):
    font = QApplication.font()
    width = QFontMetrics(font).horizontalAdvance("n" * 20)
    text = "one two \U0001F3AE three four five six seven eight nine ten eleven twelve"  # an emoji is two of Qt's characters
    lines = _wrap(text, font, width, 2)
    assert len(lines) == 2 and lines[-1].endswith("…") and "\U0001F3AE" in "".join(lines)
    assert text.startswith(lines[0]) and "�" not in "".join(lines)
    assert all(QFontMetrics(font).horizontalAdvance(line) <= width for line in lines)
    assert " ".join(_wrap(text, font, width, 50)) == text
    assert _wrap("", font, width, 2) in ([], [""])


def test_a_sentence_can_be_chosen_when_it_is_listed(qtbot):
    sentences = SentenceList()
    qtbot.addWidget(sentences)
    sentences.set_entries(ROWS)
    sentences.select(ROWS[2])
    assert sentences.view.currentIndex().row() == 2
    sentences.select(Entry(1.0, "other", "The first line.", "Câu thứ nhất.", kind="subtitle"))
    assert sentences.view.currentIndex().row() == 2


# ---- empty state ----------------------------------------------------------------------------------------------
def test_empty_state_with_and_without_an_action(qtbot):
    empty = EmptyState("Chưa có câu nào", "Dịch một câu rồi quay lại đây.", "Về Trang chính")
    _shown(qtbot, empty)
    clicks = []
    empty.clicked.connect(lambda: clicks.append(1))
    button = empty.findChild(QPushButton)
    assert button.text() == "Về Trang chính"
    button.click()
    assert clicks == [1]
    plain = EmptyState("Chưa có câu nào", "Dịch một câu rồi quay lại đây.")
    _shown(qtbot, plain)
    assert not [b for b in plain.findChildren(QPushButton) if b.isVisible()]


# ---- colours --------------------------------------------------------------------------------------------------
def test_stylesheet_uses_only_token_colours():
    css = stylesheet()
    assert "$" not in css
    assert set(re.findall(r"#[0-9A-Fa-f]{6}\b", css)) <= set(theme.COLORS.values())


def _luminance(colour):
    parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in QColor(colour).getRgbF()[:3]]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


@pytest.mark.parametrize(("text", "ground"), [
    ("text_primary", "bg_page"), ("text_secondary", "bg_page"), ("text_secondary", "bg_surface"),
    ("text_secondary", "bg_surface_elevated"), ("primary", "bg_page"), ("text_primary", "border"),
    ("text_on_primary", "primary"), ("text_on_primary", "accent_hover"), ("success_text", "bg_surface_elevated"),
])
def test_text_contrast(text, ground):
    a, b = sorted((_luminance(theme.COLORS[text]), _luminance(theme.COLORS[ground])), reverse=True)
    assert (a + 0.05) / (b + 0.05) >= 4.5


def test_the_selection_survives_other_spacing_of_the_same_sentence(qtbot):
    sentences = SentenceList()
    _shown(qtbot, sentences)
    sentences.set_entries(ROWS)
    sentences.view.setCurrentIndex(sentences.view.model().index(1, 0))
    sentences.set_entries([Entry(9.0, "g", "The  second line. ", "Câu thứ hai.", edited=True), ROWS[0], ROWS[2]])
    assert sentences.view.currentIndex().row() == 0
