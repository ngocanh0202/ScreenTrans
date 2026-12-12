import math
from types import SimpleNamespace

from PIL import Image

from app.ocr import engines
from app.ocr.rapid import RapidOcr, lines_from_rapid


def test_rapid_fragments_on_one_row_become_one_line():
    result = [([[200, 10], [300, 10], [300, 40], [200, 40]], "you going?", 0.9),
              ([[10, 12], [190, 12], [190, 42], [10, 42]], "Where are", 0.9),
              ([[10, 80], [200, 80], [200, 110], [10, 110]], "Next line.", 0.9)]
    lines = lines_from_rapid(result)
    assert [l.text for l in lines] == ["Where are you going?", "Next line."]
    assert (lines[0].left, lines[0].right) == (10, 300) and lines[0].angle == 0


def test_rapid_tilted_box_becomes_a_tilted_line():
    a = math.radians(15)
    p0 = (100, 100)
    p1 = (100 + 300 * math.cos(a), 100 + 300 * math.sin(a))
    p2 = (p1[0] - 30 * math.sin(a), p1[1] + 30 * math.cos(a))
    p3 = (p0[0] - 30 * math.sin(a), p0[1] + 30 * math.cos(a))
    (line,) = lines_from_rapid([([p0, p1, p2, p3], "At the moment", 0.9)])
    assert abs(line.angle - 15) < 0.1 and abs(line.width - 300) < 0.5 and abs(line.height - 30) < 0.5


def test_engine_registry_names_and_availability():
    assert [engine.name for engine in engines.WINDOWS] == ["windows", "rapid"]
    assert engines.available("windows") is True
    assert isinstance(engines.available("rapid"), bool)
    assert engines.available("nope") is False


def test_rapid_identity_displays_both_models_and_installed_version(monkeypatch):
    monkeypatch.setattr(engines, "version", lambda name: "3.10.0+test")
    identity = engines.rapid_details()
    assert identity.version == "3.10.0+test"
    assert identity.detection == "PP-OCRv6_det_small.onnx"
    assert identity.recognition == "PP-OCRv6_rec_small.onnx"
    assert "3.10.0+test" in identity.label


def test_ppocr_v6_converts_structured_results_to_screen_coordinates():
    engine = RapidOcr.__new__(RapidOcr)
    image = Image.new("RGBA", (320, 100))

    def recognize(pixels):
        assert pixels.mode == "RGB" and pixels.size == image.size
        return SimpleNamespace(boxes=[[[10, 20], [200, 20], [200, 50], [10, 50]]],
                               txts=("Hello world",), scores=(0.99,))

    engine._engine = recognize
    (line,) = engine.recognize(image)
    assert line.text == "Hello world"
    assert (line.left, line.top, line.right, line.bottom) == (10, 20, 200, 50)

    engine._engine = lambda pixels: SimpleNamespace(boxes=None, txts=None, scores=None)
    assert engine.recognize(image) == []


def test_ppocr_fixed_scale_restores_source_coordinates():
    engine = RapidOcr.__new__(RapidOcr)
    engine.upscale = 1.5

    def recognize(image):
        assert image.size == (450, 150)
        return SimpleNamespace(boxes=[[[15, 30], [75, 30], [75, 60], [15, 60]]],
                               txts=("Hello",), scores=(0.99,))

    engine._engine = recognize
    (line,) = engine.recognize_screen(Image.new("RGB", (300, 100)))
    assert (line.left, line.top, line.right, line.bottom) == (10, 20, 50, 40)
