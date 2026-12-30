package dev.screentrans.core.ui

/**
 * What is typed and not saved on the pages over the game, where one page closes when another one opens. In memory only: it
 * can be a key.
 */
class PageDrafts {
    private val kept = HashMap<String, Any>()

    /** [page] closes with [typed] on it; null: nothing that is not saved. */
    fun leave(page: String, typed: Any?) {
        if (typed == null) kept.remove(page) else kept[page] = typed
    }

    /** [page] opens again: what was typed there, given back once. */
    fun back(page: String): Any? = kept.remove(page)
}
