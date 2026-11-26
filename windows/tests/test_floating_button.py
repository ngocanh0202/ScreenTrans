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

    event = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPoint(22, 22), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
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
