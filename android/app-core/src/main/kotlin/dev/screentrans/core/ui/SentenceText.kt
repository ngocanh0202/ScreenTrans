package dev.screentrans.core.ui

import dev.screentrans.core.history.HistoryEntry
import screentrans.text.normalizeText

/** What a row of a list of translated sentences shows, in the words of SentenceList of the Windows app. */
data class SentenceText(val source: String, val translation: String, val tag: String) {
    /** The whole row for a screen reader. */
    val spoken: String get() = listOf(translation, source, tag).filter { it.isNotEmpty() }.joinToString(" ")

    companion object {
        fun of(entry: HistoryEntry) = SentenceText(
            normalizeText(entry.source), normalizeText(entry.translation),  // line breaks become spaces
            tag = if (entry.kind == "subtitle") "Phụ đề" else if (entry.edited) "Đã sửa" else "",
        )
    }
}
