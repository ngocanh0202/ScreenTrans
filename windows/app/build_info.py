"""Commit and release version stamped into packaged builds.

CI writes app/_build.py (gitignored) before packaging; local/dev builds fall back to "dev",
which disables the update check. The static `from app import _build` below is required:
it is what makes PyInstaller bundle the stamp, and it avoids run_path on a frozen path
(which raises ImportError inside the bundle, not OSError).
"""
import runpy
from pathlib import Path


def read_stamp(path: Path) -> str:
    """BUILD_SHA from a CI _build.py; "dev" when missing or unreadable."""
    try:
        return str(runpy.run_path(str(path))["BUILD_SHA"])
    except (OSError, KeyError, SyntaxError, ImportError):
        return "dev"


try:
    from app import _build

    BUILD_SHA = str(getattr(_build, "BUILD_SHA", "dev"))
    BUILD_VERSION = str(getattr(_build, "BUILD_VERSION", "dev"))
except ImportError:
    BUILD_SHA = read_stamp(Path(__file__).with_name("_build.py"))
    BUILD_VERSION = "dev"
