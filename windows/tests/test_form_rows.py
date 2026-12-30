"""The user's rule for forms: an input box always has a row of its own (its caption above it, its buttons below)."""
import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QComboBox, QLineEdit, QPlainTextEdit, QScrollBar,
                               QTextEdit, QWidget)

INPUTS = (QLineEdit, QComboBox, QAbstractSpinBox, QPlainTextEdit, QTextEdit)


def _shown(widget: QWidget, top: QWidget) -> bool:
    return widget.isVisibleTo(top) and widget.width() > 0 and widget.height() > 0


def _rect(widget: QWidget, top: QWidget) -> QRect:
    return QRect(widget.mapTo(top, QPoint(0, 0)), widget.size())


def _inside(widget: QWidget, ancestor: QWidget) -> bool:
    while widget is not None:
        if widget is ancestor:
            return True
        widget = widget.parentWidget()
    return False


def _row_mates(top: QWidget) -> list[tuple[str, str]]:
    """Each input with a widget beside it: something at the same height that is neither its container nor in it."""
    shown = [w for w in top.findChildren(QWidget) if _shown(w, top) and not isinstance(w, QScrollBar)
             and not w.objectName().startswith("qt_scrollarea_")]  # a scroll area's bar runs down the whole side
    found = []
    for field in shown:
        if not isinstance(field, INPUTS) or isinstance(field.parentWidget(), INPUTS):  # a spin box's own line edit
            continue
        band = _rect(field, top)
        for other in shown:
            if _inside(other, field) or _inside(field, other):
                continue
            box = _rect(other, top)
            beside = box.right() < band.left() or box.left() > band.right()
            if beside and box.top() < band.bottom() - 2 and box.bottom() > band.top() + 2:
                found.append((field.objectName() or field.accessibleName() or type(field).__name__,
                              getattr(other, "text", lambda: "")() or type(other).__name__))
    return found


def _show(qtbot, widget):
    widget.show()
    qtbot.waitExposed(widget)
    return widget


def _main_window(qtbot):
    from test_main_window import _window

    return _window(qtbot)


def _settings(qtbot):
    from app.gui.settings_dialog import SettingsValues
    from app.gui.settings_page import SettingsPage

    page = SettingsPage(SettingsValues(1.0, key_provider="gemini", saved_keys=("gemini", "google")), "Lantern Road")
    qtbot.addWidget(page)
    page.resize(948, 720)
    return page


def _models(qtbot, tmp_path):
    from test_models_dialog import _private_page, _Tokens

    return _private_page(qtbot, tmp_path, _Tokens("hf_read"))


def _history(qtbot, tmp_path):
    """With a sentence chosen and a term added: every row of the page is shown."""
    from app.gui.history_page import HistoryPage
    from app.history import HistoryStore

    store = HistoryStore(tmp_path / "history")
    store.add("g", "Go with Old Tobin.", "Đi với Old Tobin.", "", "one_shot")
    page = HistoryPage(store, str.title, lambda game: set())
    qtbot.addWidget(page)
    page.resize(948, 720)
    page.select(store.entries("g")[0])
    page.terms.add_suggestion(page.terms.suggestions.item(0))
    return page


def _source_picker(qtbot):
    from app.gui.source_picker import SourcePicker

    d = SourcePicker()
    qtbot.addWidget(d)
    return d


def _subtitles(qtbot, current=None):
    from test_subtitles_page import make

    return make(qtbot, current)[0]


@pytest.mark.parametrize("window", ["main_window", "settings", "models", "history", "source_picker", "subtitles"])
def test_every_input_box_has_a_row_of_its_own(qtbot, tmp_path, window):
    build = {"main_window": lambda: _main_window(qtbot), "settings": lambda: _settings(qtbot),
             "models": lambda: _models(qtbot, tmp_path), "history": lambda: _history(qtbot, tmp_path),
             "source_picker": lambda: _source_picker(qtbot), "subtitles": lambda: _subtitles(qtbot)}[window]
    top = _show(qtbot, build())
    if window == "main_window":
        top = top.stack  # the menu runs down the side of every page
    if window == "settings":
        for group, provider in (("translator", ""), ("display", ""), ("ocr", ""), ("keys", "gemini"), ("keys", "kaggle"),
                                ("data", "")):  # the others have nothing to fill in
            top.show_group(group)
            if provider:
                top.show_provider(provider)
            QApplication.processEvents()  # laid out
            column = top.stack.currentWidget().widget()
            assert any(_shown(w, column) for w in column.findChildren(QWidget) if isinstance(w, INPUTS)), group
            assert _row_mates(column) == [], group
        return
    columns = [top.main, top.side] if window == "history" else [top]  # the list stands beside what is chosen in it
    for column in columns:
        assert any(_shown(w, column) for w in column.findChildren(QWidget) if isinstance(w, INPUTS))
        assert _row_mates(column) == []
