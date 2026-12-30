"""Names, kinds and construction of the ScreenTrans Windows translation providers."""

from dataclasses import dataclass
from pathlib import Path

from app.translate.base import ProviderError


NAMES = {"local": "Model trên máy", "gemini": "Gemini", "openai": "OpenAI", "claude": "Claude",
         "kaggle": "Custom server", "firefox": "Firefox Translations", "google": "Google Dịch",
         "hy-mt3": "Tencent Hy-MT3-1.8B", "hy-mt": "Tencent Hy-MT2-1.8B"}
NEW = {"firefox", "google", "hy-mt", "hy-mt3"}
ON_DEVICE = {"local", "firefox", "hy-mt", "hy-mt3"}
HY_MT = ("hy-mt3", "hy-mt")  # each holds more than 1 GB of memory while it is loaded
# Reasons of a TranslatorStatus while nothing is sent; with any other one the next sentence is tried again.
NO_KEY, NO_ADDRESS, WRONG_KEY = "chưa có khóa API", "chưa có địa chỉ server", "sai khóa API"
DAILY_LIMIT, CANNOT_START = "đã tới giới hạn hôm nay", "không bật được"
NOT_SENT = {NO_KEY, NO_ADDRESS, WRONG_KEY, DAILY_LIMIT, CANNOT_START}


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
    def stopped(self) -> bool:
        """Online was chosen, but nothing is sent until something changes."""
        return self.kind == "online" and bool(self.fallback) and self.reason in NOT_SENT

    @property
    def line(self) -> str:
        """Where the game's text goes at this moment."""
        if self.kind == "offline":
            return "Dịch ngay trên máy, chữ không gửi đi đâu."
        if not self.fallback:
            return f"Chữ trong game được gửi tới {self.name}."
        if self.stopped:
            return f"Hiện chưa gửi: {self.reason}."
        return f"App vẫn thử gửi chữ tới {self.name} ở câu sau; lỗi thì dịch trên máy."

    @property
    def cause(self) -> str:
        """What stands in, and why: the part of `note` that `line` does not say."""
        if not self.fallback:
            return ""
        if self.stopped:
            return f"Đang dùng {self.fallback} thay cho {self.name}."
        return f"Đang dùng {self.fallback}. {self.name}: {self.reason}."

    @property
    def note(self) -> str:
        return f"{self.cause} {self.line}" if self.fallback and self.kind == "online" else self.cause


def construct(provider: str, data_dir: Path, helpers):
    if provider == "google":
        from app.secrets import KeyStore
        from app.translate.google import GoogleTranslate

        return GoogleTranslate(KeyStore(data_dir).get("google"))
    if provider == "firefox":
        from app.translate.firefox import FirefoxTranslate

        return FirefoxTranslate(data_dir, helpers)
    if provider in HY_MT:
        from app.translate.hy_mt import HY_MT2, HY_MT3, HyMtTranslate

        return HyMtTranslate(data_dir, helpers, HY_MT3 if provider == "hy-mt3" else HY_MT2)
    raise ProviderError("Bộ dịch đã chọn không khả dụng. Hãy chọn bộ dịch khác.")
