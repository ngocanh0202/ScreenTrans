import json

from training.export_app_data import main


def _data_dir(tmp_path):
    d = tmp_path / "ScreenTrans"
    d.mkdir()
    rows = [
        {"ts": 1, "game": "reverse1999.exe", "model": "m", "source": "I will follow you.", "machine": "Tôi sẽ theo bạn.",
         "corrected": "Em sẽ theo chị."},
        {"ts": 2, "game": "other.exe", "model": "m", "source": "Go\tnow.", "machine": "Đi.", "corrected": "Đi\tngay."},
        {"ts": 3, "game": None, "model": "m", "source": "Hello.", "machine": "Xin chào.", "corrected": "Chào cậu."},
    ]
    (d / "corrections.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\nbroken\n",
                                         encoding="utf-8")
    (d / "analysis").mkdir()
    (d / "analysis" / "reverse1999.exe-1a2b3c4d.overrides.json").write_text(json.dumps({
        "game": "reverse1999.exe",
        "items": {"Is it because I haven't seen them for so long?": {"vi": "Có phải vì lâu rồi em không gặp họ?",
                                                                    "ts": 5, "terms": []}}}, ensure_ascii=False),
        encoding="utf-8")
    return d


def test_export_per_game_and_version(tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["--data-dir", str(_data_dir(tmp_path)), "--out", str(out), "--game-version", "v2.3",
                 "--game-name", "reverse1999.exe=Reverse1999"]) == 0
    r = out / "Reverse1999" / "v2.3"
    assert (r / "corrections.tsv").read_text(encoding="utf-8") == "I will follow you.\tEm sẽ theo chị.\n"
    assert (r / "auto.tsv").read_text(encoding="utf-8") == \
        "Is it because I haven't seen them for so long?\tCó phải vì lâu rồi em không gặp họ?\n"
    assert (out / "other.exe" / "v2.3" / "corrections.tsv").read_text(encoding="utf-8") == "Go now.\tĐi ngay.\n"
    assert (out / "unknown" / "v2.3" / "corrections.tsv").exists()  # no game recorded
    assert "Reverse1999/v2.3: 1 corrections, 1 auto" in capsys.readouterr().out.replace("\\", "/")


def test_export_one_game_only_and_default_version(tmp_path):
    out = tmp_path / "out"
    assert main(["--data-dir", str(_data_dir(tmp_path)), "--out", str(out), "--game", "reverse1999.exe"]) == 0
    assert [p.name for p in out.iterdir()] == ["reverse1999.exe"]
    assert (out / "reverse1999.exe" / "current" / "corrections.tsv").exists()


def test_export_nothing_to_export(tmp_path, capsys):
    d = tmp_path / "empty"
    d.mkdir()
    assert main(["--data-dir", str(d), "--out", str(tmp_path / "out")]) == 1
    assert "Không có dữ liệu" in capsys.readouterr().out
