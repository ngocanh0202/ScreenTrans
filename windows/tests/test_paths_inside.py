"""A name that comes from a file or a list never leads out of its folder."""
import json

import pytest

from app import paths
from app.subtitles import SubtitleError, parse


def _file(exe):
    game = {"title": "Lantern Road"} if exe is None else {"title": "Lantern Road", "exe": exe}
    return json.dumps({"format": "screentrans-subtitles", "version": 1, "game": game,
                       "entries": [{"en": "The lamp is lit.", "vi": "Đèn đã sáng."}]})


BAD = ["..\\settings", "../settings", "..\\..\\x", "sub\\game.exe", "sub/game.exe", "\\game.exe", "/game.exe",
       "C:\\Games\\game.exe", "C:/Games/game.exe", "C:game.exe", "\\\\server\\share\\x", "game.exe:other", "..", ".",
       " .. ", "   ", "\t", "ga\x00me.exe", "ga\nme.exe", "game.exe\n", "game\x7f.exe", "game\x85.exe"]


@pytest.mark.parametrize("exe", BAD, ids=ascii)
def test_a_subtitle_file_whose_game_is_no_file_name_is_refused(exe):
    with pytest.raises(SubtitleError, match="game.exe") as e:
        parse(_file(exe))
    assert len(exe.strip()) < 3 or exe not in str(e.value)  # what the file says is not repeated


@pytest.mark.parametrize("exe,name", [
    (" Game.EXE ", "game.exe"), ("trò chơi - 2.exe", "trò chơi - 2.exe"), ("..game..exe", "..game..exe"),
    ("a&b (x64) [demo].exe", "a&b (x64) [demo].exe"), ("", ""), (None, "")])
def test_unusual_game_names_and_a_file_without_one_still_work(exe, name):
    assert parse(_file(exe)).exe == name


@pytest.mark.parametrize("name", ["", ".", "..", "../x.json", "..\\x.json", "a\\..\\..\\x.json", "a/../../x.json",
                                  "C:\\x.json", "C:x.json", "\\x.json", "\\\\server\\share\\x.json", "x.json:other",
                                  "sub\\..", ".. ", "...\\..\\..\\x", "../here-too/x.json"], ids=ascii)
def test_a_path_out_of_its_folder_is_refused(tmp_path, name):
    with pytest.raises(OSError) as e:
        paths.inside(tmp_path / "here", name)
    assert str(tmp_path) not in str(e.value)


@pytest.mark.parametrize("name", ["game.exe.json", "..game.json", "trò chơi.json", "sub/vocab.json", "_default.json"])
def test_a_path_in_its_folder_is_kept(tmp_path, name):
    assert paths.inside(tmp_path / "here", name) == tmp_path / "here" / name
