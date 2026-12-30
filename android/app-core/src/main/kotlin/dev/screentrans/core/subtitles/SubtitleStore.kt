package dev.screentrans.core.subtitles

import dev.screentrans.core.gameFile
import dev.screentrans.core.replaceFile
import java.io.File
import java.io.IOException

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

    fun file(gameId: String) = gameFile(dir, gameId)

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
        } catch (e: IOException) {
            null
        }
        synchronized(cache) { cache[f.path] = Triple(modified, size, index) }
        return index
    }

    /** Waits for the disk. @throws SubtitleError it could not be written; the game keeps the subtitles it had */
    fun save(gameId: String, subtitles: SubtitleFile) {
        val target = file(gameId)
        try {
            replaceFile(target, subtitles.toJson().toByteArray())
        } catch (e: IOException) {  // its message names the game
            throw SubtitleError("Chưa lưu được phụ đề: bộ nhớ máy không ghi được. Phụ đề đang có của game còn nguyên.")
        }
        synchronized(cache) { cache.remove(target.path) }
    }

    fun remove(gameId: String) {
        val f = file(gameId)
        f.delete()
        synchronized(cache) { cache.remove(f.path) }
    }
}
