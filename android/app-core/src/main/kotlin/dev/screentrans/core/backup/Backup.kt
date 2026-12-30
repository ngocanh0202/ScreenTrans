package dev.screentrans.core.backup

import dev.screentrans.core.moveOver
import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

/**
 * User-data backup for the one-time signature change (spec §7): profiles, glossaries, history, the two JSONL
 * logs and LLM usage, plus shared_prefs. Models are re-downloadable and Keystore keys are not
 * exportable, so neither is included. Restore validates every entry (zip-slip) before writing, leaves out what [writeZip] never
 * writes, and writes them all next to the user's files before it replaces the first of those.
 */
class Backup internal constructor(
    private val filesDir: File,
    private val sharedPrefsFile: File,
    private val disk: RestoreDisk,
    /**
     * Makes these the app's settings and waits until they are saved; throws when they are not. Not by writing the file:
     * Android writes the whole of it from memory at the next change, over whatever a restore put there.
     */
    private val applyPrefs: (Map<String, Any>) -> Unit,
) {
    constructor(filesDir: File, sharedPrefsFile: File, applyPrefs: (Map<String, Any>) -> Unit) :
        this(filesDir, sharedPrefsFile, RestoreDisk(), applyPrefs)

    private val prefsEntry = "shared_prefs/${sharedPrefsFile.name}"
    private val dirs = listOf("profiles", "glossary", "llm", "history")
    private val files = listOf("translations.jsonl", "corrections.jsonl")
    private val restoring = File(filesDir, "restore")  // left out of Android's own backup: res/xml/backup_rules.xml
    private val staged = File(restoring, "files")
    private val moving = File(restoring, "moving")  // there from before the first file is replaced until the restore is over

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

    /**
     * Puts the files and settings of the zip in the place of the user's.
     *
     * @throws BackupError which says whether anything of the user's was replaced; an error of [input] comes as it is, nothing
     * was replaced then
     */
    fun restore(input: InputStream) {
        val entries = LinkedHashMap<String, ByteArray>()
        ZipInputStream(input).use { zip ->
            var e = zip.nextEntry
            while (e != null) {
                if (!e.isDirectory) {
                    val name = e.name
                    if (!safe(name)) throw BackupError("File zip không hợp lệ.")  // not the name: it can be a game
                    if (ours(name)) entries[name] = zip.readBytes()
                }
                e = zip.nextEntry
            }
        }
        if (entries.keys.none { it == prefsEntry || it.startsWith("profiles/") }) {
            throw BackupError("File zip không phải bản sao lưu ScreenTrans.")
        }
        val prefs = entries[prefsEntry]?.let {
            PrefsXml.parse(it) ?: throw BackupError("Chưa khôi phục gì: file zip hỏng.")
        }
        val restored = entries - prefsEntry
        try {
            cleanUp()
            try {
                for ((name, bytes) in restored) disk.write(File(staged, name).apply { parentFile.mkdirs() }, bytes)
                disk.write(moving.apply { parentFile.mkdirs() }, ByteArray(0))
            } catch (e: Exception) {
                throw BackupError("Chưa khôi phục gì: bộ nhớ máy không ghi được. Dữ liệu hiện tại còn nguyên.")
            }
            try {
                for (name in restored.keys) disk.move(File(staged, name), File(filesDir, name).apply { parentFile.mkdirs() })
                prefs?.let(applyPrefs)
            } catch (e: Exception) {
                throw BackupError(PARTLY)
            }
        } finally {
            cleanUp()
        }
    }

    /** Was a restore killed when it may have replaced a part of the files ([PARTLY])? Until [cleanUp]; not while one runs. */
    fun interrupted(): Boolean = moving.exists()

    /** Remove what a restore that was killed left behind. Not while one runs. */
    fun cleanUp() {
        restoring.deleteRecursively()
    }

    internal companion object {
        const val PARTLY = "Khôi phục chưa xong: một phần dữ liệu có thể đã bị thay bằng bản trong file. Hãy khôi phục lại từ file đó."
    }

    /** What [writeZip] may have written, also that of an older version. */
    private fun ours(name: String): Boolean =
        name == prefsEntry || name in files || dirs.any { name.startsWith("$it/") }

    /** Relative unix paths only: no absolute paths, drive letters, backslashes or ".." segments. */
    private fun safe(name: String): Boolean =
        name.isNotBlank() && !name.startsWith("/") && '\\' !in name && ':' !in name &&
            name.split('/').none { it.isEmpty() || it == ".." || it == "." }
}

/** Open so that tests can make a step fail. */
internal open class RestoreDisk {
    /** Waits until it is on the disk: the old file goes away next. */
    open fun write(file: File, data: ByteArray) = FileOutputStream(file).use {
        it.write(data)
        it.fd.sync()
    }

    open fun move(from: File, to: File) = moveOver(from, to)
}
