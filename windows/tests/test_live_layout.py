"""Live translation box layout: rules and cases in shared/fixtures/live_layout (the Kotlin Layout.kt passes them too)."""
import json
from pathlib import Path

import pytest

from app.live.layout import fit_lines, separate, source_rows, widen

FIX = Path(__file__).resolve().parents[2] / "shared" / "fixtures" / "live_layout"


def greedy_lines(words, space):
    def lines(width):
        n, cur = 0, None
        for w in words:
            if cur is not None and cur + space + w <= width:
                cur += space + w
            else:
                n, cur = n + 1, w
        return n
    return lines


@pytest.mark.parametrize("case", json.loads((FIX / "widen.json").read_text(encoding="utf-8")), ids=lambda c: c["name"])
def test_widen(case):
    lines = greedy_lines(case["words"], case["space"])
    assert widen(case["width"], lines, case["room"], case["px"]) == case["expected"]


@pytest.mark.parametrize("case", json.loads((FIX / "separate.json").read_text(encoding="utf-8")), ids=lambda c: c["name"])
def test_separate(case):
    got = separate([tuple(r) for r in case["rects"]], case["gap"])
    assert [list(r) for r in got] == case["expected"]


def em_lines(words, space):
    def lines(width, px):
        return greedy_lines([w * px for w in words], space * px)(width)
    return lines


@pytest.mark.parametrize("case", json.loads((FIX / "lines.json").read_text(encoding="utf-8")), ids=lambda c: c["name"])
def test_fit_lines(case):
    fit = fit_lines(case["width"], case["height"], case["line_height"], case["pitch"], case["px"],
                    em_lines(case["words"], case["space"]), case["room"], case["min_px"])
    expected = case["expected"]
    assert (fit.px, fit.width, fit.lines, fit.rows) == (expected["px"], expected["width"], expected["lines"],
                                                         expected["rows"])
    assert fit.pitch == pytest.approx(expected["pitch"])


def test_source_rows_never_below_one():
    assert source_rows(10, 22, 32) == 1
    assert source_rows(86, 22, 0) == 1
