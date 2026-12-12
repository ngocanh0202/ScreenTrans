from PIL import Image


from app.cache import TranslationCache
from app.glossary import Glossary
from app.live.regions import load_live_regions, save_live_regions
from app.live.thumb import diff, gray_thumb
from app.pipeline import Pipeline
from app.text.postprocess import Paragraph
from fakes import FakeOcr, FakeTranslator


def _p(text, top=0.0):
    from app.text.postprocess import split_sentences
    return Paragraph("text", text, split_sentences(text), 0, top, 100, top + 20)


def test_iter_sentences_yields_after_each_sentence_with_placeholders():
    tr = FakeTranslator(lambda s: "VI " + s)
    p = Pipeline(FakeOcr([]), tr, Glossary([]), TranslationCache(10, None))
    name = Paragraph("name", "Druvis III", [], 0, 0, 10, 10)
    steps = list(p.iter_sentences([name, _p("One. Two.", 20)]))
    assert [s[1].translation for s in steps] == ["VI One. …", "VI One. VI Two."]
    assert all(s[0].kind == "name" for s in steps)
    assert [c for c in tr.calls] == [["One."], ["Two."]]


def test_iter_sentences_with_no_text_yields_once():
    p = Pipeline(FakeOcr([]), FakeTranslator(str.upper), Glossary([]), TranslationCache(10, None))
    assert list(p.iter_sentences([])) == [[]]


def test_iter_sentences_keeps_source_line_height():
    p = Pipeline(FakeOcr([]), FakeTranslator(str.upper), Glossary([]), TranslationCache(10, None))
    paragraph = Paragraph("text", "One. Two.", ["One.", "Two."], 0, 0, 100, 36, line_height=16)
    assert [step[0].line_height for step in p.iter_sentences([paragraph])] == [16, 16]


def test_live_regions_round_trip(tmp_path):
    assert load_live_regions(tmp_path) == []
    save_live_regions(tmp_path, [(10, 20, 300, 80), (-1920, 0, 100, 50)])
    assert load_live_regions(tmp_path) == [(10, 20, 300, 80), (-1920, 0, 100, 50)]
    (tmp_path / "live_regions.json").write_text("garbage", encoding="utf-8")
    assert load_live_regions(tmp_path) == []


def test_thumb_diff():
    black = Image.new("RGB", (640, 120), (0, 0, 0))
    white = Image.new("RGB", (640, 120), (255, 255, 255))
    a, b = gray_thumb(black), gray_thumb(white)
    assert a.shape == (30, 160)
    assert diff(a, gray_thumb(black)) == 0
    assert diff(a, b) == 30 * 160  # every cell changed
    assert diff(a, gray_thumb(Image.new("RGB", (100, 100)))) == float("inf")
    dot = black.copy()
    dot.putpixel((5, 5), (255, 255, 255))
    assert diff(a, gray_thumb(dot)) < 5


def test_live_scope_persists_and_maps_old_modes_to_region(tmp_path):
    from app.live.regions import load_live_scope, save_live_scope

    assert load_live_scope(tmp_path) == "region"
    save_live_scope(tmp_path, "screen")
    assert load_live_scope(tmp_path) == "screen"
    for old in ("dialogue", "area", "junk"):
        (tmp_path / "live_mode.txt").write_text(old, encoding="utf-8")
        assert load_live_scope(tmp_path) == "region"


def test_area_overlay_draws_and_removes_blocks(qtbot):
    from PySide6.QtCore import QRect, Qt

    from app.config import Overlay
    from app.gui.live_overlay import AreaOverlay

    ao = AreaOverlay(Overlay(), QRect(0, 0, 1920, 1080), 1.0)
    qtbot.addWidget(ao)
    assert ao.windowFlags() & Qt.WindowTransparentForInput
    ao.set_block("b1", "Chào.", (0, 0, 100, 20), (100, 100))
    ao.set_block("b2", "Druvis III", (0, 30, 100, 50), (100, 100), "name")
    assert ao.blocks["b1"].text == "Chào." and ao.isVisible()
    ao.remove_block("b1")
    assert list(ao.blocks) == ["b2"]


def test_area_overlay_uses_the_source_size_and_colours(qtbot):
    from PySide6.QtCore import QRect

    from app.config import Overlay
    from app.gui.live_overlay import AreaOverlay
    from app.live.style import BlockStyle

    ao = AreaOverlay(Overlay(), QRect(0, 0, 1920, 1080), 1.5)
    qtbot.addWidget(ao)
    ao.set_block("b1", "Chào.", (0, 0, 300, 45), (0, 0), font_px=36,
                 colors=BlockStyle((20, 20, 20), (250, 250, 250)))
    b = ao.blocks["b1"]
    assert b.px == 24  # 36 physical px on a 150% screen
    assert b.fg.getRgb()[:3] == (20, 20, 20) and b.bg.getRgb()[:3] == (250, 250, 250) and b.bg.alpha() == 255
    ao.set_block("b2", "Một câu khá dài " * 6, (0, 100, 300, 145), (0, 0), font_px=36)
    grown = ao.blocks["b2"]
    assert grown.px == 24 and grown.draw_height > 45  # long_text "grow": the box extends, the font stays
    assert grown.fg.name() == "#e0e0e0"
    assert grown.bg.alpha() == round(255 * 0.94) and grown.bg.name() == "#121212"
    compact = AreaOverlay(Overlay(long_text="shrink"), QRect(0, 0, 1920, 1080), 1.5)
    qtbot.addWidget(compact)
    compact.set_block("b2", "Một câu dịch vừa phải", (0, 100, 225, 145), (0, 0), font_px=36)
    block = compact.blocks["b2"]
    assert block.px < 24 and block.rect == block.source and not block.fit.scroll


def test_tilted_block_is_drawn_rotated(qtbot):
    from PySide6.QtCore import QRect

    from app.config import Overlay
    from app.gui.live_overlay import AreaOverlay

    ao = AreaOverlay(Overlay(), QRect(0, 0, 1920, 1080), 1.0)
    qtbot.addWidget(ao)
    ao.set_block("b1", "Một người khách kiên trì", (100, 300, 700, 330), (0, 0), font_px=24, angle=-8.0)
    assert ao.blocks["b1"].angle == -8.0
    ao.grab()  # paints with the rotation without errors


def test_text_scale_multiplies_the_source_size(qtbot):
    from PySide6.QtCore import QRect

    from app.config import Overlay
    from app.gui.live_overlay import AreaOverlay

    ao = AreaOverlay(Overlay(text_scale=1.5), QRect(0, 0, 1920, 1080), 1.0)
    qtbot.addWidget(ao)
    ao.set_block("b", "Chào.", (0, 0, 400, 40), (0, 0), font_px=20)
    assert ao.blocks["b"].px == 30


def test_a_short_line_appearing_on_a_full_screen_counts_as_a_change():
    """Regression: the mean over a 64-px thumbnail hid new dialogue (diff ~0.4), so only the first line was read."""
    from PIL import ImageDraw, ImageFont

    screen = Image.new("RGB", (2048, 942), (40, 44, 52))
    talk = screen.copy()
    ImageDraw.Draw(talk).text((600, 820), "Hi.", fill=(235, 235, 235), font=ImageFont.load_default(36))
    assert diff(gray_thumb(screen), gray_thumb(talk)) > 5
    # JPEG-like noise / a 2 % brightness flicker everywhere is not a change
    flicker = screen.point(lambda v: min(255, int(v * 1.02) + 1))
    assert diff(gray_thumb(screen), gray_thumb(flicker)) <= 5


def test_live_translation_stays_anchored_and_covers_the_source(qtbot):
    from PySide6.QtCore import QRect

    from app.config import Overlay
    from app.gui.live_overlay import AreaOverlay

    ao = AreaOverlay(Overlay(), QRect(0, 0, 1920, 1080), 1.0)
    qtbot.addWidget(ao)
    ao.set_block("b1", "Chào.", (0, 100, 300, 130), (0, 0), font_px=30)
    b = ao.blocks["b1"]
    assert b.rect.top() == 100 and b.rect.contains(b.source)
    ao.set_block("n1", "Druvis III", (0, 50, 100, 70), (0, 0), "name", font_px=20)
    assert ao.blocks["n1"].rect.top() == 50  # names are not moved


def test_long_live_translations_are_never_cut_and_stay_on_screen(qtbot):
    """No "…": the box grows past the source line at the source size; near the bottom of the screen it moves up
    instead of running off."""
    from PySide6.QtCore import QRect

    from app.config import Overlay
    from app.gui.live_overlay import AreaOverlay

    text = ("Một câu dịch rất dài " * 30).strip()
    ao = AreaOverlay(Overlay(), QRect(0, 0, 1920, 1080), 1.0)
    qtbot.addWidget(ao)
    ao.set_block("b1", text, (0, 100, 300, 130), (0, 0), font_px=30)
    b = ao.blocks["b1"]
    assert b.text == text and b.draw_height > 30 * 3  # taller than the source line, nothing cut
    assert b.px == 30  # the source size is kept
    short = ("Một câu dịch rất dài " * 6).strip()
    ao.set_block("b2", short, (0, 1040, 300, 1070), (0, 0), font_px=30)
    low = ao.blocks["b2"]
    assert low.text == short and low.rect.top() < 1040 and low.rect.top() + low.draw_height <= 1080
    assert not low.fit.scroll


def test_a_short_source_line_does_not_drop_the_last_word(qtbot):
    """"Hello" -> "Xin chào": the box was as wide as the source, so "chào" went to a second line."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QFontMetrics

    from app.config import Overlay
    from app.gui.live_overlay import AreaOverlay
    from app.gui.translation_layout import PAD, font_at

    ao = AreaOverlay(Overlay(), QRect(0, 0, 1920, 1080), 1.0)
    qtbot.addWidget(ao)
    source_w = QFontMetrics(font_at(30)).horizontalAdvance("Hello") + 2 * PAD
    ao.set_block("b1", "Xin chào", (0, 100, source_w, 130), (0, 0), font_px=30)
    b = ao.blocks["b1"]
    assert QFontMetrics(font_at(b.px)).horizontalAdvance("Xin chào") <= b.rect.width() - 2 * b.fit.padding
    assert b.rect.left() == 0
    ao.set_block("b2", "Xin chào", (1860, 300, 1920, 330), (0, 0), font_px=30)
    assert ao.blocks["b2"].rect.right() < 1920  # never past the screen edge


def test_translations_never_cover_each_other(qtbot):
    """A translation taller than its source covered the next block's translation."""
    from PySide6.QtCore import QRect

    from app.config import Overlay
    from app.gui.live_overlay import AreaOverlay

    ao = AreaOverlay(Overlay(), QRect(0, 0, 1920, 1080), 1.0)
    qtbot.addWidget(ao)
    ao.set_block("n1", "Druvis III", (0, 60, 150, 90), (0, 0), "name", font_px=24)
    ao.set_block("b1", ("Một câu dịch khá dài " * 8).strip(), (0, 100, 300, 130), (0, 0), font_px=30)
    ao.set_block("b2", "Câu tiếp theo.", (0, 140, 300, 170), (0, 0), font_px=30)
    placed = ao.placed()
    rects = list(placed.values())
    assert all(not a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])
    assert placed["n1"].top() == 60 and placed["b2"].contains(ao.blocks["b2"].source)
    ao.grab()  # paints at the placed positions


def test_oversized_translation_scrolls_in_place_at_readable_size(qtbot):
    from PySide6.QtCore import QRect

    from app.config import Overlay
    from app.gui.live_overlay import AreaOverlay

    overlay = AreaOverlay(Overlay(text_scale=1.5), QRect(0, 0, 200, 90), 1.0)
    qtbot.addWidget(overlay)
    text = "Đây là bản dịch rất dài. " * 120
    overlay.set_block("sentence", text, (0, 60, 120, 86), (0, 0), font_px=24)
    block = overlay.blocks["sentence"]
    assert block.text == text and block.fit.scroll > 0 and block.px >= 9
    assert overlay.rect().contains(block.fit.bounds) and block.rect.contains(block.source)
    assert overlay._scroll_timer.isActive()
    overlay.remove_block("sentence")
    assert not overlay._scroll_timer.isActive()
