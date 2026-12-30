package dev.screentrans.core.ui

import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.profile.Profile
import kotlin.test.Test
import kotlin.test.assertEquals

class HistoryStateTest {
    private fun entry(source: String, kind: String = "text", ts: Double = 1.0) = HistoryEntry(ts, "g", source, "VI $source", kind = kind)
    private val state = HistoryState("g", listOf("g" to "Lantern Road", "h" to "Harbour"), total = 2, found = listOf(entry("a"), entry("b")))

    @Test
    fun `sentences, or what to do without them`() {
        assertEquals(HistoryState.Shows.SENTENCES, state.shows)
        assertEquals(HistoryState.Shows.NOTHING_FOUND, state.copy(found = emptyList()).shows)
        assertEquals(HistoryState.Shows.NO_SENTENCES, state.copy(total = 0, found = emptyList()).shows)
        assertEquals(HistoryState.Shows.READING, HistoryState().shows)  // it says nothing it does not know yet
    }

    @Test
    fun `the search stays while it finds nothing`() {
        assertEquals(listOf(true, false, false), listOf(state.copy(found = emptyList()), state.copy(total = 0), HistoryState()).map { it.canSearch })
    }

    @Test
    fun `the name of the game`() {
        assertEquals("Lantern Road", state.name)
        assertEquals("", HistoryState().name)
    }

    @Test
    fun `the page starts with the game of the home page`() {
        assertEquals("b.game", historyGame("b.game", listOf("a.game", "b.game")))
        assertEquals("new.game", historyGame("new.game", listOf("a.game")))  // it says that this one has none yet
    }

    @Test
    fun `while no game is known it starts with the one played last`() {
        assertEquals("a.game", historyGame(Profile.DEFAULT_ID, listOf("a.game", "b.game")))
        assertEquals(Profile.DEFAULT_ID, historyGame(Profile.DEFAULT_ID, listOf("a.game", Profile.DEFAULT_ID)))
        assertEquals(Profile.DEFAULT_ID, historyGame(Profile.DEFAULT_ID, emptyList()))
    }

    @Test
    fun `the list stays at its sentence when new ones come on top`() {
        val before = listOf(entry("c"), entry("b"), entry("a"))
        val now = listOf(entry("e", ts = 9.0), entry("d", ts = 8.0)) + before
        assertEquals(3, keepPlace(before, 1, now))
        assertEquals(0, keepPlace(before, 0, now))  // at the top: it shows the new ones
        assertEquals(1, keepPlace(before, 1, listOf(entry("b", kind = "subtitle"), entry("b", ts = 5.0))))  // translated again
        assertEquals(0, keepPlace(before, 2, listOf(entry("x"))))  // gone
        assertEquals(0, keepPlace(emptyList(), 4, now))
    }
}
