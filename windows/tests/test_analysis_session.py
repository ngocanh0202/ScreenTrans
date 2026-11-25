"""App side of the analyser: gathering a game's data, engines, pending results, auto-analysis threshold."""
import json

from app.analysis import session
from app.analysis.analyser import AnalysisState, Proposal, save_state
from app.analysis.encounters import EncounterLog
from app.profiles import Profile


def _log(tmp_path, n, game="g.exe"):
    log = EncounterLog(tmp_path, clock=iter(range(1, 10_000)).__next__)
    for i in range(n):
        log.log(game, [f"Line {i}."], "Sonetto" if i % 2 else None)
    return log


def test_gather_new_lines_and_legacy(tmp_path):
    (tmp_path / "translations.jsonl").write_text(json.dumps({"source": "Old.", "translation": "x", "game": "g.exe"}) + "\n",
                                                 encoding="utf-8")
    _log(tmp_path, 10)
    save_state(tmp_path, "g.exe", AnalysisState(analysed_until=6))
    ctx = session.gather(tmp_path, Profile("g.exe"))
    assert [r.source for r in ctx.new] == ["Line 6.", "Line 7.", "Line 8.", "Line 9."]
    assert "Old." in [r.source for r in ctx.rows]  # met before the log existed: still a retranslation candidate
    save_state(tmp_path, "g.exe", AnalysisState())
    assert "Old." in [r.source for r in session.gather(tmp_path, Profile("g.exe")).new]


def test_engines_with_a_key_or_url():
    keys = {"gemini": "k", "claude": ""}
    assert session.engines(lambda e: keys.get(e, ""), kaggle_url="") == [("gemini", "Gemini")]
    assert ("kaggle", "Custom server") in session.engines(lambda e: "", kaggle_url="http://127.0.0.1:1234/v1")


def test_pending_round_trip(tmp_path):
    p = Proposal(notes="n", terms=[{"source": "A", "type": "keep", "target": None}],
                 retranslations=[("A.", "a", "b")], speakers=["S"], analysed_until=3)
    session.save_pending(tmp_path, "g.exe", p)
    assert session.load_pending(tmp_path, "g.exe") == p
    session.clear_pending(tmp_path, "g.exe")
    assert session.load_pending(tmp_path, "g.exe") is None


def test_auto_due(tmp_path):
    _log(tmp_path, 12)
    assert not session.auto_due(tmp_path, Profile("g.exe"))  # off by default
    save_state(tmp_path, "g.exe", AnalysisState(auto_every=10))
    assert session.auto_due(tmp_path, Profile("g.exe"))
    save_state(tmp_path, "g.exe", AnalysisState(auto_every=10, analysed_until=5))
    assert not session.auto_due(tmp_path, Profile("g.exe"))  # only 7 new lines
    session.save_pending(tmp_path, "g.exe", Proposal())
    save_state(tmp_path, "g.exe", AnalysisState(auto_every=1))
    assert not session.auto_due(tmp_path, Profile("g.exe"))  # a result is waiting for review


def test_a_failed_auto_analysis_waits_for_n_more_lines(tmp_path):
    _log(tmp_path, 12)
    save_state(tmp_path, "g.exe", AnalysisState(auto_every=10, auto_retry_after=12, auto_error="bad JSON"))
    assert not session.auto_due(tmp_path, Profile("g.exe"))
    log = EncounterLog(tmp_path, clock=iter(range(100, 200)).__next__)
    for i in range(10):
        log.log("g.exe", [f"More {i}."], None)
    assert session.auto_due(tmp_path, Profile("g.exe"))
