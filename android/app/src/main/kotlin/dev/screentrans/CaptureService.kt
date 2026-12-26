package dev.screentrans

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update

internal enum class DashboardAction { REGION, ONCE, START_LIVE, STOP_LIVE }

/**
 * Foreground service that owns the MediaProjection for the whole session and the Controller
 * (bubble, capture, translation engine, result overlays).
 */
class CaptureService : Service() {
    private var projection: MediaProjection? = null
    private val main = Handler(Looper.getMainLooper())
    private var controller: Controller? = null

    private val projectionCallback = object : MediaProjection.Callback() {
        override fun onStop() {  // user revoked capture (status bar chip / Android 14+), or another app took it
            main.post { stopSelf() }
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        startInForeground()
        val resultCode = intent?.getIntExtra(EXTRA_CODE, 0) ?: 0
        @Suppress("DEPRECATION")
        val data: Intent? = intent?.getParcelableExtra(EXTRA_DATA)
        if (projection == null && data != null) {
            val mpm = getSystemService(MediaProjectionManager::class.java)
            val p = mpm.getMediaProjection(resultCode, data)
            if (p == null) {
                stopSelf()
                return START_NOT_STICKY
            }
            p.registerCallback(projectionCallback, main)  // must precede createVirtualDisplay on Android 14+
            projection = p
            onProjectionReady(p)
            _running.value = true
        }
        return START_NOT_STICKY
    }

    private fun onProjectionReady(projection: MediaProjection) {
        controller = Controller(this, projection) { _liveRunning.value = it }.also { it.start() }
        current = this
    }

    override fun onConfigurationChanged(newConfig: android.content.res.Configuration) {
        super.onConfigurationChanged(newConfig)
        controller?.onRotated()  // rotation / resolution change: resize the capture surface
    }

    private fun startInForeground() {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "ScreenTrans", NotificationManager.IMPORTANCE_LOW))
        val stopIntent = PendingIntent.getService(
            this, 0, Intent(this, CaptureService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val openIntent = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = Notification.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_menu_search)
            .setContentTitle("ScreenTrans đang chạy")
            .setContentText("Chạm nút nổi trong game để dịch.")
            .setContentIntent(openIntent)
            .addAction(Notification.Action.Builder(null, "Dừng", stopIntent).build())
            .setOngoing(true)
            .build()
        startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
    }

    override fun onDestroy() {
        if (current === this) current = null
        controller?.stop()
        controller = null
        _lastCapture.value = null  // after the controller: nothing can set it again
        AppHistory.flushSoon()
        projection?.unregisterCallback(projectionCallback)
        projection?.stop()
        projection = null
        _running.value = false
        _liveRunning.value = false
        _inUse.value = InUseState()  // the engine is gone: nothing is in use
        super.onDestroy()
    }

    companion object {
        private const val CHANNEL = "screentrans"
        private const val NOTIFICATION_ID = 1
        private const val ACTION_STOP = "dev.screentrans.STOP"
        private const val EXTRA_CODE = "code"
        private const val EXTRA_DATA = "data"

        private val _running = MutableStateFlow(false)
        val running: StateFlow<Boolean> = _running
        private val _liveRunning = MutableStateFlow(false)
        val liveRunning: StateFlow<Boolean> = _liveRunning
        private val _inUse = MutableStateFlow(InUseState())
        /** What each mode's last run really used, and why it fell back (the home page's "Đang dùng" lines). */
        val inUse: StateFlow<InUseState> = _inUse

        private val _lastCapture = MutableStateFlow<LastCapture?>(null)
        /** The frame translated last in this capture session, with its translations; null when capture is off. */
        val lastCapture: StateFlow<LastCapture?> = _lastCapture

        internal fun keepCapture(capture: LastCapture) {
            _lastCapture.value = capture
        }

        internal fun reportUsed(mode: String, ocr: String, translator: String) = _inUse.update { s ->
            s.copy(used = s.used + listOfNotNull(
                (mode to "translator") to translator,
                ocr.takeIf { it.isNotEmpty() }?.let { (mode to "ocr") to it },  // a Live translation reads nothing
            ))
        }

        internal fun reportFallback(mode: String, wanted: String, used: String, reason: String) =
            _inUse.update { s -> s.copy(fellBack = s.fellBack + ((mode to wanted) to (used to reason))) }

        /** [mode]'s choice of [kind] ("ocr" | "translator") changed: show the new choice until it runs. */
        fun forgetUsed(mode: String, kind: String) = _inUse.update { s -> s.copy(used = s.used - (mode to kind)) }

        /** Another game: its own choices until they run. Fallback reasons stay (the engine reports each once). */
        internal fun forgetAllUsed() = _inUse.update { s -> s.copy(used = emptyMap()) }

        fun start(context: Context, resultCode: Int, data: Intent) {
            val i = Intent(context, CaptureService::class.java).putExtra(EXTRA_CODE, resultCode).putExtra(EXTRA_DATA, data)
            context.startForegroundService(i)
        }

        @Volatile
        private var current: CaptureService? = null

        /** A setting changed on the app's start screen: the running session applies it (main thread). */
        fun settingsChanged(change: SettingsChange) {
            val s = current ?: return
            s.main.post { s.controller?.onSettingsChanged(change) }
        }

        internal fun dashboardGameId(): String? = current?.controller?.settingsGameId()

        internal fun runDashboard(action: DashboardAction) {
            val service = current ?: return
            service.main.post { service.controller?.runDashboard(action) }
        }

        fun stop(context: Context) {
            context.startService(Intent(context, CaptureService::class.java).setAction(ACTION_STOP))
        }
    }
}

/**
 * [used]: (mode, "ocr" | "translator") → the engine's label of what ran; [fellBack]: (mode, wanted) → (used, reason),
 * as the engine reported them (EngineEvent.Used / Fallback).
 */
data class InUseState(
    val used: Map<Pair<String, String>, String> = emptyMap(),
    val fellBack: Map<Pair<String, String>, Pair<String, String>> = emptyMap(),
)
