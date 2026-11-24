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
import dev.screentrans.core.update.parseBuildInfo
import dev.screentrans.core.update.shouldCheck
import dev.screentrans.ui.Prefs
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL

/**
 * One-tap nightly update (spec §5–§6): the check is throttled to once/24h and only runs for signed CI builds;
 * the APK is verified (sha256 + PK) before "Cập nhật" opens the system installer, which always asks the user.
 */
object UpdateCenter {
    val flow = UpdateFlow()
    private var apk: File? = null

    fun buildInfo(context: Context): BuildInfo = parseBuildInfo(
        runCatching { context.assets.open("build_info.json").use { it.readBytes().toString(Charsets.UTF_8) } }.getOrNull())

    /** Called when the app opens; silent on dev/unsigned builds, network errors and within 24h of the last check. */
    fun maybeCheck(context: Context, scope: CoroutineScope, onChanged: () -> Unit = {}) {
        val app = context.applicationContext
        val current = buildInfo(app)
        if (!current.signed || current.sha == "dev") return
        val prefs = Prefs(app)
        val now = System.currentTimeMillis()
        if (!shouldCheck(now, prefs.lastUpdateCheck)) return
        prefs.lastUpdateCheck = now
        scope.launch {
            val info = withContext(Dispatchers.IO) { UpdateChecker(::open).check(current) }
            if (info != null) {
                flow.onFound(info)
                onChanged()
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
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    UpdateChecker(::open).download(info, File(app.filesDir, "update")) { done, total ->
                        val now = SystemClock.uptimeMillis()
                        if (now - shownAt > 300 || done == total) {
                            shownAt = now
                            scope.launch { flow.onProgress(done, total); onChanged() }
                        }
                    }
                }
            }
            result.fold(
                onSuccess = { apk = it; flow.onDownloaded() },
                onFailure = { flow.onError(it.message ?: "lỗi tải") },
            )
            onChanged()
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
        context.startActivity(Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        })
    }

    private fun open(url: String): InputStream {
        val c = URL(url).openConnection() as HttpURLConnection
        c.setRequestProperty("User-Agent", "ScreenTrans")
        c.connectTimeout = 10_000
        c.readTimeout = 30_000
        return c.inputStream
    }
}
