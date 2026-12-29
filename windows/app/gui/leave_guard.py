"""Nothing typed on a page is lost without a question: the one question that stands before whatever would drop it."""
from collections.abc import Callable

from PySide6.QtWidgets import QMessageBox, QWidget

from app.gui.icons import outline_icon


class LeaveGuard:
    def __init__(self, page: QWidget, title: str, text: Callable[[], str], unsaved: Callable[[], bool],
                 save: Callable[[], bool], drop: Callable[[], None] = lambda: None,
                 answered: Callable[[], None] = lambda: None):
        """`save()` tells whether all of it was saved; `drop()` puts back what is saved; `answered()` comes last."""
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
        save = box.addButton("Lưu", QMessageBox.AcceptRole)
        drop = box.addButton("Bỏ thay đổi", QMessageBox.DestructiveRole)
        stay = box.addButton("Ở lại", QMessageBox.RejectRole)
        for button, icon in ((save, "check"), (drop, "delete"), (stay, "arrow_back")):
            button.setIcon(outline_icon(icon))
        box.setEscapeButton(stay)
        box.setDefaultButton(save)

        def answered() -> None:
            then, self.question, self._after = self._after, None, None
            clicked = box.clickedButton()
            box.deleteLater()
            if clicked is drop:
                self._drop()
                then()
            elif clicked is save and self._save():
                then()
            self._answered()

        box.finished.connect(answered)
        box.open()  # never exec(): translations go on behind it
