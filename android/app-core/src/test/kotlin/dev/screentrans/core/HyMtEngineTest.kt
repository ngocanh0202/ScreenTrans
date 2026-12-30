package dev.screentrans.core

import dev.screentrans.core.model.CANNOT_LOAD
import dev.screentrans.core.model.HelperFailed
import dev.screentrans.core.model.HyMt
import dev.screentrans.core.model.OnDeviceHelper
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Test
import screentrans.text.Glossary
import screentrans.text.Kind
import screentrans.text.Line
import screentrans.text.Paragraph
import screentrans.text.Pipeline
import screentrans.text.SentenceTranslator
import screentrans.text.TranslationCache
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** Hy-MT3 on the phone: one-shot only, Marian for Live and whenever the helper fails. */
@OptIn(ExperimentalCoroutinesApi::class)
class HyMtEngineTest {
    private class Helper : OnDeviceHelper {
        override val modelId = HyMt.MODEL_ID
        override var running = false
        val asked = mutableListOf<String>()
        var failOn: String? = null
        var stops = 0
        var during: () -> Unit = {}
        override fun translate(texts: List<String>, wanted: () -> Boolean): List<String> {
            running = true
            return texts.map {
                asked += it
                during()
                if (!running || !wanted() || failOn?.let { bad -> bad in it } == true) throw HelperFailed("gone")
                "HY $it"
            }
        }
        override fun stop() { stops++; running = false }
    }

    private val helpers = mutableListOf<Helper>()
    private val lines = (0 until 3).map { Line("Line number $it.", 26f, 100f + 200 * it, 300f, 31f) }

    private inner class Run(scope: TestScope) {
        val scheduler = scope.testScheduler
        val events: MutableList<EngineEvent> = mutableListOf()
        val engine = TranslationEngine({
            val helper = Helper().also { helpers += it }
            EngineBundle(ocr = { _: String -> lines },
                pipeline = Pipeline(SentenceTranslator { t -> t.map { "VI $it" } }, "opus", Glossary(emptyList()), TranslationCache(100)),
                localFor = { m -> SentenceTranslator { t -> t.map { "BIG $it" } } to m }, helper = helper)
        }, scope, StandardTestDispatcher(scheduler))

        init {
            scope.backgroundScope.launch(UnconfinedTestDispatcher(scheduler)) { engine.events.collect { events.add(it) } }
            engine.start()
            idle()
        }

        val helper get() = helpers.last()
        fun game(id: Int, provider: String = "hy-mt3", game: String = "g", model: String = "big") =
            engine.submit(EngineJob(id, false, null, control = EngineControl.SetGame(emptyList(), emptyMap(), game, provider, model)))
        fun shot(id: Int, full: Boolean = true) = engine.submit(EngineJob(id, full, "img"))
        fun live(id: Int, text: String) = engine.submit(EngineJob(id, false, null,
            liveParagraphs = listOf(listOf(Paragraph(Kind.TEXT, text, listOf(text), 26f, 78f, 526f, 109f)))))
        fun idle() = scheduler.advanceUntilIdle()
        fun shown(id: Int) = events.filterIsInstance<EngineEvent.Done>().single { it.jobId == id }.segments.map { it.translation }
        fun by(id: Int) = events.filterIsInstance<EngineEvent.Done>().single { it.jobId == id }.translator
        val ready get() = events.filterIsInstance<EngineEvent.SegmentReady>().map { it.segment.translation }
        val told get() = events.filterIsInstance<EngineEvent.Translator>().map { Triple(it.name, it.fallback, it.reason) }
        val soFar get() = events.filterIsInstance<EngineEvent.SoFar>().map { e -> e.segments.map { it.translation } }
        val failed get() = events.filterIsInstance<EngineEvent.JobFailed>().map { it.jobId to it.why }
        val notices get() = events.filterIsInstance<EngineEvent.Notice>().map { it.message }
    }

    private fun engine(body: suspend TestScope.(Run) -> Unit) = runTest { body(Run(this)) }

    @Test
    fun `one-shot uses it and says it loads the first time`() = engine { run ->
        run.game(1); run.shot(2); run.shot(3, full = false); run.idle()
        assertEquals(List(3) { "HY Line number $it." }, run.shown(3))
        assertEquals("Tencent Hy-MT3-1.8B", run.by(3))
        assertEquals(listOf("Đang nạp Tencent Hy-MT3-1.8B…"), run.notices)
        assertEquals(emptyList(), run.told)
    }

    @Test
    fun `Live uses the Marian model of the game and never starts it`() = engine { run ->
        run.game(1); run.live(2, "Hello."); run.idle()
        assertEquals(listOf<String?>("BIG Hello."), run.shown(2))
        assertEquals("big", run.by(2))
        assertTrue(run.helper.asked.isEmpty() && run.notices.isEmpty() && run.told.isEmpty())
    }

    @Test
    fun `a failure half way goes on with Marian, once told, nothing shown twice`() = engine { run ->
        run.game(1)
        run.idle()
        run.helper.failOn = "number 1"
        run.shot(2); run.idle()
        val mixed = listOf<String?>("HY Line number 0.", "BIG Line number 1.", "BIG Line number 2.")
        assertEquals(mixed, run.ready)
        assertEquals(mixed, run.shown(2))
        assertEquals(listOf(Triple("Tencent Hy-MT3-1.8B", "big", CANNOT_LOAD)), run.told)
        run.helper.failOn = null
        run.shot(3, full = false); run.idle()  // tried again, and Marian's words were not kept under its name
        assertEquals(List(3) { "HY Line number $it." }, run.shown(3))
        assertEquals(Triple("Tencent Hy-MT3-1.8B", "", ""), run.told.last())
    }

    @Test
    fun `a failing region is all Marian`() = engine { run ->
        run.game(1); run.idle()
        run.helper.failOn = "number 2"
        run.shot(2, full = false); run.idle()
        assertEquals(List(3) { "BIG Line number $it." }, run.shown(2))
        assertEquals("big", run.by(2))
    }

    @Test
    fun `a region shows each sentence when it is ready, only with the helper`() = engine { run ->
        run.game(1); run.shot(2, full = false); run.idle()
        val all = List(3) { "HY Line number $it." }
        assertEquals((1..3).map { n -> all.take(n) }, run.soFar)
        assertEquals(all, run.shown(2))
        run.game(3, "local"); run.shot(4, full = false); run.idle()
        assertEquals(3, run.soFar.size)
    }

    @Test
    fun `another translator stops it at once, the same one keeps it`() = engine { run ->
        run.game(1); run.shot(2); run.idle()
        run.game(3, game = "other"); run.idle()
        assertEquals(0, run.helper.stops)
        run.helper.during = { run.helper.during = {}; run.game(5, "local", game = "other") }
        run.game(6, game = "other")
        run.shot(4); run.idle()
        run.game(7, "local", game = "other"); run.idle()
        assertTrue(run.helper.stops > 0)
        assertTrue(!run.helper.running)
    }

    @Test
    fun `a job whose translator is taken away ends, it does not go on with Marian`() = engine { run ->
        run.game(1); run.idle()
        run.helper.during = { run.helper.during = {}; run.game(3, "local") }
        run.shot(2); run.idle()
        assertEquals(listOf(2 to TRANSLATOR_CHANGED), run.failed)
        assertEquals(1, run.helper.asked.size)
        assertEquals(emptyList(), run.told)
    }

    @Test
    fun `a newer press does not wait for the rest of the old one`() = engine { run ->
        run.game(1); run.idle()
        run.helper.during = { run.helper.during = {}; run.shot(3) }
        run.shot(2); run.idle()
        assertEquals(listOf(2 to SUPERSEDED), run.failed)
        assertEquals(List(3) { "HY Line number $it." }, run.shown(3))
    }

    @Test
    fun `reload and close leave none running`() = engine { run ->
        run.game(1); run.shot(2); run.idle()
        val old = run.helper
        run.engine.reload(); run.idle()
        assertTrue(old.stops > 0 && helpers.size == 2)
        run.shot(3); run.idle()
        run.engine.close()
        assertTrue(run.helper.stops > 0)  // at once, not after the queue
        run.idle()
    }

    @Test
    fun `little memory left - it stops, and the next translation starts it again`() = engine { run ->
        run.game(1); run.shot(2); run.idle()
        run.engine.freeMemory()
        assertTrue(!run.helper.running)
        run.shot(3, full = false); run.idle()
        assertEquals(List(3) { "HY Line number $it." }, run.shown(3))
        assertEquals(emptyList(), run.told)
    }

    @Test
    fun `it starts just as another translator is chosen or the engine closes - it is stopped all the same`() = engine { run ->
        run.game(1); run.idle()
        run.helper.during = { run.game(3, provider = "local"); run.helper.running = true }
        run.shot(2); run.idle()
        assertTrue(!run.helper.running)
        run.helper.during = {}
        run.game(4); run.idle()
        run.helper.during = { run.engine.close(); run.helper.running = true }
        run.shot(5); run.idle()
        assertTrue(!run.helper.running)
    }
}
