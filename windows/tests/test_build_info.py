"""BUILD_SHA: the CI stamp (nightly update checks); unstamped local builds are "dev"."""
from pathlib import Path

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
