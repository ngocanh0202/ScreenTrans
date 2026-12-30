"""Build the translation Pipeline from config (shared by the CLI and the tray app)."""
import weakref
from pathlib import Path
from typing import Callable

from app.cache import TranslationCache
from app.config import Config
from app.datalog import CorrectionLogger, PairLogger
from app.glossary import COMMON_GLOSSARY, Glossary, ProperNounTracker, load_common_words
from app.models import fetch_to_load, hold_newest, hold_repaired, release
from app.ocr.windows_ocr import WindowsOcr
from app.pipeline import Pipeline
from app.translate.ct2 import Ct2Translator


def resolve_model_dir(config: Config, model_dir: Path | None,
                      progress: Callable[[int, int], None] | None = None, model_id: str | None = None) -> Path:
    """The folder of `model_id` (default: the configured model; only that one may come from `model_dir`), to be loaded
    now: the newest version on this computer, kept there until models.release(). Downloaded only when there is none;
    updates are the model page's."""
    model_id = model_id or config.translator.model
    if model_id == config.translator.model:
        model_dir = model_dir or (Path(config.translator.model_dir) if config.translator.model_dir else None)
        if model_dir is not None:
            return model_dir
    data_dir = Path(config.paths.data_dir)
    here = hold_newest(data_dir, model_id)
    if here is None:
        fetched = fetch_to_load(model_id, config.models.manifest_url, data_dir, progress)
        here = hold_newest(data_dir, model_id) or fetched
    return here


def _load(config: Config, model_dir: Path | None, progress: Callable[[int, int], None] | None,
          model_id: str) -> tuple[Ct2Translator, Path]:
    """The translator and its folder, held until models.release(). A published model that does not load is repaired and
    tried once more."""
    def opened(folder: Path) -> Ct2Translator:
        try:
            return Ct2Translator(folder, beam_size=config.translator.beam_size,
                                 intra_threads=config.translator.intra_threads)
        except Exception:
            release(folder)
            raise

    resolved = Path(resolve_model_dir(config, model_dir, progress, model_id))
    try:
        return opened(resolved), resolved
    except Exception as e:
        if resolved.parent != Path(config.paths.data_dir) / "models" / model_id:  # the user's own folder
            raise
        repaired = hold_repaired(resolved, e, config.models.manifest_url, progress)
    return opened(repaired), repaired


def build_pipeline(config: Config, model_dir: Path | None, glossaries: list[Path],
                   progress: Callable[[int, int], None] | None = None, *, lazy: bool = False) -> Pipeline:
    data_dir = Path(config.paths.data_dir)
    if lazy:
        translator = LazyCt2(config, model_dir, progress)
        version = translator.model_version
    else:
        translator, resolved = _load(config, model_dir, progress, config.translator.model)
        version = resolved.name
    glossary = Glossary.load(*glossaries, COMMON_GLOSSARY)  # game glossaries win over the common one
    cache = TranslationCache(config.cache.max_items, data_dir / "cache.sqlite" if config.cache.persist else None)
    return Pipeline(
        WindowsOcr(upscale=config.ocr.upscale), translator, glossary, cache,
        tracker=ProperNounTracker(load_common_words()),
        pair_logger=PairLogger(data_dir / "translations.jsonl", config.logging.save_pairs),
        corrections=CorrectionLogger(data_dir / "corrections.jsonl", config.logging.save_corrections),
        model_version=version,
    )


def local_translator(config: Config, model_id: str, progress: Callable[[int, int], None] | None) -> "LazyCt2":
    """A Marian model chosen for one mode (game profile): loaded, and downloaded if needed, on first use."""
    return LazyCt2(config, None, progress, model_id)


class LazyCt2:
    """The Windows GUI can use another provider before its default offline model is downloaded."""

    legacy_cache_namespace = True
    lazy = True  # the worker's start() leaves it unloaded: a `prepare` job loads it with visible steps

    def __init__(self, config, model_dir, progress, model_id: str | None = None):
        from app.models import newest_version

        self.config = config
        self.model_id = model_id or config.translator.model
        default = self.model_id == config.translator.model
        self.model_dir = model_dir if default else None
        self.progress = progress
        self._translator = None
        path = (model_dir or config.translator.model_dir) if default else None
        here = newest_version(Path(config.paths.data_dir), self.model_id)
        self.model_version = Path(path).name if path else here or "pending"

    def warm_up(self) -> None:
        """Download (reporting `progress`) and load the model now; a second call does nothing."""
        if self._translator is None:
            self._translator, resolved = _load(self.config, self.model_dir, self.progress, self.model_id)
            weakref.finalize(self, release, resolved)
            self.model_version = resolved.name

    def translate(self, texts: list[str]) -> list[str]:
        self.warm_up()
        return self._translator.translate(texts)
