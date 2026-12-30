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
import android.widget.Toast
import dev.screentrans.core.EngineState
import dev.screentrans.core.model.TranslatorFailure
import dev.screentrans.core.model.WRONG_KEY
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
    @Volatile private var controller: Controller? = null  // the home page asks for the game on another thread

    private var projectionCallback: MediaProjection.Callback? = null

    /** One for each [source]: the end of one that was replaced says nothing about the next. */
    private fun endWith(source: MediaProjection) = object : MediaProjection.Callback() {
        override fun onStop() {  // user revoked capture (status bar chip / Android 14+), or another app took it
            main.post { if (projection === source) stopSelf() }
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
        if (data != null) {
            val wasLive = _liveRunning.value
            endSession()  // another source was chosen while one is captured
            if (wasLive) Toast.makeText(this, "Live đã dừng vì đổi nguồn.", Toast.LENGTH_SHORT).show()
            val mpm = getSystemService(MediaProjectionManager::class.java)
            val p = mpm.getMediaProjection(resultCode, data)
            if (p == null) {
                stopSelf()
                return START_NOT_STICKY
            }
            val callback = endWith(p).also { projectionCallback = it }
            p.registerCallback(callback, main)  // must precede createVirtualDisplay on Android 14+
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

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        // TRIM_MEMORY_UI_HIDDEN only says that the app's own screen closed
        @Suppress("DEPRECATION")  // Android 14 and newer send only BACKGROUND of these
        if (level == TRIM_MEMORY_RUNNING_CRITICAL || level >= TRIM_MEMORY_BACKGROUND) controller?.freeMemory()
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
        endSession()
        AppHistory.flushSoon()
        _running.value = false
        super.onDestroy()
    }

    /** One captured source, its bubble and its engine; the callback goes first, or stopping would end the service. */
    private fun endSession() {
        if (current === this) current = null
        controller?.stop()
        controller = null
        _lastCapture.value = null  // after the controller: nothing can set it again
        projectionCallback?.let { projection?.unregisterCallback(it) }
        projectionCallback = null
        projection?.stop()
        projection = null
        _liveRunning.value = false
        _inUse.value = InUseState()  // the engine is gone: nothing is in use
        _engineState.value = null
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
        /** What the OCR of each mode's last run really was, and how the game's translator does. */
        val inUse: StateFlow<InUseState> = _inUse

        private val _engineState = MutableStateFlow<EngineState?>(null)
        /** Loading, ready or failed; null while nothing is captured. */
        val engineState: StateFlow<EngineState?> = _engineState

        internal fun reportEngine(state: EngineState) {
            _engineState.value = state
        }

        /** Load the OCR and the model again after they failed. */
        fun retryEngine() = settingsChanged(SettingsChange.OCR)

        private val _lastCapture = MutableStateFlow<LastCapture?>(null)
        /** The frame translated last in this capture session, with its translations; null when capture is off. */
        val lastCapture: StateFlow<LastCapture?> = _lastCapture

        internal fun keepCapture(capture: LastCapture) {
            _lastCapture.value = capture
        }

        internal fun reportUsed(mode: String, ocr: String) = _inUse.update { s -> s.copy(ocr = s.ocr + (mode to ocr)) }

        internal fun reportFallback(mode: String, wanted: String, used: String, reason: String) =
            _inUse.update { s -> s.copy(fellBack = s.fellBack + ((mode to wanted) to (used to reason))) }

        /** The game's translator cannot be used right now (null: it really answered). */
        internal fun reportTranslator(failure: TranslatorFailure?) = _inUse.update { s -> s.copy(translator = failure) }

        /** The engine gets the same translator again: a key the server refused is tried again, so "not sent" is over. */
        internal fun translatorSetAgain() =
            _inUse.update { s -> s.copy(translator = s.translator?.takeIf { it.reason != WRONG_KEY }) }

        /** The OCR choice of [mode] changed: show the new choice until it runs. */
        fun forgetUsed(mode: String) = _inUse.update { s -> s.copy(ocr = s.ocr - mode) }

        /** Another game: its own choices until they run. Fallback reasons stay (the engine reports each once). */
        internal fun forgetAllUsed() = _inUse.update { s -> s.copy(ocr = emptyMap(), translator = null) }

        /** A translator, its key or its settings changed: what is known about the old one goes, every screen draws again. */
        fun translatorChanged() = _inUse.update { s -> s.copy(translator = null, choices = s.choices + 1) }

        /**
         * At once, on this thread: no further request with text of [game] (null: of any game) goes online until the running
         * session gets its settings again. Call it before anything that may fail or wait.
         */
        fun stopSending(game: String?) {
            current?.controller?.stopSending(game)
        }

        /** While true no session sends anything, also one that starts meanwhile, whatever its game says. */
        @Volatile
        internal var sendingHeld = false
            private set

        /** The settings are being replaced (a backup is restored); [on] false: they are complete, the session takes them over. */
        internal fun holdSending(on: Boolean) {
            if (on) sendingHeld = true
            stopSending(null)  // at the end too: a game set meanwhile may come from files of both sides
            if (on) return
            sendingHeld = false
            translatorChanged()
            settingsChanged(SettingsChange.GAME)
        }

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

        /** The game Live runs for, whatever it is; null while it does not run. */
        internal fun liveGameId(): String? = current?.controller?.liveGameId()

        /**
         * A translation of [game] was corrected to [text] ("": not) and [terms] were added to its glossary, all saved
         * already: the running session goes on with them (main thread).
         */
        internal fun corrected(game: String, source: String, text: String, terms: List<Pair<String, String?>>) {
            current?.controller?.corrected(game, source, text, terms)
        }

        /** [game]: the one the home page shows; the action is for that one. */
        internal fun runDashboard(action: DashboardAction, game: String) {
            val service = current ?: return
            service.main.post { service.controller?.runDashboard(action, game) }
        }

        fun stop(context: Context) {
            context.startService(Intent(context, CaptureService::class.java).setAction(ACTION_STOP))
        }
    }
}

/**
 * As the engine reported them: [ocr]: mode → what read last (EngineEvent.Used); [fellBack]: (mode, wanted OCR) → (used,
 * reason) (EngineEvent.Fallback); [translator]: why the game's translator is replaced now, null while it works;
 * [choices]: grows with every change of a translator, so that each screen shows it.
 */
data class InUseState(
    val ocr: Map<String, String> = emptyMap(),
    val fellBack: Map<Pair<String, String>, Pair<String, String>> = emptyMap(),
    val translator: TranslatorFailure? = null,
    val choices: Int = 0,
)
