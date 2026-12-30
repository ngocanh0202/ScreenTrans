package dev.screentrans.core.profile

import com.google.gson.GsonBuilder
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import screentrans.text.TermEdit
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/**
 * The profile and the glossary of each game, one JSON file each in profiles/ and glossary/ of [root] (same formats as
 * Windows). They are the user's work: a file that is there but cannot be read now is never replaced (IOException), and a
 * broken one is moved aside first. Any thread. An exception may name a file, which is a game: never log its message.
 */
class ProfileFiles(
    private val root: File,
    /** A restore replaces the files right now: what looks broken may be half written, and a change would be lost. */
    private val replacing: () -> Boolean = { false },
    private val readText: (File) -> String = { it.readText() },
) {
    /** One for the process: every screen makes its own instance. */
    private companion object {
        val lock = Any()
    }

    private fun file(folder: String, id: String) =
        File(File(root, folder), id.map { if (it.isLetterOrDigit() || it in "._-") it else '_' }.joinToString("") + ".json")

    private fun profile(id: String) = file("profiles", id)

    fun glossary(id: String): File = file("glossary", id)

    fun hasProfile(id: String): Boolean = profile(id).exists()

    /** Null: the game has none. */
    fun read(id: String): Profile? = synchronized(lock) { usable(profile(id), Profile::parse) {} }

    /** Read, change and save it as one step; a game without a profile gets one called [name]. */
    fun change(id: String, name: String, how: (Profile) -> Profile) = synchronized(lock) {
        val now = read(id) ?: Profile(id, name)
        refuseWhileReplacing()
        write(profile(id), how(now).serialize())
    }

    /** The game's own terms; [setAside]: told the new name of a broken file. */
    fun terms(id: String, setAside: (File) -> Unit = {}): List<TermEdit.Row> =
        synchronized(lock) { usable(glossary(id), TermEdit::parse, setAside).orEmpty() }

    /** (source, target or null: keep it as it is); a term that is there already gets the new target. */
    fun addTerms(id: String, terms: List<Pair<String, String?>>) = synchronized(lock) {
        val f = glossary(id)
        val saved = usable(f, { text -> TermEdit.parse(text)?.let { JsonParser.parseString(text).asJsonObject } }) {} ?: JsonObject()
        val sources = terms.map { it.first.lowercase() }.toSet()
        val entries = JsonArray()
        for (e in saved["entries"]?.asJsonArray ?: JsonArray()) {
            val source = (e as? JsonObject)?.get("source")?.takeIf { it.isJsonPrimitive }?.asString
            if (source?.lowercase() !in sources) entries.add(e)
        }
        for ((source, target) in terms) entries.add(JsonObject().apply {
            addProperty("source", source)
            addProperty("type", if (target.isNullOrBlank()) "keep" else "map")
            if (!target.isNullOrBlank()) addProperty("target", target)
            addProperty("case_sensitive", true)
        })
        saved.add("entries", entries)
        refuseWhileReplacing()
        write(f, GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create().toJson(saved))
    }

    /** All terms of the game are [rows] now (already cleaned). */
    fun saveTerms(id: String, rows: List<TermEdit.Row>) = synchronized(lock) {
        refuseWhileReplacing()
        write(glossary(id), TermEdit.dump(rows))
    }

    /** What [parse] makes of the file; null: there is none, or it was broken and is moved aside. */
    private fun <T> usable(f: File, parse: (String) -> T?, setAside: (File) -> Unit): T? {
        if (!f.exists()) return null
        parse(readText(f).removePrefix("\uFEFF"))?.let { return it }
        refuseWhileReplacing()
        val kept = generateSequence(1) { it + 1 }.map { File(f.path + ".bad" + if (it == 1) "" else "$it") }.first { !it.exists() }
        Files.move(f.toPath(), kept.toPath())
        setAside(kept)
        return null
    }

    private fun refuseWhileReplacing() {
        if (replacing()) throw IOException("a restore is running")
    }

    private fun write(f: File, text: String) {
        f.parentFile.mkdirs()
        val tmp = File(f.path + ".tmp")
        tmp.writeText(text)
        Files.move(tmp.toPath(), f.toPath(), StandardCopyOption.REPLACE_EXISTING)
    }
}
