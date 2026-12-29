"""Translation history: every translated sentence, one JSONL file per game, only on this device.

Rules are specified by shared/fixtures/history (the Kotlin port passes the same file).
The text is private: log messages and exceptions from here must never contain it.
"""
import json
import logging
import math
import os
import re
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from app.cache import normalize

log = logging.getLogger(__name__)

KINDS = ("text", "subtitle")
SUFFIX = ".jsonl"
TMP_SUFFIX = SUFFIX + ".tmp"
# The start of a row as _dump writes it: enough to list the games of a file without parsing its texts.
_HEAD = re.compile(rb'\{"ts": (-?\d[\d.e+-]*), "game": ("(?:[^"\\]|\\.)*"), "source": .*\}\r?')


@dataclass(frozen=True)
class Entry:
    ts: float
    game: str
    source: str
    translation: str
    engine: str = ""
    mode: str = "one_shot"
    edited: bool = False
    kind: str = "text"  # "text" | "subtitle"


Key = tuple[str, str]  # (kind, normalized source)
Rows = dict[str, dict[Key, Entry]]  # per game, oldest first


class _File:
    """One history file; games whose names clean to the same file name share it."""

    def __init__(self, path: Path):
        self.path = path
        self.loaded = False  # False: not read yet, or reading failed; such a file is only appended to
        self.shown: Rows = {}  # what the app sees
        self.saved: Rows = {}  # what the file holds once `pending` is written; differs while saving is off
        self.pending: list[Entry] = []
        self.rewrite = False  # the file has to be written again from `saved` (cleared, or a write failed)
        self.lines = 0
        self.forget: set[str] = set()  # games cleared while the file could not be read: their rows in it are void
        self.clears = self.cleared = 0  # deletions asked for / done on the disk

    def wipe(self) -> None:
        """Delete every game of the file: what it holds does not matter any more, so it need not be read."""
        self.shown, self.saved, self.pending = {}, {}, []
        self.forget.clear()
        self.loaded = self.rewrite = True
        self.clears += 1


def _blank(text: str) -> bool:
    return normalize(text) in ("", "…")


def _key(entry: Entry) -> Key:
    return entry.kind, normalize(entry.source)


def _parse(line: bytes) -> Entry | None:
    try:
        d = json.loads(line.decode("utf-8"))
        if not isinstance(d, dict) or isinstance(d.get("ts"), bool) or not isinstance(d.get("ts"), (int, float)):
            return None
        ts = float(d["ts"])
    except (ValueError, OverflowError, RecursionError):
        return None
    texts = [d.get(k) for k in ("game", "source", "translation")]
    kind = d.get("kind", "text")
    if not math.isfinite(ts) or not all(isinstance(t, str) for t in texts) or kind not in KINDS:
        return None
    if _blank(texts[1]) or _blank(texts[2]):
        return None
    engine, mode = d.get("engine"), d.get("mode")
    return Entry(ts, *texts, engine=engine if isinstance(engine, str) else "",
                 mode=mode if isinstance(mode, str) else "one_shot", edited=d.get("edited") is True, kind=kind)


def _dump(rows: list[Entry]) -> bytes:
    # "replace": a lone surrogate cannot be written as UTF-8, and one odd sentence must not block the others
    return "".join(json.dumps(vars(e), ensure_ascii=False) + "\n" for e in rows).encode("utf-8", "replace")


def _append(path: Path, rows: list[Entry]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = _dump(rows)
    with path.open("a+b") as f:
        if f.seek(0, os.SEEK_END) > 0:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":  # the app was killed while writing: keep the new row off the broken one
                data = b"\n" + data
        f.write(data)


def _replace(path: Path, rows: list[Entry]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    if not rows:
        path.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tmp.open("wb") as f:
            f.write(_dump(rows))
            f.flush()
            os.fsync(f.fileno())  # the old file goes away next: the new one must really be on the disk
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


class HistoryStore:
    """Callable from any thread. The first use of a game reads its file; one background thread does all writing."""

    LIMIT = 1000  # sentences kept per game

    def __init__(self, directory: Path, enabled: bool = True, clock: Callable[[], float] = time.time):
        self.dir = Path(directory)
        self._enabled = enabled
        self._clock = clock
        self._cond = threading.Condition()  # guards everything below
        self._files: dict[str, _File] = {}
        self._listed: dict[str, dict[str, float]] = {}  # games() of the files not loaded yet
        self._todo: dict[_File, None] = {}
        self._clear_all = False  # clear() still has to find the files not loaded yet; until then they count as gone
        self._queued = self._written = 0  # flush() waits until _written catches up
        self._closed = False
        # One file at a time is read by games() or replaced / deleted by the writer: on Windows neither replacing nor
        # deleting works on an open file. Never held together with _cond: add() must not wait for the disk.
        self._disk = threading.Lock()
        self._warned = threading.Lock()  # taken for good by the first disk error
        self._thread = threading.Thread(target=self._run, name="history", daemon=True)
        self._thread.start()

    def add(self, game: str, source: str, translation: str, engine: str, mode: str, kind: str = "text") -> None:
        if _blank(source) or _blank(translation):
            return
        with self._cond:
            f = self._file(game)
            entry = Entry(self._clock(), game, source, translation, engine, mode, kind=kind)
            old = f.shown.get(game, {}).get(_key(entry))
            if old is not None and old.edited and old.translation == translation:
                entry = replace(entry, edited=True)
            self._put(f.shown, entry)
            if self._enabled:
                self._save(f, entry)

    def edit(self, game: str, source: str, translation: str) -> bool:
        if _blank(translation):
            return False
        with self._cond:
            f = self._file(game)
            key = ("text", normalize(source))
            shown = f.shown.get(game, {}).get(key)
            if shown is not None:
                self._put(f.shown, replace(shown, translation=translation, edited=True))
            # A sentence seen only while saving was off stays off the disk; one seen before keeps its saved data.
            saved = f.saved.get(game, {}).get(key)
            if saved is not None:
                self._save(f, replace(saved, translation=translation, edited=True))
            return shown is not None or saved is not None

    def entries(self, game: str, query: str = "") -> list[Entry]:
        """Newest first; `query` is looked for in both texts, ignoring case."""
        with self._cond:
            rows = list(self._file(game).shown.get(game, {}).values())
        rows.reverse()
        wanted = normalize(query).lower()
        if not wanted:
            return rows
        return [e for e in rows if any(wanted in normalize(t).lower() for t in (e.source, e.translation))]

    def games(self) -> list[str]:
        """Real game ids, the game with the newest sentence first."""
        try:
            paths = {os.path.normcase(p.name): p for p in self._on_disk(SUFFIX)}
        except OSError as e:
            self._warn(e)
            paths = {}
        with self._cond:
            paths = {key: p for key, p in paths.items() if key not in self._listed and not self._is_loaded(key)}
        found = {}
        for key, path in paths.items():  # without the lock: many files take long, and add() must not wait
            with self._disk:
                data = self._read(path)
            if data is not None:
                found[key] = self._list_games(path, data)
        newest: dict[str, float] = {}
        with self._cond:
            if not self._clear_all:  # a file loaded or cleared meanwhile is in _files, which knows better
                self._listed.update((key, games) for key, games in found.items() if not self._is_loaded(key))
            for key, games in self._listed.items():
                forget = self._files[key].forget if key in self._files else ()
                newest.update((game, ts) for game, ts in games.items() if game not in forget)
            for f in self._files.values():
                newest.update((game, max(e.ts for e in rows.values())) for game, rows in f.shown.items() if rows)
        return sorted(newest, key=newest.__getitem__, reverse=True)

    def clear(self, game: str | None = None) -> None:
        with self._cond:
            if game is None:
                self._listed.clear()
                self._clear_all = True
                for f in self._files.values():
                    f.wipe()
                self._schedule(*self._files.values())
                return
            f = self._file(game)
            f.shown.pop(game, None)
            f.saved.pop(game, None)
            f.pending = [e for e in f.pending if e.game != game]
            f.clears += 1
            if f.loaded:
                f.rewrite = True
            else:  # another game may share the file: it is replaced only after it could be read
                f.forget.add(game)
            self._schedule(f)

    def clear_pending(self, game: str | None = None) -> bool:
        """True while a deletion (of this game; None: any) has not reached the disk; after flush() that means it failed."""
        with self._cond:
            return self._clear_all or any(f.clears != f.cleared for f in self._files.values()
                                          if game is None or self._belongs(game, f.path))

    def set_enabled(self, on: bool) -> None:
        with self._cond:
            self._enabled = on

    def flush(self) -> None:
        """Wait until everything queued so far was written (or failed); what failed before is tried once more."""
        with self._cond:
            if self._closed:
                return
            self._retry()
            target = self._queued
            self._cond.wait_for(lambda: self._written >= target)

    def close(self, timeout: float = 5.0) -> None:
        """Write what is left and stop; gives up after `timeout` seconds, so a hung disk cannot block quitting."""
        deadline = time.monotonic() + timeout
        if not self._cond.acquire(timeout=timeout):  # another thread hangs reading a file
            return
        try:
            self._closed = True
            self._cond.notify_all()
        finally:
            self._cond.release()
        self._thread.join(max(0.0, deadline - time.monotonic()))

    # --- in memory, called with the lock held ---

    def _path(self, game: str) -> Path:
        # same rule as ProfileStore._path: no separator or colon survives, so the file stays in the folder
        return self.dir / ("".join(c if c.isalnum() or c in "._-" else "_" for c in game) + SUFFIX)

    def _belongs(self, game: str, path: Path) -> bool:
        return os.path.normcase(self._path(game).name) == os.path.normcase(path.name)

    def _file(self, game: str) -> _File:
        path = self._path(game)
        key = os.path.normcase(path.name)  # names that differ in case only are one file on Windows
        f = self._files.setdefault(key, _File(path))
        if not f.loaded and self._clear_all:
            f.wipe()
            self._schedule(f)
        elif not f.loaded:
            data = self._read(path)
            if data is not None:
                self._load(f, data)
        return f

    def _is_loaded(self, key: str) -> bool:
        return key in self._files and self._files[key].loaded

    def _load(self, f: _File, data: bytes) -> None:
        lines = [line for line in data.split(b"\n") if line.strip()]
        read = [e for e in map(_parse, lines)
                if e is not None and e.game not in f.forget and self._belongs(e.game, f.path)]
        shown, saved = f.shown, f.saved  # not empty when an earlier attempt failed: those rows are newer
        f.shown, f.saved = {}, {}
        for target, newer in ((f.shown, shown), (f.saved, saved)):
            for entry in [*read, *_flat(newer)]:
                self._put(target, entry)
        f.lines = len(lines)
        f.loaded = True
        self._listed.pop(os.path.normcase(f.path.name), None)
        if f.forget:
            f.forget.clear()
            f.rewrite = True
            self._schedule(f)

    def _put(self, rows: Rows, entry: Entry) -> None:
        """Add one row; used for new rows and for reading, so both give the same list."""
        game = rows.setdefault(entry.game, {})
        key = _key(entry)
        old = game.get(key)
        if old is not None and old.ts != entry.ts:  # same ts = an edit: it keeps its place
            del game[key]
        game[key] = entry
        if len(game) > self.LIMIT:
            del game[next(iter(game))]

    def _save(self, f: _File, entry: Entry) -> None:
        if self._closed:
            return
        self._put(f.saved, entry)
        f.pending.append(entry)
        self._schedule(f)

    def _schedule(self, *files: _File) -> None:
        if not self._closed:
            self._wake(files)

    def _wake(self, files: Iterable[_File]) -> None:
        self._todo.update(dict.fromkeys(files))
        self._queued += 1
        self._cond.notify_all()

    def _retry(self) -> bool:
        """Queue again what failed; False when nothing did."""
        failed = [f for f in self._files.values() if f.rewrite or f.clears != f.cleared]
        if failed or self._clear_all:
            self._wake(failed)
        return bool(failed) or self._clear_all

    # --- reading the disk ---

    def _on_disk(self, *suffixes: str) -> list[Path]:
        try:
            # not is_file(): it is also False for a file that cannot be examined, and clear() must not miss one
            return [p for p in self.dir.iterdir() if p.name.lower().endswith(suffixes) and not p.is_dir()]
        except FileNotFoundError:
            return []

    def _read(self, path: Path) -> bytes | None:
        """None when the file exists but cannot be read now."""
        try:
            return path.read_bytes()
        except FileNotFoundError:
            return b""
        except OSError as e:
            self._warn(e)
            return None

    def _list_games(self, path: Path, data: bytes) -> dict[str, float]:
        """{game: newest ts} of a file, without building its rows."""
        newest: dict[str, float] = {}
        ids: dict[bytes, str] = {}
        for line in filter(None, data.split(b"\n")):
            head = _HEAD.fullmatch(line)
            try:
                if head is not None:
                    ts, raw = float(head[1]), head[2]
                    if raw not in ids:
                        ids[raw] = json.loads(raw.decode("utf-8"))
                    game = ids[raw]
                else:
                    entry = _parse(line)
                    if entry is None:
                        continue
                    ts, game = entry.ts, entry.game
            except ValueError:
                continue
            if not math.isfinite(ts):  # e.g. 1e999: _parse skips such a row too
                continue
            newest[game] = max(ts, newest.get(game, ts))
        return {game: ts for game, ts in newest.items() if self._belongs(game, path)}

    def _warn(self, error: Exception) -> None:
        if self._warned.acquire(blocking=False):  # once: a full disk would log every sentence
            # not the message: it can hold the path, or (encoding errors) the text itself
            log.warning("history: disk error (%s, errno %s)", type(error).__name__, getattr(error, "errno", None))

    # --- the writer thread ---

    def _run(self) -> None:
        retried = False
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._queued > self._written or self._closed)
                if self._queued == self._written:  # closed and nothing left: what failed gets one more chance
                    if retried or not self._retry():
                        return
                    retried = True
                files, self._todo = list(self._todo), {}
                ticket, clear_all = self._queued, self._clear_all
            if clear_all:
                files += self._wipe_unloaded()
            for f in files:
                self._write(f)
            with self._cond:
                self._written = ticket
                self._cond.notify_all()

    def _wipe_unloaded(self) -> list[_File]:
        """The part of clear() that needs the folder: files this session has not used yet."""
        try:
            paths = self._on_disk(SUFFIX, TMP_SUFFIX)
        except OSError as e:
            self._warn(e)
            return []
        found = []
        with self._cond:
            for path in paths:
                path = path.with_name(path.name.removesuffix(".tmp"))
                key = os.path.normcase(path.name)
                if key not in self._files:  # the others were wiped by clear() or _file()
                    f = self._files[key] = _File(path)
                    f.wipe()
                    found.append(f)
            self._clear_all = False
        return found

    def _write(self, f: _File) -> None:
        if f.forget:
            data = self._read(f.path)
            with self._cond:
                if data is not None and not f.loaded:
                    self._load(f, data)
        with self._cond:  # the new rows and the snapshot are taken together, so a rewrite never misses a row
            rows, f.pending = f.pending, []
            rewrite, f.rewrite = f.rewrite, False
            loaded, clears = f.loaded, f.clears
            # two full games sharing a file must not make every added row rewrite it
            compact = loaded and f.lines + len(rows) > 2 * max(self.LIMIT, sum(map(len, f.saved.values())))
            snapshot = _flat(f.saved) if rewrite or compact else []
        try:
            if not (rewrite and loaded):
                if rewrite:  # never replace a file that could not be read; repeated rows do no harm
                    rows = snapshot
                if rows:
                    _append(f.path, rows)
                    with self._cond:
                        f.lines += len(rows)  # added, not set: the file may have been loaded meanwhile
        except Exception as e:  # whatever it is, this thread has to survive
            with self._cond:
                f.rewrite = True
            self._warn(e)
            return
        if not (loaded and (rewrite or compact)):
            return
        try:
            with self._disk:
                _replace(f.path, snapshot)
            with self._cond:
                f.lines = len(snapshot)
                f.cleared = max(f.cleared, clears)
        except Exception as e:
            with self._cond:
                f.rewrite = f.rewrite or rewrite  # a failed compaction left a complete file: the next row tries again
            self._warn(e)


def _flat(rows: Rows) -> list[Entry]:
    return [e for game in rows.values() for e in game.values()]
