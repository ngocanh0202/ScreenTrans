from PySide6.QtCore import QPoint, QRect, Qt

from app.config import Overlay as OverlayCfg
from app.gui.fullscreen import FullscreenOverlay, block_rect
from app.pipeline import Segment


def test_block_rect_adds_capture_origin():
    assert block_rect((10, 20, 110, 60), (1920, 0)) == (1930, 20, 100, 40)


def _overlay(qtbot, geometry=QRect(0, 0, 1920, 1080), dpr=1.0):
    w = FullscreenOverlay(OverlayCfg(), geometry, dpr)
    qtbot.addWidget(w)
    w.present()
    return w


def seg(src, tr, box, kind="text"):
    return Segment(kind, src, tr if kind == "text" else None, box)


def test_blocks_appear_as_added_at_logical_positions(qtbot):
    w = _overlay(qtbot)
    w.add_segment(seg("AUTO", "TỰ ĐỘNG", (100, 50, 180, 74)), (0, 0))
    assert len(w.blocks) == 1  # visible before finish()
    w.add_segment(seg("Druvis III", None, (557, 763, 706, 793), kind="name"), (0, 0))
    w.add_segment(seg("Hello there.", "Xin chào.", (546, 828, 1181, 859)), (0, 0))
    assert [b.source for b in w.blocks] == [QRect(100, 50, 80, 24), QRect(557, 763, 149, 30), QRect(546, 828, 635, 31)]
    assert w.translating
    w.finish()
    assert not w.translating


def test_scaled_screen(qtbot):
    w = _overlay(qtbot, QRect(0, 0, 1280, 720), 1.5)
    w.add_segment(seg("Hi.", "Chào.", (300, 300, 900, 450)), (0, 0))
    assert w.blocks[0].source == QRect(200, 200, 400, 100)


def test_window_overlay_anchors_to_native_pixels_and_stays_out_of_covering_window(qtbot):
    origin = (-1400, 163)
    w = FullscreenOverlay(OverlayCfg(), QRect(-1536, 0, 1024, 768), 1.5,
                          (*origin, 750, 510), ((-1100, 163, 150, 510),))
    qtbot.addWidget(w)
    w.set_segments([seg("Mail", "Thư mới cần xử lý và lưu trữ" * 3, (15, 18, 75, 42)),
                    seg("Tasks", "Việc", (105, 18, 165, 42))], origin)
    assert w.blocks[0].source == QRect(101, 121, 40, 16)
    assert w.blocks[1].source == QRect(161, 121, 40, 16)
    assert all(w._viewport.contains(block.fit.bounds) for block in w.blocks)
    assert not w.blocks[0].fit.bounds.intersects(w.blocks[1].source)
    assert all(not block.fit.bounds.intersects(w._covered[0]) for block in w.blocks)


def test_long_text_is_never_cut(qtbot):
    """The whole translation is shown: the box may run past the source text (no "…", no expand button)."""
    w = _overlay(qtbot)
    text = ("rất dài " * 60).strip()
    w.add_segment(seg("x", text, (0, 0, 120, 20)), (0, 0))
    b = w.blocks[0]
    assert b.text == text and b.draw_height > 20 * 3 and not b.fit.scroll


def test_click_block_opens_detail_and_escape_closes(qtbot):
    w = _overlay(qtbot)
    w.add_segment(seg("Hello there.", "Xin chào.", (100, 100, 400, 140)), (0, 0))
    qtbot.mouseClick(w, Qt.LeftButton, pos=QPoint(150, 120))
    assert w.detail is not None and "Hello there." in w.detail.text()
    qtbot.keyClick(w, Qt.Key_Escape)
    assert not w.isVisible()


def test_click_empty_area_closes(qtbot):
    w = _overlay(qtbot)
    w.add_segment(seg("Hello.", "Chào.", (100, 100, 400, 140)), (0, 0))
    qtbot.mouseClick(w, Qt.LeftButton, pos=QPoint(900, 900))
    assert not w.isVisible()


def test_tilted_segment_is_drawn_rotated(qtbot):
    from PySide6.QtCore import QRect

    from app.config import Overlay
    from app.gui.fullscreen import FullscreenOverlay
    from app.pipeline import Segment

    o = FullscreenOverlay(Overlay(), QRect(0, 0, 1920, 1080), 1.0)
    qtbot.addWidget(o)
    o.add_segment(Segment("text", "At the moment", "Lúc này", (100, 300, 700, 330), angle=-8.0), (0, 0))
    assert o.blocks[-1].angle == -8.0
    o.grab()


def test_i5_clicking_a_tilted_block_hits_it(qtbot):
    from PySide6.QtCore import QPoint, QRect

    from app.config import Overlay
    from app.gui.fullscreen import FullscreenOverlay
    from app.ocr.deskew import rotate_point, unrotate_point
    from app.pipeline import Segment

    o = FullscreenOverlay(Overlay(), QRect(0, 0, 1920, 1080), 1.0)
    qtbot.addWidget(o)
    dcx, dcy = rotate_point(1200, 800, 15)  # a block drawn centred at screen (1200, 800), tilted 15 degrees
    o.add_segment(Segment("text", "At the moment", "Lúc này", (dcx - 150, dcy - 15, dcx + 150, dcy + 15), angle=15.0), (0, 0))
    hit = o._block_at(QPoint(1200, 800))
    assert hit is o.blocks[-1]
    x, y = unrotate_point(dcx, dcy, 0)  # the unrotated rect centre: not on the drawn block any more
    assert o._block_at(QPoint(round(x), round(y))) is None


def test_a_long_block_near_the_bottom_moves_up(qtbot):
    w = _overlay(qtbot)
    text = ("rất dài " * 60).strip()
    h = w.height()
    w.add_segment(seg("x", text, (0, h - 30, 120, h - 10)), (0, 0))
    b = w.blocks[0]
    assert b.text == text and b.rect.top() < h - 30 and b.rect.contains(b.source) and w.rect().contains(b.fit.bounds)


def test_increased_font_uses_source_size_when_there_is_room(qtbot):
    w = _overlay(qtbot, QRect(-800, 0, 800, 600), 1.5)
    w.cfg.text_scale = 1.5
    w.add_segment(Segment("text", "Hello", "Chào", (100, 110, 400, 190), line_height=30), (-800, 0))
    block = w.blocks[0]
    assert block.px == 24 and block.rect.contains(block.source) and not block.fit.scroll


def test_rotated_translation_fits_screen_and_keeps_source_covered(qtbot):
    w = _overlay(qtbot, QRect(0, 0, 500, 250))
    w.cfg.text_scale = 1.5
    w.add_segment(Segment("text", "English", "Một bản dịch khá dài. " * 18,
                          (45, 190, 225, 212), angle=7.0, line_height=22), (0, 0))
    block = w.blocks[0]
    assert w.rect().contains(block.fit.bounds) and block.rect.contains(block.source)
    assert block.fit.transform == block.transform and not block.fit.scroll
