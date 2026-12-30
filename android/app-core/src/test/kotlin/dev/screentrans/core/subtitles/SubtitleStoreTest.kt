package dev.screentrans.core.subtitles

import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertSame
import kotlin.test.assertTrue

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
    fun `a file that cannot be written is said, the one before stays`() {
        val store = SubtitleStore(dir)
        store.save("com.game", f)
        File(dir, "com.game.json.tmp").mkdirs()  // like a full disk: the new file cannot be written
        val e = assertFailsWith<SubtitleError> { store.save("com.game", f.copy(version = "2.0")) }
        assertTrue("com.game" !in e.message!!, e.message)
        assertEquals("1.0", store.index("com.game")?.file?.version)
    }

    @Test
    fun `an id is never a path, ordinary ids keep their file`() {
        val folder = File(dir, "a/subtitles")
        val store = SubtitleStore(folder)
        for (id in listOf("com.example.Some_game-2", "default")) assertEquals(File(folder, "$id.json"), store.file(id))
        val outside = File(dir, "a/profiles.json").apply { parentFile.mkdirs(); writeText("mine") }
        for (id in listOf("../profiles", "x/../../profiles", "..\\profiles", "/profiles", outside.absolutePath.removeSuffix(".json"),
            "..", ".", "a\u0000b", "C:x")) {
            store.save(id, f)
            assertEquals(folder.canonicalFile, store.file(id).canonicalFile.parentFile, id)
            assertEquals("Game", store.index(id)?.file?.title, id)
            store.remove(id)
            assertEquals("mine", outside.readText(), id)
        }
        assertEquals(emptyList(), folder.list()!!.toList())
    }

    @Test
    fun `a broken file is ignored`() {
        val store = SubtitleStore(dir)
        File(dir, "com.game.json").writeText("{broken")
        assertNull(store.index("com.game"))
    }
}
