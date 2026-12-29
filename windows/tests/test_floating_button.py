import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QMouseEvent


def test_floating_button_created_and_shows(qtbot):
    from app.gui.floating_button import FloatingButton

    btn = FloatingButton()
    qtbot.addWidget(btn)
    btn.show()
    qtbot.waitExposed(btn)
    assert btn.isVisible()
    assert btn.size().width() == 44
    assert btn.size().height() == 44


def test_floating_button_emits_click(qtbot):
    from app.gui.floating_button import FloatingButton

    clicks = []
    btn = FloatingButton()
    btn.clicked.connect(lambda: clicks.append(1))
    qtbot.addWidget(btn)
    btn.show()

    event = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPoint(22, 22), btn.mapToGlobal(QPoint(22, 22)),
                        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    btn.mousePressEvent(event)
    assert len(clicks) == 1


def test_floating_button_hides_on_hide(qtbot) -> None:
    from app.gui.floating_button import FloatingButton

    btn = FloatingButton()
    qtbot.addWidget(btn)
    btn.show()
    assert btn.isVisible()
    btn.hide()
    assert not btn.isVisible()


def test_floating_button_is_the_app_icon(qtbot):
    from app.gui.floating_button import FloatingButton

    btn = FloatingButton()
    qtbot.addWidget(btn)
    image = btn.grab().toImage()
    size = image.width()
    bar = image.pixelColor(size // 2, int(size * 0.36))  # the T's bar
    assert min(bar.red(), bar.green(), bar.blue()) > 200, bar.name()
    corner = image.pixelColor(int(size * 52 / 256), int(size * 76 / 256))  # a capture corner
    assert (corner.red(), corner.green() // 16, corner.blue() < 60) == (255, 152 // 16, True), corner.name()
