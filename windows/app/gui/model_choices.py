"""Translation selectors: group headings, and items with a small status line under their name."""
from PySide6.QtCore import QMargins, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from app.gui.theme import COLORS


CONNECTION_HEADING = _CONNECTION_HEADING = Qt.UserRole + 1
STATUS_ROLE = Qt.UserRole + 2  # the small line under an item: "Chưa tải · 300 MB", "Đã có khóa · Đang dùng cho Live"


class _ConnectionDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index) -> None:
        if index.data(_CONNECTION_HEADING):
            heading = QStyleOptionViewItem(option)
            self.initStyleOption(heading, index)
            painter.save()
            painter.fillRect(heading.rect, QColor(COLORS["bg_surface"]))
            painter.setFont(heading.font)
            painter.setPen(QColor(COLORS["primary"]))
            content = heading.rect.marginsRemoved(QMargins(8, 0, 8, 0))
            painter.drawText(content, Qt.AlignLeft | Qt.AlignVCenter, heading.text)
            painter.restore()
            return
        status = index.data(STATUS_ROLE)
        if not status:
            super().paint(painter, option, index)
            return
        item = QStyleOptionViewItem(option)
        self.initStyleOption(item, index)
        name, item.text = item.text, ""
        style = item.widget.style() if item.widget is not None else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, item, painter, item.widget)  # background, selection, icon
        selected = bool(item.state & QStyle.State_Selected)
        content = style.subElementRect(QStyle.SE_ItemViewItemText, item, item.widget).marginsRemoved(QMargins(4, 3, 8, 3))
        top, bottom = content.adjusted(0, 0, 0, -content.height() // 2), content.adjusted(0, content.height() // 2, 0, 0)
        painter.save()
        painter.setFont(item.font)
        palette = item.palette  # the view's own colours: right on the dark home page and on a light page alike
        text = palette.color(QPalette.HighlightedText if selected else QPalette.Text)
        painter.setPen(text)
        painter.drawText(top, Qt.AlignLeft | Qt.AlignVCenter, item.fontMetrics.elidedText(name, Qt.ElideRight, top.width()))
        small = QFont(item.font)
        small.setPointSizeF(max(7.0, item.font.pointSizeF() - 1.5))
        painter.setFont(small)
        muted = QColor(text)
        muted.setAlpha(170)
        painter.setPen(muted)
        painter.drawText(bottom, Qt.AlignLeft | Qt.AlignVCenter, status)
        painter.restore()

    def sizeHint(self, option, index) -> QSize:
        size = super().sizeHint(option, index)
        if index.data(STATUS_ROLE) and not index.data(_CONNECTION_HEADING):
            size.setHeight(option.fontMetrics.height() * 2 + 10)
        return size


def _use_delegate(combo: QComboBox) -> None:
    if not isinstance(combo.itemDelegate(), _ConnectionDelegate):
        combo.setItemDelegate(_ConnectionDelegate(combo))


def use_status_delegate(view) -> None:
    """Headings and two-line items (STATUS_ROLE) in a list view too."""
    view.setItemDelegate(_ConnectionDelegate(view))


def add_connection_heading(combo: QComboBox, title: str) -> None:
    _use_delegate(combo)
    combo.addItem(title)
    item = combo.model().item(combo.count() - 1)
    item.setEnabled(False)
    item.setSelectable(False)
    item.setData(True, _CONNECTION_HEADING)
    font = combo.font()
    font.setBold(True)
    item.setFont(font)


def add_status_item(combo: QComboBox, label: str, data, status: str) -> None:
    """An item that shows `status` in small muted text under its name in the open list."""
    _use_delegate(combo)
    combo.addItem(label, data)
    combo.setItemData(combo.count() - 1, status, STATUS_ROLE)
    combo.setItemData(combo.count() - 1, f"{label}\n{status}" if status else label, Qt.ToolTipRole)
