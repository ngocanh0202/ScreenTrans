"""On-device translation history: rules in shared/fixtures/history (Kotlin HistoryStore.kt passes them too)."""
import itertools
import json
import logging
import os
import re
import threading
from pathlib import Path

import pytest

from app import history
from app.history import Entry, HistoryStore

RULES = Path(__file__).resolve().parents[2] / "shared" / "fixtures" / "history" / "rules.json"
GAME = "game.exe"
WAIT = 10  # seconds; only reached when a test fails


@pytest.fixture
def open_store(tmp_path):
    """Opens stores on one directory, with a clock that ticks 1, 2, 3...; closes them at the end."""
    stores, ticks = [], itertools.count(1)

    def make(**kwargs):
        kwargs.setdefault("clock", lambda: float(next(ticks)))
        stores.append(HistoryStore(tmp_path / "history", **kwargs))
        return stores[-1]

    yield make
    for store in stores:
        store.close()


@pytest.fixture
def blocked(monkeypatch):
    """The writer thread stops at its first append until `release` is set."""
    started, release = threading.Event(), threading.Event()
    real = history._append

    def slow(path, rows):
        started.set()
        assert release.wait(WAIT)
        real(path, rows)

    monkeypatch.setattr(history, "_append", slow)
    yield started, release
    release.set()


def _add(store, source, translation="Bản dịch.", game=GAME, **kw):
    store.add(game, source, translation, kw.pop("engine", "local"), kw.pop("mode", "one_shot"), **kw)


def _sources(store, game=GAME):
    return [e.source for e in store.entries(game)]


def _file(tmp_path, name="game.exe.jsonl"):
    return tmp_path / "history" / name


def _lines(path):
    return path.read_bytes().split(b"\n")[:-1]


@pytest.mark.parametrize("case", json.loads(RULES.read_text(encoding="utf-8")), ids=lambda c: c["name"])
def test_rules(case, open_store):
    now = [0.0]
    store = open_store(clock=lambda: now[0])
    for op in case["ops"]:
        game = op.get("game", GAME)
        if op["op"] == "add":
            for i in range(op.get("repeat", 1)):
                now[0] = float(op["ts"] + i)
                texts = [op["source"], op["translation"]]
                if "repeat" in op:
                    texts = [t.replace("{n}", str(i + 1)) for t in texts]
                store.add(game, *texts, op.get("engine", ""), op.get("mode", "one_shot"), op.get("kind", "text"))
        elif op["op"] == "edit":
            assert store.edit(game, op["source"], op["translation"]) is op["result"]
        elif op["op"] == "clear":
            store.clear(op.get("game"))
        else:
            assert op["op"] == "reload"
            store.close()
            store = open_store(clock=lambda: now[0])

    game = case.get("game", GAME)
    expect = [Entry(**{"game": game, **e}) for e in case["expect"]]
    for _ in range(2):
        if "expect_games" in case:  # before entries(): right after opening nothing is loaded yet
            assert store.games() == case["expect_games"]
        assert store.entries(game, case.get("query", "")) == expect
        if "expect_count" in case:
            assert len(store.entries(game)) == case["expect_count"]
        store.close()
        store = open_store()


def test_truncated_last_line_keeps_the_rest_and_appends(open_store, tmp_path):
    store = open_store()
    _add(store, "One.")
    _add(store, "Two.")
    store.close()
    path = _file(tmp_path)
    path.write_bytes(path.read_bytes()[:-20])

    store = open_store()
    assert _sources(store) == ["One."]
    _add(store, "Three.")
    store.close()
    assert _sources(open_store()) == ["Three.", "One."]


def test_unreadable_lines_are_skipped(open_store, tmp_path):
    good = {"ts": 5, "game": GAME, "source": "One.", "translation": "Một."}
    bad = [b"{oops", b"[1]", b"\xff\xfe", b"\0\0\0", b"", b"[" * 100_000,
           *(json.dumps({**good, "source": "Bad.", **change}).encode() for change in (
               {"ts": "5"}, {"ts": True}, {"ts": float("nan")}, {"ts": 10 ** 400}, {"game": 3}, {"source": None},
               {"translation": " "}, {"kind": "other"}, {"game": "elsewhere.exe"}))]
    path = _file(tmp_path)
    path.parent.mkdir()
    path.write_bytes(b"\n".join([*bad, json.dumps(good).encode()]) + b"\n")
    store = open_store()
    assert store.games() == [GAME]
    assert store.entries(GAME) == [Entry(5.0, GAME, "One.", "Một.")]
    assert store.games() == [GAME]


def test_same_sentence_5000_times_stays_small(open_store, tmp_path):
    store = open_store()
    for i in range(5000):
        _add(store, "One.", f"Một {i}.")
        if i % 500 == 0:
            store.flush()
            assert len(_lines(_file(tmp_path))) <= 2001
    store.flush()
    assert [e.translation for e in store.entries(GAME)] == ["Một 4999."]
    assert len(_lines(_file(tmp_path))) <= 2001
    assert [e.translation for e in open_store().entries(GAME)] == ["Một 4999."]


def test_rows_added_while_compacting_are_kept(open_store, tmp_path, monkeypatch):
    monkeypatch.setattr(HistoryStore, "LIMIT", 5)
    started, release = threading.Event(), threading.Event()
    real = history._replace

    def slow(path, rows):
        started.set()
        assert release.wait(WAIT)
        real(path, rows)

    monkeypatch.setattr(history, "_replace", slow)
    store = open_store()
    try:
        for i in range(11):
            _add(store, f"Line {i}.")
        assert started.wait(WAIT)
        _add(store, "Late.")
        assert store.edit(GAME, "Line 10.", "Sửa.")
    finally:
        release.set()
    store.flush()
    reopened = open_store()
    assert _sources(reopened) == ["Late.", "Line 10.", "Line 9.", "Line 8.", "Line 7."]
    assert reopened.entries(GAME)[1].translation == "Sửa."


def test_failed_compaction_keeps_the_previous_file(open_store, tmp_path, monkeypatch):
    monkeypatch.setattr(HistoryStore, "LIMIT", 5)

    def fail(src, dst):
        raise PermissionError(13, "busy")

    monkeypatch.setattr(history.os, "replace", fail)
    store = open_store()
    for i in range(12):
        _add(store, f"Line {i}.")
    store.flush()
    assert len(_lines(_file(tmp_path))) == 12
    assert [p.name for p in (tmp_path / "history").iterdir()] == ["game.exe.jsonl"]  # no text left in a temporary file


def test_clear_wins_over_queued_writes(open_store, tmp_path, blocked):
    started, release = blocked
    store = open_store()
    _add(store, "One.")
    assert started.wait(WAIT)
    _add(store, "Two.")
    store.clear(GAME)
    assert store.entries(GAME) == [] and store.games() == []
    _add(store, "Three.")
    release.set()
    store.flush()
    assert _sources(store) == ["Three."]
    assert _sources(open_store()) == ["Three."]
    assert b"One." not in _file(tmp_path).read_bytes()


def test_clear_all_removes_only_history_files(open_store, tmp_path):
    first = open_store()
    _add(first, "One.")
    _add(first, "One.", game="other.exe")
    first.close()
    folder = tmp_path / "history"
    (folder / "crashed.exe.jsonl.tmp").write_text("left by a crash", encoding="utf-8")
    (folder / "notes.txt").write_text("mine", encoding="utf-8")
    (folder / "folder.jsonl").mkdir()
    (tmp_path / "translations.jsonl").write_text("{}\n", encoding="utf-8")

    store = open_store()
    store.clear()
    assert store.games() == [] and store.entries("other.exe") == []
    store.flush()
    assert sorted(p.name for p in folder.iterdir()) == ["folder.jsonl", "notes.txt"]
    assert (tmp_path / "translations.jsonl").exists()


def test_clear_that_failed_is_tried_again(open_store, tmp_path, monkeypatch):
    store = open_store()
    _add(store, "One.")
    store.flush()
    real = history._replace

    def fail(path, rows):
        raise PermissionError(13, "busy")

    monkeypatch.setattr(history, "_replace", fail)
    store.clear(GAME)
    store.flush()
    assert _file(tmp_path).exists()
    monkeypatch.setattr(history, "_replace", real)
    store.close()
    assert not _file(tmp_path).exists()


def test_disabled_writes_nothing(open_store, tmp_path):
    store = open_store(enabled=False)
    _add(store, "One.")
    assert store.edit(GAME, "One.", "Một.")
    store.flush()
    assert [e.translation for e in store.entries(GAME)] == ["Một."]
    assert not (tmp_path / "history").exists()


def test_disabled_keeps_old_entries_and_saves_only_their_edits(open_store, tmp_path):
    store = open_store()
    _add(store, "Old.", "Cũ.")
    _add(store, "Older one, seen again.", "Cũ hơn.")
    store.set_enabled(False)
    _add(store, "Secret.", "Bí mật.")
    _add(store, "Old.", "Cũ, dịch lại.", engine="gemini")
    assert _sources(store) == ["Old.", "Secret.", "Older one, seen again."]
    assert store.edit(GAME, "Old.", "Đã sửa.")
    store.set_enabled(True)
    assert store.edit(GAME, "Secret.", "Vẫn bí mật.")
    _add(store, "New.", "Mới.")
    store.close()

    assert "bí mật" not in _file(tmp_path).read_text(encoding="utf-8").lower()
    assert open_store().entries(GAME) == [
        Entry(5.0, GAME, "New.", "Mới.", "local"),
        Entry(2.0, GAME, "Older one, seen again.", "Cũ hơn.", "local"),
        Entry(1.0, GAME, "Old.", "Đã sửa.", "local", edited=True)]


def test_compacting_never_writes_or_drops_for_unsaved_rows(open_store, monkeypatch):
    monkeypatch.setattr(HistoryStore, "LIMIT", 3)
    store = open_store()
    for name in "abc":
        _add(store, name)
    store.set_enabled(False)
    for name in "xyz":
        _add(store, name)
    assert _sources(store) == ["z", "y", "x"]
    for i in range(10):  # edits of a saved sentence fill the file until it is compacted
        assert store.edit(GAME, "a", f"Sửa {i}.")
        store.flush()
    assert _sources(open_store()) == ["c", "b", "a"]


def test_add_does_not_wait_for_disk(open_store, blocked):
    started, release = blocked
    store = open_store()
    _add(store, "One.")
    assert started.wait(WAIT)
    _add(store, "Two.")  # would hang here if it waited for the writer
    assert store.edit(GAME, "One.", "Sửa.")
    assert _sources(store) == ["Two.", "One."]
    assert not release.is_set()
    release.set()
    store.flush()
    assert _sources(open_store()) == ["Two.", "One."]


def test_disk_error_is_logged_once_without_text_and_recovers(open_store, tmp_path, monkeypatch, caplog):
    real = history._append

    def fail(path, rows):
        raise OSError(28, f"disk full while writing {rows[0].source}")

    monkeypatch.setattr(history, "_append", fail)
    store = open_store()
    with caplog.at_level(logging.DEBUG):
        _add(store, "Private words.", "Lời riêng.")
        store.flush()
        monkeypatch.setattr(history, "_replace", fail)
        _add(store, "Private words again.", "Lời riêng nữa.")
        store.flush()
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert "28" in caplog.text and "Private" not in caplog.text and "riêng" not in caplog.text
    assert record.exc_info is None
    assert len(store.entries(GAME)) == 2

    monkeypatch.undo()
    assert history._append is real
    store.flush()  # nothing was lost: the file is written again from memory
    assert _sources(open_store()) == ["Private words again.", "Private words."]


def test_text_that_cannot_be_encoded_does_not_stop_the_writer(open_store):
    store = open_store()
    _add(store, "Broken \ud800 text.")
    store.flush()
    _add(store, "Next.")
    store.close()
    assert _sources(open_store()) == ["Next.", "Broken ? text."]


def test_unreadable_file_is_never_replaced(open_store, tmp_path, monkeypatch):
    monkeypatch.setattr(HistoryStore, "LIMIT", 3)
    first = open_store()
    for name in "abc":
        _add(first, name)
    first.close()

    real = Path.read_bytes

    def locked(self):
        raise PermissionError(13, "locked")

    monkeypatch.setattr(Path, "read_bytes", locked)
    store = open_store()
    assert store.games() == [] and store.entries(GAME) == []
    for i in range(10):
        _add(store, "d", f"Bản {i}.")
    store.flush()
    monkeypatch.setattr(Path, "read_bytes", real)
    assert len(_lines(_file(tmp_path))) == 13
    assert _sources(store) == ["d", "c", "b"]  # read as soon as it can be
    assert _sources(open_store()) == ["d", "c", "b"]


def test_files_stay_inside_the_folder(open_store, tmp_path):
    ids = ["../../evil", "..\\up", "C:\\x\\y.exe", "/etc/passwd", "..", "", "ゲーム.exe"]
    store = open_store()
    for game in ids:
        _add(store, "One.", game=game)
    store.close()
    assert [p.name for p in tmp_path.iterdir()] == ["history"]
    names = {p.name for p in (tmp_path / "history").iterdir()}
    assert names == {".._.._evil.jsonl", ".._up.jsonl", "C__x_y.exe.jsonl", "_etc_passwd.jsonl", "...jsonl", ".jsonl",
                     "ゲーム.exe.jsonl"}
    assert open_store().games() == ids[::-1]


def test_ids_that_differ_in_case_only_stay_apart(open_store):
    store = open_store()  # one file on Windows
    _add(store, "One.", game="Game.exe")
    _add(store, "Two.", game="game.EXE")
    store.close()
    store = open_store()
    assert store.games() == ["game.EXE", "Game.exe"]
    assert (_sources(store, "Game.exe"), _sources(store, "game.EXE")) == (["One."], ["Two."])


def test_games_does_not_parse_every_row(open_store, monkeypatch):
    store = open_store()
    for i in range(50):
        _add(store, f"Line {i}.", game='odd "game": \\ {}')
    store.close()
    parsed = []
    real = history._parse
    monkeypatch.setattr(history, "_parse", lambda line: parsed.append(line) or real(line))
    store = open_store()
    assert store.games() == ['odd "game": \\ {}']
    assert parsed == []


def test_close_twice_stops_the_thread(open_store, tmp_path):
    store = open_store()
    assert store._thread.daemon
    _add(store, "One.")
    store.close()
    store.close()
    assert not store._thread.is_alive()
    _add(store, "After closing.")  # late callers during shutdown must not fail or hang
    store.flush()
    assert len(_lines(_file(tmp_path))) == 1


def test_calls_from_many_threads(open_store):
    store = open_store()
    errors = []

    def work(name):
        try:
            for i in range(100):
                _add(store, f"{name} {i}.")
                store.edit(GAME, f"{name} {i}.", "Sửa.")
                store.entries(GAME, name)
                store.games()
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=work, args=(n,)) for n in "ABCD"]
    for t in threads:
        t.start()
    for t in threads:
        t.join(WAIT)
    assert errors == []
    store.flush()
    assert len(store.entries(GAME)) == 400
    assert open_store().entries(GAME) == store.entries(GAME)


def _seed(open_store, *games):
    store = open_store()
    for game in games:
        _add(store, "Old.", game=game)
    store.close()


def _gate(monkeypatch, name):
    """Reading the file `name` stops until `release` is set."""
    started, release = threading.Event(), threading.Event()
    real = Path.read_bytes

    def slow(self):
        data = real(self)
        if self.name == name:
            started.set()
            assert release.wait(WAIT)
        return data

    monkeypatch.setattr(Path, "read_bytes", slow)
    return started, release


def _fail(*args):
    raise PermissionError(13, "busy")


def _fail_once(monkeypatch, name):
    real, calls = getattr(history, name), []

    def once(*args):
        calls.append(args)
        if len(calls) == 1:
            _fail()
        real(*args)

    monkeypatch.setattr(history, name, once)
    return calls


@pytest.mark.parametrize("reader", ["flush", "entries"])
def test_clear_of_an_unreadable_file_waits_and_keeps_the_other_game(open_store, monkeypatch, reader):
    _seed(open_store, "my game", "my/game")
    store = open_store()
    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", _fail)
        store.clear("my game")
        _add(store, "New.", game="my game")
        store.flush()
        assert _sources(store, "my game") == ["New."]
        assert store.clear_pending()
    if reader == "flush":  # the writer thread reads the file
        store.flush()
        assert not store.clear_pending()
    assert _sources(store, "my game") == ["New."]
    assert _sources(store, "my/game") == ["Old."]
    store.flush()
    assert not store.clear_pending()
    reopened = open_store()
    assert _sources(reopened, "my game") == ["New."]
    assert _sources(reopened, "my/game") == ["Old."]


def test_cleared_game_is_not_listed_while_its_file_is_unreadable(open_store, monkeypatch):
    _seed(open_store, "my game", "my/game")
    store = open_store()
    assert store.games() == ["my/game", "my game"]
    monkeypatch.setattr(Path, "read_bytes", _fail)
    store.clear("my game")
    assert store.games() == ["my/game"]


def test_listing_games_does_not_block_add(open_store, monkeypatch):
    _seed(open_store, "other.exe")
    store = open_store()
    started, release = _gate(monkeypatch, "other.exe.jsonl")
    listed, added = [], threading.Event()
    lister = threading.Thread(target=lambda: listed.extend(store.games()), daemon=True)
    adder = threading.Thread(target=lambda: (_add(store, "One."), added.set()), daemon=True)
    lister.start()
    try:
        assert started.wait(WAIT)
        adder.start()
        assert added.wait(WAIT)
    finally:
        release.set()
    lister.join(WAIT)
    assert listed == [GAME, "other.exe"]


@pytest.mark.parametrize("cleared", [None, "other.exe"])
def test_games_cleared_while_being_listed_stay_away(open_store, monkeypatch, cleared):
    _seed(open_store, "other.exe")
    store = open_store()
    with monkeypatch.context() as m:
        started, release = _gate(m, "other.exe.jsonl")
        listed = []
        lister = threading.Thread(target=lambda: listed.extend(store.games()), daemon=True)
        lister.start()
        try:
            assert started.wait(WAIT)
            m.setattr(Path, "read_bytes", _fail)  # clear() cannot read it either
            store.clear(cleared)
        finally:
            release.set()
        lister.join(WAIT)
        assert listed == [] and store.games() == []


def test_clear_all_is_tried_again_when_the_folder_cannot_be_listed(open_store, tmp_path, monkeypatch):
    _seed(open_store, GAME, "other.exe")
    store = open_store()
    with monkeypatch.context() as m:
        m.setattr(Path, "iterdir", _fail)
        store.clear()
        store.flush()
        assert store.clear_pending()
        assert store.entries(GAME) == []
        _add(store, "New.")
    assert store.games() == [GAME]
    store.flush()
    assert not store.clear_pending()
    assert _sources(store) == ["New."]
    assert [p.name for p in (tmp_path / "history").iterdir()] == ["game.exe.jsonl"]
    assert _sources(open_store()) == ["New."]


def test_it_knows_which_games_deletion_is_not_on_the_disk(open_store, monkeypatch):
    _seed(open_store, GAME, "other.exe")
    store = open_store()
    with monkeypatch.context() as m:
        m.setattr(history, "_replace", _fail)
        store.clear(GAME)
        store.flush()
    assert store.clear_pending() and store.clear_pending(GAME) and not store.clear_pending("other.exe")
    store.flush()
    assert not store.clear_pending(GAME) and _sources(store, "other.exe") == ["Old."]


def test_close_tries_a_failed_clear_once_more(open_store, tmp_path, monkeypatch):
    _seed(open_store, GAME)
    store = open_store()
    calls = _fail_once(monkeypatch, "_replace")
    store.clear(GAME)
    store.close()
    assert len(calls) == 2
    assert not _file(tmp_path).exists() and not store.clear_pending()


def test_close_tries_a_failed_add_once_more(open_store, monkeypatch):
    store = open_store()
    _fail_once(monkeypatch, "_append")
    _add(store, "Last.")
    store.close()
    assert _sources(open_store()) == ["Last."]


def test_close_gives_up_on_a_hung_disk(open_store, blocked):
    started, release = blocked
    store = open_store()
    _add(store, "One.")
    assert started.wait(WAIT)
    store.close(timeout=0.01)
    assert store._thread.is_alive()
    store.flush()  # must not hang either
    release.set()
    store._thread.join(WAIT)
    assert _sources(open_store()) == ["One."]


def test_line_count_includes_rows_written_while_the_file_was_read(open_store, tmp_path, monkeypatch):
    monkeypatch.setattr(HistoryStore, "LIMIT", 3)
    _seed(open_store, GAME)
    path = _file(tmp_path)
    path.write_bytes(path.read_bytes() * 5)
    store = open_store()
    with monkeypatch.context() as m:
        started, release = threading.Event(), threading.Event()
        real = history._append

        def slow(path, rows):
            started.set()
            assert release.wait(WAIT)
            real(path, rows)

        m.setattr(history, "_append", slow)
        with monkeypatch.context() as unreadable:
            unreadable.setattr(Path, "read_bytes", _fail)
            _add(store, "a")
        assert started.wait(WAIT)
        assert _sources(store) == ["a", "Old."]  # read now, while the writer is still appending
        release.set()
        store.flush()
    _add(store, "b")
    store.flush()
    assert len(_lines(path)) == 3  # 5 + 1 + 1 rows are more than 2 * LIMIT


def test_games_lists_a_file_again_after_a_failed_read(open_store, monkeypatch):
    _seed(open_store, "other.exe")
    store = open_store()
    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", _fail)
        assert store.games() == [] and store.entries("other.exe") == []
    assert store.games() == ["other.exe"]
    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", _fail)
        assert store.entries("other.exe") == []
        assert store.games() == ["other.exe"]


def test_clear_pending_until_the_disk_is_clean(open_store, monkeypatch):
    _seed(open_store, GAME)
    store = open_store()
    assert not store.clear_pending()
    with monkeypatch.context() as m:
        m.setattr(history, "_append", _fail)
        _add(store, "One.")
        store.flush()
        assert not store.clear_pending()  # a failed write is not a failed deletion
        m.setattr(history, "_replace", _fail)
        store.clear(GAME)
        assert store.clear_pending()
        store.flush()
        assert store.clear_pending()
    store.flush()
    assert not store.clear_pending()


class _SpyLock:
    """The store's file lock; tells when the writer thread is about to wait for it."""

    def __init__(self, store, reached):
        self.lock, self.store, self.reached = threading.Lock(), store, reached

    def __enter__(self):
        if threading.current_thread() is self.store._thread:
            self.reached.set()
        self.lock.acquire()

    def __exit__(self, *exc):
        self.lock.release()


@pytest.mark.parametrize("cleared", [None, "other.exe"])
def test_clear_works_while_games_holds_the_file_open(open_store, tmp_path, monkeypatch, cleared):
    """On Windows an open file can be neither deleted nor replaced: the writer waits for the reader."""
    _seed(open_store, "other.exe")
    store = open_store()
    opened, release, writer_done, pending = threading.Event(), threading.Event(), threading.Event(), []
    monkeypatch.setattr(store, "_disk", _SpyLock(store, writer_done), raising=False)
    real = Path.read_bytes

    def held(path):
        if opened.is_set():  # only the read of games() stays open
            return real(path)
        with path.open("rb") as f:
            data = f.read()
            opened.set()
            assert release.wait(WAIT)
        return data

    def flush():
        store.flush()
        pending.append(store.clear_pending())
        writer_done.set()

    monkeypatch.setattr(Path, "read_bytes", held)
    lister = threading.Thread(target=store.games, daemon=True)
    flusher = threading.Thread(target=flush, daemon=True)
    lister.start()
    try:
        assert opened.wait(WAIT)
        store.clear(cleared)
        flusher.start()
        assert writer_done.wait(WAIT)  # it waits for the file, or it tried and failed
    finally:
        release.set()
    flusher.join(WAIT)
    lister.join(WAIT)
    assert pending == [False]
    assert not _file(tmp_path, "other.exe.jsonl").exists() and store.games() == []


@pytest.mark.parametrize("ts", ["1e999", "-1e999"])
def test_games_skips_rows_with_an_infinite_time(open_store, tmp_path, ts):
    _seed(open_store, GAME)
    path = _file(tmp_path)
    path.write_bytes(re.sub(rb'"ts": [\d.]+', b'"ts": ' + ts.encode(), path.read_bytes()))
    assert ts.encode() in path.read_bytes()
    store = open_store()
    assert store.games() == [] and store.entries(GAME) == []
