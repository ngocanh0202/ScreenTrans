package dev.screentrans.core

import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import screentrans.text.Glossary
import screentrans.text.Line
import screentrans.text.Paragraph
import screentrans.text.Pipeline
import screentrans.text.Postprocess
import screentrans.text.Segment

const val SUPERSEDED = "superseded"

/** The model bundle has a version file; copy the assets again only when it changed. */
object ModelInstall {
    fun needsCopy(installedVersion: String?, bundledVersion: String): Boolean = installedVersion != bundledVersion
}

const val ONE_SHOT = "one_shot"
const val LIVE = "live"
private val MODES = listOf(ONE_SHOT, LIVE)

/**
 * One OCR engine of the bundle: the one asked for ([wanted]), how it reads, the one that really reads now ([label])
 * and why that is another one ([reason]; e.g. PaddleOCR could not start, ML Kit reads instead).
 */
class OcrReader<I>(
    val wanted: String,
    val read: (I) -> List<Line>,
    val label: () -> String = { wanted },
    val reason: () -> String? = { null },
)

/** A game's choice for one mode: OCR engine ("auto" = the app setting), translator, on-device model ("" = default). */
data class ModeChoice(val ocr: String, val engine: String, val model: String, val llm: dev.screentrans.core.llm.LlmSettings)

/** OCR + the one Pipeline the engine thread owns. */
class EngineBundle<I>(
    val ocr: (I) -> List<Line>,
    val pipeline: Pipeline,
    val warmUp: () -> Unit = {},
    val close: () -> Unit = {},  // releases native resources (ONNX sessions, ML Kit)
    val llm: dev.screentrans.core.llm.LlmEngines? = null,  // remote LLM engines per game (Phase 5)
    val notice: String? = null,  // shown once the bundle is in use (e.g. the chosen OCR fell back to another one)
    /** The OCR engine named by a [ModeChoice] (made on first use; may be called from both dispatchers). */
    val ocrFor: ((String) -> OcrReader<I>)? = null,
    /** A downloaded on-device model by id (loaded lazily; null when it is not on the device). Engine thread only. */
    val localFor: ((String) -> Pair<screentrans.text.SentenceTranslator, String>?)? = null,
    /** The downloaded models the modes chose now (spec decision 3): the bundle may release any other. Engine thread. */
    val keepLocal: ((Set<String>) -> Unit)? = null,
)

/**
 * [regions] (region mode only): (l, t, r, b) px rects in [image]. OCR runs once on the image, each
 * line goes to the region containing its centre, and every region is postprocessed on its own.
 *
 * Live: [liveOcr] only OCRs + postprocesses [image] per region ([EngineEvent.OcrDone]);
 * [liveParagraphs] (paragraphs per region, no image) translates sentence by sentence
 * ([EngineEvent.Partial] after each sentence, then [EngineEvent.Done]).
 */
/** Jobs that change the pipeline; never superseded, run before OCR / translation jobs. */
sealed interface EngineControl {
    /** The user's corrections ([fixes]: source to corrected) and glossary terms (target null = keep). */
    data class Correct(val fixes: List<Pair<String, String>>, val terms: List<Pair<String, String?>>) : EngineControl
    /**
     * Another game: its glossary files (JSON text), the user's translations, its translation engine; [modes] (one
     * [ModeChoice] per "one_shot" / "live") overrides [engine] / [llm] and picks each mode's OCR and model.
     */
    data class SetGame(
        val glossaryJson: List<String>,
        val overrides: Map<String, String>,
        val game: String? = null,
        val engine: String = "local",
        val llm: dev.screentrans.core.llm.LlmSettings = dev.screentrans.core.llm.LlmSettings(),
        val modes: Map<String, ModeChoice> = emptyMap(),
        /** The game's subtitles (phụ đề dịch sẵn): a one-shot read showing one of their passages is not translated. */
        val subtitles: dev.screentrans.core.subtitles.SubtitleIndex? = null,
    ) : EngineControl
}

data class EngineJob<I>(
    val id: Int,
    val fullScreen: Boolean,
    val image: I?,
    val regions: List<IntArray> = emptyList(),
    val liveOcr: Boolean = false,
    val liveParagraphs: List<List<Paragraph>>? = null,
    val liveSpeaker: String? = null,  // the dialogue box's name line, for a remote LLM
    val control: EngineControl? = null,
)

sealed interface EngineState {
    data class Loading(val stage: String) : EngineState
    data object Ready : EngineState
    data class Failed(val message: String) : EngineState
}

sealed interface EngineEvent {
    data class SegmentReady(val jobId: Int, val segment: Segment) : EngineEvent
    data class Done(val jobId: Int, val segments: List<Segment>) : EngineEvent
    data class JobFailed(val jobId: Int, val why: String) : EngineEvent
    data class OcrDone(val jobId: Int, val paragraphs: List<List<Paragraph>>) : EngineEvent
    data class Partial(val jobId: Int, val segments: List<List<Segment>>) : EngineEvent
    /** Something the user should know (a remote engine fell back to the on-device model). */
    data class Notice(val message: String) : EngineEvent
    /** What [mode] really read and translated with, after one of its jobs gave a result. */
    data class Used(val mode: String, val ocr: String, val translator: String) : EngineEvent
    /** [mode] uses [used] instead of [wanted] because of [reason]; once per (mode, wanted, used). */
    data class Fallback(val mode: String, val wanted: String, val used: String, val reason: String) : EngineEvent
}

/**
 * Runs OCR + translation on one dispatcher (a single thread in the app), so the Pipeline is never
 * used concurrently. Only the newest waiting job of each kind (user / Live) is kept; older waiting ones fail with
 * [SUPERSEDED]. User jobs run first.
 * Same contract as the Windows TranslationWorker.
 */
class TranslationEngine<I>(
    private val factory: () -> EngineBundle<I>,
    private val scope: CoroutineScope,
    private val dispatcher: CoroutineDispatcher,
    /** Live OCR runs here: a slow (remote) translation on [dispatcher] never stops Live from reading the screen. */
    private val ocrDispatcher: CoroutineDispatcher = dispatcher,
) {
    private val _state = MutableStateFlow<EngineState>(EngineState.Loading(LoadingText.MODEL))
    val state: StateFlow<EngineState> = _state
    private val _events = MutableSharedFlow<EngineEvent>(extraBufferCapacity = 256)
    val events: SharedFlow<EngineEvent> = _events

    private val lock = Any()
    /** The game's subtitles from the last SetGame (engine thread writes, job threads read). */
    @Volatile private var subtitles: dev.screentrans.core.subtitles.SubtitleIndex? = null
    private var pending: EngineJob<I>? = null
    private var liveOcrPending: EngineJob<I>? = null  // Live jobs: one slot per kind, never replace user jobs
    private var liveTranslatePending: EngineJob<I>? = null
    private val controls = ArrayDeque<EngineJob<I>>()  // control jobs: never superseded, run first
    @Volatile
    private var bundle: EngineBundle<I>? = null

    fun start() {
        scope.launch(dispatcher) {
            try {
                _state.value = EngineState.Loading(LoadingText.MODEL)
                val b = factory()
                b.llm?.notify = { _events.tryEmit(EngineEvent.Notice(it)) }
                _state.value = EngineState.Loading(LoadingText.OCR)
                b.warmUp()
                activeModelId = b.pipeline.activeModelId
                bundle = b
                _state.value = EngineState.Ready
                b.notice?.let { _events.tryEmit(EngineEvent.Notice(it)) }
            } catch (e: Throwable) {
                _state.value = EngineState.Failed(e.message ?: e.javaClass.simpleName)
            }
            process()
            scope.launch(ocrDispatcher) { processOcr() }
        }
    }

    /**
     * Load the model again (another one was chosen in Settings → Model): built on the engine dispatcher, swapped
     * in, the old bundle closed on the OCR dispatcher once its running Live OCR is over. When the new model fails,
     * the old one keeps translating and the user is told. The caller sends the game again (SetGame).
     */
    fun reload() {
        scope.launch(dispatcher) {
            val old = bundle  // null: the first load failed, this is a new try
            if (old == null) _state.value = EngineState.Loading(LoadingText.MODEL)
            val b = try {
                factory().also {
                    it.llm?.notify = { m -> _events.tryEmit(EngineEvent.Notice(m)) }
                    if (old == null) _state.value = EngineState.Loading(LoadingText.OCR)
                    it.warmUp()
                }
            } catch (e: Throwable) {
                val why = e.message ?: e.javaClass.simpleName
                _events.tryEmit(EngineEvent.Notice("Không nạp được model: $why"))
                if (old == null) {  // no model at all: back to Failed, queued jobs fail as before
                    _state.value = EngineState.Failed(why)
                    process()
                    scope.launch(ocrDispatcher) { processOcr() }
                }
                return@launch
            }
            bundle = b
            b.notice?.let { _events.tryEmit(EngineEvent.Notice(it)) }
            remote = null  // the old bundle's remote engines: SetGame makes new ones
            activeModelId = b.pipeline.activeModelId
            _state.value = EngineState.Ready
            if (old != null) CoroutineScope(ocrDispatcher).launch {
                old.llm?.close()
                old.close()
            }
            process()
            // no model before: Live OCR queued while this loaded found none and waits; run it now (as start() does)
            if (old == null) scope.launch(ocrDispatcher) { processOcr() }
        }
    }

    /** Thread-safe; call from the UI thread. */
    fun submit(job: EngineJob<I>) {
        val old = synchronized(lock) {
            when {
                job.control != null -> null.also { controls.addLast(job) }
                job.liveParagraphs != null -> liveTranslatePending.also { liveTranslatePending = job }
                job.liveOcr -> liveOcrPending.also { liveOcrPending = job }
                else -> pending.also { pending = job }
            }
        }
        if (old != null) _events.tryEmit(EngineEvent.JobFailed(old.id, SUPERSEDED))
        if (job.liveOcr && job.control == null && job.liveParagraphs == null) scope.launch(ocrDispatcher) { processOcr() }
        else scope.launch(dispatcher) { process() }
    }

    /**
     * Release the bundle on the engine dispatcher (after any running job). Uses its own scope: the
     * caller usually cancels [scope] right after, which would drop a launch made there.
     */
    fun close() {
        CoroutineScope(dispatcher).launch {
            bundle?.llm?.close()
            bundle?.close?.invoke()
            bundle = null
        }
    }

    private fun take(): EngineJob<I>? = synchronized(lock) {
        controls.removeFirstOrNull()
            ?: pending?.also { pending = null }
            ?: liveTranslatePending.also { liveTranslatePending = null }
    }

    private fun takeOcr(): EngineJob<I>? = synchronized(lock) { liveOcrPending.also { liveOcrPending = null } }

    /** Live OCR on [ocrDispatcher]: only OCR + postprocess (no Pipeline state), so it may run beside a translation. */
    private fun processOcr() {
        val s = _state.value
        if (s is EngineState.Failed) {
            while (true) {
                val job = takeOcr() ?: return
                _events.tryEmit(EngineEvent.JobFailed(job.id, s.message))
            }
        }
        val b = bundle ?: return
        while (true) {
            val job = takeOcr() ?: return
            run(b, job)
        }
    }

    private fun process() {
        val s = _state.value
        if (s is EngineState.Failed) {
            while (true) {
                val job = take() ?: return
                _events.tryEmit(EngineEvent.JobFailed(job.id, s.message))
            }
        }
        val b = bundle ?: return
        while (true) {
            val job = take() ?: return
            run(b, job)
        }
    }

    private var remote: dev.screentrans.core.llm.LlmTranslator? = null

    // ---- per mode (engine thread, except where noted) ----
    @Volatile
    private var choices: Map<String, ModeChoice> = emptyMap()  // read by the Live OCR dispatcher too
    private val remotes = HashMap<String, dev.screentrans.core.llm.LlmTranslator?>()
    private val remoteNames = HashMap<String, String>()
    private val locals = HashMap<String, Pair<screentrans.text.SentenceTranslator, String>>()  // loaded when the mode runs
    private val wantedLocal = HashMap<String, String>()  // mode -> a downloaded model it chose (not the default)
    private var defaults: Pair<EngineBundle<I>, Pair<screentrans.text.SentenceTranslator, String>>? = null
    private val reported = HashSet<Triple<String, String, String>>()  // both dispatchers: under [lock]
    private val usedOcr = HashMap<String, String>()                    // both dispatchers: under [lock]

    /** The bundle's own on-device model: the default of every mode. */
    private fun defaultLocal(b: EngineBundle<I>): Pair<screentrans.text.SentenceTranslator, String> {
        defaults?.let { (bundle, local) -> if (bundle === b) return local }
        return b.pipeline.local.also { defaults = b to it }
    }

    private fun fallback(mode: String, wanted: String, used: String, reason: String) {
        if (synchronized(lock) { reported.add(Triple(mode, wanted, used)) }) {
            _events.tryEmit(EngineEvent.Fallback(mode, wanted, used, reason))
        }
    }

    private fun translatorLabel(b: EngineBundle<I>, mode: String): String =
        remoteNames[mode] ?: (locals[mode] ?: defaultLocal(b)).second

    private fun reportUsed(b: EngineBundle<I>, mode: String, ocr: String?) {
        val label = synchronized(lock) {
            if (ocr != null) usedOcr[mode] = ocr
            usedOcr[mode].orEmpty()
        }
        var translator = translatorLabel(b, mode)
        val why = remotes[mode]?.fallbackReason.orEmpty()
        if (why.isNotEmpty()) {  // spec §5 "cloud lỗi → model trên máy": the batch used the on-device model
            val local = (locals[mode] ?: defaultLocal(b)).second
            fallback(mode, translator, local, why)
            translator = local
        }
        _events.tryEmit(EngineEvent.Used(mode, label, translator))
    }

    /** Engine thread: each mode's remote engine and on-device model (once per distinct engine + settings). */
    private fun setModes(b: EngineBundle<I>, c: EngineControl.SetGame) {
        synchronized(lock) { reported.clear() }  // new settings: a fallback that happens again is reported again
        val default = defaultLocal(b)
        val made = HashMap<Pair<String, dev.screentrans.core.llm.LlmSettings>, Pair<dev.screentrans.core.llm.LlmTranslator?, String?>>()
        for (mode in MODES) {
            val choice = c.modes[mode]
            val engine = choice?.engine ?: c.engine
            val (tr, why) = made.getOrPut(engine to (choice?.llm ?: c.llm)) { remoteFor(b, c.game, engine, choice?.llm ?: c.llm) }
            remotes[mode] = tr
            val name = dev.screentrans.core.llm.NAMES[engine]
            if (tr != null && name != null) remoteNames[mode] = name else remoteNames.remove(mode)
            if (tr == null && name != null) fallback(mode, name, default.second, why ?: "Không dùng được")
            val model = choice?.model.orEmpty()
            locals.remove(mode)  // loaded on the mode's first job: a mode that never runs costs no memory
            if (model.isBlank() || model == default.second) wantedLocal.remove(mode) else wantedLocal[mode] = model
        }
        b.keepLocal?.invoke(wantedLocal.values.toSet())
        choices = c.modes
    }

    private fun remoteFor(b: EngineBundle<I>, game: String?, engine: String, s: dev.screentrans.core.llm.LlmSettings):
        Pair<dev.screentrans.core.llm.LlmTranslator?, String?> = try {
        val tr = b.llm?.use(game, engine, s, b.pipeline.examples())
        tr to (if (tr == null) "Chưa có khóa API" else null)
    } catch (e: Throwable) {  // e.g. the SDK cannot start: never block the game, never show the error
        _events.tryEmit(EngineEvent.Notice("Không bật được ${dev.screentrans.core.llm.NAMES[engine] ?: engine} — dùng model trên máy."))
        null to "Không bật được"
    }

    /** Engine thread: the next job translates with [mode]'s on-device model and remote engine. */
    /** Engine thread: the mode's on-device model, loaded now if it chose a downloaded one. */
    private fun localOf(b: EngineBundle<I>, mode: String): Pair<screentrans.text.SentenceTranslator, String> =
        locals.getOrPut(mode) {
            val default = defaultLocal(b)
            val model = wantedLocal[mode] ?: return@getOrPut default
            b.localFor?.invoke(model) ?: default.also { fallback(mode, model, default.second, "$model chưa tải xong") }
        }

    private fun useMode(b: EngineBundle<I>, mode: String) {
        val (tr, id) = localOf(b, mode)
        b.pipeline.setLocal(tr, id)
        remote = remotes[mode]
        b.pipeline.setEngine(remote)
        activeModelId = b.pipeline.activeModelId
    }

    /** Either dispatcher: the mode's OCR engine (the bundle's default when the game chose none). */
    private fun read(b: EngineBundle<I>, mode: String, image: I): Pair<List<Line>, String?> {
        val reader = choices[mode]?.let { b.ocrFor?.invoke(it.ocr) } ?: return b.ocr(image) to null
        val lines = reader.read(image)
        val label = reader.label()
        if (label != reader.wanted) fallback(mode, reader.wanted, label, reader.reason() ?: "Không dùng được")
        return lines to label
    }

    /** The model translating now (corrections.jsonl credits it), updated on each SetGame. */
    @Volatile
    var activeModelId: String = ""
        private set

    private fun run(b: EngineBundle<I>, job: EngineJob<I>) {
        val mode = if (job.liveOcr || job.liveParagraphs != null) LIVE else ONE_SHOT
        if (!job.liveOcr && job.control == null) {
            useMode(b, mode)
            remote?.timeoutMs = if (job.liveParagraphs != null) 2500 else 6000  // Live must not stall
            remote?.live = job.liveParagraphs != null  // Live may use its own (faster) model
        }
        try {
            when (val c = job.control) {
                is EngineControl.Correct -> {
                    c.fixes.forEach { (src, fixed) -> b.pipeline.correct(src, fixed) }
                    c.terms.forEach { (src, target) -> b.pipeline.addTerm(src, target) }
                    _events.tryEmit(EngineEvent.Done(job.id, emptyList()))
                    return
                }
                is EngineControl.SetGame -> {
                    b.pipeline.setGame(Glossary.load(*c.glossaryJson.toTypedArray()), c.overrides, c.game.orEmpty())
                    subtitles = c.subtitles
                    setModes(b, c)
                    useMode(b, ONE_SHOT)
                    _events.tryEmit(EngineEvent.Done(job.id, emptyList()))
                    return
                }
                null -> Unit
            }
            val live = job.liveParagraphs
            if (live != null) {
                runLiveTranslate(b, job.id, live, job.liveSpeaker)
                return
            }
            val (lines, ocrLabel) = read(b, mode, requireNotNull(job.image) { "job without image" })
            fun perRegion() = job.regions.map { r ->
                Postprocess.run(lines.filter { l ->
                    // the line's centre on screen (tilted lines are boxed in their tilted frame)
                    val (cx, cy) = screentrans.text.Deskew.unrotate(l.left + l.width / 2, l.top + l.height / 2, l.angle)
                    cx >= r[0] && cx < r[2] && cy >= r[1] && cy < r[3]
                })
            }
            if (job.liveOcr) {
                _events.tryEmit(EngineEvent.OcrDone(job.id, if (job.regions.isEmpty()) listOf(Postprocess.run(lines)) else perRegion()))
                if (ocrLabel != null) reportUsed(b, LIVE, ocrLabel)
                return
            }
            val paragraphs = if (job.fullScreen || job.regions.isEmpty()) Postprocess.run(lines) else perRegion().flatten()
            val prebuilt = dev.screentrans.core.subtitles.prebuiltSegments(subtitles, paragraphs)
            if (prebuilt != null) {  // phụ đề dịch sẵn: the passage's own Vietnamese, no translator
                if (job.fullScreen) prebuilt.forEach { _events.tryEmit(EngineEvent.SegmentReady(job.id, it)) }
                _events.tryEmit(EngineEvent.Done(job.id, prebuilt))
                return
            }
            val segments = if (job.fullScreen) {
                b.pipeline.iterSegments(paragraphs).onEach { _events.tryEmit(EngineEvent.SegmentReady(job.id, it)) }.toList()
            } else {
                b.pipeline.translateParagraphs(paragraphs)
            }
            if (segments.isNotEmpty() && ocrLabel != null) reportUsed(b, ONE_SHOT, ocrLabel)  // first: Done records it
            _events.tryEmit(EngineEvent.Done(job.id, segments))
        } catch (e: Throwable) {
            _events.tryEmit(EngineEvent.JobFailed(job.id, e.message ?: e.javaClass.simpleName))
        }
    }

    private fun runLiveTranslate(b: EngineBundle<I>, jobId: Int, groups: List<List<Paragraph>>, speaker: String? = null) {
        val sizes = groups.map { it.size }
        fun regroup(segs: List<Segment>): List<List<Segment>> {
            var i = 0
            return sizes.map { n -> segs.subList(i, i + n).also { i += n } }
        }
        var last: List<List<Segment>> = groups.map { emptyList() }
        for (segs in b.pipeline.iterSentences(groups.flatten(), speaker)) {
            last = regroup(segs)
            _events.tryEmit(EngineEvent.Partial(jobId, last))
        }
        _events.tryEmit(EngineEvent.Done(jobId, last.flatten()))
        if (choices.isNotEmpty() && last.any { it.isNotEmpty() }) reportUsed(b, LIVE, null)
    }
}
