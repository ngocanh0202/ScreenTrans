package dev.screentrans.core.backup

import dev.screentrans.core.history.HistoryStore
import java.io.IOException
import java.io.InputStream

/**
 * A failed backup or restore whose message may be shown: fixed text, no file name (it can name a game). Nothing about a
 * backup is ever logged, no other exception's message either.
 */
class BackupError(message: String) : IOException(message)

// The request to delete is only in memory: reopening the app alone would bring the sentences back.
private const val NOT_DELETED = "lịch sử bạn đã xóa vẫn chưa xóa xong trên máy."

/**
 * Before [Backup.writeZip]: the newest sentences are in the files. Waits for the disk: not on the UI thread.
 *
 * @throws BackupError a deletion has not reached the disk: the backup would hold what the user deleted
 */
fun flushForBackup(store: HistoryStore) {
    store.flush()
    if (store.clearPending()) {
        throw BackupError("Chưa tạo bản sao lưu nào: $NOT_DELETED Hãy thử lại; nếu đã đóng app thì mở lại và xóa lịch sử lần nữa.")
    }
}

/**
 * [Backup.restore] while [store] is in use: the files are replaced only inside [HistoryStore.reload].
 * [saving]: "Lưu lịch sử" as it is saved now; the store follows it afterwards, however this ends: also a restore that failed
 * may have changed it. Waits for the disk: not on the UI thread.
 *
 * @throws BackupError with a message for the user; every other error is turned into one, as its text can name a file
 */
fun restoreBackup(store: HistoryStore, backup: Backup, input: InputStream, saving: () -> Boolean) {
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
            if (started) "Chưa khôi phục gì: không đọc được file zip."
            else "Chưa khôi phục gì: $NOT_DELETED Hãy xóa lịch sử của mọi game, hoặc đóng và mở lại app, rồi khôi phục lại. " +
                "Sau khi mở lại app, câu chưa xóa được có thể hiện lại."
        )
    } finally {
        store.setEnabled(saving())
    }
}
