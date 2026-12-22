package dev.screentrans.core.subtitles

import java.io.File

/**
 * Each game's subtitles: [dir]/<game id>.json (one per game; having the file means using it). The index is built
 * once per file version and shared by every caller (the app screen and the capture service). Thread-safe.
 */
class SubtitleStore(private val dir: File) {
    companion object {
        private val cache = HashMap<String, Triple<Long, Long, SubtitleIndex?>>()  // path -> (modified, size, index)

        /** One line for a game's subtitles (home card and the Phụ đề page), the same as on Windows. */
        fun summary(f: SubtitleFile?): String =
            if (f == null) "Chưa có (dùng bộ dịch)"
            else listOf(f.title.ifEmpty { f.exe }, f.version, "${f.entries.size} đoạn").filter { it.isNotEmpty() }.joinToString(" · ")
    }

    fun file(gameId: String) = File(dir, "$gameId.json")

    fun index(gameId: String): SubtitleIndex? {
        val f = file(gameId)
        if (!f.isFile) return null
        val modified = f.lastModified()
        val size = f.length()
        synchronized(cache) {
            cache[f.path]?.let { (m, s, index) -> if (m == modified && s == size) return index }
        }
        val index = try {
            SubtitleIndex(SubtitleFile.parse(f.readText()))
        } catch (e: SubtitleError) {
            null
        } catch (e: java.io.IOException) {
            null
        }
        synchronized(cache) { cache[f.path] = Triple(modified, size, index) }
        return index
    }

    fun save(gameId: String, subtitles: SubtitleFile) {
        dir.mkdirs()
        val target = file(gameId)
        val tmp = File(dir, "$gameId.json.tmp")
        tmp.writeText(subtitles.toJson())
        if (!tmp.renameTo(target)) {  // Windows-style rename onto an existing file fails: replace it
            target.delete()
            tmp.renameTo(target)
        }
        synchronized(cache) { cache.remove(target.path) }
    }

    fun remove(gameId: String) {
        val f = file(gameId)
        f.delete()
        synchronized(cache) { cache.remove(f.path) }
    }
}
