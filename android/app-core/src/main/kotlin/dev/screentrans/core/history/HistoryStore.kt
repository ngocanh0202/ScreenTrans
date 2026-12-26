package dev.screentrans.core.history

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.google.gson.JsonPrimitive
import com.google.gson.Strictness
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import screentrans.text.normalizeText
import java.io.File
import java.io.FileInputStream
import java.io.FileNotFoundException
import java.io.FileOutputStream
import java.io.IOException
import java.io.RandomAccessFile
import java.io.StringReader
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.file.Files
import java.nio.file.NoSuchFileException
import java.nio.file.StandardCopyOption
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.locks.ReentrantLock
import java.util.logging.Logger
import kotlin.concurrent.thread
import kotlin.concurrent.withLock

data class HistoryEntry(
    val ts: Double,
    val game: String,
    val source: String,
    val translation: String,
    val engine: String = "",
    val mode: String = "one_shot",
    val edited: Boolean = false,
    val kind: String = "text",  // "text" | "subtitle"
)

private typealias Key = Pair<String, String>  // (kind, normalized source)
private typealias Rows = LinkedHashMap<String, LinkedHashMap<Key, HistoryEntry>>  // per game, oldest first

private const val SUFFIX = ".jsonl"
private const val TMP_SUFFIX = "$SUFFIX.tmp"

/**
 * Translation history: every translated sentence, one JSONL file per game, only on this device. Port of
 * windows/app/history.py; rules in shared/fixtures/history. The text is private: log messages and exceptions from
 * here must never contain it.
 *
 * Callable from any thread. The first use of a game reads its file; one background thread does all writing.
 */
class HistoryStore internal constructor(
    private val dir: File,
    enabled: Boolean,
    private val clock: () -> Double,
    private val limit: Int,
    private val disk: HistoryDisk,
) {
    constructor(dir: File, enabled: Boolean = true, clock: () -> Double = { System.currentTimeMillis() / 1000.0 }) :
        this(dir, enabled, clock, LIMIT, HistoryDisk())

    companion object {
        const val LIMIT = 1000  // sentences kept per game
        private val log = Logger.getLogger(HistoryStore::class.java.name)
    }

    /** One history file; games whose names clean to the same file name share it. */
    private class HistoryFile(val path: File) {
        var loaded = false  // false: not read yet, or reading failed; such a file is only appended to
        var shown = Rows()  // what the app sees
        var saved = Rows()  // what the file holds once `pending` is written; differs while saving is off
        var pending = ArrayList<HistoryEntry>()
        var rewrite = false  // the file has to be written again from `saved` (cleared, or a write failed)
        var lines = 0
        val forget = HashSet<String>()  // games cleared while the file could not be read: their rows in it are void
        var clears = 0  // deletions asked for...
        var cleared = 0  // ...and done on the disk

        /** Delete every game of the file: what it holds does not matter any more, so it need not be read. */
        fun wipe() {
            shown = Rows()
            saved = Rows()
            pending = ArrayList()
            forget.clear()
            loaded = true
            rewrite = true
            clears++
        }
    }

    private val lock = ReentrantLock()  // guards everything down to `closed`
    private val changed = lock.newCondition()
    private var enabled = enabled
    // Keyed by File: like the disk it ignores letter case on Windows and not on Android.
    private val files = LinkedHashMap<File, HistoryFile>()
    private val listed = LinkedHashMap<File, Map<String, Double>>()  // games() of the files not loaded yet
    private var todo = LinkedHashSet<HistoryFile>()
    private var clearAll = false  // clear() still has to find the files not loaded yet; until then they count as gone
    private var queued = 0L
    private var written = 0L  // flush() waits until it catches up with `queued`
    @Volatile private var reloader: Thread? = null  // runs the block of reload(); the writer starts nothing new
    private val duringReload = ArrayList<() -> Unit>()  // changes made meanwhile, to be made again on the new files
    private var reloads = 0
    private var closed = false

    /**
     * Held while games() reads a file and while a file is replaced or deleted: on Windows, where the tests run too,
     * neither works on an open file. Android itself does not need it. Never wait for [lock] while holding it, nor for it
     * while holding [lock]: add() must not wait for the disk.
     */
    internal val diskLock = ReentrantLock()
    private val warned = AtomicBoolean()
    internal val writer = thread(isDaemon = true, name = "history") { writeLoop() }  // last: it uses everything above

    fun add(game: String, source: String, translation: String, engine: String, mode: String, kind: String = "text") {
        if (blank(source) || blank(translation)) return
        lock.withLock {
            val entry = HistoryEntry(clock(), game, source, translation, engine, mode, kind = kind)
            val saving = enabled && !closed
            change {
                val f = fileOf(game)
                val old = f.shown[game]?.get(keyOf(entry))
                val kept = entry.copy(edited = old != null && old.edited && old.translation == translation)
                put(f.shown, kept)
                if (saving) save(f, kept)
            }
        }
    }

    /** Corrects a translation; false when there is no such sentence or it is a subtitle. */
    fun edit(game: String, source: String, translation: String): Boolean {
        if (blank(translation)) return false
        lock.withLock {
            val key = Key("text", normalizeText(source))
            val saving = !closed
            return change {
                val f = fileOf(game)
                val shown = f.shown[game]?.get(key)
                if (shown != null) put(f.shown, shown.copy(translation = translation, edited = true))
                // A sentence seen only while saving was off stays off the disk; one seen before keeps its saved data.
                val saved = f.saved[game]?.get(key)
                if (saved != null && saving) save(f, saved.copy(translation = translation, edited = true))
                shown != null || saved != null
            }
        }
    }

    /** Newest first; [query] is looked for in both texts, ignoring case. */
    fun entries(game: String, query: String = ""): List<HistoryEntry> {
        val rows = lock.withLock { fileOf(game).shown[game]?.values?.reversed().orEmpty() }
        val wanted = normalizeText(query).lowercase()
        if (wanted.isEmpty()) return rows
        return rows.filter { wanted in normalizeText(it.source).lowercase() || wanted in normalizeText(it.translation).lowercase() }
    }

    /** Real game ids, the game with the newest sentence first. */
    fun games(): List<String> {
        while (true) {
            val before = lock.withLock { reloads }
            val paths = try {
                disk.list(dir).filter { it.lowercase().endsWith(SUFFIX) }.map { File(dir, it) }
            } catch (e: Exception) {
                warn(e)
                emptyList()
            }
            val unread = lock.withLock { paths.filter { it !in listed && !isLoaded(it) } }
            val found = LinkedHashMap<File, Map<String, Double>>()
            for (path in unread) {  // without `lock`: many files take long, and add() must not wait
                val data = diskLock.withLock { read(path) } ?: continue
                found[path] = listGames(path, data)
            }
            lock.withLock {
                if (reloads == before) {
                    // a file loaded or cleared meanwhile is in `files`, which knows better
                    if (!clearAll) listed += found.filterKeys { !isLoaded(it) }
                    return newestFirst()
                }
            }
        }
    }

    /** Deletes one game, or every game when [game] is null. */
    fun clear(game: String? = null) = lock.withLock { change { wipe(game) } }

    private fun wipe(game: String?) {
        if (game == null) {
            listed.clear()
            clearAll = true
            files.values.forEach { it.wipe() }
            schedule(files.values)
        } else {
            val f = fileOf(game)
            f.shown.remove(game)
            f.saved.remove(game)
            f.pending.removeAll { it.game == game }
            f.clears++
            // unreadable: another game may share the file, so it is replaced only after it could be read
            if (f.loaded) f.rewrite = true else f.forget += game
            schedule(listOf(f))
        }
    }

    /** True while a deletion has not reached the disk; after flush() that means it failed. */
    fun clearPending(): Boolean = lock.withLock { clearAll || files.values.any { it.clears != it.cleared } }

    fun setEnabled(on: Boolean) = lock.withLock { enabled = on }

    /** Wait until everything queued so far was written (or failed); what failed before is tried once more. */
    fun flush() = lock.withLock {
        refuseInsideReload()
        if (closed) return
        retry()
        val target = queued
        while (written < target) changed.awaitUninterruptibly()
    }

    /**
     * Runs [restore], which replaces files (only it may: files replaced before the call can be overwritten), then forgets
     * the memory and reads the disk again, also when [restore] throws. Everything queued is written first; new rows that
     * failed even then are dropped. Changes made during [restore] are made again on top of the new files, so a deletion
     * also deletes what was restored. [restore] must not call flush(), close() or reload(): IllegalStateException.
     *
     * @throws IOException a deletion cannot reach the disk: [restore] was not run and nothing changed
     */
    fun reload(restore: () -> Unit = {}) {
        lock.withLock {
            refuseInsideReload()
            if (!closed) retry()
            while (reloader != null || written < queued) changed.awaitUninterruptibly()
            if (clearPending()) throw IOException("Chưa xóa xong lịch sử cũ trên máy, hãy thử lại.")
            reloader = Thread.currentThread()
        }
        try {
            restore()
        } finally {
            lock.withLock {
                files.clear()
                listed.clear()
                todo.clear()
                clearAll = false
                reloads++
                reloader = null
                duringReload.forEach { it() }
                duringReload.clear()
                changed.signalAll()
            }
        }
    }

    /** Write what is left and stop; gives up after [timeoutMs], so a hung disk cannot block quitting. */
    fun close(timeoutMs: Long = 5_000) {
        refuseInsideReload()
        val deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(timeoutMs)
        var interrupted = false
        // an interrupt does not cut the wait short: it is kept for the caller
        fun <T> patiently(wait: (Long) -> T): T {
            while (true) {
                try {
                    return wait(TimeUnit.NANOSECONDS.toMillis(deadline - System.nanoTime()).coerceAtLeast(1))  // join(0) waits forever
                } catch (e: InterruptedException) {
                    interrupted = true
                }
            }
        }
        try {
            if (!patiently { lock.tryLock(it, TimeUnit.MILLISECONDS) }) return  // another thread hangs reading a file
            try {
                closed = true
                changed.signalAll()
            } finally {
                lock.unlock()
            }
            patiently { writer.join(it) }
        } finally {
            if (interrupted) Thread.currentThread().interrupt()
        }
    }

    /** The writer waits for the block of reload(), so waiting for the writer there would never end. */
    private fun refuseInsideReload() = check(reloader !== Thread.currentThread()) { "not inside the block of reload()" }

    // --- in memory, called with `lock` held ---

    /** During reload() a change is made twice: at once for the app to see, and later on the new files. */
    private fun <T> change(make: () -> T): T {
        if (reloader != null) duringReload += { make() }
        return make()
    }

    private fun fileOf(game: String): HistoryFile {
        val path = pathOf(game)
        val f = files.getOrPut(path) { HistoryFile(path) }
        if (!f.loaded && clearAll) {
            f.wipe()
            schedule(listOf(f))
        } else if (!f.loaded) {
            read(path)?.let { load(f, it) }
        }
        return f
    }

    private fun isLoaded(path: File) = files[path]?.loaded == true

    private fun load(f: HistoryFile, data: ByteArray) {
        val lines = splitLines(data)
        val read = lines.mapNotNull { parse(it) }.filter { it.game !in f.forget && pathOf(it.game) == f.path }
        val shown = f.shown  // not empty when an earlier attempt failed: those rows are newer
        val saved = f.saved
        f.shown = Rows()
        f.saved = Rows()
        for (entry in read + flat(shown)) put(f.shown, entry)
        for (entry in read + flat(saved)) put(f.saved, entry)
        f.lines = lines.size
        f.loaded = true
        listed.remove(f.path)
        if (f.forget.isNotEmpty()) {
            f.forget.clear()
            f.rewrite = true
            schedule(listOf(f))
        }
    }

    /** Add one row; used for new rows and for reading, so both give the same list. */
    private fun put(rows: Rows, entry: HistoryEntry) {
        val game = rows.getOrPut(entry.game) { LinkedHashMap() }
        val key = keyOf(entry)
        val old = game[key]
        if (old != null && old.ts != entry.ts) game.remove(key)  // same ts = an edit: it keeps its place
        game[key] = entry
        if (game.size > limit) game.remove(game.keys.first())
    }

    private fun save(f: HistoryFile, entry: HistoryEntry) {
        put(f.saved, entry)
        f.pending.add(entry)
        wake(listOf(f))  // also when closed meanwhile: the writer is still there, it waits for reload()
    }

    private fun schedule(files: Collection<HistoryFile>) {
        if (!closed) wake(files)
    }

    private fun wake(files: Collection<HistoryFile>) {
        todo.addAll(files)
        queued++
        changed.signalAll()
    }

    /** Queue again what failed; false when nothing did. */
    private fun retry(): Boolean {
        val failed = files.values.filter { it.rewrite || it.clears != it.cleared }
        if (failed.isEmpty() && !clearAll) return false
        wake(failed)
        return true
    }

    private fun newestFirst(): List<String> {
        val newest = LinkedHashMap<String, Double>()
        for ((path, games) in listed) {
            val forget = files[path]?.forget.orEmpty()
            newest += games.filterKeys { it !in forget }
        }
        for (f in files.values) for ((game, rows) in f.shown) if (rows.isNotEmpty()) newest[game] = rows.values.maxOf { it.ts }
        return newest.entries.sortedByDescending { it.value }.map { it.key }
    }

    // --- reading the disk ---

    /** The same names as on Windows: no separator or colon survives, so the file stays in the folder. */
    private fun pathOf(game: String): File {
        val name = StringBuilder()
        var i = 0
        while (i < game.length) {
            val c = game.codePointAt(i)  // by code point as in Python, not by char
            if (isAlnum(c) || c < 128 && c.toChar() in "._-") name.appendCodePoint(c) else name.append('_')
            i += Character.charCount(c)
        }
        return File(dir, "$name$SUFFIX")
    }

    /** Null when the file exists but cannot be read now. */
    private fun read(path: File): ByteArray? = try {
        disk.read(path)
    } catch (e: NoSuchFileException) {
        ByteArray(0)
    } catch (e: Exception) {
        warn(e)
        null
    }

    /** {game: newest ts} of a file, without building its rows. */
    private fun listGames(path: File, data: ByteArray): Map<String, Double> {
        val newest = LinkedHashMap<String, Double>()
        val ids = HashMap<String, String?>()
        for (line in splitLines(data)) {
            val (game, ts) = parseHead(line, ids) ?: parse(line)?.let { it.game to it.ts } ?: continue
            newest[game] = maxOf(ts, newest[game] ?: ts)
        }
        return newest.filterKeys { pathOf(it) == path }
    }

    private fun warn(error: Exception) {
        // once: a full disk would log every sentence. Not the message: it can hold the path, or the text itself.
        if (warned.compareAndSet(false, true)) log.warning("history: disk error (${error.javaClass.simpleName})")
    }

    // --- the writer thread ---

    private fun writeLoop() {
        var retried = false
        while (true) {
            val batch: List<HistoryFile>
            val ticket: Long
            val everything: Boolean
            lock.withLock {
                while (reloader != null || queued == written && !closed) changed.awaitUninterruptibly()
                if (queued == written) {  // closed and nothing left: what failed gets one more chance
                    if (retried || !retry()) return
                    retried = true
                }
                batch = todo.toList()
                todo.clear()
                ticket = queued
                everything = clearAll
            }
            for (f in if (everything) batch + wipeUnloaded() else batch) write(f)
            lock.withLock {
                written = ticket
                changed.signalAll()
            }
        }
    }

    /** The part of clear() that needs the folder: files this session has not used yet. */
    private fun wipeUnloaded(): List<HistoryFile> {
        val names = try {
            disk.list(dir).filter { it.lowercase().endsWith(SUFFIX) || it.lowercase().endsWith(TMP_SUFFIX) }
        } catch (e: Exception) {
            warn(e)
            return emptyList()
        }
        return lock.withLock {
            clearAll = false
            // the files already known were wiped by clear() or fileOf()
            names.map { File(dir, it.removeSuffix(".tmp")) }.distinct().filter { it !in files }.map { path ->
                HistoryFile(path).also { it.wipe(); files[path] = it }
            }
        }
    }

    private fun write(f: HistoryFile) {
        if (lock.withLock { f.forget.isNotEmpty() }) {
            val data = read(f.path)
            lock.withLock { if (data != null && !f.loaded) load(f, data) }
        }
        val rows: List<HistoryEntry>
        val rewrite: Boolean
        val loaded: Boolean
        val clears: Int
        val compact: Boolean
        val snapshot: List<HistoryEntry>
        lock.withLock {  // the new rows and the snapshot are taken together, so a rewrite never misses a row
            rows = f.pending
            f.pending = ArrayList()
            rewrite = f.rewrite
            f.rewrite = false
            loaded = f.loaded
            clears = f.clears
            // two full games sharing a file must not make every added row rewrite it
            compact = loaded && f.lines + rows.size > 2 * maxOf(limit, f.saved.values.sumOf { it.size })
            snapshot = if (rewrite || compact) flat(f.saved) else emptyList()
        }
        if (!(rewrite && loaded)) {
            val added = if (rewrite) snapshot else rows  // never replace a file that could not be read; repeated rows do no harm
            try {
                if (added.isNotEmpty()) disk.append(f.path, added)
            } catch (e: Exception) {  // whatever it is, this thread has to survive
                lock.withLock { f.rewrite = true }
                warn(e)
                return
            }
            lock.withLock { f.lines += added.size }  // added, not set: the file may have been loaded meanwhile
        }
        if (!loaded || !(rewrite || compact)) return
        try {
            diskLock.withLock { disk.replace(f.path, snapshot) }
        } catch (e: Exception) {
            lock.withLock { if (rewrite) f.rewrite = true }  // a failed compaction left a complete file: the next row tries again
            warn(e)
            return
        }
        lock.withLock {
            f.lines = snapshot.size
            f.cleared = maxOf(f.cleared, clears)
        }
    }
}

/** What the store does with the folder; open so that tests can make a step wait or fail. */
internal open class HistoryDisk {
    /** Not through java.nio: there an interrupted thread may fail to read a good file. */
    open fun read(file: File): ByteArray = try {
        FileInputStream(file).use { it.readBytes() }
    } catch (e: FileNotFoundException) {  // also thrown for a file that cannot be opened
        throw if (Files.notExists(file.toPath())) NoSuchFileException(file.path) else e
    }

    /** Names of everything that is not a folder; also of a file that cannot be examined, clear() must not miss one. */
    open fun list(dir: File): List<String> = try {
        Files.newDirectoryStream(dir.toPath()).use { paths -> paths.filter { !Files.isDirectory(it) }.map { it.fileName.toString() } }
    } catch (e: NoSuchFileException) {
        emptyList()
    }

    open fun append(file: File, rows: List<HistoryEntry>) {
        Files.createDirectories(file.parentFile.toPath())
        val data = dump(rows)
        RandomAccessFile(file, "rw").use { f ->
            val size = f.length()
            var broken = false  // the app was killed while writing: keep the new row off the broken one
            if (size > 0) {
                f.seek(size - 1)
                broken = f.read() != '\n'.code
            }
            f.seek(size)
            f.write(if (broken) byteArrayOf('\n'.code.toByte()) + data else data)
        }
    }

    open fun replace(file: File, rows: List<HistoryEntry>) {
        val tmp = File(file.path + ".tmp")
        if (rows.isEmpty()) {
            Files.deleteIfExists(file.toPath())
            Files.deleteIfExists(tmp.toPath())
            return
        }
        Files.createDirectories(file.parentFile.toPath())
        try {
            FileOutputStream(tmp).use {
                it.write(dump(rows))
                it.fd.sync()  // the old file goes away next: the new one must really be on the disk
            }
            move(tmp, file)
        } catch (e: Exception) {
            tmp.delete()
            throw e
        }
    }

    protected open fun move(from: File, to: File) {
        Files.move(from.toPath(), to.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
    }
}

private fun blank(text: String) = normalizeText(text).let { it.isEmpty() || it == "…" }

private fun keyOf(entry: HistoryEntry) = Key(entry.kind, normalizeText(entry.source))

private fun flat(rows: Rows): List<HistoryEntry> = rows.values.flatMap { it.values }

/** Python's str.isalnum: letters and every kind of number (Kotlin's isLetterOrDigit misses "²" and "Ⅳ"). */
private fun isAlnum(c: Int) = Character.isLetterOrDigit(c) ||
    Character.getType(c).let { it == Character.LETTER_NUMBER.toInt() || it == Character.OTHER_NUMBER.toInt() }

// --- one row; the same layout as json.dumps, so that parseHead and its Python twin know it ---

private const val HEAD = "{\"ts\": "
private const val GAME = ", \"game\": "
private const val SOURCE = ", \"source\": "

private fun dump(rows: List<HistoryEntry>): ByteArray = buildString {
    fun quoted(text: String) = JsonPrimitive(text).toString()
    for (e in rows) {
        append(HEAD).append(e.ts.toString().lowercase())  // "1.7E9" -> "1.7e9"
        append(GAME).append(quoted(e.game))
        append(SOURCE).append(quoted(e.source))
        append(", \"translation\": ").append(quoted(e.translation))
        append(", \"engine\": ").append(quoted(e.engine))
        append(", \"mode\": ").append(quoted(e.mode))
        append(", \"edited\": ").append(e.edited)
        append(", \"kind\": ").append(quoted(e.kind)).append("}\n")
    }
}.toByteArray()  // a lone surrogate becomes "?": one odd sentence must not block the others

/** The lines that hold anything, without their "\n". */
private fun splitLines(data: ByteArray): List<ByteArray> {
    val lines = ArrayList<ByteArray>()
    var start = 0
    while (start < data.size) {
        var end = start
        while (end < data.size && data[end] != '\n'.code.toByte()) end++
        if ((start until end).any { data[it] !in 9..13 && data[it] != ' '.code.toByte() }) lines += data.copyOfRange(start, end)
        start = end + 1
    }
    return lines
}

private fun decode(line: ByteArray): String? = try {
    Charsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(line)).toString()  // a new decoder reports malformed input
} catch (e: CharacterCodingException) {
    null
}

/** Strict JSON as in Python: Gson alone also takes comments, bare words, NaN and a byte order mark. */
private fun parseJson(text: String): JsonElement? {
    if (text.startsWith('\uFEFF')) return null
    return try {
        val reader = JsonReader(StringReader(text))
        reader.strictness = Strictness.STRICT
        JsonParser.parseReader(reader).takeIf { reader.peek() == JsonToken.END_DOCUMENT }
    } catch (e: Exception) {
        null
    }
}

private fun JsonObject.text(name: String): String? =
    (this[name] as? JsonPrimitive)?.takeIf { it.isString }?.asString

private fun parse(line: ByteArray): HistoryEntry? {
    val o = decode(line)?.let { parseJson(it) } as? JsonObject ?: return null
    val ts = (o["ts"] as? JsonPrimitive)?.takeIf { it.isNumber }?.asString?.toDoubleOrNull()?.takeIf { it.isFinite() } ?: return null
    val game = o.text("game") ?: return null
    val source = o.text("source")?.takeIf { !blank(it) } ?: return null
    val translation = o.text("translation")?.takeIf { !blank(it) } ?: return null
    val kind = if (o.has("kind")) o.text("kind") else "text"
    if (kind != "text" && kind != "subtitle") return null
    val edited = (o["edited"] as? JsonPrimitive)?.let { it.isBoolean && it.asBoolean } == true
    return HistoryEntry(ts, game, source, translation, o.text("engine") ?: "", o.text("mode") ?: "one_shot", edited, kind)
}

/** (game, ts) from the start of a row as [dump] writes it: enough to list games without parsing their texts. */
private fun parseHead(line: ByteArray, ids: MutableMap<String, String?>): Pair<String, Double>? {
    val text = decode(line)?.takeIf { it.startsWith(HEAD) && it.endsWith("}") } ?: return null
    val gameAt = text.indexOf(GAME)
    if (gameAt < 0) return null
    val number = text.substring(HEAD.length, gameAt)
    if (number.any { it !in "0123456789.e+-" }) return null
    val ts = number.toDoubleOrNull()?.takeIf { it.isFinite() } ?: return null
    val start = gameAt + GAME.length
    if (text.getOrNull(start) != '"') return null
    var end = start + 1
    while (end < text.length && text[end] != '"') end += if (text[end] == '\\') 2 else 1
    if (!text.startsWith(SOURCE, end + 1)) return null
    val id = text.substring(start, end + 1)
    val game = ids.getOrPut(id) { (parseJson(id) as? JsonPrimitive)?.asString } ?: return null
    return game to ts
}
