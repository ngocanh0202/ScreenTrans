"""A sentence as selectable words: click one word, shift-click or drag to select a run (glossary terms).
With the keyboard: Left / Right select a word, with Shift they extend the run."""
from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.gui.theme import COLORS
from app.text.terms import span, tokens

GAP_X, GAP_Y, PAD_X, PAD_Y = 4, 4, 5, 2


class WordPicker(QWidget):
    selectionChanged = Signal(str)

    def __init__(self, sentence: str, parent=None):
        super().__init__(parent)
        self._sel: tuple[int, int] | None = None
        self._anchor: int | None = None
        self._dragging = False
        self._rects: list[QRect] = []
        self._laid_for = -1
        self.setCursor(Qt.PointingHandCursor)
        sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)
        self.setFocusPolicy(Qt.StrongFocus)
        self.set_sentence(sentence)

    def set_sentence(self, sentence: str) -> None:
        self.clear_selection()
        self.tokens = tokens(sentence)
        self._laid_for, self._dragging = -1, False
        self.setAccessibleName(f"Câu gốc: {sentence}")
        self.updateGeometry()
        self.update()

    # ---- selection ----------------------------------------------------------------------------------------
    def selection(self) -> str:
        if self._sel is None:
            return ""
        a, b = self._sel
        return span(self.tokens, min(a, b), max(a, b))

    def clear_selection(self) -> None:
        if self._sel is not None:
            self._sel = self._anchor = None
            self.update()
            self.selectionChanged.emit("")

    def _select(self, a: int, b: int) -> None:
        self._sel = (a, b)
        self.update()
        self.selectionChanged.emit(self.selection())

    # ---- layout -------------------------------------------------------------------------------------------
    def _layout(self, width: int) -> list[QRect]:
        fm = QFontMetrics(self.font())
        rects, x, y = [], 0, 0
        h = fm.height() + 2 * PAD_Y
        for tok in self.tokens:
            w = min(fm.horizontalAdvance(tok) + 2 * PAD_X, width)
            if x > 0 and x + w > width:
                x, y = 0, y + h + GAP_Y
            rects.append(QRect(x, y, w, h))
            x += w + GAP_X
        return rects

    def _ensure_layout(self) -> None:
        if self._laid_for != self.width():
            self._rects = self._layout(max(self.width(), 50))
            self._laid_for = self.width()

    def word_rect(self, i: int) -> QRect:
        self._ensure_layout()
        return QRect(self._rects[i])

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        rects = self._layout(max(width, 50))
        return (rects[-1].bottom() + 1) if rects else 0

    def sizeHint(self) -> QSize:
        return QSize(400, self.heightForWidth(400))

    def resizeEvent(self, event):
        self._laid_for = -1
        super().resizeEvent(event)

    def _index_at(self, pos) -> int | None:
        self._ensure_layout()
        for i, r in enumerate(self._rects):
            if r.contains(pos):
                return i
        return None

    # ---- input / painting ---------------------------------------------------------------------------------
    def mousePressEvent(self, event):
        i = self._index_at(event.position().toPoint())
        if i is None:
            return
        if event.modifiers() & Qt.ShiftModifier and self._anchor is not None:
            self._select(self._anchor, i)
        else:
            self._anchor = i
            self._select(i, i)
        self._dragging = True

    def mouseMoveEvent(self, event):
        if self._dragging and self._anchor is not None:
            i = self._index_at(event.position().toPoint())
            if i is not None and self._sel != (self._anchor, i):
                self._select(self._anchor, i)

    def mouseReleaseEvent(self, event):
        self._dragging = False

    def keyPressEvent(self, event):
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(event.key())
        if step is None or not self.tokens:
            super().keyPressEvent(event)
            return
        last = len(self.tokens) - 1
        at = self._sel[1] + step if self._sel is not None else (0 if step > 0 else last)
        at = max(0, min(last, at))
        if self._anchor is None or not event.modifiers() & Qt.ShiftModifier:
            self._anchor = at
        self._select(self._anchor, at)

    def paintEvent(self, event):
        self._ensure_layout()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        lo, hi = (min(self._sel), max(self._sel)) if self._sel else (-1, -2)
        for i, (tok, r) in enumerate(zip(self.tokens, self._rects)):
            chosen = lo <= i <= hi
            if self.isEnabled():  # else it is only a text to read
                at = self._sel[1] if self._sel else 0
                p.setPen(QColor(COLORS["text_primary"]) if self.hasFocus() and i == at else Qt.NoPen)
                p.setBrush(QColor(COLORS["primary" if chosen else "bg_surface_elevated"]))
                p.drawRoundedRect(r.adjusted(0, 0, -1, -1), 4, 4)
            p.setPen(QColor(COLORS["text_on_primary" if chosen else "text_primary"]))
            p.drawText(r, Qt.AlignCenter, p.fontMetrics().elidedText(tok, Qt.ElideRight, r.width() - PAD_X))
