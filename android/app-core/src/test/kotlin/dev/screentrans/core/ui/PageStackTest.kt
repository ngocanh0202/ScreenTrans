package dev.screentrans.core.ui

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class PageStackTest {
    private val stack = PageStack()

    @Test
    fun `starts on the home tab with nowhere to go back to`() {
        assertEquals("home", stack.tab)
        assertNull(stack.page)
        assertFalse(stack.canGoBack)
        assertFalse(stack.back())
        assertEquals("home", stack.tab)
    }

    @Test
    fun `back closes the child pages one by one, then goes home, then leaves the app`() {
        stack.select("settings")
        stack.push("models")
        stack.push("keys")

        assertEquals("keys", stack.page)
        assertTrue(stack.back())
        assertEquals("models", stack.page)
        assertTrue(stack.back())
        assertNull(stack.page)
        assertEquals("settings", stack.tab)
        assertTrue(stack.canGoBack)
        assertTrue(stack.back())
        assertEquals("home", stack.tab)
        assertFalse(stack.canGoBack)
        assertFalse(stack.back())
    }

    @Test
    fun `a child page of the home tab can be closed`() {
        stack.push("data")
        assertTrue(stack.canGoBack)
        assertTrue(stack.back())
        assertNull(stack.page)
        assertFalse(stack.back())
    }

    @Test
    fun `choosing a tab closes the child pages, also on the tab in front`() {
        stack.select("settings")
        stack.push("models")
        stack.select("settings")
        assertNull(stack.page)

        stack.push("models")
        stack.select("history")
        assertEquals("history", stack.tab)
        assertNull(stack.page)
    }

    @Test
    fun `a page that is open already comes back to the front instead of opening twice`() {
        stack.push("models")
        stack.push("keys")
        stack.push("models")
        assertEquals(listOf("models"), stack.pages)

        stack.push("models")
        assertEquals(listOf("models"), stack.pages)
    }

    @Test
    fun `an unknown tab is home`() {
        stack.select("settings")
        stack.select("gone")
        assertEquals("home", stack.tab)
    }

    @Test
    fun `every tab of the bottom bar can be chosen`() {
        for ((id, _) in Tokens.NAV) {
            stack.select(id)
            assertEquals(id, stack.tab)
        }
    }

    @Test
    fun `pages does not change afterwards`() {
        stack.push("models")
        val before = stack.pages
        stack.back()
        assertEquals(listOf("models"), before)
    }
}
