package dev.screentrans.core.backup

import dev.screentrans.core.history.HistoryStore
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.io.InputStream
import java.io.OutputStream

/** The zip the user picked. Its methods may block and throw. */
interface BackupDocument {
    /**
     * Opens it and drops what it held. When this throws, the app has written nothing; whether the provider had emptied the
     * document already is not known.
     */
    fun write(): OutputStream
    fun read(): InputStream
    /** It holds nothing yet: the picker just made it. */
    fun isEmpty(): Boolean
    /** True when it is gone. */
    fun delete(): Boolean
    /** Not needed any more, whatever happened. */
    fun release() {}
}

/**
 * Backup and restore, one at a time, in a [scope] that lives as long as the process: the screen that starts one may be
 * rotated or closed. The messages are fixed texts; an exception's own could hold a file name, which can be a game.
 */
class BackupRunner(
    private val scope: CoroutineScope,
    private val io: CoroutineDispatcher,
    /** The thread everything that changes the history runs on. */
    private val history: CoroutineDispatcher,
    private val store: () -> HistoryStore,
    private val backup: Backup,
    /** The zip being made or restored: private text, so it is deleted whatever happens. */
    private val temp: File,
    /** "Lưu lịch sử" as it is saved now. */
    private val saving: () -> Boolean,
    /** Is a key of an online translator saved on this phone? A backup has none. */
    private val hasKeys: () -> Boolean,
    /** The final message, once per operation, also of a restore the process before this one did not finish; called in [scope]. */
    private val finished: (String) -> Unit = {},
    /** True before a restore replaces the first file, false once it is over, however it ended; called in [scope]. */
    private val replacing: (Boolean) -> Unit = {},
) {
    /**
     * [message]: what is going on, or how the last operation of this process ended. [restoring]: what the user changes now
     * would be lost, or belong to nothing in the restored files.
     */
    data class State(val running: Boolean = false, val message: String? = null, val restoring: Boolean = false)

    private val _state = MutableStateFlow(State())
    val state: StateFlow<State> = _state
    private val tempInUse = Mutex()

    /** False when another operation still runs; then the new, empty [document] is deleted. */
    fun backup(document: BackupDocument): Boolean {
        if (!begin("Đang sao lưu…")) {
            scope.launch {
                discard(document)
                release(document)
            }
            return false
        }
        run(document) {
            var written = false
            try {
                withContext(history) { flushForBackup(store()) }
                withTemp {
                    withContext(io) {
                        temp.outputStream().use { backup.writeZip(it) }  // complete before the document is touched
                        temp.inputStream().use { from ->  // and open, too: opening the document empties it
                            document.write().use { to ->
                                written = true
                                from.copyTo(to)
                            }
                        }
                    }
                }
                "Đã sao lưu. Giữ file zip này để khôi phục khi cài lại app."
            } catch (e: Throwable) {
                val why = (e as? BackupError)?.message ?: "Chưa tạo bản sao lưu nào: không ghi được file."
                when {
                    written -> if (delete(document)) why else "$why File đã chọn không dùng được, hãy xóa file đó."
                    discard(document) -> why
                    else -> "$why App chưa ghi gì vào file đã chọn."
                }
            }
        }
        return true
    }

    /** False when another operation still runs. */
    fun restore(document: BackupDocument): Boolean {
        if (!begin("Đang khôi phục…", restoring = true)) {
            scope.launch { release(document) }
            return false
        }
        run(document) {
            try {
                withTemp {
                    // copied first: the history waits while its files are replaced, and the zip may come from the network
                    withContext(io) { document.read().use { from -> temp.outputStream().use { from.copyTo(it) } } }
                    replacing(true)
                    try {
                        withContext(history) { temp.inputStream().buffered().use { restoreBackup(store(), backup, it, saving) } }
                    } finally {
                        replacing(false)
                    }
                }
                "Đã khôi phục xong — hãy đóng và mở lại app." +
                    if (withContext(io) { hasKeys() }) "" else " Bản sao lưu không có khóa API: hãy nhập lại nếu bạn dịch trực tuyến."
            } catch (e: Throwable) {
                (e as? BackupError)?.message ?: "Chưa khôi phục gì: không đọc được file zip."
            }
        }
        return true
    }

    private suspend fun withTemp(work: suspend () -> Unit) = tempInUse.withLock {
        try {
            withContext(io) {
                temp.delete()
                temp.parentFile?.mkdirs()
            }
            work()
        } finally {
            withContext(io) { temp.delete() }
        }
    }

    /** Delete what a killed app left behind; a restore that was killed halfway is told first, once. */
    fun cleanUp() {
        scope.launch {
            tempInUse.withLock {
                if (withContext(io) { backup.interrupted() }) {
                    _state.compareAndSet(State(), State(message = Backup.PARTLY))  // the data page shows it, too
                    finished(Backup.PARTLY)
                }
                withContext(io) {
                    temp.delete()
                    backup.cleanUp()
                }
            }
        }
    }

    private fun begin(message: String, restoring: Boolean = false): Boolean {
        val now = _state.value
        return !now.running && _state.compareAndSet(now, State(true, message, restoring))
    }

    private fun run(document: BackupDocument, work: suspend () -> String) {
        scope.launch {
            val message = work()
            release(document)
            _state.value = State(false, message)
            finished(message)
        }
    }

    /** Nothing was written: remove the empty document of the picker, never an older backup chosen to be replaced. */
    private suspend fun discard(document: BackupDocument): Boolean = withContext(io) {
        try {
            document.isEmpty()
        } catch (e: Exception) {
            false
        }
    } && delete(document)

    private suspend fun delete(document: BackupDocument): Boolean = withContext(io) {
        try {
            document.delete()
        } catch (e: Exception) {  // not every provider can
            false
        }
    }

    private suspend fun release(document: BackupDocument) = withContext(io) {
        try {
            document.release()
        } catch (e: Exception) {
        }
    }
}
