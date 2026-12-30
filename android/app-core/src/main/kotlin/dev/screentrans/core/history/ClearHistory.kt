package dev.screentrans.core.history

/**
 * Delete the sentences of [game] (null: of every game). They are gone from the app at once; false when their old
 * file is still on the disk, which the user must be told. Waits for the disk: not on the UI thread.
 */
fun clearHistory(store: HistoryStore, game: String?): Boolean {
    store.clear(game)
    store.flush()
    return !store.clearPending(game)
}
