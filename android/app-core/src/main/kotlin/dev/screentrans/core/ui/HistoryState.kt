package dev.screentrans.core.ui

import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.profile.Profile
import screentrans.text.normalizeText

/** What the history page shows; the view only draws it. Same words as windows/app/gui/history_page.py. */
data class HistoryState(
    /** "": not read yet. */
    val game: String = "",
    /** (id, name) of every game with sentences, and of [game]; the one with the newest sentence first. */
    val games: List<Pair<String, String>> = emptyList(),
    /** The sentences of [game]; null: not read yet. */
    val total: Int? = null,
    /** Those with the searched text, newest first. */
    val found: List<HistoryEntry> = emptyList(),
) {
    enum class Shows { READING, NO_SENTENCES, NOTHING_FOUND, SENTENCES }

    val name: String get() = games.firstOrNull { it.first == game }?.second.orEmpty()

    val shows: Shows
        get() = when {
            total == null -> Shows.READING
            total == 0 -> Shows.NO_SENTENCES
            found.isEmpty() -> Shows.NOTHING_FOUND
            else -> Shows.SENTENCES
        }

    val canSearch: Boolean get() = (total ?: 0) > 0
}

/** The game the page starts with: the one of the home page, but while none is known the one played last. */
fun historyGame(home: String, games: List<String>): String =
    if (home != Profile.DEFAULT_ID || home in games) home else games.firstOrNull() ?: home

fun sameSentence(a: HistoryEntry, b: HistoryEntry): Boolean =
    a.game == b.game && a.kind == b.kind && normalizeText(a.source) == normalizeText(b.source)

/** Where the sentence at the top of the list, [first] of [before], is in [now]; a list at its top stays there. */
fun keepPlace(before: List<HistoryEntry>, first: Int, now: List<HistoryEntry>): Int {
    if (first == 0) return 0
    val top = before.getOrNull(first) ?: return 0
    return now.indexOfFirst { sameSentence(it, top) }.coerceAtLeast(0)
}
