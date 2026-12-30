package dev.screentrans.core.profile

import screentrans.text.TermEdit

/**
 * The user's own changes in [typed] (rows added, changed and deleted since the page read [before]) on top of what the file
 * holds [now]: everything else that was changed elsewhere stays. Rows of the user are as typed, unfinished ones too.
 */
fun mergeTerms(before: List<TermEdit.Row>, typed: List<TermEdit.Row>, now: List<TermEdit.Row>): List<TermEdit.Row> {
    val old = byTerm(before)
    val held = byTerm(now)
    val mine = typed.map { it to TermEdit.clean(listOf(it)).firstOrNull() }  // null: no source yet
    val shown = mine.mapNotNull { (row, term) ->
        if (term != null && old[term.key()] == term) held[term.key()] else row
    }
    val known = old.keys + mine.mapNotNull { it.second?.key() }
    return shown + held.filterKeys { it !in known }.values
}

/** The same term in any case is one term, as TermEdit.clean has it. */
private fun TermEdit.Row.key() = source.lowercase()

private fun byTerm(rows: List<TermEdit.Row>): Map<String, TermEdit.Row> = TermEdit.clean(rows).associateBy { it.key() }

/** Would saving [typed] replace notes that were changed elsewhere since the page read [before]? */
fun notesChanged(before: String, typed: String, now: String): Boolean =
    now.trim() != before.trim() && now.trim() != typed.trim()
