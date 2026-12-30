package dev.screentrans.core.live

import dev.screentrans.core.OwnScreens
import dev.screentrans.core.subtitles.SubtitleFound
import dev.screentrans.core.subtitles.SubtitleIndex
import dev.screentrans.core.subtitles.findSubtitle
import screentrans.text.Kind
import screentrans.text.Paragraph
import screentrans.text.Segment

/** What a platform does for Live: capture + OCR, translate, draw. Ids identify engine jobs. */
interface LiveHost {
    /** Capture the watched regions (async is fine) and submit an OCR job; return its id. */
    fun requestOcr(final: Boolean): Int
    /** Submit a sentence-by-sentence translation of [paragraphs] (per region); return its id. */
    /** [speaker]: the name line of the dialogue box (a remote LLM gets it), null when there is none. */
    fun requestTranslate(paragraphs: List<List<Paragraph>>, speaker: String?): Int
    /** Draw (or redraw in place) one text block's translation over it; [box] = l, t, r, b in frame pixels. */
    /** [linePitch]: distance between the source rows (0: one row), the translation is drawn on them. */
    fun setBlock(region: Int, key: String, text: String, box: FloatArray, kind: Kind, lineHeight: Float, angle: Float,
                 linePitch: Float = 0f)
    /** A new frame may resolve a color sample for an otherwise unchanged block. */
    fun hasNewBlockStyle(region: Int, key: String, box: FloatArray, kind: Kind, lineHeight: Float, angle: Float): Boolean = false
    fun removeBlock(region: Int, key: String)
}

/**
 * Port of windows/app/live/controller.py (4b) without capture: frame diffs in, jobs out, blocks drawn
 * over the source text, each sentence as soon as it is finished. Rules: [LiveMachine]
 * (shared/fixtures/live), [BlockTracker] (live_blocks), [SentenceGate] (live_sentences). Main thread only.
 */
/** A block whose text did not change for this long has stopped typing / fading in. */
const val KEPT_FINAL_MS = 1500
/** The block of a region showing a passage of the game's subtitles (phụ đề dịch sẵn). */
const val SUBS = "subs"
const val TOLD_MAX = 200   // reported sentences a block remembers before it forgets those it no longer shows
const val KNOWN_MAX = 500  // translations remembered by source sentence (shown again at once, no engine job)

class LiveSession(
    params: LiveParams,
    val scope: String,
    private val regionCount: Int,
    areaMinIntervalMs: Int = 1000,
    areaMaxBlocks: Int = 30,
    private val host: LiveHost,
    /**
     * (source, translation, "text" | "subtitle", what translated it): a finished sentence is shown, once per block. Main
     * thread.
     */
    private val onSentence: (String, String, String, String) -> Unit = { _, _, _, _ -> },
    /** ScreenTrans' own screen may cover the game: what Live reads meanwhile is not told to onSentence. */
    private val own: OwnScreens = OwnScreens(),
) {
    private class BlockState {
        var kind = Kind.TEXT
        var box = FloatArray(4)
        var sentences: List<String> = emptyList()
        var done = 0
        val shown = HashMap<Int, Pair<String, String>>()  // index -> (source, translation)
        var drawn = ""
        var drawnBox = FloatArray(0)
        var lineHeight = 0f
        var linePitch = 0f
        var stableSince = 0  // when its text last changed
        var angle = 0f       // tilted text
        var subs = false     // a passage of the game's subtitles (drawn as it is, never translated)
        var entry = -1       // which passage (subs only)
        var passage: Pair<String, String>? = null  // the whole passage (en, vi) (subs only)
        val told = HashSet<Pair<Int, String>>()  // (index, source) given to onSentence
        var toldPassage: Pair<String, String>? = null  // the same for the passage
    }

    /** An OCR job; [own]: [OwnScreens.mark] when it began. */
    private class Read(val final: Boolean, val own: Int)

    private data class Item(val region: Int, val key: String, val index: Int, val source: String)

    /** The game's subtitles (phụ đề dịch sẵn): a region showing one of their passages is not translated. */
    var subtitles: SubtitleIndex? = null
    val machine = LiveMachine(params)
    private val trackers = List(regionCount) { BlockTracker(areaMaxBlocks) }
    private val limiter = RateLimiter(areaMinIntervalMs)
    private val blocks = HashMap<Pair<Int, String>, BlockState>()
    private val reads = HashMap<Int, Read>()
    private val requests = HashMap<Int, List<Item>>()
    /** Sentences some live translate job still carries (a sentence may be in two jobs at once). */
    private val inflight: Set<Item> get() = requests.values.flatten().toSet()
    private var submitting = false  // inside host.requestTranslate: the new job is not registered yet
    private var resend = false
    private val fixed = HashMap<String, String>()  // the user's corrections: a late machine translation never wins
    private val known = LinkedHashMap<String, String>()  // sentence -> translation shown in this run (oldest first)

    private val makers = HashMap<String, String>()  // sentence in known -> what translated it

    /** [translator] null: the one that is known already (the user's own words change nothing about who translated). */
    private fun remember(source: String, translation: String, translator: String? = null) {
        // a later partial of the same job repeats the sentences before it
        if (translator != null && (known[source] != translation || source !in makers)) makers[source] = translator
        known.remove(source)
        known[source] = translation
        while (known.size > KNOWN_MAX) known.keys.first().let { known.remove(it); makers.remove(it) }
    }
    private var pending: Boolean? = true  // translate what is already on screen; true = final OCR
    private var lastNow = 0
    @Volatile
    var running = true  // read by the engine before each request, too
        private set
    var ocrJob = -1
        private set

    /** Our overlays end up in the captured frames (full-screen capture): ignore our own redraws. */
    var overlaysInCapture = false

    /** False from the moment our own screen opens until a read begun and finished with it closed. */
    var showsGame = true
        private set
    private var ownTimes = own.times  // of our own screen, seen last

    /**
     * True: another app than a game is in front. What is shown goes, and nothing is read, translated or told until a game
     * is back, whose screen is then read at once.
     */
    @Volatile
    var away = false  // read by the engine before each request, too
        set(value) {
            if (field == value) return
            field = value
            if (value) {
                clearBlocks()
                reads.clear()  // what still arrives was read or translated for the screen that is gone
                requests.clear()
                ocrJob = -1
            } else pending = true
        }

    /** Is our own screen open? One that came and went since the last look counts for [showsGame], too. */
    private fun ownOpen(): Boolean {
        if (own.open || own.times != ownTimes) showsGame = false
        ownTimes = own.times
        return own.open
    }

    private fun begun(final: Boolean): Read {
        ownOpen()
        return Read(final, own.mark())
    }

    /** Translations shown last (for "edit the last translation"). */
    var lastSegments: List<Segment> = emptyList()
        private set

    fun nextDelayMs(): Int = machine.nextDelayMs()

    fun owns(jobId: Int): Boolean = jobId == ocrJob || jobId in reads || jobId in requests

    fun stop() {
        running = false
        ocrJob = -1
        reads.clear(); requests.clear(); blocks.clear()
        pending = null
    }

    /** Our own overlay changed the screen: the next frame is only a new reference. */
    fun overlayChanged() = machine.onOverlayChanged()

    fun onFrame(nowMs: Int, diff: Float) {
        lastNow = nowMs
        if (!running || away) return
        when (machine.onFrame(nowMs, diff)) {
            LiveAction.OCR -> {
                pending = machine.final || pending == true
                if (!machine.final) machine.rearm(nowMs)  // max_wait: a final read must still follow when still
            }
            LiveAction.PARTIAL -> if (ocrJob == -1 && pending == null) pending = false
            LiveAction.WAIT -> Unit
        }
        ownOpen()  // a read that runs now may show it
        val p = pending ?: return
        if (scope == "screen" && !limiter.allow(nowMs)) return
        pending = null
        val id = host.requestOcr(p)
        reads[id] = begun(p)
        ocrJob = id
    }

    fun onOcrDone(jobId: Int, perRegion: List<List<Paragraph>?>, nowMs: Int = lastNow) {
        val read = reads.remove(jobId) ?: return
        if (!running) return
        val final = read.final
        if (!ownOpen()) showsGame = own.closedSince(read.own)
        if (jobId == ocrJob) ocrJob = -1
        val request = mutableListOf<Item>()
        perRegion.take(regionCount).forEachIndexed { i, paragraphs ->
            if (paragraphs == null) return@forEachIndexed
            val seen = paragraphs.filter(LiveFilter::worthTranslating)  // no OCR noise / labels
            val found = findSubtitle(subtitles, seen)
            if (found != null) {  // a passage of the subtitles: drawn as it is, nothing to translate
                showSubtitle(i, found)
                return@forEachIndexed
            }
            dropSubtitle(i)
            val d = trackers[i].update(seen)
            val carry = HashMap<String, String>()  // translations of blocks that only got a new key
            val told = HashSet<String>()  // those of them already reported
            for (b in d.removed) {
                blocks.remove(i to b.key)?.let { old ->
                    for ((k, shown) in old.shown) {
                        carry[shown.first] = shown.second
                        if (k to shown.first in old.told) told += shown.first
                    }
                }
                host.removeBlock(i, b.key)
                changedOverlay()
            }
            // same text for KEPT_FINAL_MS: stopped typing, even while the screen animates (and not just faded in)
            val kept = d.kept.filter { b -> blocks[i to b.key]?.let { nowMs - it.stableSince >= KEPT_FINAL_MS } == true }
                .map { it.key }.toSet()
            for (b in d.added + d.grown + d.kept) request += updateBlock(i, b.key, b.paragraph, final || b.key in kept, carry, told, nowMs)
        }
        request(request)
    }

    /**
     * The region shows a passage of the subtitles: one block over its text, in place of machine translations. The
     * tracker starts over, so the blocks are translated again when the text is no longer in the file.
     */
    private fun showSubtitle(i: Int, found: SubtitleFound) {
        for (k in blocks.keys.filter { it.first == i && it.second != SUBS }) {
            blocks.remove(k)
            host.removeBlock(i, k.second)
            changedOverlay()
        }
        trackers[i].clear()
        val st = blocks.getOrPut(i to SUBS) { BlockState() }
        st.kind = Kind.TEXT
        st.subs = true
        if (found.lineHeight > 0) st.lineHeight = steadySize(st.lineHeight, found.lineHeight)
        st.linePitch = if (found.linePitch > 0) steadySize(st.linePitch, found.linePitch) else 0f
        st.angle = found.angle
        // another passage gets its own box (steadyBox only grows: a short one would keep a tall box)
        st.box = if (st.entry != found.match.entry) found.box.copyOf() else steadyBox(st.box, found.box)
        st.entry = found.match.entry
        st.sentences = listOf(found.match.text)
        st.done = 1
        draw(i, SUBS)
        // the texts, not the entry number: another file may be attached meanwhile
        st.passage = subtitles?.file?.entries?.getOrNull(found.match.entry)?.let { it.en to it.vi }
        report(st)
    }

    private fun dropSubtitle(i: Int) {
        if (blocks.remove(i to SUBS) != null) {
            host.removeBlock(i, SUBS)
            changedOverlay()
        }
    }

    private fun request(request0: List<Item>) {
        if (request0.isEmpty()) return
        val request = request0.sortedBy { it.region }  // region order = the engine's flattened order
        val groups = List(regionCount) { mutableListOf<Paragraph>() }
        for (it in request) {
            val b = blocks.getValue(it.region to it.key).box
            groups[it.region].add(Paragraph(Kind.TEXT, it.source, listOf(it.source), b[0], b[1], b[2], b[3]))
        }
        submitting = true
        val id = try {
            host.requestTranslate(groups, speakerFor(request.first()))
        } finally {
            submitting = false
        }
        requests[id] = request
        if (resend) {
            resend = false
            resendMissing()
        }
    }

    /**
     * The scene went away (a fade to black / loading screen): take every translation off the screen. The memo of
     * shown translations stays, so the same lines come back at once without a new translation.
     */
    fun clearBlocks() {
        for ((k, _) in blocks) host.removeBlock(k.first, k.second)
        blocks.clear()
        trackers.forEach { it.clear() }
    }

    /** The nearest name block above the item's text block in its region (or the only name there). */
    private fun speakerFor(item: Item): String? {
        val top = blocks[item.region to item.key]?.box?.get(1) ?: return null
        val names = blocks.entries.filter { (k, st) -> k.first == item.region && st.kind == Kind.NAME && st.sentences.isNotEmpty() }
            .map { it.value.box to it.value.sentences[0] }
        val above = names.filter { it.first[3] <= top + 5 }
        val pick = above.maxByOrNull { it.first[3] } ?: names.singleOrNull()
        return pick?.second
    }

    /**
     * After a superseded translation: the job that replaced it does not carry its sentences, so send one job with
     * both, which replaces it in turn; when that one is replaced nothing is missing any more (no ping-pong).
     */
    private fun resendMissing() {
        val m = missing()
        if (m.isEmpty()) return
        val newest = requests.keys.maxOrNull()?.let { requests.getValue(it) }.orEmpty()
        // the newest job's blocks may be gone since (removed, or their region now shows subtitles)
        request(m + newest.filter { it !in m && (it.region to it.key) in blocks })
    }

    private fun updateBlock(i: Int, key: String, p: Paragraph, final: Boolean, carry: Map<String, String>,
                            told: Set<String>, nowMs: Int): List<Item> {
        val st = blocks.getOrPut(i to key) { BlockState() }
        st.kind = p.kind
        // OCR line heights / boxes jitter between reads: translations jumped up and down and changed size
        if (p.lineHeight > 0) st.lineHeight = steadySize(st.lineHeight, p.lineHeight)
        st.linePitch = if (p.linePitch > 0) steadySize(st.linePitch, p.linePitch) else 0f
        st.angle = p.angle
        st.box = steadyBox(st.box, floatArrayOf(p.left, p.top, p.right, p.bottom))
        if (p.kind == Kind.NAME) {
            st.sentences = listOf(p.text)
            st.done = 1
            draw(i, key)
            return emptyList()
        }
        // a jittery read of the same text does not restart the 1.5 s
        if (p.sentences.map(SentenceGate::ocrKey) != st.sentences.map(SentenceGate::ocrKey) || st.sentences.isEmpty()) st.stableSince = nowMs
        st.done = SentenceGate.done(p.sentences, st.sentences.ifEmpty { null }, final)
        st.sentences = p.sentences
        st.shown.keys.removeAll { k ->  // a jittery read keeps its translation (no re-request)
            k >= st.sentences.size || SentenceGate.ocrKey(st.sentences[k]) != SentenceGate.ocrKey(st.shown.getValue(k).first)
        }
        for (k in 0 until st.done) {
            val src = st.sentences[k]
            val tr = carry[src] ?: known[src]
            if (k !in st.shown && tr != null) {
                st.shown[k] = src to tr
                if (src in told) st.told += k to src
            }
        }
        draw(i, key)
        report(st)
        return (0 until st.done).map { Item(i, key, it, st.sentences[it]) }
            .filter { it.index !in st.shown && it !in inflight }
    }

    private fun draw(i: Int, key: String) {
        val st = blocks[i to key] ?: return
        val text = if (st.kind == Kind.NAME || st.subs) st.sentences.firstOrNull().orEmpty()
        else (0 until st.done).mapNotNull { st.shown[it]?.second }.joinToString(" ")
        if (text == st.drawn && st.box.contentEquals(st.drawnBox) &&
            (text.isEmpty() || !host.hasNewBlockStyle(i, key, st.box, st.kind, st.lineHeight, st.angle))) return
        st.drawn = text
        st.drawnBox = st.box.copyOf()
        if (text.isEmpty()) host.removeBlock(i, key) else host.setBlock(i, key, text, st.box, st.kind, st.lineHeight, st.angle, st.linePitch)
        changedOverlay()
    }

    /** Tell onSentence about the sentences [draw] shows, once per (block, index, source). Runs on every read. */
    private fun report(st: BlockState) {
        if (ownOpen() || !showsGame) return  // not told, so it can still be reported later
        val passage = st.passage
        if (st.subs && passage != null && passage != st.toldPassage) {
            st.toldPassage = passage
            onSentence(passage.first, passage.second, "subtitle", "")
        }
        if (st.kind != Kind.TEXT || st.subs) return  // a name may have been read as text before
        for (k in 0 until st.done) {
            val (source, translation) = st.shown[k] ?: continue
            if (st.told.add(k to source)) onSentence(source, translation, "text", makers[source].orEmpty())
        }
        if (st.told.size > TOLD_MAX) st.told.retainAll(st.shown.map { (k, v) -> k to v.first }.toSet())
    }

    private fun changedOverlay() {
        if (overlaysInCapture) machine.onOverlayChanged()
    }

    /** [translator]: what made the newest sentence of [perRegion]. */
    fun onPartial(jobId: Int, perRegion: List<List<Segment>>, translator: String = "") {
        val request = requests[jobId] ?: return
        if (!running) return
        val flat = perRegion.flatten()
        val touched = LinkedHashSet<Pair<Int, String>>()
        request.zip(flat).forEach { (item, seg) ->
            val st = blocks[item.region to item.key] ?: return@forEach
            val tr = seg.translation
            if (tr.isNullOrEmpty() || tr == "…" || item.index >= st.sentences.size || st.sentences[item.index] != item.source ||
                seg.source != item.source) return@forEach
            st.shown[item.index] = item.source to (fixed[item.source] ?: tr)
            remember(item.source, st.shown.getValue(item.index).second, translator)
            touched += item.region to item.key
        }
        touched.forEach { (i, key) ->
            draw(i, key)
            blocks[i to key]?.let(::report)
        }
        lastSegments = flat
    }

    /** Every translated sentence on screen now (for "edit the last translation"). */
    fun shownSegments(): List<Segment> = blocks.values.filter { it.kind == Kind.TEXT && !it.subs }.flatMap { st ->
        (0 until st.done).mapNotNull { k ->
            st.shown[k]?.let { (src, tr) -> Segment(Kind.TEXT, src, tr, st.box[0], st.box[1], st.box[2], st.box[3]) }
        }
    }

    /** What is drawn over the frame now: one segment per block, names without a translation (as in a one-shot result). */
    fun drawnSegments(): List<Segment> = blocks.values.filter { it.drawn.isNotEmpty() }.map { st ->
        val name = st.kind == Kind.NAME
        val shown = if (name || st.subs) emptyList() else (0 until st.done).mapNotNull { st.shown[it] }
        Segment(st.kind, st.sentences.joinToString(" "), st.drawn.takeIf { !name }, st.box[0], st.box[1], st.box[2], st.box[3],
            st.angle, st.lineHeight, st.linePitch, shown, st.passage.takeIf { st.subs })
    }

    /** Tests only: the most sentences one block remembers as reported. */
    internal fun toldMax(): Int = blocks.values.maxOfOrNull { it.told.size } ?: 0

    /** The user fixed a sentence: redraw every block showing it. */
    fun applyCorrection(source: String, corrected: String) {
        fixed[source] = corrected
        if (source in known) remember(source, corrected)
        for ((key, st) in blocks) {
            val hit = st.shown.filterValues { it.first == source }.keys
            if (hit.isEmpty()) continue
            hit.forEach { st.shown[it] = source to corrected }
            draw(key.first, key.second)
        }
    }

    /** Done: the job no longer counts as running. */
    fun onJobEnded(jobId: Int) {
        requests.remove(jobId)
    }

    /** Finished sentences that are neither shown nor being translated. */
    private fun missing(): List<Item> = blocks.entries.filter { it.value.kind == Kind.TEXT && !it.value.subs }.flatMap { (k, st) ->
        (0 until st.done).map { Item(k.first, k.second, it, st.sentences[it]) }.filter { it.index !in st.shown && it !in inflight }
    }

    /**
     * Failed / superseded. A superseded translation is asked again at once (the screen may stay still now that
     * the line is complete); after a real error the sentences wait for the next OCR.
     */
    fun onJobFailed(jobId: Int, superseded: Boolean = false) {
        if (reads.remove(jobId)?.final == true && running) pending = true  // the final read was lost: read again
        if (jobId == ocrJob) ocrJob = -1
        val wasTranslation = jobId in requests
        onJobEnded(jobId)
        if (wasTranslation && superseded && running) {
            if (submitting) resend = true else resendMissing()  // the new job registers first, then we resend
        }
    }

    /** Tests only: pretend an OCR job [id] was requested. */
    fun debugExpectOcr(id: Int, final: Boolean) {
        reads[id] = begun(final)
        ocrJob = id
    }

    private companion object {
        const val SIZE_STEADY = 0.30f

        /** Same as windows/app/live/style.steady_font: only a real change of the source size (> 30 %) is followed. */
        fun steadySize(old: Float, new: Float): Float =
            if (old <= 0f) new else if (kotlin.math.abs(new - old) <= SIZE_STEADY * old) old else new

        /**
         * Same as style.steady_box: a read whose top-left is within max(8 px, 0.35 x the line height) of the old one
         * keeps the old top-left and may only grow right / down; a larger shift is a block that really moved.
         */
        fun steadyBox(old: FloatArray, new: FloatArray): FloatArray {
            if (old.all { it == 0f }) return new
            val tol = maxOf(8f, 0.35f * (old[3] - old[1]))
            if (kotlin.math.abs(new[0] - old[0]) > tol || kotlin.math.abs(new[1] - old[1]) > tol) return new
            return floatArrayOf(old[0], old[1], maxOf(old[2], new[2]), maxOf(old[3], new[3]))
        }
    }
}
