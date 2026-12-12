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


REAL_FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "capture_ocr_real"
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
            if group == "window":
                panel = Image.new("RGBA", (width - 30, 92))
                panel.putdata([(28 + x * 38 // width, 42 + (x // 12 + y // 8) % 2 * 12, 63 + y // 4, 195)
                               for y in range(panel.height) for x in range(panel.width)])
                for tiny_size in (9, 12, 15, 19):
                    dialogue = panel.copy()
                    ImageDraw.Draw(dialogue).text((25, 32), text, fill=foreground,
                                                  font=ImageFont.truetype(fonts / font_name, tiny_size),
                                                  stroke_width=1, stroke_fill=(18, 20, 27, 255))
                    scene = image.copy()
                    scene.paste(dialogue, (15, height // 2 - 46), dialogue)
                    yield f"dialogue_{tiny_size}", index, text, scene
            canvas = canvas.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
            image.paste(canvas, (15 if group == "region" else width // 6, height // 2 - canvas.height // 2), canvas)
            yield group, index, text, image
    for index, label in enumerate(sorted(REAL_FIXTURES.glob("*.txt")), 1):
        files = [p for p in label.parent.glob(label.stem + ".*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
        if len(files) == 1:
            with Image.open(files[0]) as source:
                yield "real", index, " ".join(label.read_text(encoding="utf-8").split()), source.convert("RGB")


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
            "p50_ms": statistics.median(durations), "p95_ms": statistics.quantiles(durations, n=20, method="inclusive")[-1] if len(durations) > 1 else durations[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("windows", "v4", "v6"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--small-line", type=float, help="retry at 2× when the median detected line is shorter")
    parser.add_argument("--export-fixtures", type=Path, help="write the synthetic PNG and transcription pairs")
    args = parser.parse_args()
    if args.export_fixtures:
        args.export_fixtures.mkdir(parents=True, exist_ok=True)
        for group, index, expected, image in samples():
            if group == "real":
                continue
            stem = args.export_fixtures / f"{group}_{index:02d}"
            image.save(stem.with_suffix(".png"))
            stem.with_suffix(".txt").write_text(expected + "\n", encoding="utf-8")

    start = perf_counter()
    recognize, identity = recognizer(args.engine)
    loaded = (perf_counter() - start) * 1000
    recognize(next(samples())[-1])  # exclude one warm-up image from timings
    rows = []
    for group, index, expected, image in samples():
        start = perf_counter()
        lines = recognize(image)
        if args.small_line and lines and statistics.median(line.height for line in lines) < args.small_line:
            lines = recognize(image.resize((image.width * 2, image.height * 2), Image.Resampling.BICUBIC))
        ms = (perf_counter() - start) * 1000
        actual = " ".join(line.text.strip() for line in lines)
        rows.append(dict(group=group, index=index, size=image.size, expected=expected, actual=actual,
                         errors=distance(expected, actual), ms=ms))
    result = dict(engine=identity, cpu=os.environ.get("PROCESSOR_IDENTIFIER") or platform.processor(),
                  system=platform.platform(), load_ms=loaded, small_line=args.small_line, overall=summary(rows),
                  groups={g: summary([row for row in rows if row["group"] == g])
                          for g in dict.fromkeys(row["group"] for row in rows)}, rows=rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(identity, result["overall"])


if __name__ == "__main__":
    main()
