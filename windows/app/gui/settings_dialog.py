"""What the settings page (settings_page.py) shows, the choices it offers, and data_dir/settings.json, which holds the
app-wide ones and overrides windows/config.yaml."""
import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.profiles import set_aside

FILE = "settings.json"
SCALES = [(0.8, "80%"), (1.0, "100%"), (1.25, "125%"), (1.5, "150%")]
# background darkness ("Dễ đọc" style); Android has the same steps (core Layout.DIMS)
OPACITIES = [(0.5, "50%"), (0.65, "65%"), (0.8, "80%"), (0.88, "88%"), (0.94, "94%"), (1.0, "100% (đen đặc)")]
LONG_TEXT_MODES = [("grow", "Luôn trong màn hình"), ("shrink", "Thu nhỏ để vừa")]
KEY_PROVIDERS = ("gemini", "openai", "claude", "kaggle", "google")
DAILY_LIMIT = 50000


OVERLAY_STYLES = [("classic", "Dễ đọc"), ("match", "Giống game")]


@dataclass
class SettingsValues:
    text_scale: float
    hotkeys: dict[str, str] = field(default_factory=dict)  # shown only
    opacity: float = 0.94  # background darkness behind translations
    long_text_mode: str = "grow"
    ocr_scale: float = 1.0  # enlarge before Windows OCR ("Độ nhận diện chữ")
    floating_button: bool = True  # show a small floating button when the window is hidden
    save_history: bool = True
    save_pairs: bool = True  # translations.jsonl
    off_until_restart: tuple[str, ...] = ()  # those of the two that are off, which could not be saved
    # ---- of the current game
    game_read: bool = True  # False: its settings could not be read, these are only defaults
    style: str | None = None
    ocr: str = "windows"  # OCR engine for one-shot translations
    live_ocr: str = "windows"
    llm_notes: str = ""   # about the game / characters
    # ---- online translators
    key_provider: str = "gemini"  # the one whose key and model the page shows first
    llm_models: dict[str, str] = field(default_factory=dict)  # engine -> model name (empty: the default)
    kaggle_url: str = ""
    daily_limit: int = DAILY_LIMIT  # characters sent to remote engines per day
    used_today: int = 0
    saved_keys: tuple[str, ...] = ()  # engines with a saved key (shown as such, never displayed)
    keys: dict[str, str] = field(default_factory=dict)  # keys the user typed now (never the saved ones)
    delete_keys: tuple[str, ...] = ()  # saved keys the user chose to delete


def nearest(options: list[tuple[float, str]], value: float) -> int:
    """Index of the option closest to `value` (a hand-edited config may hold any number)."""
    return min(range(len(options)), key=lambda i: abs(options[i][0] - value))


def load_settings(data_dir: Path) -> dict:
    try:
        data = json.loads((Path(data_dir) / FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(data_dir: Path, values: dict) -> None:
    path = Path(data_dir) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(values, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def update_settings(data_dir: Path, change: Callable[[dict], None]) -> None:
    """Change some of the saved values; every other one stays. OSError: nothing was changed. A broken file is kept
    under another name."""
    path = Path(data_dir) / FILE
    try:
        values = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        values = {}
    except ValueError:
        values = None
    if not isinstance(values, dict):
        set_aside(path)
        values = {}
    change(values)
    save_settings(data_dir, values)
