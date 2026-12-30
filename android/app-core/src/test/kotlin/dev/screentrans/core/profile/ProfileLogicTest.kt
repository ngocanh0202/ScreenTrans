package dev.screentrans.core.profile

import dev.screentrans.core.RelRect
import org.junit.jupiter.api.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class ProfileLogicTest {
    @Test
    fun `phase 3-4a prefs become the default profile`() {
        val p = ProfileLogic.migratePrefs(listOf(RelRect(0.1f, 0.7f, 0.9f, 0.95f)), "area")
        assertEquals(Profile.DEFAULT_ID, p.id)
        assertEquals("region", p.scope)
        assertEquals(listOf(RelRect(0.1f, 0.7f, 0.9f, 0.95f)), ProfileLogic.regionsOf(p))
        assertEquals("screen", ProfileLogic.migratePrefs(emptyList(), "screen").scope)
    }

    @Test
    fun `regions round trip between profile x y w h and RelRect l t r b`() {
        val rects = listOf(RelRect(0.25f, 0.5f, 0.75f, 1f))
        val p = ProfileLogic.withRegions(Profile("g"), rects)
        assertEquals(listOf(listOf(0.25, 0.5, 0.5, 0.5)), p.regions)
        assertEquals(rects, ProfileLogic.regionsOf(p))
        assertEquals(rects, ProfileLogic.ignoreOf(ProfileLogic.withIgnore(Profile("g"), rects)))
    }

    @Test
    fun `ignore mask hides the ignored part of a region thumbnail`() {
        // region 0..640 x 0..160 -> thumbnail 4 x 1; ignore the right half
        val m = ProfileLogic.ignoreMask(intArrayOf(0, 0, 640, 160), listOf(intArrayOf(320, 0, 640, 160)), 4, 1)
        assertContentEquals(booleanArrayOf(true, true, false, false), m)
        val all = ProfileLogic.ignoreMask(intArrayOf(0, 0, 640, 160), listOf(intArrayOf(0, 0, 640, 160)), 4, 1)
        assertContentEquals(BooleanArray(4), all)
    }

    // ---- which game ----------------------------------------------------------------------------------------------
    private val kinds = mapOf("dev.screentrans" to AppKind.OWN, "launcher" to AppKind.NO_GAME, "settings" to AppKind.NO_GAME,
        "systemui" to AppKind.HELPER)

    /** The page and what an action does, for one phone; [resumed]: the apps in front one after the other. */
    private inner class Phone(vararg resumed: String, val live: String? = null, val manual: String? = "", val last: String? = "last.game",
                              val access: Boolean = true) {
        val front = if (access) ProfileLogic.gameInFront(ProfileLogic.appInFront(null, resumed.toList(), ::kind), ::kind) else null
        val page = ProfileLogic.homeGame(live, manual, front, last, access)
        val pageAction = ProfileLogic.sessionGame(asked = page, live, manual, front)
        val bubbleAction = ProfileLogic.sessionGame(asked = null, live, manual, front)
    }

    private fun kind(app: String) = kinds[app] ?: AppKind.GAME

    @Test
    fun `the home screen and Android's settings are no games`() {
        for (app in listOf("launcher", "settings")) {
            val phone = Phone("a.game", app, "dev.screentrans")
            assertNull(phone.front, app)
            assertEquals("last.game", phone.page, app)
            assertEquals(phone.page, phone.pageAction, app)
            assertEquals(Profile.DEFAULT_ID, phone.bubbleAction, app)
        }
    }

    /** "a.game" opened, "-a.game" paused, "!a.game" stopped, "a.game/Shop": another activity of it; "+30": seconds pass, else one. */
    private fun moves(vararg told: String): List<FrontMove> {
        var now = 1_000_000L
        return told.mapNotNull {
            if (it.startsWith("+")) {
                now += it.drop(1).toLong() * 1000
                return@mapNotNull null
            }
            now += 1000
            val event = when {
                it == "restart" -> FrontEvent.RESTARTED
                it.startsWith("-") -> FrontEvent.PAUSED
                it.startsWith("!") -> FrontEvent.STOPPED
                else -> FrontEvent.CAME
            }
            val at = it.trimStart('-', '!')
            FrontMove(at.substringBefore("/"), at.substringAfter("/", "Main"), event, now)
        }
    }

    private fun front(vararg told: String) = Front().after(moves(*told), ::kind)

    private fun away(vararg moves: String) = front(*moves).noGame(::kind)

    @Test
    fun `no game is in front while the home screen is and every game has left`() {
        assertTrue(away("a.game", "-a.game", "launcher"))
        assertTrue(away("a.game", "launcher", "-a.game"))  // told in the other order
        assertTrue(away("a.game", "-a.game", "launcher", "-launcher", "settings"))
        assertTrue(away("a.game", "-a.game", "launcher", "systemui", "-dev.screentrans"))
        assertFalse(away("a.game", "-a.game", "launcher", "-launcher", "a.game"))
        assertFalse(away("a.game", "-a.game", "launcher", "-launcher"))  // the game behind it need not say anything
    }

    @Test
    fun `a game that has not left is still seen beside the home screen or the settings`() {
        assertFalse(away("a.game", "settings"))
        assertTrue(away("a.game", "settings", "-a.game"))
        assertFalse(away("launcher", "a.game"))  // in a pop-up window, or the home screen of a second display
        assertFalse(away("a.game", "b.game", "settings", "-b.game"))
        assertFalse(away("a.game", "-a.game", "a.game/Shop", "settings"))
        assertFalse(away("a.game/Shop", "a.game", "-a.game/Shop", "settings"))
    }

    @Test
    fun `in doubt a game is in front`() {
        assertFalse(away())
        assertFalse(away("settings"))  // the game may have been opened before the events begin
        assertFalse(away("launcher", "-launcher", "settings"))
    }

    @Test
    fun `events are told in parts, some of them twice`() {
        val gone = front("a.game", "-a.game", "launcher")
        assertTrue(gone.after(emptyList(), ::kind).noGame(::kind))
        assertTrue(gone.after(moves("a.game", "-a.game", "launcher").drop(1), ::kind).noGame(::kind))
        assertFalse(gone.after(moves("a.game"), ::kind).noGame(::kind))
    }

    @Test
    fun `a game that crashed or ended itself was never paused, and is gone`() {
        assertTrue(away("a.game", "!a.game", "launcher"))
        assertTrue(away("a.game", "launcher", "!a.game"))
        assertTrue(away("a.game", "-a.game", "a.game", "+60", "!a.game", "launcher"))  // paused once, long before
        assertFalse(away("a.game", "a.game/Shop", "!a.game", "settings"))
    }

    @Test
    fun `a late stop of an activity that was paused says nothing about a new one of the same class`() {
        assertFalse(away("a.game", "-a.game", "a.game", "!a.game", "settings"))
        assertFalse(away("a.game", "-a.game", "a.game", "+9", "!a.game", "settings"))
        val all = moves("a.game", "-a.game", "a.game", "+9", "!a.game", "settings")
        assertFalse(Front().after(all.take(3), ::kind).after(all.drop(3), ::kind).noGame(::kind))  // the pause was told before
    }

    @Test
    fun `what was open when the phone went off is not open any more`() {
        assertTrue(away("a.game", "restart", "launcher"))
        assertFalse(away("a.game", "-a.game", "restart", "b.game", "settings"))
    }

    @Test
    fun `dialogs of the system and our own page leave the game in front`() {
        val phone = Phone("launcher", "a.game", "dev.screentrans", "systemui", "dev.screentrans")
        assertEquals("a.game", phone.page)
        assertEquals("a.game", phone.pageAction)
        assertEquals("a.game", phone.bubbleAction)
    }

    @Test
    fun `a dialog over the home screen makes no game of anything before it`() {
        assertNull(Phone("a.game", "launcher", "systemui").front)
    }

    @Test
    fun `a game played for hours sends no event, and stays in front`() {
        assertEquals("a.game", ProfileLogic.appInFront("a.game", emptyList(), ::kind))
        assertEquals("a.game", ProfileLogic.appInFront("a.game", listOf("systemui", "dev.screentrans"), ::kind))
        assertEquals("launcher", ProfileLogic.appInFront("a.game", listOf("launcher"), ::kind))
        assertNull(ProfileLogic.appInFront(null, listOf("systemui"), ::kind))
    }

    @Test
    fun `without Usage Access page and actions use the choice made by hand or the default profile`() {
        for ((manual, expected) in listOf(null to Profile.DEFAULT_ID, "" to Profile.DEFAULT_ID, "b.game" to "b.game")) {
            val phone = Phone("a.game", manual = manual, access = false)
            assertEquals(List(3) { expected }, listOf(phone.page, phone.pageAction, phone.bubbleAction), "manual: $manual")
        }
    }

    @Test
    fun `while Live runs everything is about its game, whatever that is`() {
        for (live in listOf("other.game", "launcher")) {
            val phone = Phone("a.game", live = live, manual = "b.game")
            assertEquals(List(3) { live }, listOf(phone.page, phone.pageAction, phone.bubbleAction))
        }
    }

    @Test
    fun `an action of the page is for the game the page shows, another app may be in front by then`() {
        val page = Phone("launcher").page
        assertEquals("last.game", page)
        assertEquals(page, ProfileLogic.sessionGame(asked = page, live = null, manual = "", front = "a.game"))
        assertEquals(page, ProfileLogic.sessionGame(asked = page, live = null, manual = "b.game", front = null))
    }

    @Test
    fun `an action of the bubble is for the game in front, and the page names it afterwards`() {
        val phone = Phone("launcher", "a.game")
        assertEquals("a.game", phone.bubbleAction)
        assertEquals(phone.bubbleAction, phone.page)
        val byHand = Phone("a.game", manual = "b.game")
        assertEquals("b.game", byHand.bubbleAction)
        assertEquals(byHand.bubbleAction, byHand.page)
    }

    @Test
    fun `nothing captured and nothing chosen`() {
        assertEquals("last.game", ProfileLogic.homeGame(null, "", front = null, "last.game", canDetect = true))
        assertEquals(Profile.DEFAULT_ID, ProfileLogic.homeGame(null, null, front = null, null, canDetect = true))
    }
}
