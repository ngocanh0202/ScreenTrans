"""Shared section headings for translation selectors."""
from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QStyledItemDelegate, QStyleOptionViewItem

from app.gui.theme import COLORS


_CONNECTION_HEADING = Qt.UserRole + 1


class _ConnectionDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index) -> None:
        if not index.data(_CONNECTION_HEADING):
            super().paint(painter, option, index)
            return
        heading = QStyleOptionViewItem(option)
        self.initStyleOption(heading, index)
        painter.save()
        painter.fillRect(heading.rect, QColor(COLORS["bg_surface"]))
        painter.setFont(heading.font)
        painter.setPen(QColor(COLORS["primary"]))
        content = heading.rect.marginsRemoved(QMargins(8, 0, 8, 0))
        painter.drawText(content, Qt.AlignLeft | Qt.AlignVCenter, heading.text)
        painter.restore()


def add_connection_heading(combo: QComboBox, title: str) -> None:
    if not isinstance(combo.itemDelegate(), _ConnectionDelegate):
        combo.setItemDelegate(_ConnectionDelegate(combo))
    combo.addItem(title)
    item = combo.model().item(combo.count() - 1)
    item.setEnabled(False)
    item.setSelectable(False)
    item.setData(True, _CONNECTION_HEADING)
    font = combo.font()
    font.setBold(True)
    item.setFont(font)
