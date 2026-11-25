"""Applying a reviewed analysis (glossary, notes, auto translations, speakers, state)."""
import json

from app.analysis.analyser import Proposal, load_state
from app.analysis.apply import Choice, apply_proposal, terms_changed, user_glossary
from app.analysis.auto_overrides import AutoOverrides
from app.analysis.speakers import SpeakerBook
from app.profiles import ProfileStore
from app.text.term_edit import dump, parse

GAME = "reverse1999.exe"


def _setup(tmp_path, rows=(("Arcanist", "Pháp sư", True),)):
    path = user_glossary(tmp_path, GAME)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dump(list(rows)), ensure_ascii=False), encoding="utf-8")
    store = ProfileStore(tmp_path / "profiles")
    p = store.get_or_default(GAME, "Reverse")
    p.overrides = {"Hello.": "Chào bạn (của tôi)."}
    store.save(p)
    return store, p


PROPOSAL = Proposal(characters=[{"name": "Sonetto"}], notes="n", speakers=["Sonetto"], analysed_until=42.0,
                    terms=[{"source": "Arcanist", "type": "map", "target": "Thuật sĩ"},
                           {"source": "Druvis III", "type": "keep", "target": None}],
                    retranslations=[("The Druvis III came.", "Cũ", "Druvis III đã đến."), ("Hello.", "Cũ", "Chào.")])


def test_terms_added_without_replacing_user_entries(tmp_path):
    store, p = _setup(tmp_path)
    counts = apply_proposal(tmp_path, GAME, p, store, PROPOSAL, Choice(PROPOSAL.terms, "Ghi chú mới.", []))
    rows = parse(user_glossary(tmp_path, GAME).read_text(encoding="utf-8"))
    assert ("Arcanist", "Pháp sư", True) in rows and ("Druvis III", None, True) in rows
    assert counts["terms_added"] == 1


def test_notes_written_to_profile(tmp_path):
    store, p = _setup(tmp_path)
    apply_proposal(tmp_path, GAME, p, store, PROPOSAL, Choice([], "Ghi chú mới.", []))
    assert store.get(GAME).llm_notes == "Ghi chú mới."


def test_retranslations_saved_with_their_terms_and_user_overrides_untouched(tmp_path):
    store, p = _setup(tmp_path)
    counts = apply_proposal(tmp_path, GAME, p, store, PROPOSAL,
                            Choice(PROPOSAL.terms, "n", [(s, vi) for s, _, vi in PROPOSAL.retranslations]))
    auto = AutoOverrides.load(tmp_path, GAME)
    assert auto.as_dict()["The Druvis III came."] == "Druvis III đã đến."
    assert auto.items["The Druvis III came."]["terms"] == ["Druvis III"]
    assert "Hello." not in auto.as_dict()  # the user's own translation is never shadowed
    assert store.get(GAME).overrides == {"Hello.": "Chào bạn (của tôi)."} and counts["auto_saved"] == 1


def test_changed_terms_drop_matching_auto_translations(tmp_path):
    before = [("Arcanist", "Pháp sư", True), ("Vertin", None, True)]
    after = [("Arcanist", "Thuật sĩ", True)]
    assert terms_changed(before, after) == {"Arcanist", "Vertin"}  # changed or deleted (Terms page invalidation)
    assert terms_changed(before, before + [("New", None, True)]) == set()  # only additions: nothing to drop


def test_speakers_and_state_advanced(tmp_path):
    store, p = _setup(tmp_path)
    apply_proposal(tmp_path, GAME, p, store, PROPOSAL, Choice([], "n", []))
    assert "Sonetto" in SpeakerBook.load(tmp_path, GAME, set()).known()
    st = load_state(tmp_path, GAME)
    assert st.analysed_until == 42.0 and st.characters == [{"name": "Sonetto"}]
