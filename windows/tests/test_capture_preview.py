"""The picture of the source on the home page: what it draws and where, when it is fed, and what it forgets."""
import itertools
from dataclasses import replace

import pytest
from PIL import Image
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QLabel, QMenu

from app.config import Overlay
from app.gui.capture_preview import CapturePreview
from app.gui.source_picker import READABLE
from app.ocr.deskew import bounds, shifted, unrotate_point
from app.pipeline import Segment
from app.screen_session import NormalizedRegion
from app.text.postprocess import Paragraph
from test_app import _committed_source, _selected_monitor_live

WHITE, GREEN, BLACK, NIGHT = (255, 255, 255), (0, 160, 0), (0, 0, 0), (10, 10, 60)
TEXT = Segment("text", "The gate is shut.", "Cổng đóng rồi.", (400, 700, 1200, 800))


def _picture(color=WHITE, size=(1600, 900)):
    return Image.new("RGB", size, color)


def _preview(qtbot, size=(640, 360), color=WHITE, frame=(1600, 900)):
    preview = CapturePreview(Overlay(text_scale=0.5))  # the text fits in its box: nothing needs to grow
    qtbot.addWidget(preview)
    preview.setPalette(QPalette(QColor("#121212")))
    preview.resize(*size)
    preview.set_state("live")
    preview.set_frame(_picture(color, frame))
    preview.show()
    return preview


def _render(preview):
    """The widget without the controls that lie over it."""
    for part in (preview.region_button, preview.source_button, preview.note):
        part.hide()
    image = preview.grab().toImage()
    assert image.devicePixelRatio() == 1
    return image


def _where(image, wanted):
    """The rectangle around the pixels that match."""
    points = [(x, y) for y in range(image.height()) for x in range(image.width()) if wanted(image.pixelColor(x, y))]
    if not points:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def _dark(color):
    return color.lightness() < 60


def _near(found, expected, off=1):
    assert found is not None and all(abs(a - b) <= off for a, b in zip(found, expected)), (found, expected)


# ---- what it draws -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("size, expected", [
    ((640, 360), (0, 0, 640, 360)), ((900, 270), (210, 0, 690, 270)), ((320, 400), (0, 110, 320, 290))])
def test_the_picture_keeps_its_shape(qtbot, size, expected):
    image = _render(_preview(qtbot, size))
    _near(_where(image, lambda c: c.lightness() > 200), expected)


def test_a_translation_lies_where_its_text_is(qtbot):
    preview = _preview(qtbot, (800, 600))  # half size, 75 px of margin above
    preview.set_segments([TEXT])
    area = QRect(0, 75, 800, 450)
    image = _render(preview).copy(area)
    _near(_where(image, _dark), (200, 350, 600, 400))


def test_a_tilted_translation_lies_where_its_text_is(qtbot):
    preview = _preview(qtbot, (800, 450))
    tilted = replace(TEXT, box=(400, 300, 1200, 400), angle=10.0)
    preview.set_segments([tilted])
    _near(_where(_render(preview), _dark), [v / 2 for v in bounds(tilted.box, 10.0)], off=2)


def test_moving_a_tilted_box_moves_it_on_the_screen():
    box = (10, 20, 110, 40)
    moved = shifted(box, 30.0, 200, 50)
    x, y = unrotate_point(*box[:2], 30.0)
    assert unrotate_point(*moved[:2], 30.0) == pytest.approx((x + 200, y + 50))
    assert shifted(box, 0.0, 5, 6) == (15, 26, 115, 46)


def test_the_region_has_a_border(qtbot):
    preview = _preview(qtbot, (800, 450), color=NIGHT)
    preview.set_regions([NormalizedRegion(0.25, 0.5, 0.75, 0.9)])
    found = _where(_render(preview), lambda c: c.red() > 200 and 90 < c.green() < 190 and c.blue() < 90)
    _near(found, (200, 225, 600, 405), off=2)
    preview.set_regions([])
    assert _where(_render(preview), lambda c: c.red() > 150) is None


def test_a_text_without_a_translation_is_not_covered(qtbot):
    preview = _preview(qtbot)
    preview.set_segments([replace(TEXT, translation=None)])
    assert _where(_render(preview), _dark) is None


def test_the_text_size_follows_the_settings(qtbot):
    cfg = Overlay()
    preview = CapturePreview(cfg)
    qtbot.addWidget(preview)
    preview.resize(800, 450)
    preview.set_frame(_picture())
    preview.set_segments([TEXT])

    def ink():
        found = _where(_render(preview), lambda c: 130 < c.lightness() < 250)
        return found[3] - found[1]

    small = ink()
    cfg.text_scale = 0.5
    assert ink() < small


# ---- a source that cannot be read --------------------------------------------------------------------------
def test_a_lost_source_keeps_its_last_picture_dimmed_with_the_reason(qtbot):
    preview = _preview(qtbot)
    bright = preview.grab().toImage().pixelColor(20, 200).lightness()
    assert preview.region_button.isVisible() and not preview.source_button.isVisible()
    preview.set_state("lost", "Nguồn đã đóng.")
    assert 0 < preview.grab().toImage().pixelColor(20, 200).lightness() < bright / 2
    assert preview.note.text() == "Nguồn đã đóng. Đây là hình gần nhất." and preview.note.isVisible()
    assert preview.note.text() in preview.accessibleDescription()
    assert preview.source_button.isVisible() and preview.source_button.text() == "Chọn nguồn khác"
    assert not preview.region_button.isVisible()
    with qtbot.waitSignal(preview.choose_source):
        preview.source_button.click()
    preview.set_state("live")
    assert not preview.note.isVisible() and preview.grab().toImage().pixelColor(20, 200).lightness() == bright


def test_the_button_on_the_picture_asks_for_a_region(qtbot):
    preview = _preview(qtbot)
    with qtbot.waitSignal(preview.choose_region):
        preview.region_button.click()


@pytest.mark.parametrize("black", [BLACK, (3, 3, 3)])
def test_a_black_picture_does_not_replace_the_last_one(qtbot, black):
    preview = _preview(qtbot, color=GREEN)
    preview.set_segments([TEXT])
    preview.set_frame(_picture(black, (800, 600)))
    assert preview.picture().getpixel((0, 0)) == GREEN and preview.segments() == [TEXT]
    assert "đen" in preview.note.text() and preview.note.isVisible()
    preview.set_frame(_picture(WHITE))
    assert preview.picture().getpixel((0, 0)) == WHITE and not preview.note.isVisible()


def test_a_dark_scene_is_not_a_black_picture(qtbot):
    preview = _preview(qtbot)
    dark = _picture(BLACK)
    dark.paste((90, 90, 90), (801, 451, 805, 453))  # one small light
    preview.set_frame(dark)
    assert preview.picture() is dark and not preview.note.isVisible()


def test_before_the_first_picture_it_says_what_it_waits_for(qtbot):
    preview = CapturePreview(Overlay())
    qtbot.addWidget(preview)
    preview.set_state("waiting")
    assert preview.note.text() == "Chưa có hình của nguồn."
    preview.set_state("lost", "Nguồn đã đóng.")
    assert preview.note.text() == "Nguồn đã đóng."  # there is no last picture to speak of


def test_another_size_drops_the_translations_and_no_picture_drops_all(qtbot):
    preview = _preview(qtbot)
    preview.set_segments([TEXT])
    preview.set_frame(_picture(GREEN))
    assert preview.segments() == [TEXT]
    preview.set_frame(_picture(GREEN, (1280, 720)))  # their places are of the old size
    assert preview.segments() == []
    preview.set_segments([TEXT])
    preview.set_frame(None)
    assert preview.picture() is None and preview.segments() == []


# ---- with the app behind it --------------------------------------------------------------------------------
@pytest.fixture
def played(qtbot, tmp_path):
    app, factory = _committed_source(qtbot, tmp_path)
    app.show_window()
    yield app
    app.selected_capture.shutdown()


def _see(app, color, size=None):
    """The source sends another picture."""
    capture = app.selected_capture
    capture._poll.stop()
    capture._receive("ready", replace(capture.frame, image=_picture(color, size or capture.frame.image.size)))


def _color(app):
    return app.window.home.preview.picture().getpixel((0, 0))


def test_it_is_fed_only_while_the_home_page_is_in_sight(qtbot, played):
    window, timer = played.window, played._preview_timer
    assert timer.isActive() and timer.interval() == 500
    _see(played, GREEN)
    qtbot.waitUntil(lambda: _color(played) == GREEN, timeout=1500)
    window.nav.buttons["history"].click()
    assert not timer.isActive()
    _see(played, WHITE)
    qtbot.wait(600)
    assert _color(played) == GREEN
    window.nav.buttons["home"].click()
    assert timer.isActive() and _color(played) == WHITE  # at once, not half a second later
    window.hide()
    assert not timer.isActive()
    played.show_window()
    assert timer.isActive()
    played.open_settings()  # a page over the home page
    assert not timer.isActive()


def test_it_never_asks_the_capture_for_more(qtbot, played, monkeypatch):
    capture = played.selected_capture
    capture._poll.stop()
    qtbot.waitUntil(lambda: not capture._reading)
    monkeypatch.setattr(capture.tasks, "submit", lambda *args: pytest.fail("a capture was asked for"))
    for _ in range(3):
        played._refresh_preview()


def test_an_expired_source_keeps_the_picture(qtbot, played):
    preview = played.window.home.preview
    played._refresh_preview()
    played.selected_capture._receive("expired", None)
    played._refresh_preview()
    assert played.selected_capture.frame is None and _color(played) == (255, 0, 0)
    assert preview.source_button.isVisible() and "Nguồn đã đóng" in preview.note.text()
    chosen = []
    played.selected_capture.choose_source = lambda *args: chosen.append(args)
    preview.source_button.click()
    assert len(chosen) == 1


@pytest.mark.parametrize("status", ["paused", "blocked"])
def test_a_source_that_cannot_be_read_now_is_dimmed_until_it_can(qtbot, played, status):
    capture, preview = played.selected_capture, played.window.home.preview
    capture._poll.stop()
    capture._receive(status, None)
    assert status not in READABLE and preview.note.isVisible() and preview.region_button.isVisible()
    capture._receive("ready", capture.frame)
    assert not preview.note.isVisible()


def _commit_another(app):
    backend = app.selected_capture.backend
    source = replace(backend.sources[0], source_id=backend.open(backend.sources[0].source_id))
    status, frame = backend.read(source.source_id)
    green = replace(frame, image=_picture(GREEN, frame.image.size))
    app.selected_capture._commit(source, status, green, "whole", None, None)


def _translate(qtbot, app, segments):
    app._read_selected_once()
    qtbot.waitUntil(lambda: bool(app._one_shots))
    app.worker.job_done.emit(next(iter(app._one_shots)), segments)


def test_another_source_drops_everything_of_the_old_one_at_once(qtbot, played):
    preview = played.window.home.preview
    _translate(qtbot, played, [replace(TEXT, box=(10, 20, 110, 40))])
    assert _color(played) == (255, 0, 0) and preview.segments()
    played.window.hide()  # nor does it need to be in sight for that
    _commit_another(played)
    assert _color(played) == GREEN and preview.segments() == []


def test_another_region_drops_the_translations_and_shows_the_region(qtbot, played):
    capture, preview = played.selected_capture, played.window.home.preview
    region = NormalizedRegion(0.1, 0.2, 0.9, 0.8)
    _translate(qtbot, played, [replace(TEXT, box=(10, 20, 110, 40))])
    capture.regions, capture.scope = [region], "region"
    capture._changed()
    assert preview.segments() == [] and preview.regions() == [region] and preview.picture() is not None
    played.set_window_scope("screen")
    assert preview.regions() == []  # the whole source is read


def test_a_one_shot_of_a_region_is_shown_at_its_place_in_the_picture(qtbot, played):
    capture, preview = played.selected_capture, played.window.home.preview
    capture.regions, capture.scope = [NormalizedRegion(0.25, 0.4, 0.75, 0.8)], "region"
    capture._changed()
    width, height = capture.frame.image.size
    left, top = capture.regions[0].pixels(width, height)[:2]
    _translate(qtbot, played, [replace(TEXT, box=(2, 3, 62, 23))])
    assert [s.box for s in preview.segments()] == [(left + 2, top + 3, left + 62, top + 23)]
    _translate(qtbot, played, [])  # the last read found nothing
    assert preview.segments() == []


def test_a_one_shot_while_the_window_is_hidden_is_there_when_it_comes_back(qtbot, played):
    played.window.hide()
    _translate(qtbot, played, [replace(TEXT, box=(10, 20, 110, 40))])
    played.selected_capture._receive("expired", None)
    played.show_window()
    preview = played.window.home.preview
    assert preview.picture() is not None and [s.translation for s in preview.segments()] == ["Cổng đóng rồi."]


_later = itertools.count(10_000, 10_000)


def _live_reads(app, text, top=20):
    live = app.live
    live._pending = True
    live.tick(live._clock() + next(_later))
    job = next(j for j in reversed(app.worker.jobs) if j.mode == "live_ocr")
    app.worker.ocr_done.emit(job.id, [[Paragraph("text", text, [text], 10, top, 150, top + 20)]])
    app.worker.job_done.emit(job.id, [])
    job = next(j for j in reversed(app.worker.jobs) if j.mode == "live_translate")
    app.worker.partial.emit(job.id, [[Segment("text", text, f"VI {text}", (0, 0, 1, 1))]])
    app.worker.job_done.emit(job.id, [])


def _said(app):
    return [s.translation for s in app.window.home.preview.segments()]


def test_live_and_one_shot_translations_are_both_shown_the_newest_wins(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    app.show_window()
    _live_reads(app, "Run.")
    app._refresh_preview()
    assert _said(app) == ["VI Run."]
    _translate(qtbot, app, [replace(TEXT, box=(10, 20, 110, 40))])
    app._refresh_preview()
    assert _said(app) == ["Cổng đóng rồi."]
    _live_reads(app, "Hide.")
    app._refresh_preview()
    assert _said(app) == ["VI Hide."]
    app.window.hide()
    _live_reads(app, "Wait.")
    app.stop_live()  # by its hotkey, in the game
    app.show_window()
    assert _said(app) == ["VI Wait."]
    source.shutdown()


@pytest.mark.parametrize("expires", [True, False])
def test_a_source_lost_while_the_window_is_hidden_leaves_its_last_picture(qtbot, played, expires):
    played.window.hide()  # the game is in front
    _see(played, GREEN)
    if expires:
        played.selected_capture._receive("expired", None)
    played.show_window()
    assert _color(played) == GREEN


@pytest.mark.parametrize("end", ["expired", "paused", "stopped"])
def test_what_live_showed_last_comes_with_the_picture_it_belongs_to(qtbot, tmp_path, end):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    app.show_window()
    _live_reads(app, "Run.")
    app._refresh_preview()
    app.window.hide()
    _see(app, GREEN)
    _live_reads(app, "Wait.")
    if end == "stopped":
        app.stop_live()
        _see(app, WHITE)
        assert _color(app) == GREEN  # already there, with the text over it
    else:
        source._receive(end, None)
        if app.live.running:
            app.live.tick(app.live._clock() + next(_later))  # Live clears its blocks
        app._restart_live()  # e.g. a setting that is changed meanwhile
    app.show_window()
    assert _said(app) == ["VI Wait."] and (end == "stopped" or _color(app) == GREEN)
    source.shutdown()


def test_a_correction_after_live_shows_in_the_preview(qtbot, tmp_path):
    from types import SimpleNamespace

    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    app.show_window()
    app.live._pending = True
    app.live.tick(app.live._clock() + next(_later))
    job = next(j for j in reversed(app.worker.jobs) if j.mode == "live_ocr")
    app.worker.ocr_done.emit(job.id, [[Paragraph("text", "Run. Hide.", ["Run.", "Hide."], 10, 20, 150, 40)]])
    job = next(j for j in reversed(app.worker.jobs) if j.mode == "live_translate")
    app.worker.partial.emit(job.id, [[Segment("text", t, f"VI {t}", (0, 0, 1, 1)) for t in ("Run.", "Hide.")]])
    app.stop_live()
    assert _said(app) == ["VI Run. VI Hide."]
    fix = SimpleNamespace(source="Hide.", machine="VI Hide.", corrected="Trốn đi.")
    app._apply_corrections(SimpleNamespace(corrections=lambda: [fix], parsed_terms=list), False, "g")
    assert _said(app) == ["VI Run. Trốn đi."]
    source.shutdown()


def test_a_correction_shows_in_the_preview(qtbot, played):
    from app.main import replace_translation

    _translate(qtbot, played, [replace(TEXT, box=(10, 20, 110, 40))])

    class Dialog:
        def corrections(self):
            from types import SimpleNamespace
            return [SimpleNamespace(source=TEXT.source, machine=TEXT.translation, corrected="Cửa khóa rồi.")]

        def parsed_terms(self):
            return []

    assert replace_translation(TEXT, {TEXT.source: "x"}).translation == "x"
    played._apply_corrections(Dialog(), False, "g")
    assert _said(played) == ["Cửa khóa rồi."]


def test_pictures_are_never_written_to_disk(qtbot, played, tmp_path, monkeypatch):
    monkeypatch.setattr(Image.Image, "save", lambda *args, **kw: pytest.fail("a picture was saved"))
    _translate(qtbot, played, [replace(TEXT, box=(10, 20, 110, 40))])
    played._refresh_preview()
    played.window.grab()
    played.selected_capture._receive("expired", None)
    played.window.hide()
    kinds = {path.suffix for path in tmp_path.rglob("*") if path.is_file()}
    assert kinds <= {".json", ".jsonl", ".txt"}, kinds


# ---- never our own window ----------------------------------------------------------------------------------
def test_the_windows_of_the_main_window_are_kept_out_of_captures(qtbot, played, monkeypatch):
    """Lists, tooltips and menus are windows of their own: over a captured screen they would be read and shown."""
    from app.gui import main_window

    kept_out = []
    monkeypatch.setattr(main_window, "exclude_from_capture", lambda hwnd: kept_out.append(hwnd) or True)
    combo = played.window.home.style_combo
    combo.showPopup()
    popup = combo.view().window()
    qtbot.waitUntil(popup.isVisible)
    assert int(popup.winId()) in kept_out and popup is not played.window
    combo.hidePopup()
    menu = QMenu(combo)
    tip = QLabel("tip", None, Qt.ToolTip)  # as Qt makes them on Windows: without a parent
    qtbot.addWidget(tip)
    for window in (menu, tip):
        window.show()
        assert int(window.winId()) in kept_out
        window.hide()
    played.window.hide()
    played.show_window()
    assert int(played.window.winId()) in kept_out and played.window.capture_excluded


def test_the_t_button_and_the_tray_menu_stay_in_the_users_screenshots(qtbot, played, monkeypatch):
    from app.gui import main_window

    kept_out = []
    monkeypatch.setattr(main_window, "exclude_from_capture", lambda hwnd: kept_out.append(hwnd) or True)
    played.window.hide()
    button = played._floating_button
    assert button.isVisible()
    played._menu.show()
    assert played._menu.isVisible()
    played._menu.hide()
    assert kept_out == []


@pytest.mark.parametrize("excluded", [True, False])
def test_a_list_that_could_not_be_kept_out_stops_the_reading_of_a_screen(qtbot, played, monkeypatch, excluded):
    from app import main
    from app.gui import main_window

    monkeypatch.setattr(main.QGuiApplication, "platformName", staticmethod(lambda: "windows"))
    played.window.capture_excluded = True
    ours = [played.window, played._floating_button, played.window.home.style_combo.view().window()]
    monkeypatch.setattr(main.QApplication, "topLevelWidgets", staticmethod(lambda: ours))  # not those of other tests
    screen, clean = played.selected_capture.source, played._clean_selected_capture
    assert screen.kind == "monitor" and clean(screen)
    monkeypatch.setattr(main_window, "exclude_from_capture", lambda hwnd: excluded)
    combo = played.window.home.style_combo
    combo.showPopup()
    qtbot.waitUntil(combo.view().window().isVisible)
    assert clean(screen) == excluded
    combo.hidePopup()
    assert clean(screen)
    played.window.hide()  # the T button is not meant to be kept out, and stops nothing
    assert played._floating_button.isVisible() and clean(screen)


def test_a_screen_that_shows_our_window_is_neither_previewed_nor_read(qtbot, tmp_path):
    app, backend, source = _selected_monitor_live(qtbot, tmp_path)
    source._poll.stop()
    qtbot.waitUntil(lambda: not source._reading)
    app.show_window()
    app._refresh_preview()
    source.can_read = lambda _: False  # Windows could not keep our window out of the picture
    backend._ready = lambda source_id: pytest.fail("the screen was read")
    source._poll_frame()
    app._refresh_preview()
    assert _color(app) == (255, 0, 0) and app.live._frame_provider() is None
    assert app.window.home.preview.note.isVisible()
    source.shutdown()
