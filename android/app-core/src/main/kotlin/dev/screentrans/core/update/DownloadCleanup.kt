package dev.screentrans.core.update

import java.io.File

/**
 * An update replaces the app; nothing old stays. A download always starts over, so every file in [dir] is
 * stale except [keep], the verified APK still waiting for the system installer in this process.
 * Best effort: a file that cannot be deleted now goes on the next start.
 */
fun cleanupDownloads(dir: File, keep: File?) {
    dir.listFiles()?.forEach { file ->
        if (keep == null || file.canonicalPath != keep.canonicalPath) file.deleteRecursively()
    }
}
