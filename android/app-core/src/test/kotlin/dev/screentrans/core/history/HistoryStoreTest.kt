package dev.screentrans.core.history

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import org.junit.jupiter.api.AfterEach
import org.junit.jupiter.api.DynamicTest
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.TestFactory
import org.junit.jupiter.api.Timeout
import org.junit.jupiter.api.io.TempDir
import java.io.File
import java.io.IOException
import java.util.Collections
import java.util.Locale
import java.util.concurrent.CountDownLatch
import java.util.concurrent.FutureTask
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import java.util.logging.Handler
import java.util.logging.LogRecord
import java.util.logging.Logger
import kotlin.concurrent.thread
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** On-device translation history: rules in shared/fixtures/history, the same tests as windows/tests/test_history.py. */
@Timeout(60, threadMode = Timeout.ThreadMode.SEPARATE_THREAD)
class HistoryStoreTest {
    private companion object {
        const val GAME = "game.exe"
        const val WAIT = 10L  // seconds; only reached when a test fails
    }

    /** The real disk, except where a test replaces a step. */
    private class TestDisk : HistoryDisk() {
        @Volatile var beforeRead: (File) -> Unit = {}
        @Volatile var afterRead: (File) -> Unit = {}
        @Volatile var beforeList: () -> Unit = {}
        @Volatile var beforeAppend: (List<HistoryEntry>) -> Unit = {}
        @Volatile var beforeReplace: (List<HistoryEntry>) -> Unit = {}
        @Volatile var beforeMove: () -> Unit = {}

        override fun read(file: File): ByteArray {
            beforeRead(file)
            return super.read(file).also { afterRead(file) }
        }

        override fun list(dir: File): List<String> {
            beforeList()
            return super.list(dir)
        }

        override fun append(file: File, rows: List<HistoryEntry>) {
            beforeAppend(rows)
            super.append(file, rows)
        }

        override fun replace(file: File, rows: List<HistoryEntry>) {
            beforeReplace(rows)
            super.replace(file, rows)
        }

        override fun move(from: File, to: File) {
            beforeMove()
            super.move(from, to)
        }
    }

    /** A step that reports it was reached, then stops until [release]. */
    private inner class Gate {
        private val started = CountDownLatch(1)
        private val released = CountDownLatch(1)
        init { gates += this }
        fun pass() {
            started.countDown()
            check(released.await(WAIT, TimeUnit.SECONDS))
        }
        fun awaitStarted() = assertTrue(started.await(WAIT, TimeUnit.SECONDS))
        fun release() = released.countDown()
    }

    @TempDir
    lateinit var tmp: File
    private val folder by lazy { File(tmp, "history") }
    private val stores = mutableListOf<HistoryStore>()
    private val gates = mutableListOf<Gate>()
    private val ticks = AtomicLong()

    /** Opens a store on the test's folder, with a clock that ticks 1, 2, 3... */
    private fun open(
        disk: HistoryDisk = HistoryDisk(), enabled: Boolean = true, limit: Int = HistoryStore.LIMIT, dir: File = folder,
        clock: () -> Double = { ticks.incrementAndGet().toDouble() },
    ) = HistoryStore(dir, enabled, clock, limit, disk).also { stores += it }

    @AfterEach
    fun closeAll() {
        gates.forEach { it.release() }
        stores.forEach { it.close(); it.writer.join(WAIT * 1000) }
    }

    private fun HistoryStore.put(
        source: String, translation: String = "Bản dịch.", game: String = GAME, engine: String = "local", kind: String = "text",
    ) = add(game, source, translation, engine, "one_shot", kind)

    private fun HistoryStore.sources(game: String = GAME) = entries(game).map { it.source }

    private fun file(name: String = "game.exe.jsonl") = File(folder, name)
    private fun lines(file: File) = file.readText().split("\n").dropLast(1)
    private fun names() = folder.list()!!.sorted()
    private fun busy(): Nothing = throw IOException("busy")

    private fun <T> background(work: () -> T): FutureTask<T> =
        FutureTask(work).also { thread(isDaemon = true, block = it::run) }

    private fun <T> FutureTask<T>.result(): T = get(WAIT, TimeUnit.SECONDS)

    private fun awaitUntil(reached: () -> Boolean) {
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(WAIT)
        while (!reached()) {
            check(System.nanoTime() < deadline)
            Thread.yield()
        }
    }

    private fun seed(vararg games: String) {
        val store = open()
        games.forEach { store.put("Old.", game = it) }
        store.close()
    }

    // --- the shared rules ---

    @TestFactory
    fun rules(): List<DynamicTest> {
        val rules = File(System.getProperty("shared.dir"), "fixtures/history/rules.json")
        return JsonParser.parseString(rules.readText()).asJsonArray.mapIndexed { i, case ->
            DynamicTest.dynamicTest(case.asJsonObject["name"].asString) { runRule(case.asJsonObject, File(tmp, "$i")) }
        }
    }

    private fun JsonObject.text(name: String, default: String = "") = this[name]?.asString ?: default

    private fun runRule(case: JsonObject, dir: File) {
        var now = 0.0
        fun reopen() = open(dir = dir, clock = { now })
        var store = reopen()
        for (op in case["ops"].asJsonArray.map { it.asJsonObject }) {
            val game = op.text("game", GAME)
            when (op.text("op")) {
                "add" -> for (n in 1..(op["repeat"]?.asInt ?: 1)) {
                    now = op["ts"].asDouble + n - 1
                    fun numbered(name: String) = op.text(name).let { if (op.has("repeat")) it.replace("{n}", "$n") else it }
                    store.add(game, numbered("source"), numbered("translation"), op.text("engine"),
                        op.text("mode", "one_shot"), op.text("kind", "text"))
                }
                "edit" -> assertEquals(op["result"].asBoolean, store.edit(game, op.text("source"), op.text("translation")))
                "clear" -> store.clear(op["game"]?.asString)
                "reload" -> { store.close(); store = reopen() }
                else -> error("unknown op")
            }
        }
        val game = case.text("game", GAME)
        val expect = case["expect"].asJsonArray.map { it.asJsonObject }.map {
            HistoryEntry(it["ts"].asDouble, it.text("game", game), it.text("source"), it.text("translation"), it.text("engine"),
                it.text("mode", "one_shot"), it["edited"]?.asBoolean ?: false, it.text("kind", "text"))
        }
        repeat(2) {
            // before entries(): right after opening nothing is loaded yet
            case["expect_games"]?.let { games -> assertEquals(games.asJsonArray.map { it.asString }, store.games()) }
            assertEquals(expect, store.entries(game, case.text("query")))
            case["expect_count"]?.let { assertEquals(it.asInt, store.entries(game).size) }
            store.close()
            store = reopen()
        }
    }

    // --- the file ---

    @Test
    fun `a truncated last line keeps the rest and is appended to`() {
        var store = open()
        store.put("One.")
        store.put("Two.")
        store.close()
        file().writeBytes(file().readBytes().dropLast(20).toByteArray())

        store = open()
        assertEquals(listOf("One."), store.sources())
        store.put("Three.")
        store.close()
        assertEquals(listOf("Three.", "One."), open().sources())
    }

    @Test
    fun `unreadable lines are skipped`() {
        fun row(ts: String = "5", game: String = "\"$GAME\"", source: String = "\"Bad.\"", translation: String = "\"Một.\"", more: String = "") =
            """{"ts": $ts, "game": $game, "source": $source, "translation": $translation$more}"""
        val texts = listOf(
            "{oops", "[1]", "null", "3", "\u0000\u0000\u0000", "", " \r", "[".repeat(100_000),
            row(ts = "\"5\""), row(ts = "true"), row(ts = "NaN"), row(ts = "Infinity"), row(ts = "null"), row(ts = "1e999"),
            row(ts = "1" + "0".repeat(400)), row(ts = "05"), row(game = "3"), row(source = "null"), row(source = "7"),
            row(translation = "\" \""), row(translation = "\"…\""), row(game = "\"elsewhere.exe\""),
            row(more = ""","kind": "other""""), row(more = ""","kind": null"""), row(more = ""","kind": 1"""),
            row(source = "'Bad.'"), row(source = "Bad"), row(source = "\"a\tb\""), row(more = ","), row() + " x", row() + row(),
            "\uFEFF" + row(), """{"ts": 5, "game": "$GAME", "source": "Bad."}""",
        ).map { it.toByteArray() }
        val badUtf8 = listOf(byteArrayOf(-1, -2), row(source = "\"Bad?\"").toByteArray().also { it[it.indexOf('?'.code.toByte())] = -1 })
        val good = row(source = "\"One.\"", more = ""","engine": 4, "mode": null, "edited": 1, "new field": [{}]""")
        folder.mkdirs()
        file().outputStream().use { out ->
            for (line in texts + badUtf8 + good.toByteArray()) { out.write(line); out.write('\n'.code) }
        }
        val store = open()
        assertEquals(listOf(GAME), store.games())
        assertEquals(listOf(HistoryEntry(5.0, GAME, "One.", "Một.")), store.entries(GAME))
        assertEquals(listOf(GAME), store.games())
    }

    @Test
    fun `a repeated field counts once, the last one`() {
        folder.mkdirs()
        file().writeText("""{"ts": 1, "ts": 2, "game": "$GAME", "source": "A", "source": "B", "translation": "C"}""")
        assertEquals(listOf(HistoryEntry(2.0, GAME, "B", "C")), open().entries(GAME))
    }

    @Test
    fun `rows are written as on Windows`() {
        val store = open(clock = { 1766700000.25 })
        store.add(GAME, "It's <b>1 & 2</b> = \"3\"\n\\ \uD83D\uDE00", "Lời dịch.", "gemini", "live")
        store.close()
        val row = """{"ts": 1.76670000025e9, "game": "game.exe", "source": "It's <b>1 & 2</b> = \"3\"\n\\ 😀", """ +
            """"translation": "Lời dịch.", "engine": "gemini", "mode": "live", "edited": false, "kind": "text"}"""
        assertEquals(row + "\n", file().readText())
        assertEquals(store.entries(GAME), open().entries(GAME))
    }

    @Test
    fun `rows written on Windows are read`() {
        folder.mkdirs()
        file().writeText("""{"ts": 1766700000.25, "game": "game.exe", "source": "Line\n\"1\" ${"\u2028"}", "translation": "Dòng.", """ +
            """"engine": "local", "mode": "one_shot", "edited": true, "kind": "text"}""" + "\r\n")
        assertEquals(listOf(HistoryEntry(1766700000.25, GAME, "Line\n\"1\" \u2028", "Dòng.", "local", edited = true)), open().entries(GAME))
        assertEquals(listOf(GAME), open().games())
    }

    @Test
    fun `whitespace and letter case do not follow the phone's language`() {
        val before = Locale.getDefault()
        Locale.setDefault(Locale.forLanguageTag("tr"))
        try {
            val store = open()
            store.put("THIS\u00A0IS\u3000IT\u0085\u001C\u2028now")
            store.put(" THIS IS IT now")
            assertEquals(1, store.entries(GAME).size)
            assertEquals(1, store.entries(GAME, "this is").size)
        } finally {
            Locale.setDefault(before)
        }
    }

    @Test
    fun `the same sentence 5000 times stays small`() {
        val store = open()
        for (i in 0 until 5000) {
            store.put("One.", "Một $i.")
            if (i % 500 == 0) {
                store.flush()
                assertTrue(lines(file()).size <= 2001)
            }
        }
        store.flush()
        assertEquals(listOf("Một 4999."), store.entries(GAME).map { it.translation })
        assertTrue(lines(file()).size <= 2001)
        assertEquals(listOf("Một 4999."), open().entries(GAME).map { it.translation })
    }

    @Test
    fun `rows added while compacting are kept`() {
        val disk = TestDisk()
        val gate = Gate()
        disk.beforeReplace = { gate.pass() }
        val store = open(disk, limit = 5)
        for (i in 0..10) store.put("Line $i.")
        gate.awaitStarted()
        store.put("Late.")
        assertTrue(store.edit(GAME, "Line 10.", "Sửa."))
        gate.release()
        store.flush()
        val reopened = open(limit = 5)
        assertEquals(listOf("Late.", "Line 10.", "Line 9.", "Line 8.", "Line 7."), reopened.sources())
        assertEquals("Sửa.", reopened.entries(GAME)[1].translation)
    }

    @Test
    fun `a failed compaction keeps the previous file`() {
        val disk = TestDisk()
        disk.beforeMove = { busy() }
        val store = open(disk, limit = 5)
        for (i in 0 until 12) store.put("Line $i.")
        store.flush()
        assertEquals(12, lines(file()).size)
        assertEquals(listOf("game.exe.jsonl"), names())  // no text left in a temporary file
    }

    @Test
    fun `text that cannot be encoded does not stop the writer`() {
        val store = open()
        store.put("Broken \uD800 text.")
        store.flush()
        store.put("Next.")
        store.close()
        assertEquals(listOf("Next.", "Broken ? text."), open().sources())
    }

    @Test
    fun `files stay inside the folder`() {
        // the last two: a letter and a symbol outside the BMP, one character each as in Python
        val ids = listOf("../../evil", "..\\up", "C:\\x\\y.exe", "/etc/passwd", "..", "", "ゲーム.exe", "x²Ⅳ", "\uD840\uDC00", "\uD83D\uDE00")
        val store = open()
        ids.forEach { store.put("One.", game = it) }
        store.close()
        assertEquals(listOf("history"), tmp.list()!!.toList())
        assertEquals(setOf(".._.._evil.jsonl", ".._up.jsonl", "C__x_y.exe.jsonl", "_etc_passwd.jsonl", "...jsonl", ".jsonl",
            "ゲーム.exe.jsonl", "x²Ⅳ.jsonl", "\uD840\uDC00.jsonl", "_.jsonl"), names().toSet())
        assertEquals(ids.reversed(), open().games())
    }

    @Test
    fun `ids that differ in case only stay apart`() {
        var store = open()  // one file on Windows
        store.put("One.", game = "Game.exe")
        store.put("Two.", game = "game.EXE")
        store.close()
        store = open()
        assertEquals(listOf("game.EXE", "Game.exe"), store.games())
        assertEquals(listOf("One."), store.sources("Game.exe"))
        assertEquals(listOf("Two."), store.sources("game.EXE"))
    }

    // --- saving turned off ---

    @Test
    fun `turned off writes nothing`() {
        val store = open(enabled = false)
        store.put("One.")
        assertTrue(store.edit(GAME, "One.", "Một."))
        store.flush()
        assertEquals(listOf("Một."), store.entries(GAME).map { it.translation })
        assertFalse(folder.exists())
    }

    @Test
    fun `turned off keeps old entries and saves only their edits`() {
        val store = open()
        store.put("Old.", "Cũ.")
        store.put("Older one, seen again.", "Cũ hơn.")
        store.setEnabled(false)
        store.put("Secret.", "Bí mật.")
        store.put("Old.", "Cũ, dịch lại.", engine = "gemini")
        assertEquals(listOf("Old.", "Secret.", "Older one, seen again."), store.sources())
        assertTrue(store.edit(GAME, "Old.", "Đã sửa."))
        store.setEnabled(true)
        assertTrue(store.edit(GAME, "Secret.", "Vẫn bí mật."))
        store.put("New.", "Mới.")
        store.close()

        assertFalse("bí mật" in file().readText().lowercase())
        assertEquals(listOf(
            HistoryEntry(5.0, GAME, "New.", "Mới.", "local"),
            HistoryEntry(2.0, GAME, "Older one, seen again.", "Cũ hơn.", "local"),
            HistoryEntry(1.0, GAME, "Old.", "Đã sửa.", "local", edited = true)), open().entries(GAME))
    }

    @Test
    fun `compacting never writes or drops for unsaved rows`() {
        val store = open(limit = 3)
        listOf("a", "b", "c").forEach { store.put(it) }
        store.setEnabled(false)
        listOf("x", "y", "z").forEach { store.put(it) }
        assertEquals(listOf("z", "y", "x"), store.sources())
        for (i in 0 until 10) {  // edits of a saved sentence fill the file until it is compacted
            assertTrue(store.edit(GAME, "a", "Sửa $i."))
            store.flush()
        }
        assertEquals(listOf("c", "b", "a"), open(limit = 3).sources())
    }

    // --- threads and disk errors ---

    @Test
    fun `add does not wait for the disk`() {
        val disk = TestDisk()
        val gate = Gate()
        disk.beforeAppend = { gate.pass() }
        val store = open(disk)
        store.put("One.")
        gate.awaitStarted()
        background {  // would hang here if it waited for the writer
            store.put("Two.")
            assertTrue(store.edit(GAME, "One.", "Sửa."))
            assertEquals(listOf("Two.", "One."), store.sources())
        }.result()
        gate.release()
        store.flush()
        assertEquals(listOf("Two.", "One."), open().sources())
    }

    @Test
    fun `a disk error is logged once without text and recovers`() {
        val records = Collections.synchronizedList(mutableListOf<LogRecord>())
        val handler = object : Handler() {
            override fun publish(record: LogRecord) { records += record }
            override fun flush() = Unit
            override fun close() = Unit
        }
        val logger = Logger.getLogger(HistoryStore::class.java.name)
        logger.addHandler(handler)
        logger.useParentHandlers = false
        val disk = TestDisk()
        val fail = { rows: List<HistoryEntry> -> throw IOException("disk full while writing ${rows[0].source} of ${rows[0].game}") }
        disk.beforeAppend = fail
        disk.beforeReplace = fail
        val store = open(disk)
        try {
            store.put("Private words.", "Lời riêng.")
            store.flush()
            store.put("Private words again.", "Lời riêng nữa.")
            store.flush()
        } finally {
            logger.removeHandler(handler)
            logger.useParentHandlers = true
        }
        val record = records.single()
        assertTrue("IOException" in record.message)
        for (private in listOf("Private", "riêng", GAME, folder.name + File.separator)) assertFalse(private in record.message)
        assertNull(record.thrown)
        assertNull(record.parameters)
        assertEquals(2, store.entries(GAME).size)

        disk.beforeAppend = {}
        disk.beforeReplace = {}
        store.flush()  // nothing was lost: the file is written again from memory
        assertEquals(listOf("Private words again.", "Private words."), open().sources())
    }

    @Test
    fun `an unreadable file is never replaced`() {
        val first = open(limit = 3)
        listOf("a", "b", "c").forEach { first.put(it) }
        first.close()
        val disk = TestDisk()
        disk.beforeRead = { busy() }
        val store = open(disk, limit = 3)
        assertEquals(emptyList(), store.games())
        assertEquals(emptyList(), store.entries(GAME))
        for (i in 0 until 10) store.put("d", "Bản $i.")
        store.flush()
        disk.beforeRead = {}
        assertEquals(13, lines(file()).size)
        assertEquals(listOf("d", "c", "b"), store.sources())  // read as soon as it can be
        assertEquals(listOf("d", "c", "b"), open(limit = 3).sources())
    }

    @Test
    fun `the line count includes rows written while the file was read`() {
        seed(GAME)
        file().writeText(file().readText().repeat(5))
        val disk = TestDisk()
        val gate = Gate()
        disk.beforeAppend = { gate.pass() }
        disk.beforeRead = { busy() }
        val store = open(disk, limit = 3)
        store.put("a")
        disk.beforeRead = {}
        gate.awaitStarted()
        assertEquals(listOf("a", "Old."), background { store.sources() }.result())  // read now, while the writer is still appending
        gate.release()
        store.flush()
        store.put("b")
        store.flush()
        assertEquals(3, lines(file()).size)  // 5 + 1 + 1 rows are more than 2 * limit
    }

    @Test
    fun `close twice stops the thread`() {
        val store = open()
        assertTrue(store.writer.isDaemon)
        store.put("One.")
        store.close()
        store.close()
        assertFalse(store.writer.isAlive)
        store.put("After closing.")  // late callers during shutdown must not fail or hang
        store.flush()
        assertEquals(1, lines(file()).size)
    }

    @Test
    fun `close tries a failed add once more`() {
        val disk = TestDisk()
        val calls = AtomicInteger()
        disk.beforeAppend = { if (calls.incrementAndGet() == 1) busy() }
        val store = open(disk)
        store.put("Last.")
        store.close()
        assertEquals(listOf("Last."), open().sources())
    }

    @Test
    fun `close gives up on a hung disk`() {
        val disk = TestDisk()
        val gate = Gate()
        disk.beforeAppend = { gate.pass() }
        val store = open(disk)
        store.put("One.")
        gate.awaitStarted()
        store.close(timeoutMs = 10)
        assertTrue(store.writer.isAlive)
        background { store.flush() }.result()  // must not hang either
        gate.release()
        store.writer.join(WAIT * 1000)
        assertEquals(listOf("One."), open().sources())
    }

    @Test
    fun `calls from many threads`() {
        val store = open()
        "ABCD".map { name ->
            background {
                for (i in 0 until 100) {
                    store.put("$name $i.")
                    store.edit(GAME, "$name $i.", "Sửa.")
                    store.entries(GAME, "$name")
                    store.games()
                }
            }
        }.forEach { it.result() }
        store.flush()
        assertEquals(400, store.entries(GAME).size)
        assertEquals(store.entries(GAME), open().entries(GAME))
    }

    // --- listing the games ---

    @Test
    fun `listing games does not block add`() {
        seed("other.exe")
        val disk = TestDisk()
        val gate = Gate()
        disk.afterRead = { if (it.name == "other.exe.jsonl") gate.pass() }
        val store = open(disk)
        val listed = background { store.games() }
        gate.awaitStarted()
        background { store.put("One.") }.result()
        gate.release()
        assertEquals(listOf(GAME, "other.exe"), listed.result())
    }

    @Test
    fun `games cleared while being listed stay away`() {
        for (cleared in listOf(null, "other.exe")) {
            seed("other.exe")
            val disk = TestDisk()
            val gate = Gate()
            disk.afterRead = { gate.pass() }
            val store = open(disk)
            val listed = background { store.games() }
            gate.awaitStarted()
            disk.beforeRead = { busy() }  // clear() cannot read it either
            store.clear(cleared)
            gate.release()
            assertEquals(emptyList(), listed.result())
            assertEquals(emptyList(), store.games())
            disk.beforeRead = {}
            store.close()
        }
    }

    @Test
    fun `a file is listed again after a failed read`() {
        seed("other.exe")
        val disk = TestDisk()
        val store = open(disk)
        disk.beforeRead = { busy() }
        assertEquals(emptyList(), store.games())
        assertEquals(emptyList(), store.entries("other.exe"))
        disk.beforeRead = {}
        assertEquals(listOf("other.exe"), store.games())
        disk.beforeRead = { busy() }
        assertEquals(emptyList(), store.entries("other.exe"))
        assertEquals(listOf("other.exe"), store.games())
    }

    @Test
    fun `odd game ids are listed`() {
        val ids = listOf("odd \"game\": \\ {}", "a, \"source\": \"", "tab\t\u2028", "\\")
        for (id in ids) {
            seed(id)
            assertEquals(listOf(id), open().games())
            open().run { clear(); close() }
        }
    }

    /** On Windows an open file cannot be replaced or deleted: the writer has to wait for the reader, and only the writer. */
    @Test
    fun `a file is not deleted or replaced while its games are listed`() {
        for (rewrite in listOf(false, true)) {
            seed("my game", "my/game")
            val disk = TestDisk()
            val gate = Gate()
            val replacing = CountDownLatch(1)
            disk.beforeReplace = { replacing.countDown() }
            disk.beforeRead = { file ->  // the file is really open while the test holds the gate
                if (Thread.currentThread().name == "lister") file.inputStream().use { gate.pass() }
            }
            val store = open(disk)
            val listed = FutureTask { store.games() }
            thread(isDaemon = true, name = "lister", block = listed::run)
            gate.awaitStarted()
            if (rewrite) store.clear("my game") else store.clear()
            val flushed = background { store.flush() }
            awaitUntil { store.diskLock.hasQueuedThreads() || replacing.count == 0L }  // the writer reached the open file
            assertEquals(1, replacing.count, "replaced an open file")
            background { store.put("New.", game = "my game") }.result()  // add() waits for neither of them
            gate.release()
            flushed.result()
            assertFalse(store.clearPending())
            listed.result()
            store.close()
            assertEquals(listOf("New."), open().sources("my game"))
            assertEquals(if (rewrite) listOf("Old.") else emptyList(), open().sources("my/game"))
        }
    }

    // --- deletion ---

    @Test
    fun `clear wins over queued writes`() {
        val disk = TestDisk()
        val gate = Gate()
        disk.beforeAppend = { gate.pass() }
        val store = open(disk)
        store.put("One.")
        gate.awaitStarted()
        store.put("Two.")
        store.clear(GAME)
        assertEquals(emptyList(), store.entries(GAME))
        assertEquals(emptyList(), store.games())
        store.put("Three.")
        gate.release()
        store.flush()
        assertEquals(listOf("Three."), store.sources())
        assertEquals(listOf("Three."), open().sources())
        assertFalse("One." in file().readText())
    }

    @Test
    fun `clear all removes only history files`() {
        seed(GAME, "other.exe")
        File(folder, "crashed.exe.jsonl.tmp").writeText("left by a crash")
        File(folder, "notes.txt").writeText("mine")
        File(folder, "folder.jsonl").mkdir()
        File(tmp, "translations.jsonl").writeText("{}\n")
        val store = open()
        store.clear()
        assertEquals(emptyList(), store.games())
        assertEquals(emptyList(), store.entries("other.exe"))
        store.flush()
        assertFalse(store.clearPending())
        assertEquals(listOf("folder.jsonl", "notes.txt"), names())
        assertTrue(File(tmp, "translations.jsonl").exists())
    }

    @Test
    fun `clear is pending until the disk is clean`() {
        seed(GAME)
        val disk = TestDisk()
        val store = open(disk)
        assertFalse(store.clearPending())
        disk.beforeAppend = { busy() }
        store.put("One.")
        store.flush()
        assertFalse(store.clearPending())  // a failed write is not a failed deletion
        disk.beforeReplace = { busy() }
        store.clear(GAME)
        assertTrue(store.clearPending())
        store.flush()
        assertTrue(store.clearPending())
        assertTrue(file().exists())
        disk.beforeReplace = {}
        store.flush()
        assertFalse(store.clearPending())
        assertFalse(file().exists())
    }

    @Test
    fun `close tries a failed clear once more`() {
        seed(GAME)
        val disk = TestDisk()
        val calls = AtomicInteger()
        disk.beforeReplace = { if (calls.incrementAndGet() == 1) busy() }
        val store = open(disk)
        store.clear(GAME)
        store.close()
        assertEquals(2, calls.get())
        assertFalse(file().exists())
        assertFalse(store.clearPending())
    }

    @Test
    fun `clear of an unreadable file waits and keeps the other game`() {
        for (reader in listOf("flush", "entries")) {
            seed("my game", "my/game")
            val disk = TestDisk()
            val store = open(disk)
            disk.beforeRead = { busy() }
            store.clear("my game")
            store.put("New.", game = "my game")
            store.flush()
            assertEquals(listOf("New."), store.sources("my game"))
            assertTrue(store.clearPending())
            disk.beforeRead = {}
            if (reader == "flush") {  // the writer thread reads the file
                store.flush()
                assertFalse(store.clearPending())
            }
            assertEquals(listOf("New."), store.sources("my game"))
            assertEquals(listOf("Old."), store.sources("my/game"))
            store.flush()
            assertFalse(store.clearPending())
            assertEquals(listOf("New."), open().sources("my game"))
            assertEquals(listOf("Old."), open().sources("my/game"))
        }
    }

    @Test
    fun `a cleared game is not listed while its file is unreadable`() {
        seed("my game", "my/game")
        val disk = TestDisk()
        val store = open(disk)
        assertEquals(listOf("my/game", "my game"), store.games())
        disk.beforeRead = { busy() }
        store.clear("my game")
        assertEquals(listOf("my/game"), store.games())
        disk.beforeRead = {}
    }

    @Test
    fun `clear all is tried again when the folder cannot be listed`() {
        seed(GAME, "other.exe")
        val disk = TestDisk()
        val store = open(disk)
        disk.beforeList = { busy() }
        store.clear()
        store.flush()
        assertTrue(store.clearPending())
        assertEquals(emptyList(), store.entries(GAME))
        store.put("New.")
        disk.beforeList = {}
        assertEquals(listOf(GAME), store.games())
        store.flush()
        assertFalse(store.clearPending())
        assertEquals(listOf("New."), store.sources())
        assertEquals(listOf("game.exe.jsonl"), names())
        assertEquals(listOf("New."), open().sources())
    }

    @Test
    fun `an interrupted reader still reads the file`() {
        seed(GAME, "other.exe")
        val store = open()
        Thread.currentThread().interrupt()
        val games = store.games()
        val sources = store.sources()
        assertTrue(Thread.interrupted())  // kept for the caller
        assertEquals(listOf("other.exe", GAME), games)
        assertEquals(listOf("Old."), sources)
    }

    @Test
    fun `an interrupted close still closes`() {
        seed("other.exe")
        val disk = TestDisk()
        val gate = Gate()
        disk.beforeRead = { gate.pass() }
        val store = open(disk)
        val reader = background { store.entries("other.exe") }
        gate.awaitStarted()  // the reader holds the lock
        var interrupted = false
        val closer = thread(isDaemon = true) {
            Thread.currentThread().interrupt()
            store.close(WAIT * 1000)
            interrupted = Thread.interrupted()
        }
        awaitUntil { closer.state == Thread.State.TIMED_WAITING || !closer.isAlive }
        gate.release()
        reader.result()
        closer.join(WAIT * 1000)
        assertTrue(interrupted)
        store.put("After closing.")
        store.flush()
        assertFalse(store.writer.isAlive)
        assertEquals(emptyList(), open().sources())
    }

    // --- reload, after a backup was restored over the files ---

    private fun restored(source: String, game: String = GAME) =
        """{"ts": 7, "game": "$game", "source": "$source", "translation": "Bản lưu."}""" + "\n"

    @Test
    fun `reload shows the restored files`() {
        val store = open()
        store.put("Old.")
        store.put("Old.", game = "other.exe")
        store.setEnabled(false)
        store.put("Never saved.")
        store.flush()
        store.reload {
            file().writeText(restored("Restored."))
            file("third.exe.jsonl").writeText(restored("Restored.", "third.exe"))
        }
        assertEquals(listOf("third.exe", GAME, "other.exe").toSet(), store.games().toSet())
        assertEquals(listOf("Restored."), store.sources())
        assertEquals(listOf("Old."), store.sources("other.exe"))
        store.setEnabled(true)
        store.put("New.")
        store.close()
        assertEquals(listOf("New.", "Restored."), open().sources())
    }

    /** A store with a deletion that failed, on a disk that works again: it is not on the disk yet when reload() starts. */
    private fun withFailedClear(game: String): HistoryStore {
        val disk = TestDisk()
        disk.beforeReplace = { busy() }
        val store = open(disk)
        store.clear(game)
        store.flush()
        assertTrue(store.clearPending())
        disk.beforeReplace = {}
        return store
    }

    @Test
    fun `a restore that fails at once undoes no deletion`() {
        seed(GAME, "other.exe")
        val store = withFailedClear(GAME)
        assertFailsWith<IllegalArgumentException> { store.reload { throw IllegalArgumentException("not a backup") } }
        assertEquals(emptyList(), store.sources())
        assertEquals(listOf("other.exe"), store.games())
        store.flush()
        assertFalse(store.clearPending())
        assertEquals(listOf("other.exe"), open().games())
    }

    @Test
    fun `a game missing from the restored files stays deleted`() {
        seed(GAME, "other.exe")
        val store = withFailedClear("other.exe")
        store.reload { file().writeText(restored("Restored.")) }
        assertEquals(emptyList(), store.sources("other.exe"))
        assertEquals(listOf("Restored."), store.sources())
        store.flush()
        assertFalse(store.clearPending())
        assertEquals(listOf(GAME), open().games())
    }

    @Test
    fun `reload refuses while a deletion cannot reach the disk`() {
        for (all in listOf(false, true)) {
            seed(GAME, "other.exe")
            val disk = TestDisk()
            val store = open(disk)
            disk.beforeReplace = { busy() }
            disk.beforeList = { busy() }
            store.clear(if (all) null else GAME)
            var ran = false
            val error = assertFailsWith<IOException> { store.reload { ran = true } }
            assertFalse(ran)
            for (private in listOf(GAME, "Old.", tmp.name)) assertFalse(private in error.message!!)
            assertNull(error.cause)
            assertTrue(store.clearPending())
            assertEquals(emptyList(), store.sources())
            assertEquals(if (all) emptyList() else listOf("Old."), store.sources("other.exe"))

            disk.beforeReplace = {}
            disk.beforeList = {}
            store.reload { file().writeText(restored("Restored.")) }
            assertFalse(store.clearPending())
            assertEquals(listOf("Restored."), store.sources())
            assertEquals(if (all) emptyList() else listOf("Old."), open().sources("other.exe"))
            store.clear()
            store.close()
        }
    }

    @Test
    fun `rows that cannot be written are dropped once the restore starts`() {
        seed(GAME)
        val disk = TestDisk()
        val store = open(disk)
        disk.beforeAppend = { busy() }
        disk.beforeReplace = { busy() }
        store.put("Unwritten.")
        store.reload {
            disk.beforeAppend = {}
            disk.beforeReplace = {}
            file().writeText(restored("Restored."))
        }
        store.flush()
        assertEquals(listOf("Restored."), store.sources())
        assertEquals(restored("Restored."), file().readText())
    }

    @Test
    fun `reload writes what is queued before it runs the restore`() {
        seed(GAME)
        val disk = TestDisk()
        val gate = Gate()
        disk.beforeReplace = { gate.pass() }
        val store = open(disk)
        store.clear(GAME)
        gate.awaitStarted()
        store.put("Queued.", game = "other.exe")
        val restoring = CountDownLatch(1)
        val reloaded = FutureTask {
            store.reload {
                restoring.countDown()
                file().writeText(restored("Restored."))
            }
        }
        val reloader = thread(isDaemon = true, block = reloaded::run)
        awaitUntil { reloader.state == Thread.State.WAITING || !reloader.isAlive }
        assertEquals(1, restoring.count)  // the old rewrite is still under way
        gate.release()
        reloaded.result()
        assertEquals(listOf("Restored."), store.sources())
        assertEquals(listOf("Queued."), store.sources("other.exe"))
        store.flush()
        assertEquals(restored("Restored."), file().readText())
    }

    /** Runs [during] on another thread while the restore writes two files; the restore fails at the end if [fails]. */
    private fun restoreWhile(store: HistoryStore, fails: Boolean = false, during: () -> Unit) {
        folder.mkdirs()
        val hold = Gate()
        val reloaded = background {
            store.reload {
                for (name in listOf(GAME, "other.exe")) file("$name.jsonl").writeText(restored("Restored.", name))
                hold.pass()
                if (fails) busy()
            }
        }
        hold.awaitStarted()
        background(during).result()
        for (name in listOf(GAME, "other.exe")) assertEquals(restored("Restored.", name), file("$name.jsonl").readText())
        hold.release()
        if (fails) assertTrue(assertFailsWith<java.util.concurrent.ExecutionException> { reloaded.result() }.cause is IOException)
        else reloaded.result()
    }

    @Test
    fun `a deletion during the restore also deletes what was restored`() {
        for (fails in listOf(false, true)) for (cleared in listOf(GAME, null)) {
            seed(GAME, "other.exe")
            val store = open()
            var flushed: FutureTask<Unit>? = null
            restoreWhile(store, fails) {
                store.clear(cleared)
                assertTrue(store.clearPending())
                flushed = FutureTask { store.flush() }
                val flusher = thread(isDaemon = true, block = flushed!!::run)
                awaitUntil { flusher.state == Thread.State.WAITING }
            }
            flushed!!.result()  // also covers the deletion made before it
            assertFalse(store.clearPending())
            val left = if (cleared == null) emptyList() else listOf("other.exe")
            assertEquals(left, store.games())
            assertEquals(emptyList(), store.sources())
            assertEquals(left, open().games())
            store.clear()
            store.close()
        }
    }

    @Test
    fun `changes during the restore are applied in their order on top of it`() {
        for (fails in listOf(false, true)) for (cleared in listOf(GAME, null)) {
            seed(GAME)
            val store = open()
            restoreWhile(store, fails) {
                store.put("Before.")
                store.put("Extra.", game = "other.exe")
                store.clear(cleared)
                store.put("First.")
                store.put("Second.")
                assertTrue(store.edit(GAME, "First.", "Sửa."))
                store.setEnabled(false)
                store.put("Never saved.")
                store.setEnabled(true)
            }
            val saved = listOf("Second.", "First.")
            val other = if (cleared == null) emptyList() else listOf("Extra.", "Restored.")
            assertEquals(listOf("Never saved.") + saved, store.sources())
            assertEquals(other, store.sources("other.exe"))
            store.close()
            val reopened = open()
            assertEquals(saved, reopened.sources())
            assertEquals("Sửa.", reopened.entries(GAME)[1].translation)
            assertEquals(other, reopened.sources("other.exe"))
            reopened.clear()
            reopened.close()
        }
    }

    @Test
    fun `changes made before a close during the restore still reach the disk`() {
        val store = open()
        restoreWhile(store) {
            store.clear("other.exe")
            store.put("New.")
            store.close(timeoutMs = 10)
            store.put("After closing.")
        }
        store.writer.join(WAIT * 1000)
        assertFalse(store.writer.isAlive)
        assertEquals(listOf("New.", "Restored."), open().sources())
        assertEquals(emptyList(), open().sources("other.exe"))
    }

    @Test
    fun `waiting for the store inside the restore is refused`() {
        for (call in listOf(HistoryStore::flush, { it.close() }, { it.reload() })) {
            val store = open()
            val error = background { runCatching { store.reload { call(store) } }.exceptionOrNull() }.result()
            assertTrue(error is IllegalStateException)
            background { store.reload { store.clear(); store.put("New.") } }.result()  // still works, and so do the other calls
            store.flush()
            assertEquals(listOf("New."), open().sources())
        }
    }

    @Test
    fun `a failed restore still reads the disk again`() {
        val store = open()
        store.put("Old.")
        store.flush()
        assertFailsWith<IOException> { store.reload { file().writeText(restored("Restored.")); busy() } }
        assertEquals(listOf("Restored."), store.sources())
        store.put("New.")
        store.flush()
        assertEquals(listOf("New.", "Restored."), open().sources())
    }

    @Test
    fun `games listed before a reload are read again`() {
        seed("other.exe")
        val disk = TestDisk()
        val gate = Gate()
        disk.afterRead = { gate.pass() }
        val store = open(disk)
        val listed = background { store.games() }
        gate.awaitStarted()
        store.reload { file("third.exe.jsonl").writeText(restored("Restored.", "third.exe")); file("other.exe.jsonl").delete() }
        gate.release()
        assertEquals(listOf("third.exe"), listed.result())
        assertEquals(listOf("third.exe"), store.games())
    }

    @Test
    fun `reload after close reads the disk again`() {
        val store = open()
        store.put("Old.")
        store.close()
        background { store.reload { file().writeText(restored("Restored.")) } }.result()
        assertEquals(listOf("Restored."), store.sources())
    }
}
