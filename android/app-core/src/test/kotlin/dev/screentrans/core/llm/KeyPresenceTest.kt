package dev.screentrans.core.llm

import org.junit.jupiter.api.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** "Is there a key?" is asked several times per tap; only the Keystore can tell, and it is slow. */
class KeyPresenceTest {
    private var opened = 0
    private var readable = true
    private val presence = KeyPresence()
    private fun has(engine: String, stored: String?) = presence.has(engine, stored) { opened++; readable }

    @Test
    fun `a stored key is opened once, another one again`() {
        repeat(3) { assertTrue(has("gemini", "cipher 1")) }
        assertEquals(1, opened)
        assertTrue(has("gemini", "cipher 2"))
        assertTrue(has("openai", "cipher 2"))
        assertEquals(3, opened)
    }

    @Test
    fun `none stored needs no Keystore, also after one was there`() {
        has("gemini", "cipher 1")
        assertFalse(has("gemini", null))
        assertEquals(1, opened)
    }

    @Test
    fun `one that cannot be opened is tried again each time`() {
        readable = false
        assertFalse(has("gemini", "cipher 1"))
        readable = true
        assertTrue(has("gemini", "cipher 1"))
        presence.failed("gemini")  // using it did not work: the phone's lock changed
        readable = false
        assertFalse(has("gemini", "cipher 1"))
        assertEquals(3, opened)
    }
}
