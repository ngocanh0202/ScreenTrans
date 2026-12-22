"""OCR -> postprocess -> cache -> glossary -> translator -> segments."""
import time
from dataclasses import dataclass
from typing import Iterator, Literal

from PIL import Image

from app.cache import TranslationCache, normalize
from app.datalog import CorrectionLogger, PairLogger
from app.glossary import Glossary, ProperNounTracker
from app.ocr.base import OcrEngine
from app.text.postprocess import Paragraph, postprocess
from app.translate.base import Translator


@dataclass
class Segment:
    kind: Literal["name", "text"]
    source: str
    translation: str | None
    box: tuple[float, float, float, float]  # left, top, right, bottom
    angle: float = 0.0  # tilted text: the box is in the frame rotated by -angle (ocr/deskew.py)
    line_height: float = 0.0
    line_pitch: float = 0.0  # distance between source rows (0: one row); the translation follows these rows


@dataclass
class PipelineResult:
    segments: list[Segment]
    timings_ms: dict[str, float]


def collapse_repeats(text: str) -> str:
    """A model stuck in a loop ("may may may may"): a word repeated 3+ times in a row is kept once
    (Vietnamese doubles such as "từ từ" stay)."""
    words = text.split(" ")
    out: list[str] = []
    i = 0
    while i < len(words):
        j = i
        while j + 1 < len(words) and words[j + 1].lower() == words[i].lower() and words[i]:
            j += 1
        out.extend(words[i:j + 1] if j - i < 2 else [words[i]])
        i = j + 1
    return " ".join(out)


JUNK_MARKS = "#*_~|"


def clean_output(source: str, text: str) -> str:
    """Strip marks the model invented around a translation ("# Chuyển lên #", "**...**") when the
    source has none of them; then collapse looping words."""
    if not any(c in source for c in JUNK_MARKS):
        text = text.strip().strip(JUNK_MARKS + " ").strip()
    return collapse_repeats(text)


class Pipeline:
    """Use one instance from a single worker thread (glossary/tracker/cache state is not locked)."""

    def __init__(
        self,
        ocr: OcrEngine,
        translator: Translator,
        glossary: Glossary,
        cache: TranslationCache,
        tracker: ProperNounTracker | None = None,
        pair_logger: PairLogger | None = None,
        game: str | None = None,
        model_version: str = "0",
        overrides: dict[str, str] | None = None,
        corrections: CorrectionLogger | None = None,
        auto_overrides: dict[str, str] | None = None,
        encounters=None,   # app.analysis.encounters.EncounterLog: every shown line, for the analyser
        speakers=None,     # app.analysis.speakers.SpeakerBook: the game's learned speaker names
    ):
        self.ocr = ocr
        self.translator = translator
        self.glossary = glossary
        self.cache = cache
        self.tracker = tracker
        self.pair_logger = pair_logger
        self.game = game
        self.model_version = model_version
        self.overrides: dict[str, str] = {normalize(k): v for k, v in (overrides or {}).items()}
        self.corrections = corrections
        self.auto_overrides: dict[str, str] = {normalize(k): v for k, v in (auto_overrides or {}).items()}
        self.encounters = encounters
        self.speakers = speakers

    @property
    def cache_ns(self) -> str:
        """Cache key prefix: a new model version or glossary edit must not reuse old translations."""
        version = getattr(self.translator, "model_version", None)
        if version is not None:
            if getattr(self.translator, "legacy_cache_namespace", False):
                return f"{self.translator.model_id}@{version}#{self.glossary.digest()}"
            return f"{self.translator.model_id}@{version}:en-vi#{self.glossary.digest()}"
        return self._ns(self.translator.model_id)

    def _ns(self, model_id: str) -> str:
        return f"{model_id}@{self.model_version}#{self.glossary.digest()}"

    EXAMPLES = 5

    def examples(self) -> list[tuple[str, str]]:
        """The user's latest corrections (source, fix), for a remote LLM to follow."""
        return list(self.overrides.items())[-self.EXAMPLES:]

    def set_game(self, game: str | None, glossary: Glossary, overrides: dict[str, str],
                 auto_overrides: dict[str, str] | None = None) -> None:
        self.game, self.glossary = game, glossary
        self.overrides = {normalize(k): v for k, v in overrides.items()}
        self.auto_overrides = {normalize(k): v for k, v in (auto_overrides or {}).items()}

    def known_speakers(self) -> frozenset[str]:
        """The game's speaker names (a snapshot: safe to read from the Live OCR thread)."""
        book = self.speakers
        return book.known() if book is not None else frozenset()

    def _seen(self, paragraphs: list[Paragraph], speaker: str | None = None) -> None:
        """Shown lines go to the encounter log (with the speaker) and teach the speaker list."""
        if self.speakers is not None:
            seen = list(paragraphs)
            if speaker and not any(p.kind == "name" for p in paragraphs):  # Live: the name came beside the text
                seen.append(Paragraph("name", speaker, [], 0, 0, 0, 0))
            self.speakers.observe(seen)
            self.speakers.save()
        if self.encounters is not None:
            names = [p.text for p in paragraphs if p.kind == "name"]
            who = speaker if speaker is not None else (names[0] if len(names) == 1 else None)
            self.encounters.log(self.game, [s for p in paragraphs if p.kind == "text" for s in p.sentences], who)

    def correct(self, source: str, machine: str, corrected: str) -> None:
        """The user fixed a translation: use it from now on (before cache and model), and log it."""
        key = normalize(source)
        self.overrides.pop(key, None)  # newest last
        self.overrides[key] = corrected
        set_examples = getattr(self.translator, "set_examples", None)
        if set_examples is not None:
            set_examples(self.examples())
        if self.corrections is not None:
            self.corrections.log(self.game, self.translator.model_id, source, machine, corrected)

    def run(self, img: Image.Image) -> PipelineResult:
        t0 = time.perf_counter()
        lines = self.ocr.recognize(img)
        t1 = time.perf_counter()
        paragraphs = postprocess(lines, self.known_speakers())
        t2 = time.perf_counter()
        segments = self.translate_paragraphs(paragraphs)
        t3 = time.perf_counter()
        ms = lambda a, b: (b - a) * 1000  # noqa: E731
        return PipelineResult(
            segments,
            {"ocr": ms(t0, t1), "postprocess": ms(t1, t2), "translate": ms(t2, t3), "total": ms(t0, t3)},
        )

    def _translate_sentences(self, sentences: list[str], remote_ok: bool = True,
                             fallback: bool = True) -> dict[str, str] | None:
        """remote_ok False: the local model only (a remote engine is down). fallback False: None instead of
        translating locally when the remote engine fails (the caller falls back sentence by sentence)."""
        model = self.translator.model_id
        ns = self.cache_ns
        done: dict[str, str] = {}
        todo: list[str] = []
        for s in dict.fromkeys(sentences):  # unique, in order
            fixed = self.overrides.get(normalize(s))
            if fixed is None:  # then a context translation the user approved in the analyser
                fixed = self.auto_overrides.get(normalize(s))
            if fixed is not None:  # the user's own translation wins over cache and model
                done[s] = fixed
                continue
            hit = self.cache.get(ns, s)
            if hit is not None:
                done[s] = hit
            else:
                todo.append(s)
        if not todo:
            return done
        if getattr(self.translator, "send_plain_text", False):
            outputs = self.translator.translate(todo)
            for source, output in zip(todo, outputs, strict=True):
                done[source] = clean_output(source, output)
                self.cache.put(ns, source, done[source])
            return done
        remote = getattr(self.translator, "translate_ctx", None)
        if remote is not None:  # a remote LLM: glossary terms go in the prompt, no placeholders
            outputs = remote(todo, self.glossary.terms_in(todo)) if remote_ok else None
            if outputs is None and not fallback:
                return None
            if outputs is not None:
                for s, out in zip(todo, outputs):
                    done[s] = clean_output(s, out)
                    self.cache.put(ns, s, done[s])
                    if self.pair_logger is not None:
                        self.pair_logger.log(s, done[s], model, self.game)
                return done
            # unavailable right now: the local model, cached under its own name (never the remote one)
            local = self.translator.local
            local_ns = self._ns(local.model_id)
            rest = []
            for s in todo:
                hit = self.cache.get(local_ns, s)
                if hit is not None:
                    done[s] = hit
                else:
                    rest.append(s)
            if rest:
                done.update(self._translate_local(rest, local, local_ns))
            return done
        done.update(self._translate_local(todo, self.translator, ns))
        return done

    def _translate_local(self, todo: list[str], translator: Translator, ns: str | None) -> dict[str, str]:
        """Translate with a local model, glossary terms protected by placeholders; cache under `ns` (None: not)."""
        model = translator.model_id
        done: dict[str, str] = {}
        protected = [self.glossary.protect(s) for s in todo]
        outputs = translator.translate([p for p, _ in protected])
        retry: list[str] = []
        for s, (_, values), out in zip(todo, protected, outputs):
            restored = self.glossary.restore(out, values) if values else out
            restored = clean_output(s, restored) if restored is not None else None
            if restored is None:
                retry.append(s)
            else:
                done[s] = restored
        if retry:  # the model damaged a placeholder: translate those without glossary protection
            for s, out in zip(retry, translator.translate(retry)):
                done[s] = out
        for s in todo:
            if s not in retry and ns is not None:  # the no-glossary fallback is a degraded result: do not remember it
                self.cache.put(ns, s, done[s])
            if self.pair_logger is not None:
                self.pair_logger.log(s, done[s], model, self.game)
        return done

    def _speaker(self, paragraphs: list[Paragraph], only_one: bool = False) -> None:
        """Tell a remote LLM who is talking (the name line of the dialogue box), if anyone."""
        set_speaker = getattr(self.translator, "set_speaker", None)
        if set_speaker is not None:
            names = [p.text for p in paragraphs if p.kind == "name"]
            set_speaker(names[0] if names and (len(names) == 1 or not only_one) else None)

    def _observe(self, sentences: list[str]) -> None:
        if self.tracker is not None:
            for s in sentences:
                for term in self.tracker.observe(s):
                    self.glossary.add_keep(term)

    @staticmethod
    def _segment(p: Paragraph, translated: dict[str, str]) -> Segment:
        box = (p.left, p.top, p.right, p.bottom)
        if p.kind == "name":
            return Segment("name", p.text, None, box, p.angle, p.line_height,
                           getattr(p, "line_pitch", 0.0))
        return Segment("text", p.text, " ".join(translated[s] for s in p.sentences), box, p.angle, p.line_height,
                           getattr(p, "line_pitch", 0.0))

    def translate_paragraphs(self, paragraphs: list[Paragraph]) -> list[Segment]:
        """One translator batch for every sentence (one-shot region mode)."""
        sentences = [s for p in paragraphs if p.kind == "text" for s in p.sentences]
        self._observe(sentences)
        self._seen(paragraphs)
        self._speaker(paragraphs)
        translated = self._translate_sentences(sentences) if sentences else {}
        return [self._segment(p, translated) for p in paragraphs]

    def iter_sentences(self, paragraphs: list[Paragraph], speaker: str | None = None) -> Iterator[list[Segment]]:
        """Live: after each translated sentence yield all segments; untranslated sentences show "…"."""
        self._observe([s for p in paragraphs if p.kind == "text" for s in p.sentences])
        self._seen(paragraphs, speaker)
        if speaker is not None and getattr(self.translator, "set_speaker", None) is not None:
            self.translator.set_speaker(speaker)  # Live sends text blocks only: the name line comes with the job
        else:
            self._speaker(paragraphs)
        order = list(dict.fromkeys(s for p in paragraphs if p.kind == "text" for s in p.sentences))
        done: dict[str, str] = {}

        def snapshot() -> list[Segment]:
            out = []
            for p in paragraphs:
                box = (p.left, p.top, p.right, p.bottom)
                if p.kind == "name":
                    out.append(Segment("name", p.text, None, box, p.angle, p.line_height,
                           getattr(p, "line_pitch", 0.0)))
                else:
                    out.append(Segment("text", p.text, " ".join(done.get(s, "…") for s in p.sentences),
                                       box, p.angle, p.line_height,
                           getattr(p, "line_pitch", 0.0)))
            return out

        if not order:
            yield snapshot()
            return
        remote_ok = True
        if getattr(self.translator, "prefers_batch", False):  # one remote call, then show them one by one
            translated = self._translate_sentences(order, fallback=False) if self.translator.available() else None
            if translated is not None:
                for sentence in order:
                    done[sentence] = translated[sentence]
                    yield snapshot()
                return
            remote_ok = False  # down: the local model, still sentence by sentence
        for sentence in order:
            done.update(self._translate_sentences([sentence], remote_ok=remote_ok))
            yield snapshot()

    def iter_segments(self, paragraphs: list[Paragraph]) -> Iterator[Segment]:
        """Yield each paragraph as soon as it is translated (full-screen mode shows blocks progressively)."""
        self._observe([s for p in paragraphs if p.kind == "text" for s in p.sentences])
        self._seen(paragraphs)
        self._speaker(paragraphs, only_one=True)  # a whole screen: a speaker only when there is a single name
        for p in paragraphs:
            translated = self._translate_sentences(p.sentences) if p.kind == "text" and p.sentences else {}
            yield self._segment(p, translated)
