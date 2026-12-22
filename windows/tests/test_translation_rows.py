"""Translations drawn on the source's own rows (docs/superpowers/specs/2026-12-22-line-matched-overlay-design.md)."""
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QFontMetrics, QTransform

from app.gui.translation_layout import LayoutBlock, font_at, place_blocks, wrap_lines

SCREEN = QRect(0, 0, 1920, 1080)
TEXT = ("Chúng ta phải rời khỏi nơi này trước khi trời tối, nếu không bọn chúng sẽ tìm thấy chúng ta và mọi thứ "
        "sẽ kết thúc.")


def block(text=TEXT, source=QRect(100, 200, 620, 86), px=18, line_height=22, pitch=32):
    item = LayoutBlock(source, text, px, "text", QColor(0, 0, 0), QColor(255, 255, 255), 0, QTransform(),
                       line_height=line_height, pitch=pitch)
    place_blocks([item], SCREEN, "grow")
    return item


def test_rows_sit_on_the_source_rows(qapp):
    item = block()
    fit = item.fit
    assert fit.rows and len(fit.rows) <= 3
    for i, center in enumerate(fit.row_centers):
        assert abs(center - (200 + 11 + 32 * i)) <= 1
    assert fit.text_left == 100


def test_background_covers_the_source_with_a_small_margin(qapp):
    fit = block().fit
    source = QRect(100, 200, 620, 86)
    assert fit.rect.contains(source)
    assert fit.rect.left() >= 100 - 4 and fit.rect.right() <= source.right() + 4
    assert fit.scroll == 0


def test_rows_break_between_words(qapp):
    fit = block().fit
    words = TEXT.split()
    assert " ".join(row.strip() for row in fit.rows).split() == words


def test_longer_translation_continues_below_on_the_same_pitch(qapp):
    item = block(text=TEXT + " " + TEXT, source=QRect(100, 200, 400, 54))
    fit = item.fit
    assert len(fit.rows) > 2
    steps = [b - a for a, b in zip(fit.row_centers, fit.row_centers[1:])]
    assert all(abs(step - 32) <= 1 for step in steps)
    assert fit.rect.bottom() >= fit.row_centers[-1] + 11


def test_without_row_data_the_old_layout_is_kept(qapp):
    item = block(line_height=0, pitch=0)
    assert not item.fit.rows


def test_wrap_lines_keeps_words_whole(qapp):
    rows = wrap_lines("một hai ba bốn năm sáu bảy tám chín mười", 18, 120)
    assert len(rows) > 1
    width = QFontMetrics(font_at(18)).horizontalAdvance
    assert all(width(row.rstrip()) <= 120 for row in rows)
    assert " ".join(row.strip() for row in rows) == "một hai ba bốn năm sáu bảy tám chín mười"
