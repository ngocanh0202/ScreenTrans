package dev.screentrans.core

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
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
import kotlin.test.assertIs
import kotlin.test.assertTrue

@OptIn(ExperimentalCoroutinesApi::class)
class TranslationEngineTest {
    private val lines = listOf(
        Line("Druvis Ill", 37f, 13f, 149f, 29f),
        Line("Hello there.", 26f, 78f, 500f, 31f),
        Line("Far below.", 26f, 300f, 300f, 31f),
    )

    private fun bundle(): EngineBundle<String> {
        val tr = SentenceTranslator { texts -> texts.map { "VI $it" } }
        return EngineBundle(ocr = { _: String -> lines }, pipeline = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100)))
    }

    @Test
    fun `needs copy only when the bundled model version changed`() {
        assertTrue(ModelInstall.needsCopy(null, "1"))
        assertEquals(false, ModelInstall.needsCopy("1", "1"))
        assertTrue(ModelInstall.needsCopy("1", "2"))
    }

    @Test
    fun `ready then region job done`() = runTest {
        val engine = TranslationEngine({ bundle() }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        testScheduler.advanceUntilIdle()
        assertEquals(EngineState.Ready, engine.state.value)
        engine.submit(EngineJob(1, fullScreen = false, image = "img"))
        testScheduler.advanceUntilIdle()
        val done = events.filterIsInstance<EngineEvent.Done>().single()
        assertEquals(1, done.jobId)
        assertEquals(listOf(Kind.NAME, Kind.TEXT, Kind.TEXT), done.segments.map { it.kind })
        assertEquals("VI Hello there.", done.segments[1].translation)
    }

    @Test
    fun `full screen job emits segments before done`() = runTest {
        val engine = TranslationEngine({ bundle() }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(EngineJob(7, fullScreen = true, image = "img"))
        testScheduler.advanceUntilIdle()
        val segs = events.filterIsInstance<EngineEvent.SegmentReady>()
        assertEquals(listOf("Druvis III", "Hello there.", "Far below."), segs.map { it.segment.source })
        assertTrue(events.indexOf(segs.last()) < events.indexOfFirst { it is EngineEvent.Done })
    }

    @Test
    fun `waiting jobs are superseded by the newest`() = runTest {
        val engine = TranslationEngine({ bundle() }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        testScheduler.runCurrent()
        engine.submit(EngineJob(1, false, "a"))
        engine.submit(EngineJob(2, false, "b"))
        engine.submit(EngineJob(3, false, "c"))
        engine.start()  // jobs submitted before the model is ready are kept (newest only)
        testScheduler.advanceUntilIdle()
        assertEquals(listOf(1, 2), events.filterIsInstance<EngineEvent.JobFailed>().filter { it.why == SUPERSEDED }.map { it.jobId })
        assertEquals(listOf(3), events.filterIsInstance<EngineEvent.Done>().map { it.jobId })
    }

    @Test
    fun `a failed retry after a failed start is Failed again and jobs fail`() = runTest {
        val engine = TranslationEngine<String>({ error("no model here") }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        testScheduler.advanceUntilIdle()
        engine.reload()
        testScheduler.advanceUntilIdle()
        assertIs<EngineState.Failed>(engine.state.value)
        engine.submit(EngineJob(7, false, "x"))
        testScheduler.advanceUntilIdle()
        assertEquals(listOf(7), events.filterIsInstance<EngineEvent.JobFailed>().map { it.jobId })
    }

    @Test
    fun `factory failure fails the engine and later jobs`() = runTest {
        val engine = TranslationEngine<String>({ error("no model here") }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        testScheduler.advanceUntilIdle()
        val state = engine.state.value
        assertIs<EngineState.Failed>(state)
        assertTrue("no model here" in state.message)
        engine.submit(EngineJob(4, false, "x"))
        testScheduler.advanceUntilIdle()
        val failed = events.filterIsInstance<EngineEvent.JobFailed>().single()
        assertEquals(4, failed.jobId)
        assertTrue("no model here" in failed.why)
    }

    @Test
    fun `close releases the bundle on the engine dispatcher`() = runTest {
        var closed = 0
        val engine = TranslationEngine({
            val b = bundle()
            EngineBundle(b.ocr, b.pipeline, close = { closed++ })
        }, this, StandardTestDispatcher(testScheduler))
        engine.start()
        testScheduler.advanceUntilIdle()
        engine.close()
        testScheduler.advanceUntilIdle()
        assertEquals(1, closed)
    }

    @Test
    fun `region job with several regions postprocesses each region separately in one batch`() = runTest {
        val calls = mutableListOf<List<String>>()
        val ocrLines = listOf(
            Line("Top one.", 10f, 10f, 200f, 30f),
            Line("Bottom one.", 10f, 50f, 200f, 30f),   // close below: would merge into one paragraph
            Line("Outside.", 600f, 600f, 200f, 30f),
        )
        val tr = SentenceTranslator { texts -> calls.add(texts); texts.map { "VI $it" } }
        val engine = TranslationEngine({
            EngineBundle(ocr = { _: String -> ocrLines }, pipeline = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100)))
        }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(EngineJob(5, fullScreen = false, image = "frame",
            regions = listOf(intArrayOf(0, 0, 300, 45), intArrayOf(0, 45, 300, 100))))
        testScheduler.advanceUntilIdle()
        val done = events.filterIsInstance<EngineEvent.Done>().single()
        assertEquals(listOf("Top one.", "Bottom one."), done.segments.map { it.source })
        assertEquals(listOf(listOf("Top one.", "Bottom one.")), calls)
    }

    @Test
    fun `live ocr returns paragraphs per region`() = runTest {
        val engine = TranslationEngine({ bundle() }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(EngineJob(8, fullScreen = false, image = "img", liveOcr = true,
            regions = listOf(intArrayOf(0, 0, 600, 200), intArrayOf(0, 200, 600, 400))))
        testScheduler.advanceUntilIdle()
        val ocr = events.filterIsInstance<EngineEvent.OcrDone>().single()
        assertEquals(8, ocr.jobId)
        assertEquals(listOf(listOf("Druvis III", "Hello there."), listOf("Far below.")), ocr.paragraphs.map { r -> r.map { it.text } })
        assertTrue(events.none { it is EngineEvent.Done })
    }

    @Test
    fun `live translate emits partials before done`() = runTest {
        val engine = TranslationEngine({ bundle() }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        val a = Paragraph(Kind.TEXT, "One.", listOf("One."), 0f, 0f, 10f, 10f)
        val b = Paragraph(Kind.TEXT, "Two.", listOf("Two."), 0f, 20f, 10f, 30f)
        engine.submit(EngineJob<String>(9, fullScreen = false, image = null, liveParagraphs = listOf(listOf(a), listOf(b))))
        testScheduler.advanceUntilIdle()
        val partials = events.filterIsInstance<EngineEvent.Partial>()
        assertEquals(2, partials.size)
        assertEquals(listOf(listOf("VI One."), listOf("VI Two.")), partials.last().segments.map { r -> r.map { it.translation } })
        assertTrue(events.indexOf(partials.last()) < events.indexOfFirst { it is EngineEvent.Done })
    }

    @Test
    fun `live jobs never supersede user jobs`() = runTest {
        val engine = TranslationEngine({ bundle() }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        testScheduler.runCurrent()
        engine.submit(EngineJob(1, false, "a"))
        engine.submit(EngineJob(2, false, "b", liveOcr = true))
        engine.submit(EngineJob(3, false, "c", liveOcr = true))
        engine.start()
        testScheduler.advanceUntilIdle()
        assertEquals(listOf(2), events.filterIsInstance<EngineEvent.JobFailed>().map { it.jobId })
        assertEquals(listOf(1), events.filterIsInstance<EngineEvent.Done>().map { it.jobId })
        assertEquals(listOf(3), events.filterIsInstance<EngineEvent.OcrDone>().map { it.jobId })
    }

    @Test
    fun `correct and set game control jobs are never superseded and apply to later jobs`() = runTest {
        val engine = TranslationEngine({ bundle() }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        testScheduler.runCurrent()
        engine.submit(EngineJob(1, false, null as String?, control = EngineControl.Correct(listOf("Hello there." to "Chào cậu."), emptyList())))
        engine.submit(EngineJob(2, false, "img"))
        engine.start()
        testScheduler.advanceUntilIdle()
        assertTrue(events.none { it is EngineEvent.JobFailed })
        val done = events.filterIsInstance<EngineEvent.Done>().single { it.jobId == 2 }
        assertEquals("Chào cậu.", done.segments[1].translation)
        engine.submit(EngineJob(3, false, null as String?, control = EngineControl.SetGame(listOf("""{"entries": []}"""), mapOf("Far below." to "Tít dưới."))))
        engine.submit(EngineJob(4, false, "img"))
        testScheduler.advanceUntilIdle()
        val after = events.filterIsInstance<EngineEvent.Done>().single { it.jobId == 4 }
        assertEquals(listOf("VI Hello there.", "Tít dưới."), after.segments.drop(1).map { it.translation })
    }

    @Test
    fun `live translate does not supersede a waiting live ocr`() = runTest {
        val engine = TranslationEngine({ bundle() }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        testScheduler.runCurrent()
        engine.submit(EngineJob(1, false, "img", liveOcr = true))
        engine.submit(EngineJob<String>(2, false, null, liveParagraphs = listOf(emptyList())))
        engine.start()
        testScheduler.advanceUntilIdle()
        assertTrue(events.none { it is EngineEvent.JobFailed })
        assertEquals(listOf(1), events.filterIsInstance<EngineEvent.OcrDone>().map { it.jobId })
    }

    @Test
    fun `i1 a tilted line far from the origin goes to the region it is drawn in`() = runTest {
        // a 15 degree line drawn centred at screen (800, 1300); its box is in the tilted frame
        val (dcx, dcy) = screentrans.text.Deskew.rotate(800f, 1300f, 15f)
        val tilted = listOf(Line("A tilted line of the quest.", dcx - 150f, dcy - 15f, 300f, 30f, 15f))
        val tr = SentenceTranslator { texts -> texts.map { "VI $it" } }
        val engine = TranslationEngine({
            EngineBundle(ocr = { _: String -> tilted }, pipeline = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100)))
        }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(EngineJob(30, fullScreen = false, image = "frame", liveOcr = true, regions = listOf(intArrayOf(200, 1000, 900, 1600))))
        testScheduler.advanceUntilIdle()
        assertEquals(listOf("A tilted line of the quest."), events.filterIsInstance<EngineEvent.OcrDone>().single().paragraphs[0].map { it.text })
    }

    // ---- Phase 5b: remote LLM engine per game --------------------------------------------------------------
    private fun llmBundle(dir: java.io.File, failing: Boolean = false, made: MutableList<dev.screentrans.core.llm.LlmEnginesTest.Echo>): EngineBundle<String> {
        val tr = SentenceTranslator { texts -> texts.map { "VI $it" } }
        val engines = dev.screentrans.core.llm.LlmEngines(dir, { "AIza-1" }, tr, "fake", clientFactory = { _, _, model, _ ->
            if (failing) error("no SDK") else dev.screentrans.core.llm.LlmEnginesTest.Echo(model).also { made.add(it) }
        })
        return EngineBundle(ocr = { _: String -> lines }, pipeline = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100)),
            llm = engines)
    }

    @Test
    fun `set game switches to the remote engine with timeouts per job`(@org.junit.jupiter.api.io.TempDir dir: java.io.File) = runTest {
        val made = mutableListOf<dev.screentrans.core.llm.LlmEnginesTest.Echo>()
        val engine = TranslationEngine({ llmBundle(dir, made = made) }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(EngineJob<String>(1, fullScreen = false, image = null, control = EngineControl.SetGame(emptyList(), emptyMap(),
            game = "g", engine = "gemini", llm = dev.screentrans.core.llm.LlmSettings(model = "m1"))))
        engine.submit(EngineJob(2, fullScreen = false, image = "img"))
        testScheduler.advanceUntilIdle()
        val done = events.filterIsInstance<EngineEvent.Done>().single { it.jobId == 2 }
        assertEquals("LLM Hello there.", done.segments[1].translation)
        val a = Paragraph(Kind.TEXT, "One.", listOf("One."), 0f, 0f, 10f, 10f)
        engine.submit(EngineJob<String>(3, fullScreen = false, image = null, liveParagraphs = listOf(listOf(a))))
        testScheduler.advanceUntilIdle()
        assertEquals(listOf(6000, 2500), made.single().timeouts)
        assertEquals("gemini:m1", engine.activeModelId)  // corrections are logged with the engine that translated
        engine.submit(EngineJob<String>(4, fullScreen = false, image = null, control = EngineControl.SetGame(emptyList(), emptyMap())))
        engine.submit(EngineJob(5, fullScreen = false, image = "img"))
        testScheduler.advanceUntilIdle()
        assertEquals("VI Hello there.", events.filterIsInstance<EngineEvent.Done>().single { it.jobId == 5 }.segments[1].translation)
        assertEquals("fake", engine.activeModelId)
    }

    @Test
    fun `an engine that cannot start falls back with a notice`(@org.junit.jupiter.api.io.TempDir dir: java.io.File) = runTest {
        val engine = TranslationEngine({ llmBundle(dir, failing = true, made = mutableListOf()) }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(EngineJob<String>(1, fullScreen = false, image = null, control = EngineControl.SetGame(emptyList(), emptyMap(),
            game = "g", engine = "claude")))
        engine.submit(EngineJob(2, fullScreen = false, image = "img"))
        testScheduler.advanceUntilIdle()
        assertEquals("VI Hello there.", events.filterIsInstance<EngineEvent.Done>().single { it.jobId == 2 }.segments[1].translation)
        val notice = events.filterIsInstance<EngineEvent.Notice>().single()
        assertTrue("Claude" in notice.message && "no SDK" !in notice.message)
    }

    @Test
    fun `live ocr is not held up by a slow translation`() = kotlinx.coroutines.runBlocking {
        val ocrDone = java.util.concurrent.CountDownLatch(1)
        val translating = java.util.concurrent.CountDownLatch(1)
        val tr = SentenceTranslator { texts ->
            translating.countDown()
            ocrDone.await(5, java.util.concurrent.TimeUnit.SECONDS)  // a slow remote call: done only after the OCR
            texts.map { "VI $it" }
        }
        val engineThread = java.util.concurrent.Executors.newSingleThreadExecutor()
        val ocrThread = java.util.concurrent.Executors.newSingleThreadExecutor()
        val scope = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob())
        try {
            val engine = TranslationEngine({ EngineBundle(ocr = { _: String -> lines }, pipeline = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100))) },
                scope, engineThread.asCoroutineDispatcherCompat(), ocrDispatcher = ocrThread.asCoroutineDispatcherCompat())
            val events = java.util.Collections.synchronizedList(mutableListOf<EngineEvent>())
            scope.launch { engine.events.collect { if (it is EngineEvent.OcrDone) ocrDone.countDown(); events.add(it) } }
            engine.start()
            kotlinx.coroutines.withTimeout(5000) { while (engine.state.value != EngineState.Ready) kotlinx.coroutines.delay(10) }
            val a = Paragraph(Kind.TEXT, "One.", listOf("One."), 0f, 0f, 10f, 10f)
            engine.submit(EngineJob<String>(1, fullScreen = false, image = null, liveParagraphs = listOf(listOf(a))))
            assertTrue(translating.await(5, java.util.concurrent.TimeUnit.SECONDS))
            engine.submit(EngineJob(2, fullScreen = false, image = "img", liveOcr = true))
            assertTrue(ocrDone.await(3, java.util.concurrent.TimeUnit.SECONDS), "OCR waited for the translation")
            kotlinx.coroutines.withTimeout(5000) { while (events.none { it is EngineEvent.Done && it.jobId == 1 }) kotlinx.coroutines.delay(10) }
        } finally {
            scope.cancel()
            engineThread.shutdownNow(); ocrThread.shutdownNow()
        }
    }

    private fun java.util.concurrent.ExecutorService.asCoroutineDispatcherCompat() =
        asCoroutineDispatcher()

    @Test
    fun `reload swaps in the new model, closes the old one, and keeps it when the new one fails`() = runTest {
        var built = 0
        val closed = mutableListOf<Int>()
        var fail = false
        val engine = TranslationEngine({
            if (fail) error("model files missing")
            val n = ++built
            val tr = SentenceTranslator { texts -> texts.map { "M$n $it" } }
            EngineBundle(ocr = { _: String -> lines }, pipeline = Pipeline(tr, "m$n", Glossary(emptyList()), TranslationCache(100)),
                close = { closed.add(n) })
        }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        testScheduler.advanceUntilIdle()
        engine.reload()
        testScheduler.advanceUntilIdle()
        assertEquals(listOf(1), closed)
        assertEquals("m2", engine.activeModelId)
        engine.submit(EngineJob(1, fullScreen = false, image = "img"))
        testScheduler.advanceUntilIdle()
        assertEquals("M2 Hello there.", events.filterIsInstance<EngineEvent.Done>().single().segments[1].translation)
        fail = true
        engine.reload()
        testScheduler.advanceUntilIdle()
        assertEquals(EngineState.Ready, engine.state.value)  // the old model keeps translating
        assertTrue(events.filterIsInstance<EngineEvent.Notice>().any { "model files missing" in it.message })
        assertEquals(listOf(1), closed)
    }

    @Test
    fun `a retry that loads after a failed start runs the live ocr queued while it loaded`() = runTest {
        var calls = 0
        lateinit var engine: TranslationEngine<String>
        engine = TranslationEngine({
            if (++calls == 1) error("no network")
            // Live keeps reading the screen while the retry loads: its OCR job waits for the model
            engine.submit(EngineJob(5, fullScreen = false, image = "img", liveOcr = true))
            bundle()
        }, this, StandardTestDispatcher(testScheduler), ocrDispatcher = UnconfinedTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        testScheduler.advanceUntilIdle()
        assertIs<EngineState.Failed>(engine.state.value)
        engine.reload()
        testScheduler.advanceUntilIdle()
        assertEquals(EngineState.Ready, engine.state.value)
        assertEquals(listOf(5), events.filterIsInstance<EngineEvent.OcrDone>().map { it.jobId })
    }

    @Test
    fun `start reports model then ocr stage then ready`() = runTest {
        val seen = mutableListOf<EngineState>()
        lateinit var engine: TranslationEngine<String>
        val atFactory = mutableListOf<EngineState>()
        val atWarmUp = mutableListOf<EngineState>()
        engine = TranslationEngine({
            atFactory.add(engine.state.value)
            val b = bundle()
            EngineBundle(b.ocr, b.pipeline, warmUp = { atWarmUp.add(engine.state.value) })
        }, this, StandardTestDispatcher(testScheduler))
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.state.collect { seen.add(it) } }
        engine.start()
        testScheduler.advanceUntilIdle()
        assertEquals(listOf<EngineState>(EngineState.Loading(LoadingText.MODEL)), atFactory)
        assertEquals(listOf<EngineState>(EngineState.Loading(LoadingText.OCR)), atWarmUp)
        assertEquals(
            listOf(EngineState.Loading(LoadingText.MODEL), EngineState.Loading(LoadingText.OCR), EngineState.Ready), seen,
        )
    }

    @Test
    fun `download text matches windows`() {
        assertEquals("Đang tải model dịch… 120/300 MB", LoadingText.download(120_400_000, 300_000_000))
    }

    // ---- per mode: each of one-shot and Live has its own OCR and on-device model, and reports what it used -----
    private fun line(text: String) = listOf(Line(text, 26f, 78f, 500f, 31f))

    private fun modeBundle(made: MutableList<String> = mutableListOf(), paddleBroken: Boolean = false,
                           kept: MutableList<Set<String>> = mutableListOf()): EngineBundle<String> {
        val tr = SentenceTranslator { texts -> texts.map { "VI $it" } }
        val paddle = if (paddleBroken) OcrReader<String>("PP-OCRv5", { line("Kit line.") }, label = { "ML Kit" },
            reason = { "no OpenCV" }) else OcrReader("PP-OCRv5", { line("Paddle line.") })
        val readers = mapOf("paddle" to paddle, "mlkit" to OcrReader<String>("ML Kit", { line("Kit line.") }))
        return EngineBundle(ocr = { _: String -> lines }, pipeline = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100)),
            ocrFor = { name -> readers.getValue(name) },
            localFor = { id -> if (id == "gone") null else { made.add(id); SentenceTranslator { t -> t.map { "BIG $it" } } to id } },
            keepLocal = { ids -> kept.add(ids) })
    }

    private fun modes(oneShotOcr: String = "paddle", liveOcr: String = "paddle", liveModel: String = "") = mapOf(
        "one_shot" to ModeChoice(oneShotOcr, "local", "", dev.screentrans.core.llm.LlmSettings()),
        "live" to ModeChoice(liveOcr, "local", liveModel, dev.screentrans.core.llm.LlmSettings()))

    private fun setGame(id: Int, modes: Map<String, ModeChoice>) =
        EngineJob<String>(id, fullScreen = false, image = null, control = EngineControl.SetGame(emptyList(), emptyMap(), game = "g", modes = modes))

    private val para = Paragraph(Kind.TEXT, "Hello there.", listOf("Hello there."), 26f, 78f, 526f, 109f)

    @Test
    fun `live jobs use the live choice`() = runTest {
        val engine = TranslationEngine({ modeBundle() }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(setGame(1, modes(oneShotOcr = "paddle", liveOcr = "mlkit")))
        engine.submit(EngineJob(2, fullScreen = false, image = "img", liveOcr = true))
        testScheduler.advanceUntilIdle()
        assertEquals(listOf("Kit line."), events.filterIsInstance<EngineEvent.OcrDone>().single().paragraphs[0].map { it.text })
    }

    @Test
    fun `one shot uses its own`() = runTest {
        val made = mutableListOf<String>()
        val engine = TranslationEngine({ modeBundle(made) }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(setGame(1, modes(oneShotOcr = "paddle", liveOcr = "mlkit", liveModel = "big")))
        engine.submit(EngineJob(2, fullScreen = false, image = "img"))
        testScheduler.advanceUntilIdle()
        engine.submit(EngineJob<String>(3, fullScreen = false, image = null, liveParagraphs = listOf(listOf(para))))
        testScheduler.advanceUntilIdle()
        engine.submit(EngineJob(4, fullScreen = false, image = "img"))
        testScheduler.advanceUntilIdle()
        val done = events.filterIsInstance<EngineEvent.Done>()
        assertEquals(listOf("VI Paddle line."), done.single { it.jobId == 2 }.segments.map { it.translation })
        assertEquals(listOf("BIG Hello there."), done.single { it.jobId == 3 }.segments.map { it.translation })
        assertEquals(listOf("VI Paddle line."), done.single { it.jobId == 4 }.segments.map { it.translation })
        assertEquals(listOf("big"), made)  // loaded once
    }

    @Test
    fun `used event per mode`() = runTest {
        val engine = TranslationEngine({ modeBundle() }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(setGame(1, modes(oneShotOcr = "paddle", liveOcr = "mlkit", liveModel = "big")))
        engine.submit(EngineJob(2, fullScreen = false, image = "img"))
        testScheduler.advanceUntilIdle()
        engine.submit(EngineJob(3, fullScreen = false, image = "img", liveOcr = true))
        testScheduler.advanceUntilIdle()
        engine.submit(EngineJob<String>(4, fullScreen = false, image = null, liveParagraphs = listOf(listOf(para))))
        testScheduler.advanceUntilIdle()
        val used = events.filterIsInstance<EngineEvent.Used>()
        assertEquals(EngineEvent.Used("one_shot", "PP-OCRv5", "fake"), used.first())
        assertEquals(EngineEvent.Used("live", "ML Kit", "big"), used.last())
        assertTrue(used.any { it.mode == "live" && it.ocr == "ML Kit" })
        // the history names the translator of a one-shot result: it must be known when the result arrives
        assertTrue(events.indexOf(used.first()) < events.indexOfFirst { it is EngineEvent.Done && it.jobId == 2 })
    }

    @Test
    fun `fallback event once`() = runTest {
        val engine = TranslationEngine({ modeBundle(paddleBroken = true) }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(setGame(1, modes(oneShotOcr = "paddle", liveOcr = "mlkit", liveModel = "gone")))
        for (id in 2..3) {
            engine.submit(EngineJob(id, fullScreen = false, image = "img"))
            testScheduler.advanceUntilIdle()
        }
        for (id in 4..5) {  // the missing Live model is found when Live translates
            engine.submit(EngineJob<String>(id, fullScreen = false, image = null, liveParagraphs = listOf(listOf(para))))
            testScheduler.advanceUntilIdle()
        }
        val fallbacks = events.filterIsInstance<EngineEvent.Fallback>()
        assertEquals(listOf(EngineEvent.Fallback("one_shot", "PP-OCRv5", "ML Kit", "no OpenCV"),
            EngineEvent.Fallback("live", "gone", "fake", "gone chưa tải xong")), fallbacks)
        assertEquals(listOf("VI Kit line."), events.filterIsInstance<EngineEvent.Done>().single { it.jobId == 3 }.segments.map { it.translation })
    }

    @Test
    fun `a failing cloud translator is reported as a fallback`(@org.junit.jupiter.api.io.TempDir dir: java.io.File) = runTest {
        val tr = SentenceTranslator { texts -> texts.map { "VI $it" } }
        val down = object : dev.screentrans.core.llm.LlmClient {
            override val name = "Gemini"
            override val model = "m1"
            override fun complete(system: String, user: String, timeoutMs: Int): String =
                throw dev.screentrans.core.llm.RemoteError("network", "Gemini")
        }
        val engines = dev.screentrans.core.llm.LlmEngines(dir, { "AIza-1" }, tr, "fake", clientFactory = { _, _, _, _ -> down })
        val bundle = EngineBundle(ocr = { _: String -> lines }, pipeline = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100)),
            llm = engines, ocrFor = { _ -> OcrReader<String>("ML Kit", { lines }) })
        val engine = TranslationEngine({ bundle }, this, StandardTestDispatcher(testScheduler))
        val gemini = ModeChoice("mlkit", "gemini", "", dev.screentrans.core.llm.LlmSettings(model = "m1"))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        engine.submit(EngineJob<String>(1, fullScreen = false, image = null, control = EngineControl.SetGame(emptyList(), emptyMap(),
            game = "g", engine = "gemini", llm = dev.screentrans.core.llm.LlmSettings(model = "m1"),
            modes = mapOf("one_shot" to gemini, "live" to gemini))))
        engine.submit(EngineJob(2, fullScreen = false, image = "img"))
        testScheduler.advanceUntilIdle()
        val fell = events.filterIsInstance<EngineEvent.Fallback>()
        assertEquals(listOf("one_shot" to "Gemini" to "fake"), fell.map { it.mode to it.wanted to it.used })
        assertEquals("fake", events.filterIsInstance<EngineEvent.Used>().last { it.mode == "one_shot" }.translator)
    }

    @Test
    fun `a second model loads when its mode first runs and is released when no mode uses it`() = runTest {
        val made = mutableListOf<String>()
        val kept = mutableListOf<Set<String>>()
        val engine = TranslationEngine({ modeBundle(made, kept = kept) }, this, StandardTestDispatcher(testScheduler))
        engine.start()
        engine.submit(setGame(1, modes(liveModel = "big")))
        testScheduler.advanceUntilIdle()
        assertEquals(emptyList(), made)              // Live has not run: nothing loaded (spec decision 3)
        engine.submit(EngineJob<String>(2, fullScreen = false, image = null, liveParagraphs = listOf(listOf(para))))
        testScheduler.advanceUntilIdle()
        assertEquals(listOf("big"), made)
        engine.submit(setGame(3, modes(liveModel = "")))  // both modes back on the default model
        testScheduler.advanceUntilIdle()
        assertEquals(listOf(setOf("big"), emptySet()), kept)
    }

    @Test
    fun `one shot shows the subtitle passage without translating`() = runTest {
        val calls = mutableListOf<List<String>>()
        val tr = SentenceTranslator { texts -> calls.add(texts); texts.map { "VI $it" } }
        val engine = TranslationEngine({
            EngineBundle(ocr = { _: String -> lines }, pipeline = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100)))
        }, this, StandardTestDispatcher(testScheduler))
        val events = mutableListOf<EngineEvent>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { engine.events.collect { events.add(it) } }
        engine.start()
        val subs = dev.screentrans.core.subtitles.SubtitleIndex(dev.screentrans.core.subtitles.SubtitleFile("", "", "",
            listOf(dev.screentrans.core.subtitles.SubtitleEntry("Hello there. Far below.", "Xin chào. Phía dưới xa."))))
        engine.submit(EngineJob(1, false, null as String?, control = EngineControl.SetGame(emptyList(), emptyMap(), subtitles = subs)))
        testScheduler.advanceUntilIdle()
        engine.submit(EngineJob(2, false, "img"))
        testScheduler.advanceUntilIdle()
        engine.submit(EngineJob(3, true, "img"))
        testScheduler.advanceUntilIdle()
        for (id in listOf(2, 3)) {
            val done = events.filterIsInstance<EngineEvent.Done>().single { it.jobId == id }
            assertEquals(listOf(Kind.NAME to null, Kind.TEXT to "Xin chào. Phía dưới xa."), done.segments.map { it.kind to it.translation })
        }
        assertEquals(listOf("Hello there.\nFar below."), events.filterIsInstance<EngineEvent.SegmentReady>().filter { it.jobId == 3 }
            .filter { it.segment.kind == Kind.TEXT }.map { it.segment.source })
        assertTrue(calls.isEmpty())
        engine.submit(EngineJob(4, false, null as String?, control = EngineControl.SetGame(emptyList(), emptyMap())))
        engine.submit(EngineJob(5, false, "img"))
        testScheduler.advanceUntilIdle()
        assertEquals("VI Hello there.", events.filterIsInstance<EngineEvent.Done>().single { it.jobId == 5 }.segments[1].translation)
    }
}
