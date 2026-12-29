import ast
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QPushButton

from app.gui import icons
from app.gui.icons import outline_icon, tinted_icon
from app.gui.main_window import MainWindow, MainWindowState
from app.gui.settings_dialog import SettingsValues
from app.gui.settings_page import SettingsPage
from app.gui.theme import COLORS


EXPECTED_SHAPES = {
    # SHA-256 of visible SVG shapes in Google's Material Icons Outlined 24px assets.
    "add": "2e2b2cd80f3746142e599828e3bde3095a4ecdc5e1b883fd131350f88c1f2cb1",
    "analytics": "1e227f9e60ea1b0c2b68616a256234a41fbc8b318d6e46162c1274e07425aaf1",
    "arrow_back": "c584f2ccdafc6f8c9d3b5f2ba0881575c38eea604f0bcb16f53ecb5988521eee",
    "backup": "61079d499c7285542c6ce8e141e9000acadf97ad2eb423e5f17aa6301957225a",
    "block": "3242427a9246c5be5987a7f1ab97ed82965c0f486647db2a1976a71ae58abca3",
    "camera": "1c1a6f8f699342889174935009463ce9c85ffe36c26b299f235f27f81a74e2c3",
    "capture": "0e7087397589e1a4b52028e02c33febf8eb7f55bec671c843ca91f032db086b6",
    "check": "72e6ac810d7cd1e4609662e091a9e91021ddb21ca474029b43d9458646c896a7",
    "close": "40dec79f9698d45d4225e599d70a96b6e0f1abc7dece70d8763c5abcc5d1d982",
    "copy": "187d780c60bc851e830b52d1ad7663ca92d35756ab86bdbffa83ce6399176133",
    "data": "533383c1847c57b029fd348348e1094c136325ed13b4c5b212dd830f39f77006",
    "delete": "ec00a25ebbc4dc6272231c80889cadad3dd0ec6f25db4cc29cbd14ee83746736",
    "download": "8e4777ee66ad8b54def0085c086769bab40e75bc750db8e4f11bade37edae4fc",
    "edit": "8398ea21561735391e17c9933ca82b1982fa8c1a8708068b59d41cee283f69e0",
    "edit_note": "f2848d9d2f37e16425df478d320e98b4dc1e0362b71dfea0d65bb6383ec69bf9",
    "expand_more": "e3b03709619a994212faa7dda15f9c5bbf1662076df9fb1a7742b338fbe2f532",
    "folder": "b4e72e477ab36c8e257c865277b1045ce8845a2458809cabcc64b6e04a8c5659",
    "game": "c21b0662f621d916f30ff0ae57f3e50329fee71c783c4002fbebf02009935802",
    "history": "32b9c9af9be1ecd0b87a437584b8be4cd3997037e6e16151cf74c87fb0980507",
    "home": "93428134424173ce9007e2080b54891c71f69ea8535d4cb4468e8f1588bb945f",
    "key": "2e5590df889def5499abc30965441d92031df36663c3aed2e6126bbe9cac0731",
    "live": "2a00e32a6a37c860685cfe55773d4082628df69f0a814db8f2a0a8852174769d",
    "lock": "dfc7227bcc8625fa5ce38d5fd40cc7b54d49d926e10d5255c8e0384ccb7ad6fc",
    "model": "a10e7308ec19acce5cc4b67b9aeb37fa587ac63e9b0bd55049cf99a94e7f22eb",
    "notes": "1e5ef18f4bed8581788640ce87f847119caf49522514ac2f8ffd5520ec409b68",
    "ocr": "ca4738c226552b6e933ff5e700351008ee6ec7f73773a8f729c1bc86fbaf8c4b",
    "play": "d8993d4c32fb8bf59fd309e8b805521614f2eb51b7a2f55c12016eb28b4d37ca",
    "power": "9883b67eb7274b60bbe2a0ce70ea5703585088890faa4dc3e0d20666bf57a6fa",
    "refresh": "77e6f808e28841bcd3672826f82bcc514f50a4790ccc2ab65c62c1641263e97b",
    "region": "7e281db35b7091fb700900c2764d661f153e06071e4bebed8fd70e25f5677478",
    "remove": "c97f09bba25b270f550f83a29968ccb4b9a26e4b72f262031782de50da6f8dc5",
    "restore": "b57597d1abe28dbbd90702026d8369a28bd247b0a310555c15ddbc0b2938fc3f",
    "save": "4bb26225d3c932477908acc99d7a003d96f4fc780a8ab23c856ab573df955288",
    "screen": "717b5db96aa2e3a996f759a54a90c64e5f792212dc74fc58aba2475dc090c5e3",
    "settings": "a1fcd497958ec3ddc71913fc2252a110fcd2b7380611fb5bca4f8b9486d7ebe2",
    "share": "6b9a571e941a60fb3c14f0967b666a726754c4f8545e49c5200042c55fce1214",
    "speed": "aea8af8cc638d60dc4a2cd6a273ab81b9be7942a5eefcc7f237dde12b044f1a9",
    "stop": "a185cf52fb3d6abbaf230a198e98029e15c65f54294f89ca4be1ded44f85198b",
    "terms": "93dc18f30c9d12b3b4873c666bad1e619630135e1ea6504ded980cc2f30dc851",
    "tools": "2c590c2d62c4a9e51dacd0867dbbfa5c6b2196e962e79c84c2ebcf2766e81a64",
    "translate": "9684b9f7f86e45ed604962ff3c34107b898165ddee1d3ee874485498b53a6904",
    "update": "0b62228c95a2170bf646e817bdfe8fd313699133a021f0c06ecee5e092975301",
    "upload": "002874c6e43c56912d16abd441c31cae6a8193677705cfa014c06dc4a4fc33a7",
}
SHAPE_TAGS = {"path", "rect", "polygon", "circle", "ellipse", "line", "polyline"}
ROOT = Path(__file__).resolve().parents[2]
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]")
STATE = MainWindowState(
    status="Sẵn sàng", source_state="live",
    live_running=True, live_scope="region", text_scale=1.0,
    region_hotkey="Ctrl+Alt+T", fullscreen_hotkey="Ctrl+Alt+F", live_hotkey="Ctrl+Alt+L",
)
OCR_OPTIONS = [("windows", "Windows OCR", True)]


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


def _image(icon: QIcon):
    return icon.pixmap(24, 24).toImage()


def test_svg_assets_match_material_outlined_sources():
    for name, expected in EXPECTED_SHAPES.items():
        asset = icons.ASSETS / f"{name}.svg"
        assert asset.is_file(), asset
        root = ET.parse(asset).getroot()
        assert root.attrib["width"] == root.attrib["height"] == "24"
        assert root.attrib["viewBox"] == "0 0 24 24"
        assert shape_digest(asset) == expected, f"{name} is not the approved Material Outlined asset"


def test_validate_icons_renders_every_asset(qapp):
    assert icons.validate_icons() == len(EXPECTED_SHAPES)


def test_validate_icons_rejects_a_missing_asset(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(icons, "ASSETS", tmp_path)
    with pytest.raises(RuntimeError, match=r"add\.svg"):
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
    assert icons.validate_icons() == len(names)


def test_self_test_validates_and_reports_icons(qapp, monkeypatch, capsys):
    from app.main import main
    from app.ocr import windows_ocr

    monkeypatch.setattr(windows_ocr, "language_available", lambda lang: True)
    assert main(["--self-test"]) == 0
    assert f"icons: {len(EXPECTED_SHAPES)}" in capsys.readouterr().out


def test_main_window_buttons_all_have_icons(qtbot):
    window = MainWindow(QIcon(), OCR_OPTIONS)
    qtbot.addWidget(window)
    window.render(STATE)
    home = window.home
    for button in (home.start_button, home.refresh_button, home.empty.button, home.translate_button, home.live_button,
                   home.retry_button, home.source_button, home.preview.region_button, home.scale_stepper.up,
                   home.scale_stepper.down, *window.nav.buttons.values()):
        assert not button.icon().isNull(), button.text()


def test_live_button_switches_between_play_and_stop(qtbot):
    window = MainWindow(QIcon(), OCR_OPTIONS)
    qtbot.addWidget(window)
    window.render(STATE)
    assert _image(window.home.live_button.icon()) == _image(
        tinted_icon("stop", COLORS["success_text"], COLORS["success_text"]))  # as green as its label
    window.render(MainWindowState(**{**STATE.__dict__, "live_running": False}))
    assert _image(window.home.live_button.icon()) == _image(outline_icon("live"))


def test_button_labels_have_no_emoji_or_glyph_icons(qtbot):
    window = MainWindow(QIcon(), OCR_OPTIONS)
    qtbot.addWidget(window)
    window.render(STATE)
    page = SettingsPage(SettingsValues(1.0, key_provider="google"), "")
    qtbot.addWidget(page)
    for widget in (window, page):
        for button in widget.findChildren(QPushButton):
            assert not EMOJI.search(button.text()), f"emoji in button text: {button.text()!r}"


def _dominant_opaque_colour(image):
    counts = {}
    for y in range(image.height()):
        for x in range(image.width()):
            colour = image.pixelColor(x, y)
            if colour.alpha() > 200:
                counts[colour.name()] = counts.get(colour.name(), 0) + 1
    return max(counts, key=counts.get) if counts else None


def _dark_pixels(widget) -> int:
    image = widget.grab().toImage()
    return sum(1 for y in range(image.height()) for x in range(image.width())
               if image.pixelColor(x, y).name() == "#121212")


def test_primary_action_buttons_use_a_dark_icon(qtbot):
    """The accent fill is bright: a light icon would wash out, so it matches the dark label."""
    window = MainWindow(QIcon(), OCR_OPTIONS)
    qtbot.addWidget(window)
    window.render(STATE)
    for button in (window.home.empty.button, window.home.translate_button):
        assert _dominant_opaque_colour(_image(button.icon())) == "#121212", button.text()
    page = SettingsPage(SettingsValues(1.0), "")
    qtbot.addWidget(page)
    save = next(b for b in page.findChildren(QPushButton) if b.property("role") == "primary")
    assert _dominant_opaque_colour(_image(save.icon())) == "#121212"


@pytest.mark.parametrize("primary", [False, True])
def test_the_icon_of_a_disabled_button_is_as_dim_as_its_text(qapp, primary):
    icon = outline_icon("delete", on_primary=primary)
    for state in (QIcon.State.Off, QIcon.State.On):
        dim = icon.pixmap(16, 16, QIcon.Mode.Disabled, state).toImage()
        assert _dominant_opaque_colour(dim) == COLORS["text_secondary"].lower()
    assert _dominant_opaque_colour(icon.pixmap(16, 16).toImage()) != COLORS["text_secondary"].lower()


def test_menu_icons_follow_the_selection(qtbot):
    window = MainWindow(QIcon(), OCR_OPTIONS)
    qtbot.addWidget(window)
    for name, button in window.nav.buttons.items():
        expected = COLORS["primary"] if name == "home" else COLORS["text_secondary"]
        size = button.iconSize().width()
        state = QIcon.State.On if button.isChecked() else QIcon.State.Off
        shown = button.icon().pixmap(size, size, QIcon.Mode.Normal, state).toImage()
        assert _dominant_opaque_colour(shown) == expected.lower(), name


def test_qt_renders_the_on_state_icon_of_a_checked_button(qtbot):
    """The mechanism the dark glyphs rely on: checked -> QIcon.On (stylesheet fill included)."""
    button = QPushButton("Vùng")
    qtbot.addWidget(button)
    button.setCheckable(True)
    button.setIconSize(QSize(24, 24))
    light, dark = QPixmap(24, 24), QPixmap(24, 24)
    light.fill(QColor("#E0E0E0"))
    dark.fill(QColor("#121212"))
    icon = QIcon(light)
    icon.addPixmap(dark, QIcon.Mode.Normal, QIcon.State.On)
    button.setIcon(icon)
    button.setStyleSheet("QPushButton{background:#2C2C2C;} QPushButton:checked{background:#FF9800;}")
    button.setChecked(True)
    button.show()
    qtbot.waitUntil(button.isVisible)
    assert _dark_pixels(button) == 24 * 24


def test_android_drawables_referenced_from_kotlin_exist():
    kotlin = ROOT / "android" / "app" / "src" / "main" / "kotlin"
    drawables = ROOT / "android" / "app" / "src" / "main" / "res" / "drawable"
    used = set()
    for source in kotlin.rglob("*.kt"):
        used.update(re.findall(r"R\.drawable\.(ic_outline_[a-z0-9_]+)", source.read_text(encoding="utf-8")))
    missing = sorted(name for name in used if not (drawables / f"{name}.xml").is_file())
    assert not missing, f"missing Android drawables: {missing}"


def test_pyinstaller_spec_packages_the_gui_assets():
    spec = (ROOT / "windows" / "screentrans.spec").read_text(encoding="utf-8")
    assert '"gui" / "assets"' in spec and '"app/gui/assets"' in spec


def test_the_app_icon_is_the_designed_svg_at_every_size(qtbot):
    from app.main import app_icon

    icon = app_icon()
    for size in (16, 32, 256):
        image = icon.pixmap(size, size).toImage()
        assert (image.width(), image.height()) == (size, size)
        bar = image.pixelColor(size // 2, int(size * 0.36))  # the T's bar: light on the dark tile
        assert min(bar.red(), bar.green(), bar.blue()) > 200, (size, bar.name())
    corner = icon.pixmap(256, 256).toImage().pixelColor(52, 76)  # the capture corner: orange
    assert corner.name() == "#ff9800"


def test_the_exe_uses_the_app_icon_with_all_windows_sizes():
    from pathlib import Path

    from PIL import Image

    root = Path(__file__).resolve().parents[1]
    ico = root / "app" / "gui" / "assets" / "brand" / "app.ico"
    assert {16, 24, 32, 48, 256} <= {w for w, h in Image.open(ico).info["sizes"]}
    assert 'icon=str(ROOT / "windows" / "app" / "gui" / "assets" / "brand" / "app.ico")' in (root / "screentrans.spec").read_text()
