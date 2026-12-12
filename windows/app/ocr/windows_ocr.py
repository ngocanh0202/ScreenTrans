"""Windows.Media.Ocr through winocr, returning lines with boxes in source-image pixels."""
from statistics import median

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


def screen_lines_from_words(text: str, words: list[dict], scale: float) -> list[Line]:
    """WinRT sometimes returns separate controls at the same y as a single line."""
    rects = [word["bounding_rect"] for word in words]
    whole_line = line_from_words(text, rects, scale)
    if abs(whole_line.angle) > 6 or not all(word.get("text") for word in words):
        return [whole_line]
    gap = max(6 * scale, 1.1 * median(rect["height"] for rect in rects))
    groups = []
    right = None
    for word, rect in sorted(zip(words, rects), key=lambda pair: pair[1]["x"]):
        if right is None or rect["x"] - right > gap:
            groups.append([])
            right = None
        groups[-1].append((word["text"], rect))
        edge = rect["x"] + rect["width"]
        right = edge if right is None else max(right, edge)
    if len(groups) == 1:
        return [whole_line]
    return [line_from_words(" ".join(word for word, _ in group), [rect for _, rect in group], scale)
            for group in groups]


MAX_DIMENSION = 10000  # Windows.Media.Ocr.OcrEngine.MaxImageDimension
# "Độ nhận diện chữ": Windows OCR has no sensitivity / confidence setting of its own; what helps small text is
# enlarging the image first. The measured adaptive setting retries only small detected lines.
OCR_SCALES = [(0.0, "Tự động (Windows OCR)"), (1.0, "Thường (×1)"),
              (1.5, "Chữ nhỏ (×1,5)"), (2.0, "Chữ rất nhỏ (×2)")]
AUTO_SMALL_LINE_PX = 16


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
        return self._recognize(img, desktop=False)

    def recognize_screen(self, img: Image.Image) -> list[Line]:
        return self._recognize(img, desktop=True)

    def _recognize(self, img: Image.Image, desktop: bool) -> list[Line]:
        img = _to_rgb(img)
        upscale = self.upscale
        scale = ocr_scale(*img.size, upscale, self.min_height)
        if desktop:
            scale = min(scale, MAX_DIMENSION / max(img.size))
        lines = self._read(img, desktop, scale)
        if upscale == 0 and lines and median(line.height for line in lines) < AUTO_SMALL_LINE_PX:
            retry_scale = ocr_scale(*img.size, 2, self.min_height)
            if retry_scale > scale:
                try:
                    return self._read(img, desktop, retry_scale, Image.Resampling.BICUBIC) or lines
                except (OSError, RuntimeError, OcrUnavailable):
                    return lines
        return lines

    def _read(self, img, desktop, scale, resample=Image.Resampling.LANCZOS) -> list[Line]:
        import winocr

        if scale != 1.0:
            img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), resample)
        try:
            result = winocr.recognize_pil_sync(img, self.lang)
        except Exception as e:
            if not language_available(self.lang):
                raise OcrUnavailable(INSTALL_HINT) from e
            raise
        lines = []
        for line in result.get("lines") or []:
            words = line.get("words") or []
            if not words:
                continue
            if desktop:
                lines.extend(screen_lines_from_words(line["text"], words, scale))
            else:
                lines.append(line_from_words(line["text"], [word["bounding_rect"] for word in words], scale))
        return lines
