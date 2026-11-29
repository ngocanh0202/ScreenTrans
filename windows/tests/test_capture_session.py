"""Protocol and geometry checks for the out-of-process Windows capture backend."""

from io import BytesIO
import os
import subprocess
import sys
from time import monotonic, sleep

import pytest

from app.screen_session import NormalizedRegion, ScreenSession
from app.wgc_capture import CaptureFrame, ProtocolError, read_message, write_message


def test_protocol_round_trips_metadata_and_separate_pixels():
    stream = BytesIO()
    pixels = bytes([8, 9, 10, 255]) * 2
    write_message(stream, {"id": 7, "status": "ready"}, pixels)
    stream.seek(0)
    header, body = read_message(stream)
    assert header["id"] == 7 and header["status"] == "ready"
    assert body == pixels


def test_protocol_rejects_invalid_and_truncated_lengths():
    with pytest.raises(ProtocolError):
        read_message(BytesIO(b"\xff\xff\xff\xff"))
    stream = BytesIO()
    write_message(stream, {"id": 1}, b"pixels")
    with pytest.raises(ProtocolError):
        read_message(BytesIO(stream.getvalue()[:-1]))


def test_bgra_stride_and_scaled_region_map_to_original_content():
    row = bytes([30, 20, 10, 255, 60, 50, 40, 255, 0, 0, 0, 0])
    frame = CaptureFrame.decode({"id": 1, "source_id": "source", "geometry_revision": 2,
                                 "bounds": [-300, 60, 2, 1], "timestamp": 7.0, "stride": 12}, row)
    assert frame.image.getpixel((1, 0)) == (40, 50, 60)
    region = NormalizedRegion(0.5, 0, 1, 1)
    assert region.pixels(2, 1) == (1, 0, 1, 1)
    assert region.pixels(100, 80) == (50, 0, 50, 80)
    with pytest.raises(ProtocolError):
        CaptureFrame.decode({"id": 1, "source_id": "source", "geometry_revision": 2,
                             "bounds": [0, 0, 2, 1], "timestamp": 7.0, "stride": 7}, row)


def test_ticket_rejects_late_result_after_geometry_or_provider_changes():
    session = ScreenSession(2, "a", "region", "live", "default", "windows", "local", "v1")
    ticket = session.issue(1)
    assert session.accepts(ticket, 1)
    session.geometry_revision += 1
    assert not session.accepts(ticket, 1)
    ticket = session.issue(2)
    session.provider = "firefox"
    assert not session.accepts(ticket, 2)


def test_source_filter_and_preview_follow_the_selected_window(qtbot):
    from PIL import Image
    from app.gui.source_picker import SourcePicker
    from app.screen_session import CaptureSource

    monitor = CaptureSource("m", "monitor", "Màn hình 1", (0, 0, 1920, 1080))
    mail = CaptureSource("w", "window", "Mail", (40, 60, 640, 480))
    picker = SourcePicker()
    qtbot.addWidget(picker)
    picker.show()
    picker.set_sources([monitor, mail])
    picker.source_filter.setCurrentIndex(picker.source_filter.findData("window"))
    assert picker.sources.item(0).isHidden()
    with qtbot.waitSignal(picker.preview_requested, check_params_cb=lambda source: source == mail):
        picker.sources.setCurrentRow(1)
    picker.show_preview(monitor, Image.new("RGB", (200, 100), "red"))
    assert picker.preview_image.pixmap().isNull()
    picker.show_preview(mail, Image.new("RGB", (200, 100), "blue"))
    assert picker.preview_image.pixmap().toImage().pixelColor(30, 30).name() == "#0000ff"


def test_fullscreen_region_selection_maps_back_to_the_source(qtbot):
    from PIL import Image
    from PySide6.QtCore import QPoint, Qt
    from app.gui.source_picker import RegionPicker

    frame = CaptureFrame("w", 1, (40, 60, 320, 200), 1, Image.new("RGB", (320, 200)))
    picker = RegionPicker(frame)
    qtbot.addWidget(picker)
    picker.open_fullscreen()
    assert picker.isFullScreen()
    area = picker.surface._image_rect()
    start = area.topLeft() + QPoint(area.width() // 4, area.height() // 4)
    end = area.topLeft() + QPoint(area.width() * 3 // 4 - 1, area.height() * 3 // 4 - 1)
    qtbot.mousePress(picker.surface, Qt.LeftButton, pos=start)
    qtbot.mouseRelease(picker.surface, Qt.LeftButton, pos=end)
    with qtbot.waitSignal(picker.accepted):
        qtbot.keyClick(picker.confirm, Qt.Key_Return)
    assert picker.region.pixels(320, 200) == pytest.approx((80, 50, 160, 100), abs=1)


@pytest.mark.local
@pytest.mark.skipif(sys.platform != "win32", reason="requires the Windows desktop")
def test_native_captures_exact_window_even_when_occluded():
    from app.process_lifecycle import HelperProcesses
    from app.wgc_capture import CaptureError, WindowsCaptureBackend

    script = """
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget
app = QApplication([])
windows = []
for name, color in [('A', 'red'), ('B', 'blue')]:
    window = QWidget()
    window.setWindowTitle('ScreenTrans WGC Fixture ' + name)
    window.setGeometry(80, 80, 280, 200)
    window.setStyleSheet('background: ' + color)
    window.show()
    windows.append(window)
windows[-1].raise_()
QTimer.singleShot(10000, app.quit)
app.exec()
"""
    env = {**os.environ, "QT_QPA_PLATFORM": "windows"}
    with subprocess.Popen([sys.executable, "-c", script], env=env) as fixture:
        helpers = HelperProcesses()
        backend = WindowsCaptureBackend(helpers)
        try:
            candidates = {}
            deadline = monotonic() + 4
            while monotonic() < deadline and len(candidates) < 2:
                candidates = {s.label.split("  ·", 1)[0][-1]: s for s in backend.list_sources()
                              if s.label.startswith("ScreenTrans WGC Fixture ")}
                if len(candidates) < 2:
                    sleep(0.15)
            assert set(candidates) == {"A", "B"}
            with pytest.raises(CaptureError, match="chọn lại nguồn"):
                backend.open("expired-token")
            for key, expected in (("A", (255, 0, 0)), ("B", (0, 0, 255))):
                preview = backend.preview(candidates[key].source_id)
                assert preview is not None and preview.width <= 384 and preview.height <= 240
                assert preview.getpixel((preview.width // 2, preview.height // 2)) == expected
                source_id = backend.open(candidates[key].source_id)
                status, frame = backend.read(source_id, wait=1.8)
                assert status == "ready" and frame is not None
                assert frame.image.getpixel((frame.image.width // 2, frame.image.height // 2)) == expected
                if key == "A":
                    assert candidates["B"].bounds in frame.covered
                status, snapshot = backend.snapshot(source_id)
                assert status == "ready" and snapshot.source_id == source_id
                assert snapshot.timestamp >= frame.timestamp and snapshot.bounds == frame.bounds
                assert snapshot.image.getpixel((snapshot.image.width // 2, snapshot.image.height // 2)) == expected
                backend.close(source_id)
                backend.close(source_id)
                assert backend.read(source_id) == ("expired", None)
        finally:
            helpers.close(monotonic() + 1)
            fixture.terminate()
