package dev.screentrans

import android.content.Context
import dev.screentrans.core.history.HistoryStore
import dev.screentrans.core.history.HistorySwitch
import dev.screentrans.ui.Prefs
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.asCoroutineDispatcher
import java.io.File
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * The translation history: one per process, never closed (its writer thread writes each row at once). Everything that
 * changes it runs on [dispatcher], one thread, so additions and corrections keep their order and no file is read on the
 * UI thread.
 */
object AppHistory {
    private val thread: ExecutorService = Executors.newSingleThreadExecutor { r -> Thread(r, "screentrans-history") }
    val dispatcher: CoroutineDispatcher = thread.asCoroutineDispatcher()
    private var opened: HistoryStore? = null

    /** In filesDir/history, which Android's automatic backup leaves out (res/xml/backup_rules.xml). */
    @Synchronized
    fun store(context: Context): HistoryStore =
        opened ?: HistoryStore(File(context.filesDir, "history"), Prefs(context).saveHistory).also { opened = it }

    /** Run [work] on the history's thread, after what was posted before. It must not throw. */
    fun post(work: () -> Unit) = thread.execute { work() }

    /** "Lưu lịch sử": saves the choice and applies it to the open store. Off: new sentences stay in memory. */
    fun setSaving(context: Context, on: Boolean) {
        val app = context.applicationContext
        val prefs = Prefs(app)
        HistorySwitch({ prefs.saveHistory }, { prefs.saveHistory = it }, ::post, { store(app) }).set(on)
    }

    /** The app may be killed soon: try once more to write what failed. Does not wait and opens nothing. */
    fun flushSoon() = post { synchronized(this) { opened }?.flush() }
}
