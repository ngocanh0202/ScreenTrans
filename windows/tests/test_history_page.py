"""The history page: finding a sentence, correcting it, taking terms from it, and that nothing typed is lost."""
import itertools
import json
import os
from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QIcon, QInputMethodEvent, QTextCursor
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton

from app.gui.history_page import HistoryPage
from app.gui.main_window import MainWindow
from app.history import HistoryStore
from app.main import replace_translation
from app.pipeline import Segment
from app.profiles import ProfileStore
from test_app import (PARAGRAPH, SEGS, _live_app, _live_translation, _region_job, _saved, _selected_job, game)

GAME = "lantern.exe"
ROWS = (("We should ask the ferryman first.", "Ta nên hỏi bác lái đò trước đã."),
        ("Take my lantern. You'll need it.", "Cầm đèn của ta theo. Rồi cháu sẽ cần đến nó."),
        ("Nobody walks with Old Tobin after dark.", "Không ai đi cùng Old Tobin sau khi trời tối đâu."),
        ("The bridge is out.", "Cây cầu sập rồi."))
LONG = "A very long sentence that never seems to end, " * 30 + "x" * 300


@pytest.fixture
def store(tmp_path):
    store = HistoryStore(tmp_path / "history", clock=itertools.count(1.0).__next__)
    yield store
    store.close()


def _add(store, *rows, game=GAME, kind="text"):
    for source, translation in rows:
        store.add(game, source, translation, "opus-mt", "one_shot", kind)


def _page(qtbot, store, size=(1120, 720), game=GAME, known=()):
    """The page in its window. Saving goes to the store, as TrayApp does it."""
    window = MainWindow(QIcon(), [("windows", "Windows OCR", True)])
    qtbot.addWidget(window)
    page = HistoryPage(store, {GAME: "Lantern Road", "ash.exe": "Ashfall Keep"}.get, lambda game: set(known))
    page.window_ = window  # lives as long as the page under test
    page.corrected.connect(lambda game, entry, text: (store.edit(game, entry.source, text), page.history_changed(game)))
    window.set_page("history", page)
    window._available = lambda: QRect(0, 0, 1920, 1040)
    window.resize(*size)
    window.show_page("history")
    window.show()
    qtbot.waitExposed(window)
    page.show_game(game)
    QApplication.processEvents()
    assert window.size() == QSize(*size)
    return page


def _changed(qtbot, page, game=GAME):
    """New sentences were recorded; the page shows them a moment later."""
    page.history_changed(game)
    qtbot.wait(300)


def _listed(page):
    return [e.source for e in page.list.entries()]


def _click(qtbot, page, row):
    view = page.list.view
    index = view.model().index(row, 0)
    view.scrollTo(index)
    qtbot.mouseClick(view.viewport(), Qt.LeftButton, pos=view.visualRect(index).center())


def _word(qtbot, page, index, shift=False):
    picker = page.terms.picker
    qtbot.mouseClick(picker, Qt.LeftButton, Qt.ShiftModifier if shift else Qt.NoModifier,
                     picker.word_rect(index).center())


def _question(page):
    return next((box for box in page.findChildren(QMessageBox) if box.isVisible()), None)


def _answer(page, text):
    next(b for b in _question(page).buttons() if b.text() == text).click()
    QApplication.processEvents()


def _highlighted(page):
    entry = page.list.view.currentIndex().data(Qt.UserRole)
    return entry and entry.source


def _signals(signal):
    got = []
    signal.connect(lambda *args: got.append(args))
    return got


# ---- the list ----------------------------------------------------------------------------------------------------
def test_it_lists_the_sentences_of_a_game_the_newest_first(qtbot, store):
    _add(store, *ROWS)
    _add(store, ("Ash falls.", "Tro rơi."), game="ash.exe")
    page = _page(qtbot, store)
    assert _listed(page) == [source for source, _ in reversed(ROWS)]
    assert [page.game_combo.itemText(i) for i in range(page.game_combo.count())] == ["Ashfall Keep", "Lantern Road"]
    assert page.game_combo.currentText() == "Lantern Road"
    assert page.privacy.text() == "Lịch sử chỉ nằm trên máy này. Đổi trong Cài đặt → Dữ liệu." and page.privacy.isVisible()


def test_another_game_can_be_chosen(qtbot, store):
    _add(store, *ROWS)
    _add(store, ("Ash falls.", "Tro rơi."), game="ash.exe")
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    page.game_combo.setCurrentIndex(0)
    page.game_combo.activated.emit(0)
    assert _listed(page) == ["Ash falls."] and not page.edit.isVisible()


@pytest.mark.parametrize("query, found", [("FERRYMAN", [0]), ("cầu  sập", [3]), ("e", [3, 2, 1, 0]), ("zzz", [])])
def test_search_looks_in_both_texts(qtbot, store, query, found):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    page.search.setText(query)
    assert _listed(page) == [ROWS[i][0] for i in found]
    assert page.nothing_found.isVisible() == (not found) and page.list.isVisible() == bool(found)
    assert page.search.isVisible() and not page.empty.isVisible()
    page.search.clear()
    assert len(_listed(page)) == 4


def test_a_game_without_sentences_leads_back_to_the_home_page(qtbot, store):
    _add(store, ("Ash falls.", "Tro rơi."), game="ash.exe")
    page = _page(qtbot, store)
    assert page.empty.isVisible() and not page.list.isVisible() and not page.side.isVisible()
    assert not page.search.isVisible() and page.game_combo.isVisible()  # another game may have some
    with qtbot.waitSignal(page.go_home):
        page.empty.button.click()


# ---- correcting ----------------------------------------------------------------------------------------------------
def test_a_chosen_sentence_is_corrected(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    assert page.choose_hint.isVisible() and not page.edit.isVisible()
    _click(qtbot, page, 3)
    assert page.edit.toPlainText() == ROWS[0][1] and page.terms.picker.tokens[0] == "We"
    assert page.edit.isVisible() and not page.save_button.isEnabled() and not page.discard_button.isEnabled()
    saved, terms = _signals(page.corrected), _signals(page.terms_added)
    entry = page.list.entries()[3]
    page.edit.setPlainText("  Hỏi bác lái đò\n trước đã. ")
    page.save_button.click()
    assert saved == [(GAME, entry, "Hỏi bác lái đò trước đã.")] and terms == []
    row = page.list.entries()[3]
    assert (row.translation, row.edited) == ("Hỏi bác lái đò trước đã.", True)
    assert not page.unsaved() and not page.save_button.isEnabled() and "Đã lưu" in page.save_note.text()
    page.edit.setPlainText("Hỏi trước đã.")
    assert "Đã lưu" not in page.save_note.text()


@pytest.mark.parametrize("text", ["", "  ", "…", ROWS[3][1], f" {ROWS[3][1]} "])
def test_an_empty_or_equal_text_is_nothing_to_save(qtbot, store, text):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    page.edit.setPlainText(text)
    assert not page.unsaved() and not page.save_button.isEnabled()
    changed = text != ROWS[3][1]  # the box can still be put back as it was
    assert page.discard_button.isEnabled() == changed
    if changed:
        page.discard_button.click()
        assert page.edit.toPlainText() == ROWS[3][1] and not page.discard_button.isEnabled()


def test_what_was_typed_can_be_discarded(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    page.edit.setPlainText("Khác.")
    _word(qtbot, page, 1)
    page.terms.keep_button.click()
    page.discard_button.click()
    assert page.edit.toPlainText() == ROWS[3][1] and page.terms.parsed_terms() == [] and not page.unsaved()


def test_a_subtitle_is_marked_and_cannot_be_changed(qtbot, store):
    _add(store, ("The lamp turned above the sea.", "Ngọn đèn xoay trên biển."), kind="subtitle")
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    assert page.read_only_note.isVisible() and "Phụ đề" in page.read_only_note.text() and page.edit.isReadOnly()
    assert "Phụ đề" in page.list.view.model().index(0, 0).data(Qt.AccessibleTextRole)
    qtbot.keyClicks(page.edit, "abc")
    assert page.edit.toPlainText() == "Ngọn đèn xoay trên biển." and not page.unsaved()
    assert not page.save_button.isVisible() and not page.terms.isVisible()
    _word(qtbot, page, 1)
    assert page.terms.picker.selection() == ""
    _add(store, *ROWS[:1])
    _changed(qtbot, page)
    _click(qtbot, page, 0)
    assert not page.edit.isReadOnly() and page.save_button.isVisible() and page.terms.isVisible()


# ---- terms -----------------------------------------------------------------------------------------------------------
def test_terms_come_from_the_chosen_sentence(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 1)
    saved, terms = _signals(page.corrected), _signals(page.terms_added)
    assert [page.terms.suggestions.item(i).text() for i in range(page.terms.suggestions.count())] == ["Old Tobin"]
    _word(qtbot, page, 3)
    _word(qtbot, page, 4, shift=True)
    page.terms.keep_button.click()
    assert page.unsaved()
    page.save_button.click()
    assert saved == [] and terms == [(GAME, [("Old Tobin", None)])]
    assert page.terms.parsed_terms() == [] and not page.unsaved()


def test_names_that_are_terms_already_are_not_suggested(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store, known=["Old Tobin"])
    _click(qtbot, page, 1)
    assert not page.terms.suggestions.isVisible()


def test_a_fixed_translation_that_was_typed_is_saved_with_the_rest(qtbot, store):
    """The user forgets "Dịch cố định" and presses save: the text must not get lost."""
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    terms = _signals(page.terms_added)
    _word(qtbot, page, 1)
    page.terms.target.setText("Cây cầu")
    assert page.unsaved() and page.save_button.isEnabled()
    page.save_button.click()
    assert terms == [(GAME, [("bridge", "Cây cầu")])] and page.terms.target.text() == ""


# ---- nothing typed is lost -------------------------------------------------------------------------------------------
def test_new_sentences_leave_what_is_being_typed(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 1)
    page.edit.setFocus()
    page.edit.setPlainText("Đang gõ")
    cursor = page.edit.textCursor()
    cursor.setPosition(3)
    page.edit.setTextCursor(cursor)
    _word(qtbot, page, 3)
    page.terms.target.setText("Lão")
    for source in ("One more.", ROWS[2][0]):  # another sentence, then the one being corrected is met again
        _add(store, (source, "Máy dịch lại."))
        _changed(qtbot, page)
        assert _listed(page)[0] == source and _highlighted(page) == ROWS[2][0]
        assert page.edit.toPlainText() == "Đang gõ" and page.edit.textCursor().position() == 3
        assert page.terms.picker.selection() == "Old" and page.terms.target.text() == "Lão"
        assert _question(page) is None
    saved = _signals(page.corrected)
    page.save_button.click()
    (_, entry, text), = saved
    assert entry.translation == "Máy dịch lại." and text == "Đang gõ"


@pytest.mark.parametrize("typed", ["", "Cầu gãy ", " "])
def test_new_sentences_leave_even_an_empty_box_alone(qtbot, store, typed):
    _add(store, (ROWS[3][0], "Cầu gãy"))
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    page.edit.selectAll()
    qtbot.keyClick(page.edit, Qt.Key_Delete)
    page.edit.insertPlainText(typed)
    for row in (("One more.", "Thêm một câu."), (ROWS[3][0], "Máy dịch lại.")):
        _add(store, row)
        _changed(qtbot, page)
        assert page.edit.toPlainText() == typed and page.edit.textCursor().position() == len(typed)
    qtbot.keyClicks(page.edit, "nhe")
    assert page.edit.toPlainText() == typed + "nhe"
    for _ in range(20):
        page.edit.undo()
    assert page.edit.toPlainText() == "Cầu gãy"


def test_new_sentences_leave_the_cursor_and_undo_of_an_untouched_box(qtbot, store):
    _add(store, (ROWS[3][0], "Cầu gãy"))
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    page.edit.moveCursor(QTextCursor.End)
    qtbot.keyClicks(page.edit, "x")
    page.edit.undo()
    page.edit.moveCursor(QTextCursor.End)
    _add(store, ("One more.", "Thêm một câu."))
    _changed(qtbot, page)
    assert page.edit.textCursor().position() == len("Cầu gãy") and page.edit.document().isRedoAvailable()


@pytest.mark.parametrize("gone", [False, True])
def test_new_sentences_leave_what_is_being_composed(qtbot, store, gone):
    """A Vietnamese input method shows its letters in the box before they are part of the text."""
    _add(store, (ROWS[3][0], "Cầu gãy"))
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    page.edit.moveCursor(QTextCursor.End)
    QApplication.sendEvent(page.edit, QInputMethodEvent("nhé", []))
    if gone:
        store.clear(GAME)
    _add(store, (ROWS[0][0] if gone else ROWS[3][0], "Máy dịch lại."))
    _changed(qtbot, page)
    assert page.edit.textCursor().block().layout().preeditAreaText() == "nhé"
    done = QInputMethodEvent("", [])
    done.setCommitString("nhé")
    QApplication.sendEvent(page.edit, done)
    assert page.edit.toPlainText() == "Cầu gãynhé" and page.unsaved()
    page.discard_button.click()
    assert page.edit.toPlainText() == ("" if gone else "Máy dịch lại.")


def test_a_stream_of_sentences_is_read_now_and_then(qtbot, store, monkeypatch):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    fills = []
    monkeypatch.setattr(page.list, "set_entries", lambda rows, _real=page.list.set_entries: (fills.append(1), _real(rows)))
    for i in range(40):
        _add(store, (f"Line {i}.", f"Câu {i}."))
        page.history_changed(GAME)
        qtbot.wait(10)
    assert 1 <= len(fills) <= 6  # neither once for each, nor only when the stream ends
    qtbot.wait(300)
    assert _listed(page)[0] == "Line 39."


def test_new_sentences_do_not_move_the_list_under_the_reader(qtbot, store):
    _add(store, *((f"Line {i}.", f"Câu {i}.") for i in range(60)))
    page = _page(qtbot, store)
    _click(qtbot, page, 2)
    bar = page.list.view.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    view = page.list.view
    first = view.indexAt(QPoint(5, 5)).data(Qt.UserRole)
    _add(store, ("One more.", "Thêm một câu."))
    _changed(qtbot, page)
    assert view.indexAt(QPoint(5, 5)).data(Qt.UserRole) == first and _highlighted(page) == "Line 57."


def test_an_untouched_sentence_shows_its_newest_translation(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    _word(qtbot, page, 1)
    _add(store, (ROWS[3][0], "Cầu gãy."))
    _changed(qtbot, page)
    assert page.edit.toPlainText() == "Cầu gãy." and page.terms.picker.selection() == "bridge" and not page.unsaved()


def test_a_sentence_that_is_gone_leaves_the_editor_unless_something_was_typed(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    page.edit.setPlainText("Khác.")
    store.clear(GAME)
    page.refresh()
    assert page.edit.isVisible() and page.edit.toPlainText() == "Khác."
    page.discard_button.click()
    assert not page.edit.isVisible() and page.empty.isVisible()


def _by_click(qtbot, page):
    _click(qtbot, page, 2)


def _by_key(qtbot, page):
    page.list.view.setFocus()
    qtbot.keyClick(page.list.view, Qt.Key_Down)


def _from_outside(qtbot, page):
    page.select(page.list.entries()[2])


def _by_game(qtbot, page):
    page.game_combo.setCurrentIndex(0)
    page.game_combo.activated.emit(0)


@pytest.mark.parametrize("answer", ["Lưu", "Bỏ thay đổi", "Ở lại"])
@pytest.mark.parametrize("move", [_by_click, _by_key, _from_outside, _by_game])
def test_leaving_an_unsaved_sentence_asks_first(qtbot, store, move, answer):
    _add(store, *ROWS)
    _add(store, ("Ash falls.", "Tro rơi."), game="ash.exe")
    page = _page(qtbot, store)
    _click(qtbot, page, 1)
    page.edit.setPlainText("Khác.")
    saved = _signals(page.corrected)
    move(qtbot, page)
    assert _question(page) is not None and page.edit.toPlainText() == "Khác." and saved == []
    move(qtbot, page)  # e.g. the hotkey again: one question is enough
    assert len([b for b in page.findChildren(QMessageBox) if b.isVisible()]) == 1
    _answer(page, answer)
    assert _question(page) is None and [args[2] for args in saved] == (["Khác."] if answer == "Lưu" else [])
    if answer == "Ở lại":
        assert page.edit.toPlainText() == "Khác." and _highlighted(page) == ROWS[2][0] and page.game == GAME
        assert page.game_combo.currentText() == "Lantern Road"
    elif move is _by_game:
        assert page.game == "ash.exe" and not page.edit.isVisible()
    else:
        assert page.edit.toPlainText() == ROWS[1][1] and _highlighted(page) == ROWS[1][0]
    assert store.entries(GAME, "Khác.") == ([] if answer != "Lưu" else [store.entries(GAME)[1]])


def test_escape_answers_the_question_with_staying(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 1)
    page.edit.setPlainText("Khác.")
    _click(qtbot, page, 0)
    qtbot.keyClick(_question(page), Qt.Key_Escape)
    assert _question(page) is None and page.edit.toPlainText() == "Khác." and _highlighted(page) == ROWS[2][0]


def test_arrow_keys_go_through_the_sentences(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    page.list.view.setFocus()
    qtbot.keyClick(page.list.view, Qt.Key_Down)
    assert page.edit.toPlainText() == ROWS[2][1] and _highlighted(page) == ROWS[2][0]
    qtbot.keyClick(page.list.view, Qt.Key_End)
    assert page.edit.toPlainText() == ROWS[0][1]


def test_searching_keeps_the_sentence_being_corrected(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 1)
    page.edit.setPlainText("Khác.")
    page.search.setText("ferryman")
    assert _question(page) is None and page.edit.toPlainText() == "Khác." and _listed(page) == [ROWS[0][0]]
    page.search.clear()
    assert _highlighted(page) == ROWS[2][0]


def test_a_sentence_from_outside_is_shown_whatever_was_searched(qtbot, store):
    _add(store, *ROWS)
    _add(store, ("Ash falls.", "Tro rơi."), game="ash.exe")
    page = _page(qtbot, store, game="ash.exe")
    page.search.setText("zzz")
    page.select(store.entries(GAME)[1])
    assert page.game == GAME and page.search.text() == "" and _highlighted(page) == ROWS[2][0]
    assert page.edit.toPlainText() == ROWS[2][1]


# ---- its looks ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("size", [(900, 600), (1120, 720)])
def test_long_texts_stay_inside_the_page(qtbot, store, size):
    _add(store, *ROWS, (LONG, LONG))
    page = _page(qtbot, store, size)
    _click(qtbot, page, 0)
    _word(qtbot, page, 0)
    QApplication.processEvents()
    assert page.side_area.horizontalScrollBar().maximum() == 0
    for child in page.findChildren(QLabel) + page.findChildren(QPushButton) + [page.edit, page.terms.picker]:
        if child.isVisible():
            assert page.rect().right() >= child.mapTo(page, QPoint(child.width() - 1, 0)).x(), child
    picker = page.terms.picker
    assert all(picker.rect().contains(picker.word_rect(i)) for i in range(len(picker.tokens)))


@pytest.mark.parametrize("size", [(900, 600), (1120, 720)])
def test_the_translation_and_its_button_are_in_sight(qtbot, store, size):
    _add(store, *ROWS)
    page = _page(qtbot, store, size)
    _click(qtbot, page, 1)
    QApplication.processEvents()
    port = page.side_area.viewport()
    for widget in (page.terms.picker, page.edit, page.save_button):
        assert port.rect().contains(QRect(widget.mapTo(port, QPoint()), widget.size())), widget


def test_game_text_is_never_read_as_markup(qtbot, store):
    _add(store, ("<b>Fish</b> now", "<i>Cá</i>"))
    page = _page(qtbot, store)
    _click(qtbot, page, 0)
    _word(qtbot, page, 0)
    label = page.terms.selected_label
    assert "b>Fish</b" in label.text() and label.textFormat() == Qt.PlainText
    assert page.edit.toPlainText() == "<i>Cá</i>"


def test_at_most_one_filled_button(qtbot, store):
    page = _page(qtbot, store)
    def filled():
        return [b for b in page.findChildren(QPushButton) if b.isVisible() and b.property("role") == "primary"]
    assert len(filled()) == 1
    _add(store, *ROWS)
    _changed(qtbot, page)
    assert filled() == []
    _click(qtbot, page, 0)
    assert filled() == [page.save_button]


def test_tab_reaches_every_control_and_each_has_a_name(qtbot, store):
    _add(store, *ROWS)
    page = _page(qtbot, store)
    _click(qtbot, page, 1)
    _word(qtbot, page, 1)
    page.terms.keep_button.click()
    _word(qtbot, page, 2)
    window = page.window_
    window.activateWindow()
    page.game_combo.setFocus(Qt.TabFocusReason)
    qtbot.waitUntil(page.game_combo.hasFocus)
    terms = page.terms
    order = [page.game_combo, page.search, page.list.view, terms.picker, page.edit, page.save_button, page.discard_button,
             terms.target, terms.keep_button, terms.fixed_button, terms.term_list, terms.suggestions]
    seen = [page.game_combo]
    for _ in order[1:]:
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
        seen.append(QApplication.focusWidget())
    assert seen == order
    for widget in seen:
        assert widget.accessibleName() or getattr(widget, "text", str)(), widget


# ---- with the app behind it --------------------------------------------------------------------------------------------
def _played(qtbot, tmp_path, current=None):
    """The app with "game.exe" in front, ready to translate."""
    app, factory, hotkeys, selector, _, fg = _live_app(qtbot, tmp_path, current or game())
    app.history._clock = itertools.count(1.0).__next__  # the clock of Windows is too coarse to tell rows apart
    worker = factory.workers[0]
    worker.ready.emit()
    app._check_foreground()
    return app, worker, hotkeys, selector, fg


def _overrides(tmp_path, exe="game.exe"):
    profile = ProfileStore(tmp_path / "profiles").get(exe)
    return profile.overrides if profile is not None else {}


def _correct_jobs(worker):
    return [job.payload for job in worker.all_jobs if job.mode == "correct"]


def _correct(app, text):
    page = app._history_page
    page.edit.setPlainText(text)
    page.save_button.click()


def _next_translation(payload_or_overrides, paragraph):
    """What the real pipeline makes of a paragraph after the worker got this."""
    from app.cache import TranslationCache
    from app.glossary import Glossary
    from app.pipeline import Pipeline
    from app.text.postprocess import Paragraph, split_sentences
    from fakes import FakeOcr, FakeTranslator

    pipeline = Pipeline(FakeOcr([]), FakeTranslator(lambda s: "VI " + s), Glossary([]), TranslationCache(100, None),
                        game="game.exe")
    if "corrections" in payload_or_overrides:
        for source, machine, fixed in payload_or_overrides["corrections"]:
            pipeline.correct(source, machine, fixed, payload_or_overrides["game"])
    else:
        pipeline.set_game("game.exe", Glossary([]), payload_or_overrides)
    segment, = pipeline.translate_paragraphs([Paragraph("text", paragraph, split_sentences(paragraph), 0, 0, 100, 20)])
    return segment.translation


def test_the_hotkey_opens_the_newest_sentence_that_can_be_corrected(qtbot, tmp_path):
    app, worker, hotkeys, selector, _ = _played(qtbot, tmp_path)
    _add(app.history, ("Older.", "Cũ hơn."), ("Hello there.", "Xin chào."), game="game.exe")
    _add(app.history, ("The lamp turned.", "Ngọn đèn xoay."), game="game.exe", kind="subtitle")
    _add(app.history, ("Ash falls.", "Tro rơi."), game="other.exe")
    app.window.hide()
    hotkeys.triggered.emit("edit_last")
    page = app._history_page
    assert app.window.isVisible() and app.window.current_page() == "history" and page.game == "game.exe"
    assert _highlighted(page) == "Hello there." and page.edit.toPlainText() == "Xin chào."


def test_the_tray_entry_leads_to_the_same_page(qtbot, tmp_path):
    app, *_ = _played(qtbot, tmp_path)
    _add(app.history, ("Hello there.", "Xin chào."), game="game.exe")
    next(a for a in app._menu.actions() if a.text().startswith("Sửa bản dịch gần nhất")).trigger()
    assert app.window.current_page() == "history" and app._history_page.edit.toPlainText() == "Xin chào."


@pytest.mark.parametrize("rows", ["none", "subtitles", "another game"])
def test_the_hotkey_without_a_sentence_says_so(qtbot, tmp_path, rows):
    app, _, hotkeys, _, _ = _played(qtbot, tmp_path)
    if rows != "none":
        _add(app.history, ("The lamp turned.", "Ngọn đèn xoay."), game="other.exe" if rows != "subtitles" else "game.exe",
             kind="subtitle" if rows == "subtitles" else "text")
    hotkeys.triggered.emit("edit_last")
    assert app.last_message == "Chưa có bản dịch nào để sửa." and app.window.current_page() == "home"


def test_a_correction_reaches_the_profile_the_worker_and_the_next_paragraph(qtbot, tmp_path):
    app, worker, hotkeys, selector, _ = _played(qtbot, tmp_path)
    worker.job_done.emit(_region_job(qtbot, worker, hotkeys, selector).id, [PARAGRAPH])
    hotkeys.triggered.emit("edit_last")
    assert _highlighted(app._history_page) == "Go north."
    _correct(app, "Đi về phía bắc.")
    assert _overrides(tmp_path) == {"Go north.": "Đi về phía bắc."}
    payload, = _correct_jobs(worker)
    assert payload == {"game": "game.exe", "corrections": [["Go north.", "Đi bắc.", "Đi về phía bắc."]], "terms": []}
    assert [(e.source, e.translation, e.edited) for e in app._history_page.list.entries()] == [
        ("Go north.", "Đi về phía bắc.", True), ("Hello there.", "Xin chào.", False)]
    for given in (payload, _overrides(tmp_path)):  # now, and after the game was sent to the worker again
        assert _next_translation(given, "Wait here. Go north. Then rest.") == \
            "VI Wait here. Đi về phía bắc. VI Then rest."


def test_terms_reach_the_glossary_and_the_worker(qtbot, tmp_path):
    app, worker, hotkeys, _, _ = _played(qtbot, tmp_path)
    _add(app.history, ("Nobody walks with Old Tobin.", "Không ai đi cùng Old Tobin."), game="game.exe")
    hotkeys.triggered.emit("edit_last")
    page = app._history_page
    page.terms.add_suggestion(page.terms.suggestions.item(0))
    page.save_button.click()
    assert _correct_jobs(worker) == [{"game": "game.exe", "corrections": [], "terms": [["Old Tobin", None]]}]
    saved = json.loads((tmp_path / "glossary" / "games" / "game.exe.json").read_text(encoding="utf-8"))
    assert saved["entries"] == [{"source": "Old Tobin", "type": "keep", "case_sensitive": True}]
    _add(app.history, ("Go with Old Tobin.", "Đi với Old Tobin."), game="game.exe")
    hotkeys.triggered.emit("edit_last")
    assert page.terms.suggestions.count() == 0  # it is known now


def test_saving_after_the_game_changed_goes_to_the_entry_game(qtbot, tmp_path):
    app, worker, hotkeys, _, fg = _played(qtbot, tmp_path)
    _add(app.history, ("Ask Old Tobin.", "Hỏi Old Tobin."), game="other.exe")
    _add(app.history, ("Ask Old Tobin.", "Hỏi Old Tobin."), game="game.exe")
    _saved(tmp_path, "other.exe")
    hotkeys.triggered.emit("edit_last")
    page = app._history_page
    page.edit.setPlainText("Hỏi lão Tobin.")
    page.terms.add_suggestion(page.terms.suggestions.item(0))
    fg.game = fg.windows["other.exe"] = game(exe="other.exe")
    app._check_foreground()
    app._send_set_game(app._profile())
    assert app._worker_game == "other.exe" and page.edit.toPlainText() == "Hỏi lão Tobin."
    page.save_button.click()
    assert _overrides(tmp_path) == {"Ask Old Tobin.": "Hỏi lão Tobin."} and _overrides(tmp_path, "other.exe") == {}
    folder = tmp_path / "glossary" / "games"
    assert (folder / "game.exe.json").exists() and not (folder / "other.exe.json").exists()
    assert {job["game"] for job in _correct_jobs(worker)} == {"game.exe"}  # the worker leaves the other game alone
    assert [e.translation for e in app.history.entries("other.exe")] == ["Hỏi Old Tobin."]


def test_a_correction_keeps_everything_else_of_the_profile(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)], overrides={"Old.": "Cũ."}, llm_notes="notes")
    app, _, hotkeys, _, _ = _played(qtbot, tmp_path)
    _add(app.history, ("Hello.", "Xin chào."), game="game.exe")
    hotkeys.triggered.emit("edit_last")
    _correct(app, "Chào cậu.")
    profile = ProfileStore(tmp_path / "profiles").get("game.exe")
    assert (profile.name, profile.regions, profile.llm_notes) == ("Game", [(0.0, 0.0, 0.5, 0.5)], "notes")
    assert list(profile.overrides.items()) == [("Old.", "Cũ."), ("Hello.", "Chào cậu.")]


# ---- the overlays follow a correction
def _selected_texts(app):
    return [overlay.text() for overlay in app._selected_overlays.values()]


def _close(app):
    app._close_overlays()
    app.selected_capture.shutdown()


def test_the_result_on_a_chosen_source_is_drawn_again(qtbot, tmp_path):
    app, worker, job = _selected_job(qtbot, tmp_path)
    worker.job_done.emit(job.id, [PARAGRAPH])
    before = list(app._selected_overlays.values())
    app.edit_last()
    _correct(app, "Đi về phía bắc.")
    assert _selected_texts(app) == ["Xin chào. Đi về phía bắc."] and list(app._selected_overlays.values()) == before
    assert before[0].blocks[0].text == "Xin chào. Đi về phía bắc."
    _close(app)


@pytest.mark.parametrize("mode", ["region", "fullscreen", "selected"])
def test_a_running_translation_is_drawn_with_a_correction_saved_meanwhile(qtbot, tmp_path, mode):
    if mode == "selected":
        app, worker, job = _selected_job(qtbot, tmp_path)
    else:
        app, worker, hotkeys, selector, _ = _played(qtbot, tmp_path)
        if mode == "region":
            job = _region_job(qtbot, worker, hotkeys, selector)
        else:
            hotkeys.triggered.emit("translate_fullscreen")
            job = worker.jobs[-1]
    _add(app.history, ("Go north.", "Đi bắc."), game="game.exe")
    app.edit_last()
    _correct(app, "Đi về phía bắc.")
    if mode == "fullscreen":
        worker.segment.emit(job.id, PARAGRAPH)
    worker.job_done.emit(job.id, [PARAGRAPH])
    shown = {"region": lambda: [app.region_overlay.text()], "fullscreen": lambda: [app.fullscreen_overlay.text()],
             "selected": lambda: _selected_texts(app)}[mode]()
    assert shown == ["Xin chào. Đi về phía bắc."]
    rows = {e.source: (e.translation, e.edited) for e in app.history.entries("game.exe")}
    assert rows == {"Hello there.": ("Xin chào.", False), "Go north.": ("Đi về phía bắc.", True)}
    app._close_overlays()
    if mode == "selected":
        assert [s.translation for s in app.window.home.preview.segments()] == ["Xin chào. Đi về phía bắc."]
        _close(app)


def test_the_result_of_another_game_is_left_alone(qtbot, tmp_path):
    app, worker, job = _selected_job(qtbot, tmp_path)
    worker.job_done.emit(job.id, [PARAGRAPH])
    _add(app.history, ("Go north.", "Lên bắc."), game="other.exe")
    app._open_entry(app.history.entries("other.exe")[0])
    _correct(app, "Khác.")
    assert _selected_texts(app) == ["Xin chào. Đi bắc."]
    assert [s.translation for s in app.window.home.preview.segments()] == ["Xin chào. Đi bắc."]
    _close(app)


def test_live_of_another_game_is_left_alone(qtbot, tmp_path):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, worker, hotkeys, _, _ = _played(qtbot, tmp_path)
    hotkeys.triggered.emit("toggle_live")
    job, answer = _live_translation(app, worker)
    worker.partial.emit(job.id, answer)
    _add(app.history, ("Hello.", "Chào."), game="other.exe")
    texts = lambda: [block.text for block in app.live._overlays[0].blocks.values()]  # noqa: E731
    app._open_entry(app.history.entries("other.exe")[0])
    _correct(app, "Khác.")
    assert texts() == ["Xin chào."]
    app.edit_last()
    _correct(app, "Chào cậu.")
    assert texts() == ["Chào cậu."]
    app.stop_live()


# ---- "Sửa" on a result
def test_the_edit_button_of_a_result_opens_that_sentence(qtbot, tmp_path):
    app, worker, job = _selected_job(qtbot, tmp_path)
    worker.job_done.emit(job.id, [PARAGRAPH, Segment("text", "Bye.", "Tạm biệt.", (0, 60, 100, 80))])
    overlay, = app._selected_overlays.values()
    block = overlay.blocks[0]
    qtbot.mouseClick(overlay, Qt.LeftButton, pos=block.fit.bounds.center())
    overlay.detail.edit_button.click()
    assert app.window.current_page() == "history" and _highlighted(app._history_page) == "Hello there."
    _close(app)


def test_the_edit_button_leaves_no_old_text_behind(qtbot, tmp_path):
    app, worker, job = _selected_job(qtbot, tmp_path)
    worker.job_done.emit(job.id, [Segment("text", "Bye.", "Tạm biệt.", (0, 60, 100, 80))])
    overlay, = app._selected_overlays.values()

    def press_edit():
        qtbot.mouseClick(overlay, Qt.LeftButton, pos=overlay.blocks[0].fit.bounds.center())
        shown = overlay.detail.text()
        overlay.detail.edit_button.click()
        assert not overlay.detail.isVisible()
        return shown

    assert "Tạm biệt." in press_edit()
    _correct(app, "Chào nhé.")
    shown = press_edit()
    assert "Chào nhé." in shown and "Tạm biệt." not in shown
    assert app._history_page.edit.toPlainText() == "Chào nhé." and not app._history_page.unsaved()
    _close(app)


def test_the_edit_button_works_before_the_whole_screen_is_done(qtbot, tmp_path):
    """Its sentences are recorded only then."""
    app, worker, hotkeys, _, _ = _played(qtbot, tmp_path)
    hotkeys.triggered.emit("translate_fullscreen")
    job = worker.jobs[-1]
    worker.segment.emit(job.id, SEGS[1])
    app.fullscreen_overlay.edit_requested.emit(SEGS[1])
    page = app._history_page
    assert page.edit.toPlainText() == "Xin chào." and page.edit.isVisible()
    _add(app.history, ("Another.", "Khác."), game="game.exe")
    _changed(qtbot, page, "game.exe")
    assert page.edit.isVisible()
    _correct(app, "Chào cậu.")
    assert "Chào cậu." in app.fullscreen_overlay.text() and _overrides(tmp_path) == {"Hello.": "Chào cậu."}
    worker.job_done.emit(job.id, [SEGS[1]])
    entry = app.history.entries("game.exe")[0]
    assert (entry.source, entry.translation, entry.edited) == ("Hello.", "Chào cậu.", True)
    qtbot.waitUntil(lambda: _highlighted(page) == "Hello.")


# ---- which game, and when it reads the history
def test_the_menu_shows_the_current_game_but_keeps_what_was_typed(qtbot, tmp_path):
    app, _, hotkeys, _, fg = _played(qtbot, tmp_path)
    app.show_window()
    page, menu = app._history_page, app.window.nav.buttons
    _add(app.history, ("Hello.", "Xin chào."), game="game.exe")
    _add(app.history, ("Ash falls.", "Tro rơi."), game="other.exe")
    menu["history"].click()
    assert page.game == "game.exe"
    _click(qtbot, page, 0)
    page.edit.setPlainText("Đang gõ")
    fg.game = game(exe="other.exe")
    app._check_foreground()
    menu["home"].click()
    menu["history"].click()
    assert _question(page) is None and page.edit.toPlainText() == "Đang gõ" and page.game == "game.exe"
    page.discard_button.click()
    menu["home"].click()
    menu["history"].click()
    assert page.game == "other.exe"


def test_a_page_nobody_sees_does_not_read_the_history(qtbot, tmp_path, monkeypatch):
    app, _, hotkeys, _, _ = _played(qtbot, tmp_path)
    app.show_window()
    page = app._history_page
    _add(app.history, ("Hello.", "Xin chào."), game="game.exe")
    app.window.nav.buttons["history"].click()
    read = []  # Home reads its recent sentences, so not the reads of the store
    monkeypatch.setattr(page.list, "set_entries", lambda rows, _real=page.list.set_entries: (read.append(1), _real(rows)))
    hides = {"home": lambda: app.window.show_page("home"), "hidden": app.window.hide, "covered": app.edit_terms}
    shows = {"home": lambda: app.window.show_page("history"), "hidden": app.show_window,
             "covered": lambda: app.window.pages()[0].reject()}
    for n, way in enumerate(hides):
        hides[way]()
        read.clear()
        app._record("game.exe", "live", [(f"Line {n}.", f"Câu {n}.", "text")], lambda: "opus-mt")
        qtbot.wait(300)
        assert read == [], way
        shows[way]()
        assert _listed(page)[0] == f"Line {n}.", way


def test_the_recent_sentences_wait_for_the_home_page(qtbot, tmp_path, monkeypatch):
    app, *_ = _played(qtbot, tmp_path)
    app.show_window()
    app._record("game.exe", "one_shot", [("Hello.", "Xin chào.", "text")], lambda: "opus-mt")
    qtbot.waitUntil(lambda: bool(app.window.home.recent_list.entries()))
    app.window.show_page("history")
    asked = []
    monkeypatch.setattr(app, "_recent", lambda *args, _real=app._recent: (asked.append(1), _real(*args))[1])
    app._record("game.exe", "one_shot", [("Bye.", "Tạm biệt.", "text")], lambda: "opus-mt")
    qtbot.wait(app.RECENT_AFTER_MS + 100)
    assert asked == []
    app.window.show_page("home")
    app._on_history_changed("game.exe")  # and Home is left before its timer ends
    app.window.show_page("history")
    asked.clear()
    qtbot.wait(app.RECENT_AFTER_MS + 100)
    assert asked == []
    app.window.show_page("home")
    assert [e.source for e in app.window.home.recent_list.entries()] == ["Bye.", "Hello."]


def test_a_result_takes_a_correction_whatever_its_spacing():
    """The history keeps a sentence with single spaces; the text on the screen may have others."""
    fixed = {"Go north.": "Đi lên phía bắc."}
    whole = Segment("text", "Go  north.", "Đi bắc.", (0, 0, 9, 9))
    part = Segment("text", "Go  north. Bye.", "Đi bắc. Tạm biệt.", (0, 0, 9, 9),
                   sentences=(("Go  north.", "Đi bắc."), ("Bye.", "Tạm biệt.")))
    assert replace_translation(whole, fixed).translation == "Đi lên phía bắc."
    assert replace_translation(part, fixed).translation == "Đi lên phía bắc. Tạm biệt."


def test_a_correction_is_never_drawn_over_a_subtitle():
    said = ("Bye.", "Tạm biệt.")
    subtitle = Segment("text", "Bye.", "Tạm biệt.", (0, 0, 9, 9), sentences=(said,), passage=said)
    for segment in (subtitle, replace(subtitle, sentences=())):
        assert replace_translation(segment, {"Bye.": "Chào."}) == segment


# ---- when it cannot be saved
def _refuse(*args, **kwargs):
    raise PermissionError("Hello. Xin chào.")


@pytest.mark.parametrize("what", ["text", "terms"])
def test_what_cannot_be_saved_stays_unsaved(qtbot, tmp_path, monkeypatch, caplog, what):
    app, worker, *_ = _played(qtbot, tmp_path)
    said = []
    app.notify = said.append
    _add(app.history, ("Hello there.", "Xin chào."), game="game.exe")
    app.edit_last()
    page = app._history_page
    if what == "text":
        page.edit.setPlainText("Chào cậu.")
    else:
        page.terms._add_term("Hello", "Chào")
    with monkeypatch.context() as broken:
        broken.setattr("os.replace", _refuse)  # both files are written beside the old one first
        page.save_button.click()
        assert page.unsaved() and page.save_button.isEnabled() and "Đã lưu" not in page.save_note.text()
        assert "Không lưu được" in page.save_note.text() and len(said) == 1
        for text in ("Hello", "Chào", "Xin"):
            assert text not in said[0] + caplog.text
        assert _correct_jobs(worker) == [] and app._profile().overrides == {}
        assert app.history.entries("game.exe")[0].translation == "Xin chào."
        page.show_game("other.exe")  # saving from the question does not lose it either
        _answer(page, "Lưu")
        assert page.game == "game.exe" and page.unsaved()
    page.save_button.click()
    assert not page.unsaved() and "Đã lưu" in page.save_note.text() and len(_correct_jobs(worker)) == 1


def test_text_is_saved_when_only_the_terms_cannot_be(qtbot, tmp_path, monkeypatch):
    app, *_ = _played(qtbot, tmp_path)
    _add(app.history, ("Hello there.", "Xin chào."), game="game.exe")
    app.edit_last()
    page = app._history_page
    page.terms._add_term("Hello", None)
    monkeypatch.setattr(app, "_save_terms", _refuse)
    _correct(app, "Chào cậu.")
    assert _overrides(tmp_path) == {"Hello there.": "Chào cậu."}
    assert page.terms.parsed_terms() == [("Hello", None)] and "Không lưu được" in page.save_note.text()


def test_terms_that_cannot_be_read_are_not_overwritten(qtbot, tmp_path, monkeypatch):
    app, *_ = _played(qtbot, tmp_path)
    app._save_terms("game.exe", [("Vertin", None)])
    path = app._user_glossary("game.exe")
    before = path.read_bytes()
    with monkeypatch.context() as broken:
        broken.setattr(type(path), "read_text", _refuse)
        with pytest.raises(PermissionError):
            app._save_terms("game.exe", [("Mira", None)])
    assert path.read_bytes() == before


# ---- quitting
@pytest.fixture
def typing(qtbot, tmp_path, monkeypatch):
    """The app with something unsaved on the history page, behind another page, and its window hidden."""
    import app.main as m

    app, *_ = _played(qtbot, tmp_path)
    done = []
    monkeypatch.setattr(m.QApplication, "quit", staticmethod(lambda: done.append("quit")))
    _add(app.history, ("Hello.", "Xin chào."), ("Bye.", "Tạm biệt."), game="game.exe")
    app.edit_last()
    app._history_page.edit.setPlainText("Đang gõ")
    app.window.show_page("home")
    app.window.hide()
    yield app, done
    app._history_page._edit(None)
    app.quit()


@pytest.mark.parametrize("answer", ["Lưu", "Bỏ thay đổi", "Ở lại"])
def test_quitting_asks_about_unsaved_text(typing, tmp_path, answer):
    app, done = typing
    page = app._history_page
    app.quit()
    assert done == [] and not app._closing and page.isVisible() and _question(page) is not None
    _answer(page, answer)
    assert done == ([] if answer == "Ở lại" else ["quit"])
    assert _overrides(tmp_path) == ({"Bye.": "Đang gõ"} if answer == "Lưu" else {})
    if answer == "Ở lại":
        assert page.isVisible() and page.edit.toPlainText() == "Đang gõ"


def test_quitting_takes_over_a_question_that_is_open(typing):
    app, done = typing
    page = app._history_page
    app.show_window()
    app.window.show_page("history")
    _, other = app.history.entries("game.exe")
    page.select(other)
    app.quit()
    assert done == [] and len([box for box in page.findChildren(QMessageBox) if box.isVisible()]) == 1
    _answer(page, "Bỏ thay đổi")
    assert done == ["quit"]


def test_quitting_stops_when_the_text_cannot_be_saved(typing, monkeypatch):
    app, done = typing
    with monkeypatch.context() as broken:
        broken.setattr("os.replace", _refuse)
        app.quit()
        _answer(app._history_page, "Lưu")
    assert done == [] and app._history_page.edit.toPlainText() == "Đang gõ"


@pytest.mark.parametrize("answer", ["Bỏ thay đổi", "Ở lại"])
def test_an_update_is_not_started_before_the_answer(typing, monkeypatch, answer):
    import app.main as m

    app, done = typing
    monkeypatch.setattr(m.sys, "frozen", True, raising=False)
    monkeypatch.setattr(m, "prepare_apply", lambda *args: "plan")
    monkeypatch.setattr(m, "start_apply", done.append)
    app._apply_update()
    assert done == []
    _answer(app._history_page, answer)
    assert done == (["plan", "quit"] if answer == "Bỏ thay đổi" else [])


def test_quitting_with_nothing_unsaved_does_not_ask(typing):
    app, done = typing
    app._history_page.discard_button.click()
    app.quit()
    assert done == ["quit"] and _question(app._history_page) is None


@pytest.mark.parametrize("cause", ["cannot be renamed", "cannot be read"])
def test_terms_beside_a_glossary_in_trouble_stay_on_the_page(qtbot, tmp_path, monkeypatch, cause):
    app, worker, *_ = _played(qtbot, tmp_path)
    said = []
    app.notify = said.append
    path = app._user_glossary("game.exe")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[1, 2", encoding="utf-8")
    _add(app.history, ("Hello there.", "Xin chào."), game="game.exe")
    app.edit_last()
    page = app._history_page
    page.terms._add_term("Hello", None)
    with monkeypatch.context() as held:
        if cause == "cannot be read":
            _hold(held, path)
        else:
            real = os.replace
            held.setattr("os.replace", lambda a, b: _refuse() if a == path else real(a, b))
        page.save_button.click()
    assert path.read_text(encoding="utf-8") == "[1, 2" and len(said) == 1
    assert page.terms.parsed_terms() == [("Hello", None)] and _correct_jobs(worker) == []


def test_every_broken_glossary_is_kept(qtbot, tmp_path):
    app, *_ = _played(qtbot, tmp_path)
    path = app._user_glossary("game.exe")
    path.parent.mkdir(parents=True, exist_ok=True)
    for text in ("[one", "[two"):
        path.write_text(text, encoding="utf-8")
        app._save_terms("game.exe", [("Hello", None)])
    assert {p.read_text(encoding="utf-8") for p in path.parent.iterdir() if ".bad" in p.name} == {"[one", "[two"}


@pytest.mark.parametrize("cause", ["cannot be renamed", "cannot be read"])
def test_the_terms_page_does_not_open_over_a_glossary_in_trouble(qtbot, tmp_path, monkeypatch, cause):
    """Saving it would replace what the user has."""
    app, *_ = _played(qtbot, tmp_path)
    said, opened = [], []
    app.notify = said.append
    app._terms_factory = lambda rows, name: opened.append(rows)
    path = app._user_glossary("game.exe")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[1, 2", encoding="utf-8")
    with monkeypatch.context() as held:
        held.setattr("os.replace", _refuse)
        if cause == "cannot be read":
            _hold(held, path)
        app.edit_terms()
    assert opened == [] and len(said) == 1 and path.read_text(encoding="utf-8") == "[1, 2"


# ---- a profile that cannot be read for a moment is not replaced by a default one
def _hold(monkeypatch, path):
    real = type(path).read_text
    monkeypatch.setattr(type(path), "read_text",
                        lambda self, *args, **kwargs: _refuse() if self == path else real(self, *args, **kwargs))


def test_a_correction_waits_for_a_profile_that_cannot_be_read(qtbot, tmp_path, monkeypatch):
    app, worker, *_ = _played(qtbot, tmp_path)
    app.notify = lambda text: None
    _saved(tmp_path, "other.exe", overrides={"Old.": "Cũ."}, llm_notes="Mira: nữ.")
    path = tmp_path / "profiles" / "other.exe.json"
    before = path.read_bytes()
    _add(app.history, ("Hello.", "Xin chào."), game="other.exe")
    app._open_entry(app.history.entries("other.exe")[0])
    page = app._history_page
    with monkeypatch.context() as held:
        _hold(held, path)
        _correct(app, "Chào cậu.")
        assert page.unsaved() and "Không lưu được" in page.save_note.text() and _correct_jobs(worker) == []
    assert path.read_bytes() == before
    page.save_button.click()
    assert _overrides(tmp_path, "other.exe") == {"Old.": "Cũ.", "Hello.": "Chào cậu."} and not page.unsaved()


def _settings(app, hold, **changes):
    changes = changes or {"style": "classic", "llm_notes": "Mới."}

    class Page:
        def __init__(self, values):
            self.shown = values

        def exec(self):
            return True

        def values(self):
            hold()  # it was read when the page opened, and changed since
            return replace(self.shown, **changes)

    app._settings_factory = Page
    app.open_settings()


CHANGES = {"translator": lambda app: app.select_translator("claude"), "style": lambda app: app.set_style("classic"),
           "ocr": lambda app: app.select_ocr("live", "windows"), "window scope": lambda app: app.set_window_scope("screen"),
           "live scope": lambda app: app.set_live_scope("screen"), "clear": lambda app: app.clear_live_regions(),
           "region": lambda app: app._on_live_region_selected((100, 100, 200, 50))}


@pytest.mark.parametrize("change", [*CHANGES, "settings"])
def test_no_choice_replaces_a_profile_that_cannot_be_read(qtbot, tmp_path, monkeypatch, change):
    _saved(tmp_path, overrides={"Old.": "Cũ."}, llm_notes="Mira: nữ.", regions=[(0.0, 0.0, 0.5, 0.5)])
    app, *_ = _played(qtbot, tmp_path)
    said = []
    app.notify = said.append
    monkeypatch.setattr(app, "_unusable", lambda *args: False)
    path = tmp_path / "profiles" / "game.exe.json"
    before = path.read_bytes()
    with monkeypatch.context() as held:
        if change == "settings":
            _settings(app, lambda: _hold(held, path))
        else:
            _hold(held, path)
            CHANGES[change](app)
    assert path.read_bytes() == before
    assert len(said) == 1 and "Không lưu được" in said[0] and "Mira" not in said[0]
    if change == "settings":
        _settings(app, lambda: None)
    else:
        CHANGES[change](app)
    now = ProfileStore(tmp_path / "profiles").get("game.exe")
    assert path.read_bytes() != before and now.overrides == {"Old.": "Cũ."} and now.name == "Game"


@pytest.mark.parametrize("held_while", ["it opens", "it is saved"])
@pytest.mark.parametrize("game_part", [{}, {"ocr": "windows", "style": "match", "llm_notes": "Mới."}])
def test_settings_refuse_only_the_game_part_of_a_profile_in_trouble(qtbot, tmp_path, monkeypatch, held_while, game_part):
    """A page that opened without the profile shows defaults: they are not what the user chose for the game."""
    if held_while == "it is saved" and not game_part:
        game_part = {"style": "match"}
    _saved(tmp_path, overrides={"Old.": "Cũ."}, llm_notes="Mira: nữ.", style="classic", one_shot_ocr="rapid", live_ocr="rapid")
    app, worker, *_ = _played(qtbot, tmp_path)
    said = []
    app.notify = said.append
    path = tmp_path / "profiles" / "game.exe.json"
    before = path.read_bytes()
    held = pytest.MonkeyPatch()
    try:
        if held_while == "it opens":
            _hold(held, path)
        _settings(app, held.undo if held_while == "it opens" else lambda: _hold(held, path),
                  opacity=0.5, daily_limit=7, **game_part)
    finally:
        held.undo()
    assert path.read_bytes() == before
    assert len(said) == 1 and "Không lưu được" in said[0]
    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert (saved["opacity"], saved["llm"]["daily_limit"]) == (0.5, 7)  # what is not of the game
    sent = [job.payload for job in worker.all_jobs if job.mode == "set_game"][-1]
    assert (sent["ocr"], sent["overrides"]) == ("rapid", {"Old.": "Cũ."})  # what holds, not what was refused
