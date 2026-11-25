"""Game-context analyser core (docs/superpowers/specs/2026-11-25-game-context-analyser-design.md)."""
import json

from app.analysis import analyser as an
from app.analysis.encounters import Encounter


def _enc(*rows):
    return [Encounter(ts, src, sp) for ts, src, sp in rows]


def test_stats_counts_and_orders():
    st = an.stats(_enc((1, "Hello.", None), (2, "Bye.", "Vertin"), (3, "Hello.", "Sonetto"), (4, " Hello. ", None)))
    assert [(s.source, s.count, s.last_ts, s.speaker) for s in st] == [
        ("Bye.", 1, 2, "Vertin"), ("Hello.", 3, 4, "Sonetto")]  # by last encounter; the latest known speaker
    assert [s.source for s in an.new_since(st, 2)] == ["Hello."]


def test_pick_prefers_repeated_then_recent_skips_user_overrides_and_existing_auto():
    st = [an.LineStat(f"Line {i}.", None, 2 if i in (0, 1) else 1, i) for i in range(300)]
    got = an.pick_retranslate(st, user_overrides={"Line 1.": "x"}, auto={"Line 299.": "y"}, include_existing=False,
                              limit=5, recent=150)
    sources = [s.source for s in got]
    assert "Line 0." in sources and "Line 1." not in sources and "Line 299." not in sources
    assert len(sources) == 5 and sources == sorted(sources, key=lambda s: int(s.split()[1][:-1]))  # in story order
    assert all(int(s.split()[1][:-1]) >= 150 or s == "Line 0." for s in sources)  # old lines only when repeated


def test_pick_include_existing():
    st = [an.LineStat("A.", None, 1, 1)]
    assert an.pick_retranslate(st, {}, {"A.": "a"}, include_existing=True) == st
    assert an.pick_retranslate(st, {}, {"A.": "a"}, include_existing=False) == []


def test_limit_150():
    st = [an.LineStat(f"L{i}.", None, 3, i) for i in range(400)]
    assert len(an.pick_retranslate(st, {}, {}, False)) == an.MAX_RETRANSLATE == 150


def test_parse_analysis_valid_and_rejects_bad():
    good = json.dumps({
        "characters": [{"name": "Sonetto", "gender": "nữ", "role": "trợ lý",
                        "address": [{"to": "Vertin", "self": "em", "other": "chị"}, {"to": 5}]}, "junk"],
        "terms": [{"source": "Arcanist", "type": "map", "target": "Thuật sĩ"}, {"source": "Druvis III", "type": "keep"},
                  {"source": "X", "type": "rename"}, {"source": "Y", "type": "map", "target": ""}],
        "speakers": ["Sonetto", "", 3, "Vertin"], "notes": "Bối cảnh."}, ensure_ascii=False)
    a = an.parse_analysis("Here: " + good + " thanks")
    assert [c["name"] for c in a.characters] == ["Sonetto"] and a.characters[0]["address"] == [
        {"to": "Vertin", "self": "em", "other": "chị"}]
    assert a.terms == [{"source": "Arcanist", "type": "map", "target": "Thuật sĩ"},
                       {"source": "Druvis III", "type": "keep", "target": None}]
    assert a.speakers == ["Sonetto", "Vertin"] and a.notes == "Bối cảnh."
    for bad in ("not json", "[1, 2]", json.dumps({"characters": []}), json.dumps({"terms": "x", "characters": [],
                                                                                 "speakers": [], "notes": ""})):
        assert an.parse_analysis(bad) is None


def test_prompt_contains_lines_speakers_terms_and_previous_characters():
    lines = [an.LineStat("I will follow you.", "Sonetto", 3, 1), an.LineStat("Let's go.", None, 1, 2)]
    system, user = an.build_analysis_prompt(lines, [("Arcanist", "Thuật sĩ", True), ("Vertin", None, True)],
                                            "Ghi chú cũ.", [{"name": "Vertin", "gender": "nữ"}])
    assert "JSON" in system
    for needle in ("Sonetto: I will follow you.", "Let's go.", "Arcanist → Thuật sĩ", "Vertin (giữ nguyên)",
                   "Ghi chú cũ.", '"Vertin"'):
        assert needle in user, needle
    assert set(an.ANALYSIS_SCHEMA["required"]) == {"characters", "terms", "speakers", "notes"}


def test_prompt_keeps_the_newest_lines_within_the_budget():
    lines = [an.LineStat(f"Line number {i} of the story.", None, 1, i) for i in range(5000)]
    _, user = an.build_analysis_prompt(lines, [], "", [])
    assert len(user) <= an.MAX_PROMPT_CHARS + 2000 and "Line number 4999" in user and "Line number 0 " not in user


def test_state_round_trip(tmp_path):
    st = an.AnalysisState(analysed_until=12.5, last_run=13, characters=[{"name": "A"}], notes="n", auto_every=300)
    an.save_state(tmp_path, "g.exe", st)
    assert an.load_state(tmp_path, "g.exe") == st
    assert an.load_state(tmp_path, "other.exe") == an.AnalysisState()
