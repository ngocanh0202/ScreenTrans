"""Self-learned speaker list per game (docs/superpowers/specs/2026-11-25-game-context-analyser-design.md)."""
from app.analysis.files import game_file
from app.analysis.speakers import SpeakerBook
from app.text.postprocess import Paragraph

COMMON = {"then", "okay", "yes", "the", "i", "she", "he", "we", "let's"}


def _name(text):
    return Paragraph("name", text, [], 0, 0, 10, 10)


def _text(text):
    return Paragraph("text", text, [text], 0, 20, 100, 30)


def _book(tmp_path):
    return SpeakerBook.load(tmp_path, "reverse1999.exe", COMMON)


def test_layout_names_learned_after_three(tmp_path):
    book = _book(tmp_path)
    assert not book.observe([_name("Druvis III"), _text("Hello.")])
    book.observe([_name("Druvis III")])
    assert "Druvis III" not in book.known()
    assert book.observe([_name("Druvis III")]) is True
    assert "Druvis III" in book.known()


def test_prefix_learned_from_three_distinct_sentences(tmp_path):
    book = _book(tmp_path)
    for _ in range(3):
        book.observe([_text("Sonetto I will go.")])
    assert "Sonetto" not in book.known()  # the same sentence three times is one sentence
    book.observe([_text("Sonetto Yes.")])
    book.observe([_text("Sonetto: Let's leave.")])
    assert "Sonetto" in book.known()


def test_common_and_lowercase_followers_are_not_names(tmp_path):
    book = _book(tmp_path)
    for s in ("Then Vertin left.", "Then Sonetto came.", "Then It rained.", "Okay. Let's go.", "Okay. We run.",
              "Okay. Now.", "Vertin went home.", "Vertin saw it.", "Vertin ran away."):
        book.observe([_text(s)])
    assert book.known() == frozenset()


def test_analyser_names_known_at_once(tmp_path):
    book = _book(tmp_path)
    book.add(["Vertin", "Sonetto"])
    assert book.known() == frozenset({"Vertin", "Sonetto"})
    assert book.entries()["Vertin"]["source"] == "analyser"


def test_remove_and_persist(tmp_path):
    book = _book(tmp_path)
    book.add(["Vertin", "Okay"])
    book.remove("Okay")
    book.save()
    again = _book(tmp_path)
    assert again.known() == frozenset({"Vertin"})
    for _ in range(3):
        again.observe([_name("Okay")])
    assert "Okay" not in again.known()  # removed by the user: never learned again


def test_known_is_a_snapshot(tmp_path):
    book = _book(tmp_path)
    k = book.known()
    book.add(["X1"])
    assert "X1" not in k and "X1" in book.known()


def test_game_file_is_safe_and_distinct(tmp_path):
    a, b = game_file(tmp_path, "a/b.exe", ".speakers.json"), game_file(tmp_path, "a?b.exe", ".speakers.json")
    assert a != b and a.parent == tmp_path / "analysis" and a.name.endswith(".speakers.json") and "/" not in a.name


# ---- final review fixes ---------------------------------------------------------------------------------------
def test_worker_save_keeps_names_the_gui_added_and_removed(tmp_path):
    worker = _book(tmp_path)  # the worker's in-memory book
    worker.add(["Kappa"])
    worker.save()
    gui = _book(tmp_path)
    gui.add(["Vertin"])
    gui.remove("Kappa")
    gui.save()
    worker.observe([_name("Druvis III")])  # the worker learns and saves its whole book
    worker.save()
    again = _book(tmp_path)
    assert "Vertin" in again.known() and "Kappa" not in again.known()


def test_the_analyser_never_brings_back_a_removed_name(tmp_path):
    book = _book(tmp_path)
    book.add(["Sonetto"])
    book.remove("Sonetto")
    book.add(["Sonetto"])
    assert "Sonetto" not in book.known()


def test_phrases_with_a_common_word_are_not_names(tmp_path):
    book = SpeakerBook.load(tmp_path, "g.exe", {"i'm", "oh", "my", "i"})
    for s in ("I’m Vertin. Yes.", "I’m Sonetto, Hi.", "I’m Here Now.", "Oh My God!", "Oh My Word.", "Oh My Stars."):
        book.observe([_text(s)])
    assert book.known() == frozenset()
