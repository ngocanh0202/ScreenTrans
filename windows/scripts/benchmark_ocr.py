"""Compare Windows OCR, PP-OCRv4 and PP-OCRv6 on deterministic Windows-sized frames."""

import argparse
import json
import os
import platform
import statistics
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageDraw, ImageFont


MANIFEST = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "capture_ocr" / "manifest.json"


def samples():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    fonts = Path(os.environ["WINDIR"]) / "Fonts"
    for group, (width, height) in manifest["groups"].items():
        for index, (text, (font_name, size, angle)) in enumerate(zip(manifest["lines"], manifest["styles"]), 1):
            image = Image.new("RGB", (width, height), (32, 40, 53))
            draw = ImageDraw.Draw(image)
            if group != "region":
                draw.rounded_rectangle((width // 8, height // 8, width * 7 // 8, height * 7 // 8),
                                       radius=12, fill=(28, 33, 45), outline=(100, 110, 125), width=2)
                draw.rectangle((width // 8, height // 8, width * 7 // 8, height // 8 + 18), fill=(60, 72, 91))
            canvas = Image.new("RGBA", (width - 30, 92), (0, 0, 0, 0))
            foreground = (178, 190, 205, 255) if index % 4 == 0 else (240, 243, 251, 255)
            ImageDraw.Draw(canvas).text((25, 32), text, fill=foreground, font=ImageFont.truetype(fonts / font_name, size))
            canvas = canvas.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
            image.paste(canvas, (15 if group == "region" else width // 6, height // 2 - canvas.height // 2), canvas)
            yield group, index, text, image


def recognizer(engine):
    if engine == "windows":
        from app.ocr.windows_ocr import WindowsOcr

        return WindowsOcr().recognize, f"Windows {platform.version()} / winocr {version('winocr')}"
    if engine == "v6":
        from app.ocr.rapid import RapidOcr

        ocr = RapidOcr()
        return ocr.recognize, ocr.details.label
    from rapidocr_onnxruntime import RapidOCR
    from app.ocr.rapid import lines_from_rapid

    ocr = RapidOCR(det_limit_side_len=256, intra_op_num_threads=2, inter_op_num_threads=1)
    return lambda image: lines_from_rapid(ocr(image.convert("RGB"))[0]), f"RapidOCR {version('rapidocr-onnxruntime')} / PP-OCRv4"


def distance(a, b):
    row = list(range(len(b) + 1))
    for index, first in enumerate(a, 1):
        next_row = [index]
        for column, second in enumerate(b, 1):
            next_row.append(min(next_row[-1] + 1, row[column] + 1, row[column - 1] + (first != second)))
        row = next_row
    return row[-1]


def summary(rows):
    durations = sorted(row["ms"] for row in rows)
    return {"images": len(rows), "cer": sum(row["errors"] for row in rows) / sum(len(row["expected"]) for row in rows),
            "p50_ms": statistics.median(durations), "p95_ms": statistics.quantiles(durations, n=20, method="inclusive")[-1]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("windows", "v4", "v6"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    start = perf_counter()
    recognize, identity = recognizer(args.engine)
    loaded = (perf_counter() - start) * 1000
    recognize(next(samples())[-1])  # exclude one warm-up image from timings
    rows = []
    for group, index, expected, image in samples():
        start = perf_counter()
        lines = recognize(image)
        ms = (perf_counter() - start) * 1000
        actual = " ".join(line.text.strip() for line in lines)
        rows.append(dict(group=group, index=index, size=image.size, expected=expected, actual=actual,
                         errors=distance(expected, actual), ms=ms))
    result = dict(engine=identity, cpu=os.environ.get("PROCESSOR_IDENTIFIER") or platform.processor(),
                  system=platform.platform(), load_ms=loaded, overall=summary(rows),
                  groups={g: summary([row for row in rows if row["group"] == g])
                          for g in dict.fromkeys(row["group"] for row in rows)}, rows=rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(identity, result["overall"])


if __name__ == "__main__":
    main()
