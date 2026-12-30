package dev.screentrans.core.backup

import java.io.File
import java.io.InputStream
import java.io.OutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

/**
 * User-data backup for the one-time signature change (spec §7): profiles, glossaries, history, the two JSONL
 * logs and LLM usage, plus shared_prefs. Models are re-downloadable and Keystore keys are not
 * exportable, so neither is included. Restore validates every entry (zip-slip) before writing.
 */
class Backup(
    private val filesDir: File,
    private val sharedPrefsFile: File,
    /**
     * Makes these the app's settings and waits until they are saved; throws when they are not. Not by writing the file:
     * Android writes the whole of it from memory at the next change, over whatever a restore put there.
     */
    private val applyPrefs: (Map<String, Any>) -> Unit,
) {
    private val prefsEntry = "shared_prefs/${sharedPrefsFile.name}"
    private val dirs = listOf("profiles", "glossary", "llm", "history")
    private val files = listOf("translations.jsonl", "corrections.jsonl")

    fun writeZip(out: OutputStream) {
        ZipOutputStream(out).use { zip ->
            fun entry(name: String, file: File) {
                zip.putNextEntry(ZipEntry(name))
                file.inputStream().use { it.copyTo(zip) }
                zip.closeEntry()
            }
            for (dir in dirs) {
                val root = File(filesDir, dir)
                if (root.isDirectory) root.walkTopDown().filter { it.isFile && !it.name.endsWith(".tmp") }.forEach {
                    entry("$dir/${it.relativeTo(root).invariantSeparatorsPath}", it)
                }
            }
            for (name in files) {
                val f = File(filesDir, name)
                if (f.isFile) entry(name, f)
            }
            if (sharedPrefsFile.isFile) entry(prefsEntry, sharedPrefsFile)
        }
    }

    /** The settings that were in the zip, now applied; null when it held none. */
    fun restore(input: InputStream): Map<String, Any>? {
        val entries = mutableListOf<Pair<String, ByteArray>>()
        ZipInputStream(input).use { zip ->
            var e = zip.nextEntry
            while (e != null) {
                if (!e.isDirectory) {
                    val name = e.name
                    if (!safe(name)) throw BackupError("File zip không hợp lệ.")  // not the name: it can be a game
                    entries += name to zip.readBytes()
                }
                e = zip.nextEntry
            }
        }
        if (entries.none { it.first == prefsEntry || it.first.startsWith("profiles/") }) {
            throw BackupError("File zip không phải bản sao lưu ScreenTrans.")
        }
        val prefs = entries.lastOrNull { it.first == prefsEntry }?.let { (_, bytes) ->
            PrefsXml.parse(bytes) ?: throw BackupError("Chưa khôi phục gì: file zip hỏng.")
        }
        for ((name, bytes) in entries) {
            if (name.startsWith("shared_prefs/")) continue
            val target = File(filesDir, name)
            target.parentFile?.mkdirs()
            target.writeBytes(bytes)
        }
        prefs?.let(applyPrefs)
        return prefs
    }

    /** Relative unix paths only: no absolute paths, drive letters, backslashes or ".." segments. */
    private fun safe(name: String): Boolean =
        name.isNotBlank() && !name.startsWith("/") && '\\' !in name && ':' !in name &&
            name.split('/').none { it.isEmpty() || it == ".." || it == "." }
}
