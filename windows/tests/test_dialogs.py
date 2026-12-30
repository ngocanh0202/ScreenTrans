"""The windows of our own besides the main one, and every question: the shared look, and Vietnamese buttons."""
import re
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtWidgets import QLabel

from app.gui.icons import outline_icon
from app.gui.source_picker import RegionPicker, SourcePicker
from app.gui.theme import SPACE
from app.gui.update_dialog import UpdateDialog
from app.gui.widgets import PageArea, stylesheet
from app.screen_session import CaptureSource
from app.wgc_capture import CaptureFrame

GUI = Path(__file__).resolve().parents[1] / "app"


def _build(name):
    if name == "source":
        return SourcePicker()
    if name == "region":
        return RegionPicker(CaptureFrame("w", 1, (0, 0, 320, 180), 1, Image.new("RGB", (320, 180))))
    return UpdateDialog("abc1234", lambda: None, lambda: None, notes="- Sửa lỗi")


@pytest.mark.parametrize("name,buttons,primary", [
    ("source", {"Chọn nguồn", "Hủy", "Làm mới danh sách"}, "Chọn nguồn"),
    ("region", {"Dùng vùng này", "Hủy"}, "Dùng vùng này"),
    ("update", {"Cập nhật ngay", "Để sau"}, "Cập nhật ngay")])
def test_a_dialog_has_the_shared_look(qtbot, name, buttons, primary):
    from PySide6.QtWidgets import QPushButton

    dialog = _build(name)
    qtbot.addWidget(dialog)
    dialog.show()
    shown = {b.text(): b for b in dialog.findChildren(QPushButton) if b.isVisible()}
    assert dialog.styleSheet() == stylesheet() and set(shown) == buttons
    assert [text for text, b in shown.items() if b.property("role") == "primary"] == [primary]
    assert not any(b.icon().isNull() for b in shown.values())
    for button in shown.values():
        button.setEnabled(True)
    icon = shown[primary].icon().pixmap(16, 16).toImage()
    assert icon == outline_icon(_icon_of(primary), on_primary=True).pixmap(16, 16).toImage()  # dark on the orange


def _icon_of(text):
    return "download" if text == "Cập nhật ngay" else "check"


def test_the_filter_of_the_sources_has_its_label(qtbot):
    dialog = SourcePicker()
    qtbot.addWidget(dialog)
    assert "Loại nguồn" in [label.text() for label in dialog.findChildren(QLabel)]


def test_no_source_says_what_to_do(qtbot):
    dialog = SourcePicker()
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.set_sources([])
    assert dialog.nothing.isVisible() and not dialog.sources.isVisible() and not dialog.confirm.isEnabled()
    dialog.set_sources([CaptureSource("w", "window", "Lantern Road", (0, 0, 320, 180))])
    assert dialog.sources.isVisible() and not dialog.nothing.isVisible()


def test_the_update_says_where_it_goes_on(qtbot):
    dialog = UpdateDialog("<b>1</b>", lambda: None, lambda: None)
    qtbot.addWidget(dialog)
    said = " ".join(label.text() for label in dialog.findChildren(QLabel))
    assert "&lt;b&gt;1&lt;/b&gt;" in said and "Cài đặt → Cập nhật" in said
    assert "Cài đặt → Cập nhật" in dialog.defer_button.toolTip()


def test_no_button_comes_with_an_english_text():
    """Qt names its standard buttons in English: one that is used is given a text of its own."""
    for path in GUI.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"QMessageBox\.(question|warning|information|critical|Yes|No|Ok|Cancel|Save)\b", text), path
        for button in set(re.findall(r"QDialogButtonBox\.(\w+)", text)) - {"ResetRole", "AcceptRole", "RejectRole"}:
            assert re.search(rf"QDialogButtonBox\.{button}\)\.setText|button\(QDialogButtonBox\.{button}\)\n", text), (path, button)


def test_long_notes_of_an_update_end_above_the_buttons(qtbot):
    dialog = UpdateDialog("abc1234", lambda: None, lambda: None, notes="\n".join(f"- Thay đổi {n}" for n in range(40)))
    qtbot.addWidget(dialog)
    dialog.open()
    dialog.resize(dialog.minimumSizeHint())  # what Qt opens it at on a small or scaled screen
    qtbot.wait(20)
    area = dialog.findChild(PageArea)
    assert area.geometry().bottom() + SPACE["s"] <= dialog.update_button.geometry().top()
