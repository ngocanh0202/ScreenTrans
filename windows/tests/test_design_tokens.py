import json
from pathlib import Path

import pytest

from app.gui import theme
from app.gui.theme import COLORS

TOKENS = json.loads((Path(__file__).parents[2] / "shared" / "design" / "tokens.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name,key", [("COLORS", "colors"), ("TYPE", "type"), ("SPACE", "space"), ("RADIUS", "radius")])
def test_values_match_shared_file(name, key):
    assert getattr(theme, name) == TOKENS[key]


@pytest.mark.parametrize("name,key", [("NAV", "nav"), ("SETTINGS_GROUPS", "settings_groups")])
def test_windows_entries_match_shared_file(name, key):
    expected = [(item["id"], item["label"]) for item in TOKENS[key] if "windows" in item["platforms"]]
    assert getattr(theme, name) == expected


def luminance(color):
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(first, second):
    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("fg,bg", [("text_primary", "bg_page"), ("text_secondary", "bg_page"),
    ("text_secondary", "bg_surface_elevated"), ("success_text", "bg_page"), ("text_on_primary", "primary")])
def test_text_contrast(fg, bg):
    assert contrast(COLORS[fg], COLORS[bg]) >= 4.5
