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
