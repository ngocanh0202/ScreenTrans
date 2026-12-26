package dev.screentrans.core.backup

import dev.screentrans.core.history.HistoryDisk
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.history.HistoryStore
import org.junit.jupiter.api.AfterEach
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** The user's backup next to a history that is in use. */
class HistoryBackupTest {
    @TempDir
    lateinit var tmp: File
    private val files by lazy { File(tmp, "files") }
    private val backup by lazy { Backup(files, File(tmp, "shared_prefs/screentrans.xml")) }
    @Volatile private var deletionFails = false
    private val disk = object : HistoryDisk() {
        override fun replace(file: File, rows: List<HistoryEntry>) {
            if (deletionFails) throw IOException("private.game")
            super.replace(file, rows)
        }
    }
    private var tick = 0.0
    private val store by lazy { HistoryStore(File(files, "history"), true, { ++tick }, HistoryStore.LIMIT, disk) }

    @AfterEach
    fun close() = store.close()

    private fun add(source: String) = store.add("private.game", source, "Bản dịch.", "", "one_shot")
    private fun sources() = store.entries("private.game").map { it.source }

    private fun zip(vararg names: String): ByteArrayInputStream {
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { zip ->
            for (name in names) {
                zip.putNextEntry(ZipEntry(name))
                zip.write("{}".toByteArray())
                zip.closeEntry()
            }
        }
        return ByteArrayInputStream(out.toByteArray())
    }

    @Test
    fun `a backup holds the newest sentence and restoring it replaces what the app shows`() {
        File(files, "profiles").mkdirs()
        File(files, "profiles/a.json").writeText("{}")
        add("Old.")
        flushForBackup(store)
        val saved = ByteArrayOutputStream().also { backup.writeZip(it) }.toByteArray()
        add("New.")
        restoreBackup(store, backup, ByteArrayInputStream(saved))
        assertEquals(listOf("Old."), sources())
        add("After.")
        store.flush()
        assertEquals(2, File(files, "history/private.game.jsonl").readLines().size)
    }

    @Test
    fun `a deletion that cannot reach the disk stops both, with a message`() {
        add("Old.")
        store.flush()
        deletionFails = true
        store.clear()
        assertFailsWith<BackupError> { flushForBackup(store) }  // the zip would hold what the user deleted
        val e = assertFailsWith<BackupError> { restoreBackup(store, backup, zip("profiles/a.json")) }
        assertTrue("Chưa khôi phục" in e.message!!)
        assertFalse(File(files, "profiles/a.json").exists())
        assertTrue(store.clearPending())
    }

    @Test
    fun `no error names an entry of the zip`() {
        for (names in listOf(arrayOf("profiles/../private.game"), arrayOf("random/private.game"),
            arrayOf("profiles/a.json", "profiles/a.json/private.game"))) {  // a file cannot be a folder: the disk error has the path
            val e = assertFailsWith<BackupError>(names.last()) { restoreBackup(store, backup, zip(*names)) }
            assertFalse("private" in e.message!!, e.message)
            assertNull(e.cause)
        }
    }
}
