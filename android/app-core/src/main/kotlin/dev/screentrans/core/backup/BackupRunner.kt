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
    /** The zip being restored is copied here: private text, so it is deleted whatever happens. */
    private val temp: File,
    /** The final message, once per operation; called in [scope]. */
    private val finished: (String) -> Unit = {},
) {
    /** [message]: what is going on, or how the last operation of this process ended. */
    data class State(val running: Boolean = false, val message: String? = null)

    private val _state = MutableStateFlow(State())
    val state: StateFlow<State> = _state
    private val tempInUse = Mutex()

    /** False when another operation still runs; then the new, empty [document] is deleted. */
    fun backup(document: BackupDocument): Boolean {
        if (!begin("Đang sao lưu…")) {
            scope.launch {
                discard(document, written = false)
                release(document)
            }
            return false
        }
        run(document) {
            var written = false
            try {
                withContext(history) { flushForBackup(store()) }
                written = true
                withContext(io) { document.write().use { backup.writeZip(it) } }
                "Đã sao lưu. Giữ file zip này để khôi phục khi cài lại app."
            } catch (e: Throwable) {
                val why = (e as? BackupError)?.message ?: "Chưa tạo bản sao lưu nào: không ghi được file."
                if (discard(document, written)) why else "$why File zip vừa tạo không dùng được, hãy xóa file đó."
            }
        }
        return true
    }

    /** False when another operation still runs. */
    fun restore(document: BackupDocument): Boolean {
        if (!begin("Đang khôi phục…")) {
            scope.launch { release(document) }
            return false
        }
        run(document) {
            try {
                tempInUse.withLock {
                    try {
                        // copied first: the history waits while its files are replaced, and the zip may come from the network
                        withContext(io) {
                            temp.delete()
                            temp.parentFile?.mkdirs()
                            document.read().use { from -> temp.outputStream().use { from.copyTo(it) } }
                        }
                        withContext(history) { temp.inputStream().buffered().use { restoreBackup(store(), backup, it) } }
                    } finally {
                        withContext(io) { temp.delete() }
                    }
                }
                "Đã khôi phục xong — hãy đóng và mở lại app (khóa LLM cần nhập lại)."
            } catch (e: Throwable) {
                (e as? BackupError)?.message ?: "Chưa khôi phục gì: không đọc được file zip."
            }
        }
        return true
    }

    /** Delete what a killed app left behind. */
    fun cleanUp() {
        scope.launch { tempInUse.withLock { withContext(io) { temp.delete() } } }
    }

    private fun begin(message: String): Boolean {
        val now = _state.value
        return !now.running && _state.compareAndSet(now, State(true, message))
    }

    private fun run(document: BackupDocument, work: suspend () -> String) {
        scope.launch {
            val message = work()
            release(document)
            _state.value = State(false, message)
            finished(message)
        }
    }

    /**
     * No unusable file may pass for a backup. The user may have picked an older one to replace: until something was
     * [written] to it, it is still good. False: an unusable file is left.
     */
    private suspend fun discard(document: BackupDocument, written: Boolean): Boolean = withContext(io) {
        try {
            !written && !document.isEmpty() || document.delete()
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
