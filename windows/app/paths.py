"""Where bundled resources live: the repo when run from source, sys._MEIPASS when packaged."""
import os
import sys
from pathlib import Path


def resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[2]


def shared_dir() -> Path:
    return resource_root() / "shared"


def inside(folder: Path, name: str) -> Path:
    """folder / name, where the name comes from a file or a list. OSError when that would not be a file in the folder
    (Windows itself resolves the path: "..", a drive, a device; a colon would be a hidden stream of another file)."""
    root = Path(os.path.abspath(folder))
    if ":" in name or root not in Path(os.path.abspath(root / name)).parents:
        raise OSError("a name that leads out of its folder")
    return Path(folder) / name


def default_config_path() -> Path:
    return resource_root() / "windows" / "config.yaml"
