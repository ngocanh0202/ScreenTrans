package dev.screentrans.core.profile

import kotlin.test.Test
import kotlin.test.assertEquals

class ProfileChoiceTest {
    private val p = Profile("g", oneShotProvider = "local", liveProvider = "gemini", oneShotModel = "opus-mt-en-ja",
        liveModel = "gemini-2.5-pro")

    @Test
    fun `changing a modes provider forgets its old model`() {
        val moved = p.withChoice(Profile.LIVE, provider = "claude")
        assertEquals("claude" to "", moved.providerFor(Profile.LIVE) to moved.modelFor(Profile.LIVE))
        assertEquals("opus-mt-en-ja", moved.modelFor(Profile.ONE_SHOT))
        assertEquals("gemini-2.5-pro", p.withChoice(Profile.LIVE, provider = "gemini").modelFor(Profile.LIVE))
        assertEquals("x", p.withChoice(Profile.LIVE, provider = "claude", model = "x").modelFor(Profile.LIVE))
    }

    @Test
    fun `one engine for the game forgets the models of modes it changes`() {
        val all = p.withEngine("gemini")
        assertEquals("", all.modelFor(Profile.ONE_SHOT))           // local -> gemini: the Marian id goes
        assertEquals("gemini-2.5-pro", all.modelFor(Profile.LIVE)) // already gemini: kept
    }
}
