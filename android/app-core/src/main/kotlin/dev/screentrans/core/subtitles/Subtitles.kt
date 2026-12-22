package dev.screentrans.core.subtitles

import com.google.gson.GsonBuilder
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import java.util.Locale

/**
 * Phụ đề dịch sẵn: a game's ready Vietnamese translation, shown where OCR finds its English text.
 * Rules (shared with Windows app/subtitles): docs/superpowers/specs/2026-12-22-prebuilt-subtitles-design.md;
 * cases in shared/fixtures/subtitles.
 */
class SubtitleError(message: String) : Exception(message)

data class SubtitleEntry(val en: String, val vi: String)

data class SubtitleFile(
    val title: String,
    val exe: String,
    val version: String,
    val entries: List<SubtitleEntry>,
    val generator: String = "",
) {
    fun toJson(): String {
        val root = JsonObject()
        root.addProperty("format", FORMAT)
        root.addProperty("version", VERSION)
        root.add("game", JsonObject().apply {
            addProperty("title", title); addProperty("exe", exe); addProperty("version", version)
        })
        root.addProperty("source_lang", "en")
        root.addProperty("target_lang", "vi")
        root.addProperty("generator", generator.ifEmpty { "ScreenTrans" })
        root.add("entries", com.google.gson.JsonArray().apply {
            for (e in entries) add(JsonObject().apply { addProperty("en", e.en); addProperty("vi", e.vi) })
        })
        return GsonBuilder().disableHtmlEscaping().setPrettyPrinting().create().toJson(root)
    }

    companion object {
        const val FORMAT = "screentrans-subtitles"
        const val VERSION = 1

        private fun JsonElement?.text(): String =
            if (this != null && isJsonPrimitive && asJsonPrimitive.isString) asString else ""

        fun parse(text: String): SubtitleFile {
            val root = try {
                JsonParser.parseString(text)
            } catch (e: Exception) {
                throw SubtitleError("File phụ đề không đọc được (không phải JSON).")
            }
            val notOurs = SubtitleError("Đây không phải file phụ đề ScreenTrans.")
            if (!root.isJsonObject) throw notOurs
            val data = root.asJsonObject
            if (data["format"].text() != FORMAT) throw notOurs
            val v = data["version"]
            if (v == null || !v.isJsonPrimitive || !v.asJsonPrimitive.isNumber) throw notOurs
            val version = v.asDouble
            if (version < 1 || version != Math.floor(version)) throw notOurs
            if (version > VERSION) throw SubtitleError("File phụ đề mới hơn bản ScreenTrans này, hãy cập nhật app.")
            val raw = data["entries"]
            val entries = mutableListOf<SubtitleEntry>()
            val seen = HashSet<String>()
            if (raw != null && raw.isJsonArray) for (item in raw.asJsonArray) {
                if (!item.isJsonObject) continue
                val en = item.asJsonObject["en"].text().trim()
                val vi = item.asJsonObject["vi"].text().trim()
                if (en.isEmpty() || vi.isEmpty() || !seen.add(en)) continue  // empty, or the same English twice
                entries += SubtitleEntry(en, vi)
            }
            if (entries.isEmpty()) throw SubtitleError("File phụ đề không có đoạn nào.")
            val game = data["game"]?.takeIf { it.isJsonObject }?.asJsonObject ?: JsonObject()
            return SubtitleFile(game["title"].text().trim(), game["exe"].text().trim().lowercase(Locale.ROOT),
                game["version"].text().trim(), entries, data["generator"].text())
        }
    }
}

/** [entry]'s words [start]..[end] are on screen; [text] is the Vietnamese to show for them. */
data class SubtitleMatch(val entry: Int, val start: Int, val end: Int, val text: String)

private val PLACEHOLDER = Regex("""\{[^{}\n]*\}|%(?:\d+\$)?[sdif@]""")
private val WORD = Regex("""[\p{L}\p{N}]+""")
private val PARAGRAPH_BREAK = Regex("""(?U)\n\s*\n""")
private const val SHINGLE = 3
private const val MIN_WORDS = 4
private const val MAX_POSTINGS = 64  // a phrase in more passages than this does not vote

internal fun subtitleWords(text: String): List<String> =
    WORD.findAll(PLACEHOLDER.replace(text, " ").lowercase(Locale.ROOT)).map { it.value }.toList()

/** (start, end) of each non-blank paragraph, paragraphs split by blank lines. */
private fun paragraphSpans(text: String): List<IntRange> {
    val spans = mutableListOf<IntRange>()
    var start = 0
    for (m in PARAGRAPH_BREAK.findAll(text)) {
        spans += start until m.range.first
        start = m.range.last + 1
    }
    spans += start until text.length
    return spans.filter { text.substring(it.first, it.last + 1).isNotBlank() }
}

private class Passage(en: String, val vi: String) {
    val paraWords = mutableListOf<Pair<Int, Int>>()  // (first word, word count) per English paragraph
    val words = mutableListOf<String>()
    val viSpans = paragraphSpans(vi)

    init {
        for (r in paragraphSpans(en)) {
            val ws = subtitleWords(en.substring(r.first, r.last + 1))
            paraWords += words.size to ws.size
            words += ws
        }
    }

    /** Where word [t] of the English text falls in the Vietnamese text. */
    fun charAt(t: Int): Int {
        val total = words.size
        if (t >= total) return vi.length
        if (paraWords.size == viSpans.size) {  // paragraph by paragraph, then in proportion inside it
            for (i in paraWords.indices) {
                val (a, n) = paraWords[i]
                val b = viSpans[i].first
                val len = viSpans[i].last + 1 - b
                if (t >= a && t < a + n) return b + (t - a) * len / n
            }
        }
        return (t.toLong() * vi.length / total).toInt()
    }

    fun slice(s: Int, e: Int): String {
        var cs = charAt(s)
        var ce = charAt(e + 1)
        if (cs < vi.length && !vi[cs].isWhitespace()) while (cs > 0 && !vi[cs - 1].isWhitespace()) cs--
        if (ce > 0 && ce < vi.length && !vi[ce - 1].isWhitespace()) while (ce < vi.length && !vi[ce].isWhitespace()) ce++
        return vi.substring(cs, ce).trim()
    }
}

/** Built once per file (a game's subtitles), then asked about every OCR read. */
class SubtitleIndex(val file: SubtitleFile) {
    private val passages = file.entries.map { Passage(it.en, it.vi) }
    private val postings: Map<List<String>, List<Pair<Int, Int>>>

    init {
        val all = HashMap<List<String>, MutableList<Pair<Int, Int>>>()
        passages.forEachIndexed { i, p ->
            for (k in 0..p.words.size - SHINGLE) all.getOrPut(p.words.subList(k, k + SHINGLE).toList()) { mutableListOf() } += i to k
        }
        postings = all.filterValues { it.size <= MAX_POSTINGS }
    }

    val size: Int get() = passages.size

    fun match(visible: String): SubtitleMatch? {
        val w = subtitleWords(visible)
        val n = w.size
        if (n < MIN_WORDS) return null
        val votes = HashMap<Pair<Int, Int>, Int>()
        for (k in 0..n - SHINGLE) {
            for ((entry, pos) in postings[w.subList(k, k + SHINGLE)].orEmpty()) {
                val key = entry to pos - k
                votes[key] = (votes[key] ?: 0) + 1
            }
        }
        val best = votes.entries.minWithOrNull(compareBy<Map.Entry<Pair<Int, Int>, Int>>(
            { -it.value }, { passages[it.key.first].words.size }, { it.key.first }, { it.key.second })) ?: return null
        val shingles = n - SHINGLE + 1
        if (best.value < maxOf(2, Math.ceil(0.4 * shingles).toInt())) return null
        val (entry, offset) = best.key
        val p = passages[entry]
        val s = maxOf(0, offset)
        val e = minOf(p.words.size - 1, offset + n - 1)
        return SubtitleMatch(entry, s, e, p.slice(s, e))
    }
}
