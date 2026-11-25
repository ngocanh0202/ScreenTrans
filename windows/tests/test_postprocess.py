import json
from pathlib import Path

import pytest

from app.ocr.base import Line
from app.text.postprocess import postprocess, split_sentences

FIXTURES = sorted((Path(__file__).parents[2] / "shared" / "fixtures" / "postprocess").glob("*.json"))


def test_fixture_set_is_present():
    assert len(FIXTURES) >= 8


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_fixture(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = [Line(l["text"], *l["box"], l.get("angle", 0.0)) for l in data["lines"]]
    got = [{"kind": p.kind, "text": p.text, "sentences": p.sentences, "angle": p.angle} for p in postprocess(lines)]
    want = data["expected"]
    assert [{k: v for k, v in g.items() if k in w} for g, w in zip(got, want)] == want and len(got) == len(want)


@pytest.mark.parametrize("text,expected", [
    ("Yes. Here we go.", ["Yes.", "Here we go."]),
    ("Wait... what? No!", ["Wait... what?", "No!"]),
    ("Dr. Who is here. Mrs. Lee too.", ["Dr. Who is here.", "Mrs. Lee too."]),
    ("He said “go.” Then left.", ["He said “go.”", "Then left."]),
    ("Vertin ... was the last to arrive.", ["Vertin ... was the last to arrive."]),
    ("", []),
])
def test_split_sentences(text, expected):
    assert split_sentences(text) == expected


def test_empty_input():
    assert postprocess([]) == []


# ---- known speakers (shared/fixtures/postprocess_speakers, Windows only for now) ---------------------------------
SPEAKER_FIXTURES = sorted((Path(__file__).parents[2] / "shared" / "fixtures" / "postprocess_speakers").glob("*.json"))


def test_speaker_fixture_set_is_present():
    assert len(SPEAKER_FIXTURES) >= 7


@pytest.mark.parametrize("path", SPEAKER_FIXTURES, ids=lambda p: p.stem)
def test_speaker_fixture(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = [Line(l["text"], *l["box"], l.get("angle", 0.0)) for l in data["lines"]]
    got = [{"kind": p.kind, "text": p.text, "sentences": p.sentences}
           for p in postprocess(lines, frozenset(data["speakers"]))]
    assert got == data["expected"]


def test_split_speaker():
    from app.text.postprocess import split_speaker

    known = frozenset({"Sonetto", "Druvis III"})
    assert split_speaker("Sonetto: Hi.", known) == ("Sonetto", "Hi.")
    assert split_speaker("Sonetto", known) == ("Sonetto", "")
    assert split_speaker("Druvis Ill Hello there.", known) == ("Druvis III", "Hello there.")
    assert split_speaker("Sonettos are here.", known) is None
    assert split_speaker("Sonetto went home.", known) is None  # a lowercase word follows: part of the sentence
    assert split_speaker("Sonetto", frozenset()) is None
