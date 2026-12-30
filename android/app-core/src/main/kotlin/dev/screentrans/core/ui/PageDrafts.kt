package dev.screentrans.core.ui

/**
 * What is typed and not saved on the pages over the game, where one page closes when another one opens. In memory only: it
 * can be a key. What is about a game belongs to that game; the other pages have game "".
 */
class PageDrafts {
    private val kept = HashMap<Pair<String, String>, Any>()

    /** [page] closes with [typed] for [game] on it; null: nothing that is not saved, and what still waits goes on waiting. */
    fun leave(page: String, game: String, typed: Any?) {
        if (typed != null) kept[page to game] = typed
    }

    /** [page] is open for [game]: [take] gets what was typed there. False: it cannot now, so it waits for the next time. */
    fun back(page: String, game: String, take: (Any) -> Boolean) {
        val typed = kept[page to game] ?: return
        if (take(typed)) kept.remove(page to game)
    }
}
