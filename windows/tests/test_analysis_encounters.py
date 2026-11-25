"""Every shown dialogue line, per game (docs/superpowers/specs/2026-11-25-game-context-analyser-design.md)."""
import json

from app.analysis.encounters import Encounter, EncounterLog, legacy_lines
from app.analysis.files import game_file


def _clock(start=100.0):
    t = [start]

    def now():
        t[0] += 1
        return t[0]
    return now


def test_log_and_read_in_order(tmp_path):
    log = EncounterLog(tmp_path, clock=_clock())
    log.log("g.exe", ["Hello.", "How are you?"], "Sonetto")
    log.log("g.exe", ["Fine."], None)
    log.log("other.exe", ["Elsewhere."], None)
    assert log.read("g.exe") == [Encounter(101, "Hello.", "Sonetto"), Encounter(102, "How are you?", "Sonetto"),
                                 Encounter(103, "Fine.", None)]


def test_cap_drops_oldest(tmp_path):
    log = EncounterLog(tmp_path, cap=5, clock=_clock())
    for i in range(8):
        log.log("g.exe", [f"Line {i}."], None)
    assert [e.source for e in log.read("g.exe")][-5:] == [f"Line {i}." for i in range(3, 8)]
    assert len(log.read("g.exe")) <= int(5 * 1.1)  # trimmed once it grows past cap * 1.1


def test_bad_lines_skipped(tmp_path):
    log = EncounterLog(tmp_path, clock=_clock())
    log.log("g.exe", ["Good."], None)
    with game_file(tmp_path, "g.exe", ".lines.jsonl").open("a", encoding="utf-8") as f:
        f.write("broken\n" + json.dumps({"ts": 1}) + "\n")
    assert [e.source for e in log.read("g.exe")] == ["Good."]


def test_empty_and_unknown_game(tmp_path):
    log = EncounterLog(tmp_path)
    log.log("", ["x."], None)  # no game: not logged
    log.log("g.exe", ["  "], None)
    assert log.read("g.exe") == [] and log.read("") == []


def test_legacy_lines_for_one_game_only(tmp_path):
    (tmp_path / "translations.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"source": "Old one.", "translation": "a", "game": "g.exe"},
        {"source": "Other game.", "translation": "b", "game": "x.exe"},
        {"source": "Old two.", "translation": "c", "game": "g.exe"}]) + "\nbroken\n", encoding="utf-8")
    assert legacy_lines(tmp_path, "g.exe") == [Encounter(0, "Old one.", None), Encounter(0, "Old two.", None)]
    assert legacy_lines(tmp_path / "missing", "g.exe") == []
