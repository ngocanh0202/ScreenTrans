package dev.screentrans.core.history

import org.junit.jupiter.api.AfterEach
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.File
import java.io.IOException
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** "Xóa lịch sử" of the data page: the user learns when the old file is still on the device. */
class ClearHistoryTest {
    @TempDir
    lateinit var dir: File
    @Volatile private var fails = false
    @Volatile private var failing: String? = null
    private val disk = object : HistoryDisk() {
        override fun replace(file: File, rows: List<HistoryEntry>) {
            if (fails || failing.let { it != null && it in file.name }) throw IOException("no space")
            super.replace(file, rows)
        }
    }
    private var tick = 0.0
    private val store by lazy { HistoryStore(dir, true, { ++tick }, HistoryStore.LIMIT, disk) }

    @AfterEach
    fun close() = store.close()

    @Test
    fun `a failure belongs to its own game`() {
        for (game in listOf("game.a", "game.b")) store.add(game, "Row on.", "Chèo tiếp.", "", "one_shot")
        store.flush()
        failing = "game.a"
        assertFalse(clearHistory(store, "game.a"))
        assertTrue(clearHistory(store, "game.b"))
        assertTrue(store.clearPending())
        assertFalse(clearHistory(store, null))
    }

    @Test
    fun `it says whether the sentences are gone from the disk, too`() {
        for (game in listOf("game.a", "game.b")) store.add(game, "Row on.", "Chèo tiếp.", "", "one_shot")
        store.flush()
        fails = true
        assertFalse(clearHistory(store, "game.a"))
        assertEquals(emptyList(), store.entries("game.a"))  // gone from the app all the same
        assertEquals(1, store.entries("game.b").size)
        assertTrue(File(dir, "game.a.jsonl").readText().contains("Row on."))
        fails = false
        assertTrue(clearHistory(store, "game.a"))  // "Thử xóa lại"
        assertFalse(File(dir, "game.a.jsonl").let { it.isFile && it.readText().contains("Row on.") })
        assertTrue(clearHistory(store, null))
        assertEquals(emptyList(), store.games())
    }
}
