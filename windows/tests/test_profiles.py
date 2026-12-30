import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.live.mask import ignore_mask
from app.live.thumb import diff, gray_thumb
from app.profiles import Profile, ProfileStore, to_px, to_rel

FIXTURES = sorted((Path(__file__).parents[2] / "shared" / "fixtures" / "profiles").glob("*.json"))


def test_fixture_set_present():
    assert len(FIXTURES) >= 5


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_fixture(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    inp = data["input"]
    p = Profile.parse(inp if isinstance(inp, str) else json.dumps(inp))
    assert (p.to_json() if p else None) == data["expected"]


def test_round_trip():
    p = Profile("a.exe", "A", scope="screen", regions=[(0.1, 0.2, 0.3, 0.4)], overrides={"Hi.": "Chào."})
    assert Profile.parse(json.dumps(p.to_json())).to_json() == p.to_json()


def test_choice_for_one_mode_leaves_the_other():
    p = Profile("a.exe", engine="claude", ocr="rapid").with_choice("live", ocr="windows")  # OCR: still one per mode
    assert (p.ocr_for("live"), p.ocr_for("one_shot"), p.translator()) == ("windows", "rapid", ("claude", ""))
    again = Profile.parse(json.dumps(p.to_json()))
    assert (again.ocr_for("live"), again.ocr_for("one_shot"), again.translator()) == ("windows", "rapid", ("claude", ""))


def test_store_saves_reads_and_quarantines_broken_files(tmp_path):
    store = ProfileStore(tmp_path)
    assert store.get("a.exe") is None
    p = store.get_or_default("a.exe", "Game A")
    assert p.name == "Game A" and store.get("a.exe") is None  # default is not saved by itself
    store.save(p)
    assert store.get("a.exe").to_json() == p.to_json()
    (tmp_path / "b.exe.json").write_text("{broken", encoding="utf-8")
    assert store.get("b.exe") is None and (tmp_path / "b.exe.json.bad").exists()


def test_migrate_phase4a_keeps_the_old_region(tmp_path):
    (tmp_path / "live_regions.json").write_text("[[192, 540, 1536, 270]]", encoding="utf-8")
    (tmp_path / "live_mode.txt").write_text("area", encoding="utf-8")
    store = ProfileStore(tmp_path / "profiles")
    store.migrate_phase4a(tmp_path, screen=(0, 0, 1920, 1080))
    p = store.get("_default")
    assert p.scope == "region" and p.regions == [(0.1, 0.5, 0.8, 0.25)]
    assert not (tmp_path / "live_regions.json").exists()
    store.migrate_phase4a(tmp_path, screen=(0, 0, 1920, 1080))  # nothing left to migrate: no change
    assert store.get("_default") == p


def test_relative_coordinates_follow_the_window():
    window = (100, 50, 1280, 720)
    assert to_px((0.5, 0.5, 0.25, 0.25), window) == (740, 410, 320, 180)
    assert to_rel((740, 410, 320, 180), window) == (0.5, 0.5, 0.25, 0.25)


def test_ignore_mask_hides_part_of_the_region_from_the_diff():
    a = Image.new("RGB", (640, 160), (0, 0, 0))
    b = a.copy()
    b.paste((255, 255, 255), (0, 0, 320, 160))  # left half changes
    ta, tb = gray_thumb(a), gray_thumb(b)
    left = ignore_mask((0, 0, 640, 160), [(0, 0, 320, 160)], ta.shape[1], ta.shape[0])
    assert diff(ta, tb, left) == pytest.approx(0.0)
    right = ignore_mask((0, 0, 640, 160), [(320, 0, 320, 160)], ta.shape[1], ta.shape[0])
    assert diff(ta, tb, right) == ta.size / 2  # every cell of the left half
    everything = ignore_mask((0, 0, 640, 160), [(0, 0, 640, 160)], ta.shape[1], ta.shape[0])
    assert not everything.any() and diff(ta, tb, everything) == 0.0
    assert isinstance(diff(ta, tb), float) and diff(ta, tb) == ta.size / 2
    assert np.array_equal(ignore_mask((0, 0, 640, 160), [], 64, 16), np.ones((16, 64), bool))


def test_m1_a_profile_that_is_not_utf8_is_quarantined_not_a_crash(tmp_path, monkeypatch):
    store = ProfileStore(tmp_path)
    (tmp_path / "a.exe.json").write_bytes(b'{"id": "a.exe", "name": "\xe1\xbb"}\xff')
    assert store.get("a.exe") is None and (tmp_path / "a.exe.json.bad").exists()
    (tmp_path / "b.exe.json").write_text("{broken", encoding="utf-8")
    import os

    def fail(*a, **k):
        raise OSError("locked")

    monkeypatch.setattr(os, "replace", fail)
    assert store.get("b.exe") is None  # cannot even rename it: still no crash


def test_store_lists_every_saved_profile(tmp_path):
    from app.profiles import Profile, ProfileStore

    store = ProfileStore(tmp_path / "profiles")
    store.save(Profile("a.exe", "A"))
    store.save(Profile("b.exe", "B"))
    (tmp_path / "profiles" / "broken.json").write_text("{", encoding="utf-8")
    assert sorted(p.id for p in store.all()) == ["a.exe", "b.exe"]
    assert ProfileStore(tmp_path / "none").all() == []


def _unreadable(monkeypatch, path):
    """Another program holds the file for a moment."""
    real = type(path).read_text

    def read_text(self, *args, **kwargs):
        if self == path:
            raise PermissionError("held")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(type(path), "read_text", read_text)


def test_a_profile_that_could_not_be_read_is_never_saved_over(tmp_path, monkeypatch):
    store = ProfileStore(tmp_path)
    store.save(Profile("a.exe", "A", overrides={"Hello.": "Chào."}))
    path = tmp_path / "a.exe.json"
    before = path.read_bytes()
    with monkeypatch.context() as held:
        _unreadable(held, path)
        assert store.get("a.exe") is None  # reading alone goes on with the defaults
        fallback = store.get_or_default("a.exe", "Game")
        assert fallback.name == "Game" and store.fresh(Profile("a.exe", "Old")).name == "Old"
        with pytest.raises(OSError):
            store.save(store.fresh(Profile("a.exe", "Old")))
    for changed in (fallback, fallback.with_translator("claude"), fallback.with_choice("live", ocr="rapid")):
        with pytest.raises(OSError):  # also when it can be read again by now
            store.save(changed)
    assert path.read_bytes() == before
    store.save(store.get_or_default("a.exe"))
    assert path.read_bytes() == before


def test_a_broken_profile_that_cannot_be_set_aside_is_not_saved_over(tmp_path, monkeypatch):
    path = tmp_path / "a.exe.json"
    path.write_text("{broken", encoding="utf-8")
    store = ProfileStore(tmp_path)
    with monkeypatch.context() as held:
        held.setattr("os.replace", lambda *args: (_ for _ in ()).throw(PermissionError("held")))
        profile = store.get_or_default("a.exe")
    with pytest.raises(OSError):
        store.save(profile)
    assert path.read_text(encoding="utf-8") == "{broken"


def test_every_broken_profile_is_kept(tmp_path):
    store = ProfileStore(tmp_path)
    for text in ("{one", "{two", "{three"):
        (tmp_path / "a.exe.json").write_text(text, encoding="utf-8")
        store.save(store.get_or_default("a.exe"))
    kept = {p.read_text(encoding="utf-8") for p in tmp_path.iterdir() if ".bad" in p.name}
    assert kept == {"{one", "{two", "{three"} and [p.id for p in store.all()] == ["a.exe"]


def test_migration_waits_for_a_profile_that_cannot_be_read(tmp_path, monkeypatch):
    (tmp_path / "live_regions.json").write_text("[[192, 540, 1536, 270]]", encoding="utf-8")
    store = ProfileStore(tmp_path / "profiles")
    store.save(Profile("_default", "Mặc định", overrides={"Hello.": "Chào."}))
    path = tmp_path / "profiles" / "_default.json"
    with monkeypatch.context() as held:
        _unreadable(held, path)
        store.migrate_phase4a(tmp_path, screen=(0, 0, 1920, 1080))
    assert store.get("_default").overrides == {"Hello.": "Chào."} and (tmp_path / "live_regions.json").exists()


def test_a_byte_order_mark_does_not_break_a_profile(tmp_path):
    store = ProfileStore(tmp_path)
    store.save(Profile("a.exe", "Lantern Road"))
    path = tmp_path / "a.exe.json"
    path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")  # as Notepad may save it
    assert store.get("a.exe").name == "Lantern Road" and [p.name for p in store.all()] == ["Lantern Road"]
    assert [p.name for p in tmp_path.iterdir()] == ["a.exe.json"]


def test_a_byte_order_mark_does_not_break_the_settings(tmp_path):
    from app.gui.settings_dialog import load_settings, update_settings

    (tmp_path / "settings.json").write_text('{"text_scale": 1.25}', encoding="utf-8-sig")
    assert load_settings(tmp_path) == {"text_scale": 1.25}
    update_settings(tmp_path, lambda s: s.update(opacity=0.9))
    assert load_settings(tmp_path) == {"text_scale": 1.25, "opacity": 0.9}
