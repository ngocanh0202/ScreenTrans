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
import dev.screentrans.core.profile.Profile
import dev.screentrans.core.profile.ProfileLogic
import dev.screentrans.ui.Prefs
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** One JSON file per game in filesDir/profiles (same format as Windows, shared/fixtures/profiles). */
class ProfileRepo(private val context: Context) {
    private val dir = File(context.filesDir, "profiles")

    private fun file(id: String) = File(dir, id.map { if (it.isLetterOrDigit() || it in "._-") it else '_' }.joinToString("") + ".json")

    fun get(id: String): Profile? {
        val f = file(id)
        if (!f.isFile) return null
        // unreadable right now: the defaults, which translate on the phone (the file stays)
        val text = try { f.readText() } catch (e: java.io.IOException) { return null }
        val p = Profile.parse(text)
        // keep it for the user, start over with defaults; while a backup is restored it may only be half written
        if (p == null && !CaptureService.sendingHeld) f.renameTo(File(f.path + ".bad"))
        return p
    }

    fun getOrDefault(id: String, name: String = ""): Profile = get(id) ?: Profile(id, name)

    fun save(p: Profile) {
        dir.mkdirs()
        val f = file(p.id)
        val tmp = File(f.path + ".tmp")
        tmp.writeText(p.serialize())
        if (!tmp.renameTo(f)) {
            f.delete()
            tmp.renameTo(f)
        }
    }

    fun all(): List<Profile> = dir.listFiles { f -> f.extension == "json" }.orEmpty()
        .mapNotNull { f -> runCatching { Profile.parse(f.readText()) }.getOrNull() }.sortedBy { it.name.ifEmpty { it.id } }

    /** Phase 3-4a regions / Live mode from SharedPreferences become the default profile, once. */
    fun migrateOnce(prefs: Prefs) {
        if (prefs.profilesMigrated) return
        if (get(Profile.DEFAULT_ID) == null) save(ProfileLogic.migratePrefs(prefs.regions, prefs.liveScope))
        prefs.profilesMigrated = true
    }

    /** The user's own glossary terms for a game (filesDir/glossary/<id>.json, Windows format). */
    fun userGlossary(id: String) = File(File(context.filesDir, "glossary"), "$id.json")

    fun addTerms(id: String, terms: List<Pair<String, String?>>) {
        val f = userGlossary(id)
        val root = runCatching { JSONObject(f.readText()) }.getOrElse { JSONObject().put("entries", JSONArray()) }
        val entries = root.optJSONArray("entries") ?: JSONArray().also { root.put("entries", it) }
        for ((src, target) in terms) {
            entries.put(JSONObject().apply {
                put("source", src)
                put("type", if (target.isNullOrBlank()) "keep" else "map")
                if (!target.isNullOrBlank()) put("target", target)
                put("case_sensitive", true)
            })
        }
        f.parentFile?.mkdirs()
        f.writeText(root.toString(1))
    }

    /** Cài đặt → Thuật ngữ: the game's terms replaced by [rows] (already cleaned), written atomically. */
    fun saveTerms(id: String, rows: List<screentrans.text.TermEdit.Row>) {
        val f = userGlossary(id)
        f.parentFile?.mkdirs()
        val tmp = File(f.path + ".tmp")
        tmp.writeText(screentrans.text.TermEdit.dump(rows))
        if (!tmp.renameTo(f)) {
            f.delete()
            tmp.renameTo(f)
        }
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

/** The app in front, from UsageStatsManager (needs Usage Access; without it: null, the user picks by hand). */
class GameDetector(private val context: Context) {
    @Volatile private var lastKnown: String? = null  // the game keeps being "in front" while it is played
    fun hasAccess(): Boolean {
        val ops = context.getSystemService(AppOpsManager::class.java)
        return ops.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), context.packageName) ==
            AppOpsManager.MODE_ALLOWED
    }

    /** Is [id] a home screen? (The manifest's <queries> lets Android 11+ answer.) */
    @Suppress("DEPRECATION")  // the flags overload needs API 33; minSdk is 29
    fun isHome(id: String): Boolean = context.packageManager
        .queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME), 0)
        .any { it.activityInfo?.packageName == id }

    fun current(): String? {
        if (!hasAccess()) return null
        val usm = context.getSystemService(UsageStatsManager::class.java) ?: return null
        val now = System.currentTimeMillis()
        // The last app resumed in the past hours is still in front (playing for a long time sends no event).
        val events = usm.queryEvents(now - 6 * 3_600_000L, now)
        val e = UsageEvents.Event()
        var last: String? = null
        while (events.hasNextEvent()) {
            events.getNextEvent(e)
            if (e.eventType == UsageEvents.Event.ACTIVITY_RESUMED && e.packageName != context.packageName) last = e.packageName
        }
        if (last != null) lastKnown = last
        return lastKnown
    }
}
