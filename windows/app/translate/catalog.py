"""One list of translators with their state, for the home selectors and "Quản lý model"
(rules: shared/fixtures/translator_catalog; Kotlin TranslatorCatalog passes the same cases)."""
from dataclasses import dataclass, replace

from app.model_catalog import ModelRow

IN_USE = "Đang dùng"


@dataclass(frozen=True)
class OfflineProvider:
    provider: str
    label: str
    installed: bool
    size: int


@dataclass(frozen=True)
class OnlineProvider:
    provider: str
    label: str
    has_key: bool
    needs_url: bool
    has_url: bool


@dataclass(frozen=True)
class CatalogItem:
    provider: str
    model: str            # Marian model id for "local", "" otherwise (with_models: also an online model's name)
    group: str            # "offline" | "online"
    label: str
    state: str            # missing | downloading | installed | update | failed | no_key | no_url | ready
    status: str           # the line under the name
    in_use: bool = False  # the game's translator

    @property
    def ready(self) -> bool:
        return self.state in ("installed", "update", "ready")


def size_text(size: int) -> str:
    if size <= 0:
        return ""
    if size < 1_000_000_000:
        return f"{round(size / 1e6)} MB"
    return f"{size / 1e9:.2f}".replace(".", ",") + " GB"


def _item(provider: str, model: str, group: str, label: str, state: str, first: str,
          choices: tuple[str, str] | None) -> CatalogItem:
    in_use = choices is not None and choices[0] == provider and (provider != "local" or choices[1] == model)
    return CatalogItem(provider, model, group, label, state, f"{first} · {IN_USE}" if in_use else first, in_use)


def _offline_state(key: str, installed_state: str, size: int, downloading: dict[str, int],
                   failed: set[str]) -> tuple[str, str]:
    if key in downloading:
        return "downloading", f"Đang tải {downloading[key]}%"
    if key in failed:
        return "failed", "Tải lỗi"
    if installed_state == "update":
        return "update", "Có bản mới"
    if installed_state in ("installed", "bundled"):
        return "installed", "Đã tải"
    return "missing", " · ".join(part for part in ("Chưa tải", size_text(size)) if part)


def build_catalog(*, model_rows: list[ModelRow], offline: list[OfflineProvider], online: list[OnlineProvider],
                  downloading: dict[str, int], failed: set[str],
                  choices: tuple[str, str] | None) -> list[CatalogItem]:
    """`downloading` / `failed` keys are "<provider>/<model>" (model "" except for "local"); `choices` is the game's
    (provider, model), None when no source is chosen (nothing is in use)."""
    items = []
    for row in model_rows:
        state, first = _offline_state(f"local/{row.id}", row.status, row.download, downloading, failed)
        items.append(_item("local", row.id, "offline", row.label, state, first, choices))
    for other in offline:
        state, first = _offline_state(f"{other.provider}/", "installed" if other.installed else "missing", other.size,
                                      downloading, failed)
        items.append(_item(other.provider, "", "offline", other.label, state, first, choices))
    for remote in online:
        if remote.needs_url and not remote.has_url:
            state, first = "no_url", "Chưa có địa chỉ server"
        elif not remote.has_key:
            state, first = "no_key", "Chưa có khóa API"
        else:
            state, first = "ready", "Đã có khóa"
        items.append(_item(remote.provider, "", "online", remote.label, state, first, choices))
    return items


def with_models(items: list[CatalogItem], models: dict[str, tuple[str, ...]], current: tuple[str, str]) -> list[CatalogItem]:
    """The rows of a translator select: an online translator that is ready has one row for each of its `models`, one
    that is not has a single row. `current`: the game's (provider, model)."""
    rows = []
    for item in items:
        names = models.get(item.provider)
        if item.group != "online" or not names:
            rows.append(item)
            continue
        chosen = current[1] if current[0] == item.provider else ""
        first = item.status.removesuffix(f" · {IN_USE}")
        for name in dict.fromkeys(filter(None, (*names, chosen))) if item.ready else (chosen or names[0],):
            in_use = item.in_use and name == chosen
            rows.append(replace(item, model=name, label=f"{item.label} · {name}", in_use=in_use,
                                status=f"{first} · {IN_USE}" if in_use else first))
    return rows
