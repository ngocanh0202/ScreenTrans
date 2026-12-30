package dev.screentrans.core

/**
 * ScreenTrans' own screen, which may cover the game: whole-screen capture then reads our own labels. A number for each
 * opening, so one that came and went between two looks is noticed, too. Written on one thread; any may read it.
 */
class OwnScreens {
    @Volatile
    private var count = 0  // not a flag: while the Activity is recreated two of them may overlap

    /** How often it was opened. */
    @Volatile
    var times = 0
        private set

    val open: Boolean get() = count > 0

    fun started() {
        times += 1  // first: whoever sees it closed again sees the new number
        count += 1
    }

    fun stopped() {
        count -= 1
    }

    /** Taken when something that looks at the game begins, for [closedSince]. */
    fun mark(): Int = if (open) -1 else times

    /** It was closed at [mark] and has not been opened since. */
    fun closedSince(mark: Int): Boolean = mark == times && !open
}
