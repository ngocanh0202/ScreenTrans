package dev.screentrans.core.history

import dev.screentrans.core.profile.Profile
import dev.screentrans.core.profile.ProfileFiles
import screentrans.text.Segment
import screentrans.text.normalizeText
import screentrans.text.sentenceSegments

// Correcting a translation, on the history page and over the game. Same rules as windows/app/gui/history_page.py.

/** What the user made of the translation of [entry]; "" while [text] is no correction of it. */
private fun correctionOf(entry: HistoryEntry, text: String): String = normalizeText(text)
    .takeIf { entry.kind != "subtitle" && it != "…" && it != normalizeText(entry.translation) }.orEmpty()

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

/** Which part was saved; what was not asked for counts as saved. */
data class Saved(val text: Boolean, val terms: Boolean) {
    val all: Boolean get() = text && terms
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
