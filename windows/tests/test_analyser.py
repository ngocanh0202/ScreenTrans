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


# ---- running an analysis (no UI) --------------------------------------------------------------------------------
import threading  # noqa: E402

from app.translate.remote import RemoteError  # noqa: E402
from app.usage import Usage  # noqa: E402

ANALYSIS_REPLY = json.dumps({
    "characters": [{"name": "Sonetto", "gender": "nữ", "role": "trợ lý",
                    "address": [{"to": "Vertin", "self": "em", "other": "chị"}]}],
    "terms": [{"source": "Arcanist", "type": "map", "target": "Thuật sĩ"}],
    "speakers": ["Sonetto", "Vertin"], "notes": "Bối cảnh: Quỹ Thánh Thủy."}, ensure_ascii=False)


class FakeClient:
    name, model = "Fake", "m"

    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def complete(self, system, user, timeout_s, schema=None, max_tokens=None, images=()):
        self.calls.append({"system": system, "user": user, "schema": schema, "images": list(images)})
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _batch_reply(n, prefix="Mới"):
    return json.dumps({"translations": [f"{prefix} {i}" for i in range(n)]}, ensure_ascii=False)


LINES = [an.LineStat(f"Line {i} here.", "Sonetto" if i % 2 else None, 2, i) for i in range(30)]


def _run(client, tmp_path, retranslate=LINES, limit=10_000_000, stop=None, images=()):
    return an.run(client, LINES, retranslate, [("Vertin", None, True)], "Ghi chú của tôi.", [],
                  old_text=lambda s: "Cũ " + s, usage=Usage(tmp_path), daily_limit=limit,
                  progress=lambda msg: None, stop=stop or threading.Event(), images=images)


def test_full_run_builds_proposal(tmp_path):
    client = FakeClient([ANALYSIS_REPLY, _batch_reply(20), _batch_reply(10)])
    p = _run(client, tmp_path, images=[b"png"])
    assert client.calls[0]["schema"] == an.ANALYSIS_SCHEMA and client.calls[0]["images"] == [b"png"]
    assert p.speakers == ["Sonetto", "Vertin"] and p.terms[0]["source"] == "Arcanist"
    assert "Sonetto gọi Vertin là \"chị\"" in p.notes and "Ghi chú của tôi." in p.notes
    assert len(p.retranslations) == 30 and p.retranslations[0] == ("Line 0 here.", "Cũ Line 0 here.", "Mới 0")
    assert p.failed_batches == 0 and p.error is None and p.analysed_until == 29
    assert Usage(tmp_path).used() > 0


def test_bad_batch_is_skipped_others_kept(tmp_path):
    p = _run(FakeClient([ANALYSIS_REPLY, "not json", _batch_reply(10)]), tmp_path)
    assert p.failed_batches == 1 and len(p.retranslations) == 10 and p.error is None


def test_stops_before_exceeding_daily_limit(tmp_path):
    probe = FakeClient([ANALYSIS_REPLY, _batch_reply(20), _batch_reply(10)])
    _run(probe, tmp_path / "probe")
    first_two = sum(len(c["system"]) + len(c["user"]) for c in probe.calls[:2])
    client = FakeClient([ANALYSIS_REPLY, _batch_reply(20), _batch_reply(10)])
    p = _run(client, tmp_path, limit=first_two + 10)
    assert len(client.calls) == 2 and len(p.retranslations) == 20 and "hạn mức" in p.error


def test_network_error_keeps_partial(tmp_path):
    p = _run(FakeClient([ANALYSIS_REPLY, _batch_reply(20), RemoteError("network", "Fake")]), tmp_path)
    assert len(p.retranslations) == 20 and p.error and p.speakers == ["Sonetto", "Vertin"]


def test_analysis_failure_gives_an_error_and_nothing_else(tmp_path):
    p = _run(FakeClient(["no json here"]), tmp_path)
    assert p.error and p.terms == [] and p.retranslations == []


def test_stop_event_ends_between_calls(tmp_path):
    stop = threading.Event()
    client = FakeClient([ANALYSIS_REPLY, _batch_reply(20), _batch_reply(10)])
    orig = client.complete

    def complete(*a, **kw):
        out = orig(*a, **kw)
        if len(client.calls) == 2:
            stop.set()
        return out

    client.complete = complete
    p = _run(client, tmp_path, stop=stop)
    assert len(client.calls) == 2 and len(p.retranslations) == 20 and p.error is None


def test_retranslation_uses_new_notes_terms_and_neighbours(tmp_path):
    client = FakeClient([ANALYSIS_REPLY, _batch_reply(20), _batch_reply(10)])
    _run(client, tmp_path)
    second = client.calls[2]["user"]  # batch 2: lines 20-29
    assert "Arcanist → Thuật sĩ" in second and "Vertin (giữ nguyên)" in second
    assert "Sonetto gọi Vertin" in second and "Line 19 here." in second  # the line before the batch as context
