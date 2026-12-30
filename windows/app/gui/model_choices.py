"""Lists of translators: items with a small status line under their name."""
from PySide6.QtCore import QMargins, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QStyle, QStyledItemDelegate, QStyleOptionViewItem

STATUS_ROLE = Qt.UserRole + 1  # the small line under an item: "Chưa tải · 300 MB", "Đã có khóa · Đang dùng"


class _StatusDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index) -> None:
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
        if index.data(STATUS_ROLE):
            size.setHeight(option.fontMetrics.height() * 2 + 10)
        return size


def _use_delegate(combo: QComboBox) -> None:
    if not isinstance(combo.itemDelegate(), _StatusDelegate):
        combo.setItemDelegate(_StatusDelegate(combo))


def add_status_item(combo: QComboBox, label: str, data, status: str) -> None:
    """An item that shows `status` in small muted text under its name in the open list."""
    _use_delegate(combo)
    combo.addItem(label, data)
    set_status_item(combo, combo.count() - 1, label, status)


def set_status_item(combo: QComboBox, row: int, label: str, status: str) -> None:
    """Change what an item says, without touching the list around it (it may be open)."""
    for role, text in ((Qt.DisplayRole, label), (STATUS_ROLE, status),
                       (Qt.ToolTipRole, f"{label}\n{status}" if status else label),
                       (Qt.AccessibleTextRole, f"{label}, {status}" if status else label)):
        if combo.itemData(row, role) != text:
            combo.setItemData(row, text, role)
