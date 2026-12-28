package dev.screentrans.core.profile

import com.google.gson.JsonParser
import kotlin.test.Test
import kotlin.test.assertEquals

class ProfileChoiceTest {
    @Test
    fun `another translator forgets the old model`() {
        val p = Profile("g", engine = "local", model = "opus-mt-en-ja")
        assertEquals("claude" to "", p.withTranslator("claude").translator())
        assertEquals("claude" to "x", p.withTranslator("claude", "x").translator())
    }

    @Test
    fun `a translator only Windows has stays in the file, older builds read local`() {
        val text = Profile("g").withTranslator("hy-mt").serialize()
        val o = JsonParser.parseString(text).asJsonObject
        assertEquals(listOf("local", "hy-mt", "hy-mt"), listOf("engine", "one_shot_provider", "live_provider").map { o[it].asString })
        assertEquals("hy-mt" to "", Profile.parse(text)!!.translator())
    }

    @Test
    fun `a mode saved offline is never merged into an online translator`() {
        for (saved in listOf("local", "firefox", "hy-mt")) for ((once, live) in listOf(saved to "gemini", "gemini" to saved)) {
            val p = Profile.parse("""{"id":"g","engine":"gemini","one_shot_provider":"$once","live_provider":"$live"}""")!!
            assertEquals(saved, p.translator().first, "$once / $live")
        }
    }
}
