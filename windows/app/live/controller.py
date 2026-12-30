"""Windows Live (4b): watch the screen or regions, translations drawn over each text block, sentence by
sentence while the text is still typing (spec §5.6c).

The controller lives on the UI thread; OCR and translation run as worker jobs ("live_ocr",
"live_translate"). When to OCR: LiveMachine (shared/fixtures/live); which blocks are new / growing:
BlockTracker (live_blocks); which sentences are finished: SentenceGate (live_sentences).
"""
import time
from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import QObject, QTimer

from app.live.blocks import BlockTracker, RateLimiter
from app.live.filter import worth_translating
from app.live.machine import Action, LiveMachine, LiveParams
from app.live.mask import ignore_mask
from app.live.sentences import SentenceGate, ocr_key
from app.live.style import FONT_PER_LINE, BlockStyle, font_px_for, sample_image_style, steady_box, steady_font, style_cell
from app.live.thumb import diff, gray_thumb
from app.ocr.deskew import shifted
from app.profiles import Rel, to_px
from app.subtitles import find
from app.text.postprocess import Paragraph

Region = tuple[int, int, int, int]  # x, y, w, h in physical pixels
MOVE_SETTLE_MS = 300  # after the game window moved, wait this long without moves before reading
KEPT_FINAL_MS = 1500  # a block whose text did not change for this long has stopped typing / fading in
KNOWN_MAX = 500       # translations remembered by source sentence (shown again at once, no worker job)
TOLD_MAX = 200        # reported sentences a block remembers before it forgets those it no longer shows
SUBS = "subs"         # the block of a region showing a passage of the game's subtitles (phụ đề dịch sẵn)


@dataclass
class _BlockState:
    kind: str = "text"
    box: tuple[float, float, float, float] = (0, 0, 0, 0)
    sentences: list[str] = field(default_factory=list)   # sentences at the last OCR (SentenceGate "previous")
    done: int = 0                                         # leading sentences that are finished
    shown: dict[int, tuple[str, str]] = field(default_factory=dict)  # index -> (source, translation)
    drawn: tuple = ()
    font_px: float | None = None        # the source text's size (always used)
    colors: BlockStyle | None = None    # sampled colours ("match" style), None = white on dark
    sampled: bool = False
    stable_since: int = 0               # when its text last changed
    angle: float = 0.0                  # tilted text
    pitch: float = 0.0                  # distance between the source rows (0: one row)
    entry: int = -1                     # the subtitle passage it shows (SUBS block only)
    told: set[tuple[int, str]] = field(default_factory=set)  # (index, source) given to on_sentence
    told_passage: tuple[str, str] | None = None              # the same for the passage of the SUBS block


class LiveController(QObject):
    def __init__(
        self,
        params: LiveParams,
        capture: Callable[[int, int, int, int], object],
        submit: Callable[[object], None],
        next_id: Callable[[], int],
        notify: Callable[[str], None],
        overlay_factory: Callable[[Region], object],
        scope: str = "region",
        area_min_interval_ms: int = 1000,
        area_max_blocks: int = 30,
        clock: Callable[[], int] = lambda: int(time.monotonic() * 1000),
        use_timer: bool = True,
        on_screen: Callable[[Region], bool] = lambda r: True,
        style: str = "match",
        desktop: bool = False,
        on_sentence: Callable[[str, str, str], None] | None = None,
    ):
        super().__init__()
        self.params = params
        self._capture = capture
        self._submit = submit
        self._next_id = next_id
        self._notify = notify
        self._overlay_factory = overlay_factory
        self.scope = scope
        self._area_min_interval_ms = area_min_interval_ms
        self._area_max_blocks = area_max_blocks
        self._clock = clock
        self._use_timer = use_timer
        self._on_screen = on_screen
        self.style = style
        self.desktop = desktop
        self._on_sentence = on_sentence  # (source, translation, kind) of each finished sentence shown; must not raise
        self._ocr_images: dict[int, list] = {}  # OCR job -> region images, to sample the source colours
        self._rel: list[Rel] | None = None          # regions relative to the game window (4b)
        self._ignore_rel: list[Rel] = []
        self._frame_provider: Callable[[], tuple[int, int, int, int] | None] | None = None
        self._masks: list = []
        self._origin = (0, 0)       # top-left of the frame that `regions` are in (screen pixels)
        self._reported_paused = False
        self._hold_until = 0       # window dragged: no OCR until it stood still for MOVE_SETTLE_MS
        self._fixed: dict[str, str] = {}  # the user's corrections: a late machine translation never wins
        self._known: dict[str, str] = {}  # sentence -> translation already shown in this Live run (oldest first)
        self.running = False
        self.regions: list[Region] = []
        self.machine = LiveMachine(params)
        self.ocr_job: int | None = None
        self._ocr_final: dict[int, bool] = {}
        self._submitted_final: dict[int, bool] = {}  # every OCR job ever sent (tests / diagnostics)
        self._requests: dict[int, list[tuple[int, str, int, str]]] = {}  # translate job -> (region, key, idx, src)
        self._overlays: list = []
        self._trackers: list[BlockTracker] = []
        self._blocks: dict[tuple[int, str], _BlockState] = {}
        self._prev: list = []
        self._reported_offscreen = False
        self._limiter = RateLimiter(area_min_interval_ms)
        self._pending: bool | None = None  # an OCR to submit; True = final (text stood still)
        self.last_segments: list = []      # what is shown now, for "edit last translation"
        self.subtitles = None              # app.subtitles.Index of the game, or None: everything is translated
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self.tick(self._clock()))

    # ---- lifecycle ----------------------------------------------------------------------------
    def start(self, regions: list[Region]) -> None:
        self.stop()
        self._known.clear()  # a new run (another model / game): translate again
        self._cell_styles: dict[tuple[int, str], BlockStyle] = {}  # remembered "match" colours per region cell
        self._cell_fonts: dict[tuple[int, str], float] = {}  # remembered font size per region cell
        self.regions = list(regions)
        self.machine = LiveMachine(self.params)
        self._trackers = [BlockTracker(self._area_max_blocks) for _ in self.regions]
        self._limiter = RateLimiter(self._area_min_interval_ms)
        self._prev = [None] * len(self.regions)
        self._masks = [None] * len(self.regions)
        self._ignore_px: list = []
        self._rel, self._frame_provider, self._origin = None, None, (0, 0)
        self._overlays = [self._overlay_factory(r) for r in self.regions]
        self._reported_offscreen = False
        self.running = True
        self._pending = True  # translate what is already on screen
        self._schedule(0)

    def start_relative(self, rel: list[Rel], frame_provider: Callable[[], tuple[int, int, int, int] | None],
                       ignore: list[Rel] | None = None) -> None:
        """Regions relative (0-1) to a frame that may move: the game window's client area (or its monitor)."""
        frame = frame_provider()
        self.start([to_px(r, frame) if frame else (0, 0, 1, 1) for r in rel])
        self._rel, self._frame_provider, self._ignore_rel = list(rel), frame_provider, list(ignore or [])
        self._ignore_px = [to_px(r, frame) for r in self._ignore_rel] if frame else []
        self._reported_paused = False
        self._origin = tuple(frame[:2]) if frame else (0, 0)
        if frame is None:
            self.regions = []  # recomputed by the first tick that finds the window

    def _follow_window(self, now_ms: int = 0) -> bool:
        """Recompute regions from the game window; False while it is minimized / gone."""
        frame = self._frame_provider()
        if frame is None or frame[2] <= 0 or frame[3] <= 0:
            if not self._reported_paused:
                self._reported_paused = True
                self._clear_blocks()  # never leave translations floating over the desktop
                self.regions = []
                self._notify("Game đã thu nhỏ hoặc đóng — Live tạm dừng.")
            return False
        self._reported_paused = False
        self._origin = tuple(frame[:2])
        regions = [to_px(r, frame) for r in self._rel]
        if regions != self.regions:  # the window moved / resized: start over at the new place
            self._clear_blocks()
            for o in self._overlays:  # the window may now be on another monitor
                o.close()
            self._overlays = [self._overlay_factory(r) for r in regions]
            self._trackers = [BlockTracker(self._area_max_blocks) for _ in regions]
            self._prev = [None] * len(regions)
            self._masks = [None] * len(regions)
            self._ignore_px = [to_px(r, frame) for r in self._ignore_rel]
            self.regions = regions
            self._pending = True
            self._hold_until = now_ms + MOVE_SETTLE_MS
        return True

    def _clear_blocks(self) -> None:
        self._cell_styles = {}  # another place / scene: sample again
        self._cell_fonts = {}
        for (i, key) in list(self._blocks):
            if i < len(self._overlays):
                self._overlays[i].remove_block(key)
        self._blocks.clear()
        self._trackers = [BlockTracker(self._area_max_blocks) for _ in self._trackers]

    def stop(self) -> None:
        self.running = False
        self._timer.stop()
        for o in self._overlays:
            o.close()
        self._overlays = []
        self.ocr_job = None
        self._ocr_final.clear()
        self._ocr_images.clear()
        self._requests.clear()
        self._blocks.clear()
        self._pending = None
        self._prev = []  # small, but still pictures of the game
        self.last_segments = []

    def owns(self, job_id: int) -> bool:
        return job_id == self.ocr_job or job_id in self._ocr_final or job_id in self._requests

    @property
    def translate_job(self) -> int | None:
        """Newest translation job still running (None when idle)."""
        return max(self._requests) if self._requests else None

    def _schedule(self, delay_ms: int) -> None:
        if self._use_timer and self.running:
            self._timer.start(delay_ms)

    # ---- frames ---------------------------------------------------------------------------------
    def tick(self, now_ms: int) -> None:
        if not self.running:
            return
        try:
            self._tick(now_ms)
        except Exception:  # never let one bad frame stop Live: the single-shot timer must be re-armed
            import traceback

            traceback.print_exc()
            self._schedule(self.params.interval_ms)

    def _tick(self, now_ms: int) -> None:
        if self._frame_provider is not None and not self._follow_window(now_ms):
            self._schedule(self.params.interval_ms)
            return
        images = []
        worst = 0.0
        for i, (x, y, w, h) in enumerate(self.regions):
            if not self._on_screen((x, y, w, h)):
                if not self._reported_offscreen:
                    self._reported_offscreen = True
                    self._notify("Vùng Live nằm ngoài màn hình — chọn lại vùng Live.")
                images.append(None)
                continue
            try:
                img = self._capture(x, y, w, h)
            except Exception:  # monitor unplugged / region off screen: skip it, report once
                if not self._reported_offscreen:
                    self._reported_offscreen = True
                    self._notify("Vùng Live nằm ngoài màn hình — chọn lại vùng Live.")
                images.append(None)
                continue
            images.append(img)
            thumb = gray_thumb(img)
            mask = None
            if self._ignore_rel:
                if self._masks[i] is None or self._masks[i].shape != thumb.shape:
                    self._masks[i] = ignore_mask((x, y, w, h), self._ignore_px, thumb.shape[1], thumb.shape[0])
                mask = self._masks[i]
            if self._prev[i] is not None:
                worst = max(worst, diff(self._prev[i], thumb, mask))
            self._prev[i] = thumb
        action = self.machine.on_frame(now_ms, worst)
        if action is Action.OCR:
            self._pending = self.machine.final or bool(self._pending)
            if not self.machine.final:
                self.machine.rearm(now_ms)  # max_wait: a final read must still follow when it gets still
        elif action is Action.PARTIAL and self.ocr_job is None and self._pending is None:
            self._pending = False
        if self._pending is not None and now_ms >= self._hold_until and any(img is not None for img in images):
            if self.scope != "screen" or self._limiter.allow(now_ms):
                from app.gui.worker import Job

                job_id = self._next_id()
                self._ocr_final[job_id] = self._pending
                self._submitted_final[job_id] = self._pending
                self._ocr_images[job_id] = images
                self.ocr_job, self._pending = job_id, None
                self._submit(Job(job_id, "live_ocr", None, (0, 0), images=images, desktop=self.desktop))
        self._schedule(self.machine.next_delay_ms())

    # ---- worker results -------------------------------------------------------------------------
    def on_ocr_done(self, job_id: int, paragraphs_per_region: list) -> None:
        final = self._ocr_final.pop(job_id, None)
        images = self._ocr_images.pop(job_id, None) or []
        if not self.running or final is None:
            return
        if job_id == self.ocr_job:
            self.ocr_job = None
        request: list[tuple[int, str, int, str]] = []
        for i, paragraphs in enumerate(paragraphs_per_region[: len(self.regions)]):
            if paragraphs is None:
                continue
            seen = paragraphs if self.desktop else [p for p in paragraphs if worth_translating(p)]
            found = find(self.subtitles, seen)
            if found is not None:  # a passage of the subtitles: drawn as it is, nothing to translate
                self._show_subtitle(i, found, images[i] if i < len(images) else None)
                continue
            self._drop_subtitle(i)
            d = self._trackers[i].update(seen)
            carry: dict[str, str] = {}  # translations of blocks that only got a new key (moved / re-read)
            told: set[str] = set()  # those of them already reported
            for b in d.removed:
                old = self._blocks.pop((i, b.key), None)
                if old is not None:
                    carry.update({src: vi for src, vi in old.shown.values()})
                    told.update(src for k, (src, _) in old.shown.items() if (k, src) in old.told)
                self._overlays[i].remove_block(b.key)
            now = self._clock()
            # same text for KEPT_FINAL_MS: stopped typing, even while the screen animates (and not just faded in)
            kept = {b.key for b in d.kept
                    if (st := self._blocks.get((i, b.key))) is not None and now - st.stable_since >= KEPT_FINAL_MS}
            for b in d.added + d.grown + d.kept:
                self._style_block(i, b.key, b.paragraph, images[i] if i < len(images) else None)
                # a block read twice with the same text has stopped typing, even while the screen animates
                request += self._update_block(i, b.key, b.paragraph, final or b.key in kept, carry, told)
        self._request(request)

    def _show_subtitle(self, i: int, found, image) -> None:
        """The region shows a passage of the subtitles: one block over its text, in place of machine translations.
        The tracker starts over, so the blocks are translated again when the text is no longer in the file."""
        for key in [k for (j, k) in self._blocks if j == i and k != SUBS]:
            del self._blocks[(i, key)]
            self._overlays[i].remove_block(key)
        self._trackers[i] = BlockTracker(self._area_max_blocks)
        p = Paragraph("text", found.source, [], *found.box, found.line_height, found.angle, found.line_pitch)
        self._style_block(i, SUBS, p, image)
        st = self._blocks[(i, SUBS)]
        st.kind = "subs"
        # another passage gets its own box (steady_box only grows: a short one would keep a tall box)
        st.box = found.box if self.desktop or st.entry != found.match.entry else steady_box(st.box, found.box)
        st.entry = found.match.entry
        st.angle = found.angle
        st.pitch = steady_font(st.pitch or None, found.line_pitch or None) or 0.0
        st.sentences, st.done = [found.match.text], 1
        self._draw(i, SUBS)
        entry = self.subtitles.file.entries[found.match.entry]
        passage = (entry.en, entry.vi)  # the texts, not the entry number: another file may be attached meanwhile
        if self._on_sentence is not None and st.told_passage != passage:
            st.told_passage = passage
            self._on_sentence(*passage, "subtitle")

    def _drop_subtitle(self, i: int) -> None:
        if self._blocks.pop((i, SUBS), None) is not None:
            self._overlays[i].remove_block(SUBS)

    @property
    def _inflight(self) -> set[tuple[int, str, int, str]]:
        """Sentences some live translate job still carries (a sentence may be in two jobs at once)."""
        return {item for items in self._requests.values() for item in items}

    def _request(self, request: list) -> None:
        if not request:
            return
        from app.gui.worker import Job

        request = sorted(request, key=lambda item: item[0])  # region order = the worker's flattened order
        tr_id = self._next_id()
        self._requests[tr_id] = request
        groups: list[list[Paragraph]] = [[] for _ in self.regions]
        for i, key, _, src in request:
            st = self._blocks[(i, key)]
            groups[i].append(Paragraph("text", src, [src], *st.box))
        self._submit(Job(tr_id, "live_translate", None, (0, 0), paragraphs=groups,
                         payload={"speaker": self._speaker_for(request[0])},
                         live_active=lambda: self.running and self._requests.get(tr_id) is request,
                         on_screen=lambda: self._still_wanted(tr_id, request)))

    def _still_wanted(self, tr_id: int, request: list) -> bool:
        """Any thread. No: another job waits and none of these sentences is on the screen. A block that is still there
        counts, also when it was read a little differently: else a flickering read would never be translated."""
        if max(list(self._requests), default=tr_id) <= tr_id:
            return True
        texts = {src for *_, src in request}
        return any((i, key) in self._blocks for i, key, *_ in request) \
            or any(texts.intersection(st.sentences) for st in list(self._blocks.values()))

    def _speaker_for(self, item: tuple) -> str | None:
        """The name line of the dialogue box: the nearest name block above the first text block of the request
        (or the only name in its region). A remote LLM gets it as the speaker."""
        i, key = item[0], item[1]
        top = self._blocks[(i, key)].box[1]
        names = [(st.box, st.sentences[0]) for (j, _), st in self._blocks.items()
                 if j == i and st.kind == "name" and st.sentences]
        above = [n for n in names if n[0][3] <= top + 5]
        pick = max(above, key=lambda n: n[0][3]) if above else (names[0] if len(names) == 1 else None)
        return pick[1] if pick else None

    def _missing(self) -> list:
        """Finished sentences that are neither shown nor being translated."""
        return [(i, key, k, st.sentences[k]) for (i, key), st in self._blocks.items() if st.kind == "text"
                for k in range(st.done)
                if k not in st.shown and (i, key, k, st.sentences[k]) not in self._inflight]

    def _style_block(self, i: int, key: str, p: Paragraph, image) -> None:
        """Font size from the source line height; colours remembered per cell of the region (style_cell): every
        block of the dialogue box gets the same colours, sampled once (again only while sampling fails)."""
        st = self._blocks.setdefault((i, key), _BlockState())
        if self.desktop and self.style == "classic":
            st.font_px = font_px_for(p.line_height)
            return
        size = (image.width, image.height) if image is not None else (max(1, self.regions[i][2]), max(1, self.regions[i][3]))
        cell = (i, style_cell((p.left, p.top), size, p.kind))
        # the OCR line height depends on the letters ("Thy" vs "ace"): every line of the dialogue box keeps one size
        fonts = getattr(self, "_cell_fonts", {})
        st.font_px = steady_font(st.font_px or fonts.get(cell), font_px_for(getattr(p, "line_height", 0.0)))
        if st.font_px is not None:
            fonts[cell] = st.font_px
        if self.style == "match" and not st.sampled and image is not None:
            known = getattr(self, "_cell_styles", {}).get(cell)
            if known is not None:
                st.colors, st.sampled = known, True
                return
            st.colors = sample_image_style(image, (p.left, p.top, p.right, p.bottom), p.line_height, p.angle)
            if st.colors is not None:
                st.sampled = True
                self._cell_styles[cell] = st.colors
            else:
                st.colors = next((color for (region, _), color in reversed(self._cell_styles.items())
                                  if region == i), None)

    def _update_block(self, i: int, key: str, p: Paragraph, final: bool, carry: dict | None = None,
                      told: set[str] = frozenset()) -> list:
        st = self._blocks.setdefault((i, key), _BlockState())
        st.kind = p.kind
        box = (p.left, p.top, p.right, p.bottom)
        st.box = box if self.desktop else steady_box(st.box, box)
        st.angle = getattr(p, "angle", 0.0)
        st.pitch = steady_font(st.pitch or None, getattr(p, "line_pitch", 0.0) or None) or 0.0
        if p.kind == "name":
            st.sentences, st.done = [p.text], 1
            self._draw(i, key)
            return []
        if [ocr_key(x) for x in p.sentences] != [ocr_key(x) for x in st.sentences] or not st.sentences:
            st.stable_since = self._clock()  # a jittery read of the same text does not restart the 1.5 s
        st.done = SentenceGate.done(p.sentences, st.sentences or None, final)
        st.sentences = list(p.sentences)
        st.shown = {k: v for k, v in st.shown.items()  # a jittery read keeps its translation (no re-request)
                    if k < len(st.sentences) and ocr_key(st.sentences[k]) == ocr_key(v[0])}
        for k in range(st.done):
            src = st.sentences[k]
            if k not in st.shown and (carry and src in carry or src in self._known):
                st.shown[k] = (src, carry[src] if carry and src in carry else self._known[src])
                if src in told:
                    st.told.add((k, src))
        self._draw(i, key)
        self._report(st)
        return [(i, key, k, st.sentences[k]) for k in range(st.done)
                if k not in st.shown and (i, key, k, st.sentences[k]) not in self._inflight]

    @staticmethod
    def _text(st: _BlockState) -> str:
        """What is drawn over a block."""
        if st.kind in ("name", "subs"):
            return st.sentences[0] if st.sentences else ""
        return " ".join(st.shown[k][1] for k in range(st.done) if k in st.shown)

    def _draw(self, i: int, key: str) -> None:
        st = self._blocks.get((i, key))
        if st is None:
            return
        text = self._text(st)
        rendered = (text, st.box, st.kind, st.font_px, st.colors, st.angle, st.pitch)
        if rendered == st.drawn:
            return
        st.drawn = rendered
        if text:
            x, y = self.regions[i][0], self.regions[i][1]
            line_height = st.font_px / FONT_PER_LINE if st.font_px else 0.0
            self._overlays[i].set_block(key, text, st.box, (x, y), "text" if st.kind == "subs" else st.kind,
                                        font_px=st.font_px, colors=st.colors,
                                        angle=st.angle, line_height=line_height, line_pitch=st.pitch)
        else:
            self._overlays[i].remove_block(key)

    def _report(self, st: _BlockState) -> None:
        """Tell on_sentence about the sentences _draw shows, once per (block, index, source). Runs on every read."""
        if self._on_sentence is None or st.kind != "text":  # a name may have been read as text before
            return
        for k in range(st.done):
            if k in st.shown and (k, st.shown[k][0]) not in st.told:
                source, translation = st.shown[k]
                st.told.add((k, source))
                self._on_sentence(source, translation, "text")
        if len(st.told) > TOLD_MAX:
            st.told.intersection_update([(k, source) for k, (source, _) in st.shown.items()])

    def on_partial(self, job_id: int, segments_per_region: list) -> None:
        request = self._requests.get(job_id)
        if not self.running or request is None:
            return
        flat = [s for g in segments_per_region for s in g]
        touched = {}  # in reading order
        for (i, key, k, src), seg in zip(request, flat):
            st = self._blocks.get((i, key))
            if st is None or not seg.translation or seg.translation == "…" or k >= len(st.sentences) \
                    or st.sentences[k] != src or seg.source != src:
                continue
            st.shown[k] = (src, self._fixed.get(src, seg.translation))
            self._remember(src, st.shown[k][1])
            touched[(i, key)] = st
        for (i, key), st in touched.items():
            self._draw(i, key)
            self._report(st)
        self.last_segments = flat

    def _remember(self, source: str, translation: str) -> None:
        self._known.pop(source, None)
        self._known[source] = translation
        while len(self._known) > KNOWN_MAX:
            self._known.pop(next(iter(self._known)))

    def shown_segments(self) -> list:
        """Every translated sentence on screen now (for "edit the last translation")."""
        from app.pipeline import Segment

        out = []
        for st in self._blocks.values():
            for k in range(st.done):
                if st.kind == "text" and k in st.shown:
                    out.append(Segment("text", st.shown[k][0], st.shown[k][1], st.box))
        return out

    def preview_segments(self) -> list:
        """The blocks drawn now, one segment each, in the coordinates of the captured frame."""
        from app.pipeline import Segment

        out = []
        for (i, _), st in self._blocks.items():
            text = self._text(st)
            if not text:
                continue
            x, y = self.regions[i][0] - self._origin[0], self.regions[i][1] - self._origin[1]
            name = st.kind == "name"
            sentences = tuple(st.shown[k] for k in range(st.done) if k in st.shown) if st.kind == "text" else ()
            source = text if name else " ".join(source for source, _ in sentences)
            out.append(Segment("name" if name else "text", source, None if name else text,
                               shifted(st.box, st.angle, x, y), st.angle,
                               st.font_px / FONT_PER_LINE if st.font_px else 0.0, st.pitch, sentences))
        return out

    def apply_correction(self, source: str, corrected: str) -> None:
        """The user fixed a sentence: redraw every block showing it (and keep it over late translations)."""
        self._fixed[source] = corrected
        if source in self._known:
            self._remember(source, corrected)
        for (i, key), st in self._blocks.items():
            hit = [k for k, (src, _) in st.shown.items() if src == source]
            for k in hit:
                st.shown[k] = (source, corrected)
            if hit:
                self._draw(i, key)

    def on_job_done(self, job_id: int, segments=None) -> None:
        self._finish(job_id)

    def on_job_failed(self, job_id: int, why: str) -> None:
        if self._ocr_final.pop(job_id, None) and self.running:
            self._pending = True  # the final read was lost (superseded / failed): read again
        self._ocr_images.pop(job_id, None)
        if job_id == self.ocr_job:
            self.ocr_job = None
        was_translation = job_id in self._requests
        self._finish(job_id)
        if was_translation and why == "superseded" and self.running:
            # The screen may stay still now (the line is complete): ask again at once, not on the next OCR.
            # The job that replaced this one does not carry its sentences: send one job with both, which replaces
            # it in turn; when that one is replaced nothing is missing any more, so this never ping-pongs.
            missing = self._missing()
            if missing:
                newest = self._requests[max(self._requests)] if self._requests else []
                # the newest job's blocks may be gone since (removed, or their region now shows subtitles)
                self._request(missing + [item for item in newest
                                         if item not in missing and (item[0], item[1]) in self._blocks])

    def _finish(self, job_id: int) -> None:
        self._requests.pop(job_id, None)
