package dev.screentrans.core.ui

import org.junit.jupiter.api.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

class PageDraftsTest {
    private val drafts = PageDrafts()

    @Test
    fun `what was typed comes back once, on its own page`() {
        drafts.leave("translator", "Mira: nữ")
        assertNull(drafts.back("keys"))
        assertEquals("Mira: nữ", drafts.back("translator"))
        assertNull(drafts.back("translator"))
    }

    @Test
    fun `a page left with nothing to save has no draft any more`() {
        drafts.leave("keys", "typed")
        drafts.leave("keys", null)
        assertNull(drafts.back("keys"))
    }
}
