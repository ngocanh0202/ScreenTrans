import ast
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from app.gui import icons


EXPECTED_SHAPES = {
    # SHA-256 of visible SVG shapes in Google's Material Icons Outlined 24px assets.
    "power": "9883b67eb7274b60bbe2a0ce70ea5703585088890faa4dc3e0d20666bf57a6fa",
    "tools": "2c590c2d62c4a9e51dacd0867dbbfa5c6b2196e962e79c84c2ebcf2766e81a64",
    "key": "2e5590df889def5499abc30965441d92031df36663c3aed2e6126bbe9cac0731",
    "data": "533383c1847c57b029fd348348e1094c136325ed13b4c5b212dd830f39f77006",
    "model": "a10e7308ec19acce5cc4b67b9aeb37fa587ac63e9b0bd55049cf99a94e7f22eb",
    "terms": "93dc18f30c9d12b3b4873c666bad1e619630135e1ea6504ded980cc2f30dc851",
    "screen": "717b5db96aa2e3a996f759a54a90c64e5f792212dc74fc58aba2475dc090c5e3",
    "analysis": "e1efaf9a7f3dd9be26812854814b9fe0cf5f3f4eda40dec04cf7021b487b2026",
    "region": "7e281db35b7091fb700900c2764d661f153e06071e4bebed8fd70e25f5677478",
    "edit": "8398ea21561735391e17c9933ca82b1982fa8c1a8708068b59d41cee283f69e0",
    "ocr": "ca4738c226552b6e933ff5e700351008ee6ec7f73773a8f729c1bc86fbaf8c4b",
    "settings": "a1fcd497958ec3ddc71913fc2252a110fcd2b7380611fb5bca4f8b9486d7ebe2",
    "translate": "9684b9f7f86e45ed604962ff3c34107b898165ddee1d3ee874485498b53a6904",
    "capture": "0e7087397589e1a4b52028e02c33febf8eb7f55bec671c843ca91f032db086b6",
    "live": "2a00e32a6a37c860685cfe55773d4082628df69f0a814db8f2a0a8852174769d",
}
SHAPE_TAGS = {"path", "rect", "polygon", "circle", "ellipse", "line", "polyline"}


def shape_digest(path):
    root = ET.parse(path).getroot()
    shapes = []
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag not in SHAPE_TAGS or element.attrib.get("fill") == "none":
            continue
        attrs = sorted((key, value) for key, value in element.attrib.items() if key not in {"fill", "stroke"})
        shapes.append([tag, attrs])
    payload = json.dumps(shapes, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def test_svg_assets_match_material_outlined_sources():
    for name, expected in EXPECTED_SHAPES.items():
        asset = icons.ASSETS / f"{name}.svg"
        assert asset.is_file(), asset
        root = ET.parse(asset).getroot()
        assert root.attrib["width"] == root.attrib["height"] == "24"
        assert root.attrib["viewBox"] == "0 0 24 24"
        assert shape_digest(asset) == expected, f"{name} is not the approved Material Outlined asset"


def test_validate_icons_renders_every_asset(qapp):
    assert icons.validate_icons() == len(EXPECTED_SHAPES) == 15


def test_validate_icons_rejects_a_missing_asset(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(icons, "ASSETS", tmp_path)
    with pytest.raises(RuntimeError, match=r"power\.svg"):
        icons.validate_icons()


@pytest.mark.parametrize("source", [
    '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"/>',
    '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
    '<rect width="24" height="24" fill="#000000" fill-opacity="0"/></svg>',
    '<svg',
], ids=["empty", "transparent", "malformed"])
def test_validate_icons_rejects_an_invisible_or_broken_asset(qapp, tmp_path, monkeypatch, source):
    (tmp_path / "power.svg").write_text(source, encoding="utf-8")
    monkeypatch.setattr(icons, "ASSETS", tmp_path)
    monkeypatch.setattr(icons, "ICON_NAMES", ("power",))
    with pytest.raises(RuntimeError, match=r"power\.svg"):
        icons.validate_icons()


def test_every_literal_icon_reference_is_registered_and_every_asset_is_covered(qapp):
    references = set()
    for source in Path(icons.__file__).resolve().parent.rglob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            function = node.func
            if (isinstance(function, ast.Name) and function.id == "outline_icon"
                    or isinstance(function, ast.Attribute) and function.attr == "outline_icon"):
                if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    references.add(node.args[0].value)

    names = icons.ICON_NAMES
    assert len(names) == len(set(names)), "ICON_NAMES contains duplicates"
    assert set(names) == set(EXPECTED_SHAPES)
    assert set(names) == {path.stem for path in icons.ASSETS.glob("*.svg")}
    assert references <= set(names), f"Unregistered icon references: {sorted(references - set(names))}"
    assert icons.validate_icons() == len(names) == 15


def test_self_test_validates_and_reports_icons(qapp, monkeypatch, capsys):
    from app.main import main
    from app.ocr import windows_ocr

    monkeypatch.setattr(windows_ocr, "language_available", lambda lang: True)
    assert main(["--self-test"]) == 0
    assert "icons: 15" in capsys.readouterr().out
