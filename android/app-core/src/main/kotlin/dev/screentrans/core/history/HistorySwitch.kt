package dev.screentrans.core.history

/**
 * "Lưu lịch sử". The saved choice is the only truth: the store takes it over when its turn on the history's thread comes,
 * since a restore may have replaced it after the tap.
 */
class HistorySwitch(
    private val saved: () -> Boolean,
    private val save: (Boolean) -> Unit,
    /** Runs it on the history's thread, after what was posted before. */
    private val post: (() -> Unit) -> Unit,
    private val store: () -> HistoryStore,
) {
    fun set(on: Boolean) {
        save(on)
        post { store().setEnabled(saved()) }
    }
}
