package screentrans.text

import com.google.gson.Gson
import com.google.gson.JsonParseException
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** One batch of sentences in, one translation per sentence out (blank in -> ""). */
fun interface SentenceTranslator {
    fun translate(texts: List<String>): List<String>
}

/**
 * A remote LLM (Phase 5): glossary terms go in its prompt; null = unusable right now, translate with [local].
 * Same contract as windows/app/translate/llm.LlmTranslator.
 */
interface RemoteEngine {
    val modelId: String
    val local: SentenceTranslator
    val localModelId: String
    fun translateCtx(texts: List<String>, glossary: Map<String, String?>): List<String>?
    fun available(): Boolean
    fun setSpeaker(name: String?)
    fun setExamples(examples: List<Pair<String, String>>)
}

/** Unicode whitespace like Python str.split; written out because Android's ICU regex lacks the U inline flag. */
val UNICODE_WS = Regex("[\\s\\p{Z}\\u0085\\u001c-\\u001f]+")

fun normalizeText(text: String): String = text.trim().split(UNICODE_WS).filter { it.isNotEmpty() }.joinToString(" ")

/**
 * LRU keyed by (model id, normalized sentence). [file]: kept there for the next start, one JSON line for each translation,
 * only while [saves]; a file that cannot be read or written costs no translation. Use one instance from a single thread.
 */
class TranslationCache(private val maxItems: Int, private val file: File? = null, private val saves: () -> Boolean = { true }) {
    private val map = object : LinkedHashMap<String, String>(16, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, String>?) = size > maxItems
    }

    private fun key(model: String, text: String) = model + "\u0000" + normalizeText(text)
    fun get(model: String, text: String): String? = map[key(model, text)]
    fun put(model: String, text: String, translation: String) {
        val key = key(model, text)
        if (map.put(key, translation) == translation || file == null || !saves()) return
        try {
            synchronized(LOCK) {
                file.parentFile?.mkdirs()
                file.appendText(line(key, translation))
            }
        } catch (e: IOException) {  // no space, no access
        }
    }

    init {
        if (file != null) synchronized(LOCK) { load(file) }
    }

    private fun load(file: File) {
        var lines = 0
        try {
            if (!file.isFile) return
            file.forEachLine { text ->
                if (text.isBlank()) return@forEachLine
                lines++
                val pair = try {
                    GSON.fromJson(text, Array<String?>::class.java)
                } catch (e: JsonParseException) {  // the app was killed while it wrote this one
                    null
                }
                if (pair?.size == 2) map[pair[0] ?: return@forEachLine] = pair[1] ?: return@forEachLine
            }
            if (lines <= 2 * maxItems) return
            val part = partOf(file)
            part.writeText(map.entries.joinToString("") { line(it.key, it.value) })
            Files.move(part.toPath(), file.toPath(), StandardCopyOption.REPLACE_EXISTING)
        } catch (e: IOException) {
        }
    }

    /** The line break comes first: a line that broke off does not swallow the next one. */
    private fun line(key: String, translation: String) = "\n" + GSON.toJson(arrayOf(key, translation))

    companion object {
        private val GSON = Gson()
        private val LOCK = Any()  // what is deleted must not come back with a write that was under way

        /** Any thread: what is saved goes; false when it is still there. */
        fun forget(file: File): Boolean = synchronized(LOCK) {
            listOf(partOf(file), file).map { !it.exists() || it.delete() }.all { it }
        }

        /** The shorter file while it is written; it stays when the app is killed then. */
        private fun partOf(file: File) = File(file.path + ".part")
    }
}

/** Split text over `limit` tokens at , ; : first, then between words (port of ct2.split_long). */
fun splitLong(text: String, countTokens: (String) -> Int, limit: Int = 150): List<String> {
    if (countTokens(text) <= limit) return listOf(text)
    val out = mutableListOf<String>()
    var current = ""
    for (piece in text.split(Regex("(?<=[,;:])\\s+"))) {
        val candidate = "$current $piece".trim()
        if (countTokens(candidate) <= limit) {
            current = candidate
            continue
        }
        if (current.isNotEmpty()) out.add(current)
        if (countTokens(piece) <= limit) {
            current = piece
            continue
        }
        current = ""
        for (word in piece.split(" ").filter { it.isNotEmpty() }) {
            val cand = "$current $word".trim()
            if (current.isNotEmpty() && countTokens(cand) > limit) {
                out.add(current)
                current = word
            } else {
                current = cand
            }
        }
    }
    if (current.isNotEmpty()) out.add(current)
    return out
}

/**
 * A model stuck in a loop ("may may may may"): a word repeated 3+ times in a row is kept once
 * (Vietnamese doubles such as "từ từ" stay). Same as windows/app/pipeline.collapse_repeats.
 */
fun collapseRepeats(text: String): String {
    val words = text.split(" ")
    val out = mutableListOf<String>()
    var i = 0
    while (i < words.size) {
        var j = i
        while (j + 1 < words.size && words[i].isNotEmpty() && words[j + 1].equals(words[i], ignoreCase = true)) j++
        if (j - i < 2) out.addAll(words.subList(i, j + 1)) else out.add(words[i])
        i = j + 1
    }
    return out.joinToString(" ")
}

private const val JUNK_MARKS = "#*_~|"

/**
 * Strip marks the model invented around a translation ("# Chuyển lên #", "**...**") when the source has
 * none of them, then collapse looping words. Same as windows/app/pipeline.clean_output.
 */
fun cleanOutput(source: String, text: String): String {
    val t = if (source.none { it in JUNK_MARKS }) text.trim().trim { it in JUNK_MARKS || it == ' ' }.trim() else text
    return collapseRepeats(t)
}

data class Segment(
    val kind: Kind,
    val source: String,
    val translation: String?,
    val left: Float,
    val top: Float,
    val right: Float,
    val bottom: Float,
    /** Tilted text: the box is in the frame rotated by -angle ([Deskew]). */
    val angle: Float = 0f,
    val lineHeight: Float = 0f,
    /** Distance between the source rows (0: one row); the translation follows these rows. */
    val linePitch: Float = 0f,
    /** (source, translation) in reading order: corrections go by sentence. */
    val sentences: List<Pair<String, String>> = emptyList(),
    /** A ready-made subtitle: the whole entry (en, vi), not the visible slice. */
    val passage: Pair<String, String>? = null,
)

/**
 * What can be edited: one segment per sentence. Names and subtitles are dropped (subtitles are drawn before any
 * override is looked up); Live's segments, already one sentence, stay as they are.
 */
fun sentenceSegments(segments: List<Segment>): List<Segment> =
    segments.filter { it.kind == Kind.TEXT && it.passage == null }.flatMap { seg ->
        if (seg.sentences.isEmpty()) listOf(seg)
        else seg.sentences.map { seg.copy(source = it.first, translation = it.second, sentences = listOf(it)) }
    }

/** A shown segment after the user corrected some of its sentences. */
fun replaceTranslation(seg: Segment, fixed: Map<String, String>): Segment {
    if (seg.kind != Kind.TEXT || seg.passage != null) return seg
    if (seg.sentences.isEmpty()) return fixed[seg.source]?.let { seg.copy(translation = it) } ?: seg  // one sentence
    if (seg.sentences.none { it.first in fixed }) return seg
    val sentences = seg.sentences.map { (source, text) -> source to (fixed[source] ?: text) }
    return seg.copy(translation = sentences.joinToString(" ") { it.second }, sentences = sentences)
}

/** Training data: every freshly translated sentence (never cache hits or the user's own fixes). */
fun interface PairLogger {
    fun log(game: String, model: String, source: String, translation: String)
}

/** Port of windows/app/pipeline.py (without OCR). Use one instance from a single thread. */
class Pipeline(
    private var translator: SentenceTranslator,
    private var modelId: String,
    private var glossary: Glossary,
    private val cache: TranslationCache,
    private val tracker: ProperNounTracker? = null,
    /** The version of a model by its id: another one must not reuse what the last one translated. */
    private val versionOf: (String) -> String = { "0" },
    overrides: Map<String, String> = emptyMap(),
    private val pairLogger: PairLogger? = null,
) {
    private val overrides = LinkedHashMap<String, String>().apply { overrides.forEach { (k, v) -> put(normalizeText(k), v) } }
    private var engine: RemoteEngine? = null

    /** The sentences translated last were for the remote engine, but the on-device model did (some of) them. */
    var fellBack = false
        private set

    /** The game being translated (credits the training rows), updated on each setGame. */
    var game: String = ""
        private set

    /** Cache key prefix: a new model version or glossary edit must not reuse old translations. */
    val cacheNs: String get() = ns(engine?.modelId ?: modelId)

    private fun ns(model: String) = "$model@${versionOf(model)}#${glossary.digest()}"

    /** The model that translates now: the remote engine's "engine:model", else the on-device model. */
    val activeModelId: String get() = engine?.modelId ?: modelId

    /** The on-device model in use now and its id (the engine keeps the bundle's first one as the default). */
    val local: Pair<SentenceTranslator, String> get() = translator to modelId

    /** The on-device model for the next jobs (one per mode); its translations are cached under [modelId]. */
    fun setLocal(translator: SentenceTranslator, modelId: String) {
        this.translator = translator
        this.modelId = modelId
    }

    /** The game's remote LLM, or null for the on-device model. */
    fun setEngine(engine: RemoteEngine?) {
        this.engine = engine
        engine?.setExamples(examples())
    }

    /** The user's latest corrections (source, fix), for a remote LLM to follow. */
    fun examples(): List<Pair<String, String>> = overrides.entries.map { it.key to it.value }.takeLast(EXAMPLES)

    private fun speaker(paragraphs: List<Paragraph>, onlyOne: Boolean = false) {
        val e = engine ?: return
        val names = paragraphs.filter { it.kind == Kind.NAME }.map { it.text }
        e.setSpeaker(if (names.isNotEmpty() && (names.size == 1 || !onlyOne)) names[0] else null)
    }

    /** Switch to another game's glossary and the user's translations for it. */
    fun setGame(glossary: Glossary, overrides: Map<String, String>, game: String = this.game) {
        this.game = game
        this.glossary = glossary
        fellBack = false
        this.overrides.clear()
        overrides.forEach { (k, v) -> this.overrides[normalizeText(k)] = v }
        engine?.setExamples(examples())
    }

    /** The user fixed a translation: use it from now on, before cache and model. */
    fun correct(source: String, corrected: String) {
        val key = normalizeText(source)
        overrides.remove(key)  // newest last
        overrides[key] = corrected
        engine?.setExamples(examples())
    }

    /** A glossary term the user added (target null/blank = keep the source unchanged). */
    fun addTerm(source: String, target: String?) = glossary.addEntry(source, target)

    /** The user's translations (to save into the game profile). */
    fun overrides(): Map<String, String> = HashMap(overrides)

    private fun observe(sentences: List<String>) {
        val t = tracker ?: return
        for (s in sentences) for (term in t.observe(s)) glossary.addKeep(term)
    }

    /**
     * [remoteOk] false: the on-device model only (the remote engine is down). [fallback] false: null instead of
     * translating locally when the remote engine fails (the caller falls back sentence by sentence).
     */
    private fun translateSentences(sentences: List<String>, remoteOk: Boolean = true, fallback: Boolean = true): Map<String, String>? {
        val done = HashMap<String, String>()
        val todo = mutableListOf<String>()
        val ns = cacheNs
        fellBack = false
        for (s in sentences.distinct()) {
            val fixed = overrides[normalizeText(s)]
            if (fixed != null) {  // the user's own translation wins over cache and model
                done[s] = fixed
                continue
            }
            val hit = cache.get(ns, s)
            if (hit != null) done[s] = hit else todo.add(s)
        }
        if (todo.isEmpty()) return done
        val e = engine
        if (e != null) {  // a remote LLM: glossary terms go in the prompt, no placeholders
            val outputs = if (remoteOk) e.translateCtx(todo, glossary.termsIn(todo)) else null
            if (outputs == null && !fallback) return null
            if (outputs != null) {
                todo.forEachIndexed { i, s ->
                    done[s] = cleanOutput(s, outputs[i]).also {
                        cache.put(ns, s, it)
                        pairLogger?.log(game, e.modelId, s, it)
                    }
                }
                return done
            }
            // unavailable right now: the on-device model, cached under its own name (never the remote one)
            fellBack = true
            val localNs = ns(e.localModelId)
            val rest = todo.filter { s -> cache.get(localNs, s)?.also { done[s] = it } == null }
            if (rest.isNotEmpty()) done.putAll(translateLocal(rest, e.local, localNs, e.localModelId))
            return done
        }
        done.putAll(translateLocal(todo, translator, ns, modelId))
        return done
    }

    /** An on-device model with glossary placeholders; cached under [ns]. */
    private fun translateLocal(todo: List<String>, translator: SentenceTranslator, ns: String, model: String): Map<String, String> {
        val done = HashMap<String, String>()
        val protected = todo.map { glossary.protect(it) }
        val outputs = translator.translate(protected.map { it.first })
        val retry = mutableListOf<String>()
        for ((i, s) in todo.withIndex()) {
            val values = protected[i].second
            val restored = (if (values.isEmpty()) outputs[i] else glossary.restore(outputs[i], values))?.let { cleanOutput(s, it) }
            if (restored == null) retry.add(s) else done[s] = restored
        }
        if (retry.isNotEmpty()) {  // the model damaged a placeholder: translate without glossary protection
            translator.translate(retry).forEachIndexed { i, out -> done[retry[i]] = out }
        }
        for (s in todo) {
            if (s !in retry) cache.put(ns, s, done.getValue(s))  // never cache the degraded retry
            pairLogger?.log(game, model, s, done.getValue(s))
        }
        return done
    }

    private fun segment(p: Paragraph, translated: Map<String, String>) =
        if (p.kind == Kind.NAME) Segment(Kind.NAME, p.text, null, p.left, p.top, p.right, p.bottom, p.angle, p.lineHeight, p.linePitch)
        else Segment(Kind.TEXT, p.text, p.sentences.joinToString(" ") { translated.getValue(it) }, p.left, p.top, p.right, p.bottom, p.angle, p.lineHeight, p.linePitch,
            p.sentences.map { it to translated.getValue(it) })

    /** One translator batch for every sentence (region mode). */
    fun translateParagraphs(paragraphs: List<Paragraph>): List<Segment> {
        val sentences = paragraphs.filter { it.kind == Kind.TEXT }.flatMap { it.sentences }
        observe(sentences)
        speaker(paragraphs)
        val translated = if (sentences.isEmpty()) emptyMap() else translateSentences(sentences)!!
        return paragraphs.map { segment(it, translated) }
    }

    /** Live: after each translated sentence yield all segments; untranslated sentences show "…". */
    fun iterSentences(paragraphs: List<Paragraph>, speaker: String? = null): Sequence<List<Segment>> = sequence {
        val textSentences = paragraphs.filter { it.kind == Kind.TEXT }.flatMap { it.sentences }
        observe(textSentences)
        val done = HashMap<String, String>()
        fun snapshot() = paragraphs.map { p ->
            if (p.kind == Kind.NAME) Segment(Kind.NAME, p.text, null, p.left, p.top, p.right, p.bottom, p.angle, p.lineHeight, p.linePitch)
            else Segment(Kind.TEXT, p.text, p.sentences.joinToString(" ") { done[it] ?: "…" }, p.left, p.top, p.right, p.bottom, p.angle, p.lineHeight, p.linePitch,
                p.sentences.mapNotNull { s -> done[s]?.let { s to it } })
        }
        val order = textSentences.distinct()
        if (order.isEmpty()) {
            yield(snapshot())
            return@sequence
        }
        if (speaker != null) engine?.setSpeaker(speaker) else speaker(paragraphs)  // Live: the name comes with the job
        var remoteOk = true
        val e = engine
        if (e != null) {  // one remote call, then show the sentences one by one
            val all = if (e.available()) translateSentences(order, fallback = false) else null
            if (all != null) {
                for (s in order) {
                    done[s] = all.getValue(s)
                    yield(snapshot())
                }
                return@sequence
            }
            remoteOk = false  // down: the on-device model, still sentence by sentence
        }
        for (s in order) {
            done.putAll(translateSentences(listOf(s), remoteOk)!!)
            yield(snapshot())
        }
    }

    /** Each paragraph as soon as it is translated (full-screen mode shows blocks progressively). */
    fun iterSegments(paragraphs: List<Paragraph>): Sequence<Segment> = sequence {
        observe(paragraphs.filter { it.kind == Kind.TEXT }.flatMap { it.sentences })
        speaker(paragraphs, onlyOne = true)  // a whole screen: a speaker only when there is a single name
        for (p in paragraphs) {
            val translated = if (p.kind == Kind.TEXT && p.sentences.isNotEmpty()) translateSentences(p.sentences)!! else emptyMap()
            yield(segment(p, translated))
        }
    }

    private companion object {
        const val EXAMPLES = 5
    }
}
