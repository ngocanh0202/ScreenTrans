"""Background translation: one worker thread owns the only Pipeline (Phase 1 single-thread contract)."""
import threading
import time
import traceback
from dataclasses import dataclass
from typing import Callable, Literal

from PIL import Image
from PySide6.QtCore import QObject, QThread, Signal, Slot

from app.pipeline import Pipeline
from app.text.postprocess import postprocess, postprocess_screen
from app.translate.base import ProviderError, Withdrawn
from app.translate.providers import CANNOT_START, HY_MT, NO_KEY

SUPERSEDED = "superseded"
PipelineFactory = Callable[[Callable[[int, int], None]], Pipeline]


@dataclass
class Job:
    id: int
    mode: Literal["region", "fullscreen", "live_ocr", "live_translate", "correct", "set_game", "prepare"]
    image: Image.Image | None
    origin: tuple[int, int]  # physical top-left of the image on the virtual screen
    images: list | None = None       # live_ocr: one image per watched region
    paragraphs: list | None = None   # live_translate: list of paragraphs per region
    payload: dict | None = None      # correct: {"game": id, "corrections": [[src, machine, fixed]],
                                     # "terms": [[src, target|None]]}
                                     # set_game: {"game": id, "glossaries": [paths], "overrides": {src: fixed},
                                     #  "provider": its translator, "local_model": Marian model ("" = the default):
                                     #  that translator's own, or what works when an online one cannot,
                                     #  "llm": {model, url, daily_limit, data_dir, notes} of an online one}
                                     # prepare: {"mode": "live" | "one_shot"}
    desktop: bool = False
    live_active: Callable[[], bool] | None = None
    on_screen: Callable[[], bool] | None = None  # live_translate, any thread: False = its text gave way to other text


CONTROL = ("correct", "set_game", "prepare")  # never superseded, run before anything else
LIVE_OCR_WARM_UP_S = 10.0  # prepare waits this long for the Live OCR thread to warm its engine
_BLANK = Image.new("RGB", (32, 32), "white")
MODES = ("one_shot", "live")
DEFAULT_OCR = ("auto", "windows", None, "")
WINDOWS_OCR = "Windows OCR"


def _recognize(ocr, image, desktop: bool):
    screen_ocr = getattr(ocr, "recognize_screen", None) if desktop else None
    return (screen_ocr or ocr.recognize)(image)


def _choice(game: dict) -> tuple:
    """What decides where the text of a set_game payload is sent."""
    llm = game.get("llm") or {}
    return game.get("provider") or "local", llm.get("model", ""), llm.get("url", "")


def _paragraphs(lines, desktop: bool):
    return postprocess_screen(lines) if desktop else postprocess(lines)


class TranslationWorker(QObject):
    ready = Signal()
    failed = Signal(str)
    progress = Signal(int, int)
    job_started = Signal(int)
    segment = Signal(int, object)
    job_done = Signal(int, object)
    job_failed = Signal(int, str)
    ocr_done = Signal(int, object)   # live_ocr: list[list[Paragraph]] per region
    partial = Signal(int, object)    # live_translate: list[list[Segment]] per region, after each sentence
    so_far = Signal(int, object)     # one-shot with a slow translator: the segments with a sentence ready, after each one
    notice = Signal(str)             # something the user should know (an OCR engine could not load)
    ocr_used = Signal(int, str)
    provider_used = Signal(int, str)
    stage = Signal(str)              # prepare: app.loading.MODEL, then OCR, then READY
    prepared = Signal(str)           # prepare: the mode ("live" | "one_shot") is ready
    # (mode, OCR label, translator label) after a job of that mode that gave text; "" = that job says nothing about it
    used = Signal(str, str, str)
    # (mode, wanted label, used label, reason): once until the reason changes or the wanted one works again
    fallback = Signal(str, str, str, str)
    # (label) the chosen translator really answered: once after each set_game, and again after a fallback
    translator_works = Signal(str)
    _wake = Signal()

    def __init__(self, factory: PipelineFactory):
        super().__init__()
        self._factory = factory
        self._pipeline: Pipeline | None = None
        self._lock = threading.Lock()
        self._pending: Job | None = None
        self._live_pending: dict[str, Job] = {}  # one waiting slot per Live job kind: never replace user jobs
        self._control: list[Job] = []
        self._closed = threading.Event()
        self.helpers = None
        self._game: dict | None = None  # the last set_game payload
        self._chosen: dict[str | None, tuple] = {}  # game -> _choice of its newest set_game, also a waiting one
        self._subtitles = None  # app.subtitles.Index of the game (set_game), or None
        self.local_factory: Callable[[str], object] | None = None  # model id -> a Marian translator (TrayApp)
        self._ocr_modes = {"one_shot": "auto", "live": "auto"}  # set_game; the Live one is read by the OCR thread
        self._live_engines: dict = {}  # OCR thread only: engine name -> engine, None when it could not load
        self._fell_back: set[tuple[str, str, str]] = set()
        self._used_ocr = {mode: "" for mode in MODES}  # the last OCR label of each mode
        self._translator_fallback: tuple[str, str, str] | None = None  # (wanted, used, reason) as last reported
        self._works_reported = False
        self.is_ready = False
        self.error: str | None = None
        self._wake.connect(self._process)
        # Live OCR runs on its own thread with its own OCR engine: a slow (remote) translation never stops Live
        # from reading the screen. One waiting slot, like the other Live jobs.
        self._ocr_cv = threading.Condition()
        self._ocr_slot: Job | None = None
        self._ocr_warm: list[tuple[threading.Event, list]] = []  # prepare("live"): warm-ups for the OCR thread
        self._live_ocr = None
        self._ocr_scale: float | None = None  # set_ocr_scale before the pipeline exists: applied in start()
        self._save_pairs: bool | None = None  # set_save_pairs, the same
        threading.Thread(target=self._ocr_loop, name="live-ocr", daemon=True).start()

    @Slot()
    def start(self) -> None:
        try:
            pipeline = self._factory(self.progress.emit)
            warm_up = getattr(pipeline.translator, "warm_up", None)
            if callable(warm_up) and not getattr(pipeline.translator, "lazy", False):  # lazy: loaded by prepare
                warm_up()
        except Exception as e:  # any load failure is shown to the user, the app keeps running
            self.error = str(e) or type(e).__name__
            self.failed.emit(self.error)
            with self._ocr_cv:
                self._ocr_cv.notify_all()
            self._process()
            return
        self._pipeline = pipeline
        self._fast_ocr = pipeline.ocr  # Live always reads with the fast default engine
        self._ocr_name = "windows"
        self._live_ocr = self._own_ocr(pipeline.ocr)
        if self._ocr_scale is not None:
            self.set_ocr_scale(self._ocr_scale)
        if self._save_pairs is not None:
            self.set_save_pairs(self._save_pairs)
        self._local = pipeline.translator  # the local model: default engine and fallback of the remote ones
        self._locals = {getattr(self._local, "model_id", ""): self._local}  # Marian models by id (per mode)
        self._translators: dict = {}
        self._no_key_noticed: set[str] = set()
        self._engines: dict = {}
        self.is_ready = True
        self.ready.emit()
        with self._ocr_cv:
            self._ocr_cv.notify_all()
        self._process()

    def submit(self, job: Job) -> None:
        """Thread-safe. Keeps only the newest waiting job of its kind (user / live); an older waiting
        one of the same kind is superseded. User jobs run first."""
        if job.mode == "live_ocr":
            with self._ocr_cv:
                if self._closed.is_set():
                    return
                old, self._ocr_slot = self._ocr_slot, job
                self._ocr_cv.notify_all()
            if old is not None:
                self.job_failed.emit(old.id, SUPERSEDED)
            return
        with self._lock:
            if self._closed.is_set():
                return
            if job.mode in CONTROL:
                self._control.append(job)
                if job.mode == "set_game":
                    self._chosen[job.payload.get("game")] = _choice(job.payload)
                old = None
            elif job.mode.startswith("live_"):
                old, self._live_pending[job.mode] = self._live_pending.get(job.mode), job
            else:
                old, self._pending = self._pending, job
        if old is not None:
            self.job_failed.emit(old.id, SUPERSEDED)
        self._wake.emit()

    def stop_sending(self, game: str | None = None) -> None:
        """Thread-safe: nothing more of this game (None: of any game) goes to an online translator until its next
        set_game. The request in flight cannot be called back."""
        with self._lock:
            if game is None:
                self._chosen.clear()
            else:
                self._chosen.pop(game, None)

    @staticmethod
    def _live_wanted(job: Job, provider: str | None) -> bool:
        """Hy-MT takes seconds for a sentence: it also leaves text that is no longer on the screen."""
        if job.live_active is not None and not job.live_active():
            return False
        return provider not in HY_MT or job.on_screen is None or job.on_screen()

    def _check_wanted(self, job: Job, game: dict) -> None:
        """Any thread, before each request of an online translator, and while Hy-MT works on a sentence: Withdrawn once
        the user stopped Live or chose another translator for the game. Hy-MT: also when a newer one-shot waits or
        the text of Live is gone."""
        with self._lock:
            chosen = self._chosen.get(game.get("game"))
            newer = self._pending is not None and job.live_active is None and game.get("provider") in HY_MT
        if newer or self._closed.is_set() or chosen != _choice(game) or not self._live_wanted(job, game.get("provider")):
            raise Withdrawn

    def shutdown(self) -> None:
        """Stop accepting work and wake the OCR thread so it can release its engine."""
        self._closed.set()
        with self._lock:
            self._pending = None
            self._control.clear()
            self._live_pending.clear()
        with self._ocr_cv:
            self._ocr_slot = None
            self._ocr_cv.notify_all()

    def _take(self) -> Job | None:
        with self._lock:
            if self._closed.is_set():
                return None
            if self._control:
                return self._control.pop(0)
            if self._pending is not None:
                job, self._pending = self._pending, None
            else:
                job = None
                for mode in ("live_translate", "live_ocr"):  # finish shown sentences first
                    if mode in self._live_pending:
                        job = self._live_pending.pop(mode)
                        break
        return job

    @Slot()
    def _process(self) -> None:
        if self.error is not None:
            while (job := self._take()) is not None:
                self.job_failed.emit(job.id, self.error)
            return
        if not self.is_ready:
            return
        while (job := self._take()) is not None:
            self._run(job)

    def set_ocr_scale(self, scale: float) -> None:
        """Thread-safe ("Độ nhận diện chữ"): each Windows OCR reads its `upscale` once per image."""
        self._ocr_scale = float(scale)
        for ocr in (getattr(self, "_fast_ocr", None), self._live_ocr, getattr(self._pipeline, "ocr", None),
                    *self._live_engines.values()):
            if ocr is not None and hasattr(ocr, "upscale"):
                ocr.upscale = self._ocr_scale

    def set_save_pairs(self, on: bool) -> None:
        """Thread-safe ("Ghi dữ liệu dịch"): the pair logger's switch is read at every sentence and correction."""
        self._save_pairs = on
        pair_logger = getattr(self._pipeline, "pair_logger", None)
        if pair_logger is not None:
            pair_logger.enabled = on

    @staticmethod
    def _own_ocr(ocr):
        """A separate Windows OCR instance for the Live OCR thread (never shared across threads)."""
        try:
            from app.ocr.windows_ocr import WindowsOcr

            if isinstance(ocr, WindowsOcr):
                return WindowsOcr(ocr.lang, ocr.min_height, ocr.upscale)
        except Exception:
            pass
        return ocr

    def _ocr_loop(self) -> None:
        while True:
            with self._ocr_cv:
                self._ocr_cv.wait_for(lambda: self._closed.is_set() or (
                    (self._ocr_slot is not None or self._ocr_warm) and (self.is_ready or self.error is not None)))
                warm, self._ocr_warm = self._ocr_warm, []
                if self._closed.is_set():
                    self._live_ocr = None
                    for done, _ in warm:
                        done.set()
                    return
                if not warm:
                    job, self._ocr_slot = self._ocr_slot, None
            if warm:  # a waiting live_ocr job stays in its slot for the next turn
                self._warm_live_ocr(warm)
                continue
            if self.error is not None:
                self.job_failed.emit(job.id, self.error)
                continue
            self.job_started.emit(job.id)
            try:
                ocr, lines = self._live_read(job)
                per_region = [_paragraphs(found, job.desktop) if found is not None else None
                              for found in lines]  # None: that region could not be captured
            except Exception as e:
                traceback.print_exc()
                self.job_failed.emit(job.id, str(e) or type(e).__name__)
                continue
            self.ocr_done.emit(job.id, per_region)
            self._report_used("live", ocr=self._ocr_label(ocr))

    def _live_reader(self):
        """OCR thread: the engine chosen for Live (made here, never shared), or its own Windows OCR."""
        name = self._ocr_modes.get("live")
        if name in DEFAULT_OCR:
            return name, self._live_ocr
        if name not in self._live_engines:
            from app.ocr import engines

            try:
                engine = engines.create(name)
                if hasattr(engine, "upscale"):
                    engine.upscale = getattr(self._live_ocr, "upscale", 1.0)
            except Exception as error:
                engine = None
                self._ocr_fell_back("live", name, error)
            self._live_engines[name] = engine
        return name, self._live_engines[name] or self._live_ocr

    def _live_read(self, job: Job):
        """OCR thread: the lines of each captured image; an engine that fails is dropped for Windows OCR."""
        name, ocr = self._live_reader()

        def read(engine):
            return [_recognize(engine, img, job.desktop) if img is not None else None for img in job.images or []]

        try:
            return ocr, read(ocr)
        except Exception as error:
            if ocr is self._live_ocr:
                raise
            self._live_engines[name] = None
            self._ocr_fell_back("live", name, error)
            return self._live_ocr, read(self._live_ocr)

    def _warm_live_ocr(self, warm: list) -> None:
        """On the Live OCR thread: start its own engine with a blank image, then wake each waiting prepare."""
        try:
            name, ocr = self._live_reader()
            try:
                ocr.recognize(_BLANK)
            except Exception as failure:
                if ocr is self._live_ocr:
                    raise
                self._live_engines[name] = None
                self._ocr_fell_back("live", name, failure)
                self._live_ocr.recognize(_BLANK)
            error = None
        except Exception as e:
            traceback.print_exc()
            error = e
        for done, result in warm:
            result.append(error)
            done.set()

    def _prepare_live_ocr(self) -> None:
        """Worker thread: ask the Live OCR thread to warm its engine (never used from here) and wait a while."""
        done, result = threading.Event(), []
        with self._ocr_cv:
            if self._closed.is_set():
                return
            self._ocr_warm.append((done, result))
            self._ocr_cv.notify_all()
        deadline = time.monotonic() + LIVE_OCR_WARM_UP_S  # still busy after that: it warms soon anyway
        while not done.wait(0.1) and not self._closed.is_set() and time.monotonic() < deadline:
            pass
        if result and result[0] is not None:
            raise result[0]

    def _prepare(self, job: Job) -> None:
        """Load the game's translator and the mode's OCR now, telling the user each step."""
        from app import loading

        mode = (job.payload or {}).get("mode", "live")
        self.stage.emit(loading.MODEL)
        self._select_translator(mode)  # no game yet: keeps (and warms) the active translator
        warm_up = getattr(self._pipeline.translator, "warm_up", None)  # an online client has none: no download
        if callable(warm_up):
            warm_up()
        self.stage.emit(loading.OCR)
        if mode == "live":
            self._prepare_live_ocr()
        else:
            self._recognize_once(_BLANK)
        self.stage.emit(loading.READY)
        self.prepared.emit(mode)
        self.job_done.emit(job.id, [])

    def _use_ocr(self, name: str) -> None:
        """The game's OCR engine for one-shot translations; falls back to the default if it cannot load."""
        self._ocr_name = name
        if name in ("auto", "windows", None):
            self._pipeline.ocr = self._fast_ocr
            return
        if name not in self._engines:
            from app.ocr import engines

            try:
                self._engines[name] = engines.create(name)
            except Exception as error:
                self._ocr_failed(error)
        self._pipeline.ocr = self._engines[name] or self._fast_ocr
        if hasattr(self._pipeline.ocr, "upscale"):
            self._pipeline.ocr.upscale = getattr(self._fast_ocr, "upscale", 1.0)

    def _ocr_failed(self, error: Exception) -> None:
        self._engines[self._ocr_name] = None
        self._pipeline.ocr = self._fast_ocr
        self._ocr_fell_back("one_shot", self._ocr_name, error)

    def _ocr_fell_back(self, mode: str, name: str, error: Exception) -> None:
        """Any thread: an OCR engine could not load or read; tell the user once per (mode, engine)."""
        from app.ocr import engines

        label = next((engine.label for engine in engines.WINDOWS if engine.name == name), name)
        if self._report_fallback(mode, label, WINDOWS_OCR, str(error) or type(error).__name__):
            self.notice.emit(f"{label} không dùng được ({error}); dùng Windows OCR.")

    def _forget_fallbacks(self) -> None:
        """A new game / new settings: the user may have fixed the cause, so a fallback is reported again."""
        self._fell_back.clear()
        self._translator_fallback, self._works_reported = None, False

    def _report_fallback(self, mode: str, wanted: str, got: str, reason: str) -> bool:
        """An OCR engine: once per (mode, engine)."""
        key = (mode, wanted, got)
        if key in self._fell_back:
            return False
        self._fell_back.add(key)
        self.fallback.emit(mode, wanted, got, reason)
        return True

    def _translator_fell_back(self, mode: str, wanted: str, got: str, reason: str) -> None:
        """The game's translator: the same for both modes, told again when the reason changes."""
        if self._translator_fallback != (wanted, got, reason):
            self._translator_fallback, self._works_reported = (wanted, got, reason), False
            self.fallback.emit(mode, wanted, got, reason)

    def _report_used(self, mode: str, *, ocr: str = "", translator: str = "") -> None:
        self._used_ocr[mode] = ocr or self._used_ocr[mode]
        self.used.emit(mode, self._used_ocr[mode], translator)

    @staticmethod
    def _ocr_label(ocr) -> str:
        from app.ocr.engines import actual_label

        return actual_label(ocr)

    def _report_translator(self, mode: str, provider: str | None) -> str:
        """The label of what translated `mode`'s last batch: a cloud translator that failed (spec §5 "cloud lỗi →
        model trên máy") used its local model, and that is reported as a fallback."""
        label = self._translator_label(provider)
        translator = self._pipeline.translator
        why = getattr(translator, "fallback_reason", "")
        if why:
            local = getattr(getattr(translator, "local", None), "model_id", "") or label
            self._translator_fell_back(mode, label, local, why)
            return local
        replaced = self._translator_fallback is not None and self._translator_fallback[0] != label  # e.g. no key
        if getattr(translator, "answered", True) and not self._works_reported and not replaced:
            self._translator_fallback, self._works_reported = None, True  # the next failure is news
            self.translator_works.emit(label)
        return label

    def _translator_label(self, provider: str | None) -> str:
        translator = self._pipeline.translator
        if any(translator is local for local in self._locals.values()):
            return getattr(translator, "model_id", "")
        from app.translate import providers, remote

        name = provider if provider not in (None, "local") else getattr(translator, "engine", "")
        return providers.NAMES.get(name) or remote.NAMES.get(name) or getattr(translator, "model_id", "")

    def _recognize_once(self, image, desktop=False):
        try:
            return _recognize(self._pipeline.ocr, image, desktop)
        except Exception as error:
            if self._pipeline.ocr is self._fast_ocr:
                raise
            self._ocr_failed(error)
            return _recognize(self._fast_ocr, image, desktop)

    def _use_remote(self, engine: str, llm: dict, game: str | None, local) -> str:
        """Translate with a remote LLM, and with `local` whenever it cannot. Returns why only `local` can be used
        now, "" when the LLM is ready."""
        from app.translate import remote

        try:
            return self._switch_remote(engine, llm, game, local)
        except Exception:  # e.g. a package missing from the build: never block the game, never show the error
            traceback.print_exc()
            self._pipeline.translator = local
            self.notice.emit(f"Không bật được {remote.NAMES[engine]} — dùng model trên máy.")
            return CANNOT_START

    def _switch_remote(self, engine: str, llm: dict, game: str | None, local) -> str:
        import hashlib
        from pathlib import Path

        from app.secrets import KeyStore
        from app.translate import remote
        from app.translate.context_store import ContextStore
        from app.translate.llm import LlmTranslator
        from app.usage import Usage

        data_dir = Path(llm.get("data_dir") or ".")
        key = KeyStore(data_dir).get(engine)
        if not key:
            self._pipeline.translator = local
            if engine not in self._no_key_noticed:
                self._no_key_noticed.add(engine)
                self.notice.emit(f"Chưa nhập key cho {remote.NAMES[engine]} — dùng model trên máy.")
            return NO_KEY
        self._no_key_noticed.discard(engine)
        model, url = llm.get("model", ""), llm.get("url", "")
        limit = int(llm.get("daily_limit") or 50000)
        cache_key = (engine, model, url, hashlib.sha256(key.encode()).hexdigest(), limit, str(data_dir), id(local))
        tr = self._translators.get(cache_key)
        if tr is None:
            tr = LlmTranslator(engine, remote.make_client(engine, key, model=model, url=url), local,
                               Usage(data_dir), limit, self.notice.emit, contexts=ContextStore(data_dir))
            self._translators[cache_key] = tr
        tr.set_game(game, str(llm.get("notes") or ""), self._pipeline.examples())
        self._pipeline.translator = tr
        return ""

    def _set_game(self, game: dict) -> None:
        """Everything of the game before is gone first: a glossary that cannot be read must not leave its translator
        (the text would still be sent), glossary or corrections in use. This game then runs without a glossary."""
        from pathlib import Path

        from app.glossary import Glossary

        self._forget_fallbacks()
        for translator in self._translators.values():
            if hasattr(translator, "unblock"):  # an online LLM the server refused for its key
                translator.unblock()
        for key, translator in self._translators.items():
            if key[0] == "offline" and key[1] in HY_MT and key[1] != game.get("provider"):
                translator.close()  # its memory back; chosen again, it starts again
        self._game = game
        self._subtitles = game.get("subtitles")  # app.subtitles.Index of the game, or None
        overrides = game.get("overrides", {})
        self._pipeline.set_game(game.get("game"), Glossary([]), overrides)
        ocr_modes = game.get("ocr_modes") or {"one_shot": game.get("ocr", "auto"), "live": "auto"}
        self._ocr_modes = {mode: ocr_modes.get(mode, "auto") for mode in MODES}
        self._use_ocr(self._ocr_modes["one_shot"])
        glossary = Glossary.load(*(Path(g) for g in game.get("glossaries", [])))
        self._pipeline.set_game(game.get("game"), glossary, overrides)

    def _run(self, job: Job) -> None:
        self.job_started.emit(job.id)
        provider, segments = None, []
        try:
            if job.mode == "correct":
                game = job.payload.get("game") or self._pipeline.game
                for src, machine, fixed in job.payload.get("corrections", []):
                    self._pipeline.correct(src, machine, fixed, game)
                if game == self._pipeline.game:  # another one gets them with its next set_game
                    for src, target in job.payload.get("terms", []):
                        self._pipeline.glossary.add_entry(src, target)
                self.job_done.emit(job.id, [])
                return
            if job.mode == "prepare":
                self._prepare(job)
                return
            if job.mode == "set_game":
                self._set_game(job.payload)
                self.job_done.emit(job.id, [])
                return
            if job.mode == "live_ocr":
                per_region = [_paragraphs(_recognize(self._fast_ocr, img, job.desktop), job.desktop)
                              if img is not None else None
                              for img in job.images or []]  # None: that region could not be captured
                self.ocr_done.emit(job.id, per_region)
                return
            provider = self._select_translator("live" if job.mode == "live_translate" else "one_shot")
            if hasattr(self._pipeline.translator, "timeout_s"):
                self._pipeline.translator.timeout_s = 2.5 if job.mode == "live_translate" else 6.0
            if hasattr(self._pipeline.translator, "before_request"):  # an online one
                self._pipeline.translator.before_request = lambda game=self._game: self._check_wanted(job, game)
            if hasattr(self._pipeline.translator, "live"):
                self._pipeline.translator.live = job.mode == "live_translate"
            if job.mode == "live_translate":
                groups = job.paragraphs or []
                flat = [p for ps in groups for p in ps]
                sizes = [len(ps) for ps in groups]

                def regroup(segs):
                    out, i = [], 0
                    for n in sizes:
                        out.append(segs[i:i + n])
                        i += n
                    return out

                last, reported = [[] for _ in groups], False
                translations = iter(self._pipeline.iter_sentences(flat, speaker=(job.payload or {}).get("speaker")))
                while True:
                    if provider in HY_MT and (self._closed.is_set() or not self._live_wanted(job, provider)):
                        self.job_failed.emit(job.id, SUPERSEDED)
                        return
                    segs = next(translations, None)
                    if segs is None:
                        break
                    last = regroup(segs)
                    if any(last) and not reported:  # before the first sentence is shown (and goes to the history)
                        reported = True
                        self._report_used("live", translator=self._report_translator("live", provider))
                    self.partial.emit(job.id, last)
                if provider and any(last):
                    self.provider_used.emit(job.id, provider)
                self.job_done.emit(job.id, last)
                return
            lines = self._recognize_once(job.image, job.desktop)
            self.ocr_used.emit(job.id, self._ocr_label(self._pipeline.ocr))
            paragraphs = _paragraphs(lines, job.desktop)
            from app.subtitles import prebuilt_segments

            prebuilt = prebuilt_segments(self._subtitles, paragraphs)
            if prebuilt is not None:  # phụ đề dịch sẵn: the passage's own Vietnamese, no translator
                for seg in prebuilt if job.mode == "fullscreen" else ():
                    self.segment.emit(job.id, seg)
                self._report_used("one_shot", ocr=self._ocr_label(self._pipeline.ocr))
                self.job_done.emit(job.id, prebuilt)
                return
            if provider in HY_MT and (job.desktop or job.mode == "region"):  # seconds for each sentence
                for segments in self._pipeline.iter_sentences(paragraphs):
                    ready = [s for s in segments if s.sentences]
                    if ready:
                        self.so_far.emit(job.id, ready)
            elif job.desktop:
                for start in range(0, len(paragraphs), 12):
                    segments.extend(self._pipeline.translate_paragraphs(paragraphs[start:start + 12]))
            elif job.mode == "fullscreen":
                for seg in self._pipeline.iter_segments(paragraphs):
                    segments.append(seg)
                    self.segment.emit(job.id, seg)
            else:
                segments = self._pipeline.translate_paragraphs(paragraphs)
        except Withdrawn:
            self.job_failed.emit(job.id, SUPERSEDED)
            return
        except ProviderError as error:
            self._report_shown(job, provider, segments)
            if provider in HY_MT and job.mode == "live_translate" and (not job.live_active or job.live_active()):
                self.notice.emit(str(error))
            self.job_failed.emit(job.id, str(error))
            return
        except Exception as e:
            traceback.print_exc()
            self._report_shown(job, provider, segments)
            self.job_failed.emit(job.id, str(e) or type(e).__name__)
            return
        if provider and segments:
            self.provider_used.emit(job.id, provider)
        self._report_one_shot(provider, segments)
        self.job_done.emit(job.id, segments)

    def _report_one_shot(self, provider: str | None, segments: list) -> None:
        if segments:
            self._report_used("one_shot", ocr=self._ocr_label(self._pipeline.ocr),
                              translator=self._report_translator("one_shot", provider))

    def _report_shown(self, job: Job, provider: str | None, segments: list) -> None:
        """A screen that failed half way: the paragraphs already shown go to the history with their translator."""
        if job.mode == "fullscreen" and not job.desktop:
            self._report_one_shot(provider, segments)

    def _select_translator(self, mode: str) -> str | None:
        """The translator of the current game (the same for every mode; `mode` only names the job in a report)."""
        game = self._game
        if game is None:
            return None
        from pathlib import Path
        from app.process_lifecycle import HelperProcesses
        from app.translate import providers

        provider = game.get("provider") or "local"
        local = self._local_for(mode, game.get("local_model") or "")
        if provider in providers.NEW:
            data_dir = Path(game["data_dir"])
            cache_key = ("offline", provider, data_dir)
            # Read Google credentials on each job so the Settings page can replace or remove them.
            translator = self._translators.get(cache_key) if provider in providers.ON_DEVICE else None
            if translator is None:
                if self.helpers is None:
                    self.helpers = HelperProcesses()
                translator = providers.construct(provider, data_dir, self.helpers)
                if provider in providers.ON_DEVICE:
                    self._translators[cache_key] = translator
            self._pipeline.translator = translator
        elif provider != "local" and provider in providers.NAMES:
            reason = self._use_remote(provider, game.get("llm") or {}, game.get("game"), local)
            if reason:
                self._translator_fell_back(mode, providers.NAMES[provider], getattr(local, "model_id", ""), reason)
                return "local"
        else:
            self._pipeline.translator = local
            return "local"
        return provider

    def _local_for(self, mode: str, model_id: str):
        """That Marian model ("" = the app's default), loaded once; the default if it cannot be made."""
        if not model_id or model_id in self._locals:
            return self._locals.get(model_id, self._local)
        if self.local_factory is None:
            return self._local
        try:
            translator = self.local_factory(model_id)
        except Exception:
            traceback.print_exc()
            self._translator_fell_back(mode, model_id, getattr(self._local, "model_id", ""), "không nạp được")
            return self._local
        self._locals[model_id] = translator
        return translator


def start_worker(
    factory: PipelineFactory, connect: Callable[[TranslationWorker], None] | None = None
) -> tuple[QThread, TranslationWorker]:
    """Create the worker thread. All signal connections must be made in `connect`, before the
    thread starts: connecting/disconnecting while the worker emits crashes PySide6 (seen in tests)."""
    thread = QThread()
    worker = TranslationWorker(factory)
    worker.moveToThread(thread)
    if connect is not None:
        connect(worker)
    thread.started.connect(worker.start)
    thread.start()
    return thread, worker
