"""Translator interface."""
from typing import Protocol

META_FILE = "screentrans_model.json"


class ModelNotFound(Exception):
    pass


class ProviderError(RuntimeError):
    """A failure the user can resolve without changing the capture/OCR configuration."""


class Withdrawn(Exception):
    """Raised by an online translator's `before_request`: the user no longer wants this text sent."""


class Translator(Protocol):
    model_id: str

    def translate(self, texts: list[str]) -> list[str]:
        """Translate a batch; blank inputs give ""."""
        ...
