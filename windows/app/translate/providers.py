"""Names, kinds and construction of the ScreenTrans Windows translation providers."""

from dataclasses import dataclass
from pathlib import Path

from app.translate.base import ProviderError


NAMES = {"local": "Model trên máy", "gemini": "Gemini", "openai": "OpenAI", "claude": "Claude",
         "kaggle": "Custom server", "firefox": "Firefox Translations", "google": "Google Dịch",
         "hy-mt": "Tencent Hy-MT2-1.8B"}
NEW = {"firefox", "google", "hy-mt"}
ON_DEVICE = {"local", "firefox", "hy-mt"}


def kind(provider: str) -> str:
    """"offline": the text stays on this computer; "online": it is sent to that provider (or Custom server)."""
    return "offline" if provider in ON_DEVICE else "online"


@dataclass(frozen=True)
class TranslatorStatus:
    """What the game chose and what really translates (rules: shared/fixtures/translator_catalog/status.json)."""
    kind: str           # of the chosen translator
    name: str           # the chosen translator: the provider when online, else the model
    fallback: str = ""  # the on-device model working in its place; "": the chosen one works
    reason: str = ""    # why: always one of our own fixed texts

    @property
    def label(self) -> str:
        if self.kind == "offline":
            return "Ngoại tuyến"
        return "Tạm dùng ngoại tuyến" if self.fallback else f"Trực tuyến · {self.name}"

    @property
    def note(self) -> str:
        return f"Đang dùng {self.fallback}. {self.name}: {self.reason}." if self.fallback else ""


def construct(provider: str, data_dir: Path, helpers):
    if provider == "google":
        from app.secrets import KeyStore
        from app.translate.google import GoogleTranslate

        return GoogleTranslate(KeyStore(data_dir).get("google"))
    if provider == "firefox":
        from app.translate.firefox import FirefoxTranslate

        return FirefoxTranslate(data_dir, helpers)
    if provider == "hy-mt":
        from app.translate.hy_mt import HyMtTranslate

        return HyMtTranslate(data_dir, helpers)
    raise ProviderError("Bộ dịch đã chọn không khả dụng. Hãy chọn bộ dịch khác.")
