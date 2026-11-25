"""Where the analyser keeps its per-game files: data_dir/analysis/<safe>-<sha1[:8]><suffix> (like ContextStore)."""
import hashlib
import re
from pathlib import Path

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def game_file(data_dir: Path, game: str, suffix: str) -> Path:
    safe = _UNSAFE.sub("_", game).strip("._")[:60] or "game"
    digest = hashlib.sha1(game.encode("utf-8")).hexdigest()[:8]  # ids that sanitize alike stay apart
    return Path(data_dir) / "analysis" / f"{safe}-{digest}{suffix}"
