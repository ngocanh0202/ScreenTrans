"""What every page of the window has in common, those of the menu and the groups of the settings: they come to rest at every
size, and are drawn in one typeface."""
import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QEventLoop, QObject, QRect, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QComboBox, QLabel, QLineEdit,
                               QListView, QPlainTextEdit, QPushButton, QTableWidget, QVBoxLayout, QWidget)

from app.gui.main_window import MainWindow
from app.gui.settings_dialog import SettingsValues
from app.gui.settings_page import SettingsPage
from app.gui.terms_dialog import TermsPage
from app.gui.theme import SETTINGS_GROUPS
from app.gui.widgets import PageArea
from test_form_rows import _history, _models, _subtitles
from test_home_page import OCR_OPTIONS, READY, START
from test_subtitles_page import FILE

GROUPS = [f"settings {group}" for group, _ in SETTINGS_GROUPS]
PAGES = ["home", "home start", "history", "terms", "terms empty", "models", "subtitles", "subtitles attached", *GROUPS]


def _terms(qtbot, rows):
    page = TermsPage()
    qtbot.addWidget(page)
    page.show_terms("lantern.exe", "Lantern Road", rows)
    return page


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
    else:
        page = {"history": lambda: _history(qtbot, tmp_path), "models": lambda: _models(qtbot, tmp_path),
                "terms": lambda: _terms(qtbot, [] if part else [("Old Tobin", None, True)] * 12),
                "subtitles": lambda: _subtitles(qtbot, FILE if part else None),
                "settings": lambda: SettingsPage(SettingsValues(1.0, {"Dịch vùng": "Ctrl+Alt+T"}, style="match"),
                                                 "Lantern Road")}[key]()
        window.set_page(key, page)
        window.show_page(key)
        if key == "settings":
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
def test_nothing_on_a_page_is_cut_off_at_its_right(qtbot, tmp_path, name):
    window, page = _open(qtbot, tmp_path, name)
    areas = [a for a in ([page] if isinstance(page, PageArea) else page.findChildren(PageArea)) if a.isVisible()]
    for area in areas:
        assert area.widget().width() <= area.viewport().width()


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


@pytest.mark.parametrize("ends", ["setEnabled", "setVisible"])
def test_a_button_that_ends_with_its_own_click_does_not_scroll_the_page(qtbot, ends):
    """Its focus would go on to the next control, wherever that is, and the page with it."""
    content = QWidget()
    box = QVBoxLayout(content)
    pressed, far = QPushButton("Tải về"), QPushButton("Xa")
    box.addWidget(pressed)
    box.addSpacing(2000)
    box.addWidget(far)
    area = PageArea(content)
    qtbot.addWidget(area)
    area.resize(300, 300)
    area.show()
    area.activateWindow()
    pressed.setFocus()
    qtbot.waitUntil(pressed.hasFocus)
    getattr(pressed, ends)(False)
    assert area.verticalScrollBar().value() == 0 and not far.hasFocus()
    getattr(pressed, ends)(True)
    pressed.setFocus()
    qtbot.keyClick(pressed, Qt.Key_Tab)  # the user goes on: the page follows
    assert far.hasFocus() and area.verticalScrollBar().value() > 0
