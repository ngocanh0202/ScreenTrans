import json

from training.extra_data import auto_repeat, clean, mix, placeholder_variant, read_pairs, split_dev


def test_read_pairs_from_tsv_and_the_apps_corrections(tmp_path):
    (tmp_path / "a.tsv").write_text("﻿Hello.\tXin chào.\tnote\nno tab here\nBye.\tTạm biệt.\n", encoding="utf-8")
    (tmp_path / "corrections.jsonl").write_text(
        json.dumps({"source": "Go!", "machine": "Đi!", "corrected": "Đi thôi!"}) + "\nbroken\n"
        + json.dumps({"en": "Run.", "vi": "Chạy."}) + "\n", encoding="utf-8")
    (tmp_path / "translations.jsonl").write_text(  # machine output only: never training data
        json.dumps({"source": "Stop.", "translation": "Dừng lại."}) + "\n", encoding="utf-8")
    assert sorted(read_pairs(tmp_path)) == sorted([("Hello.", "Xin chào."), ("Bye.", "Tạm biệt."),
                                                   ("Go!", "Đi thôi!"), ("Run.", "Chạy.")])
    assert read_pairs(tmp_path / "a.tsv") == [("Hello.", "Xin chào."), ("Bye.", "Tạm biệt.")]


def test_clean_drops_bad_duplicate_and_evaluation_pairs():
    pairs = [("I will follow you.", "Tôi sẽ theo cậu."), ("I will  follow you.", "Tôi theo cậu."),
             ("Check https://x.io now.", "Xem https://x.io ngay."), ("Where are you going?", "Cậu đi đâu?"),
             ("", "trống")]
    kept, stats = clean(pairs, heldout={"Where are you going?"})
    assert kept == [("I will follow you.", "Tôi sẽ theo cậu.")]
    assert stats == {"read": 5, "bad": 2, "duplicates": 1, "eval_sentences": 1, "kept": 1}


def test_split_dev_keeps_most_of_a_small_set_for_training():
    pairs = [(f"Line {i}.", f"Dòng {i}.") for i in range(100)]
    train, dev = split_dev(pairs, 300)
    assert len(dev) == 20 and len(train) == 80 and not set(train) & set(dev)
    train, dev = split_dev(pairs * 100, 300)
    assert len(dev) == 300


def test_placeholder_variant_copies_a_kept_name():
    assert placeholder_variant("Vertin, the storm is coming.", "Vertin, cơn bão đang tới.") == \
        ("[0], the storm is coming.", "[0], cơn bão đang tới.")
    assert placeholder_variant("Ask Druvis III about it.", "Hỏi Druvis III về chuyện đó.") == \
        ("Ask [0] about it.", "Hỏi [0] về chuyện đó.")
    assert placeholder_variant("The storm is coming.", "Cơn bão đang tới.") is None  # nothing kept as is
    assert placeholder_variant("Good morning.", "Chào buổi sáng.") is None


def test_mix_repeats_yours_and_rehearses_open_data():
    extra = [(f"Vertin said line {i}.", f"Vertin nói câu {i}.") for i in range(100)]
    general = [(f"General {i}.", f"Chung {i}.") for i in range(10_000)]
    rows, stats = mix(extra, general, repeat=3, general_per_extra=2.0, min_general=500, placeholder_rate=0.1)
    assert stats == {"extra": 100, "repeat": 3, "placeholder": 10, "general": 600, "total": 910}
    assert len(rows) == 910 and sum(r[0].startswith("[0]") for r in rows) == 10
    _, small = mix(extra, general[:50], repeat=1, general_per_extra=2.0, min_general=500, placeholder_rate=0)
    assert small["general"] == 50  # never more than there is


def test_auto_repeat():
    assert (auto_repeat(1_000), auto_repeat(10_000), auto_repeat(50_000)) == (3, 2, 1)


# ---- several games / versions (docs/superpowers/specs/2026-11-25-per-game-models-design.md) -------------------
def _tree(tmp_path):
    def write(rel, rows):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(f"{e}\t{v}\n" for e, v in rows), encoding="utf-8")

    write("Reverse1999/v2.2/a.tsv", [(f"Old line {i} here.", f"Câu cũ {i} đây.") for i in range(100)]
          + [("Shared line here.", "Bản cũ của câu chung.")])
    write("Reverse1999/v2.3/b.tsv", [(f"New line {i} here.", f"Câu mới {i} đây.") for i in range(50)]
          + [("Shared line here.", "Bản mới của câu chung.")])
    write("OtherGame/c.tsv", [(f"Other line {i} here.", f"Game khác {i} đây.") for i in range(30)])
    write("loose.tsv", [("Loose line here.", "Câu lẻ ở đây.")])
    return tmp_path


def test_read_tree_groups_by_game_and_version(tmp_path):
    from training.extra_data import read_tree

    groups = read_tree(_tree(tmp_path))
    assert {k: len(v) for k, v in groups.items()} == {("Reverse1999", "v2.2"): 101, ("Reverse1999", "v2.3"): 51,
                                                       ("OtherGame", ""): 30, ("", ""): 1}
    single = read_tree(tmp_path / "loose.tsv")
    assert list(single) == [("", "")]


def test_gather_game_repeats_the_new_version_and_scores_on_it(tmp_path):
    from training.extra_data import gather, read_tree

    train, dev, stats = gather(read_tree(_tree(tmp_path)), "game", "Reverse1999", "v2.3", heldout=set(), dev_size=10,
                               new_repeat=2)
    assert len(dev) == 10 and all(e.startswith("New line") or e == "Shared line here." for e, _ in dev)
    assert not any(e.startswith(("Other", "Loose")) for e, _ in train)  # only this game
    shared = [v for e, v in train + dev if e == "Shared line here."]
    assert shared and set(shared) == {"Bản mới của câu chung."}  # the newer version's translation wins
    new_in_train = sum(e.startswith("New line") for e, _ in train)
    assert new_in_train == 2 * sum(e.startswith("New line") for e, _ in dict.fromkeys(train))  # shown twice
    assert sum(e.startswith("Old line") for e, _ in train) == 100  # older versions once, never forgotten
    assert stats["groups"]["Reverse1999/v2.3"]["kept"] == 51


def test_gather_game_unknown_raises(tmp_path):
    import pytest

    from training.extra_data import gather, read_tree

    with pytest.raises(ValueError, match="OtherGames"):
        gather(read_tree(_tree(tmp_path)), "game", "OtherGames", "", heldout=set(), dev_size=10)


def test_gather_general_caps_each_game(tmp_path):
    from training.extra_data import gather, read_tree

    train, dev, stats = gather(read_tree(_tree(tmp_path)), "general", "", "", heldout=set(), dev_size=20,
                               max_per_game=60)
    games = {g: n for g, n in stats["per_game"].items()}
    assert games == {"Reverse1999": 60, "OtherGame": 30, "": 1}  # a big game does not drown the others
    assert len(train) + len(dev) == 91


def test_model_name():
    from training.extra_data import model_name

    assert model_name("open") == "screentrans-en-vi"
    assert model_name("general") == "screentrans-games"
    assert model_name("game", "Reverse: 1999", "v2.3") == "screentrans-reverse-1999-v2-3"
    assert model_name("game", "reverse1999.exe", "") == "screentrans-reverse1999-exe"


def test_newer_version_by_number_wins_for_a_repeated_sentence(tmp_path):
    from training.extra_data import gather, read_tree

    for v, vi in (("v2.9", "Bản dịch của phiên bản 2.9."), ("v2.10", "Bản dịch của phiên bản 2.10.")):
        p = tmp_path / "G" / v / "a.tsv"
        p.parent.mkdir(parents=True)
        p.write_text("Same sentence here.\t" + vi + "\n", encoding="utf-8")
    train, dev, _ = gather(read_tree(tmp_path), "game", "G", "", heldout=set(), dev_size=0)
    assert [v for e, v in train + dev] == ["Bản dịch của phiên bản 2.10."]


def test_open_data_with_your_data_gets_its_own_id():
    """The same id as the public screentrans-en-vi would hide the private model and overwrite the public one."""
    from training.extra_data import model_name

    assert model_name("open", extra=True) == "screentrans-en-vi-mine"
    assert model_name("open") == "screentrans-en-vi"
    assert model_name("game", "G", "v1", extra=True) == "screentrans-g-v1"
