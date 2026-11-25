"""BUILD_SHA: the CI stamp (nightly update checks); unstamped local builds are "dev"."""
import importlib
import sys
import types
from pathlib import Path

import app.build_info as build_info
from app.build_info import BUILD_SHA, read_stamp


def test_build_info_falls_back_to_dev_when_unstamped():
    assert BUILD_SHA == "dev"  # _build.py is CI-generated and gitignored: never present in tests


def test_read_stamp_parses_the_ci_file(tmp_path):
    stamp = tmp_path / "_build.py"
    stamp.write_text('BUILD_SHA = "abc1234"\n', encoding="utf-8")
    assert read_stamp(stamp) == "abc1234"


def test_read_stamp_missing_or_broken_is_dev(tmp_path):
    assert read_stamp(tmp_path / "nope.py") == "dev"
    bad = tmp_path / "bad.py"
    bad.write_text("not python at all {", encoding="utf-8")
    assert read_stamp(bad) == "dev"


def test_read_stamp_survives_the_frozen_importer_error(monkeypatch, tmp_path):
    """Frozen (PyInstaller): run_path on a non-file raises ImportError, not OSError."""
    def boom(path):
        raise ImportError(f"can't find '__main__' module in '{path}'")
    monkeypatch.setattr("app.build_info.runpy.run_path", boom)
    assert read_stamp(tmp_path / "_build.py") == "dev"


def test_build_sha_prefers_the_bundled_module(monkeypatch):
    """PyInstaller bundles app._build only when it is statically imported; that stamp must win."""
    module = types.ModuleType("app._build")
    module.BUILD_SHA = "cafe123"
    monkeypatch.setitem(sys.modules, "app._build", module)
    try:
        importlib.reload(build_info)
        assert build_info.BUILD_SHA == "cafe123"
    finally:
        monkeypatch.undo()
        importlib.reload(build_info)  # back to the unstamped dev state for other tests
    assert build_info.BUILD_SHA == "dev"
