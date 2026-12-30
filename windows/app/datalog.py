"""Append (source, translation) pairs to translations.jsonl — training data for later fine-tuning."""
import json
import logging
import threading
from pathlib import Path

log = logging.getLogger(__name__)


def _append(logger, row: dict) -> None:
    """A full disk or a locked file costs the row, not the translation. Told once, without the text."""
    try:
        with logger._lock:
            logger.path.parent.mkdir(parents=True, exist_ok=True)
            with logger.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as e:
        if not logger.warned:
            logger.warned = True
            log.warning("%s: not written (%s)", logger.path.name, type(e).__name__)


class CorrectionLogger:
    """corrections.jsonl: the user's fixes (training data for Phase 6)."""

    def __init__(self, path: Path, enabled: bool):
        self.path = Path(path)
        self.enabled = enabled
        self.warned = False
        self._lock = threading.Lock()

    def log(self, game: str | None, model_id: str, source: str, machine: str, corrected: str) -> None:
        if not self.enabled:
            return
        import time

        row = {"ts": round(time.time(), 3), "game": game, "model": model_id, "source": source,
               "machine": machine, "corrected": corrected}
        _append(self, row)


class PairLogger:
    def __init__(self, path: Path, enabled: bool):
        self.path = Path(path)
        self.enabled = enabled
        self.warned = False
        self._lock = threading.Lock()

    def log(self, source: str, translation: str, model_id: str, game: str | None) -> None:
        if not self.enabled:
            return
        row = {"source": source, "translation": translation, "model": model_id, "game": game}
        _append(self, row)
