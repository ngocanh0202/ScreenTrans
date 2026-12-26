"""The user's rule for forms: an input box always has a row of its own (its caption above it, its buttons below)."""
import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit, QScrollBar, QTextEdit, QWidget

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
    from app.gui.settings_dialog import SettingsDialog, SettingsValues

    d = SettingsDialog(SettingsValues(1.0, "opus-mt-en-vi", one_shot_provider="gemini", live_provider="gemini",
                                      engine="gemini", saved_keys=("gemini", "google")))
    qtbot.addWidget(d)
    return d


def _models(qtbot, tmp_path):
    from test_models_dialog import _private_dialog, _Tokens

    return _private_dialog(qtbot, tmp_path, _Tokens("hf_read"))


def _correct(qtbot):
    from test_correct_dialog import SEGS
    from app.gui.correct_dialog import CorrectDialog

    d = CorrectDialog(SEGS)
    qtbot.addWidget(d)
    return d


def _source_picker(qtbot):
    from app.gui.source_picker import SourcePicker

    d = SourcePicker()
    qtbot.addWidget(d)
    return d


def _subtitles(qtbot):
    from test_subtitles_page import make

    return make(qtbot)[0]


@pytest.mark.parametrize("window", ["main_window", "settings", "models", "correct", "source_picker", "subtitles"])
def test_every_input_box_has_a_row_of_its_own(qtbot, tmp_path, window):
    build = {"main_window": lambda: _main_window(qtbot), "settings": lambda: _settings(qtbot),
             "models": lambda: _models(qtbot, tmp_path), "correct": lambda: _correct(qtbot),
             "source_picker": lambda: _source_picker(qtbot), "subtitles": lambda: _subtitles(qtbot)}[window]
    top = _show(qtbot, build())
    if window == "main_window":
        top = top.stack  # the menu runs down the side of every page
    assert _row_mates(top) == []
