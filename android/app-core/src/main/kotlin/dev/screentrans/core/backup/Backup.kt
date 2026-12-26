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
class Backup(private val filesDir: File, private val sharedPrefsFile: File) {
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
            if (sharedPrefsFile.isFile) entry("shared_prefs/${sharedPrefsFile.name}", sharedPrefsFile)
        }
    }

    fun restore(input: InputStream) {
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
        if (entries.none { it.first == "shared_prefs/${sharedPrefsFile.name}" || it.first.startsWith("profiles/") }) {
            throw BackupError("File zip không phải bản sao lưu ScreenTrans.")
        }
        for ((name, bytes) in entries) {
            val target = if (name.startsWith("shared_prefs/")) {
                File(sharedPrefsFile.parentFile, name.removePrefix("shared_prefs/"))
            } else {
                File(filesDir, name)
            }
            target.parentFile?.mkdirs()
            target.writeBytes(bytes)
        }
    }

    /** Relative unix paths only: no absolute paths, drive letters, backslashes or ".." segments. */
    private fun safe(name: String): Boolean =
        name.isNotBlank() && !name.startsWith("/") && '\\' !in name && ':' !in name &&
            name.split('/').none { it.isEmpty() || it == ".." || it == "." }
}
