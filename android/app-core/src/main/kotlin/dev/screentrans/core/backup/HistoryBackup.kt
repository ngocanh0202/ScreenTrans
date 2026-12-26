package dev.screentrans.core.backup

import dev.screentrans.core.history.HistoryStore
import java.io.IOException
import java.io.InputStream

/** A failed backup or restore whose message may be shown: fixed text, no file name (it can name a game). */
class BackupError(message: String) : IOException(message)

/**
 * Before [Backup.writeZip]: the newest sentences are in the files. Waits for the disk: not on the UI thread.
 *
 * @throws BackupError a deletion has not reached the disk: the backup would hold what the user deleted
 */
fun flushForBackup(store: HistoryStore) {
    store.flush()
    if (store.clearPending()) {
        throw BackupError("Chưa sao lưu: lịch sử bạn đã xóa vẫn chưa xóa xong trên máy. Hãy thử lại, hoặc đóng hẳn rồi mở lại app.")
    }
}

/**
 * [Backup.restore] while [store] is in use: the files are replaced only inside [HistoryStore.reload]. Waits for the
 * disk: not on the UI thread.
 *
 * @throws BackupError with a message for the user; every other error is turned into one, as its text can name a file
 */
fun restoreBackup(store: HistoryStore, backup: Backup, input: InputStream) {
    var started = false
    try {
        store.reload {
            started = true
            backup.restore(input)
        }
    } catch (e: BackupError) {
        throw e
    } catch (e: Exception) {
        throw BackupError(
            if (started) "Không khôi phục được: file zip hỏng hoặc bộ nhớ máy không ghi được."
            else "Chưa khôi phục gì: lịch sử bạn đã xóa vẫn chưa xóa xong trên máy. Hãy thử lại, hoặc đóng hẳn rồi mở lại app."
        )
    }
}
