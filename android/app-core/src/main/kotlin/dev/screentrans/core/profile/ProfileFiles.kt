package dev.screentrans.core.profile

import com.google.gson.GsonBuilder
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import dev.screentrans.core.FileCache
import dev.screentrans.core.replaceFile
import screentrans.text.TermEdit
import java.io.File
import java.io.IOException
import java.nio.file.Files

/**
 * The profile and the glossary of each game, one JSON file each in profiles/ and glossary/ of [root] (same formats as
 * Windows). They are the user's work: a file that is there but cannot be read now is never replaced (IOException), and a
 * broken one is moved aside first. Any thread. An exception may name a file, which is a game: never log its message.
 */
class ProfileFiles(
    private val root: File,
    /** A restore replaces the files right now: what looks broken may be half written, and a change would be lost. */
    private val replacing: () -> Boolean = { false },
    /** Told the new name of a broken file; on the thread that found it. */
    private val setAside: (File) -> Unit = {},
    private val readText: (File) -> String = { it.readText() },
) {
    /** One for the process: every screen makes its own instance. */
    private companion object {
        val lock = Any()
        val seen = FileCache<Profile>()
    }

    private fun file(folder: String, id: String) =
        File(File(root, folder), id.map { if (it.isLetterOrDigit() || it in "._-") it else '_' }.joinToString("") + ".json")

    private fun profile(id: String) = file("profiles", id)

    fun glossary(id: String): File = file("glossary", id)

    fun hasProfile(id: String): Boolean = profile(id).exists()

    /** Null: the game has none. */
    fun read(id: String): Profile? = synchronized(lock) {
        val f = profile(id)
        // not remembered while a restore writes: its files may be half there
        if (replacing()) usable(f, Profile::parse) else seen.get(f) { usable(f, Profile::parse) }
    }

    /** Read, change and save it as one step; a game without a profile gets one called [name]. */
    fun change(id: String, name: String, how: (Profile) -> Profile) = synchronized(lock) {
        val now = read(id) ?: Profile(id, name)
        mayWrite(id)
        replaceFile(profile(id), how(now).serialize().toByteArray())
    }

    /** The game's own terms. */
    fun terms(id: String): List<TermEdit.Row> = synchronized(lock) { usable(glossary(id), TermEdit::parse).orEmpty() }

    /** (source, target or null: keep it as it is); a term that is there already gets the new target. */
    fun addTerms(id: String, terms: List<Pair<String, String?>>) = synchronized(lock) {
        val f = glossary(id)
        val saved = usable(f, { text -> TermEdit.parse(text)?.let { JsonParser.parseString(text).asJsonObject } }) ?: JsonObject()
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
        mayWrite(id)
        replaceFile(f, GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create().toJson(saved).toByteArray())
    }

    /**
     * The game's terms are [rows] now, with what was changed elsewhere since the page read [before] (see [mergeTerms]).
     * Returns what is saved. A file that is gone or broken has nothing to add.
     */
    fun saveTerms(id: String, before: List<TermEdit.Row>, rows: List<TermEdit.Row>): List<TermEdit.Row> = synchronized(lock) {
        val f = glossary(id)
        val now = usable(f, TermEdit::parse)
        TermEdit.clean(if (now == null) rows else mergeTerms(before, rows, now)).also {
            mayWrite(id)
            replaceFile(f, TermEdit.dump(it).toByteArray())
        }
    }

    /** What [parse] makes of the file; null: there is none, or it was broken and is moved aside. */
    private fun <T> usable(f: File, parse: (String) -> T?): T? {
        if (!f.exists()) return null
        parse(readText(f).removePrefix("\uFEFF"))?.let { return it }
        refuseWhileReplacing()
        val kept = generateSequence(1) { it + 1 }.map { File(f.path + ".bad" + if (it == 1) "" else "$it") }.first { !it.exists() }
        Files.move(f.toPath(), kept.toPath())
        setAside(kept)
        return null
    }

    /** A page that does not know its game yet has the id "": nothing belongs to that. */
    private fun mayWrite(id: String) {
        if (id.isBlank()) throw IOException("no game")
        refuseWhileReplacing()
    }

    private fun refuseWhileReplacing() {
        if (replacing()) throw IOException("a restore is running")
    }
}
