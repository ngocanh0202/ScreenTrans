package dev.screentrans.core.subtitles

import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertSame

class SubtitleStoreTest {
    @TempDir
    lateinit var dir: File

    private val f = SubtitleFile("Game", "game.exe", "1.0", listOf(SubtitleEntry("Hello there, how are you today?", "Chào cậu, hôm nay thế nào?")))

    @Test
    fun `a games subtitles are saved, indexed once and removed`() {
        val store = SubtitleStore(File(dir, "subtitles"))
        assertNull(store.index("com.game"))
        store.save("com.game", f)
        val index = assertNotNull(store.index("com.game"))
        assertEquals(0, index.match("hello there how are you")?.entry)
        assertSame(index, store.index("com.game"))  // built once per file version
        assertEquals("Game · 1.0 · 1 đoạn", SubtitleStore.summary(index.file))
        store.remove("com.game")
        assertNull(store.index("com.game"))
        assertEquals("Chưa có (dùng bộ dịch)", SubtitleStore.summary(null))
    }

    @Test
    fun `a broken file is ignored`() {
        val store = SubtitleStore(dir)
        File(dir, "com.game.json").writeText("{broken")
        assertNull(store.index("com.game"))
    }
}
