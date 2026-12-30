package dev.screentrans.core.profile

import dev.screentrans.core.RelRect
import org.junit.jupiter.api.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertNull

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

    @Test
    fun `no game is in front from the moment the home screen comes until it goes or a game comes`() {
        fun away(vararg events: Pair<String, Boolean>, before: Boolean = false) =
            ProfileLogic.noGameInFront(before, events.toList(), ::kind)
        val opened = true
        val left = false
        assertEquals(true, away("a.game" to opened, "a.game" to left, "launcher" to opened))
        assertEquals(true, away("launcher" to opened, "launcher" to left, "settings" to opened))
        assertEquals(false, away("launcher" to opened, "launcher" to left, "a.game" to opened))
        assertEquals(false, away("launcher" to opened, "launcher" to left))  // the game behind it need not say anything
        assertEquals(true, away("a.game" to opened, "launcher" to opened, "a.game" to left))
        assertEquals(true, away("launcher" to opened, "systemui" to opened, "dev.screentrans" to left))
        assertEquals(true, away(before = true))  // nothing happened since
        assertEquals(false, away())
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
