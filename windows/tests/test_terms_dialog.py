"""The terms page: the game's own glossary, what is typed in it, and nothing lost without a question."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QLineEdit

from app.gui.terms_dialog import TermsPage

ROWS = [("Lantern Road", None, True), ("ferryman", "người lái đò", False)]


def _page(qtbot, rows=ROWS, answer=None):
    page = TermsPage()
    qtbot.addWidget(page)
    saved = []
    page.saved.connect(lambda game, given: (saved.append((game, given)), answer and answer(page)))
    page.show_terms("lantern.exe", "Lantern Road Tales", rows)
    page.resize(728, 600)
    page.show()
    qtbot.waitExposed(page)
    return page, saved


def _type(page, row, column, text):
    """As the user does: in the cell, not yet confirmed with Enter."""
    page.table.setCurrentCell(row, column)
    page.table.editItem(page.table.item(row, column))
    box = page.table.findChild(QLineEdit)
    box.setText(text)
    box.textEdited.emit(text)
    return box


def _answer(page, text):
    box = page._guard.question
    next(b for b in box.buttons() if b.text() == text).click()


def test_the_terms_of_the_game_are_listed_and_cleaned(qtbot):
    page, saved = _page(qtbot)
    assert "Lantern Road Tales" in page.game_line.text()
    assert page.rows() == ROWS and not page.unsaved() and not page.save_row.save_button.isEnabled()
    page.add_row()
    assert not page.unsaved()  # an empty row is nothing yet
    page.table.item(2, 0).setText("  lantern road ")
    page.table.item(2, 1).setText("Đường Đèn Lồng")
    page.save_row.save_button.click()
    assert saved == [("lantern.exe", [("lantern road", "Đường Đèn Lồng", True), ("ferryman", "người lái đò", False)])]
    assert not page.unsaved() and page.table.rowCount() == 2  # shown as they were saved
    assert "Đã lưu" in page.save_row.note.text()


def test_the_text_of_an_open_cell_counts(qtbot):
    page, saved = _page(qtbot)
    _type(page, 1, 1, "bác lái đò")
    assert page.unsaved() and page.save_row.save_button.isEnabled()
    page.save()
    assert saved[0][1][1] == ("ferryman", "bác lái đò", False)


def test_typing_that_is_taken_back_with_esc_is_nothing_to_save(qtbot):
    page, _ = _page(qtbot)
    box = _type(page, 1, 1, "bác lái đò")
    assert page.save_row.save_button.isEnabled()
    qtbot.keyClick(box, Qt.Key_Escape)
    assert not page.unsaved()
    assert not page.save_row.save_button.isEnabled() and not page.save_row.discard_button.isEnabled()


def test_a_failed_save_keeps_every_row(qtbot):
    page, saved = _page(qtbot, answer=lambda page: page.not_saved())
    page.add_row()
    _type(page, 2, 0, "Mira")
    assert page.save() is False
    assert page.rows()[-1] == ("Mira", None, True) and page.unsaved()
    assert "Không lưu được" in page.save_row.note.text()


def test_a_translation_without_its_source_is_not_dropped_silently(qtbot):
    page, saved = _page(qtbot)
    page.add_row()
    page.table.item(2, 1).setText("ngọn đèn")
    assert page.unsaved() and page.save() is False and saved == []
    assert "Từ gốc" in page.save_row.note.text() and page.table.item(2, 1).text() == "ngọn đèn"


def test_the_selected_rows_can_be_removed_and_put_back(qtbot):
    page, _ = _page(qtbot)
    page.table.clearSelection()
    assert not page.remove_button.isEnabled()
    page.table.selectRow(0)
    page.remove_button.click()
    assert [r[0] for r in page.rows()] == ["ferryman"] and page.unsaved()
    page.save_row.discard_button.click()
    assert page.rows() == ROWS and not page.unsaved()


def test_a_game_without_terms_says_what_to_do(qtbot):
    page, _ = _page(qtbot, rows=[])
    assert page.empty.isVisible() and not page.table.isVisible() and not page.save_row.isVisible()
    assert page.empty.title.text() == "Game này chưa có thuật ngữ."
    assert page.empty.text.text() == "Thêm tên riêng để giữ nguyên khi dịch."
    page.empty.button.click()
    assert page.table.isVisible() and not page.empty.isVisible() and page.table.rowCount() == 1
    assert page.table.state() == QAbstractItemView.EditingState  # ready to type


def test_the_last_term_can_be_removed_and_saved(qtbot):
    page, saved = _page(qtbot, rows=ROWS[:1])
    page.table.selectRow(0)
    page.remove_button.click()
    assert page.save_row.isVisible() and page.unsaved()  # not the empty page yet: it is not saved
    page.save_row.save_button.click()
    assert saved == [("lantern.exe", [])] and page.empty.isVisible()


def test_leaving_asks_first(qtbot):
    page, saved = _page(qtbot)
    left = []
    page.leave_for(lambda: left.append(1))
    assert left == [1]
    _type(page, 0, 1, "Đường Đèn Lồng")
    page.leave_for(lambda: left.append(2))
    _answer(page, "Ở lại")
    assert left == [1] and page.unsaved()
    page.leave_for(lambda: left.append(3))
    _answer(page, "Lưu")
    assert left == [1, 3] and len(saved) == 1
    page.table.item(0, 1).setText("Phố Đèn")
    page.leave_for(lambda: left.append(4))
    _answer(page, "Bỏ thay đổi")
    assert left[-1] == 4 and len(saved) == 1 and page.rows()[0][1] == "Đường Đèn Lồng"


def test_a_file_that_cannot_be_read_is_no_empty_page(qtbot):
    page, _ = _page(qtbot)
    page.show_unread("lantern.exe", "Lantern Road Tales")
    assert page.unread.isVisible() and not page.empty.isVisible() and not page.table.isVisible()
    asked = []
    page.read_again.connect(lambda: asked.append(1))
    page.unread.button.click()
    assert asked == [1] and not page.unsaved()


def test_the_table_has_no_row_header_and_lets_tab_through(qtbot):
    page, _ = _page(qtbot)
    assert not page.table.verticalHeader().isVisible() and not page.table.tabKeyNavigation()
    assert page.table.accessibleName()
