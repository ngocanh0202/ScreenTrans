"""Terms taken from a source sentence (TermEditor), as the history page uses it."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from app.gui.correct_dialog import TermEditor, parse_terms

LONG = "Ms. Z, please walk Madam Constantine through this section."


@pytest.fixture
def editor(qtbot):
    host, editor = QWidget(), TermEditor()
    box = QVBoxLayout(host)
    box.addWidget(editor.picker)
    box.addWidget(editor)
    qtbot.addWidget(host)
    host.resize(420, 500)
    host.show()
    qtbot.waitExposed(host)
    editor.host = host
    editor.set_sentence(LONG)
    return editor


def click(qtbot, picker, i, shift=False):
    qtbot.mouseClick(picker, Qt.LeftButton, Qt.ShiftModifier if shift else Qt.NoModifier, picker.word_rect(i).center())


def test_terms_keep_or_map():
    assert parse_terms("Arcanist =\nVertin = Vertin\n\nno equals sign\n = x\nStorm = Bão") == [
        ("Arcanist", None), ("Vertin", "Vertin"), ("Storm", "Bão")]


def test_pick_words_then_keep_them(qtbot, editor):
    picker = editor.picker
    assert not editor.keep_button.isEnabled() and not editor.target.isEnabled()
    click(qtbot, picker, 4)
    assert picker.selection() == "Madam"
    click(qtbot, picker, 5, shift=True)
    assert picker.selection() == "Madam Constantine" and "Madam Constantine" in editor.selected_label.text()
    editor.keep_button.click()
    assert editor.parsed_terms() == [("Madam Constantine", None)] and picker.selection() == ""


def test_drag_over_words_then_fix_the_translation(qtbot, editor):
    picker = editor.picker
    qtbot.mousePress(picker, Qt.LeftButton, pos=picker.word_rect(0).center())
    qtbot.mouseMove(picker, picker.word_rect(1).center())
    qtbot.mouseRelease(picker, Qt.LeftButton, pos=picker.word_rect(1).center())
    assert picker.selection() == "Ms. Z"  # the comma after "Z" is not part of the term
    editor.fixed_button.click()  # no Vietnamese typed yet: nothing added
    assert editor.parsed_terms() == []
    editor.target.setText("  Cô Z ")
    editor.fixed_button.click()
    assert editor.parsed_terms() == [("Ms. Z", "Cô Z")] and editor.target.text() == ""


def test_the_arrow_keys_pick_words_too(qtbot, editor):
    picker = editor.picker
    picker.setFocus()
    for _ in range(5):
        qtbot.keyClick(picker, Qt.Key_Right)
    assert picker.selection() == "Madam"
    qtbot.keyClick(picker, Qt.Key_Right, Qt.ShiftModifier)
    assert picker.selection() == "Madam Constantine"
    for _ in range(20):
        qtbot.keyClick(picker, Qt.Key_Left)
    assert picker.selection() == "Ms."


def test_remove_a_term_and_add_a_suggested_name(qtbot, editor):
    suggested = [editor.suggestions.item(i).data(256) for i in range(editor.suggestions.count())]
    assert suggested == ["Madam Constantine"] and not editor.term_list.isVisible()
    editor.add_suggestion(editor.suggestions.item(0))
    assert editor.parsed_terms() == [("Madam Constantine", None)] and editor.suggestions.count() == 0
    assert editor.term_list.isVisible() and not editor.suggestions.isVisible()
    editor.remove_term(editor.term_list.item(0))
    assert editor.parsed_terms() == [] and not editor.term_list.isVisible()


@pytest.mark.parametrize("by", ["mouse", "keyboard"])
def test_the_words_in_the_lists_can_be_taken(qtbot, editor, by):
    def take(chips):
        if by == "mouse":
            qtbot.mouseClick(chips.viewport(), Qt.LeftButton, pos=chips.visualItemRect(chips.item(0)).center())
        else:
            chips.setFocus()
            chips.setCurrentRow(0)
            qtbot.keyClick(chips, Qt.Key_Return)

    take(editor.suggestions)
    assert editor.parsed_terms() == [("Madam Constantine", None)]
    take(editor.term_list)
    assert editor.parsed_terms() == []


def test_enter_in_the_fixed_translation_adds_the_term(qtbot, editor):  # review I1
    click(qtbot, editor.picker, 5)
    editor.target.setFocus()
    editor.target.setText("Hằng")  # (QTest cannot type non-Latin-1 characters)
    qtbot.keyClick(editor.target, Qt.Key_Return)
    assert editor.parsed_terms() == [("Constantine", "Hằng")]


def test_another_sentence_starts_from_nothing(qtbot, editor):
    click(qtbot, editor.picker, 5)
    editor.target.setText("Hằng")
    editor.add_suggestion(editor.suggestions.item(0))
    editor.set_sentence("Go with Vertin.", known={"Vertin"})
    assert editor.picker.tokens == ["Go", "with", "Vertin."] and editor.picker.selection() == ""
    assert (editor.parsed_terms(), editor.target.text(), editor.suggestions.count()) == ([], "", 0)
