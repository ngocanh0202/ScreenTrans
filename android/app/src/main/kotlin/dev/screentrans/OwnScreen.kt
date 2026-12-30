package dev.screentrans

import dev.screentrans.core.OwnScreens

/**
 * MainActivity, from its start to its stop: no result read meanwhile counts for the history or the home page's picture.
 * Written on the main thread; any thread may read it.
 */
val OwnScreen = OwnScreens()
