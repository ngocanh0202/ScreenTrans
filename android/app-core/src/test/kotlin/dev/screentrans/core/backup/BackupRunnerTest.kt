package dev.screentrans.core.backup

import dev.screentrans.core.history.HistoryDisk
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.history.HistoryStore
import dev.screentrans.core.history.HistorySwitch
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.AfterEach
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** Backup and restore as the settings start them: once at a time, for the whole process. */
@OptIn(ExperimentalCoroutinesApi::class)
class BackupRunnerTest {
    @TempDir
    lateinit var tmp: File
    private val files by lazy { File(tmp, "files") }
    private val temp by lazy { File(tmp, "cache/backup.zip") }
    private var saving = true  // the preference
    private var hasKeys = true
    private var applying: (Boolean?) -> Unit = {}
    private val prefs by lazy { File(tmp, "shared_prefs/screentrans.xml").apply { parentFile.mkdirs() } }
    private val backup by lazy { Backup(files, prefs) { applying(it["save_history"] as? Boolean) } }
    @Volatile private var deletionFails = false
    private val disk = object : HistoryDisk() {
        override fun replace(file: File, rows: List<HistoryEntry>) {
            if (deletionFails) throw IOException("private.game")
            super.replace(file, rows)
        }
    }
    private var tick = 0.0
    private val store by lazy { HistoryStore(File(files, "history"), true, { ++tick }, HistoryStore.LIMIT, disk) }
    private val messages = mutableListOf<String>()
    private val replacing = mutableListOf<String>()  // each call, with the profile at that moment

    @AfterEach
    fun close() = store.close()

    /** What the file picker returned; [deletable] false: its provider cannot delete. */
    private inner class Document(var data: ByteArray = ByteArray(0), val deletable: Boolean = true, val broken: Boolean = false,
                                 val offline: Boolean = false, val unknown: Boolean = false) : BackupDocument {
        var exists = true
        var released = 0
        var tempWhileRead: Boolean? = null
        var opened = false
        override fun write(): OutputStream = if (offline) throw IOException("content://private/document") else object : ByteArrayOutputStream() {
            init {
                opened = true
                data = ByteArray(0)  // opening a document for writing empties it
            }
            override fun write(b: ByteArray, off: Int, len: Int) {
                super.write(b, off, len)
                data = toByteArray()
                if (broken && size() > 50) throw IOException("content://private/document")
            }
        }
        override fun read(): InputStream {
            tempWhileRead = temp.exists()
            return if (broken) object : InputStream() {
                private var n = 0
                override fun read(): Int = if (n++ < 100) 1 else throw IOException("content://private/document")
            } else ByteArrayInputStream(data)
        }
        override fun isEmpty() = if (unknown) throw IOException("content://private/document") else data.isEmpty()
        override fun delete(): Boolean {
            if (!deletable) throw UnsupportedOperationException("content://private/document")
            exists = false
            return true
        }
        override fun release() { released++ }
    }

    private fun TestScope.runner(temp: File = this@BackupRunnerTest.temp): BackupRunner {
        val d = StandardTestDispatcher(testScheduler)
        return BackupRunner(this, d, d, { store }, backup, temp, { saving }, { hasKeys }, { messages += it }) { on ->
            replacing += "$on ${File(files, "profiles/a.json").takeIf { it.isFile }?.readText()}"
        }
    }

    private fun add(source: String) = store.add("private.game", source, "Bản dịch.", "", "one_shot")

    private fun profile() = File(files, "profiles/a.json").apply { parentFile.mkdirs(); writeText("{}") }

    @Test
    fun `it says when a restore runs, from its start to its end`() = runTest {
        profile()
        val r = runner()
        val doc = Document()
        r.backup(doc)
        assertFalse(r.state.value.restoring)
        advanceUntilIdle()
        r.restore(doc)
        assertTrue(r.state.value.restoring)
        advanceUntilIdle()
        assertFalse(r.state.value.restoring)
    }

    private fun assertPrivate() = messages.forEach { assertFalse("private" in it || "content:" in it || "Old." in it, it) }

    @Test
    fun `backup and restore round trip, the temporary zip is gone`() = runTest {
        profile()
        add("Old.")
        val r = runner()
        val doc = Document()
        assertTrue(r.backup(doc))
        assertTrue(r.state.value.running)
        advanceUntilIdle()
        assertFalse(r.state.value.running)
        assertTrue(doc.exists)
        add("New.")
        temp.parentFile.mkdirs()
        temp.writeText("left by a killed app")
        assertTrue(r.restore(doc))
        advanceUntilIdle()
        assertEquals(false, doc.tempWhileRead)  // the leftover went first
        assertEquals(listOf("Old."), store.entries("private.game").map { it.source })
        assertFalse(temp.exists())
        assertEquals(2, messages.size)
        assertEquals(messages.last(), r.state.value.message)  // a new screen can still show it
        assertTrue(messages[0].startsWith("Đã sao lưu") && messages[1].startsWith("Đã khôi phục"))
        assertEquals(2, doc.released)
    }

    @Test
    fun `only one runs at a time, and the empty document of a second backup goes`() = runTest {
        profile()
        val r = runner()
        val first = Document()
        val second = Document()
        val third = Document(byteArrayOf(1))
        assertTrue(r.backup(first))
        assertFalse(r.backup(second))
        assertFalse(r.restore(third))
        advanceUntilIdle()
        assertTrue(first.exists && first.data.isNotEmpty())
        assertFalse(second.exists)
        assertTrue(third.exists)  // the user's own backup
        assertEquals(listOf(1, 1, 1), listOf(first, second, third).map { it.released })
        assertEquals(1, messages.size)
        assertTrue(r.restore(first))  // free again
        advanceUntilIdle()
    }

    @Test
    fun `the screen that started it may go`() = runTest {
        profile()
        val r = runner()
        val screen = CoroutineScope(StandardTestDispatcher(testScheduler) + Job())
        val doc = Document()
        screen.launch { r.backup(doc) }
        testScheduler.runCurrent()
        screen.cancel()
        advanceUntilIdle()
        assertTrue(r.state.value.message!!.startsWith("Đã sao lưu"))
    }

    @Test
    fun `a failed or refused backup leaves no document and says that none was made`() = runTest {
        profile()
        add("Old.")
        val r = runner()
        val broken = Document(broken = true)
        r.backup(broken)
        advanceUntilIdle()
        assertFalse(broken.exists)
        assertFalse(temp.exists())
        val stuck = Document(broken = true, deletable = false)
        r.backup(stuck)
        advanceUntilIdle()
        store.flush()
        deletionFails = true
        store.clear()
        val refused = Document()
        r.backup(refused)
        advanceUntilIdle()
        assertFalse(refused.exists)
        assertEquals(0, refused.data.size)
        assertEquals(3, messages.size)
        assertTrue(messages.all { it.startsWith("Chưa tạo bản sao lưu nào") }, "$messages")
        assertEquals(listOf(false, true, false), messages.map { "hãy xóa file" in it })  // only when it is still there
        assertPrivate()
    }

    @Test
    fun `an older backup the user chose to replace survives when nothing was written to it`() = runTest {
        profile()
        add("Old.")
        store.flush()
        deletionFails = true
        store.clear()
        val older = Document(byteArrayOf(1, 2, 3))
        val r = runner()
        r.backup(older)  // refused before the file is opened
        assertFalse(r.backup(older))
        advanceUntilIdle()
        assertTrue(older.exists)
        assertEquals(3, older.data.size)
        assertFalse(older.opened)
        assertFalse("hãy xóa file" in messages.single())
    }

    @Test
    fun `a document that cannot be opened stays as it is`() = runTest {
        profile()
        val r = runner()
        val older = Document(byteArrayOf(1, 2, 3), offline = true)
        val unknown = Document(byteArrayOf(1, 2, 3), offline = true, unknown = true)
        val fresh = Document(offline = true)
        for (doc in listOf(older, unknown, fresh)) {
            r.backup(doc)
            advanceUntilIdle()
            assertFalse(temp.exists())
        }
        assertEquals(listOf(true, true, false), listOf(older, unknown, fresh).map { it.exists })
        assertEquals(listOf(3, 3), listOf(older, unknown).map { it.data.size })
        assertTrue(messages.all { it.startsWith("Chưa tạo bản sao lưu nào") && "hãy xóa file" !in it }, "$messages")
        assertEquals(listOf(true, true, false), messages.map { "chưa ghi gì vào file đã chọn" in it })
        assertPrivate()
    }

    @Test
    fun `a zip that cannot be built never opens the document`() = runTest {
        val r = runner(temp = File(profile(), "backup.zip"))  // below a file: it cannot be made
        val older = Document(byteArrayOf(1, 2, 3))
        r.backup(older)
        advanceUntilIdle()
        assertFalse(older.opened)
        assertTrue(older.exists)
        assertEquals(3, older.data.size)
        assertTrue(messages.single().startsWith("Chưa tạo bản sao lưu nào"))
        assertPrivate()
    }

    @Test
    fun `the finished zip is open for reading before the document is touched`() = runTest {
        profile()
        val r = runner()
        val older = Document(byteArrayOf(1, 2, 3))
        r.backup(object : BackupDocument by older {
            override fun write(): OutputStream {
                assertTrue(temp.delete() || temp.exists())  // Windows keeps an open file, Linux lets it be read on
                return older.write()
            }
        })
        advanceUntilIdle()
        assertTrue(messages.single().startsWith("Đã sao lưu"), messages.single())
        assertTrue(older.data.size > 3)
    }

    @Test
    fun `the temporary zip goes after a refusal and after every failure`() = runTest {
        profile()
        add("Old.")
        store.flush()
        val r = runner()
        for (doc in listOf(Document(broken = true), Document("not a zip".toByteArray()))) {
            r.restore(doc)
            advanceUntilIdle()
            assertFalse(temp.exists())
            assertTrue(doc.exists)
        }
        val good = Document().also { r.backup(it) }
        advanceUntilIdle()
        deletionFails = true
        store.clear()
        messages.clear()
        r.restore(good)
        advanceUntilIdle()
        assertFalse(temp.exists())
        assertTrue(messages.single().startsWith("Chưa khôi phục gì"))
        assertPrivate()
    }

    @Test
    fun `nothing is sent from before the first file until the restore is over, however it ends`() = runTest {
        profile()
        store.flush()
        val r = runner()
        val good = Document().also { r.backup(it) }
        advanceUntilIdle()
        assertEquals(emptyList(), replacing)  // a backup changes nothing
        profile().writeText("{\"now\":1}")
        r.restore(good)
        advanceUntilIdle()
        assertEquals(listOf("true {\"now\":1}", "false {}"), replacing)
        replacing.clear()
        r.restore(Document("not a zip".toByteArray()))
        advanceUntilIdle()
        assertEquals(listOf("true {}", "false {}"), replacing)
        assertTrue(messages.last().startsWith("File zip không phải"), messages.last())
    }

    @Test
    fun `a restore that is cancelled ends too`() = runTest {
        profile()
        val d = StandardTestDispatcher(testScheduler)
        val process = CoroutineScope(d + Job())
        val good = Document().also { runner().backup(it) }
        advanceUntilIdle()
        val calls = mutableListOf<Boolean>()
        BackupRunner(process, d, d, { store }, backup, temp, { saving }, { hasKeys }) { on ->
            calls += on
            if (on) process.cancel()
        }.restore(good)
        advanceUntilIdle()
        assertEquals(listOf(true, false), calls)
    }

    /** A backup whose "Lưu lịch sử" is off. */
    private fun TestScope.savedOff(r: BackupRunner): Document {
        profile()
        prefs.writeText("<map><boolean name=\"save_history\" value=\"false\" /></map>")
        return Document().also { r.backup(it) }.also { advanceUntilIdle() }
    }

    private fun onDisk() = File(files, "history").walk().any { it.isFile && it.length() > 0 }

    @Test
    fun `a tap on the switch just before the restored choice does not count after it`() = runTest {
        val r = runner()
        val doc = savedOff(r)
        val d = StandardTestDispatcher(testScheduler)
        val switch = HistorySwitch({ saving }, { saving = it }, { work -> launch(d) { work() } }, { store })
        applying = {
            switch.set(true)  // waits for the history's thread, which the restore has
            saving = it!!
        }
        r.restore(doc)
        advanceUntilIdle()
        assertFalse(saving)
        add("Only in memory.")
        store.flush()
        assertFalse(onDisk())
        switch.set(true)
        advanceUntilIdle()
        add("Saved.")
        store.flush()
        assertTrue(onDisk())
    }

    @Test
    fun `the store follows the choice of now also when the settings could not be saved`() = runTest {
        val r = runner()
        val doc = savedOff(r)
        applying = {
            saving = it!!  // Android has changed them in memory before it says that the disk failed
            throw IOException("private.game")
        }
        r.restore(doc)
        advanceUntilIdle()
        assertTrue("một phần" in messages.last(), messages.last())
        add("Only in memory.")
        store.flush()
        assertFalse(onDisk())
        assertPrivate()
    }

    @Test
    fun `keys are asked for only on a phone that has none`() = runTest {
        profile()
        val r = runner()
        val doc = Document().also { r.backup(it) }
        for (has in listOf(true, false)) {
            hasKeys = has
            r.restore(doc)
            advanceUntilIdle()
            assertEquals(!has, "khóa API" in messages.last(), messages.last())
        }
    }

    @Test
    fun `a leftover is removed when the app opens, never the zip in use`() = runTest {
        temp.parentFile.mkdirs()
        temp.writeText("left by a killed app")
        val staged = File(files, "restore/history/private.game.jsonl").apply { parentFile.mkdirs(); writeText("left, too") }
        val r = runner()
        r.cleanUp()
        advanceUntilIdle()
        assertFalse(temp.exists() || staged.exists())
        profile()
        val doc = Document()
        r.backup(doc)
        advanceUntilIdle()
        r.restore(doc)
        r.cleanUp()
        advanceUntilIdle()
        assertTrue(messages.last().startsWith("Đã khôi phục"))
    }

    /** The app was killed while a restore moved its files. */
    private fun TestScope.killed() {
        profile()
        val doc = Document().also { runner().backup(it) }
        advanceUntilIdle()
        val left = File(tmp, "left")
        val watched = object : RestoreDisk() {
            override fun move(from: File, to: File) {
                File(files, "restore").copyRecursively(left, overwrite = true)
                super.move(from, to)
            }
        }
        Backup(files, prefs, watched) {}.restore(ByteArrayInputStream(doc.data))
        left.copyRecursively(File(files, "restore"))
        messages.clear()
    }

    @Test
    fun `a restore killed halfway is told at the next start, once`() = runTest {
        killed()
        val r = runner()
        r.cleanUp()
        advanceUntilIdle()
        assertTrue("một phần dữ liệu" in messages.single(), messages.single())
        assertEquals(messages.single(), r.state.value.message)  // the data page shows it, too
        assertFalse(r.state.value.running)
        r.cleanUp()  // the screen is opened again
        runner().cleanUp()  // and the app
        advanceUntilIdle()
        assertEquals(1, messages.size)
        assertPrivate()
    }

    @Test
    fun `what a killed app left before the first move is not told`() = runTest {
        File(files, "restore/files/profiles/a.json").apply { parentFile.mkdirs(); writeText("{}") }
        runner().cleanUp()
        advanceUntilIdle()
        assertEquals(emptyList(), messages)
        assertFalse(File(files, "restore").exists())
    }
}
