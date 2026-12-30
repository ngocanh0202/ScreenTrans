package dev.screentrans.core

import com.google.gson.Gson
import com.google.gson.JsonParser
import dev.screentrans.core.llm.LlmClient
import dev.screentrans.core.llm.LlmEngines
import dev.screentrans.core.llm.LlmSettings
import dev.screentrans.core.llm.RemoteError
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import org.junit.jupiter.params.ParameterizedTest
import org.junit.jupiter.params.provider.ValueSource
import screentrans.text.Glossary
import screentrans.text.Kind
import screentrans.text.Line
import screentrans.text.Paragraph
import screentrans.text.Pipeline
import screentrans.text.SentenceTranslator
import screentrans.text.TranslationCache
import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** When game text may go online, and what the engine says about it; same cases as windows/tests/test_translator_choice.py. */
@OptIn(ExperimentalCoroutinesApi::class)
class TranslatorSendingTest {
    @TempDir
    lateinit var dir: File

    /** An invented server: it answers "LLM <sentence>"; [during] runs while a request is in flight. */
    private class Server : LlmClient {
        override val name = "Gemini"
        override val model = "m1"
        val asked = mutableListOf<String>()
        var error: RemoteError? = null
        var during: () -> Unit = {}
        var connecting: () -> Unit = {}
        override fun complete(system: String, user: String, timeoutMs: Int, beforeBody: () -> Unit): String {
            connecting()
            beforeBody()
            asked += system + user
            during()
            error?.let { throw it }
            val sentences = JsonParser.parseString(user.substringAfterLast("\n")).asJsonArray.map { it.asString }
            return Gson().toJson(mapOf("translations" to sentences.map { "LLM $it" }))
        }
    }

    private val server = Server()
    private val keys = hashMapOf("gemini" to "k")
    private var held = false
    private var onRead: () -> Unit = {}
    private val lines = (0 until 3).map { Line("Line number $it.", 26f, 100f + 200 * it, 300f, 31f) }  // three paragraphs

    private fun bundle(id: String = "fake") = EngineBundle(ocr = { _: String -> onRead(); lines },
        pipeline = Pipeline(SentenceTranslator { t -> t.map { "VI $it" } }, id, Glossary(emptyList()), TranslationCache(100)),
        llm = LlmEngines(dir, { keys[it].orEmpty() }, clientFactory = { _, _, _, _ -> server }),
        localFor = { m ->
            when (m) {
                "gone" -> null
                "broken" -> error("the path of a file")
                else -> SentenceTranslator { t -> t.map { "BIG $it" } } to m
            }
        })

    private inner class Run(scope: TestScope, factory: () -> EngineBundle<String> = { bundle() }) {
        private val scheduler = scope.testScheduler
        val events: MutableList<EngineEvent> = java.util.Collections.synchronizedList(mutableListOf())
        val engine = TranslationEngine(factory, scope, StandardTestDispatcher(scheduler), holdSending = { held })

        init {
            scope.backgroundScope.launch(UnconfinedTestDispatcher(scheduler)) { engine.events.collect { events.add(it) } }
            engine.start()
        }

        fun game(id: Int, provider: String = "gemini", game: String = "g", model: String = "", overrides: Map<String, String> = emptyMap(),
                 glossary: List<String> = emptyList(), llm: LlmSettings = LlmSettings(model = "m1")) =
            engine.submit(EngineJob(id, false, null, control = EngineControl.SetGame(glossary, overrides, game, provider, model, llm)))

        fun live(id: Int, vararg texts: String, game: String? = null, wanted: () -> Boolean = { true }) =
            engine.submit(EngineJob(id, false, null, liveParagraphs = listOf(texts.map {
                Paragraph(Kind.TEXT, it, listOf(it), 26f, 78f, 526f, 109f)
            }), game = game, wanted = wanted))

        fun idle() = scheduler.advanceUntilIdle()
        fun done(id: Int) = events.filterIsInstance<EngineEvent.Done>().single { it.jobId == id }
        fun shown(id: Int) = done(id).segments.map { it.translation }
        val failed get() = events.filterIsInstance<EngineEvent.JobFailed>().map { it.jobId to it.why }
        val told get() = events.filterIsInstance<EngineEvent.Translator>().map { Triple(it.name, it.fallback, it.reason) }
    }

    private fun sending(body: suspend TestScope.(Run) -> Unit) = runTest { body(Run(this)) }

    // ---- "Ngoại tuyến" means: not one more request ------------------------------------------------------------
    @ParameterizedTest
    @ValueSource(strings = ["offline", "stop this game", "stop all", "another game", "another model", "closed"])
    fun `a running full screen job stops after the request in flight`(how: String) = sending { run ->
        run.game(1)
        run.engine.submit(EngineJob(2, true, "img"))
        server.during = {
            server.during = {}
            when (how) {
                "offline" -> run.game(3, "local")
                "stop this game" -> run.engine.stopSending("g")
                "stop all" -> run.engine.stopSending()
                "another game" -> run.game(3, game = "other")
                "another model" -> run.game(3, llm = LlmSettings(model = "m2"))
                else -> run.engine.close()
            }
        }
        run.idle()
        assertEquals(1, server.asked.size)
        // the user is told only when the translator is the reason
        val why = if (how in setOf("another game", "closed")) SUPERSEDED else TRANSLATOR_CHANGED
        assertEquals(listOf(2 to why), run.failed)
    }

    @ParameterizedTest
    @ValueSource(strings = ["offline", "stop", "another game", "closed", "offline, then it cannot connect"])
    fun `a choice made while a request connects`(how: String) = sending { run ->
        run.game(1)
        run.live(2, "Line.")
        server.connecting = {
            server.connecting = {}
            when (how) {
                "stop" -> run.engine.stopSending()
                "another game" -> run.game(3, game = "other")
                "closed" -> run.engine.close()
                else -> run.game(3, "local")
            }
            if ("cannot" in how) throw RemoteError("network", "Gemini")
        }
        run.idle()
        assertEquals(emptyList(), server.asked)
        assertEquals(listOf(2 to SUPERSEDED), run.failed)
        assertEquals(emptyList(), run.told)
        assertEquals(emptyList(), run.events.filterIsInstance<EngineEvent.Notice>())
        if (how != "stop") return@sending
        run.game(4)
        run.live(5, "Line.")  // no back-off came of it
        run.idle()
        assertEquals(listOf("LLM Line."), run.shown(5))
    }

    @Test
    fun `while a backup is restored nothing is sent, whatever is set`() = sending { run ->
        run.game(1)
        run.live(2, "One.")
        run.idle()
        server.asked.clear()
        held = true
        run.live(3, "Two.")
        run.game(4, game = "other")
        run.live(5, "Three.")
        run.idle()
        assertEquals(listOf("VI Three."), run.shown(5))
        assertEquals(emptyList(), server.asked)
        run.engine.stopSending()
        held = false
        run.live(6, "Four.")  // the new settings are not here yet
        run.idle()
        assertEquals(emptyList(), server.asked)
        run.game(7)
        run.live(8, "Five.")
        run.idle()
        assertEquals(listOf("LLM Five."), run.shown(8))
    }

    @Test
    fun `a wrong key is not tried again until the game is set again`() = sending { run ->
        server.error = RemoteError("auth", "Gemini")
        run.game(1)
        for (id in 2..4) {
            run.live(id, "Line $id.")
            run.idle()
        }
        assertEquals(1, server.asked.size)
        assertEquals(listOf(Triple("Gemini", "fake", "sai khóa API")), run.told)
        server.error = null
        run.game(5)
        run.live(6, "Line 6.")
        run.idle()
        assertEquals(listOf("LLM Line 6."), run.shown(6))
    }

    @Test
    fun `a queued live batch goes to the new translator`() = sending { run ->
        run.game(1)
        run.engine.submit(EngineJob(2, true, "img"))
        server.during = {
            server.during = {}
            run.game(3, "local")
            run.live(4, "Later.")
        }
        run.idle()
        assertEquals(1, server.asked.size)
        assertEquals(listOf("VI Later."), run.shown(4))
    }

    @Test
    fun `a choice made while the screen is read sends nothing`() = sending { run ->
        run.game(1)
        onRead = { run.game(3, "local") }
        run.engine.submit(EngineJob(2, false, "img"))
        run.idle()
        assertEquals(emptyList(), server.asked)
        assertEquals(listOf(2 to TRANSLATOR_CHANGED), run.failed)
    }

    @Test
    fun `a one-shot held back by a restored backup is not blamed on the translator`() = sending { run ->
        run.game(1)
        onRead = {
            held = true
            run.engine.stopSending()
        }
        run.engine.submit(EngineJob(2, false, "img"))
        run.idle()
        assertEquals(emptyList(), server.asked)
        assertEquals(listOf(2 to SUPERSEDED), run.failed)
    }

    @Test
    fun `a stopped Live sends nothing more`() = sending { run ->
        run.game(1)
        run.live(2, "Line.", wanted = { false })
        run.idle()
        assertEquals(emptyList(), server.asked)
        assertEquals(listOf(2 to SUPERSEDED), run.failed)
    }

    @Test
    fun `the same translator again does not stop a job`() = sending { run ->
        run.game(1)
        run.engine.submit(EngineJob(2, true, "img"))
        server.during = {
            server.during = {}
            run.game(3, overrides = mapOf("A." to "B."))
        }
        run.idle()
        assertEquals(3, server.asked.size)
        assertEquals(lines.map { "LLM ${it.text}" }, run.shown(2))
    }

    @Test
    fun `text taken back is translated on the phone until a new choice comes`() = sending { run ->
        run.game(1)
        run.idle()
        run.engine.stopSending("another")
        run.live(2, "One.")
        run.idle()
        run.engine.stopSending("g")
        run.live(3, "Two.")
        run.idle()
        assertEquals(listOf("LLM One.") to listOf("VI Two."), run.shown(2) to run.shown(3))
        run.game(4)
        run.live(5, "Three.")
        run.idle()
        assertEquals(listOf("LLM Three."), run.shown(5))
        assertEquals(2, server.asked.size)
    }

    @Test
    fun `a job never meets another game's translator`() = sending { run ->
        run.game(1, "local", game = "a")
        run.game(2, "gemini", game = "b")
        run.live(3, "Text of a.", game = "a")
        run.idle()
        run.live(4, "Text of b.", game = "b")
        run.idle()
        assertEquals(listOf(3 to OTHER_GAME), run.failed)
        assertEquals(1, server.asked.size)
        assertFalse("Text of a." in server.asked.single())
    }

    // ---- a game that cannot be read ----------------------------------------------------------------------------
    @ParameterizedTest
    @ValueSource(strings = ["gemini>local", "local>gemini", "gemini>gemini"])
    fun `a broken glossary leaves nothing of the game before`(change: String) = sending { run ->
        val (before, now) = change.split(">")
        run.game(1, before, "a", overrides = mapOf("Old line." to "Câu cũ.", "Meet me in Oldtown." to "Sai game."),
            glossary = listOf("""{"entries":[{"source":"Oldtown","type":"translate","target":"Phố Cũ"}]}"""),
            llm = LlmSettings(model = "m1", notes = "OLD NOTES"))
        run.live(2, "Old text.")
        run.idle()
        val calls = server.asked.size
        run.game(3, now, "b", overrides = mapOf("New." to "Mới."), glossary = listOf("{ Secret line"))
        run.live(4, "Meet me in Oldtown.")
        run.idle()
        run.live(5, "New.")
        run.idle()
        assertEquals(listOf("Mới."), run.shown(5))  // its own corrections still work
        if (now == "local") {
            assertEquals(calls, server.asked.size)
            assertEquals(listOf("VI Meet me in Oldtown."), run.shown(4))
        } else {
            assertEquals(listOf("LLM Meet me in Oldtown."), run.shown(4))
            for (old in listOf("Phố Cũ", "Câu cũ", "OLD NOTES", "Old text")) assertFalse(old in server.asked.last(), old)
        }
        val notice = run.events.filterIsInstance<EngineEvent.Notice>().single().message
        assertFalse("Secret" in notice)
    }

    @Test
    fun `a correction of the game before does not reach the new one`() = sending { run ->
        run.game(1, "local", "b")
        run.engine.submit(EngineJob(2, false, null, control = EngineControl.Correct(listOf("Hi." to "Sai game."), emptyList(), "a")))
        run.live(3, "Hi.")
        run.idle()
        assertEquals(listOf("VI Hi."), run.shown(3))
    }

    @Test
    fun `reload keeps the game, also one that came while there was no model`() = runTest {
        var fail = true
        val run = Run(this) { if (fail) error("no model") else bundle() }
        run.idle()
        run.game(1, "local", overrides = mapOf("Hi." to "Chào."))
        run.idle()
        fail = false
        repeat(2) { i ->
            run.engine.reload()
            run.live(10 + i, "Hi.", game = "g")
            run.idle()
            assertEquals(listOf("Chào."), run.shown(10 + i))
        }
    }

    // ---- what the engine says about the translator --------------------------------------------------------------
    @Test
    fun `only a real answer ends a fallback`() = sending { run ->
        run.game(1, overrides = mapOf("Mine." to "Của tôi."))
        val down = RemoteError("network", "Gemini", "https://x/?key=SECRET")
        val works = Triple("Gemini", "", "")
        val fell = Triple("Gemini", "fake", "không kết nối được")
        run.live(2, "Known.")
        run.idle()
        assertEquals(listOf(works), run.told)
        server.error = down
        run.live(3, "New.")
        run.idle()
        for ((id, text) in listOf(4 to "Known.", 5 to "Mine.")) {
            run.live(id, text)
            run.idle()
        }
        assertEquals(listOf(works, fell), run.told)
        assertEquals("fake" to "Gemini", run.done(3).translator to run.done(4).translator)
        server.error = null
        run.game(6)  // the back-off starts over
        run.live(7, "Last.")
        run.idle()
        assertEquals(listOf(works, fell, works), run.told)
        assertFalse("SECRET" in run.events.toString())
    }

    @Test
    fun `a screen that fails half way names both translators, before their results`() = sending { run ->
        run.game(1, model = "big")
        run.engine.submit(EngineJob(2, true, "img"))
        server.during = { if (server.asked.size == 2) server.error = RemoteError("server", "Gemini") }
        run.idle()
        assertEquals(listOf("Gemini", "big", "big"), run.events.filterIsInstance<EngineEvent.SegmentReady>().map { it.translator })
        assertEquals("BIG Line number 1.", run.shown(2)[1])  // the model the app named, not the default
        val fell = run.events.indexOfFirst { it is EngineEvent.Translator && it.fallback == "big" }
        assertTrue(fell < run.events.indexOfFirst { it is EngineEvent.SegmentReady && it.translator == "big" })
    }

    @Test
    fun `a daily limit reached is a fallback in Live too`() = sending { run ->
        run.game(1, llm = LlmSettings(model = "m1", dailyLimit = 5))
        run.live(2, "Exit.")  // 5 characters: the whole day
        run.idle()
        run.live(3, "More.")
        run.idle()
        assertEquals(1, server.asked.size)
        assertEquals(listOf(Triple("Gemini", "", ""), Triple("Gemini", "fake", "đã tới giới hạn hôm nay")), run.told)
    }

    @Test
    fun `a translator that cannot be used says why before anything runs`() = sending { run ->
        run.game(1, "claude", model = "big")
        run.game(2, "kaggle")
        run.idle()
        assertEquals(listOf(Triple("Claude", "big", "chưa có khóa API"), Triple("Custom server", "fake", "chưa có địa chỉ server")), run.told)
        assertEquals(listOf(1, 2), run.events.filterIsInstance<EngineEvent.Translator>().map { it.setGameId })
    }

    @ParameterizedTest
    @ValueSource(strings = ["gone", "broken"])
    fun `an on-device model that is not there`(model: String) = sending { run ->
        run.game(1, "local", model = model)
        run.live(2, "Hi.")
        run.idle()
        assertEquals(listOf("VI Hi."), run.shown(2))
        assertEquals("fake", run.done(2).translator)
        assertEquals(listOf(Triple(model, "fake", if (model == "gone") "chưa tải xong" else "không nạp được")), run.told)
        assertFalse("the path" in run.events.toString())
    }
}
