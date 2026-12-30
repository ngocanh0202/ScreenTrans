package dev.screentrans.core.ui

/**
 * Where the user is in the app's own screen: a tab of the bottom bar and the child pages open on top of it. Only names:
 * MainActivity holds the views. Each child page is open at most once, so its name is enough to find its view.
 */
class PageStack {
    var tab = HOME
        private set

    /** The open child pages, the front one last. */
    var pages: List<String> = emptyList()
        private set

    /** The child page in front; null: the tab itself. */
    val page: String? get() = pages.lastOrNull()

    /** False: Back leaves the app. */
    val canGoBack: Boolean get() = page != null || tab != HOME

    /** Go to [tab] itself; its child pages, or those of the tab before, are closed. */
    fun select(tab: String) {
        this.tab = if (Tokens.NAV.any { it.first == tab }) tab else HOME
        pages = emptyList()
    }

    /** Open child page [id] on top. When it is open already, the pages above it are closed instead. */
    fun push(id: String) {
        pages = pages.takeWhile { it != id } + id
    }

    /** Close the front child page, else go to the home tab; false when there is nothing to go back to. */
    fun back(): Boolean {
        if (!canGoBack) return false
        if (page != null) pages = pages.dropLast(1) else tab = HOME
        return true
    }

    companion object {
        const val HOME = "home"
    }
}
