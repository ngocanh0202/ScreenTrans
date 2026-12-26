package dev.screentrans.core.history

import screentrans.text.Segment
import screentrans.text.sentenceSegments
import java.util.concurrent.atomic.AtomicBoolean
import java.util.logging.Logger

/** A one-shot translation from its press to its result; [F]: the frame it reads. */
class OneShot<F>(
    /** The game it was sent for, whatever is in front when the result arrives. */
    val game: String,
    val frame: F,
    /** (l, t, r, b) in [frame]; empty: the whole screen. */
    val regions: List<IntArray>,
    /** [frame] may show ScreenTrans itself. */
    val ownScreen: Boolean = false,
    /** Names its translator if the engine never does; called inside the recorder's post. */
    val translator: () -> String,
) {
    internal val shown = mutableListOf<Segment>()          // full screen: what the layer shows so far
    internal val fixes = LinkedHashMap<String, String>()   // corrections of this game saved while the job runs
}

/**
 * Turns translation results into history rows, each for the game its job was sent for. Same rules as `_record*` in
 * windows/app/main.py. One thread calls it (the app's main thread); the history itself is only touched in [post], which
 * must run its blocks one at a time and in order. Whatever goes wrong there never stops a translation, and the log never
 * says which text or game it was.
 */
class HistoryRecorder<F>(
    private val post: (() -> Unit) -> Unit,
    private val store: () -> HistoryStore,
    /** The translator the engine reported for a mode ("one_shot" | "live"), null until it has. */
    private val used: (mode: String) -> String?,
    /** A game got a translation; called inside [post]. */
    private val translated: (game: String) -> Unit = {},
    /** ScreenTrans' own screen is open: no result counts. (Live asks by itself, see LiveSession.) */
    private val ownScreen: () -> Boolean = { false },
) {
    companion object {
        /** The engine holds two at once, one running and one waiting; more are jobs whose end was never heard of. */
        const val MAX_JOBS = 4
        private val log: Logger = Logger.getLogger(HistoryRecorder::class.java.name)
    }

    private class Row(val source: String, val translation: String, val kind: String)

    private val jobs = LinkedHashMap<Int, OneShot<F>>()  // oldest first
    private val failed = AtomicBoolean()

    fun sent(jobId: Int, job: OneShot<F>) {
        jobs[jobId] = job
        while (jobs.size > MAX_JOBS) jobs.remove(jobs.keys.first())
    }

    fun gameOf(jobId: Int): String? = jobs[jobId]?.game

    /** One more [segment] of a full-screen job is on its layer. */
    fun partial(jobId: Int, segment: Segment) {
        jobs[jobId]?.shown?.add(segment)
    }

    /**
     * The job ended with [segments]. Returns it when they were recorded: [onScreen], translated, and not of
     * ScreenTrans' own screen.
     */
    fun done(jobId: Int, segments: List<Segment>, onScreen: Boolean = true): OneShot<F>? {
        val job = jobs.remove(jobId) ?: return null
        if (!onScreen || job.ownScreen || ownScreen()) return null
        val rows = segments.flatMap { seg ->
            val passage = seg.passage
            if (passage != null) listOf(Row(passage.first, passage.second, "subtitle"))
            else sentenceSegments(listOf(seg)).mapNotNull { s -> s.translation?.let { Row(s.source, it, "text") } }
        }
        if (rows.isEmpty()) return null
        record(job.game, "one_shot", rows, job.translator)
        edit(job.game, job.fixes)  // the job may have translated them before they were corrected
        return job
    }

    /** The job failed: what was translated before stays on its layer. Returns what [done] does, with those segments. */
    fun failed(jobId: Int, onScreen: Boolean): Pair<OneShot<F>, List<Segment>>? {
        val shown = jobs[jobId]?.shown ?: return null
        return done(jobId, shown, onScreen)?.let { it to shown }
    }

    /** The job's result is not shown. */
    fun dropped(jobId: Int) {
        jobs.remove(jobId)
    }

    /** The onSentence of one Live run: bound to its game, whatever the user turns to later. */
    fun live(game: String, translator: () -> String): (String, String, String) -> Unit =
        { source, translation, kind -> record(game, "live", listOf(Row(source, translation, kind)), translator) }

    /** The user corrected sentences (source to translation) of [game]. */
    fun edited(game: String, fixes: Map<String, String>) {
        jobs.values.filter { it.game == game }.forEach { it.fixes += fixes }
        edit(game, fixes)
    }

    private fun record(game: String, mode: String, rows: List<Row>, translator: () -> String) {
        val reported = used(mode)  // now: another game may have replaced it when the block runs
        post {
            var engine = reported.orEmpty()
            if (reported == null && rows.any { it.kind != "subtitle" }) safely { engine = translator() }
            safely {
                val s = store()
                for (r in rows) s.add(game, r.source, r.translation, if (r.kind == "subtitle") "" else engine, mode, r.kind)
            }
            safely { translated(game) }
        }
    }

    private fun edit(game: String, fixes: Map<String, String>) {
        if (fixes.isEmpty()) return
        post { safely { store().let { s -> fixes.forEach { (source, text) -> s.edit(game, source, text) } } } }
    }

    private fun safely(work: () -> Unit) {
        try {
            work()
        } catch (e: Throwable) {  // also OutOfMemoryError: the text on screen matters more
            // once: Live would log every sentence. Not the message: it can hold the text.
            if (failed.compareAndSet(false, true)) log.warning("history: failed (${e.javaClass.simpleName})")
        }
    }
}
