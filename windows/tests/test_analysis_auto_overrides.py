"""Context translations the user approved (analyser): their own file, below the user's overrides."""
import json

from app.analysis.auto_overrides import AutoOverrides
from app.analysis.files import game_file


def test_put_save_load_and_file_format(tmp_path):
    a = AutoOverrides.load(tmp_path, "g.exe")
    a.put("Is it  because?", "Có phải vì?", ["Arcanist"])
    a.save()
    data = json.loads(game_file(tmp_path, "g.exe", ".overrides.json").read_text(encoding="utf-8"))
    assert data["game"] == "g.exe" and data["items"]["Is it because?"]["vi"] == "Có phải vì?"
    assert data["items"]["Is it because?"]["terms"] == ["Arcanist"]
    assert AutoOverrides.load(tmp_path, "g.exe").as_dict() == {"Is it because?": "Có phải vì?"}


def test_remove_with_terms_and_clear(tmp_path):
    a = AutoOverrides.load(tmp_path, "g.exe")
    a.put("The Arcanist came.", "Thuật sĩ đến.", ["Arcanist"])
    a.put("Hello.", "Chào.", [])
    assert a.remove_with_terms({"Arcanist"}) == 1
    assert a.as_dict() == {"Hello.": "Chào."}
    a.clear()
    assert a.as_dict() == {} and len(a) == 0


def test_broken_file_starts_empty(tmp_path):
    p = game_file(tmp_path, "g.exe", ".overrides.json")
    p.parent.mkdir(parents=True)
    p.write_text("{broken", encoding="utf-8")
    assert AutoOverrides.load(tmp_path, "g.exe").as_dict() == {}
