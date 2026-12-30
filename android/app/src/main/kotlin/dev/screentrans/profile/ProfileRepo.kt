package dev.screentrans.profile

import android.app.Activity
import android.app.AppOpsManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.os.Process
import android.provider.Settings
import android.widget.Toast
import dev.screentrans.CaptureService
import dev.screentrans.core.profile.AppKind
import dev.screentrans.core.profile.Front
import dev.screentrans.core.profile.FrontEvent
import dev.screentrans.core.profile.FrontMove
import dev.screentrans.core.profile.Profile
import dev.screentrans.core.profile.ProfileFiles
import dev.screentrans.core.profile.ProfileLogic
import dev.screentrans.ui.Prefs
import java.io.File
import java.io.IOException
import java.util.concurrent.ConcurrentHashMap

/** The files of the games ([ProfileFiles], the same format as Windows) with what the phone knows about them. */
class ProfileRepo(private val context: Context) {
    val files = ProfileFiles(context.filesDir, { CaptureService.sendingHeld }, ::tellSetAside)

    /** Null also when it cannot be read right now: the defaults then, which translate on the phone (the file stays). */
    fun get(id: String): Profile? = try { files.read(id) } catch (e: IOException) { null }

    fun getOrDefault(id: String, name: String = ""): Profile = get(id) ?: Profile(id, name)

    /** Change the saved profile of [id]; false: it could not be done, nothing changed and the user was told. */
    fun change(id: String, how: (Profile) -> Profile): Boolean = try {
        files.change(id, label(id), how)
        true
    } catch (e: IOException) {
        tell("Không lưu được thiết lập của game này. Hãy thử lại.")
        false
    }

    private fun tellSetAside(kept: File) =
        tell("File ${if (kept.parentFile?.name == "glossary") "thuật ngữ" else "thiết lập"} hỏng, đã đổi tên thành ${kept.name}.")

    /** From any thread. */
    private fun tell(text: String) = context.mainExecutor.execute { Toast.makeText(context, text, Toast.LENGTH_LONG).show() }

    fun all(): List<Profile> = File(context.filesDir, "profiles").listFiles { f -> f.extension == "json" }.orEmpty()
        .mapNotNull { f -> runCatching { Profile.parse(f.readText()) }.getOrNull() }.sortedBy { it.name.ifEmpty { it.id } }

    /** Phase 3-4a regions / Live mode from SharedPreferences become the default profile, once. */
    fun migrateOnce(prefs: Prefs) {
        if (prefs.profilesMigrated) return
        if (get(Profile.DEFAULT_ID) != null || files.hasProfile(Profile.DEFAULT_ID) ||
            change(Profile.DEFAULT_ID) { ProfileLogic.migratePrefs(prefs.regions, prefs.liveScope) }) prefs.profilesMigrated = true
    }

    /** corrections.jsonl (training data for Phase 6), same fields as Windows; only while "Ghi dữ liệu dịch" is on. */
    private val dataLogger = dev.screentrans.core.DataLogger(context.filesDir) { Prefs(context).savePairs }

    fun logCorrection(game: String, model: String, source: String, machine: String, corrected: String) =
        dataLogger.logCorrection(game, model, source, machine, corrected)

    /** The game's name; one saved while the phone did not tell it is only the id. */
    fun nameOf(p: Profile): String = if (p.id == Profile.DEFAULT_ID || p.name.isEmpty() || p.name == p.id) label(p.id) else p.name

    fun label(id: String): String = if (id == Profile.DEFAULT_ID) "Mặc định" else runCatching {
        val pm = context.packageManager
        @Suppress("DEPRECATION")  // the flags overload needs API 33; minSdk is 29
        val info = pm.getApplicationInfo(id, 0)
        pm.getApplicationLabel(info).toString()
    }.getOrDefault(id)
}

/** Android's list of apps with Usage Access; some devices have none. */
internal fun askForUsageAccess(context: Context) {
    val page = Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS)
    if (context !is Activity) page.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    try {
        context.startActivity(page)
    } catch (e: ActivityNotFoundException) {
        Toast.makeText(context, "Máy này không có trang cấp quyền. Hãy chọn game bằng tay.", Toast.LENGTH_LONG).show()
    }
}

/** The game in front, from UsageStatsManager (needs Usage Access; without it: null, the user picks by hand). */
class GameDetector(private val context: Context) {
    fun hasAccess(): Boolean {
        val ops = context.getSystemService(AppOpsManager::class.java)
        return ops.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), context.packageName) ==
            AppOpsManager.MODE_ALLOWED
    }

    /** Is [id] the home screen or Android's settings? They are never a game, also where an old history or profile names them. */
    fun neverGame(id: String): Boolean = kind(id) == AppKind.NO_GAME

    /**
     * Asked of the system once for each app (the manifest's <queries> lets Android 11+ answer), but again for one without
     * an entry in the app list: it may only not be installed yet.
     */
    private fun kind(id: String): AppKind = kinds[id] ?: ask(id).also { if (it != AppKind.HELPER) kinds[id] = it }

    private fun ask(id: String): AppKind {
        val pm = context.packageManager
        return when {
            id == context.packageName -> AppKind.OWN
            id == SETTINGS || id == Intent(Settings.ACTION_SETTINGS).resolveActivity(pm)?.packageName ||
                hasActivity(id, Intent.CATEGORY_HOME) -> AppKind.NO_GAME
            hasActivity(id, Intent.CATEGORY_LAUNCHER) -> AppKind.GAME
            else -> AppKind.HELPER
        }
    }

    @Suppress("DEPRECATION")  // the flags overload needs API 33; minSdk is 29
    private fun hasActivity(id: String, category: String) = context.packageManager
        .queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(category).setPackage(id), 0).isNotEmpty()

    fun current(): String? {
        if (!hasAccess()) return null
        val usm = context.getSystemService(UsageStatsManager::class.java) ?: return null
        val now = System.currentTimeMillis()
        // The last app resumed in the past hours is still in front (playing for a long time sends no event).
        val events = usm.queryEvents(now - HOURS_MS, now)
        val e = UsageEvents.Event()
        val resumed = ArrayList<String>()
        while (events.hasNextEvent()) {
            events.getNextEvent(e)
            val app = e.packageName ?: continue
            if (e.eventType == UsageEvents.Event.ACTIVITY_RESUMED && app != resumed.lastOrNull()) resumed += app
        }
        lastKnown = ProfileLogic.appInFront(lastKnown, resumed, ::kind)
        return ProfileLogic.gameInFront(lastKnown, ::kind)
    }

    private var front = Front()
    private var askedAt = 0L

    /**
     * See [Front.noGame]; without Usage Access: no. Not for the main thread. Only the first call of a session reads
     * days of events (a game may have been left the evening before), so it can be asked again and again.
     */
    @Synchronized
    fun noGameInFront(): Boolean {
        if (!hasAccess()) return false
        val usm = context.getSystemService(UsageStatsManager::class.java) ?: return false
        val now = System.currentTimeMillis()
        // some seconds twice: an event may be written late
        val events = usm.queryEvents(if (askedAt == 0L) now - DAYS_MS else askedAt - 5_000, now)
        askedAt = now
        val e = UsageEvents.Event()
        val moves = ArrayList<FrontMove>()
        while (events.hasNextEvent()) {
            events.getNextEvent(e)
            val app = e.packageName ?: continue
            val told = when (e.eventType) {
                UsageEvents.Event.ACTIVITY_RESUMED -> FrontEvent.CAME
                UsageEvents.Event.ACTIVITY_PAUSED -> FrontEvent.PAUSED
                UsageEvents.Event.ACTIVITY_STOPPED -> FrontEvent.STOPPED
                UsageEvents.Event.DEVICE_SHUTDOWN, UsageEvents.Event.DEVICE_STARTUP -> FrontEvent.RESTARTED
                else -> continue
            }
            moves += FrontMove(app, e.className.orEmpty(), told, e.timeStamp)
        }
        front = front.after(moves, ::kind)
        return front.noGame(::kind)
    }

    /** For the home page and the capture alike: they must not know different things. */
    private companion object {
        const val HOURS_MS = 6 * 3_600_000L
        const val DAYS_MS = 3 * 24 * 3_600_000L
        const val SETTINGS = "com.android.settings"
        val kinds = ConcurrentHashMap<String, AppKind>()
        @Volatile var lastKnown: String? = null
    }
}
