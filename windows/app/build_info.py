"""The commit this build was made from (nightly update checks).

CI writes app/_build.py (gitignored) before packaging; local/dev builds fall back to "dev",
which disables the update check.
"""
import runpy
from pathlib import Path


def read_stamp(path: Path) -> str:
    """BUILD_SHA from a CI _build.py; "dev" when missing or unreadable."""
    try:
        return str(runpy.run_path(str(path))["BUILD_SHA"])
    except (OSError, KeyError, SyntaxError):
        return "dev"


BUILD_SHA = read_stamp(Path(__file__).with_name("_build.py"))
