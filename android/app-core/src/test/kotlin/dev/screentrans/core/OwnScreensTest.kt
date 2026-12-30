package dev.screentrans.core

import org.junit.jupiter.api.Test
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class OwnScreensTest {
    private val own = OwnScreens()

    @Test
    fun `it counts only while our screen stays closed`() {
        val before = own.mark()
        assertTrue(own.closedSince(before))
        own.started()
        val under = own.mark()
        assertFalse(own.closedSince(before) || own.closedSince(under))
        own.stopped()
        assertFalse(own.closedSince(before))  // it came and went
        assertFalse(own.closedSince(under))
        assertTrue(own.closedSince(own.mark()))
    }

    @Test
    fun `a turned screen overlaps with the one it replaces`() {
        own.started()
        own.started()
        own.stopped()
        assertTrue(own.open)
        own.stopped()
        assertFalse(own.open)
    }
}
