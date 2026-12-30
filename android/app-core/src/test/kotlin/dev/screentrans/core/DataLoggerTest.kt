package dev.screentrans.core

import com.google.gson.JsonParser
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class DataLoggerTest {
    @TempDir
    lateinit var dir: File

    private fun rows(name: String) = File(dir, name).readLines().map { JsonParser.parseString(it).asJsonObject }

    @Test
    fun `nothing is written while disabled, the toggle is read at call time`() {
        var on = false
        val log = DataLogger(dir) { on }
        log.logPair("game", "model", "Hello.", "Xin chào.")
        log.logCorrection("game", "model", "Hello.", "Xin chao.", "Xin chào.")
        assertFalse(File(dir, "translations.jsonl").exists())
        assertFalse(File(dir, "corrections.jsonl").exists())
        on = true
        log.logPair("game", "model", "Hello.", "Xin chào.")
        assertTrue(File(dir, "translations.jsonl").isFile)
    }

    @Test
    fun `pair rows match the Windows translations_jsonl schema, UTF-8 kept`() {
        DataLogger(dir) { true }.logPair("com.game", "opus-mt-en-vi", "Good morning, Timekeeper.", "Chào buổi sáng, Timekeeper.")
        val row = rows("translations.jsonl").single()
        assertEquals(setOf("source", "translation", "model", "game"), row.keySet())
        assertEquals("Good morning, Timekeeper.", row["source"].asString)
        assertEquals("Chào buổi sáng, Timekeeper.", row["translation"].asString)
        assertEquals("opus-mt-en-vi", row["model"].asString)
        assertEquals("com.game", row["game"].asString)
    }

    @Test
    fun `a file that cannot be written ends no translation`() {
        for (name in listOf("translations.jsonl", "corrections.jsonl")) File(dir, name).mkdirs()  // like a full disk
        val log = DataLogger(dir) { true }
        log.logPair("game", "model", "Hello.", "Xin chào.")
        log.logCorrection("game", "model", "Hello.", "Xin chao.", "Xin chào.")
    }

    @Test
    fun `correction rows keep the Windows corrections_jsonl schema with a timestamp`() {
        DataLogger(dir) { true }.logCorrection("com.game", "opus", "Hello.", "Xin chao.", "Xin chào.")
        val row = rows("corrections.jsonl").single()
        assertEquals(setOf("ts", "game", "model", "source", "machine", "corrected"), row.keySet())
        assertTrue(row["ts"].asDouble > 0)
        assertEquals("Xin chao.", row["machine"].asString)
        assertEquals("Xin chào.", row["corrected"].asString)
    }
}
