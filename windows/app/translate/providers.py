"""Capabilities and construction of the ScreenTrans Windows translation providers."""

from pathlib import Path

from app.translate.base import ProviderError


NAMES = {"local": "Model trên máy", "gemini": "Gemini", "openai": "OpenAI", "claude": "Claude",
         "kaggle": "Custom server", "firefox": "Firefox Translations", "google": "Google Dịch",
         "hy-mt": "Tencent Hy-MT2-1.8B"}
NEW = {"firefox", "google", "hy-mt"}
ON_DEVICE = {"local", "firefox", "hy-mt"}


def supports(provider, mode: str) -> bool:
    return isinstance(provider, str) and provider in NAMES and (mode != "live" or provider != "hy-mt")


def name(provider: str) -> str:
    place = "Trên máy" if provider in ON_DEVICE else "Trực tuyến"
    return f"{NAMES.get(provider, provider)} · {place}"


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
