"""PP-OCRv6 Small on CPU for one-shot translations."""
import math
from dataclasses import replace
from pathlib import Path

from PIL import Image

from app.ocr.base import Line
from app.ocr.deskew import STRAIGHT_DEG, from_corners
from app.ocr.engines import rapid_details


def lines_from_rapid(result, *, join_rows: bool = True) -> list[Line]:
    """RapidOCR detections [(4 points, text, score)] -> lines: tilted boxes keep their angle (deskewed frame);
    straight fragments on one row are joined left to right."""
    straight: list[tuple[float, float, float, float, str]] = []  # top, bottom, left, right, text
    out: list[Line] = []
    for quad, text, _score in result or []:
        pts = [(float(x), float(y)) for x, y in quad]
        angle = math.degrees(math.atan2(pts[1][1] - pts[0][1], pts[1][0] - pts[0][0]))
        if abs(angle) >= STRAIGHT_DEG:
            out.append(Line(text, *from_corners(pts, angle), angle))
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        if join_rows:
            straight.append((min(ys), max(ys), min(xs), max(xs), text))
        else:
            out.append(Line(text, min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
    rows: list[list[tuple]] = []
    for frag in sorted(straight):
        centre = (frag[0] + frag[1]) / 2
        if rows and rows[-1][0][0] <= centre <= rows[-1][0][1]:
            rows[-1].append(frag)
        else:
            rows.append([frag])
    for row in rows:
        row.sort(key=lambda f: f[2])
        top, bottom = min(f[0] for f in row), max(f[1] for f in row)
        left, right = min(f[2] for f in row), max(f[3] for f in row)
        out.append(Line(" ".join(f[4] for f in row), left, top, right - left, bottom - top))
    return out


class RapidOcr:
    upscale = 1.0
    def __init__(self):
        import rapidocr

        models = Path(rapidocr.__file__).parent / "models"
        self.details = rapid_details()
        model_paths = {
            "Det.model_path": models / self.details.detection,
            "Cls.model_path": models / "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
            "Rec.model_path": models / self.details.recognition,
        }
        for model_path in model_paths.values():
            if not model_path.is_file():
                raise FileNotFoundError(f"Thiếu mô hình OCR {model_path.name}")
        self._engine = rapidocr.RapidOCR(params={
            **{key: str(path) for key, path in model_paths.items()},
            "Det.limit_side_len": 256,
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        })

    def recognize(self, img: Image.Image) -> list[Line]:
        return self._recognize(img, join_rows=True)

    def recognize_screen(self, img: Image.Image) -> list[Line]:
        return self._recognize(img, join_rows=False)

    def _recognize(self, img: Image.Image, *, join_rows: bool) -> list[Line]:
        scale = max(1.0, self.upscale)
        if scale != 1.0:
            img = img.resize((round(img.width * scale), round(img.height * scale)), Image.Resampling.BICUBIC)
        output = self._engine(img.convert("RGB"))
        if output.boxes is None or output.txts is None or output.scores is None:
            return []
        lines = lines_from_rapid(zip(output.boxes, output.txts, output.scores), join_rows=join_rows)
        if scale != 1.0:
            return [replace(line, left=line.left / scale, top=line.top / scale,
                            width=line.width / scale, height=line.height / scale) for line in lines]
        return lines
