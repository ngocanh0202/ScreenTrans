package dev.screentrans.core.history

import org.junit.jupiter.api.AfterEach
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import screentrans.text.Kind
import screentrans.text.Segment
import java.io.File
import java.util.concurrent.atomic.AtomicInteger
import java.util.logging.Handler
import java.util.logging.LogRecord
import java.util.logging.Logger
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** What the app records and for which game; the same cases as the history part of windows/tests/test_app.py. */
class HistoryRecorderTest {
    @TempDir
    lateinit var tmp: File
    private val ticks = AtomicInteger()
    private val store by lazy { HistoryStore(File(tmp, "history"), clock = { ticks.incrementAndGet().toDouble() }) }
    private val queue = ArrayDeque<() -> Unit>()
    private val translated = mutableListOf<String>()
    private var own = false
    private val recorder = HistoryRecorder<String>({ queue += it }, { store }, { translated += it }, { own })

    private fun job(game: String, own: Boolean = false) = OneShot(game, "frame of $game", emptyList(), own)

    @AfterEach
    fun close() = store.close()

    private fun runQueue() { while (queue.isNotEmpty()) queue.removeFirst()() }

    private fun text(vararg sentences: Pair<String, String>) = Segment(Kind.TEXT, sentences.joinToString(" ") { it.first },
        sentences.joinToString(" ") { it.second }, 0f, 0f, 10f, 10f, sentences = sentences.toList())

    /** Oldest first. */
    private fun rows(game: String) = store.entries(game).reversed().map { Triple(it.source, it.translation, it.kind) }

    @Test
    fun `a one-shot result is one row per sentence, without names, and a subtitle is its whole passage`() {
        recorder.sent(1, job("a.game"))
        recorder.done(1, listOf(
            Segment(Kind.NAME, "Keeper", null, 0f, 0f, 1f, 1f),
            text("Hello." to "Chào.", "Go north." to "Đi về phía bắc."),
            Segment(Kind.TEXT, "part of", "một phần", 0f, 0f, 1f, 1f, passage = "The whole passage." to "Cả đoạn."),
            Segment(Kind.TEXT, "Not translated.", null, 0f, 0f, 1f, 1f),
        ), "Gemini")
        assertTrue(store.entries("a.game").isEmpty())  // nothing on the caller's thread
        runQueue()
        assertEquals(listOf(Triple("Hello.", "Chào.", "text"), Triple("Go north.", "Đi về phía bắc.", "text"),
            Triple("The whole passage.", "Cả đoạn.", "subtitle")), rows("a.game"))
        assertEquals(listOf("Gemini", "Gemini", ""), store.entries("a.game").reversed().map { it.engine })
        assertEquals(setOf("one_shot"), store.entries("a.game").map { it.mode }.toSet())
        assertEquals(listOf("a.game"), translated)
    }

    @Test
    fun `a result belongs to the game it was sent for and is recorded once`() {
        recorder.sent(1, job("a.game"))
        recorder.sent(2, job("b.game"))
        recorder.done(2, listOf(text("Two." to "Hai.")), "opus")
        recorder.done(1, listOf(text("One." to "Một.")), "opus")
        recorder.done(1, listOf(text("Again." to "Lại.")), "opus")
        recorder.done(7, listOf(text("Unknown job." to "Lạ.")), "opus")
        runQueue()
        assertEquals(listOf("One."), rows("a.game").map { it.first })
        assertEquals(listOf("Two."), rows("b.game").map { it.first })
        assertEquals("opus", store.entries("a.game").single().engine)
    }

    @Test
    fun `a dropped job and a result without text record nothing`() {
        recorder.sent(1, job("a.game"))
        recorder.dropped(1)
        recorder.done(1, listOf(text("One." to "Một.")), "opus")
        recorder.sent(2, job("a.game"))
        recorder.done(2, listOf(Segment(Kind.NAME, "Keeper", null, 0f, 0f, 1f, 1f)), "opus")
        runQueue()
        assertTrue(store.games().isEmpty())
        assertTrue(translated.isEmpty())
    }

    @Test
    fun `live sentences go to the game Live was started for`() {
        val a = recorder.live("a.game")
        a("Hello.", "Chào.", "text", "opus")
        val b = recorder.live("b.game")
        a("Go north.", "Đi về phía bắc.", "text", "OpenAI")
        b("The whole passage.", "Cả đoạn.", "subtitle", "")
        runQueue()
        assertEquals(listOf("opus", "OpenAI"), store.entries("a.game").reversed().map { it.engine })
        assertEquals(listOf(""), store.entries("b.game").map { it.engine })
        assertEquals(setOf("live"), store.entries("a.game").map { it.mode }.toSet())
        assertEquals(listOf("a.game", "a.game", "b.game"), translated)
    }

    @Test
    fun `a correction edits its own game and wins over a job still running for it`() {
        for (game in listOf("a.game", "b.game")) recorder.live(game)("Hello.", "Xin chào.", "text", "")
        recorder.sent(1, job("a.game"))
        recorder.sent(2, job("b.game"))
        recorder.edited("a.game", mapOf("Hello." to "Chào bạn."))
        for (id in 1..2) recorder.done(id, listOf(text("Hello." to "Xin chào.", "Bye." to "Tạm biệt.")), "opus")
        runQueue()
        val a = store.entries("a.game").associateBy { it.source }
        assertEquals("Chào bạn." to true, a.getValue("Hello.").let { it.translation to it.edited })
        assertEquals(false, a.getValue("Bye.").edited)
        assertEquals("Xin chào." to false, store.entries("b.game").first { it.source == "Hello." }.let { it.translation to it.edited })
    }

    @Test
    fun `a broken history is logged once, without the text or the game, and never reaches the caller`() {
        val records = mutableListOf<LogRecord>()
        val log = Logger.getLogger(HistoryRecorder::class.java.name)
        val handler = object : Handler() {
            override fun publish(record: LogRecord) { records += record }
            override fun flush() = Unit
            override fun close() = Unit
        }
        log.addHandler(handler)
        log.useParentHandlers = false
        try {
            val broken = HistoryRecorder<String>({ it() }, { throw IllegalStateException("Hello. a.game") }, { translated += it })
            broken.sent(1, job("a.game"))
            broken.done(1, listOf(text("Hello." to "Chào.")), "opus")
            broken.live("a.game")("Hello.", "Chào.", "text", "opus")
            broken.edited("a.game", mapOf("Hello." to "Chào."))
        } finally {
            log.removeHandler(handler)
            log.useParentHandlers = true
        }
        assertEquals(listOf("history: failed (IllegalStateException)"), records.map { it.message })
        assertTrue(records.all { it.thrown == null })
        assertEquals(listOf("a.game", "a.game"), translated)  // the last game does not depend on the history
    }

    @Test
    fun `each block of a full screen keeps the translator that made it`() {
        recorder.sent(1, job("a.game"))
        val first = text("Hello." to "Chào.")
        val second = text("Go north." to "Đi về phía bắc.")
        recorder.partial(1, first, "Gemini")
        recorder.partial(1, second, "opus")  // the server failed half way
        recorder.done(1, listOf(first, second), "opus")
        runQueue()
        assertEquals(listOf("Hello." to "Gemini", "Go north." to "opus"), store.entries("a.game").reversed().map { it.source to it.engine })
    }

    @Test
    fun `a result that is not on screen any more is not recorded`() {
        recorder.sent(1, job("a.game"))
        assertNull(recorder.done(1, listOf(text("Hello." to "Chào.")), "opus", onScreen = false))
        recorder.sent(2, job("a.game"))
        recorder.partial(2, text("Hello." to "Chào."), "opus")
        assertNull(recorder.failed(2, onScreen = false))
        runQueue()
        assertTrue(store.games().isEmpty())
        assertTrue(translated.isEmpty())
    }

    @Test
    fun `a failed full screen job keeps what its layer shows`() {
        recorder.sent(1, job("a.game"))
        val seg = text("Hello." to "Chào.")
        recorder.partial(1, seg, "opus")
        val (job, shown) = recorder.failed(1, onScreen = true)!!
        assertEquals("frame of a.game" to listOf(seg), job.frame to shown)
        assertNull(recorder.failed(1, onScreen = true))
        runQueue()
        assertEquals(listOf("Hello."), rows("a.game").map { it.first })
    }

    @Test
    fun `nothing of our own screen is recorded`() {
        val result = listOf(text("Hello." to "Chào."))
        recorder.sent(1, job("a.game"))
        own = true  // opened while the job ran
        assertNull(recorder.done(1, result, "opus"))
        own = false
        recorder.sent(2, job("a.game", own = true))  // closed again before the result
        assertNull(recorder.done(2, result, "opus"))
        runQueue()
        assertTrue(store.games().isEmpty())
        assertTrue(translated.isEmpty())
        recorder.sent(3, job("a.game"))
        assertEquals("frame of a.game", recorder.done(3, result, "opus")?.frame)
    }

    @Test
    fun `jobs whose end is never heard of do not pile up`() {
        for (id in 1..50) recorder.sent(id, job("a.game"))
        val kept = (1..50).filter { recorder.gameOf(it) != null }
        assertEquals((51 - HistoryRecorder.MAX_JOBS..50).toList(), kept)
    }
}
