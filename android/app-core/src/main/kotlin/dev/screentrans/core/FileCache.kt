package dev.screentrans.core

import java.io.File
import java.util.concurrent.ConcurrentHashMap

/**
 * What was made of small files that are asked for again and again: as long as a file keeps its time and its length, it is
 * not read again. Any thread. The value is shared, so it must not be changeable.
 */
class FileCache<T : Any> {
    private class Seen<T>(val time: Long, val length: Long, val value: T)
    private val seen = ConcurrentHashMap<String, Seen<T>>()

    /** What [read] makes of [file], now or before. Null is not remembered. */
    fun get(file: File, read: () -> T?): T? {
        val time = file.lastModified()
        val length = file.length()
        seen[file.path]?.let { if (it.time == time && it.length == length) return it.value }
        val value = read()
        // written a moment ago: the next change could get the same time
        if (value != null && time != 0L && System.currentTimeMillis() - time > RECENT_MS && file.lastModified() == time) {
            seen[file.path] = Seen(time, length, value)
        } else seen.remove(file.path)
        return value
    }

    private companion object {
        const val RECENT_MS = 2_000L  // some file systems count in steps of two seconds
    }
}
