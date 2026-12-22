package dev.screentrans

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.SystemClock
import android.provider.Settings
import androidx.core.content.FileProvider
import dev.screentrans.core.update.BuildInfo
import dev.screentrans.core.update.UpdateChecker
import dev.screentrans.core.update.UpdateFlow
import dev.screentrans.core.update.UpdateInfo
import dev.screentrans.core.update.cleanupDownloads
import dev.screentrans.core.update.parseBuildInfo
import dev.screentrans.core.update.shouldCheck
import dev.screentrans.ui.Prefs
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL

/**
 * Stable release checks run once per day on signed CI builds.
 * the APK is verified (sha256 + PK) before "Cập nhật" opens the system installer, which always asks the user.
 */
object UpdateCenter {
    val flow = UpdateFlow()
    private var apk: File? = null

    fun buildInfo(context: Context): BuildInfo = parseBuildInfo(
        runCatching { context.assets.open("build_info.json").use { it.readBytes().toString(Charsets.UTF_8) } }.getOrNull())

    /** Called when the app opens; silent on dev/unsigned builds, network errors and within 24h of the last check.
     * First drops whatever an earlier update downloaded (an installed or stale APK, a cut-off .part): an update
     * replaces the app, nothing old stays. */
    fun maybeCheck(context: Context, scope: CoroutineScope, onChanged: () -> Unit = {}) {
        val app = context.applicationContext
        if (flow.phase != "downloading") {
            val keep = apk
            scope.launch(Dispatchers.IO) { cleanupDownloads(File(app.filesDir, "update"), keep) }
        }
        val current = buildInfo(app)
        if (!current.signed || current.version == "dev") return
        val prefs = Prefs(app)
        val now = System.currentTimeMillis()
        if (!shouldCheck(now, prefs.lastReleaseCheck(current.version))) return
        prefs.recordReleaseCheck(current.version, now)
        scope.launch {
            val info = withContext(Dispatchers.IO) { UpdateChecker(::open).check(current) }
            if (info != null) {
                flow.onFound(info)
                onChanged()
            }
        }
    }

    /** Manual "Cập nhật" tap: check the latest stable release now (no throttle write), then hand the found update
     * to the UI through [onFound] — the caller opens the confirm dialog for it; [onUpToDate] runs when nothing
     * newer is found. Dev/unsigned builds never check. */
    fun checkNow(context: Context, scope: CoroutineScope, onUpToDate: () -> Unit = {}, onFound: (UpdateInfo) -> Unit) {
        val current = buildInfo(context)
        if (!current.signed || current.version == "dev") return
        scope.launch {
            val info = withContext(Dispatchers.IO) { UpdateChecker(::open).check(current) }
            if (info != null) {
                flow.onFound(info)
                onFound(info)
            } else {
                onUpToDate()
            }
        }
    }

    fun download(context: Context, scope: CoroutineScope, onChanged: () -> Unit) {
        val info = flow.info ?: return
        if (flow.phase != "available") return
        val app = context.applicationContext
        flow.onProgress(0, info.size)
        onChanged()
        scope.launch {
            var shownAt = 0L
            try {
                val result = withContext(Dispatchers.IO) {
                    runCatching {
                        val downloaded = UpdateChecker(::open).download(info, File(app.filesDir, "update")) { done, total ->
                            val now = SystemClock.uptimeMillis()
                            if (now - shownAt > 300 || done == total) {
                                shownAt = now
                                scope.launch {
                                    if (flow.phase == "downloading") {
                                        flow.onProgress(done, total)
                                        onChanged()
                                    }
                                }
                            }
                        }
                        validateApk(app, downloaded)
                        downloaded
                    }
                }
                result.fold(
                    onSuccess = { apk = it; flow.onDownloaded() },
                    onFailure = { flow.onError(it.message ?: "Không tải được bản cập nhật.") },
                )
                onChanged()
            } catch (cancelled: CancellationException) {
                flow.onError("Quá trình tải bị gián đoạn. Bấm tải lại để tiếp tục.")
                throw cancelled
            }
        }
    }

    @Suppress("DEPRECATION")
    private fun validateApk(context: Context, apk: File) {
        val manager = context.packageManager
        val current = manager.getPackageInfo(context.packageName, 0)
        val candidate = manager.getPackageArchiveInfo(apk.path, 0)
        if (candidate == null || current.packageName != candidate.packageName
            || candidate.longVersionCode <= current.longVersionCode
        ) {
            apk.delete()
            throw IOException("APK tải về không tương thích với bản ScreenTrans đã cài.")
        }
    }

    /** Needs the "install unknown apps" permission; the system installer still asks the user to confirm. */
    fun install(context: Context) {
        val file = apk ?: return
        if (!flow.canInstall) return
        if (!context.packageManager.canRequestPackageInstalls()) {
            context.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            return
        }
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
        try {
            context.startActivity(Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "application/vnd.android.package-archive")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
            })
        } catch (_: android.content.ActivityNotFoundException) {
            android.widget.Toast.makeText(context, "Không tìm thấy trình cài đặt APK.", android.widget.Toast.LENGTH_LONG).show()
        }
    }

    private fun open(url: String): InputStream {
        val c = URL(url).openConnection() as HttpURLConnection
        c.setRequestProperty("User-Agent", "ScreenTrans")
        c.connectTimeout = 10_000
        c.readTimeout = 30_000
        return c.inputStream
    }
}
