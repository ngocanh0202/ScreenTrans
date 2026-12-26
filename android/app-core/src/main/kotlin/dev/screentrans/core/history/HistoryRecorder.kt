package dev.screentrans.core.history

import screentrans.text.Segment
import screentrans.text.sentenceSegments
import java.util.concurrent.atomic.AtomicBoolean
import java.util.logging.Logger

/**
 * Turns translation results into history rows, each for the game its job was sent for. Same rules as `_record*` in
 * windows/app/main.py. One thread calls it (the app's main thread); the history itself is only touched in [post], which
 * must run its blocks one at a time and in order. Whatever goes wrong there never stops a translation, and the log never
 * says which text or game it was.
 */
class HistoryRecorder(
    private val post: (() -> Unit) -> Unit,
    private val store: () -> HistoryStore,
    /** The translator the engine reported for a mode ("one_shot" | "live"), null until it has. */
    private val used: (mode: String) -> String?,
    /** A game got a translation; called inside [post]. */
    private val translated: (game: String) -> Unit = {},
) {
    private class Job(val game: String, val translator: () -> String) {
        val fixes = LinkedHashMap<String, String>()  // corrections of this game saved while the job runs
    }

    private class Row(val source: String, val translation: String, val kind: String)

    private val jobs = HashMap<Int, Job>()
    private val failed = AtomicBoolean()

    /** A one-shot job starts for [game]; [translator] names its translator if the engine never does (inside [post]). */
    fun sent(jobId: Int, game: String, translator: () -> String) {
        jobs[jobId] = Job(game, translator)
    }

    /** The job's [segments] are on screen. */
    fun done(jobId: Int, segments: List<Segment>) {
        val job = jobs.remove(jobId) ?: return
        val rows = segments.flatMap { seg ->
            val passage = seg.passage
            if (passage != null) listOf(Row(passage.first, passage.second, "subtitle"))
            else sentenceSegments(listOf(seg)).mapNotNull { s -> s.translation?.let { Row(s.source, it, "text") } }
        }
        record(job.game, "one_shot", rows, job.translator)
        edit(job.game, job.fixes)  // the job may have translated them before they were corrected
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
        if (rows.isEmpty()) return
        val reported = used(mode)  // now: another game may have replaced it when the block runs
        post {
            safely {
                val s = store()
                val engine = if (rows.all { it.kind == "subtitle" }) "" else reported ?: translator()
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

    private companion object {
        val log: Logger = Logger.getLogger(HistoryRecorder::class.java.name)
    }
}
