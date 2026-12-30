package dev.screentrans.core.ui

import org.junit.jupiter.api.Test
import kotlin.test.assertEquals

class PageDraftsTest {
    private val drafts = PageDrafts()

    /** [page] opens for [game]: what it gets back; it takes it up when [able]. */
    private fun open(page: String, game: String = "", able: Boolean = true): Any? {
        var got: Any? = null
        drafts.back(page, game) { got = it; able }
        return got
    }

    @Test
    fun `what was typed comes back once, on its own page`() {
        drafts.leave("models", "", "typed")
        assertEquals(null, open("keys"))
        assertEquals("typed", open("models"))
        assertEquals(null, open("models"))
    }

    @Test
    fun `it comes back only for the game it was typed for`() {
        drafts.leave("translator", "com.example.lantern", "Mira: nữ")
        assertEquals(null, open("translator", "com.example.salt"))
        drafts.leave("translator", "com.example.salt", "Tobin: bác")
        assertEquals("Mira: nữ", open("translator", "com.example.lantern"))
        assertEquals("Tobin: bác", open("translator", "com.example.salt"))
    }

    @Test
    fun `a page left with nothing typed takes no draft away`() {
        drafts.leave("translator", "com.example.lantern", "Mira: nữ")
        drafts.leave("translator", "com.example.lantern", null)  // it came to this game while it was open
        assertEquals("Mira: nữ", open("translator", "com.example.lantern"))
    }

    @Test
    fun `a page that cannot take it up now leaves it for the next time`() {
        drafts.leave("terms", "com.example.lantern", "typed")
        assertEquals("typed", open("terms", "com.example.lantern", able = false))
        assertEquals("typed", open("terms", "com.example.lantern"))
        assertEquals(null, open("terms", "com.example.lantern"))
    }
}
