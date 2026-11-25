"""Windows.Media.Ocr through winocr, returning lines with boxes in source-image pixels."""
from PIL import Image

from app.ocr.base import INSTALL_HINT, Line, OcrUnavailable


def language_available(lang: str) -> bool:
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine

    return OcrEngine.try_create_from_language(Language(lang)) is not None


def _to_rgb(img: Image.Image) -> Image.Image:
    if img.mode == "RGB":
        return img
    rgba = img.convert("RGBA")
    bg = Image.new("RGB", rgba.size, (255, 255, 255))
    bg.paste(rgba, mask=rgba.getchannel("A"))
    return bg


def line_from_words(text: str, rects: list[dict], scale: float) -> Line:
    """One OCR line from its word boxes (OCR image pixels): tilted lines get their angle and a box in the
    straightened frame (ocr/deskew.py); `scale` undoes the upscaling of small images."""
    from app.ocr.deskew import from_words

    angle, left, top, width, height = from_words(
        [(r["x"] / scale, r["y"] / scale, r["width"] / scale, r["height"] / scale) for r in rects])
    return Line(text, left, top, width, height, angle)


MAX_DIMENSION = 10000  # Windows.Media.Ocr.OcrEngine.MaxImageDimension
# "Độ nhận diện chữ": Windows OCR has no sensitivity / confidence setting of its own; what helps small text is
# enlarging the image first (docs/superpowers/reports/2026-11-25-ocr-upscale.md). Normal-size text reads as well
# or worse when enlarged, and 2-3x slower, so 1x stays the default.
OCR_SCALES = [(1.0, "Thường — nhanh"), (1.5, "Chữ nhỏ (phóng ×1.5)"), (2.0, "Chữ rất nhỏ (phóng ×2)")]


def ocr_scale(img_w: int, img_h: int, upscale: float, min_height: int) -> float:
    """The factor the image is enlarged by: the chosen upscale, at least enough for `min_height`, never past
    the engine's largest image."""
    scale = max(1.0, upscale)
    if 0 < img_h < min_height:
        scale = max(scale, min_height / img_h)
    longest = max(img_w, img_h, 1)
    return max(1.0, min(scale, MAX_DIMENSION / longest))


class WindowsOcr:
    def __init__(self, lang: str = "en", min_height: int = 32, upscale: float = 1.0):
        self.lang = lang
        self.min_height = min_height
        self.upscale = upscale  # set from the settings (Độ nhận diện chữ); read once per image

    def recognize(self, img: Image.Image) -> list[Line]:
        import winocr

        img = _to_rgb(img)
        scale = ocr_scale(img.width, img.height, self.upscale, self.min_height)
        if scale != 1.0:
            img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
        try:
            result = winocr.recognize_pil_sync(img, self.lang)
        except Exception as e:
            if not language_available(self.lang):
                raise OcrUnavailable(INSTALL_HINT) from e
            raise
        lines = []
        for line in result.get("lines") or []:
            rects = [w["bounding_rect"] for w in line.get("words") or []]
            if rects:
                lines.append(line_from_words(line["text"], rects, scale))
        return lines
