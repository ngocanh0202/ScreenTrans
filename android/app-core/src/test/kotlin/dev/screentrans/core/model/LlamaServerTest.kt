package dev.screentrans.core.model

import com.google.gson.JsonParser
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.jupiter.api.AfterEach
import org.junit.jupiter.api.Test
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** The process is invented, the HTTP is real: a web server on the port the "process" was told. */
class LlamaServerTest {
    private class Fake(port: Int, private val key: String, private val answer: (Fake, String) -> MockResponse) : Process() {
        @Volatile var alive = true
        val prompts = mutableListOf<String>()
        val bodies = mutableListOf<String>()
        private val web = MockWebServer().apply {
            dispatcher = object : Dispatcher() {
                override fun dispatch(request: RecordedRequest): MockResponse {
                    if (request.path == "/health") return MockResponse().setBody("""{"status":"ok"}""")
                    if (request.getHeader("Authorization") != "Bearer $key") return MockResponse().setResponseCode(401)
                    val body = request.body.readUtf8()
                    bodies += body
                    prompts += JsonParser.parseString(body).asJsonObject["messages"].asJsonArray[0].asJsonObject["content"].asString
                    return answer(this@Fake, prompts.last())
                }
            }
            start(InetAddress.getByName("127.0.0.1"), port)
        }

        fun die() { alive = false; thread { web.shutdown() } }
        override fun getOutputStream(): OutputStream = OutputStream.nullOutputStream()
        override fun getInputStream(): InputStream = InputStream.nullInputStream()
        override fun getErrorStream(): InputStream = InputStream.nullInputStream()
        override fun waitFor() = 0
        override fun exitValue(): Int = if (alive) throw IllegalThreadStateException() else 1
        override fun destroy() = die()
        override fun destroyForcibly(): Process = apply { die() }
    }

    private val started = mutableListOf<Fake>()
    private val later = mutableListOf<Pair<Long, () -> Unit>>()
    private var now = 0L
    private var lowMemory = false
    private var answer: (Fake, String) -> MockResponse = { _, prompt -> said("VI " + prompt.substringAfter("\n\n")) }

    private fun piece(text: String?, finish: String? = null) = "data: " + com.google.gson.Gson().toJson(mapOf("choices" to
        listOf(mapOf("delta" to if (text == null) emptyMap<String, String>() else mapOf("content" to text), "finish_reason" to finish)))) + "\n\n"

    /** In pieces of two letters, as the server sends it. */
    private fun said(text: String, finish: String = "stop") =
        MockResponse().setBody(text.chunked(2).joinToString("") { piece(it) } + piece(null, finish) + "data: [DONE]\n\n")

    private fun server(sentenceMs: Int = 3000, launch: (Int, String) -> Process = { port, key -> Fake(port, key) { f, p -> answer(f, p) }.also { started += it } }) =
        LlamaServer(launch, now = { now }, later = { delay, run -> later += delay to run }, loadMs = 3000, sentenceMs = sentenceMs,
            lowMemory = { lowMemory })

    @AfterEach
    fun end() = started.forEach { if (it.alive) it.die() }

    @Test
    fun `the prompt of the model card, a blank text is not sent, the process stays`() {
        val s = server()
        assertFalse(s.running)
        assertEquals(listOf("VI Hello", "", "VI Bye"), s.translate(listOf("Hello", " ", "Bye")))
        assertEquals(listOf("VI Again"), s.translate(listOf("Again")))
        val one = started.single()
        assertEquals("Translate the following text into Vietnamese. Note that you should only output the translated result without any " +
            "additional explanation:\n\nHello", one.prompts.first())
        assertEquals(0.0, JsonParser.parseString(one.bodies.first()).asJsonObject["temperature"].asDouble)
        assertTrue(s.running)
    }

    @Test
    fun `nothing to translate starts nothing`() {
        assertEquals(listOf("", ""), server().translate(listOf("", " ")))
        assertTrue(started.isEmpty())
    }

    @Test
    fun `killed between two translations, the next one starts it again`() {
        val s = server()
        s.translate(listOf("One"))
        started.single().die()
        assertEquals(listOf("VI Two"), s.translate(listOf("Two")))
        assertEquals(2, started.size)
    }

    @Test
    fun `killed in the middle of a sentence, it is tried once more`() {
        answer = { f, p -> if (started.size == 1) { f.die(); MockResponse().setSocketPolicy(okhttp3.mockwebserver.SocketPolicy.DISCONNECT_AFTER_REQUEST) } else said("VI " + p.substringAfter("\n\n")) }
        assertEquals(listOf("VI One"), server().translate(listOf("One")))
        assertEquals(2, started.size)
    }

    @Test
    fun `killed twice, it gives up`() {
        answer = { f, _ -> f.die(); MockResponse().setSocketPolicy(okhttp3.mockwebserver.SocketPolicy.DISCONNECT_AFTER_REQUEST) }
        val s = server()
        assertFailsWith<HelperFailed> { s.translate(listOf("One")) }
        assertEquals(2, started.size)
        assertFalse(s.running)
    }

    @Test
    fun `an empty or broken reply is a failure, not a translation`() {
        for (reply in listOf(said("  "), MockResponse().setBody("{}"), MockResponse().setBody("<html>"), MockResponse().setResponseCode(500),
            said("la la la la", finish = "length"), MockResponse().setBody(piece("Broken off")))) {
            answer = { _, _ -> reply }
            val before = started.size
            val s = server()
            assertFailsWith<HelperFailed> { s.translate(listOf("One")) }
            assertTrue(s.running)  // the model is fine: not 1,35 GB read again for one odd sentence
            answer = { _, prompt -> said("VI " + prompt.substringAfter("\n\n")) }
            assertEquals(listOf("VI Two"), s.translate(listOf("Two")))
            assertEquals(listOf("One", "Two"), started.last().prompts.map { it.substringAfter("\n\n") })  // "One" only once
            assertEquals(before + 1, started.size)
        }
    }

    @Test
    fun `a sentence nobody waits for is given up at once and the model stays`() {
        answer = { _, _ -> said("la ".repeat(200)).throttleBody(300, 100, TimeUnit.MILLISECONDS) }
        val s = server()
        var asked = 0
        val from = System.nanoTime()
        assertFailsWith<HelperFailed> { s.translate(listOf("One")) { ++asked < 5 } }
        assertTrue(System.nanoTime() - from < 1_500_000_000L)
        assertTrue(s.running)
        answer = { _, _ -> said("Hai") }
        assertEquals(listOf("Hai"), s.translate(listOf("Two")))
        assertEquals(1, started.size)
    }

    @Test
    fun `a sentence that never ends fails, piece after piece`() {
        answer = { _, _ -> said("la ".repeat(2000)).throttleBody(100, 50, TimeUnit.MILLISECONDS) }
        val s = server(sentenceMs = 400)
        val from = System.nanoTime()
        assertFailsWith<HelperFailed> { s.translate(listOf("One")) }
        assertTrue(System.nanoTime() - from < 2_000_000_000L)
        assertFalse(s.running)
    }

    @Test
    fun `a sentence that takes too long fails once`() {
        answer = { _, _ -> said("late").setBodyDelay(2, TimeUnit.SECONDS) }
        val s = server(sentenceMs = 200)
        assertFailsWith<HelperFailed> { s.translate(listOf("One")) }
        assertEquals(1, started.size)
        assertFalse(s.running)  // it still works on that sentence
    }

    @Test
    fun `a process that ends while it loads fails at once`() {
        var count = 0
        val s = server { port, key -> count++; Fake(port, key) { _, _ -> said("") }.apply { die() } }
        val from = System.nanoTime()
        assertFailsWith<HelperFailed> { s.translate(listOf("One")) }
        assertTrue(System.nanoTime() - from < 2_500_000_000L)
        assertEquals(1, count)
        assertFailsWith<HelperFailed> { server { _, _ -> throw java.io.IOException("/data/app/secret path") }.translate(listOf("One")) }
            .let { assertFalse("secret" in it.message.orEmpty()) }
    }

    @Test
    fun `stop ends a waiting request and it is not tried again`() {
        val asked = CountDownLatch(1)
        answer = { _, _ -> asked.countDown(); said("late").setBodyDelay(3, TimeUnit.SECONDS) }
        val s = server(sentenceMs = 10_000)
        thread { asked.await(); s.stop() }
        val from = System.nanoTime()
        assertFailsWith<HelperFailed> { s.translate(listOf("One")) }
        assertTrue(System.nanoTime() - from < 2_500_000_000L)
        assertEquals(1, started.size)
        assertFalse(started.single().alive)
    }

    private fun tick() = later.removeAt(0).second()

    @Test
    fun `short of memory - it stops while nobody waits, and does not start`() {
        val s = server()
        s.translate(listOf("One"))
        tick()
        assertTrue(s.running)
        lowMemory = true
        assertEquals(listOf("VI Two"), s.translate(listOf("Two")))  // loaded already: the work goes on
        tick()
        assertFalse(s.running)
        assertFailsWith<HelperFailed> { s.translate(listOf("Three")) }
        assertEquals(1, started.size)
        lowMemory = false
        assertEquals(listOf("VI Three"), s.translate(listOf("Three")))
    }

    @Test
    fun `after five minutes without work it stops, a used one does not`() {
        val s = server()
        s.translate(listOf("One"))
        assertEquals(10_000, later.single().first)
        now = 200_000
        s.translate(listOf("Two"))
        now = 300_000
        tick()
        assertTrue(s.running)
        assertEquals(1, later.size)  // one check at a time, however many translations
        now = 500_000
        tick()
        assertFalse(s.running)
        assertTrue(later.isEmpty())
        assertEquals(listOf("VI Three"), s.translate(listOf("Three")))
    }
}
