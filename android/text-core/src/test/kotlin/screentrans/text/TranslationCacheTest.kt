package screentrans.text

import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** Translations that outlive the app (docs/superpowers/specs/2026-12-30-toi-uu-design.md). */
class TranslationCacheTest {
    @TempDir
    lateinit var dir: File
    private val file get() = File(dir, "sub/translations.cache")

    @Test
    fun `the next start knows them, the newest one wins`() {
        TranslationCache(10, file).apply {
            put("m", "Hello.", "Chào.")
            put("m", "Two\nlines \"quoted\"", "Hai\ndòng")
            put("m", "Hello.", "Xin chào.")
        }
        val again = TranslationCache(10, file)
        assertEquals("Xin chào.", again.get("m", " Hello. "))
        assertEquals("Hai\ndòng", again.get("m", "Two lines \"quoted\""))
        assertEquals(null, again.get("other", "Hello."))
    }

    @Test
    fun `a line that broke off costs only itself`() {
        TranslationCache(10, file).put("m", "One", "Một")
        file.appendText("\n[\"m\\u0000Tw")  // the app was killed while it wrote
        TranslationCache(10, file).put("m", "Three", "Ba")
        val again = TranslationCache(10, file)
        assertEquals(listOf("Một", null, "Ba"), listOf("One", "Two", "Three").map { again.get("m", it) })
        file.writeBytes(ByteArray(500) { (it * 7).toByte() })
        assertEquals(null, TranslationCache(10, file).get("m", "One"))
    }

    @Test
    fun `the file does not grow for ever and the same thing is not written twice`() {
        val cache = TranslationCache(10, file)
        repeat(50) { cache.put("m", "One", "Một") }
        assertEquals(1, file.readLines().count { it.isNotBlank() })
        repeat(45) { cache.put("m", "Text $it", "Chữ $it") }
        val again = TranslationCache(10, file)
        assertEquals(10, file.readLines().count { it.isNotBlank() })
        assertEquals(listOf(null, "Chữ 35", "Chữ 44"), listOf("Text 34", "Text 35", "Text 44").map { again.get("m", it) })
    }

    @Test
    fun `not saved while the history is off, what was saved is still known`() {
        var on = true
        val cache = TranslationCache(10, file) { on }
        cache.put("m", "One", "Một")
        on = false
        cache.put("m", "Two", "Hai")
        assertEquals("Hai", cache.get("m", "Two"))
        val again = TranslationCache(10, file) { on }
        assertEquals("Một" to null, again.get("m", "One") to again.get("m", "Two"))
    }

    @Test
    fun `forgotten with the history, new ones are saved again`() {
        val cache = TranslationCache(10, file)
        cache.put("m", "One", "Một")
        assertTrue(TranslationCache.forget(file))
        assertFalse(file.exists())
        assertTrue(TranslationCache.forget(file))  // nothing there
        val part = File(file.path + ".part").apply { writeText("text of a start that was killed") }
        assertTrue(TranslationCache.forget(file))
        assertFalse(part.exists())
        cache.put("m", "Two", "Hai")
        val again = TranslationCache(10, file)
        assertEquals(null to "Hai", again.get("m", "One") to again.get("m", "Two"))
    }

    @Test
    fun `a place that cannot be written costs no translation`() {
        dir.resolve("sub").writeText("a file, not a folder")
        val cache = TranslationCache(10, file)
        cache.put("m", "One", "Một")
        assertEquals("Một", cache.get("m", "One"))
    }
}
