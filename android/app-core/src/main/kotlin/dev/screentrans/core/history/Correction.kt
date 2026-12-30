package dev.screentrans.core.history

import dev.screentrans.core.profile.Profile
import dev.screentrans.core.profile.ProfileFiles
import screentrans.text.Segment
import screentrans.text.normalizeText
import screentrans.text.sentenceSegments

// Correcting a translation, on the history page and over the game. Same rules as windows/app/gui/history_page.py.

/** What the user made of [translation]; "" while [text] is no correction of it. */
private fun correctionOf(translation: String, text: String): String = normalizeText(text)
    .takeIf { it != "…" && it != normalizeText(translation) }.orEmpty()

private fun correctionOf(entry: HistoryEntry, text: String): String =
    if (entry.kind == "subtitle") "" else correctionOf(entry.translation, text)

/** [profile] with [text] as the user's own translation of [entry], the newest one last. */
fun applyCorrection(profile: Profile, entry: HistoryEntry, text: String): Profile {
    val corrected = correctionOf(entry, text)
    if (corrected.isEmpty()) return profile
    val source = normalizeText(entry.source)
    return profile.copy(overrides = profile.overrides - source + (source to corrected))
}

/** The sentences of a result that can be corrected, each once: the first of those with the same source. */
fun correctable(segments: List<Segment>): List<Segment> =
    sentenceSegments(segments).filter { !it.translation.isNullOrEmpty() }.distinctBy { normalizeText(it.source) }

/** One fix: the source sentence, the machine translation, the user's translation. */
data class Fix(val source: String, val machine: String, val corrected: String)

/** What the user corrected of the [shown] sentences; [typed]: the text of each box. */
fun fixes(shown: List<Segment>, typed: List<String>): List<Fix> = shown.zip(typed).mapNotNull { (seg, box) ->
    val machine = seg.translation.orEmpty()
    correctionOf(machine, box).takeIf { it.isNotEmpty() }?.let { Fix(seg.source, machine, it) }
}

const val NOT_SAVED = "Không lưu được. Nội dung vẫn còn ở đây, hãy thử lại."

/** Which part was saved; what was not asked for counts as saved. */
data class Saved(val text: Boolean, val terms: Boolean) {
    val all: Boolean get() = text && terms

    /** What to tell of a save of a translation ([texts]) and of terms ([added]); null: all is saved. */
    fun failed(texts: Boolean, added: Boolean): String? = when {
        all -> null
        text && texts -> "Đã lưu bản dịch. Chưa lưu được thuật ngữ, hãy thử lại."
        terms && added -> "Đã lưu thuật ngữ. Chưa lưu được bản dịch, hãy thử lại."
        else -> NOT_SAVED
    }
}

/** Saves a correction to the files of the game its sentence belongs to. */
class CorrectionSaver(private val files: ProfileFiles, private val history: () -> HistoryStore) {
    /** On the history's thread. [name]: of [game], for its first profile. Doing it again changes nothing. */
    fun save(game: String, name: String, entry: HistoryEntry, text: String, terms: List<Pair<String, String?>>): Saved {
        val corrected = correctionOf(entry, text)
        return Saved(
            text = corrected.isEmpty() || done {
                files.change(game, name) { applyCorrection(it, entry, corrected) }
                history().edit(game, entry.source, corrected)
            },
            terms = terms.isEmpty() || done { files.addTerms(game, terms) },
        )
    }

    private fun done(work: () -> Unit): Boolean = try {
        work()
        true
    } catch (e: Exception) {  // not logged: a file name is a game
        false
    }
}

/**
 * The sentence of the edit page while its translation is typed. The page asks it with what the text box holds.
 * [given]: what the page last put in the box.
 */
class CorrectionDraft(entry: HistoryEntry, given: String = entry.translation) {
    var entry = entry
        private set
    var given = given
        private set

    /** Subtitles are drawn before any correction is looked up. */
    val readOnly: Boolean get() = entry.kind == "subtitle"

    /** The new translation in [box]; "" while there is none. */
    fun correction(box: String): String = correctionOf(entry, box)

    fun changed(box: String): Boolean = box != given

    /**
     * The history was read again: [now] is this sentence there. Returns what to put in the box, null: leave it alone, as
     * always when the user changed anything in it, or while an input method is [composing].
     */
    fun follow(now: HistoryEntry?, box: String, composing: Boolean): String? {
        if (now == null || composing) return null
        entry = now
        if (changed(box) || normalizeText(now.translation) == normalizeText(given)) return null
        given = now.translation
        return given
    }

    /** The user throws the changes away: what to put in the box. */
    fun startOver(): String {
        given = entry.translation
        return given
    }

    /** [text] was saved; [box] is what the box holds now. */
    fun saved(text: String, box: String) {
        entry = entry.copy(translation = text, edited = true)
        given = if (normalizeText(box) == text) box else text
    }
}
