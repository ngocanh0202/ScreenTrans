"""What every page of the window has in common, those of the menu and those opened inside it: they come to rest at every
size, and are drawn in one typeface."""
import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QEventLoop, QObject, QRect
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QComboBox, QLabel, QLineEdit,
                               QListView, QPlainTextEdit, QTableWidget)

from app.gui.main_window import MainWindow
from app.gui.settings_dialog import SettingsValues
from app.gui.settings_page import SettingsPage
from app.gui.terms_dialog import TermsDialog
from app.gui.theme import SETTINGS_GROUPS
from test_form_rows import _history, _models, _subtitles
from test_home_page import OCR_OPTIONS, READY, START

GROUPS = [f"settings {group}" for group, _ in SETTINGS_GROUPS]
CHILD_PAGES = ["terms", "models", "subtitles"]
PAGES = ["home", "home start", "history", *GROUPS, *CHILD_PAGES]


def _open(qtbot, tmp_path, name):
    """(window, page), the page in front with as much on it as it can have."""
    window = MainWindow(QIcon(), OCR_OPTIONS)
    qtbot.addWidget(window)
    window._available = lambda: QRect(0, 0, 3000, 2000)
    key, _, part = name.partition(" ")
    if key == "home":
        page = window.home
        window.render(START if part else READY)
        if not part:
            page.preview.set_frame(Image.new("RGB", (1600, 900), "white"))
    elif key in CHILD_PAGES:
        page = (TermsDialog([("Old Tobin", None, True)]) if key == "terms" else
                _models(qtbot, tmp_path) if key == "models" else _subtitles(qtbot))
        window.push_page(page, key, "Trang", lambda _: None)
    else:
        page = (_history(qtbot, tmp_path) if key == "history" else
                SettingsPage(SettingsValues(1.0, {"Dịch vùng": "Ctrl+Alt+T"}, style="match"), "Lantern Road"))
        window.set_page(key, page)
        window.show_page(key)
        if part:
            page.show_group(part)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    QApplication.processEvents()
    return window, page


class _Resizes(QObject):
    """Counts how often anything in the app gets another size."""
    count = 0

    def eventFilter(self, watched, event):
        self.count += event.type() == QEvent.Resize
        return False


@pytest.mark.parametrize("name", PAGES)
def test_every_page_comes_to_rest_at_every_size(qtbot, tmp_path, name):
    """Whether a page scrolls must not change its width: with a height that follows the width the scroll bar came and
    went for ever."""
    window, _ = _open(qtbot, tmp_path, name)
    resizes = _Resizes()
    QApplication.instance().installEventFilter(resizes)
    try:
        for width in (900, 942, 950, 1040, 1120, 1300):
            # from taller and from shorter to each height, and both ways step by step
            for height in (1000, 720, 600, 720, 1000, 740, 600, 745, 1000, *range(960, 600, -40), *range(620, 980, 40)):
                window.resize(width, height)
                for _ in range(12):
                    QApplication.processEvents(QEventLoop.AllEvents, 5)
                    before, resizes.count = resizes.count, 0
                    if before == 0:
                        break
                assert before == 0, (width, height)
    finally:
        QApplication.instance().removeEventFilter(resizes)


@pytest.mark.parametrize("name", PAGES)
def test_every_page_is_drawn_in_the_typeface_of_the_menu(qtbot, tmp_path, name):
    window, page = _open(qtbot, tmp_path, name)
    menu = window.nav.buttons["home"].font().family()
    texts = [w for kind in (QLabel, QAbstractButton, QComboBox, QLineEdit, QPlainTextEdit, QAbstractSpinBox, QListView,
                            QTableWidget) for w in page.findChildren(kind)]
    assert len(texts) > 3
    assert {w.font().family() for w in texts} == {menu}
    plain = [w.font() for w in texts if type(w) is QLabel and w.objectName() == "field"]
    assert {font.pointSize() for font in plain} <= {window.font().pointSize()}
