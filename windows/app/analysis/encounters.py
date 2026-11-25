"""Every dialogue line the app showed for a game (also cache / override hits), with its speaker: the analyser's input
(docs/superpowers/specs/2026-11-25-game-context-analyser-design.md). English only, on this PC only;
translations.jsonl (training data, model output only) is not used for this.
"""
import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.analysis.files import game_file

CAP = 20_000  # lines kept per game (oldest dropped): ~2 MB, roughly 30-60 hours of play


@dataclass(frozen=True)
class Encounter:
    ts: float
    source: str
    speaker: str | None


class EncounterLog:
    def __init__(self, data_dir: Path, cap: int = CAP, clock: Callable[[], float] = time.time):
        self.data_dir, self.cap, self.clock = Path(data_dir), cap, clock
        self._lock = threading.Lock()
        self._counts: dict[str, int] = {}

    def _path(self, game: str) -> Path:
        return game_file(self.data_dir, game, ".lines.jsonl")

    def log(self, game: str | None, sentences: list[str], speaker: str | None) -> None:
        rows = [s.strip() for s in sentences if s and s.strip()]
        if not game or not rows:
            return
        path = self._path(game)
        try:
            with self._lock:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as f:
                    for s in rows:
                        f.write(json.dumps({"ts": self.clock(), "source": s, "speaker": speaker},
                                           ensure_ascii=False) + "\n")
                n = self._counts.get(game)
                if n is None:
                    n = sum(1 for _ in path.open(encoding="utf-8"))
                else:
                    n += len(rows)
                if n > self.cap * 1.1:  # trim now and then, not on every line
                    lines = path.read_text(encoding="utf-8").splitlines()[-self.cap:]
                    tmp = path.with_suffix(".tmp")
                    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
                    tmp.replace(path)
                    n = len(lines)
                self._counts[game] = n
        except OSError:
            pass  # the log is for later analysis: never fail a translation over it

    def read(self, game: str) -> list[Encounter]:
        if not game:
            return []
        try:
            text = self._path(game).read_text(encoding="utf-8")
        except OSError:
            return []
        out = []
        for line in text.splitlines():
            try:
                row = json.loads(line)
                src = row["source"]
                if isinstance(src, str) and src.strip():
                    sp = row.get("speaker")
                    out.append(Encounter(float(row.get("ts", 0)), src, sp if isinstance(sp, str) else None))
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
        return out


def legacy_lines(data_dir: Path, game: str) -> list[Encounter]:
    """Lines met before the encounter log existed: the game's rows of translations.jsonl (one encounter each)."""
    out = []
    try:
        text = (Path(data_dir) / "translations.jsonl").read_text(encoding="utf-8")
    except OSError:
        return []
    for line in text.splitlines():
        try:
            row = json.loads(line)
            if row.get("game") == game and isinstance(row.get("source"), str) and row["source"].strip():
                out.append(Encounter(0, row["source"], None))
        except (ValueError, AttributeError):
            continue
    return out
