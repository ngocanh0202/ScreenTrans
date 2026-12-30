package dev.screentrans.core

import dev.screentrans.core.llm.LlmSettings
import dev.screentrans.core.llm.LlmTranslator
import dev.screentrans.core.llm.NAMES
import dev.screentrans.core.llm.Withdrawn
import dev.screentrans.core.model.CANNOT_LOAD
import dev.screentrans.core.model.CANNOT_START
import dev.screentrans.core.model.HelperFailed
import dev.screentrans.core.model.HyMt
import dev.screentrans.core.model.NOT_DOWNLOADED
import dev.screentrans.core.model.NO_ADDRESS
import dev.screentrans.core.model.NO_KEY
import dev.screentrans.core.model.OnDeviceHelper
import dev.screentrans.core.model.providerName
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
import screentrans.text.SentenceTranslator

/** A newer job took its place, or the user took its text back before all of it was sent. */
const val SUPERSEDED = "superseded"
/** A one-shot that stopped because the game's translator, or the right to send to it, changed meanwhile. */
const val TRANSLATOR_CHANGED = "translator changed"
/** The job is for a game that is not the engine's any more: its text never meets another game's translator. */
const val OTHER_GAME = "other game"

/** The model bundle has a version file; copy the assets again only when it changed. */
object ModelInstall {
    fun needsCopy(installedVersion: String?, bundledVersion: String): Boolean = installedVersion != bundledVersion
}

const val ONE_SHOT = "one_shot"
const val LIVE = "live"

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

/** OCR + the one Pipeline the engine thread owns. */
class EngineBundle<I>(
    val ocr: (I) -> List<Line>,
    val pipeline: Pipeline,
    val warmUp: () -> Unit = {},
    val close: () -> Unit = {},  // releases native resources (ONNX sessions, ML Kit)
    val llm: dev.screentrans.core.llm.LlmEngines? = null,  // remote LLM engines per game (Phase 5)
    val notice: String? = null,  // shown once the bundle is in use (e.g. the chosen OCR fell back to another one)
    /** The OCR engine named in SetGame.ocr (made on first use; may be called from both dispatchers). */
    val ocrFor: ((String) -> OcrReader<I>)? = null,
    /** A downloaded on-device model by id (loaded lazily; null when it is not on the device). Engine thread only. */
    val localFor: ((String) -> Pair<SentenceTranslator, String>?)? = null,
    /** The downloaded model the game may need now: the bundle may release any other. Engine thread. */
    val keepLocal: ((Set<String>) -> Unit)? = null,
    /** Hy-MT3, for the one-shot jobs of a game that chose it. */
    val helper: OnDeviceHelper? = null,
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
    /** The user's corrections ([fixes]: source to corrected) and glossary terms (target null = keep) for [game]. */
    data class Correct(val fixes: List<Pair<String, String>>, val terms: List<Pair<String, String?>>,
                       val game: String? = null) : EngineControl
    /**
     * Another game, or new settings of the same one: its glossary files (JSON text), the user's translations, its one
     * translator for both modes and the OCR of each mode.
     */
    data class SetGame(
        val glossaryJson: List<String>,
        val overrides: Map<String, String>,
        val game: String? = null,
        /** "local" or an online translator (Profile.PROVIDERS). */
        val provider: String = "local",
        /** The on-device model: the game's own, or the one standing in for an online translator; "" = the default. */
        val model: String = "",
        val llm: LlmSettings = LlmSettings(),
        /** Mode ("one_shot" / "live") to its OCR engine; a mode without one uses the bundle's. */
        val ocr: Map<String, String> = emptyMap(),
        /** The game's subtitles (phụ đề dịch sẵn): a one-shot read showing one of their passages is not translated. */
        val subtitles: dev.screentrans.core.subtitles.SubtitleIndex? = null,
    ) : EngineControl {
        /** The user took it back (stopSending): no request with this game's text any more. */
        @Volatile
        internal var revoked = false

        /** Text the user agreed to send with this one may go on with [other]. */
        internal fun sendsLike(other: SetGame) = game == other.game && provider == other.provider &&
            llm.model == other.llm.model && llm.url == other.llm.url
    }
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
    /** The game the text belongs to (null: not checked): with another game set, the job fails with [OTHER_GAME]. */
    val game: String? = null,
    /** Any thread, before each request of an online translator: false = the result is not wanted any more. */
    val wanted: () -> Boolean = { true },
)

sealed interface EngineState {
    data class Loading(val stage: String) : EngineState
    data object Ready : EngineState
    data class Failed(val message: String) : EngineState
}

sealed interface EngineEvent {
    /** [translator] here and below: what really translated it (the provider's name, or the id of the on-device model). */
    data class SegmentReady(val jobId: Int, val segment: Segment, val translator: String = "") : EngineEvent
    /** A region with a slow translator: the segments with a sentence ready, "…" for the rest of them; [Done] follows. */
    data class SoFar(val jobId: Int, val segments: List<Segment>) : EngineEvent
    data class Done(val jobId: Int, val segments: List<Segment>, val translator: String = "") : EngineEvent
    data class JobFailed(val jobId: Int, val why: String) : EngineEvent
    data class OcrDone(val jobId: Int, val paragraphs: List<List<Paragraph>>) : EngineEvent
    data class Partial(val jobId: Int, val segments: List<List<Segment>>, val translator: String = "") : EngineEvent
    /** Something the user should know (a remote engine fell back to the on-device model). */
    data class Notice(val message: String) : EngineEvent
    /** What [mode] really read with, after one of its jobs gave a result. */
    data class Used(val mode: String, val ocr: String) : EngineEvent
    /** [mode] reads with [used] instead of [wanted] because of [reason]; once per (mode, wanted, used). */
    data class Fallback(val mode: String, val wanted: String, val used: String, val reason: String) : EngineEvent
    /**
     * The game's translator [name] (of the SetGame job [setGameId]): it cannot be used and the on-device model [fallback]
     * works in its place because of [reason], or ([fallback] "") it really answered. Only when that changes.
     */
    data class Translator(val setGameId: Int, val name: String, val fallback: String, val reason: String) : EngineEvent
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
    /** Any thread: true while no text may go online, whatever the game says (a backup is being restored). */
    private val holdSending: () -> Boolean = { false },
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
    /** The game in use (engine thread writes) and the newest one submitted (under [lock]). */
    @Volatile private var current: EngineControl.SetGame? = null
    @Volatile private var newest: EngineControl.SetGame? = null
    private var currentId = 0
    @Volatile private var closed = false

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
     * the old one keeps translating and the user is told. The game stays.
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
            old?.helper?.stop()  // before the new one starts: only one of them fits in memory
            bundle = b
            b.notice?.let { _events.tryEmit(EngineEvent.Notice(it)) }
            remote = null  // the old bundle's remote engines
            activeModelId = b.pipeline.activeModelId
            current?.let { applyGame(b, it) }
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
                job.control != null -> null.also {
                    (job.control as? EngineControl.SetGame)?.let { newest = it }
                    controls.addLast(job)
                }
                job.liveParagraphs != null -> liveTranslatePending.also { liveTranslatePending = job }
                job.liveOcr -> liveOcrPending.also { liveOcrPending = job }
                else -> pending.also { pending = job }
            }
        }
        val chosen = (job.control as? EngineControl.SetGame)?.provider
        if (chosen != null && chosen != HyMt.PROVIDER) bundle?.helper?.stop()  // now, not after the sentence it works on
        if (old != null) _events.tryEmit(EngineEvent.JobFailed(old.id, SUPERSEDED))
        if (job.liveOcr && job.control == null && job.liveParagraphs == null) scope.launch(ocrDispatcher) { processOcr() }
        else scope.launch(dispatcher) { process() }
    }

    /**
     * Any thread, at once: no further request with text of [game] (null: of any game) starts until it is set again
     * (SetGame). The request in flight cannot be called back.
     */
    fun stopSending(game: String? = null) = synchronized(lock) {
        val queued = controls.mapNotNull { it.control as? EngineControl.SetGame }
        for (c in queued + listOfNotNull(current, newest)) if (game == null || c.game == game) c.revoked = true
    }

    /** Any thread, before each request: may text of [job] go online now? */
    private fun mayGoOnline(job: EngineJob<I>): Boolean {
        val now = current ?: return false
        val next = newest ?: now
        return !closed && !holdSending() && !now.revoked && !next.revoked && now.sendsLike(next) && job.wanted()
    }

    /** Before each sentence of the helper, which takes seconds: is the result of the one-shot [job] still waited for? */
    private fun helperWanted(job: EngineJob<I>): Boolean = synchronized(lock) {
        val now = current
        val next = newest ?: now
        !closed && pending == null && now != null && next != null && now.sendsLike(next) && job.wanted()
    }

    /** The user chose or took away something about the translator of this very game. */
    private fun translatorTaken(): Boolean {
        val now = current ?: return false
        val next = newest ?: now
        return !closed && !holdSending() && now.game == next.game && (now.revoked || next.revoked || !now.sendsLike(next))
    }

    /** Any thread, at once: the phone is short of memory. The next translation starts the helper again. */
    fun freeMemory() {
        bundle?.helper?.stop()
    }

    /**
     * Release the bundle on the engine dispatcher (after any running job). Uses its own scope: the
     * caller usually cancels [scope] right after, which would drop a launch made there.
     */
    fun close() {
        closed = true
        bundle?.helper?.stop()
        CoroutineScope(dispatcher).launch {
            bundle?.helper?.stop()  // again: it may have started just after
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
                (job.control as? EngineControl.SetGame)?.let { setCurrent(job.id, it) }  // for the bundle a retry loads
                _events.tryEmit(EngineEvent.JobFailed(job.id, s.message))
            }
        }
        val b = bundle ?: return
        while (true) {
            val job = take() ?: return
            run(b, job)
        }
    }

    // ---- the game's translator (engine thread) ----
    private var remote: LlmTranslator? = null
    private var local: Pair<SentenceTranslator, String>? = null  // the game's on-device model, loaded when first needed
    private var defaults: Pair<EngineBundle<I>, Pair<SentenceTranslator, String>>? = null
    private var told: EngineEvent.Translator? = null
    private val reported = HashSet<Triple<String, String, String>>()  // OCR fallbacks; both dispatchers: under [lock]

    /** The bundle's own on-device model. */
    private fun defaultLocal(b: EngineBundle<I>): Pair<SentenceTranslator, String> {
        defaults?.let { (bundle, local) -> if (bundle === b) return local }
        return b.pipeline.local.also { defaults = b to it }
    }

    private fun fallback(mode: String, wanted: String, used: String, reason: String) {
        if (synchronized(lock) { reported.add(Triple(mode, wanted, used)) }) {
            _events.tryEmit(EngineEvent.Fallback(mode, wanted, used, reason))
        }
    }

    private fun setCurrent(id: Int, c: EngineControl.SetGame) {
        currentId = id
        current = c
    }

    /** First everything of the game before goes, then what can fail is read. */
    private fun applyGame(b: EngineBundle<I>, c: EngineControl.SetGame) {
        remote = null
        local = null
        if (c.provider != HyMt.PROVIDER) b.helper?.stop()  // again: it may have started just after [submit] stopped it
        told = null
        synchronized(lock) { reported.clear() }  // new settings: a fallback that happens again is reported again
        subtitles = c.subtitles
        val default = defaultLocal(b)
        b.pipeline.setLocal(default.first, default.second)
        b.pipeline.setEngine(null)
        b.pipeline.setGame(Glossary(emptyList()), c.overrides, c.game.orEmpty())
        try {
            b.pipeline.setGame(Glossary.load(*c.glossaryJson.toTypedArray()), c.overrides, c.game.orEmpty())
        } catch (e: Exception) {  // its message quotes the file
            _events.tryEmit(EngineEvent.Notice("Không đọc được từ điển của game — dịch không có từ điển."))
        }
        b.keepLocal?.invoke(setOfNotNull(c.model.takeIf { it.isNotBlank() && it != default.second }))
        val name = NAMES[c.provider]
        if (name != null) {
            val why = try {
                remote = b.llm?.use(c.game, c.provider, c.llm, b.pipeline.examples()) { localOf(b) }
                if (remote != null) "" else if (c.provider == "kaggle" && c.llm.url.isBlank()) NO_ADDRESS else NO_KEY
            } catch (e: Throwable) {  // e.g. the SDK cannot start: never block the game, never show the error
                _events.tryEmit(EngineEvent.Notice("Không bật được $name — dùng model trên máy."))
                CANNOT_START
            }
            if (why.isNotEmpty()) tell(name, c.model.ifBlank { default.second }, why)
        }
        b.pipeline.setEngine(remote)
        activeModelId = remote?.modelId ?: c.model.ifBlank { default.second }
    }

    /** The game's on-device model, loaded now if it is not the default one; the default when that is not possible. */
    private fun localOf(b: EngineBundle<I>): Pair<SentenceTranslator, String> = local ?: run {
        val default = defaultLocal(b)
        val model = current?.model.orEmpty()
        if (model.isBlank() || model == default.second) default
        else {
            val (loaded, why) = try {
                b.localFor?.invoke(model) to NOT_DOWNLOADED
            } catch (e: Throwable) {
                null to CANNOT_LOAD
            }
            if (loaded == null) {
                _events.tryEmit(EngineEvent.Notice("$model $why — dùng ${default.second}."))
                if (current?.provider !in NAMES) tell(model, default.second, why)
            }
            loaded ?: default
        }
    }.also { local = it }

    private fun tell(name: String, fallback: String, reason: String) {
        val event = EngineEvent.Translator(currentId, name, fallback, reason)
        if (event == told) return
        told = event
        _events.tryEmit(event)
    }

    /** What translated the last batch; tells when the online translator failed or really answered. Before the result. */
    private fun translatedBy(b: EngineBundle<I>): String {
        val helper = helperJob
        if (helper != null) {
            val name = providerName(HyMt.PROVIDER)
            if (told?.fallback?.isNotEmpty() == true) tell(name, "", "")
            return name
        }
        val tr = remote ?: return b.pipeline.local.second
        val name = NAMES[current?.provider].orEmpty()
        if (b.pipeline.fellBack) {
            val id = localOf(b).second
            tell(name, id, tr.fallbackReason)
            return id
        }
        if (tr.answered) tell(name, "", "")
        return name
    }

    private var helperJob: EngineJob<I>? = null  // the running job, while the helper translates it

    /** One-shot of a game that chose Hy-MT3: the helper translates until it fails. */
    private fun useHelper(b: EngineBundle<I>, job: EngineJob<I>): Boolean {
        val helper = b.helper
        if (helper == null || current?.provider != HyMt.PROVIDER || job.liveParagraphs != null) return false
        helperJob = job
        b.pipeline.setLocal(SentenceTranslator { texts ->
            texts.map { text ->
                if (!helperWanted(job)) throw Withdrawn()
                if (!helper.running && text.isNotBlank()) {
                    _events.tryEmit(EngineEvent.Notice("Đang nạp ${providerName(HyMt.PROVIDER)}…"))
                }
                helper.translate(listOf(text)) { helperWanted(job) }.single()
            }
        }, helper.modelId)
        return true
    }

    /** The helper failed: Marian for the rest of [job], unless nobody waits for it any more. */
    private fun leaveHelper(b: EngineBundle<I>, job: EngineJob<I>) {
        if (!helperWanted(job)) throw Withdrawn()
        helperJob = null
        val (model, id) = localOf(b)
        b.pipeline.setLocal(model, id)
        activeModelId = id
        tell(providerName(HyMt.PROVIDER), id, CANNOT_LOAD)
    }

    /** The translator of the next job. */
    private fun prepare(b: EngineBundle<I>, job: EngineJob<I>) {
        if (remote != null && (current?.revoked == true || holdSending())) {  // no new choice came yet: on the device
            remote = null
            b.pipeline.setEngine(null)
        }
        val tr = remote
        helperJob = null
        if (tr == null) {
            if (!useHelper(b, job)) localOf(b).let { (model, id) -> b.pipeline.setLocal(model, id) }
        } else {
            tr.timeoutMs = if (job.liveParagraphs != null) 2500 else 6000  // Live must not stall
            tr.beforeRequest = { if (!mayGoOnline(job)) throw Withdrawn() }
        }
        activeModelId = b.pipeline.activeModelId
    }

    /** Either dispatcher: the mode's OCR engine (the bundle's default when the game chose none). */
    private fun read(b: EngineBundle<I>, mode: String, image: I): Pair<List<Line>, String?> {
        val reader = current?.ocr?.get(mode)?.let { b.ocrFor?.invoke(it) } ?: return b.ocr(image) to null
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
        try {
            when (val c = job.control) {
                is EngineControl.Correct -> {
                    if (c.game != null && c.game != current?.game) {  // it is in that game's profile, not for this one
                        _events.tryEmit(EngineEvent.Done(job.id, emptyList()))
                        return
                    }
                    c.fixes.forEach { (src, fixed) -> b.pipeline.correct(src, fixed) }
                    c.terms.forEach { (src, target) -> b.pipeline.addTerm(src, target) }
                    _events.tryEmit(EngineEvent.Done(job.id, emptyList()))
                    return
                }
                is EngineControl.SetGame -> {
                    setCurrent(job.id, c)
                    applyGame(b, c)
                    _events.tryEmit(EngineEvent.Done(job.id, emptyList()))
                    return
                }
                null -> Unit
            }
            if (job.game != null && job.game != current?.game) {
                _events.tryEmit(EngineEvent.JobFailed(job.id, OTHER_GAME))
                return
            }
            val live = job.liveParagraphs
            if (!job.liveOcr) prepare(b, job)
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
                if (ocrLabel != null) _events.tryEmit(EngineEvent.Used(LIVE, ocrLabel))
                return
            }
            val paragraphs = if (job.fullScreen || job.regions.isEmpty()) Postprocess.run(lines) else perRegion().flatten()
            val prebuilt = dev.screentrans.core.subtitles.prebuiltSegments(subtitles, paragraphs)
            if (prebuilt != null) {  // phụ đề dịch sẵn: the passage's own Vietnamese, no translator
                if (job.fullScreen) prebuilt.forEach { _events.tryEmit(EngineEvent.SegmentReady(job.id, it)) }
                _events.tryEmit(EngineEvent.Done(job.id, prebuilt))
                return
            }
            val segments = mutableListOf<Segment>()
            fun translate() {
                if (!job.fullScreen) {
                    if (helperJob == null) {
                        segments += b.pipeline.translateParagraphs(paragraphs)
                        return
                    }
                    var all = emptyList<Segment>()  // [segments] only when it is whole: the helper may fail
                    for (now in b.pipeline.iterSentences(paragraphs)) {
                        all = now
                        val ready = now.filter { it.sentences.isNotEmpty() }
                        if (ready.isNotEmpty()) _events.tryEmit(EngineEvent.SoFar(job.id, ready))
                    }
                    segments += all
                }
                else for (it in b.pipeline.iterSegments(paragraphs.drop(segments.size))) {  // what is shown stays
                    segments += it
                    _events.tryEmit(EngineEvent.SegmentReady(job.id, it, translatedBy(b)))
                }
            }
            try {
                translate()
            } catch (e: HelperFailed) {
                leaveHelper(b, job)
                translate()
            }
            if (segments.isNotEmpty() && ocrLabel != null) _events.tryEmit(EngineEvent.Used(ONE_SHOT, ocrLabel))
            _events.tryEmit(EngineEvent.Done(job.id, segments, translatedBy(b)))
        } catch (e: Withdrawn) {
            _events.tryEmit(EngineEvent.JobFailed(job.id,
                if (mode == ONE_SHOT && translatorTaken()) TRANSLATOR_CHANGED else SUPERSEDED))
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
            _events.tryEmit(EngineEvent.Partial(jobId, last, translatedBy(b)))
        }
        _events.tryEmit(EngineEvent.Done(jobId, last.flatten(), translatedBy(b)))
    }
}
