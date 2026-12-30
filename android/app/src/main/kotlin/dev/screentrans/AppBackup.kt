package dev.screentrans

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.widget.Toast
import dev.screentrans.core.backup.Backup
import dev.screentrans.core.backup.BackupDocument
import dev.screentrans.core.backup.BackupRunner
import dev.screentrans.core.llm.NAMES
import dev.screentrans.engine.KeyVault
import dev.screentrans.ui.Prefs
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream

/** The one backup / restore of the process; it holds only the application context. */
object AppBackup {
    private var made: BackupRunner? = null

    @Synchronized
    fun runner(context: Context): BackupRunner = made ?: create(context.applicationContext).also { made = it }

    private fun create(app: Context) = BackupRunner(
        CoroutineScope(SupervisorJob() + Dispatchers.Main), Dispatchers.IO, AppHistory.dispatcher,
        store = { AppHistory.store(app) },
        backup = Backup(app.filesDir, File(app.filesDir.parentFile, "shared_prefs/screentrans.xml")) { settings ->
            if (!Prefs(app).replaceAll(settings)) throw IOException("settings not saved")
        },
        temp = File(app.cacheDir, "backup.zip"),
        saving = { Prefs(app).saveHistory },
        hasKeys = { KeyVault(app).let { vault -> NAMES.keys.any(vault::has) } },
        // the screen that started it may be gone; the data screen shows the same message when it is opened again
        finished = { message -> Toast.makeText(app, message, Toast.LENGTH_LONG).show() },
        // its files say where the game's text goes: none goes online while they are replaced
        replacing = { on -> CaptureService.holdSending(on) },
    )
}

/**
 * The document the system's file picker returned; [access]: Intent.FLAG_GRANT_READ_ and / or WRITE_URI_PERMISSION. Create it
 * while the Activity that got the result lives: the permission is kept from then on until [release].
 */
class PickedZip(context: Context, private val uri: Uri, private val access: Int) : BackupDocument {
    private val resolver = context.applicationContext.contentResolver
    private val kept = try {
        resolver.takePersistableUriPermission(uri, access)
        true
    } catch (e: SecurityException) {  // not offered: it lasts as long as the Activity
        false
    }

    /** "t": an older, longer backup leaves nothing behind the new one. */
    override fun write(): OutputStream = resolver.openOutputStream(uri, "wt") ?: throw IOException("no output")

    override fun read(): InputStream = resolver.openInputStream(uri) ?: throw IOException("no input")

    override fun isEmpty(): Boolean =
        resolver.query(uri, arrayOf(DocumentsContract.Document.COLUMN_SIZE), null, null, null)?.use {
            it.moveToFirst() && !it.isNull(0) && it.getLong(0) == 0L
        } ?: false

    override fun delete(): Boolean = DocumentsContract.deleteDocument(resolver, uri)

    override fun release() {
        if (kept) resolver.releasePersistableUriPermission(uri, access)
    }
}
