"""Phụ đề dịch sẵn: reading the file and finding the visible part (shared/fixtures/subtitles)."""
import json
from pathlib import Path

import pytest

from app.subtitles import Entry, Index, SubtitleError, SubtitleFile, dumps, parse

FIXTURES = Path(__file__).parents[2] / "shared" / "fixtures" / "subtitles"
FILE_CASES = json.loads((FIXTURES / "file_cases.json").read_text(encoding="utf-8"))["cases"]
MATCH = json.loads((FIXTURES / "match_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", FILE_CASES, ids=lambda c: c["name"])
def test_file_cases(case):
    if case["error"]:
        with pytest.raises(SubtitleError):
            parse(case["text"])
        return
    f = parse(case["text"])
    assert (f.title, f.exe, f.version) == (case["title"], case["exe"], case["version"])
    assert [[e.en, e.vi] for e in f.entries] == case["entries"]


@pytest.mark.parametrize("case", MATCH["cases"], ids=lambda c: c["name"])
def test_match_cases(case):
    index = Index(parse(json.dumps(MATCH["files"][case["file"]])))
    m = index.match(case["visible"])
    if case["expect"] is None:
        assert m is None
    else:
        assert m is not None
        assert (m.entry, m.start, m.end, m.text) == tuple(case["expect"][k] for k in ("entry", "start", "end", "text"))


def test_error_messages_are_for_the_user():
    with pytest.raises(SubtitleError, match="không phải file phụ đề"):
        parse('{"format": "x", "version": 1, "entries": []}')
    with pytest.raises(SubtitleError, match="cập nhật"):
        parse('{"format": "screentrans-subtitles", "version": 2, "entries": []}')


def test_dumps_round_trips():
    f = SubtitleFile("Game", "game.exe", "1.2", [Entry("A\n\nB", "Một\n\nHai")])
    again = parse(dumps(f))
    assert (again.title, again.exe, again.version, again.entries) == ("Game", "game.exe", "1.2", f.entries)
    assert json.loads(dumps(f))["format"] == "screentrans-subtitles"


def test_very_common_phrases_do_not_vote():
    """A phrase in more than 64 passages says nothing about which one is on screen."""
    entries = [Entry(f"I do not know passage number{i} here", f"Đoạn {i}") for i in range(70)]
    index = Index(SubtitleFile("", "", "", entries))
    assert index.match("I do not know what") is None
    assert index.match("I do not know passage number42 here").entry == 42


def test_a_large_file_matches_quickly():
    import time

    entries = [Entry(" ".join(f"w{i}x{j}" for j in range(60)), f"Đoạn {i}") for i in range(5000)]
    index = Index(SubtitleFile("", "", "", entries))
    t0 = time.perf_counter()
    for _ in range(20):
        assert index.match(" ".join(f"w4321x{j}" for j in range(10, 30))).entry == 4321
    assert (time.perf_counter() - t0) / 20 < 0.01


def test_prebuilt_segments_cover_the_text_blocks_and_keep_names():
    from app.subtitles import prebuilt_segments
    from app.text.postprocess import Paragraph

    index = Index(parse(json.dumps(MATCH["files"]["story"])))
    paragraphs = [Paragraph("name", "Keeper", [], 10, 0, 80, 20, 18.0),
                  Paragraph("text", "He never missed a single evening,", ["He never missed a single evening,"],
                            10, 30, 400, 50, 18.0),
                  Paragraph("text", "even in the storm.", ["even in the storm."], 10, 55, 200, 75, 18.0)]
    segs = prebuilt_segments(index, paragraphs)
    assert [(s.kind, s.translation) for s in segs] == [
        ("name", None), ("text", "Ông chưa từng bỏ lỡ buổi tối nào, kể cả trong bão.")]
    assert segs[1].box == (10, 30, 400, 75) and segs[1].line_height == 18.0
    assert segs[1].source == "He never missed a single evening,\neven in the storm."
    entry = index.file.entries[0]
    assert segs[1].passage == (entry.en, entry.vi) and segs[0].passage is None
    assert prebuilt_segments(index, paragraphs[:1]) is None
    assert prebuilt_segments(None, paragraphs) is None
