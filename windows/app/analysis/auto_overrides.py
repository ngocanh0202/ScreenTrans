"""Context translations the user approved in the analyser: used after the user's own overrides and before the
cache / model, also offline. Their own file (not the game profile, whose format Android shares);
training/export_app_data.py reads it, so keep the format:
{"game": "<profile id>", "items": {"<normalised source>": {"vi": str, "ts": float, "terms": [str]}}}.
"""
import json
import time
from pathlib import Path

from app.analysis.files import game_file
from app.cache import normalize


class AutoOverrides:
    def __init__(self, path: Path, game: str, items: dict[str, dict] | None = None):
        self.path, self.game = Path(path), game
        self.items: dict[str, dict] = items or {}

    @classmethod
    def load(cls, data_dir: Path, game: str) -> "AutoOverrides":
        path = game_file(data_dir, game, ".overrides.json")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            items = {k: v for k, v in data["items"].items()
                     if isinstance(k, str) and isinstance(v, dict) and isinstance(v.get("vi"), str)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            items = {}
        return cls(path, game, items)

    def __len__(self) -> int:
        return len(self.items)

    def put(self, source: str, vi: str, terms: list[str]) -> None:
        self.items[normalize(source)] = {"vi": vi, "ts": time.time(), "terms": sorted(set(terms))}

    def remove_with_terms(self, sources: set[str]) -> int:
        """Drop every translation made with one of these glossary terms (changed or deleted): proposed again later."""
        drop = [k for k, v in self.items.items() if set(v.get("terms") or []) & sources]
        for k in drop:
            del self.items[k]
        return len(drop)

    def clear(self) -> None:
        self.items = {}

    def as_dict(self) -> dict[str, str]:
        return {k: v["vi"] for k, v in self.items.items()}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"game": self.game, "items": self.items}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        tmp.replace(self.path)
