"""The questions of a page: nothing typed on it is lost, and nothing is deleted, without one."""
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QWidget

from app.gui.icons import outline_icon


def confirm_delete(page: QWidget, title: str, text: str, yes: str, go: Callable[[], None]) -> None:
    """Do `go()` when the user presses `yes`."""
    box = QMessageBox(QMessageBox.NoIcon, title, text, parent=page)
    box.setTextFormat(Qt.PlainText)
    delete = box.addButton(yes, QMessageBox.DestructiveRole)
    keep = box.addButton("Không xóa", QMessageBox.RejectRole)
    delete.setIcon(outline_icon("delete"))
    keep.setIcon(outline_icon("arrow_back"))
    box.setEscapeButton(keep)
    box.setDefaultButton(keep)

    def answered() -> None:
        clicked = box.clickedButton()
        box.deleteLater()
        if clicked is delete:
            go()

    box.finished.connect(answered)
    box.open()  # never exec(): translations go on behind it


class LeaveGuard:
    def __init__(self, page: QWidget, title: str, text: Callable[[], str], unsaved: Callable[[], bool],
                 save: Callable[[], bool] | None = None, drop: Callable[[], None] = lambda: None,
                 answered: Callable[[], None] = lambda: None):
        """`save()` tells whether all of it was saved, None: this page cannot save it; `drop()` puts back what is
        saved; `answered()` comes last."""
        self._page, self._title, self._text, self._unsaved = page, title, text, unsaved
        self._save, self._drop, self._answered = save, drop, answered
        self.question: QMessageBox | None = None
        self._after: Callable[[], None] | None = None

    def leave_for(self, go: Callable[[], None]) -> None:
        """As leave(), for something that ends the page, such as quitting: it takes over an open question."""
        if self.question is not None:
            self._after = go
        self.leave(go)

    def leave(self, go: Callable[[], None]) -> None:
        """Do what drops the text; first ask what becomes of it, when there is any."""
        if self.question is not None:  # one question is enough
            self.question.raise_()
            return
        if not self._unsaved():
            go()
            return
        self._after = go
        box = self.question = QMessageBox(QMessageBox.NoIcon, self._title, self._text(), parent=self._page)
        box.setTextFormat(Qt.PlainText)  # it may name a game
        save = box.addButton("Lưu", QMessageBox.AcceptRole) if self._save is not None else None
        drop = box.addButton("Bỏ thay đổi", QMessageBox.DestructiveRole)
        stay = box.addButton("Ở lại", QMessageBox.RejectRole)
        for button, icon in ((save, "check"), (drop, "delete"), (stay, "arrow_back")):
            if button is not None:
                button.setIcon(outline_icon(icon))
        box.setEscapeButton(stay)
        box.setDefaultButton(save or stay)

        def answered() -> None:
            then, self.question, self._after = self._after, None, None
            clicked = box.clickedButton()
            box.deleteLater()
            if clicked is drop:
                self._drop()
                then()
            elif save is not None and clicked is save and self._save():
                then()
            self._answered()

        box.finished.connect(answered)
        box.open()  # never exec(): translations go on behind it
