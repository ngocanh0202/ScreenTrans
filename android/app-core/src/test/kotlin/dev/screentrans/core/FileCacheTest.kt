package dev.screentrans.core

import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertNull

/** Live asks for the same small files before each sentence, on the main thread. */
class FileCacheTest {
    @TempDir
    lateinit var dir: File
    private val file by lazy { File(dir, "a.json") }
    private val cache = FileCache<String>()
    private var reads = 0

    private fun put(text: String, time: Long = 1_700_000_000_000) {
        file.writeText(text)
        file.setLastModified(time)
    }

    private fun read(): String? = cache.get(file) { reads++; file.readText().takeIf { it != "broken" } }

    @BeforeEach
    fun first() = put("one")

    @Test
    fun `a file that stays the same is read once`() {
        repeat(3) { assertEquals("one", read()) }
        assertEquals(1, reads)
    }

    @Test
    fun `another time or another length is another file`() {
        read()
        put("two", 1_700_000_001_000)
        assertEquals("two", read())
        put("three", 1_700_000_001_000)
        assertEquals("three", read())
        file.delete()
        assertEquals("x", cache.get(file) { "x" })
        put("three", 1_700_000_001_000)
        read()
        assertEquals(4, reads)  // what is not there is not remembered, nor what was there before
    }

    @Test
    fun `one written just now is read again, the clock may not tell the next change apart`() {
        put("new", System.currentTimeMillis())
        read()
        put("old", file.lastModified())
        assertEquals("old", read())
    }

    @Test
    fun `nothing usable is not remembered`() {
        put("broken")
        assertNull(read())
        assertNull(read())
        assertEquals(2, reads)
    }
}
