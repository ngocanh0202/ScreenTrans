package dev.screentrans

/**
 * Is MainActivity started? It may then cover the game, and whole-screen capture reads our own labels: no result counts
 * for the history or the home page's picture. Written on the main thread; any thread may read it.
 */
object OwnScreen {
    @Volatile
    private var count = 0  // not a flag: while the Activity is recreated two of them may overlap

    val open: Boolean get() = count > 0

    internal fun started() {
        count += 1
    }

    internal fun stopped() {
        count -= 1
    }
}
