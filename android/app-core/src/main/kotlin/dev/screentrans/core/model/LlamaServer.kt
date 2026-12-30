package dev.screentrans.core.model

import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import java.io.IOException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.Proxy
import java.net.ServerSocket
import java.net.URL
import java.util.Timer
import java.util.UUID
import kotlin.concurrent.schedule

/** A model in a process of its own that translates one-shot jobs. */
interface OnDeviceHelper {
    val modelId: String
    /** The model is in memory. */
    val running: Boolean
    /** One result for each text; one caller at a time. Throws [HelperFailed]. */
    fun translate(texts: List<String>): List<String>
    /** Any thread, returns at once: its memory back; a [translate] that waits fails. The next one starts it again. */
    fun stop()
}

/** The helper gave no translation. Its message is always one of our own texts. */
class HelperFailed(message: String) : IOException(message)

/**
 * Hy-MT3 on llama.cpp's `llama-server`, reached on 127.0.0.1 only. [launch] starts it on a port with a key (the model and
 * the paths are the app's business). It stays loaded between translations and stops after [idleMs] without one, or when
 * the phone is short of memory ([lowMemory], asked every [CHECK_MS]: Android 14 and newer tell a service nothing).
 */
class LlamaServer(
    private val launch: (port: Int, key: String) -> Process,
    private val now: () -> Long = { System.nanoTime() / 1_000_000 },
    private val later: (delayMs: Long, run: () -> Unit) -> Unit = { delay, run -> timer.schedule(delay) { run() } },
    private val loadMs: Long = 60_000,
    private val sentenceMs: Int = 45_000,
    private val idleMs: Long = 300_000,
    private val lowMemory: () -> Boolean = { false },
) : OnDeviceHelper {
    private class Running(val process: Process, val base: String, val key: String) {
        val alive get() = try { process.exitValue(); false } catch (e: IllegalThreadStateException) { true }
    }

    override val modelId = HyMt.MODEL_ID
    override val running: Boolean get() = server?.alive == true

    private val lock = Any()  // held for a moment only: stop() may come from the UI thread
    @Volatile private var server: Running? = null
    @Volatile private var request: HttpURLConnection? = null
    @Volatile private var stops = 0
    @Volatile private var busy = false
    @Volatile private var lastUsed = 0L
    private var checking = false  // under [lock]: a check is due

    override fun translate(texts: List<String>): List<String> {
        if (texts.all { it.isBlank() }) return texts.map { "" }
        val stopsBefore = stops
        busy = true
        try {
            return texts.map { if (it.isBlank()) "" else sentence(it, stopsBefore) }
        } finally {
            lastUsed = now()
            busy = false
            synchronized(lock) {
                if (server != null && !checking) {
                    checking = true
                    later(CHECK_MS, ::check)
                }
            }
        }
    }

    override fun stop() {
        synchronized(lock) {
            stops++
            kill()
        }
    }

    private fun check() {
        val low = lowMemory()
        synchronized(lock) {
            if (!busy && (low || now() - lastUsed >= idleMs)) kill()
            checking = server != null
            if (checking) later(CHECK_MS, ::check)
        }
    }

    private fun kill() {
        server?.process?.destroyForcibly()
        server = null
        request?.disconnect()
    }

    /** Android may have killed the process, also while it works: then it is started again, once. */
    private fun sentence(text: String, stopsBefore: Int): String {
        for (attempt in 1..2) {
            val s = start(stopsBefore)
            try {
                return ask(s, text)
            } catch (e: BadReply) {  // it works, only this text gives nothing: it stays
                throw HelperFailed(NO_TRANSLATION)
            } catch (e: Exception) {  // no answer
                if (stops != stopsBefore) throw HelperFailed(STOPPED)
                val died = !s.alive || !Thread.interrupted() && endsSoon(s)
                synchronized(lock) { kill() }
                if (!died || attempt == 2) throw HelperFailed(NO_TRANSLATION)
            }
        }
        error("not reached")
    }

    /** The connection breaks a moment before the process counts as ended. */
    private fun endsSoon(s: Running): Boolean {
        repeat(5) {
            if (!s.alive) return true
            Thread.sleep(20)
        }
        return !s.alive
    }

    private fun start(stopsBefore: Int): Running {
        server?.takeIf { it.alive }?.let { return it }
        if (lowMemory()) throw HelperFailed("Máy đang thiếu RAM.")
        val port = ServerSocket(0, 1, InetAddress.getByName(HOST)).use { it.localPort }
        val key = UUID.randomUUID().toString()
        val s = synchronized(lock) {
            if (stops != stopsBefore) throw HelperFailed(STOPPED)
            kill()
            val process = try {
                launch(port, key)
            } catch (e: Exception) {  // its message names files
                throw HelperFailed(NOT_LOADED)
            }
            Running(process, "http://$HOST:$port", key).also { server = it }
        }
        val until = System.nanoTime() + loadMs * 1_000_000
        while (System.nanoTime() < until && s.alive && stops == stopsBefore) {
            val ready = try {
                JsonParser.parseString(http(s, "/health", null, 1000)).asJsonObject["status"]?.asString == "ok"
            } catch (e: Exception) {  // not listening yet, or still loading (503)
                false
            }
            if (ready) return s
            Thread.sleep(100)
        }
        if (stops != stopsBefore) throw HelperFailed(STOPPED)
        synchronized(lock) { kill() }
        throw HelperFailed(NOT_LOADED)
    }

    private fun ask(s: Running, text: String): String {
        val body = JsonObject().apply {
            add("messages", JsonArray().apply {
                add(JsonObject().apply { addProperty("role", "user"); addProperty("content", HyMt.PROMPT + text) })
            })
            addProperty("temperature", 0.0)  // the same text, the same translation
            addProperty("max_tokens", 768)
            addProperty("stream", false)
        }
        val reply = http(s, "/v1/chat/completions", body.toString(), sentenceMs)
        val said = try {
            val choice = JsonParser.parseString(reply).asJsonObject["choices"].asJsonArray[0].asJsonObject
            // "length": it repeats itself until it is cut off
            if (choice["finish_reason"]?.asString == "length") "" else choice["message"].asJsonObject["content"].asString.trim()
        } catch (e: RuntimeException) {  // not JSON, or another kind of it
            ""
        }
        return said.ifEmpty { throw BadReply() }
    }

    private fun http(s: Running, path: String, body: String?, timeoutMs: Int): String {
        val c = URL(s.base + path).openConnection(Proxy.NO_PROXY) as HttpURLConnection
        request = c
        try {
            c.connectTimeout = 1000
            c.readTimeout = timeoutMs
            c.instanceFollowRedirects = false
            c.setRequestProperty("Authorization", "Bearer ${s.key}")
            c.setRequestProperty("Connection", "close")  // an old connection that broke would look like a failure
            if (body != null) {
                val bytes = body.toByteArray()
                c.doOutput = true
                c.setFixedLengthStreamingMode(bytes.size)  // never sent twice behind our back
                c.setRequestProperty("Content-Type", "application/json")
                c.outputStream.use { it.write(bytes) }
            }
            if (c.responseCode != 200) throw BadReply()
            return c.inputStream.use { it.readBytes().toString(Charsets.UTF_8) }
        } finally {
            request = null
            c.disconnect()
        }
    }

    /** The server answered, but with no translation. */
    private class BadReply : IOException()

    private companion object {
        const val CHECK_MS = 10_000L
        const val NO_TRANSLATION = "Hy-MT3 không trả bản dịch."
        const val HOST = "127.0.0.1"
        const val STOPPED = "Hy-MT3 đã dừng."
        const val NOT_LOADED = "Không nạp được Hy-MT3."
        val timer by lazy { Timer("hy-mt3-idle", true) }
    }
}
