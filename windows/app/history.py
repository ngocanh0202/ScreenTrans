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
from collections.abc import Callable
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
    """Callable from any thread. Only the first use of a game reads the disk; one background thread writes."""

    LIMIT = 1000  # sentences kept per game

    def __init__(self, directory: Path, enabled: bool = True, clock: Callable[[], float] = time.time):
        self.dir = Path(directory)
        self._enabled = enabled
        self._clock = clock
        self._cond = threading.Condition()  # guards everything below
        self._files: dict[str, _File] = {}
        self._listed: dict[str, dict[str, float]] = {}  # games() of the files not loaded yet
        self._todo: dict[_File, None] = {}
        self._queued = self._written = 0  # flush() waits until _written catches up
        self._closed = False
        self._warned = False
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
        with self._cond:
            for path in self._on_disk(SUFFIX):
                key = os.path.normcase(path.name)
                if key not in self._files and key not in self._listed:
                    try:
                        self._listed[key] = self._list_games(path)
                    except OSError as e:
                        self._warn(e)
            newest: dict[str, float] = {}
            for games in self._listed.values():
                newest.update(games)
            for f in self._files.values():
                newest.update((game, max(e.ts for e in rows.values())) for game, rows in f.shown.items() if rows)
        return sorted(newest, key=newest.__getitem__, reverse=True)

    def clear(self, game: str | None = None) -> None:
        with self._cond:
            if game is None:
                self._listed.clear()
                for path in [*self._on_disk(SUFFIX), *self._on_disk(TMP_SUFFIX)]:
                    path = path.with_name(path.name.removesuffix(".tmp"))
                    self._files.setdefault(os.path.normcase(path.name), _File(path))
                files = list(self._files.values())
            else:
                files = [self._file(game)]
            for f in files:
                for rows in (f.shown, f.saved):
                    rows.clear() if game is None else rows.pop(game, None)
                f.pending = [e for e in f.pending if game is not None and e.game != game]
                f.loaded = True  # even if it could not be read: the user wants the text gone
                f.rewrite = True
                self._schedule(f)

    def set_enabled(self, on: bool) -> None:
        with self._cond:
            self._enabled = on

    def flush(self) -> None:
        """Wait until everything queued so far was written (or failed); what failed before is tried once more."""
        with self._cond:
            for f in self._files.values():
                if f.rewrite:
                    self._schedule(f)
            target = self._queued
            self._cond.wait_for(lambda: self._written >= target)

    def close(self) -> None:
        self.flush()
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        self._thread.join()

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
        if not f.loaded:
            self._load(f)
            self._listed.pop(key, None)
        return f

    def _load(self, f: _File) -> None:
        try:
            lines = [line for line in f.path.read_bytes().split(b"\n") if line.strip()]
        except FileNotFoundError:
            lines = []
        except OSError as e:
            self._warn(e)
            return
        read = [e for e in map(_parse, lines) if e is not None and self._belongs(e.game, f.path)]
        shown, saved = f.shown, f.saved  # not empty when an earlier attempt failed: those rows are newer
        f.shown, f.saved = {}, {}
        for target, newer in ((f.shown, shown), (f.saved, saved)):
            for entry in [*read, *_flat(newer)]:
                self._put(target, entry)
        f.lines = len(lines)
        f.loaded = True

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
        self._put(f.saved, entry)
        f.pending.append(entry)
        self._schedule(f)

    def _schedule(self, f: _File) -> None:
        if self._closed:
            f.pending.clear()
            return
        self._todo[f] = None
        self._queued += 1
        self._cond.notify_all()

    def _on_disk(self, suffix: str) -> list[Path]:
        try:
            return [p for p in self.dir.iterdir() if p.name.lower().endswith(suffix) and p.is_file()]
        except FileNotFoundError:
            return []
        except OSError as e:
            self._warn(e)
            return []

    def _list_games(self, path: Path) -> dict[str, float]:
        """{game: newest ts} of a file, without building its rows."""
        newest: dict[str, float] = {}
        ids: dict[bytes, str] = {}
        for line in filter(None, path.read_bytes().split(b"\n")):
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
            newest[game] = max(ts, newest.get(game, ts))
        return {game: ts for game, ts in newest.items() if self._belongs(game, path)}

    def _warn(self, error: Exception) -> None:
        if not self._warned:  # once: a full disk would log every sentence
            self._warned = True
            # not the message: it can hold the path, or (encoding errors) the text itself
            log.warning("history: disk error (%s, errno %s)", type(error).__name__, getattr(error, "errno", None))

    # --- the writer thread ---

    def _run(self) -> None:
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._todo or self._closed)
                if not self._todo:
                    return
                files, self._todo = list(self._todo), {}
                ticket = self._queued
            for f in files:
                self._write(f)
            with self._cond:
                self._written = ticket
                self._cond.notify_all()

    def _write(self, f: _File) -> None:
        with self._cond:  # the new rows and the snapshot are taken together, so a rewrite never misses a row
            rows, f.pending = f.pending, []
            rewrite, f.rewrite = f.rewrite, False
            loaded, lines = f.loaded, f.lines + len(rows)
            # two full games sharing a file must not make every added row rewrite it
            compact = loaded and lines > 2 * max(self.LIMIT, sum(map(len, f.saved.values())))
            snapshot = _flat(f.saved) if rewrite or compact else []
        try:
            if rewrite and loaded:
                _replace(f.path, snapshot)
                lines = len(snapshot)
            elif rewrite:  # never replace a file that could not be read; repeated rows do no harm
                _append(f.path, snapshot)
            elif rows:
                _append(f.path, rows)
        except Exception as e:  # whatever it is, this thread has to survive
            with self._cond:
                f.rewrite = True
                self._warn(e)
            return
        if compact and not rewrite:
            try:
                _replace(f.path, snapshot)
                lines = len(snapshot)
            except Exception as e:  # the old file is intact and complete: try again with the next row
                with self._cond:
                    self._warn(e)
        with self._cond:
            f.lines = lines


def _flat(rows: Rows) -> list[Entry]:
    return [e for game in rows.values() for e in game.values()]
