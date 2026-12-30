package dev.screentrans.core.profile

import dev.screentrans.core.RelRect
import kotlin.math.ceil
import kotlin.math.floor

/** An app in front: ours; the home screen or Android's settings; without an entry in the app list (dialogs); any other. */
enum class AppKind { OWN, NO_GAME, HELPER, GAME }

enum class FrontEvent {
    CAME, PAUSED,
    /** Follows PAUSED late; alone when the app crashed or ended itself. */
    STOPPED,
    /** The phone shut down or started: nothing that was open before still is. */
    RESTARTED,
}

/** What Android told of an [activity] of [app], and when. */
data class FrontMove(val app: String, val activity: String, val event: FrontEvent, val atMs: Long)

/**
 * What the user sees, as far as Android has told: with split screen, a pop-up window or a second display several apps are
 * in front at once, and touching another one of them tells nothing.
 */
class Front private constructor(
    private val open: Set<Pair<String, String>>,
    /** When each activity was paused last: the moves given later may not hold it any more. */
    private val pausedAt: Map<Pair<String, String>, Long>,
    private val gameKnown: Boolean,
) {
    constructor() : this(emptySet(), emptyMap(), false)

    private companion object {
        const val LATE_STOP_MS = 15_000L
    }

    /** After [moves], oldest first; the last ones may be told again. */
    fun after(moves: List<FrontMove>, kind: (String) -> AppKind): Front {
        val now = open.toMutableSet()
        val paused = pausedAt.toMutableMap()
        for ((app, activity, event, atMs) in moves) {
            val it = app to activity
            when (event) {
                FrontEvent.CAME -> now += it
                FrontEvent.PAUSED -> {
                    now -= it
                    paused[it] = atMs
                }
                // the late one of an activity that was paused: a new one of the same class may be in front by now
                FrontEvent.STOPPED -> if (atMs - (paused[it] ?: Long.MIN_VALUE / 2) > LATE_STOP_MS) now -= it
                FrontEvent.RESTARTED -> now.clear()
            }
        }
        return Front(now, paused, gameKnown || moves.any { kind(it.app) == AppKind.GAME })
    }

    /**
     * The home screen or Android's settings are in front, and no game is. In doubt "no", then nothing is held back: as long
     * as no game was told of, one may have been opened before.
     */
    fun noGame(kind: (String) -> AppKind): Boolean {
        val kinds = open.map { kind(it.first) }
        return gameKnown && AppKind.NO_GAME in kinds && AppKind.GAME !in kinds
    }
}

/** Pure rules around game profiles on Android (JVM-tested; the app only does I/O). */
object ProfileLogic {
    /**
     * The app the user is at: the last of [resumed] (oldest first) that is neither ours nor a dialog of the system, else
     * the one known [before] (playing for hours resumes nothing).
     */
    fun appInFront(before: String?, resumed: List<String>, kind: (String) -> AppKind): String? =
        resumed.lastOrNull { kind(it) == AppKind.NO_GAME || kind(it) == AppKind.GAME } ?: before

    /** [app] when it is a game. */
    fun gameInFront(app: String?, kind: (String) -> AppKind): String? = app?.takeIf { kind(it) == AppKind.GAME }

    /**
     * The game a capture session works for: the one the home page [asked] for, because its badge said where that game's
     * text goes; else the one Live runs for; else the one picked by hand, the game in [front], the default profile.
     */
    fun sessionGame(asked: String?, live: String?, manual: String?, front: String?): String =
        listOf(asked, live, manual, front).firstOrNull { !it.isNullOrEmpty() } ?: Profile.DEFAULT_ID

    /**
     * The game the home page shows, and asks for with its buttons: as [sessionGame], but when nothing says which one (the
     * home screen is in front, or nothing is captured) the one translated last. That one counts only while the app
     * [canDetect] games (Usage Access): without it the bubble translates with the default profile. [front]: null while
     * nothing is captured.
     */
    fun homeGame(live: String?, manual: String?, front: String?, last: String?, canDetect: Boolean): String =
        sessionGame(asked = null, live, manual, front?.ifEmpty { null } ?: last.takeIf { canDetect })

    /** Phase 3-4a kept the regions and the Live mode in SharedPreferences: they become the default profile. */
    fun migratePrefs(regions: List<RelRect>, liveScope: String): Profile =
        withRegions(Profile(Profile.DEFAULT_ID, "Mặc định", scope = if (liveScope == "screen") "screen" else "region"), regions)

    // Float -> Double through the decimal text (0.7f stays 0.7, not 0.69999998), rounded to 6 decimals.
    private fun d(v: Float) = v.toString().toDouble()
    private fun round6(v: Double) = Math.round(v * 1e6) / 1e6
    private fun toXywh(r: RelRect) = listOf(round6(d(r.l)), round6(d(r.t)), round6(d(r.r) - d(r.l)), round6(d(r.b) - d(r.t)))

    private fun toRel(v: List<Double>) = RelRect(v[0].toFloat(), v[1].toFloat(), (v[0] + v[2]).toFloat(), (v[1] + v[3]).toFloat())

    fun regionsOf(p: Profile): List<RelRect> = p.regions.map(::toRel)
    fun ignoreOf(p: Profile): List<RelRect> = p.ignore.map(::toRel)
    fun withRegions(p: Profile, rects: List<RelRect>): Profile = p.copy(regions = rects.map(::toXywh))
    fun withIgnore(p: Profile, rects: List<RelRect>): Profile = p.copy(ignore = rects.map(::toXywh))

    /**
     * Row-major (th x tw) mask for a thumbnail of [regionPx] (l, t, r, b): true where pixels are compared,
     * false under any of [ignorePx] (same as windows/app/live/mask.py).
     */
    fun ignoreMask(regionPx: IntArray, ignorePx: List<IntArray>, tw: Int, th: Int): BooleanArray {
        val keep = BooleanArray(tw * th) { true }
        val rw = regionPx[2] - regionPx[0]
        val rh = regionPx[3] - regionPx[1]
        if (rw <= 0 || rh <= 0) return keep
        for (ig in ignorePx) {
            val x0 = floor((ig[0] - regionPx[0]).toDouble() * tw / rw).toInt().coerceIn(0, tw)
            val y0 = floor((ig[1] - regionPx[1]).toDouble() * th / rh).toInt().coerceIn(0, th)
            val x1 = ceil((ig[2] - regionPx[0]).toDouble() * tw / rw).toInt().coerceIn(0, tw)
            val y1 = ceil((ig[3] - regionPx[1]).toDouble() * th / rh).toInt().coerceIn(0, th)
            for (y in y0 until y1) for (x in x0 until x1) keep[y * tw + x] = false
        }
        return keep
    }
}
